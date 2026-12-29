from __future__ import annotations

from fastapi.testclient import TestClient

from briefready.config import get_settings
from briefready.main import create_app


def _make_client(monkeypatch) -> TestClient:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AI_MODE", "mock")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("IP_HASH_SECRET", "test-ip-hash-secret")
    monkeypatch.setenv("PURGE_CRON_SECRET", "test-purge-secret")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "1x0000000000000000000000000000000AA")
    get_settings.cache_clear()
    return TestClient(create_app())


def test_health_and_security_headers(monkeypatch) -> None:
    client = _make_client(monkeypatch)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "ai_mode": "mock"}
    assert "default-src 'self'" in resp.headers["content-security-policy"]
    assert "challenges.cloudflare.com" in resp.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in resp.headers["content-security-policy"]
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["referrer-policy"] == "no-referrer"
    assert resp.headers["cache-control"] == "no-store"
    assert "access-control-allow-origin" not in resp.headers


def test_body_size_limit_returns_413(monkeypatch) -> None:
    client = _make_client(monkeypatch)
    huge = "x" * 70_000
    resp = client.post("/api/workspace", content=huge, headers={"content-type": "application/json"})
    assert resp.status_code == 413
    assert resp.json()["code"] == "payload_too_large"


def test_workspace_requires_auth_for_projects(monkeypatch) -> None:
    client = _make_client(monkeypatch)
    resp = client.get("/api/projects")
    assert resp.status_code == 401
    assert resp.json()["code"] == "unauthorized"


def test_purge_rejects_wrong_secret(monkeypatch) -> None:
    client = _make_client(monkeypatch)
    resp = client.post("/api/internal/purge", headers={"x-purge-secret": "wrong"})
    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


def test_unknown_origin_rejected_on_workspace_create(monkeypatch) -> None:
    client = _make_client(monkeypatch)
    resp = client.post(
        "/api/workspace",
        headers={"origin": "https://evil.example", "x-captcha-token": "test-pass"},
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "origin_forbidden"
