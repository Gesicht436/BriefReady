from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from briefready.db.session import set_workspace_context


def check_and_increment_rate_limit(
    session: Session,
    bucket_key: str,
    *,
    limit: int,
    window_seconds: int,
) -> tuple[bool, int]:
    """Database-backed atomic fixed-window rate limiter. Returns (allowed, retry_after_seconds)."""
    now = datetime.now(UTC)
    epoch = int(now.timestamp())
    window_start_epoch = epoch - (epoch % window_seconds)
    window_start = datetime.fromtimestamp(window_start_epoch, tz=UTC)
    retry_after = max(1, (window_start_epoch + window_seconds) - epoch)

    row = session.execute(
        text(
            """
            INSERT INTO rate_limits (bucket_key, window_start, count)
            VALUES (:bucket, :win, 1)
            ON CONFLICT (bucket_key, window_start)
            DO UPDATE SET count = rate_limits.count + 1
            RETURNING count
            """
        ),
        {"bucket": bucket_key, "win": window_start},
    ).one()
    session.commit()
    return (int(row[0]) <= limit, retry_after)


def is_daily_global_cap_reached(
    session: Session,
    counter_key: str,
    *,
    cap: int,
) -> bool:
    """Read-only check whether today's global counter has already reached cap."""
    if cap <= 0:
        return True
    today = datetime.now(UTC).date()
    row = session.execute(
        text("SELECT count FROM global_counters WHERE counter_key = :key AND day = :day"),
        {"key": counter_key, "day": today},
    ).first()
    return row is not None and int(row[0]) >= cap


def check_and_increment_daily_global_cap(
    session: Session,
    counter_key: str,
    *,
    cap: int,
) -> bool:
    """Increment a daily global counter and return True if within cap."""
    today = datetime.now(UTC).date()
    row = session.execute(
        text(
            """
            INSERT INTO global_counters (counter_key, day, count)
            VALUES (:key, :day, 1)
            ON CONFLICT (counter_key, day)
            DO UPDATE SET count = global_counters.count + 1
            RETURNING count
            """
        ),
        {"key": counter_key, "day": today},
    ).one()
    session.commit()
    return bool(int(row[0]) <= cap)


def record_audit(
    session: Session,
    action: str,
    actor: str,
    workspace_id: uuid.UUID | None = None,
) -> None:
    session.execute(
        text(
            """
            INSERT INTO security_audit (id, workspace_id, action, actor)
            VALUES (:id, :wid, :action, :actor)
            """
        ),
        {"id": uuid.uuid4(), "wid": workspace_id, "action": action, "actor": actor},
    )


def record_event(
    session: Session,
    event_type: str,
    workspace_id: uuid.UUID | None = None,
) -> None:
    session.execute(
        text(
            """
            INSERT INTO events (id, workspace_id, event_type)
            VALUES (:id, :wid, :event_type)
            """
        ),
        {"id": uuid.uuid4(), "wid": workspace_id, "event_type": event_type},
    )


def lookup_session(session: Session, token_hash: str) -> dict[str, Any] | None:
    row = (
        session.execute(
            text(
                "SELECT token_hash, workspace_id, csrf_hash, expires_at "
                "FROM lookup_session_by_hash(:h)"
            ),
            {"h": token_hash},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def lookup_workspace_by_recovery(session: Session, recovery_hash: str) -> uuid.UUID | None:
    row = session.execute(
        text("SELECT id FROM lookup_workspace_by_recovery_hash(:h)"),
        {"h": recovery_hash},
    ).first()
    return row.id if row else None


def create_workspace_and_session(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    recovery_hash: str,
    session_token_hash: str,
    csrf_hash: str,
    session_ttl_days: int,
) -> datetime:
    expires_at = datetime.now(UTC) + timedelta(days=session_ttl_days)
    set_workspace_context(session, workspace_id)
    session.execute(
        text(
            """
            INSERT INTO workspaces (id, recovery_hash)
            VALUES (:id, :recovery_hash)
            """
        ),
        {"id": workspace_id, "recovery_hash": recovery_hash},
    )
    session.execute(
        text(
            """
            INSERT INTO sessions (token_hash, workspace_id, csrf_hash, expires_at)
            VALUES (:token_hash, :workspace_id, :csrf_hash, :expires_at)
            """
        ),
        {
            "token_hash": session_token_hash,
            "workspace_id": workspace_id,
            "csrf_hash": csrf_hash,
            "expires_at": expires_at,
        },
    )
    record_audit(session, "workspace_created", "freelancer", workspace_id)
    session.commit()
    return expires_at


def touch_workspace_and_session(
    session: Session,
    *,
    workspace_id: uuid.UUID,
    session_token_hash: str,
    current_expires_at: datetime,
    session_ttl_days: int,
) -> datetime:
    """Throttle session/workspace expiry writes to avoid write amplification on polling GETs."""
    now = datetime.now(UTC)
    new_expires = now + timedelta(days=session_ttl_days)
    if (new_expires - current_expires_at) < timedelta(hours=1):
        return current_expires_at
    set_workspace_context(session, workspace_id)
    session.execute(
        text(
            "UPDATE workspaces SET last_active_at = now() "
            "WHERE id = :id AND last_active_at < now() - interval '1 hour'"
        ),
        {"id": workspace_id},
    )
    session.execute(
        text("UPDATE sessions SET expires_at = :exp WHERE token_hash = :h"),
        {"exp": new_expires, "h": session_token_hash},
    )
    session.commit()
    return new_expires
