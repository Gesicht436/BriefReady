from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from briefready.db.repositories import lookup_workspace_by_recovery, record_audit
from briefready.db.session import set_workspace_context
from briefready.security import derive_csrf_token, generate_secret_token, hash_secret


def restore_workspace_session(
    session: Session,
    *,
    recovery_key: str,
    session_ttl_days: int,
) -> tuple[uuid.UUID, str, str, datetime] | None:
    """Validate recovery key and issue a brand-new session + CSRF token."""
    recovery_hash = hash_secret(recovery_key.strip())
    workspace_id = lookup_workspace_by_recovery(session, recovery_hash)
    if workspace_id is None:
        return None

    session_token = generate_secret_token()
    csrf_token = derive_csrf_token(session_token)
    expires_at = datetime.now(UTC) + timedelta(days=session_ttl_days)

    set_workspace_context(session, workspace_id)
    session.execute(
        text(
            """
            INSERT INTO sessions (token_hash, workspace_id, csrf_hash, expires_at)
            VALUES (:th, :wid, :ch, :exp)
            """
        ),
        {
            "th": hash_secret(session_token),
            "wid": workspace_id,
            "ch": hash_secret(csrf_token),
            "exp": expires_at,
        },
    )
    session.execute(
        text("UPDATE workspaces SET last_active_at = now() WHERE id = :id"),
        {"id": workspace_id},
    )
    record_audit(session, "workspace_restored", "freelancer", workspace_id)
    session.commit()
    return workspace_id, csrf_token, session_token, expires_at


def rotate_recovery_link(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    current_session_hash: str,
    end_other_sessions: bool,
) -> str:
    """Replace recovery key (revoking old one) and optionally invalidate all other sessions."""
    new_key = generate_secret_token()
    set_workspace_context(session, workspace_id)
    session.execute(
        text(
            """
            UPDATE workspaces
            SET recovery_hash = :rh, last_active_at = now()
            WHERE id = :id
            """
        ),
        {"rh": hash_secret(new_key), "id": workspace_id},
    )
    if end_other_sessions:
        session.execute(
            text(
                """
                DELETE FROM sessions
                WHERE workspace_id = :wid AND token_hash <> :curr
                """
            ),
            {"wid": workspace_id, "curr": current_session_hash},
        )
    record_audit(session, "recovery_link_replaced", "freelancer", workspace_id)
    session.commit()
    return new_key


def forget_current_session(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    session_token_hash: str,
) -> None:
    set_workspace_context(session, workspace_id)
    session.execute(
        text("DELETE FROM sessions WHERE token_hash = :th"),
        {"th": session_token_hash},
    )
    record_audit(session, "session_forgotten", "freelancer", workspace_id)
    session.commit()


def delete_workspace_permanently(
    session: Session,
    *,
    workspace_id: uuid.UUID,
) -> None:
    """Delete workspace and cascade all projects/messages/items/sessions/links."""
    set_workspace_context(session, workspace_id)
    record_audit(session, "workspace_deleted", "freelancer", None)
    session.execute(
        text("DELETE FROM workspaces WHERE id = :id"),
        {"id": workspace_id},
    )
    session.commit()
