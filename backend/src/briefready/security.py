from __future__ import annotations

import hashlib
import hmac
import secrets


def generate_secret_token() -> str:
    """Generate a 256-bit cryptographically random URL-safe secret."""
    return secrets.token_urlsafe(32)


def hash_secret(token: str) -> str:
    """SHA-256 hex digest for storing 256-bit random secrets."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_ip(raw_ip: str, key: str) -> str:
    """Keyed HMAC-SHA256 hash of a client IP so raw IPs are never stored or logged."""
    return hmac.new(key.encode("utf-8"), raw_ip.encode("utf-8"), hashlib.sha256).hexdigest()


def derive_csrf_token(session_token: str) -> str:
    """Derive a session-bound CSRF token without mutating the DB on every GET."""
    return hmac.new(
        b"briefready-csrf-v1",
        session_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
