from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from briefready.adapters.llm import LLMAdapter
from briefready.config import Settings
from briefready.db.repositories import (
    check_and_increment_daily_global_cap,
    is_daily_global_cap_reached,
    record_event,
)
from briefready.db.session import set_workspace_context
from briefready.domain import (
    RULE_VERSION,
    ItemSource,
    compute_missing_slots,
    evaluate_claims,
    normalize_text,
    rules_fallback,
    split_clauses,
)


async def run_analysis_without_tx(
    raw_text: str,
    *,
    settings: Settings,
    llm_adapter: LLMAdapter,
    db_session_factory: Any,
    source: ItemSource = ItemSource.CLIENT_MESSAGE,
) -> dict[str, Any]:
    """Normalize, split, call model (never inside a DB transaction), and run the pure gate."""
    normalized = normalize_text(raw_text)
    if not normalized.strip():
        raise ValueError("Input text cannot be empty.")

    split = split_clauses(normalized)

    # Check global daily model-call cap before invoking a live/prototype external model
    use_rules_cap = False
    if settings.ai_mode in {"prototype", "live"}:
        with db_session_factory() as s:
            if is_daily_global_cap_reached(
                s,
                "global_model_calls",
                cap=settings.daily_global_model_call_cap,
            ):
                use_rules_cap = True
            elif llm_adapter.is_configured():
                within_cap = check_and_increment_daily_global_cap(
                    s,
                    "global_model_calls",
                    cap=settings.daily_global_model_call_cap,
                )
                if not within_cap:
                    use_rules_cap = True

    if use_rules_cap:
        raw_claims = rules_fallback.extract_rules_claims(split.clauses)
        mode = "rules"
        model_id = "daily-cap-fallback"
    else:
        proposal = await llm_adapter.extract_claims(split.clauses)
        raw_claims = proposal.claims
        mode = proposal.mode
        model_id = proposal.model_id

    gated_items, coverage = evaluate_claims(split.clauses, raw_claims, source=source)

    covered_slots = [it.slot for it in gated_items]
    missing = compute_missing_slots(
        normalized,
        covered_slots,
        mentioned_slots=covered_slots,
    )

    return {
        "source_text": normalized,
        "mode": mode,
        "model_id": model_id,
        "rule_version": RULE_VERSION,
        "clauses": [
            {
                "id": c.id,
                "start": c.start,
                "end": c.end,
                "coverage": coverage[c.id].value,
                "is_quoted_reply": c.is_quoted_reply,
            }
            for c in split.clauses
        ],
        "items": [
            {
                "id": str(uuid.uuid4()),
                "clause_id": it.clause_id,
                "slot": it.slot,
                "polarity": it.polarity.value,
                "quote": it.quote,
                "start": it.start,
                "end": it.end,
                "status": it.status.value,
                "reason": it.reason,
                "source": it.source.value,
            }
            for it in gated_items
        ],
        "missing": missing,
        "files_mentioned": split.files_mentioned,
    }


def persist_project_with_analysis(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    title: str,
    analysis: dict[str, Any],
) -> tuple[uuid.UUID, int]:
    """Atomically persist project, request message, analysis, and gated items."""
    import json

    project_id = uuid.uuid4()
    message_id = uuid.uuid4()
    analysis_id = uuid.uuid4()

    set_workspace_context(session, workspace_id)
    session.execute(
        text(
            """
            INSERT INTO projects (id, workspace_id, title, revision)
            VALUES (:id, :wid, :title, 1)
            """
        ),
        {"id": project_id, "wid": workspace_id, "title": title},
    )
    session.execute(
        text(
            """
            INSERT INTO messages (id, project_id, workspace_id, kind, body)
            VALUES (:id, :pid, :wid, 'REQUEST', :body)
            """
        ),
        {
            "id": message_id,
            "pid": project_id,
            "wid": workspace_id,
            "body": analysis["source_text"],
        },
    )
    session.execute(
        text(
            """
            INSERT INTO analyses (
                id, message_id, project_id, workspace_id,
                mode, model_id, rule_version, clauses, files_mentioned
            )
            VALUES (
                :id, :mid, :pid, :wid,
                :mode, :model_id, :rule_version,
                CAST(:clauses AS jsonb), CAST(:files AS jsonb)
            )
            """
        ),
        {
            "id": analysis_id,
            "mid": message_id,
            "pid": project_id,
            "wid": workspace_id,
            "mode": analysis["mode"],
            "model_id": analysis["model_id"],
            "rule_version": analysis["rule_version"],
            "clauses": json.dumps(analysis["clauses"]),
            "files": json.dumps(analysis["files_mentioned"]),
        },
    )
    for item in analysis["items"]:
        session.execute(
            text(
                """
                INSERT INTO items (
                    id, analysis_id, project_id, workspace_id, clause_no, slot,
                    polarity, start_cp, end_cp, status, reason, source
                )
                VALUES (
                    :id, :aid, :pid, :wid, :clause_no, :slot,
                    :polarity, :start_cp, :end_cp, :status, :reason, :source
                )
                """
            ),
            {
                "id": uuid.UUID(item["id"]),
                "aid": analysis_id,
                "pid": project_id,
                "wid": workspace_id,
                "clause_no": item["clause_id"],
                "slot": item["slot"],
                "polarity": item["polarity"],
                "start_cp": item["start"],
                "end_cp": item["end"],
                "status": item["status"],
                "reason": item["reason"],
                "source": item["source"],
            },
        )
    record_event(session, "analysis_completed", workspace_id)
    if analysis["mode"] == "rules":
        record_event(session, "rules_mode_used", workspace_id)

    from briefready.services.projects import seed_checklist_from_confirmed_items

    seed_checklist_from_confirmed_items(
        session,
        workspace_id=workspace_id,
        project_id=project_id,
        items=analysis["items"],
    )
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    session.commit()
    return project_id, 1


def load_project_detail(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
) -> dict[str, Any] | None:
    set_workspace_context(session, workspace_id)
    proj = (
        session.execute(
            text("SELECT id, title, revision, updated_at FROM projects WHERE id = :pid"),
            {"pid": project_id},
        )
        .mappings()
        .first()
    )
    if not proj:
        return None

    msg = (
        session.execute(
            text(
                "SELECT id, kind, body, created_at FROM messages "
                "WHERE project_id = :pid ORDER BY created_at ASC LIMIT 1"
            ),
            {"pid": project_id},
        )
        .mappings()
        .first()
    )
    analysis_row = None
    items_rows: list[Any] = []
    if msg:
        analysis_row = (
            session.execute(
                text(
                    """
                SELECT id, mode, model_id, rule_version, clauses, files_mentioned
                FROM analyses WHERE message_id = :mid LIMIT 1
                """
                ),
                {"mid": msg["id"]},
            )
            .mappings()
            .first()
        )
        if analysis_row:
            items_rows = list(
                session.execute(
                    text(
                        """
                        SELECT id, clause_no, slot, polarity, start_cp, end_cp,
                               status, reason, source
                        FROM items
                        WHERE analysis_id = :aid
                        ORDER BY clause_no ASC, start_cp ASC
                        """
                    ),
                    {"aid": analysis_row["id"]},
                ).mappings()
            )

    source_text = str(msg["body"]) if msg else ""
    formatted_items = [
        {
            "id": str(r["id"]),
            "clause_id": int(r["clause_no"]),
            "slot": str(r["slot"]),
            "polarity": str(r["polarity"]),
            "quote": source_text[int(r["start_cp"]) : int(r["end_cp"])],
            "start": int(r["start_cp"]),
            "end": int(r["end_cp"]),
            "status": str(r["status"]),
            "reason": r["reason"],
            "source": str(r["source"]),
        }
        for r in items_rows
    ]
    covered_slots = [it["slot"] for it in formatted_items]
    missing = compute_missing_slots(source_text, covered_slots, mentioned_slots=covered_slots)

    return {
        "id": str(proj["id"]),
        "title": str(proj["title"]),
        "revision": int(proj["revision"]),
        "updated_at": proj["updated_at"].isoformat(),
        "state": "draft",
        "analysis": {
            "source_text": source_text,
            "mode": str(analysis_row["mode"]) if analysis_row else "rules",
            "model_id": str(analysis_row["model_id"]) if analysis_row else "none",
            "rule_version": str(analysis_row["rule_version"]) if analysis_row else RULE_VERSION,
            "clauses": list(analysis_row["clauses"]) if analysis_row else [],
            "items": formatted_items,
            "missing": missing,
            "files_mentioned": list(analysis_row["files_mentioned"]) if analysis_row else [],
        },
    }
