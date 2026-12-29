from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException, Request, status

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


def get_client_ip_hash(request: Request, settings: Settings) -> str:
    header_val = request.headers.get(settings.trusted_proxy_ip_header, "")
    raw_ip = header_val.split(",")[0].strip() if header_val else ""
    if not raw_ip and request.client:
        raw_ip = request.client.host
    return hash_ip(raw_ip or "unknown", settings.ip_hash_secret)


def get_raw_client_ip(request: Request, settings: Settings) -> str | None:
    header_val = request.headers.get(settings.trusted_proxy_ip_header, "")
    if header_val:
        return header_val.split(",")[0].strip() or None
    return request.client.host if request.client else None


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
            session_ttl_days=settings.session_ttl_days,
        )
    return AuthenticatedWorkspace(
        workspace_id=row["workspace_id"],
        session_token_hash=token_hash,
        csrf_hash=str(row["csrf_hash"]),
        expires_at=new_exp,
    )
