from __future__ import annotations

import ipaddress
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException, Request, status
from sqlalchemy import text

from briefready.adapters.captcha import TurnstileVerifier
from briefready.config import Settings, get_settings
from briefready.db.repositories import (
    check_and_increment_rate_limit,
    lookup_session,
    touch_workspace_and_session,
)
from briefready.db.session import db_session
from briefready.security import constant_time_equals, hash_ip, hash_secret


@dataclass(frozen=True, slots=True)
class AuthenticatedWorkspace:
    workspace_id: uuid.UUID
    session_token_hash: str
    csrf_hash: str
    expires_at: datetime


def _parse_valid_ip(candidate: str) -> str | None:
    try:
        return str(ipaddress.ip_address(candidate.strip()))
    except ValueError:
        return None


def get_raw_client_ip(request: Request, settings: Settings) -> str | None:
    header_val = request.headers.get(settings.trusted_proxy_ip_header, "")
    if header_val:
        # Take from the right to resist client-supplied leftmost X-Forwarded-For spoofing.
        parts = [p.strip() for p in header_val.split(",") if p.strip()]
        if parts:
            idx = max(0, len(parts) - settings.trusted_proxy_hops)
            parsed = _parse_valid_ip(parts[idx])
            if parsed is not None:
                return parsed
    if request.client:
        return _parse_valid_ip(request.client.host) or request.client.host
    return None


def get_client_ip_hash(request: Request, settings: Settings) -> str:
    raw_ip = get_raw_client_ip(request, settings)
    return hash_ip(raw_ip or "unknown", settings.ip_hash_secret)


def check_origin(request: Request, settings: Settings) -> None:
    """Enforce same-origin on cookie-authenticated writes and workspace creation/restore."""
    origin = request.headers.get("origin")
    if origin is None:
        # Reject missing Origin in production; allow TestClient without Origin in dev/test
        if settings.app_env == "production":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "origin_forbidden", "message": "Missing Origin header."},
            )
        return
    if origin.rstrip("/") not in settings.allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "origin_forbidden", "message": "Request origin is not allowed."},
        )


def enforce_rate_limit(
    bucket_key: str,
    *,
    limit: int,
    window_seconds: int,
) -> None:
    with db_session() as s:
        allowed, retry_after = check_and_increment_rate_limit(
            s,
            bucket_key,
            limit=limit,
            window_seconds=window_seconds,
        )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(retry_after)},
            detail={
                "code": "rate_limited",
                "message": f"Too many requests. Try again in {retry_after} seconds.",
            },
        )


async def verify_captcha(request: Request, settings: Settings) -> None:
    if not settings.turnstile_enabled:
        return
    token = request.headers.get("x-captcha-token")
    verifier = TurnstileVerifier(
        secret_key=settings.turnstile_secret_key,
        verify_url=settings.turnstile_verify_url,
        env=settings.app_env,
    )
    result = await verifier.verify(token, remote_ip=get_raw_client_ip(request, settings))
    if not result.ok:
        code = (
            status.HTTP_503_SERVICE_UNAVAILABLE if result.unavailable else status.HTTP_403_FORBIDDEN
        )
        raise HTTPException(
            status_code=code,
            detail={
                "code": "captcha_unavailable" if result.unavailable else "captcha_failed",
                "message": result.error_message or "Verification failed. Please retry.",
            },
        )


def require_workspace(
    request: Request,
    *,
    require_csrf: bool = False,
) -> AuthenticatedWorkspace:
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "No active workspace session found."},
        )
    token_hash = hash_secret(raw_token)
    with db_session() as s:
        row = lookup_session(s, token_hash)
        if not row:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "code": "unauthorized",
                    "message": "Workspace session is invalid or expired.",
                },
            )
        expires_at: datetime = row["expires_at"]
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            s.execute(
                text("SELECT set_config('app.workspace_id', :wid, true)"),
                {"wid": str(row["workspace_id"])},
            )
            s.execute(text("DELETE FROM sessions WHERE token_hash = :th"), {"th": token_hash})
            s.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "session_expired", "message": "Workspace session has expired."},
            )
        if require_csrf:
            check_origin(request, settings)
            csrf_token = request.headers.get("x-csrf-token", "")
            if not csrf_token or not constant_time_equals(
                hash_secret(csrf_token), str(row["csrf_hash"])
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={"code": "csrf_invalid", "message": "Missing or invalid CSRF token."},
                )
        new_exp = touch_workspace_and_session(
            s,
            workspace_id=row["workspace_id"],
            session_token_hash=token_hash,
            current_expires_at=expires_at,
            session_ttl_days=settings.session_ttl_days,
        )
    return AuthenticatedWorkspace(
        workspace_id=row["workspace_id"],
        session_token_hash=token_hash,
        csrf_hash=str(row["csrf_hash"]),
        expires_at=new_exp,
    )
