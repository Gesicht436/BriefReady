from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from briefready.adapters.llm import LLMAdapter
from briefready.config import Settings
from briefready.db.repositories import (
    check_and_increment_daily_global_cap,
    is_daily_global_cap_reached,
    record_audit,
    record_event,
)
from briefready.db.session import set_workspace_context
from briefready.domain import (
    RULE_VERSION,
    ItemSource,
    Polarity,
    Status,
    compute_missing_slots,
    evaluate_claims,
    normalize_text,
    split_clauses,
)
from briefready.domain.questions import (
    evaluate_typed_answer,
    find_contradicted_item_ids,
    sanitize_options,
    static_question_for_slot,
    unresolved_slots_in_order,
)
from briefready.security import generate_secret_token, hash_secret
from briefready.services.projects import NotFoundError, RevisionConflictError, load_full_project


class LinkGoneError(Exception):
    """Raised when a client link is expired, revoked, or already consumed (HTTP 410)."""


class IdempotencyConflictError(Exception):
    """Raised when Idempotency-Key is reused with a different payload (HTTP 409)."""


class ValidationDomainError(Exception):
    """Raised on domain validation errors (HTTP 422)."""


def _payload_digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def draft_questions_for_project(
    *,
    session_factory: Any,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    expected_revision: int,
    settings: Settings,
    llm_adapter: LLMAdapter,
) -> list[dict[str, Any]]:
    """Load unresolved slots, draft questions outside DB transaction, then persist."""
    with session_factory() as s:
        proj = load_full_project(s, workspace_id=workspace_id, project_id=project_id)
        if not proj:
            raise NotFoundError("Project not found.")
        if proj["revision"] != expected_revision:
            raise RevisionConflictError("Project was updated elsewhere. Reload and retry.")

        active_items = [
            it
            for it in proj["analysis"]["items"]
            if not it["rejected"] and not it["clause_excluded"]
        ]
        unclear_slots = [it["slot"] for it in active_items if it["status"] == "UNCLEAR"]
        missing_slots = list(proj["analysis"]["missing"])
        ordered_slots = unresolved_slots_in_order(missing_slots, unclear_slots)

        quote_by_slot: dict[str, str | None] = {}
        for slot in ordered_slots:
            match = next(
                (
                    it["quote"]
                    for it in active_items
                    if it["slot"] == slot and it["status"] == "UNCLEAR"
                ),
                None,
            )
            quote_by_slot[slot] = match

    slots_with_quotes = [(slot, quote_by_slot[slot]) for slot in ordered_slots]

    use_static = False
    if settings.ai_mode in {"prototype", "live"} and slots_with_quotes:
        with session_factory() as s:
            if is_daily_global_cap_reached(
                s, "global_model_calls", cap=settings.daily_global_model_call_cap
            ) or (
                llm_adapter.is_configured()
                and not check_and_increment_daily_global_cap(
                    s, "global_model_calls", cap=settings.daily_global_model_call_cap
                )
            ):
                use_static = True

    if use_static or not slots_with_quotes:
        raw_drafted: list[dict[str, object]] = []
        for rank, (slot, q) in enumerate(slots_with_quotes):
            dq = static_question_for_slot(slot, rank=rank, client_quote=q)
            raw_drafted.append(
                {
                    "slot": dq.slot,
                    "body": dq.body,
                    "options": [
                        {
                            "id": o.id,
                            "label": o.label,
                            "concrete": o.concrete,
                            "visual_key": o.visual_key,
                        }
                        for o in dq.options
                    ],
                }
            )
    else:
        raw_drafted, _model_id = await llm_adapter.draft_questions(slots_with_quotes)

    # Index drafted output by slot and fall back per slot if LLM skipped any or gave <2 options
    raw_by_slot = {str(q.get("slot")): q for q in raw_drafted if isinstance(q.get("slot"), str)}
    final_questions: list[dict[str, Any]] = []

    with session_factory() as s:
        set_workspace_context(s, workspace_id)
        # Re-check revision and replace only unapproved draft questions
        updated_rev = s.execute(
            text(
                "UPDATE projects SET revision = revision + 1, updated_at = now() "
                "WHERE id = :pid AND revision = :rev RETURNING revision"
            ),
            {"pid": project_id, "rev": expected_revision},
        ).scalar_one_or_none()
        if updated_rev is None:
            raise RevisionConflictError("Project was updated elsewhere. Reload and retry.")

        existing_rows = list(
            s.execute(
                text("SELECT slot, approved FROM questions WHERE project_id = :pid"),
                {"pid": project_id},
            ).mappings()
        )
        approved_slots = {str(r["slot"]) for r in existing_rows if r["approved"]}

        # Remove old unapproved drafts for slots we are regenerating
        s.execute(
            text("DELETE FROM questions WHERE project_id = :pid AND approved = false"),
            {"pid": project_id},
        )

        for rank, slot in enumerate(ordered_slots):
            if slot in approved_slots:
                continue
            cand = raw_by_slot.get(slot)
            opts_raw = cand.get("options") if cand else None
            sanitized = sanitize_options(list(opts_raw)) if isinstance(opts_raw, list) else []
            fallback = static_question_for_slot(slot, rank=rank, client_quote=quote_by_slot[slot])
            clean_cand_body = (
                normalize_text(str(cand["body"])).strip()[:400]
                if cand and isinstance(cand.get("body"), str)
                else ""
            )
            body_text = clean_cand_body or fallback.body
            options_final = sanitized if len(sanitized) >= 2 else fallback.options
            opts_json = [
                {
                    "id": o.id,
                    "label": o.label,
                    "concrete": o.concrete,
                    "visual_key": o.visual_key,
                }
                for o in options_final
            ]
            qid = uuid.uuid4()
            s.execute(
                text(
                    """
                    INSERT INTO questions (
                        id, project_id, workspace_id, slot, body, rank, options, approved, revision
                    )
                    VALUES (:id, :pid, :wid, :slot, :body, :rank, CAST(:opts AS jsonb), false, 1)
                    """
                ),
                {
                    "id": qid,
                    "pid": project_id,
                    "wid": workspace_id,
                    "slot": slot,
                    "body": body_text,
                    "rank": rank,
                    "opts": json.dumps(opts_json),
                },
            )

        record_event(s, "questions_drafted", workspace_id)
        s.execute(
            text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
            {"id": workspace_id},
        )

        # Read BEFORE commit so transaction-local RLS app.workspace_id remains active
        all_rows = list(
            s.execute(
                text(
                    """
                    SELECT id, slot, body, rank, options, approved, revision
                    FROM questions WHERE project_id = :pid
                    ORDER BY rank ASC, created_at ASC
                    """
                ),
                {"pid": project_id},
            ).mappings()
        )
        s.commit()
        for r in all_rows:
            final_questions.append(
                {
                    "id": str(r["id"]),
                    "slot": str(r["slot"]),
                    "text": str(r["body"]),
                    "rank": int(r["rank"]),
                    "options": list(r["options"]),
                    "approved": bool(r["approved"]),
                    "revision": int(r["revision"]),
                }
            )
    return final_questions


def add_custom_question(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    slot: str,
    body: str,
    raw_options: list[dict[str, object]],
    max_questions: int = 50,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    exists = session.execute(
        text("SELECT 1 FROM projects WHERE id = :pid"), {"pid": project_id}
    ).first()
    if not exists:
        raise NotFoundError("Project not found.")

    q_count = int(
        session.execute(
            text("SELECT count(*) FROM questions WHERE project_id = :pid"),
            {"pid": project_id},
        ).scalar_one()
    )
    if q_count >= max_questions:
        raise ValidationDomainError(f"Question limit reached ({max_questions} per project).")

    clean_body = normalize_text(body).strip()
    if not clean_body:
        raise ValidationDomainError("Question text cannot be empty.")

    sanitized = sanitize_options(raw_options)
    if len(sanitized) < 2:
        raise ValidationDomainError("Provide at least 2 distinct options.")

    max_rank = session.execute(
        text("SELECT COALESCE(MAX(rank), -1) FROM questions WHERE project_id = :pid"),
        {"pid": project_id},
    ).scalar_one()
    rank = int(max_rank) + 1
    qid = uuid.uuid4()
    opts_json = [
        {"id": o.id, "label": o.label, "concrete": o.concrete, "visual_key": o.visual_key}
        for o in sanitized
    ]
    session.execute(
        text(
            """
            INSERT INTO questions (
                id, project_id, workspace_id, slot, body, rank, options, approved, revision
            )
            VALUES (:id, :pid, :wid, :slot, :body, :rank, CAST(:opts AS jsonb), false, 1)
            """
        ),
        {
            "id": qid,
            "pid": project_id,
            "wid": workspace_id,
            "slot": slot,
            "body": clean_body,
            "rank": rank,
            "opts": json.dumps(opts_json),
        },
    )
    session.execute(
        text("UPDATE projects SET updated_at = now() WHERE id = :pid"), {"pid": project_id}
    )
    session.commit()
    return {
        "id": str(qid),
        "slot": slot,
        "text": clean_body,
        "rank": rank,
        "options": opts_json,
        "approved": False,
        "revision": 1,
    }


def update_question(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    question_id: uuid.UUID,
    expected_revision: int,
    body: str | None = None,
    raw_options: list[dict[str, object]] | None = None,
    approved: bool | None = None,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    curr = (
        session.execute(
            text(
                """
            SELECT id, project_id, slot, body, rank, options, approved, revision
            FROM questions WHERE id = :qid
            """
            ),
            {"qid": question_id},
        )
        .mappings()
        .first()
    )
    if not curr:
        raise NotFoundError("Question not found.")

    if body is None:
        new_body = curr["body"]
    else:
        new_body = normalize_text(body).strip()
        if not new_body:
            raise ValidationDomainError("Question text cannot be empty.")
    if raw_options is not None:
        sanitized = sanitize_options(raw_options)
        if len(sanitized) < 2:
            raise ValidationDomainError("Provide at least 2 distinct options.")
        new_opts: list[dict[str, Any]] = [
            {"id": o.id, "label": o.label, "concrete": o.concrete, "visual_key": o.visual_key}
            for o in sanitized
        ]
    else:
        new_opts = list(curr["options"])

    new_approved = curr["approved"] if approved is None else approved

    updated = (
        session.execute(
            text(
                """
            UPDATE questions
            SET body = :body, options = CAST(:opts AS jsonb),
                approved = :approved, revision = revision + 1
            WHERE id = :qid AND revision = :rev
            RETURNING id, slot, body, rank, options, approved, revision
            """
            ),
            {
                "qid": question_id,
                "rev": expected_revision,
                "body": new_body,
                "opts": json.dumps(new_opts),
                "approved": new_approved,
            },
        )
        .mappings()
        .first()
    )
    if not updated:
        raise RevisionConflictError("Question was updated elsewhere. Reload and retry.")

    record_event(session, "question_edited", workspace_id)
    session.execute(
        text("UPDATE projects SET updated_at = now() WHERE id = :pid"),
        {"pid": curr["project_id"]},
    )
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    session.commit()
    return {
        "id": str(updated["id"]),
        "slot": str(updated["slot"]),
        "text": str(updated["body"]),
        "rank": int(updated["rank"]),
        "options": list(updated["options"]),
        "approved": bool(updated["approved"]),
        "revision": int(updated["revision"]),
    }


def delete_question(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    question_id: uuid.UUID,
) -> None:
    set_workspace_context(session, workspace_id)
    deleted = session.execute(
        text("DELETE FROM questions WHERE id = :qid RETURNING id"),
        {"qid": question_id},
    ).scalar_one_or_none()
    if deleted is None:
        raise NotFoundError("Question not found.")
    session.commit()


def create_answer_link(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    question_ids: list[uuid.UUID] | None,
    origin: str,
) -> dict[str, Any]:
    """Freeze approved questions into a single open ANSWER link (revokes prior open link)."""
    set_workspace_context(session, workspace_id)
    exists = session.execute(
        text("SELECT 1 FROM projects WHERE id = :pid"), {"pid": project_id}
    ).first()
    if not exists:
        raise NotFoundError("Project not found.")

    rows = list(
        session.execute(
            text(
                """
                SELECT id, slot, body, rank, options, approved
                FROM questions
                WHERE project_id = :pid AND approved = true
                ORDER BY rank ASC, created_at ASC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    if question_ids:
        wanted = {str(q) for q in question_ids}
        rows = [r for r in rows if str(r["id"]) in wanted]
    if not rows:
        raise ValidationDomainError("Approve at least one question before creating a client link.")

    frozen_questions = [
        {
            "id": str(r["id"]),
            "slot": str(r["slot"]),
            "text": str(r["body"]),
            "rank": int(r["rank"]),
            "options": list(r["options"]),
        }
        for r in rows
    ]

    # Atomically revoke any existing open ANSWER link for this project
    session.execute(
        text(
            """
            UPDATE links SET revoked_at = now()
            WHERE project_id = :pid AND purpose = 'ANSWER'
              AND revoked_at IS NULL AND consumed_at IS NULL
            """
        ),
        {"pid": project_id},
    )

    raw_token = generate_secret_token()
    link_id = uuid.uuid4()
    expires_at = datetime.now(UTC) + timedelta(days=30)

    session.execute(
        text(
            """
            INSERT INTO links (
                id, token_hash, purpose, project_id, workspace_id,
                scope_version_id, questions, expires_at
            )
            VALUES (
                :id, :th, 'ANSWER', :pid, :wid,
                NULL, CAST(:qs AS jsonb), :exp
            )
            """
        ),
        {
            "id": link_id,
            "th": hash_secret(raw_token),
            "pid": project_id,
            "wid": workspace_id,
            "qs": json.dumps(frozen_questions),
            "exp": expires_at,
        },
    )
    record_audit(session, "answer_link_created", "freelancer", workspace_id)
    record_event(session, "link_created", workspace_id)
    session.execute(
        text("UPDATE projects SET updated_at = now() WHERE id = :pid"), {"pid": project_id}
    )
    session.commit()
    return {
        "id": str(link_id),
        "url": f"{origin.rstrip('/')}/c#{raw_token}",
        "expires_at": expires_at.isoformat(),
        "question_count": len(frozen_questions),
    }


def update_link_expiry(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    link_id: uuid.UUID,
    expires_at: datetime,
) -> dict[str, Any]:
    if expires_at.tzinfo is None or expires_at.utcoffset() is None:
        raise ValidationDomainError("Expiry timestamp must include a timezone offset.")
    exp_utc = expires_at.astimezone(UTC)
    now_utc = datetime.now(UTC)
    if exp_utc > now_utc + timedelta(days=30, minutes=5):
        raise ValidationDomainError("Link expiry cannot be more than 30 days from now.")
    if exp_utc < now_utc - timedelta(days=365):
        raise ValidationDomainError("Link expiry timestamp is too far in the past.")
    set_workspace_context(session, workspace_id)
    row = (
        session.execute(
            text(
                """
            UPDATE links SET expires_at = :exp
            WHERE id = :lid AND revoked_at IS NULL AND consumed_at IS NULL
            RETURNING id, purpose, project_id, expires_at, revoked_at, consumed_at
            """
            ),
            {"lid": link_id, "exp": exp_utc},
        )
        .mappings()
        .first()
    )
    if not row:
        raise NotFoundError("Active link not found.")
    session.commit()
    return {
        "id": str(row["id"]),
        "purpose": str(row["purpose"]),
        "expires_at": row["expires_at"].isoformat(),
        "revoked_at": row["revoked_at"].isoformat() if row["revoked_at"] else None,
        "consumed_at": row["consumed_at"].isoformat() if row["consumed_at"] else None,
    }


def revoke_link(session: Session, *, workspace_id: uuid.UUID, link_id: uuid.UUID) -> None:
    set_workspace_context(session, workspace_id)
    row = session.execute(
        text("UPDATE links SET revoked_at = now() WHERE id = :lid RETURNING id"),
        {"lid": link_id},
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Link not found.")
    record_audit(session, "link_revoked", "freelancer", workspace_id)
    session.commit()


def _lookup_answer_link(session: Session, raw_token: str) -> dict[str, Any]:
    row = (
        session.execute(
            text(
                """
            SELECT id, purpose, project_id, workspace_id, scope_version_id,
                   questions, expires_at, revoked_at, consumed_at,
                   idempotency_key, payload_hash, receipt_id
            FROM lookup_link_by_hash(:h)
            """
            ),
            {"h": hash_secret(raw_token)},
        )
        .mappings()
        .first()
    )
    if not row or str(row["purpose"]) != "ANSWER":
        raise LinkGoneError("This link is invalid, expired, or has been revoked.")
    if row["revoked_at"] is not None:
        raise LinkGoneError("This link has been revoked by the freelancer.")
    exp: datetime = row["expires_at"]
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=UTC)
    if exp <= datetime.now(UTC):
        raise LinkGoneError("This link has expired. Ask the freelancer for a fresh link.")
    return dict(row)


def get_client_answers_view(session: Session, *, raw_token: str) -> dict[str, Any]:
    link = _lookup_answer_link(session, raw_token)
    if link["consumed_at"] is not None:
        raise LinkGoneError("Answers have already been submitted using this link.")

    set_workspace_context(session, link["workspace_id"])
    proj = (
        session.execute(
            text("SELECT title FROM projects WHERE id = :pid"),
            {"pid": link["project_id"]},
        )
        .mappings()
        .first()
    )
    if not proj:
        raise LinkGoneError("This project is no longer available.")

    return {
        "project_title": str(proj["title"]),
        "expires_at": link["expires_at"].isoformat(),
        "questions": list(link["questions"] or []),
        "notice": (
            "BriefReady stores your answers privately for this project only, checks typed text "
            "with deterministic rules (no AI runs on client answers), and deletes idle workspaces "
            "after 30 days. Identity is not verified — anyone holding this link can submit once. "
            "Download the receipt PDF afterwards to keep a copy."
        ),
    }


def submit_client_answers(
    session: Session,
    *,
    raw_token: str,
    idempotency_key: str,
    submitted_answers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Atomically consume answer link, persist answers/messages/items, handle contradictions."""
    link = _lookup_answer_link(session, raw_token)
    workspace_id: uuid.UUID = link["workspace_id"]
    project_id: uuid.UUID = link["project_id"]
    link_id: uuid.UUID = link["id"]
    frozen_questions: list[dict[str, Any]] = list(link["questions"] or [])

    digest = _payload_digest({"answers": submitted_answers})
    set_workspace_context(session, workspace_id)

    # Idempotency check if already consumed
    if link["consumed_at"] is not None:
        if link["idempotency_key"] == idempotency_key and link["payload_hash"] == digest:
            existing_proj = (
                session.execute(
                    text("SELECT title FROM projects WHERE id = :pid"), {"pid": project_id}
                )
                .mappings()
                .first()
            )
            return {
                "receipt_id": str(link["receipt_id"]),
                "submitted_at": link["consumed_at"].isoformat(),
                "project_title": str(existing_proj["title"]) if existing_proj else "",
                "answers": _build_receipt_answers(frozen_questions, submitted_answers),
            }
        if link["idempotency_key"] == idempotency_key:
            raise IdempotencyConflictError("Idempotency-Key reused with different payload.")
        raise LinkGoneError("Answers have already been submitted using this link.")

    q_by_id = {str(q["id"]): q for q in frozen_questions}
    seen_qids: set[str] = set()
    ans_by_qid: dict[str, dict[str, Any]] = {}
    for a in submitted_answers:
        aqid = str(a["question_id"])
        if aqid not in q_by_id:
            raise ValidationDomainError("Unknown question_id in submission.")
        if aqid in seen_qids:
            raise ValidationDomainError("Duplicate question_id in submission.")
        seen_qids.add(aqid)
        ans_by_qid[aqid] = a

    # Require explicit selection for every frozen question
    for qid in q_by_id:
        if qid not in ans_by_qid:
            raise ValidationDomainError("Please answer every question (or pick Not sure).")

    # Gather existing ACTIVE Confirmed items for contradiction check (respecting item_events)
    event_rows = list(
        session.execute(
            text(
                "SELECT item_id, action, slot, user_text FROM item_events "
                "WHERE project_id = :pid ORDER BY created_at ASC, id ASC"
            ),
            {"pid": project_id},
        ).mappings()
    )
    rejected_ids: set[str] = set()
    excluded_clauses: set[int] = set()
    for ev in event_rows:
        act = str(ev["action"])
        if act == "EXCLUDE_CLAUSE" and ev["slot"] is not None:
            try:
                cno = int(str(ev["slot"]))
                if str(ev["user_text"]) == "excluded":
                    excluded_clauses.add(cno)
                else:
                    excluded_clauses.discard(cno)
            except ValueError:
                pass
        elif ev["item_id"] is not None:
            ev_iid = str(ev["item_id"])
            if act == "REJECT":
                rejected_ids.add(ev_iid)
            elif act == "RESTORE":
                rejected_ids.discard(ev_iid)

    existing_confirmed_rows = list(
        session.execute(
            text(
                """
                SELECT i.id, i.clause_no, i.slot, i.polarity, i.start_cp, i.end_cp, i.source, m.body
                FROM items i
                JOIN analyses a ON a.id = i.analysis_id
                JOIN messages m ON m.id = a.message_id
                WHERE i.project_id = :pid AND i.status = 'CONFIRMED'
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    existing_confirmed: list[dict[str, object]] = [
        {
            "id": str(r["id"]),
            "slot": str(r["slot"]),
            "polarity": str(r["polarity"]),
            "quote": str(r["body"])[int(r["start_cp"]) : int(r["end_cp"])],
        }
        for r in existing_confirmed_rows
        if str(r["id"]) not in rejected_ids
        and not (str(r["source"]) == "CLIENT_MESSAGE" and int(r["clause_no"]) in excluded_clauses)
    ]

    receipt_id = uuid.uuid4()
    now_res = session.execute(
        text(
            """
            UPDATE links
            SET consumed_at = now(), idempotency_key = :ikey,
                payload_hash = :ph, receipt_id = :rid
            WHERE id = :lid AND consumed_at IS NULL AND revoked_at IS NULL
            RETURNING consumed_at
            """
        ),
        {"lid": link_id, "ikey": idempotency_key, "ph": digest, "rid": receipt_id},
    ).scalar_one_or_none()
    if now_res is None:
        raise LinkGoneError("Answers have already been submitted using this link.")

    submitted_at: datetime = now_res
    receipt_answers: list[dict[str, Any]] = []

    for q in frozen_questions:
        qid = str(q["id"])
        slot = str(q["slot"])
        ans = ans_by_qid[qid]
        kind = str(ans["kind"])
        option_id = ans.get("option_id")
        typed_text = str(ans.get("text") or "").strip()

        message_id: uuid.UUID | None = None
        new_items_to_insert: list[tuple[str, int, int, str, str | None, str]] = []

        if kind == "OPTION":
            opt = next((o for o in q["options"] if str(o["id"]) == str(option_id)), None)
            if opt is None:
                raise ValidationDomainError("Selected option does not match this question.")
            label = str(opt["label"])
            is_concrete = bool(opt.get("concrete", False))
            message_id = uuid.uuid4()
            analysis_id = uuid.uuid4()
            session.execute(
                text(
                    "INSERT INTO messages (id, project_id, workspace_id, kind, body) "
                    "VALUES (:id, :pid, :wid, 'LINK_ANSWER', :body)"
                ),
                {"id": message_id, "pid": project_id, "wid": workspace_id, "body": label},
            )
            session.execute(
                text(
                    "INSERT INTO analyses (id, message_id, project_id, workspace_id, "
                    "mode, model_id, rule_version, clauses, files_mentioned) "
                    "VALUES (:id, :mid, :pid, :wid, 'rules', 'client-link-option', "
                    ":rv, '[]'::jsonb, '[]'::jsonb)"
                ),
                {
                    "id": analysis_id,
                    "mid": message_id,
                    "pid": project_id,
                    "wid": workspace_id,
                    "rv": RULE_VERSION,
                },
            )
            status_val = "CONFIRMED" if is_concrete else "UNCLEAR"
            reason_val = None if is_concrete else "Open or flexible option chosen"
            contradicted = (
                find_contradicted_item_ids(slot, label, Polarity.INCLUDE, existing_confirmed)
                if is_concrete
                else []
            )
            if contradicted:
                status_val = "UNCLEAR"
                reason_val = "Contradicts an earlier confirmed client statement"
                _mark_items_contradicted(session, contradicted)

            new_items_to_insert.append(
                ("INCLUDE", 0, len(label), status_val, reason_val, "CLIENT_LINK")
            )
            for pol, sc, ec, st, rs, src in new_items_to_insert:
                session.execute(
                    text(
                        """
                        INSERT INTO items (
                            id, analysis_id, project_id, workspace_id, clause_no, slot,
                            polarity, start_cp, end_cp, status, reason, source
                        )
                        VALUES (
                            :id, :aid, :pid, :wid, 1, :slot,
                            :pol, :sc, :ec, :st, :rs, :src
                        )
                        """
                    ),
                    {
                        "id": uuid.uuid4(),
                        "aid": analysis_id,
                        "pid": project_id,
                        "wid": workspace_id,
                        "slot": slot,
                        "pol": pol,
                        "sc": sc,
                        "ec": ec,
                        "st": st,
                        "rs": rs,
                        "src": src,
                    },
                )
            receipt_answers.append(
                {"question_id": qid, "question": str(q["text"]), "kind": kind, "answer": label}
            )

        elif kind == "TEXT":
            cleaned_typed = normalize_text(typed_text).strip()
            if not cleaned_typed or len(cleaned_typed) > 500:
                raise ValidationDomainError("Typed answer must be between 1 and 500 characters.")
            norm_text, gated_items = evaluate_typed_answer(slot, cleaned_typed)
            message_id = uuid.uuid4()
            analysis_id = uuid.uuid4()
            session.execute(
                text(
                    "INSERT INTO messages (id, project_id, workspace_id, kind, body) "
                    "VALUES (:id, :pid, :wid, 'LINK_ANSWER', :body)"
                ),
                {"id": message_id, "pid": project_id, "wid": workspace_id, "body": norm_text},
            )
            session.execute(
                text(
                    "INSERT INTO analyses (id, message_id, project_id, workspace_id, "
                    "mode, model_id, rule_version, clauses, files_mentioned) "
                    "VALUES (:id, :mid, :pid, :wid, 'rules', 'client-link-typed', "
                    ":rv, '[]'::jsonb, '[]'::jsonb)"
                ),
                {
                    "id": analysis_id,
                    "mid": message_id,
                    "pid": project_id,
                    "wid": workspace_id,
                    "rv": RULE_VERSION,
                },
            )
            for it in gated_items:
                st_val = it.status.value
                rs_val = it.reason
                if it.status == Status.CONFIRMED:
                    contradicted = find_contradicted_item_ids(
                        slot, it.quote, it.polarity, existing_confirmed
                    )
                    if contradicted:
                        st_val = "UNCLEAR"
                        rs_val = "Contradicts an earlier confirmed client statement"
                        _mark_items_contradicted(session, contradicted)
                session.execute(
                    text(
                        """
                        INSERT INTO items (
                            id, analysis_id, project_id, workspace_id, clause_no, slot,
                            polarity, start_cp, end_cp, status, reason, source
                        )
                        VALUES (
                            :id, :aid, :pid, :wid, :cno, :slot,
                            :pol, :sc, :ec, :st, :rs, 'CLIENT_LINK'
                        )
                        """
                    ),
                    {
                        "id": uuid.uuid4(),
                        "aid": analysis_id,
                        "pid": project_id,
                        "wid": workspace_id,
                        "cno": it.clause_id,
                        "slot": slot,
                        "pol": it.polarity.value,
                        "sc": it.start,
                        "ec": it.end,
                        "st": st_val,
                        "rs": rs_val,
                    },
                )
            receipt_answers.append(
                {
                    "question_id": qid,
                    "question": str(q["text"]),
                    "kind": kind,
                    "answer": norm_text,
                }
            )
        else:  # NOT_SURE -> unchanged
            receipt_answers.append(
                {
                    "question_id": qid,
                    "question": str(q["text"]),
                    "kind": "NOT_SURE",
                    "answer": "Not sure (To be confirmed)",
                }
            )

        session.execute(
            text(
                """
                INSERT INTO answers (
                    link_id, question_id, workspace_id, message_id, kind, option_id
                )
                VALUES (:lid, :qid, :wid, :mid, :kind, :oid)
                """
            ),
            {
                "lid": link_id,
                "qid": uuid.UUID(qid),
                "wid": workspace_id,
                "mid": message_id,
                "kind": kind,
                "oid": str(option_id) if option_id else None,
            },
        )

    record_audit(session, "answer_link_used", "client", workspace_id)
    record_event(session, "answers_submitted", workspace_id)
    session.execute(
        text("UPDATE projects SET updated_at = now(), revision = revision + 1 WHERE id = :pid"),
        {"pid": project_id},
    )
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    proj_row = (
        session.execute(text("SELECT title FROM projects WHERE id = :pid"), {"pid": project_id})
        .mappings()
        .first()
    )
    session.commit()
    return {
        "receipt_id": str(receipt_id),
        "submitted_at": submitted_at.isoformat(),
        "project_title": str(proj_row["title"]) if proj_row else "",
        "answers": receipt_answers,
    }


def _mark_items_contradicted(session: Session, item_ids: list[str]) -> None:
    for iid in item_ids:
        session.execute(
            text(
                "UPDATE items SET status = 'UNCLEAR', "
                "reason = 'Contradicts an earlier confirmed client statement' "
                "WHERE id = :iid"
            ),
            {"iid": uuid.UUID(iid)},
        )


def _build_receipt_answers(
    frozen_questions: list[dict[str, Any]],
    submitted_answers: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_qid = {str(a["question_id"]): a for a in submitted_answers}
    out: list[dict[str, Any]] = []
    for q in frozen_questions:
        qid = str(q["id"])
        ans = by_qid.get(qid, {"kind": "NOT_SURE"})
        kind = str(ans["kind"])
        if kind == "OPTION":
            opt = next((o for o in q["options"] if str(o["id"]) == str(ans.get("option_id"))), None)
            label = str(opt["label"]) if opt else ""
        elif kind == "TEXT":
            label = str(ans.get("text") or "").strip()
        else:
            label = "Not sure (To be confirmed)"
        out.append({"question_id": qid, "question": str(q["text"]), "kind": kind, "answer": label})
    return out


async def ingest_pasted_reply(
    *,
    session_factory: Any,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    raw_text: str,
    expected_revision: int,
    settings: Settings,
    llm_adapter: LLMAdapter,
    kind: str = "REPLY",
) -> dict[str, Any]:
    """Run a pasted REPLY or FOLLOWUP through the gate, diff against locked scope, and draft Qs."""
    from briefready.services.stage5 import classify_and_insert_changes

    if kind not in {"REPLY", "FOLLOWUP"}:
        raise ValidationDomainError("Message kind must be REPLY or FOLLOWUP.")

    normalized = normalize_text(raw_text)
    if not normalized.strip():
        raise ValidationDomainError("Reply text cannot be empty.")

    with session_factory() as s:
        set_workspace_context(s, workspace_id)
        exists = s.execute(
            text("SELECT 1 FROM projects WHERE id = :pid"), {"pid": project_id}
        ).first()
        if not exists:
            raise NotFoundError("Project not found.")
        msg_count = int(
            s.execute(
                text("SELECT count(*) FROM messages WHERE project_id = :pid"),
                {"pid": project_id},
            ).scalar_one()
        )
        if msg_count >= settings.max_messages_per_project:
            raise ValidationDomainError(
                f"Message limit reached ({settings.max_messages_per_project} per project)."
            )

    split = split_clauses(normalized)
    use_rules_cap = False
    if settings.ai_mode in {"prototype", "live"}:
        with session_factory() as s:
            if is_daily_global_cap_reached(
                s,
                "global_model_calls",
                cap=settings.daily_global_model_call_cap,
            ) or (
                llm_adapter.is_configured()
                and not check_and_increment_daily_global_cap(
                    s,
                    "global_model_calls",
                    cap=settings.daily_global_model_call_cap,
                )
            ):
                use_rules_cap = True

    if use_rules_cap:
        from briefready.domain import rules_fallback

        raw_claims = rules_fallback.extract_rules_claims(split.clauses)
        proposal_mode = "rules"
        proposal_model_id = "daily-cap-fallback"
    else:
        proposal = await llm_adapter.extract_claims(split.clauses)
        raw_claims = proposal.claims
        proposal_mode = proposal.mode
        proposal_model_id = proposal.model_id

    gated, coverage = evaluate_claims(split.clauses, raw_claims, source=ItemSource.PASTED_REPLY)
    inserted_items: list[dict[str, Any]] = []
    has_locked_version = False

    with session_factory() as s:
        set_workspace_context(s, workspace_id)
        updated_rev = s.execute(
            text(
                "UPDATE projects SET revision = revision + 1, updated_at = now() "
                "WHERE id = :pid AND revision = :rev RETURNING revision"
            ),
            {"pid": project_id, "rev": expected_revision},
        ).scalar_one_or_none()
        if updated_rev is None:
            exists = s.execute(
                text("SELECT 1 FROM projects WHERE id = :pid"), {"pid": project_id}
            ).first()
            if not exists:
                raise NotFoundError("Project not found.")
            raise RevisionConflictError("Project was updated elsewhere. Reload and retry.")

        msg_id = uuid.uuid4()
        aid = uuid.uuid4()
        s.execute(
            text(
                "INSERT INTO messages (id, project_id, workspace_id, kind, body) "
                "VALUES (:id, :pid, :wid, :kind, :body)"
            ),
            {
                "id": msg_id,
                "pid": project_id,
                "wid": workspace_id,
                "kind": kind,
                "body": normalized,
            },
        )
        clauses_json = [
            {
                "id": c.id,
                "start": c.start,
                "end": c.end,
                "coverage": coverage[c.id].value,
                "is_quoted_reply": c.is_quoted_reply,
            }
            for c in split.clauses
        ]
        s.execute(
            text(
                """
                INSERT INTO analyses (
                    id, message_id, project_id, workspace_id,
                    mode, model_id, rule_version, clauses, files_mentioned
                )
                VALUES (
                    :id, :mid, :pid, :wid,
                    :mode, :model_id, :rv,
                    CAST(:clauses AS jsonb), CAST(:files AS jsonb)
                )
                """
            ),
            {
                "id": aid,
                "mid": msg_id,
                "pid": project_id,
                "wid": workspace_id,
                "mode": proposal_mode,
                "model_id": proposal_model_id,
                "rv": RULE_VERSION,
                "clauses": json.dumps(clauses_json),
                "files": json.dumps(split.files_mentioned),
            },
        )
        for it in gated:
            iid = uuid.uuid4()
            s.execute(
                text(
                    """
                    INSERT INTO items (
                        id, analysis_id, project_id, workspace_id, clause_no, slot,
                        polarity, start_cp, end_cp, status, reason, source
                    )
                    VALUES (
                        :id, :aid, :pid, :wid, :cno, :slot,
                        :pol, :sc, :ec, :st, :rs, 'PASTED_REPLY'
                    )
                    """
                ),
                {
                    "id": iid,
                    "aid": aid,
                    "pid": project_id,
                    "wid": workspace_id,
                    "cno": it.clause_id,
                    "slot": it.slot,
                    "pol": it.polarity.value,
                    "sc": it.start,
                    "ec": it.end,
                    "st": it.status.value,
                    "rs": it.reason,
                },
            )
            inserted_items.append(
                {
                    "id": str(iid),
                    "slot": it.slot,
                    "polarity": it.polarity.value,
                    "quote": it.quote,
                    "status": it.status.value,
                }
            )

        sv_exists = s.execute(
            text("SELECT 1 FROM scope_versions WHERE project_id = :pid LIMIT 1"),
            {"pid": project_id},
        ).first()
        has_locked_version = sv_exists is not None
        if has_locked_version:
            classify_and_insert_changes(
                s,
                workspace_id=workspace_id,
                project_id=project_id,
                inserted_items=inserted_items,
            )

        record_event(s, "analysis_completed", workspace_id)
        if proposal_mode == "rules":
            record_event(s, "rules_mode_used", workspace_id)
        s.execute(
            text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
            {"id": workspace_id},
        )
        s.commit()

    # Spec §5 (user choice A3): delegate question drafting for Unclear follow-up claims to AI
    # outside any DB transaction, creating unapproved drafts for the freelancer to review.
    unclear_slots_with_quotes: list[tuple[str, str | None]] = []
    if has_locked_version:
        seen_unclear_slots: set[str] = set()
        for it_d in inserted_items:
            if it_d["status"] == "UNCLEAR" and it_d["slot"] not in seen_unclear_slots:
                seen_unclear_slots.add(str(it_d["slot"]))
                unclear_slots_with_quotes.append((str(it_d["slot"]), str(it_d["quote"])))

    if unclear_slots_with_quotes:
        # Skip a second live LLM call if extraction already fell back to rules or cap was hit
        use_static_q = use_rules_cap or proposal_mode == "rules"
        if not use_static_q and settings.ai_mode in {"prototype", "live"}:
            with session_factory() as s:
                if is_daily_global_cap_reached(
                    s,
                    "global_model_calls",
                    cap=settings.daily_global_model_call_cap,
                ) or (
                    llm_adapter.is_configured()
                    and not check_and_increment_daily_global_cap(
                        s,
                        "global_model_calls",
                        cap=settings.daily_global_model_call_cap,
                    )
                ):
                    use_static_q = True

        if use_static_q:
            drafted_raw: list[dict[str, object]] = []
            for rank_i, (slot_k, q_txt) in enumerate(unclear_slots_with_quotes):
                dq = static_question_for_slot(slot_k, rank=rank_i, client_quote=q_txt)
                drafted_raw.append(
                    {
                        "slot": dq.slot,
                        "body": dq.body,
                        "options": [
                            {
                                "id": o.id,
                                "label": o.label,
                                "concrete": o.concrete,
                                "visual_key": o.visual_key,
                            }
                            for o in dq.options
                        ],
                    }
                )
        else:
            drafted_raw, _model_id = await llm_adapter.draft_questions(unclear_slots_with_quotes)

        raw_by_slot = {str(q.get("slot")): q for q in drafted_raw if isinstance(q.get("slot"), str)}
        with session_factory() as s:
            set_workspace_context(s, workspace_id)
            max_rank = int(
                s.execute(
                    text("SELECT COALESCE(MAX(rank), -1) FROM questions WHERE project_id = :pid"),
                    {"pid": project_id},
                ).scalar_one()
            )
            for idx, (slot_k, q_txt) in enumerate(unclear_slots_with_quotes):
                cand = raw_by_slot.get(slot_k)
                opts_raw = cand.get("options") if cand else None
                sanitized = sanitize_options(list(opts_raw)) if isinstance(opts_raw, list) else []
                fallback = static_question_for_slot(
                    slot_k, rank=max_rank + 1 + idx, client_quote=q_txt
                )
                clean_cand_body = (
                    normalize_text(str(cand["body"])).strip()[:400]
                    if cand and isinstance(cand.get("body"), str)
                    else ""
                )
                body_text = clean_cand_body or fallback.body
                options_final = sanitized if len(sanitized) >= 2 else fallback.options
                opts_json = [
                    {
                        "id": o.id,
                        "label": o.label,
                        "concrete": o.concrete,
                        "visual_key": o.visual_key,
                    }
                    for o in options_final
                ]
                s.execute(
                    text(
                        """
                        INSERT INTO questions (
                            id, project_id, workspace_id, slot, body, rank,
                            options, approved, revision
                        )
                        VALUES (
                            :id, :pid, :wid, :slot, :body, :rank,
                            CAST(:opts AS jsonb), false, 1
                        )
                        """
                    ),
                    {
                        "id": uuid.uuid4(),
                        "pid": project_id,
                        "wid": workspace_id,
                        "slot": slot_k,
                        "body": body_text,
                        "rank": max_rank + 1 + idx,
                        "opts": json.dumps(opts_json),
                    },
                )
            record_event(s, "questions_drafted", workspace_id)
            s.commit()

    with session_factory() as s:
        _ = compute_missing_slots(normalized, [it.slot for it in gated])
        full = load_full_project(s, workspace_id=workspace_id, project_id=project_id)
        assert full is not None
        return full
