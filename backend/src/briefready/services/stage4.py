from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from briefready.db.repositories import record_audit, record_event
from briefready.db.session import set_workspace_context
from briefready.domain.normalizer import normalize_text
from briefready.security import generate_secret_token, hash_secret
from briefready.services.projects import NotFoundError, RevisionConflictError, load_full_project
from briefready.services.stage3 import (
    IdempotencyConflictError,
    LinkGoneError,
    ValidationDomainError,
)


def _payload_digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def lock_scope_version(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    expected_revision: int,
    max_versions: int = 50,
) -> dict[str, Any]:
    """Atomically snapshot the current brief into an immutable scope_versions row."""
    full = load_full_project(session, workspace_id=workspace_id, project_id=project_id)
    if not full:
        raise NotFoundError("Project not found.")

    set_workspace_context(session, workspace_id)
    if len(full["scope_versions"]) >= max_versions:
        raise ValidationDomainError(f"Scope version limit reached ({max_versions} per project).")
    updated_rev = session.execute(
        text(
            "UPDATE projects SET revision = revision + 1, updated_at = now() "
            "WHERE id = :pid AND revision = :rev RETURNING revision"
        ),
        {"pid": project_id, "rev": expected_revision},
    ).scalar_one_or_none()
    if updated_rev is None:
        raise RevisionConflictError("Project was updated elsewhere. Reload and retry.")

    max_seq = session.execute(
        text("SELECT COALESCE(MAX(sequence), 0) FROM scope_versions WHERE project_id = :pid"),
        {"pid": project_id},
    ).scalar_one()
    next_seq = int(max_seq) + 1
    version_id = uuid.uuid4()
    locked_at = datetime.now(UTC).isoformat()

    analysis = full["analysis"]
    active_items = [
        it for it in analysis["items"] if not it["rejected"] and not it["clause_excluded"]
    ]
    inclusions = [
        {
            "id": it["id"],
            "slot": it["slot"],
            "quote": it["quote"],
            "source": it["source"],
            "reworded_text": it["reworded_text"],
        }
        for it in active_items
        if it["status"] == "CONFIRMED" and it["polarity"] == "INCLUDE"
    ]
    exclusions = [
        {
            "id": it["id"],
            "slot": it["slot"],
            "quote": it["quote"],
            "source": it["source"],
        }
        for it in active_items
        if it["status"] == "CONFIRMED" and it["polarity"] == "EXCLUDE"
    ]
    unclear = [
        {
            "id": it["id"],
            "slot": it["slot"],
            "quote": it["quote"],
            "reason": it["reason"] or "Unclear",
            "source": it["source"],
        }
        for it in active_items
        if it["status"] == "UNCLEAR"
    ]
    dates = [
        {
            "quote": it["quote"],
            "status": it["status"],
            "reason": it["reason"],
            "source": it["source"],
        }
        for it in active_items
        if it["slot"] == "dates"
    ]
    responsibilities = [
        {
            "quote": it["quote"],
            "status": it["status"],
            "reason": it["reason"],
            "source": it["source"],
        }
        for it in active_items
        if it["slot"] == "responsibilities"
    ]
    checklist = [
        {
            "label": c["label"],
            "source": c["source"],
            "ticked": c["ticked"],
        }
        for c in full["checklist_items"]
        if not c["removed"]
    ]

    content: dict[str, Any] = {
        "version_id": str(version_id),
        "sequence": next_seq,
        "locked_at": locked_at,
        "project_title": full["title"],
        "rule_version": analysis["rule_version"],
        "confirmed_inclusions": inclusions,
        "confirmed_exclusions": exclusions,
        "unclear_items": unclear,
        "to_be_confirmed": list(analysis["missing"]),
        "proposed_by_freelancer": list(analysis["added_items"]),
        "dates": dates,
        "responsibilities": responsibilities,
        "checklist": checklist,
        "files_mentioned": list(analysis["files_mentioned"]),
    }

    session.execute(
        text(
            """
            INSERT INTO scope_versions (id, project_id, workspace_id, sequence, content)
            VALUES (:id, :pid, :wid, :seq, CAST(:content AS jsonb))
            """
        ),
        {
            "id": version_id,
            "pid": project_id,
            "wid": workspace_id,
            "seq": next_seq,
            "content": json.dumps(content),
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
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    session.commit()

    return {
        "id": str(version_id),
        "sequence": next_seq,
        "content": content,
        "created_at": locked_at,
        "approvals": [],
        "open_approval_link": None,
    }


def create_approval_link(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    version_id: uuid.UUID,
    origin: str,
) -> dict[str, Any]:
    set_workspace_context(session, workspace_id)
    sv = (
        session.execute(
            text("SELECT id, project_id, sequence FROM scope_versions WHERE id = :vid"),
            {"vid": version_id},
        )
        .mappings()
        .first()
    )
    if not sv:
        raise NotFoundError("Scope version not found.")

    # Revoke any previous unused approval link for this version
    session.execute(
        text(
            """
            UPDATE links SET revoked_at = now()
            WHERE scope_version_id = :vid AND purpose = 'APPROVE_SCOPE'
              AND revoked_at IS NULL AND consumed_at IS NULL
            """
        ),
        {"vid": version_id},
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
            VALUES (:id, :th, 'APPROVE_SCOPE', :pid, :wid, :vid, NULL, :exp)
            """
        ),
        {
            "id": link_id,
            "th": hash_secret(raw_token),
            "pid": sv["project_id"],
            "wid": workspace_id,
            "vid": version_id,
            "exp": expires_at,
        },
    )
    record_audit(session, "approval_link_created", "freelancer", workspace_id)
    record_event(session, "link_created", workspace_id)
    session.execute(
        text("UPDATE projects SET updated_at = now() WHERE id = :pid"),
        {"pid": sv["project_id"]},
    )
    session.commit()
    return {
        "id": str(link_id),
        "url": f"{origin.rstrip('/')}/c#{raw_token}",
        "expires_at": expires_at.isoformat(),
    }


def record_pasted_approval(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    version_id: uuid.UUID,
    reply_text: str,
    decision: str,
) -> dict[str, Any]:
    """Record client approval/change-request pasted by the freelancer from an email reply."""
    cleaned = normalize_text(reply_text).strip()
    if not cleaned:
        raise ValidationDomainError("Reply text cannot be empty.")
    if len(cleaned) > 10_000:
        raise ValidationDomainError("Reply text exceeds 10,000 characters.")

    set_workspace_context(session, workspace_id)
    sv = (
        session.execute(
            text("SELECT id, project_id FROM scope_versions WHERE id = :vid"),
            {"vid": version_id},
        )
        .mappings()
        .first()
    )
    if not sv:
        raise NotFoundError("Scope version not found.")

    msg_id = uuid.uuid4()
    approval_id = uuid.uuid4()
    comment_text = cleaned[:2000]

    session.execute(
        text(
            "INSERT INTO messages (id, project_id, workspace_id, kind, body) "
            "VALUES (:id, :pid, :wid, 'APPROVAL_REPLY', :body)"
        ),
        {"id": msg_id, "pid": sv["project_id"], "wid": workspace_id, "body": cleaned},
    )
    row = (
        session.execute(
            text(
                """
                INSERT INTO approvals (
                    id, scope_version_id, project_id, workspace_id,
                    method, decision, comment, message_id
                )
                VALUES (:id, :vid, :pid, :wid, 'PASTED_REPLY', :dec, :comment, :mid)
                RETURNING created_at
                """
            ),
            {
                "id": approval_id,
                "vid": version_id,
                "pid": sv["project_id"],
                "wid": workspace_id,
                "dec": decision,
                "comment": comment_text,
                "mid": msg_id,
            },
        )
        .mappings()
        .one()
    )
    record_event(session, "scope_decided", workspace_id)
    record_audit(session, "scope_approval_recorded", "freelancer", workspace_id)
    session.execute(
        text("UPDATE projects SET updated_at = now() WHERE id = :pid"),
        {"pid": sv["project_id"]},
    )
    session.commit()
    return {
        "id": str(approval_id),
        "method": "PASTED_REPLY",
        "decision": decision,
        "comment": comment_text,
        "created_at": row["created_at"].isoformat(),
    }


def lookup_client_link_purpose(session: Session, *, raw_token: str) -> str:
    """Return 'ANSWER' or 'APPROVE_SCOPE' for an active token (or raise LinkGoneError)."""
    row = (
        session.execute(
            text("SELECT purpose, expires_at, revoked_at FROM lookup_link_by_hash(:h)"),
            {"h": hash_secret(raw_token)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise LinkGoneError("This link is invalid, expired, or has been revoked.")
    if row["revoked_at"] is not None:
        raise LinkGoneError("This link has been revoked by the freelancer.")
    exp: datetime = row["expires_at"]
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=UTC)
    if exp <= datetime.now(UTC):
        raise LinkGoneError("This link has expired. Ask the freelancer for a fresh link.")
    return str(row["purpose"])


def _lookup_approval_link(session: Session, raw_token: str) -> dict[str, Any]:
    row = (
        session.execute(
            text(
                """
                SELECT id, purpose, project_id, workspace_id, scope_version_id,
                       expires_at, revoked_at, consumed_at,
                       idempotency_key, payload_hash, receipt_id
                FROM lookup_link_by_hash(:h)
                """
            ),
            {"h": hash_secret(raw_token)},
        )
        .mappings()
        .first()
    )
    if not row or str(row["purpose"]) != "APPROVE_SCOPE":
        raise LinkGoneError("This approval link is invalid, expired, or has been revoked.")
    if row["revoked_at"] is not None:
        raise LinkGoneError("This approval link has been revoked or superseded by a newer version.")
    exp: datetime = row["expires_at"]
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=UTC)
    if exp <= datetime.now(UTC):
        raise LinkGoneError("This approval link has expired. Ask the freelancer for a new link.")
    return dict(row)


def get_client_approval_view(session: Session, *, raw_token: str) -> dict[str, Any]:
    link = _lookup_approval_link(session, raw_token)
    if link["consumed_at"] is not None:
        raise LinkGoneError("A decision has already been submitted using this link.")

    set_workspace_context(session, link["workspace_id"])
    sv = (
        session.execute(
            text("SELECT id, sequence, content FROM scope_versions WHERE id = :vid"),
            {"vid": link["scope_version_id"]},
        )
        .mappings()
        .first()
    )
    if not sv:
        raise LinkGoneError("This scope version is no longer available.")

    content: dict[str, Any] = dict(sv["content"])
    return {
        "project_title": str(content.get("project_title", "")),
        "sequence": int(sv["sequence"]),
        "content": content,
        "expires_at": link["expires_at"].isoformat(),
        "notice": (
            "Review this locked scope carefully — items marked 'To be confirmed' or 'Unclear' "
            "are NOT yet agreed. Identity is not verified on this link; anyone holding it can "
            "submit one decision. Download the A4 PDF to keep a copy for your records."
        ),
    }


def submit_client_approval(
    session: Session,
    *,
    raw_token: str,
    idempotency_key: str,
    decision: str,
    comment: str | None,
) -> dict[str, Any]:
    link = _lookup_approval_link(session, raw_token)
    workspace_id: uuid.UUID = link["workspace_id"]
    project_id: uuid.UUID = link["project_id"]
    version_id: uuid.UUID = link["scope_version_id"]
    link_id: uuid.UUID = link["id"]

    clean_comment = normalize_text(comment).strip() if comment is not None else ""
    if decision == "CHANGES_REQUESTED" and not clean_comment:
        raise ValidationDomainError("Please add a short comment explaining the requested changes.")
    if len(clean_comment) > 2000:
        raise ValidationDomainError("Comment must be 2,000 characters or fewer.")

    digest = _payload_digest({"decision": decision, "comment": clean_comment})
    set_workspace_context(session, workspace_id)

    if link["consumed_at"] is not None:
        if link["idempotency_key"] == idempotency_key and link["payload_hash"] == digest:
            return {
                "decided_at": link["consumed_at"].isoformat(),
                "decision": decision,
                "comment": clean_comment or None,
            }
        if link["idempotency_key"] == idempotency_key:
            raise IdempotencyConflictError("Idempotency-Key reused with different payload.")
        raise LinkGoneError("A decision has already been submitted using this link.")

    consumed_at = session.execute(
        text(
            """
            UPDATE links
            SET consumed_at = now(), idempotency_key = :ikey, payload_hash = :ph
            WHERE id = :lid AND consumed_at IS NULL AND revoked_at IS NULL
            RETURNING consumed_at
            """
        ),
        {"lid": link_id, "ikey": idempotency_key, "ph": digest},
    ).scalar_one_or_none()
    if consumed_at is None:
        raise LinkGoneError("A decision has already been submitted using this link.")

    session.execute(
        text(
            """
            INSERT INTO approvals (
                id, scope_version_id, project_id, workspace_id,
                method, decision, comment, message_id
            )
            VALUES (:id, :vid, :pid, :wid, 'LINK', :dec, :comment, NULL)
            """
        ),
        {
            "id": uuid.uuid4(),
            "vid": version_id,
            "pid": project_id,
            "wid": workspace_id,
            "dec": decision,
            "comment": clean_comment or None,
        },
    )
    record_event(session, "scope_decided", workspace_id)
    record_audit(session, "approval_link_used", "client", workspace_id)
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
        "decided_at": consumed_at.isoformat(),
        "decision": decision,
        "comment": clean_comment or None,
    }
