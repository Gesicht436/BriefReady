from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from briefready.db.repositories import record_audit, record_event
from briefready.db.session import set_workspace_context
from briefready.domain.matcher import classify_change, extract_locked_items
from briefready.domain.models import Polarity
from briefready.services.projects import NotFoundError, RevisionConflictError
from briefready.services.stage3 import ValidationDomainError

_CONCRETE_OUTCOMES = frozenset({"REPEAT", "CHANGED", "REMOVES", "NEW"})
_ALL_OUTCOMES = _CONCRETE_OUTCOMES | {"REVIEW"}


def classify_and_insert_changes(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    inserted_items: list[dict[str, Any]],
) -> list[str]:
    """Compare newly persisted items against the latest locked scope version; insert changes."""
    if not inserted_items:
        return []

    sv = (
        session.execute(
            text(
                "SELECT id, sequence, content FROM scope_versions "
                "WHERE project_id = :pid ORDER BY sequence DESC LIMIT 1"
            ),
            {"pid": project_id},
        )
        .mappings()
        .first()
    )
    if not sv:
        return []

    base_version_id: uuid.UUID = sv["id"]
    locked_refs = extract_locked_items(dict(sv["content"]))
    created_ids: list[str] = []

    for it in inserted_items:
        proposal = classify_change(
            slot=str(it["slot"]),
            polarity=Polarity(str(it["polarity"])),
            quote=str(it["quote"]),
            locked_items=locked_refs,
        )
        cid = uuid.uuid4()
        locked_uuid = uuid.UUID(proposal.locked_item_id) if proposal.locked_item_id else None
        session.execute(
            text(
                """
                INSERT INTO changes (
                    id, base_version_id, project_id, workspace_id,
                    item_id, locked_item_id, outcome, decision, revision
                )
                VALUES (:id, :bvid, :pid, :wid, :iid, :lid, :outcome, 'PENDING', 1)
                """
            ),
            {
                "id": cid,
                "bvid": base_version_id,
                "pid": project_id,
                "wid": workspace_id,
                "iid": uuid.UUID(str(it["id"])),
                "lid": locked_uuid,
                "outcome": proposal.outcome.value,
            },
        )
        created_ids.append(str(cid))

    return created_ids


def _format_change_row(session: Session, row: Any) -> dict[str, Any]:
    """Enrich a changes DB row with old/new quotes and base version candidates."""
    base_content: dict[str, Any] = dict(row["base_content"])
    locked_refs = extract_locked_items(base_content)
    locked_map = {ref.id: ref for ref in locked_refs}
    locked_id_str = str(row["locked_item_id"]) if row["locked_item_id"] is not None else None
    old_ref = locked_map.get(locked_id_str) if locked_id_str else None
    new_quote = str(row["msg_body"])[int(row["start_cp"]) : int(row["end_cp"])]

    return {
        "id": str(row["id"]),
        "base_version_id": str(row["base_version_id"]),
        "base_version_sequence": int(row["base_sequence"]),
        "item_id": str(row["item_id"]),
        "locked_item_id": locked_id_str,
        "old_quote": old_ref.quote if old_ref else None,
        "new_quote": new_quote,
        "slot": str(row["slot"]),
        "polarity": str(row["polarity"]),
        "status": str(row["status"]),
        "source": str(row["source"]),
        "outcome": str(row["outcome"]),
        "decision": str(row["decision"]),
        "revision": int(row["revision"]),
        "created_at": row["created_at"].isoformat(),
        "locked_candidates": [
            {
                "id": ref.id,
                "slot": ref.slot,
                "polarity": ref.polarity.value,
                "quote": ref.quote,
            }
            for ref in locked_refs
        ],
    }


def load_project_changes(session: Session, *, project_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = list(
        session.execute(
            text(
                """
                SELECT
                    c.id, c.base_version_id, c.item_id, c.locked_item_id,
                    c.outcome, c.decision, c.revision, c.created_at,
                    sv.sequence AS base_sequence, sv.content AS base_content,
                    i.slot, i.polarity, i.status, i.source, i.start_cp, i.end_cp,
                    m.body AS msg_body
                FROM changes c
                JOIN scope_versions sv ON sv.id = c.base_version_id
                JOIN items i ON i.id = c.item_id
                JOIN analyses a ON a.id = i.analysis_id
                JOIN messages m ON m.id = a.message_id
                WHERE c.project_id = :pid
                ORDER BY
                    CASE WHEN c.decision = 'PENDING' THEN 0 ELSE 1 END,
                    c.created_at DESC,
                    c.id ASC
                """
            ),
            {"pid": project_id},
        ).mappings()
    )
    return [_format_change_row(session, r) for r in rows]


def _apply_change_to_snapshot(
    content: dict[str, Any],
    *,
    outcome: str,
    locked_item_id: str | None,
    new_item: dict[str, Any],
) -> dict[str, Any]:
    """Produce an updated scope snapshot dict incorporating an accepted change."""
    inclusions = [dict(x) for x in content.get("confirmed_inclusions", [])]
    exclusions = [dict(x) for x in content.get("confirmed_exclusions", [])]
    unclear = [dict(x) for x in content.get("unclear_items", [])]
    dates = [dict(x) for x in content.get("dates", [])]
    responsibilities = [dict(x) for x in content.get("responsibilities", [])]
    to_be_confirmed = list(content.get("to_be_confirmed", []))

    new_id = str(new_item["id"])
    new_slot = str(new_item["slot"])
    new_quote = str(new_item["quote"])
    new_pol = str(new_item["polarity"])
    new_status = str(new_item["status"])
    new_reason = new_item["reason"]
    new_source = str(new_item["source"])

    def _drop_locked(target_id: str | None) -> None:
        nonlocal inclusions, exclusions, unclear
        if not target_id:
            return
        inclusions = [x for x in inclusions if str(x.get("id")) != target_id]
        exclusions = [x for x in exclusions if str(x.get("id")) != target_id]
        unclear = [x for x in unclear if str(x.get("id")) != target_id]

    if outcome == "REPEAT":
        pass
    elif outcome == "REMOVES":
        _drop_locked(locked_item_id)
        if not any(str(x.get("id")) == new_id for x in exclusions):
            exclusions.append(
                {
                    "id": new_id,
                    "slot": new_slot,
                    "quote": new_quote,
                    "source": new_source,
                }
            )
    elif outcome == "CHANGED":
        _drop_locked(locked_item_id)
        if new_status == "CONFIRMED" and new_pol == "INCLUDE":
            inclusions.append(
                {
                    "id": new_id,
                    "slot": new_slot,
                    "quote": new_quote,
                    "source": new_source,
                    "reworded_text": None,
                }
            )
        elif new_status == "CONFIRMED" and new_pol == "EXCLUDE":
            exclusions.append(
                {
                    "id": new_id,
                    "slot": new_slot,
                    "quote": new_quote,
                    "source": new_source,
                }
            )
        else:
            unclear.append(
                {
                    "id": new_id,
                    "slot": new_slot,
                    "quote": new_quote,
                    "reason": new_reason or "Unclear",
                    "source": new_source,
                }
            )
    elif outcome == "NEW":
        to_be_confirmed = [s for s in to_be_confirmed if s != new_slot]
        if new_status == "CONFIRMED" and new_pol == "INCLUDE":
            inclusions.append(
                {
                    "id": new_id,
                    "slot": new_slot,
                    "quote": new_quote,
                    "source": new_source,
                    "reworded_text": None,
                }
            )
        elif new_status == "CONFIRMED" and new_pol == "EXCLUDE":
            exclusions.append(
                {
                    "id": new_id,
                    "slot": new_slot,
                    "quote": new_quote,
                    "source": new_source,
                }
            )
        else:
            unclear.append(
                {
                    "id": new_id,
                    "slot": new_slot,
                    "quote": new_quote,
                    "reason": new_reason or "Unclear",
                    "source": new_source,
                }
            )

    if new_slot == "dates" and outcome in {"NEW", "CHANGED"}:
        dates = [
            {
                "quote": new_quote,
                "status": new_status,
                "reason": new_reason,
                "source": new_source,
            }
        ]
    elif new_slot == "responsibilities" and outcome in {"NEW", "CHANGED"}:
        responsibilities.append(
            {
                "quote": new_quote,
                "status": new_status,
                "reason": new_reason,
                "source": new_source,
            }
        )

    return {
        **content,
        "confirmed_inclusions": inclusions,
        "confirmed_exclusions": exclusions,
        "unclear_items": unclear,
        "to_be_confirmed": to_be_confirmed,
        "dates": dates,
        "responsibilities": responsibilities,
    }


def decide_change(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    change_id: uuid.UUID,
    decision: str,
    outcome: str | None,
    locked_item_id: str | None,
    expected_revision: int,
) -> dict[str, Any]:
    """Atomically record a change decision and, if ACCEPTED, create a new immutable version."""
    if decision not in {"ACCEPTED", "REJECTED"}:
        raise ValidationDomainError("Decision must be ACCEPTED or REJECTED.")

    set_workspace_context(session, workspace_id)
    row = (
        session.execute(
            text(
                """
                SELECT
                    c.id, c.base_version_id, c.project_id, c.item_id, c.locked_item_id,
                    c.outcome, c.decision, c.revision, c.created_at,
                    sv.sequence AS base_sequence, sv.content AS base_content,
                    i.slot, i.polarity, i.status, i.reason, i.source, i.start_cp, i.end_cp,
                    m.body AS msg_body
                FROM changes c
                JOIN scope_versions sv ON sv.id = c.base_version_id
                JOIN items i ON i.id = c.item_id
                JOIN analyses a ON a.id = i.analysis_id
                JOIN messages m ON m.id = a.message_id
                WHERE c.id = :cid
                """
            ),
            {"cid": change_id},
        )
        .mappings()
        .first()
    )
    if not row:
        raise NotFoundError("Change receipt not found.")
    if str(row["decision"]) != "PENDING":
        raise RevisionConflictError("This change has already been decided.")
    if int(row["revision"]) != expected_revision:
        raise RevisionConflictError("Change receipt was updated elsewhere. Reload and retry.")

    final_outcome = outcome if outcome is not None else str(row["outcome"])
    if final_outcome not in _ALL_OUTCOMES:
        raise ValidationDomainError("Invalid change outcome.")

    final_locked_id = (
        locked_item_id
        if locked_item_id is not None
        else (str(row["locked_item_id"]) if row["locked_item_id"] is not None else None)
    )

    project_id: uuid.UUID = row["project_id"]
    locked_refs = extract_locked_items(dict(row["base_content"]))
    valid_locked_ids = {ref.id for ref in locked_refs}
    latest_sv = None

    if decision == "ACCEPTED":
        if final_outcome == "REVIEW":
            raise ValidationDomainError(
                "Pick an outcome (REPEAT, CHANGED, REMOVES, or NEW) "
                "before accepting a REVIEW change."
            )
        # Validate against the latest immutable scope snapshot to prevent stale re-application
        latest_sv = (
            session.execute(
                text(
                    "SELECT id, sequence, content FROM scope_versions "
                    "WHERE project_id = :pid ORDER BY sequence DESC LIMIT 1"
                ),
                {"pid": project_id},
            )
            .mappings()
            .one()
        )
        latest_locked_ids = {ref.id for ref in extract_locked_items(dict(latest_sv["content"]))}
        if final_outcome in {"CHANGED", "REMOVES", "REPEAT"}:
            if not final_locked_id or final_locked_id not in valid_locked_ids:
                raise ValidationDomainError(
                    "Select a valid locked item from the base version for this outcome."
                )
            if (
                latest_sv["id"] != row["base_version_id"]
                and final_locked_id not in latest_locked_ids
            ):
                raise RevisionConflictError(
                    "The target item was already changed in a newer scope version. "
                    "Reject this stale receipt or re-analyse."
                )
        elif final_outcome == "NEW":
            final_locked_id = None
    elif final_locked_id is not None and final_locked_id not in valid_locked_ids:
        raise ValidationDomainError("Invalid locked_item_id for this base version.")

    locked_uuid = uuid.UUID(final_locked_id) if final_locked_id else None
    updated_row = (
        session.execute(
            text(
                """
                UPDATE changes
                SET decision = :dec, outcome = :outcome, locked_item_id = :lid,
                    revision = revision + 1
                WHERE id = :cid AND revision = :rev AND decision = 'PENDING'
                RETURNING revision
                """
            ),
            {
                "cid": change_id,
                "rev": expected_revision,
                "dec": decision,
                "outcome": final_outcome,
                "lid": locked_uuid,
            },
        )
        .mappings()
        .first()
    )
    if not updated_row:
        raise RevisionConflictError("Change receipt was updated elsewhere. Reload and retry.")

    new_version_id_str: str | None = None

    if decision == "ACCEPTED":
        assert latest_sv is not None
        next_seq = int(latest_sv["sequence"]) + 1
        new_version_id = uuid.uuid4()
        locked_at = datetime.now(UTC).isoformat()

        new_quote = str(row["msg_body"])[int(row["start_cp"]) : int(row["end_cp"])]
        new_item_dict = {
            "id": str(row["item_id"]),
            "slot": str(row["slot"]),
            "polarity": str(row["polarity"]),
            "status": str(row["status"]),
            "reason": row["reason"],
            "source": str(row["source"]),
            "quote": new_quote,
        }

        updated_content = _apply_change_to_snapshot(
            dict(latest_sv["content"]),
            outcome=final_outcome,
            locked_item_id=final_locked_id,
            new_item=new_item_dict,
        )
        updated_content["version_id"] = str(new_version_id)
        updated_content["sequence"] = next_seq
        updated_content["locked_at"] = locked_at

        # Link superseded_by on the replaced item (if it exists in items table)
        if final_outcome in {"CHANGED", "REMOVES"} and locked_uuid is not None:
            session.execute(
                text(
                    "UPDATE items SET superseded_by = :new_id "
                    "WHERE id = :old_id AND project_id = :pid AND superseded_by IS NULL"
                ),
                {"new_id": row["item_id"], "old_id": locked_uuid, "pid": project_id},
            )

        session.execute(
            text(
                """
                INSERT INTO scope_versions (id, project_id, workspace_id, sequence, content)
                VALUES (:id, :pid, :wid, :seq, CAST(:content AS jsonb))
                """
            ),
            {
                "id": new_version_id,
                "pid": project_id,
                "wid": workspace_id,
                "seq": next_seq,
                "content": json.dumps(updated_content),
            },
        )
        # Locking a newer version revokes older unused approval links (spec §5)
        session.execute(
            text(
                """
                UPDATE links SET revoked_at = now()
                WHERE project_id = :pid AND purpose = 'APPROVE_SCOPE'
                  AND revoked_at IS NULL AND consumed_at IS NULL
                """
            ),
            {"pid": project_id},
        )
        record_event(session, "scope_locked", workspace_id)
        record_audit(session, "scope_version_locked", "freelancer", workspace_id)
        new_version_id_str = str(new_version_id)

    record_event(session, "change_decided", workspace_id)
    record_audit(session, "change_decided", "freelancer", workspace_id)
    session.execute(
        text("UPDATE projects SET updated_at = now(), revision = revision + 1 WHERE id = :pid"),
        {"pid": project_id},
    )
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )

    refreshed = (
        session.execute(
            text(
                """
                SELECT
                    c.id, c.base_version_id, c.item_id, c.locked_item_id,
                    c.outcome, c.decision, c.revision, c.created_at,
                    sv.sequence AS base_sequence, sv.content AS base_content,
                    i.slot, i.polarity, i.status, i.source, i.start_cp, i.end_cp,
                    m.body AS msg_body
                FROM changes c
                JOIN scope_versions sv ON sv.id = c.base_version_id
                JOIN items i ON i.id = c.item_id
                JOIN analyses a ON a.id = i.analysis_id
                JOIN messages m ON m.id = a.message_id
                WHERE c.id = :cid
                """
            ),
            {"cid": change_id},
        )
        .mappings()
        .one()
    )
    formatted = _format_change_row(session, refreshed)
    session.commit()
    return {"change": formatted, "new_version_id": new_version_id_str}
