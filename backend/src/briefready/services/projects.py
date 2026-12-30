from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from briefready.db.repositories import record_event
from briefready.db.session import set_workspace_context
from briefready.domain import RULE_VERSION, compute_missing_slots
from briefready.domain.slots import SLOT_ORDER

_VALID_SLOTS = frozenset(SLOT_ORDER)
_CHECKLIST_SLOTS = frozenset({"deliverables", "pages", "features"})


class RevisionConflictError(Exception):
    """Raised when optimistic concurrency revision check fails (HTTP 409)."""


class NotFoundError(Exception):
    """Raised when target entity does not exist in caller's workspace (HTTP 404)."""


def _encode_cursor(updated_at: datetime, project_id: uuid.UUID) -> str:
    payload = json.dumps({"u": updated_at.isoformat(), "id": str(project_id)}).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID] | None:
    try:
        raw = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        return datetime.fromisoformat(str(raw["u"])), uuid.UUID(str(raw["id"]))
    except ValueError, KeyError, TypeError:
        return None


def list_projects_paginated(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    cursor: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    ws_row = (
        session.execute(
            text("SELECT last_active_at FROM workspaces WHERE id = :wid"),
            {"wid": workspace_id},
        )
        .mappings()
        .first()
    )
    expires_at = (ws_row["last_active_at"] + timedelta(days=30)).isoformat() if ws_row else None

    decoded = _decode_cursor(cursor) if cursor else None

    base_select = """
                SELECT
                    p.id,
                    p.title,
                    p.updated_at,
                    EXISTS (
                        SELECT 1 FROM approvals a
                        WHERE a.scope_version_id = (
                            SELECT sv.id FROM scope_versions sv
                            WHERE sv.project_id = p.id
                            ORDER BY sv.sequence DESC
                            LIMIT 1
                        ) AND a.decision = 'APPROVED'
                    ) AS is_approved,
                    EXISTS (
                        SELECT 1 FROM scope_versions sv WHERE sv.project_id = p.id
                    ) AS has_version,
                    EXISTS (
                        SELECT 1 FROM links l
                        WHERE l.project_id = p.id
                          AND l.revoked_at IS NULL
                          AND l.consumed_at IS NULL
                          AND l.expires_at > now()
                    ) AS has_open_link,
                    EXISTS (
                        SELECT 1 FROM answers an
                        JOIN links l ON l.id = an.link_id
                        WHERE l.project_id = p.id
                    ) AS has_answers
                FROM projects p
    """
    if decoded is not None:
        query = text(
            base_select
            + " WHERE (p.updated_at, p.id) < (:c_u, :c_id)"
            + " ORDER BY p.updated_at DESC, p.id DESC LIMIT :lim"
        )
        params: dict[str, Any] = {"c_u": decoded[0], "c_id": decoded[1], "lim": limit + 1}
    else:
        query = text(base_select + " ORDER BY p.updated_at DESC, p.id DESC LIMIT :lim")
        params = {"lim": limit + 1}

    rows = list(session.execute(query, params).mappings())

    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = (
        _encode_cursor(page[-1]["updated_at"], page[-1]["id"]) if has_more and page else None
    )

    projects: list[dict[str, Any]] = []
    for r in page:
        if r["is_approved"]:
            state = "approved"
        elif r["has_version"]:
            state = "locked"
        elif r["has_answers"]:
            state = "new_answers"
        elif r["has_open_link"]:
            state = "waiting"
        else:
            state = "draft"
        projects.append(
            {
                "id": str(r["id"]),
                "title": str(r["title"]),
                "state": state,
                "updated_at": r["updated_at"].isoformat(),
                "expires_at": expires_at,
                "has_new_answers": bool(r["has_answers"]),
            }
        )

    return {"projects": projects, "next_cursor": next_cursor}


def load_full_project(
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

    source_text = str(msg["body"]) if msg else ""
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
        items_rows = list(
            session.execute(
                text(
                    """
                    SELECT i.id, i.clause_no, i.slot, i.polarity, i.start_cp, i.end_cp,
                           i.status, i.reason, i.source, i.superseded_by, m.body AS msg_body,
                           (
                               SELECT c.decision FROM changes c
                               WHERE c.item_id = i.id
                               ORDER BY c.created_at DESC
                               LIMIT 1
                           ) AS change_decision
                    FROM items i
                    JOIN analyses a ON a.id = i.analysis_id
                    JOIN messages m ON m.id = a.message_id
                    WHERE i.project_id = :pid
                    ORDER BY m.created_at ASC, i.clause_no ASC, i.start_cp ASC
                    """
                ),
                {"pid": project_id},
            ).mappings()
        )

    event_rows = list(
        session.execute(
            text(
                """
                SELECT id, item_id, action, slot, user_text, created_at
                FROM item_events
                WHERE project_id = :pid
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )

    # Fold append-only item_events onto immutable source items
    rejected_ids: set[str] = set()
    moved_slots: dict[str, str] = {}
    reworded_texts: dict[str, str] = {}
    excluded_clauses: set[int] = set()
    added_items: list[dict[str, Any]] = []

    for ev in event_rows:
        action = str(ev["action"])
        item_id_str = str(ev["item_id"]) if ev["item_id"] is not None else None
        if action == "EXCLUDE_CLAUSE" and ev["slot"] is not None:
            try:
                cno = int(str(ev["slot"]))
                if str(ev["user_text"]) == "excluded":
                    excluded_clauses.add(cno)
                else:
                    excluded_clauses.discard(cno)
            except ValueError:
                pass
        elif action == "ADD" and item_id_str is None:
            added_items.append(
                {
                    "id": str(ev["id"]),
                    "slot": str(ev["slot"] or "other"),
                    "text": str(ev["user_text"] or ""),
                    "created_at": ev["created_at"].isoformat(),
                }
            )
        elif item_id_str is not None:
            if action == "REJECT":
                rejected_ids.add(item_id_str)
            elif action == "RESTORE":
                rejected_ids.discard(item_id_str)
            elif action == "MOVE" and ev["slot"]:
                moved_slots[item_id_str] = str(ev["slot"])
            elif action == "REWORD" and ev["user_text"] is not None:
                reworded_texts[item_id_str] = str(ev["user_text"])

    raw_clauses = list(analysis_row["clauses"]) if analysis_row else []
    clauses = [
        {
            "id": int(c["id"]),
            "start": int(c["start"]),
            "end": int(c["end"]),
            "coverage": str(c["coverage"]),
            "is_quoted_reply": bool(c.get("is_quoted_reply", False)),
            "excluded": int(c["id"]) in excluded_clauses,
        }
        for c in raw_clauses
    ]

    formatted_items: list[dict[str, Any]] = []
    covered_slots: list[str] = []
    for r in items_rows:
        # Exclude PENDING / REJECTED follow-up change items and superseded items from live Brief
        change_dec = r["change_decision"]
        if change_dec in {"PENDING", "REJECTED"}:
            continue
        if r["superseded_by"] is not None:
            continue
        iid = str(r["id"])
        clause_id = int(r["clause_no"])
        effective_slot = moved_slots.get(iid, str(r["slot"]))
        is_rejected = iid in rejected_ids
        is_clause_excluded = str(r["source"]) == "CLIENT_MESSAGE" and clause_id in excluded_clauses
        item_body = str(r["msg_body"])
        formatted_items.append(
            {
                "id": iid,
                "clause_id": clause_id,
                "slot": effective_slot,
                "polarity": str(r["polarity"]),
                "quote": item_body[int(r["start_cp"]) : int(r["end_cp"])],
                "start": int(r["start_cp"]),
                "end": int(r["end_cp"]),
                "status": str(r["status"]),
                "reason": r["reason"],
                "source": str(r["source"]),
                "rejected": is_rejected,
                "reworded_text": reworded_texts.get(iid),
                "clause_excluded": is_clause_excluded,
            }
        )
        if not is_rejected and not is_clause_excluded:
            covered_slots.append(effective_slot)

    for added in added_items:
        covered_slots.append(added["slot"])

    missing = compute_missing_slots(source_text, covered_slots, mentioned_slots=covered_slots)

    checklist_rows = list(
        session.execute(
            text(
                """
                SELECT id, item_id, label, source, ticked, removed, revision
                FROM checklist_items
                WHERE project_id = :pid
                ORDER BY created_at ASC, id ASC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    checklist = [
        {
            "id": str(c["id"]),
            "item_id": str(c["item_id"]) if c["item_id"] else None,
            "label": str(c["label"]),
            "source": str(c["source"]),
            "ticked": bool(c["ticked"]),
            "removed": bool(c["removed"]),
            "revision": int(c["revision"]),
        }
        for c in checklist_rows
    ]

    question_rows = list(
        session.execute(
            text(
                """
                SELECT id, slot, body, rank, options, approved, revision
                FROM questions
                WHERE project_id = :pid
                ORDER BY rank ASC, created_at ASC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    questions = [
        {
            "id": str(q["id"]),
            "slot": str(q["slot"]),
            "text": str(q["body"]),
            "rank": int(q["rank"]),
            "options": list(q["options"]),
            "approved": bool(q["approved"]),
            "revision": int(q["revision"]),
        }
        for q in question_rows
    ]

    link_rows = list(
        session.execute(
            text(
                """
                SELECT id, purpose, expires_at, revoked_at, consumed_at, receipt_id, created_at
                FROM links
                WHERE project_id = :pid
                ORDER BY created_at DESC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    links = [
        {
            "id": str(lk["id"]),
            "purpose": str(lk["purpose"]),
            "expires_at": lk["expires_at"].isoformat(),
            "revoked_at": lk["revoked_at"].isoformat() if lk["revoked_at"] else None,
            "consumed_at": lk["consumed_at"].isoformat() if lk["consumed_at"] else None,
            "receipt_id": str(lk["receipt_id"]) if lk["receipt_id"] else None,
            "created_at": lk["created_at"].isoformat(),
        }
        for lk in link_rows
    ]

    msg_rows = list(
        session.execute(
            text(
                """
                SELECT id, kind, body, created_at
                FROM messages
                WHERE project_id = :pid
                ORDER BY created_at ASC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    messages = [
        {
            "id": str(mr["id"]),
            "kind": str(mr["kind"]),
            "body": str(mr["body"]),
            "created_at": mr["created_at"].isoformat(),
        }
        for mr in msg_rows
    ]

    sv_rows = list(
        session.execute(
            text(
                """
                SELECT id, sequence, content, created_at
                FROM scope_versions
                WHERE project_id = :pid
                ORDER BY sequence DESC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    ap_rows = list(
        session.execute(
            text(
                """
                SELECT id, scope_version_id, method, decision, comment, created_at
                FROM approvals
                WHERE project_id = :pid
                ORDER BY created_at DESC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    ap_link_rows = list(
        session.execute(
            text(
                """
                SELECT id, scope_version_id, expires_at
                FROM links
                WHERE project_id = :pid
                  AND purpose = 'APPROVE_SCOPE'
                  AND revoked_at IS NULL
                  AND consumed_at IS NULL
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    ap_by_sv: dict[str, list[dict[str, Any]]] = {}
    for ap in ap_rows:
        sv_key = str(ap["scope_version_id"])
        ap_by_sv.setdefault(sv_key, []).append(
            {
                "id": str(ap["id"]),
                "method": str(ap["method"]),
                "decision": str(ap["decision"]),
                "comment": ap["comment"],
                "created_at": ap["created_at"].isoformat(),
            }
        )
    open_ap_link_by_sv = {
        str(r["scope_version_id"]): {
            "id": str(r["id"]),
            "expires_at": r["expires_at"].isoformat(),
        }
        for r in ap_link_rows
    }
    scope_versions = [
        {
            "id": str(sv["id"]),
            "sequence": int(sv["sequence"]),
            "content": dict(sv["content"]),
            "created_at": sv["created_at"].isoformat(),
            "approvals": ap_by_sv.get(str(sv["id"]), []),
            "open_approval_link": open_ap_link_by_sv.get(str(sv["id"])),
        }
        for sv in sv_rows
    ]

    now_utc = datetime.now(UTC)
    is_approved = bool(
        scope_versions
        and any(ap["decision"] == "APPROVED" for ap in scope_versions[0]["approvals"])
    )
    has_version = len(scope_versions) > 0
    has_answers = any(lk["purpose"] == "ANSWER" and lk["consumed_at"] is not None for lk in links)
    has_open_link = any(
        lk["revoked_at"] is None
        and lk["consumed_at"] is None
        and datetime.fromisoformat(lk["expires_at"]) > now_utc
        for lk in links
    )
    if is_approved:
        state = "approved"
    elif has_version:
        state = "locked"
    elif has_answers:
        state = "new_answers"
    elif has_open_link:
        state = "waiting"
    else:
        state = "draft"

    from briefready.services.stage5 import load_project_changes

    changes = load_project_changes(session, project_id=project_id)

    return {
        "id": str(proj["id"]),
        "title": str(proj["title"]),
        "revision": int(proj["revision"]),
        "updated_at": proj["updated_at"].isoformat(),
        "state": state,
        "analysis": {
            "source_text": source_text,
            "mode": str(analysis_row["mode"]) if analysis_row else "rules",
            "model_id": str(analysis_row["model_id"]) if analysis_row else "none",
            "rule_version": str(analysis_row["rule_version"]) if analysis_row else RULE_VERSION,
            "clauses": clauses,
            "items": formatted_items,
            "added_items": added_items,
            "missing": missing,
            "files_mentioned": list(analysis_row["files_mentioned"]) if analysis_row else [],
        },
        "checklist_items": checklist,
        "questions": questions,
        "links": links,
        "messages": messages,
        "scope_versions": scope_versions,
        "changes": changes,
    }


def _bump_project_revision(
    session: Session,
    *,
    project_id: uuid.UUID,
    expected_revision: int,
) -> int:
    new_rev = session.execute(
        text(
            """
            UPDATE projects
            SET revision = revision + 1, updated_at = now()
            WHERE id = :pid AND revision = :rev
            RETURNING revision
            """
        ),
        {"pid": project_id, "rev": expected_revision},
    ).scalar_one_or_none()
    if new_rev is None:
        exists = session.execute(
            text("SELECT 1 FROM projects WHERE id = :pid"), {"pid": project_id}
        ).first()
        if not exists:
            raise NotFoundError("Project not found.")
        raise RevisionConflictError("Project was updated elsewhere. Reload and retry.")
    return int(new_rev)


def apply_item_action(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    action: str,
    expected_revision: int,
    user_text: str | None = None,
    slot: str | None = None,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    row = session.execute(
        text("SELECT project_id FROM items WHERE id = :iid"),
        {"iid": item_id},
    ).first()
    if row is None:
        raise NotFoundError("Item not found.")
    project_id: uuid.UUID = row[0]

    if action == "MOVE" and (not slot or slot not in _VALID_SLOTS):
        raise ValueError("Move action requires a valid slot.")
    new_rev = _bump_project_revision(
        session, project_id=project_id, expected_revision=expected_revision
    )
    clean_slot = slot if (slot and slot in _VALID_SLOTS) else None
    session.execute(
        text(
            """
            INSERT INTO item_events (id, project_id, workspace_id, item_id, action, slot, user_text)
            VALUES (:id, :pid, :wid, :iid, :action, :slot, :utext)
            """
        ),
        {
            "id": uuid.uuid4(),
            "pid": project_id,
            "wid": workspace_id,
            "iid": item_id,
            "action": action,
            "slot": clean_slot,
            "utext": user_text.strip() if user_text is not None else None,
        },
    )
    if action == "REJECT":
        record_event(session, "point_rejected", workspace_id)
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    session.commit()

    full = load_full_project(session, workspace_id=workspace_id, project_id=project_id)
    assert full is not None
    assert full["revision"] == new_rev
    return full


def add_manual_item(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    slot: str,
    user_text: str,
    expected_revision: int,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    _bump_project_revision(session, project_id=project_id, expected_revision=expected_revision)
    clean_slot = slot if slot in _VALID_SLOTS else "other"
    session.execute(
        text(
            """
            INSERT INTO item_events (id, project_id, workspace_id, item_id, action, slot, user_text)
            VALUES (:id, :pid, :wid, NULL, 'ADD', :slot, :utext)
            """
        ),
        {
            "id": uuid.uuid4(),
            "pid": project_id,
            "wid": workspace_id,
            "slot": clean_slot,
            "utext": user_text.strip(),
        },
    )
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    session.commit()
    full = load_full_project(session, workspace_id=workspace_id, project_id=project_id)
    assert full is not None
    return full


def set_clause_excluded(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    clause_no: int,
    excluded: bool,
    expected_revision: int,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    _bump_project_revision(session, project_id=project_id, expected_revision=expected_revision)
    session.execute(
        text(
            """
            INSERT INTO item_events (id, project_id, workspace_id, item_id, action, slot, user_text)
            VALUES (:id, :pid, :wid, NULL, 'EXCLUDE_CLAUSE', :slot, :utext)
            """
        ),
        {
            "id": uuid.uuid4(),
            "pid": project_id,
            "wid": workspace_id,
            "slot": str(clause_no),
            "utext": "excluded" if excluded else "restored",
        },
    )
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    session.commit()
    full = load_full_project(session, workspace_id=workspace_id, project_id=project_id)
    assert full is not None
    return full


def seed_checklist_from_confirmed_items(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    items: list[dict[str, Any]],
) -> None:
    """Seed checklist strictly from Confirmed inclusions in deliverables/pages/features."""
    for item in items:
        if (
            item["status"] == "CONFIRMED"
            and item["polarity"] == "INCLUDE"
            and item["slot"] in _CHECKLIST_SLOTS
        ):
            session.execute(
                text(
                    """
                    INSERT INTO checklist_items (
                        id, project_id, workspace_id, item_id, label, source
                    )
                    VALUES (:id, :pid, :wid, :iid, :label, 'CONFIRMED')
                    """
                ),
                {
                    "id": uuid.uuid4(),
                    "pid": project_id,
                    "wid": workspace_id,
                    "iid": uuid.UUID(item["id"]),
                    "label": str(item["quote"])[:500],
                },
            )


def create_checklist_item(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    label: str,
    max_items: int = 200,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    exists = session.execute(
        text("SELECT 1 FROM projects WHERE id = :pid"), {"pid": project_id}
    ).first()
    if not exists:
        raise NotFoundError("Project not found.")

    curr_count = int(
        session.execute(
            text("SELECT count(*) FROM checklist_items WHERE project_id = :pid"),
            {"pid": project_id},
        ).scalar_one()
    )
    if curr_count >= max_items:
        raise ValueError(f"Checklist item limit reached ({max_items} per project).")

    cid = uuid.uuid4()
    session.execute(
        text(
            """
            INSERT INTO checklist_items (id, project_id, workspace_id, item_id, label, source)
            VALUES (:id, :pid, :wid, NULL, :label, 'ADDED_BY_US')
            """
        ),
        {"id": cid, "pid": project_id, "wid": workspace_id, "label": label.strip()},
    )
    session.execute(
        text("UPDATE projects SET updated_at = now() WHERE id = :pid"),
        {"pid": project_id},
    )
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    session.commit()
    return {
        "id": str(cid),
        "item_id": None,
        "label": label.strip(),
        "source": "ADDED_BY_US",
        "ticked": False,
        "removed": False,
        "revision": 1,
    }


def update_checklist_item(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    checklist_id: uuid.UUID,
    expected_revision: int,
    ticked: bool | None = None,
    label: str | None = None,
    removed: bool | None = None,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    curr = (
        session.execute(
            text(
                """
            SELECT id, project_id, item_id, label, source, ticked, removed, revision
            FROM checklist_items
            WHERE id = :cid
            """
            ),
            {"cid": checklist_id},
        )
        .mappings()
        .first()
    )
    if not curr:
        raise NotFoundError("Checklist item not found.")

    new_ticked = curr["ticked"] if ticked is None else ticked
    new_label = curr["label"] if label is None else label.strip()
    new_removed = curr["removed"] if removed is None else removed

    updated = (
        session.execute(
            text(
                """
            UPDATE checklist_items
            SET ticked = :ticked, label = :label, removed = :removed, revision = revision + 1
            WHERE id = :cid AND revision = :rev
            RETURNING id, item_id, label, source, ticked, removed, revision
            """
            ),
            {
                "cid": checklist_id,
                "rev": expected_revision,
                "ticked": new_ticked,
                "label": new_label,
                "removed": new_removed,
            },
        )
        .mappings()
        .first()
    )
    if not updated:
        raise RevisionConflictError("Checklist item was updated elsewhere. Reload and retry.")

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
        "item_id": str(updated["item_id"]) if updated["item_id"] else None,
        "label": str(updated["label"]),
        "source": str(updated["source"]),
        "ticked": bool(updated["ticked"]),
        "removed": bool(updated["removed"]),
        "revision": int(updated["revision"]),
    }
