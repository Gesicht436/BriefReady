from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from briefready.adapters.captcha import TurnstileVerifier
from briefready.adapters.llm import LLMAdapter
from briefready.config import Settings, get_settings
from briefready.db.session import reset_engine
from briefready.domain.models import Clause
from briefready.main import create_app
from briefready.security import (
    constant_time_equals,
    generate_secret_token,
    hash_ip,
    hash_secret,
)


def _make_client(monkeypatch: pytest.MonkeyPatch, **overrides: str) -> TestClient:
    env = {
        "APP_ENV": "test",
        "APP_ORIGIN": "http://testserver",
        "AI_MODE": "mock",
        "COOKIE_SECURE": "false",
        "IP_HASH_SECRET": f"test-sec-ip-{uuid.uuid4().hex}",
        "PURGE_CRON_SECRET": "test-purge-secret-xyz",
        "TURNSTILE_SECRET_KEY": "1x0000000000000000000000000000000AA",
    }
    env.update(overrides)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    reset_engine()
    return TestClient(create_app())


# ---------- security.py & config.py ----------


def test_security_primitives_entropy_and_constant_time() -> None:
    t1 = generate_secret_token()
    t2 = generate_secret_token()
    assert t1 != t2
    assert len(t1) >= 43  # 32 random bytes base64url
    assert len(hash_secret(t1)) == 64
    assert hash_secret(t1) == hash_secret(t1)
    assert hash_secret(t1) != hash_secret(t2)
    h1 = hash_ip("1.2.3.4", "k1")
    h2 = hash_ip("1.2.3.4", "k2")
    assert len(h1) == 64 and h1 != h2
    assert constant_time_equals("abc", "abc") is True
    assert constant_time_equals("abc", "abd") is False


def test_config_cookie_prefix_and_allowed_origins() -> None:
    dev = Settings(app_env="development", cookie_secure=False, app_origin="https://app.example/")
    assert dev.session_cookie_name == "briefready_session"
    assert "http://localhost:5173" in dev.allowed_origins
    assert "https://app.example" in dev.allowed_origins

    prod = Settings(app_env="production", cookie_secure=True, app_origin="https://app.example/")
    assert prod.session_cookie_name == "__Host-briefready_session"
    assert prod.allowed_origins == {"https://app.example"}


# ---------- Security headers, ASGI body limits, validation, origin, purge ----------


def test_security_headers_dev_vs_https_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    dev_client = _make_client(monkeypatch, COOKIE_SECURE="false")
    r = dev_client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "ai_mode": "mock"}
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "'wasm-unsafe-eval'" in csp
    assert "https://challenges.cloudflare.com" in csp
    assert "frame-ancestors 'none'" in csp
    assert "data:" in csp
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"
    assert "access-control-allow-origin" not in r.headers
    assert "strict-transport-security" not in r.headers

    prod_client = _make_client(
        monkeypatch, APP_ENV="production", COOKIE_SECURE="true", APP_ORIGIN="https://app.example"
    )
    rp = prod_client.get("/api/health")
    assert rp.status_code == 200
    assert "strict-transport-security" in rp.headers
    assert "max-age=63072000" in rp.headers["strict-transport-security"]


def test_body_size_limit_content_length_and_invalid_header(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _make_client(monkeypatch)
    # Over 64 KB via Content-Length
    huge = "x" * 65_537
    r413 = client.post("/api/workspace", content=huge, headers={"content-type": "application/json"})
    assert r413.status_code == 413
    assert r413.json()["code"] == "payload_too_large"

    # Invalid Content-Length header
    r400 = client.post(
        "/api/workspace",
        content="{}",
        headers={"content-type": "application/json", "content-length": "not-a-number"},
    )
    assert r400.status_code == 400
    assert r400.json()["code"] == "bad_request"


def test_body_size_limit_streaming_without_content_length(monkeypatch: pytest.MonkeyPatch) -> None:
    from briefready.api.middleware import SecurityHeadersAndSizeLimitMiddleware

    settings = Settings(max_body_bytes=64)
    sent: list[dict[str, Any]] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    chunks = [b"a" * 40, b"b" * 40]
    idx = 0

    async def receive() -> dict[str, Any]:
        nonlocal idx
        chunk = chunks[idx]
        idx += 1
        return {"type": "http.request", "body": chunk, "more_body": idx < len(chunks)}

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    mw = SecurityHeadersAndSizeLimitMiddleware(inner, settings)
    scope = {"type": "http", "method": "POST", "path": "/api/test", "headers": []}
    asyncio.run(mw(scope, receive, send))
    assert sent[0]["status"] == 413
    body = json.loads(sent[1]["body"].decode("utf-8"))
    assert body["code"] == "payload_too_large"


def test_origin_enforcement_and_production_missing_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    dev = _make_client(monkeypatch)
    evil = dev.post(
        "/api/workspace",
        headers={"origin": "https://evil.example", "x-captcha-token": "test-pass"},
    )
    assert evil.status_code == 403
    assert evil.json()["code"] == "origin_forbidden"

    prod = _make_client(
        monkeypatch, APP_ENV="production", COOKIE_SECURE="true", APP_ORIGIN="https://app.example"
    )
    missing = prod.post("/api/workspace", headers={"x-captcha-token": "test-pass"})
    assert missing.status_code == 403
    assert missing.json()["code"] == "origin_forbidden"


def test_unknown_fields_rejected_and_validation_never_echoes_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _make_client(monkeypatch)
    secret_marker = "SUPER_SECRET_MARKER_VALUE_98765"
    resp = client.post(
        "/api/workspace/restore",
        headers={"x-captcha-token": "test-pass"},
        json={"key": secret_marker, "unexpected_extra": "boom"},
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_error"
    assert secret_marker not in resp.text


def test_workspace_auth_csrf_and_log_leakage(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client = _make_client(monkeypatch)

    # Unauthenticated access rejected
    assert client.get("/api/workspace").status_code == 401
    assert client.get("/api/projects").status_code == 401

    ws = client.post("/api/workspace", headers={"x-captcha-token": "test-pass"})
    assert ws.status_code == 200, ws.text
    csrf = ws.json()["csrf_token"]
    recovery_key = ws.json()["recovery_url"].split("#", 1)[1]

    # Missing / wrong CSRF rejected
    no_csrf = client.post(
        "/api/projects",
        headers={"x-captcha-token": "test-pass"},
        json={"title": "T", "text": "Build a site."},
    )
    assert no_csrf.status_code == 403
    assert no_csrf.json()["code"] == "csrf_invalid"

    bad_csrf = client.post(
        "/api/projects",
        headers={"x-csrf-token": "wrong", "x-captcha-token": "test-pass"},
        json={"title": "T", "text": "Build a site."},
    )
    assert bad_csrf.status_code == 403

    # Log-leakage check with unique marker inside pasted client text
    marker = "CONFIDENTIAL_MARKER_ZZZ_42"
    proj = client.post(
        "/api/projects",
        headers={"x-csrf-token": csrf, "x-captcha-token": "test-pass"},
        json={"title": "Leak test", "text": f"Build a website for {marker}."},
    )
    assert proj.status_code == 201, proj.text
    try:
        logs = caplog.text
        assert marker not in logs
        assert recovery_key not in logs
        assert csrf not in logs
    finally:
        client.request(
            "DELETE", "/api/workspace", headers={"x-csrf-token": csrf}, json={"confirm": True}
        )


def test_purge_secret_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _make_client(monkeypatch)
    assert client.post("/api/internal/purge").status_code == 403
    assert (
        client.post("/api/internal/purge", headers={"x-purge-secret": "wrong"}).status_code == 403
    )
    # Valid via X-Purge-Secret
    ok1 = client.post("/api/internal/purge", headers={"x-purge-secret": "test-purge-secret-xyz"})
    assert ok1.status_code == 200
    assert "workspaces_deleted" in ok1.json()["result"]
    # Valid via Authorization: Bearer
    ok2 = client.post(
        "/api/internal/purge",
        headers={"authorization": "Bearer test-purge-secret-xyz"},
    )
    assert ok2.status_code == 200


# ---------- TurnstileVerifier ----------


@pytest.mark.asyncio
async def test_turnstile_verifier_test_keys_and_edge_cases() -> None:
    v_pass = TurnstileVerifier(
        "1x0000000000000000000000000000000AA", "https://example.test", env="test"
    )
    assert (await v_pass.verify(None)).ok is False
    assert (await v_pass.verify("   ")).ok is False
    assert (await v_pass.verify("a" * 4097)).ok is False
    assert (await v_pass.verify("test-pass")).ok is True
    for bad in ("invalid", "reused", "fail"):
        res = await v_pass.verify(bad)
        assert res.ok is False and res.unavailable is False

    v_fail = TurnstileVerifier(
        "2x0000000000000000000000000000000AA", "https://example.test", env="test"
    )
    assert (await v_fail.verify("anything")).ok is False


@pytest.mark.asyncio
async def test_turnstile_verifier_http_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeResp:
        def __init__(self, status_code: int, payload: object = None, raise_json: bool = False):
            self.status_code = status_code
            self._payload = payload
            self._raise_json = raise_json

        def json(self) -> object:
            if self._raise_json:
                raise ValueError("bad json")
            return self._payload

    def _patch_client(handler):
        class _FakeClient:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            async def __aenter__(self) -> _FakeClient:
                return self

            async def __aexit__(self, *args: Any) -> None:
                pass

            async def post(self, *args: Any, **kwargs: Any) -> Any:
                return handler()

        monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)

    v = TurnstileVerifier("real-secret", "https://verify.example", env="production")

    _patch_client(lambda: _FakeResp(200, {"success": True}))
    assert (await v.verify("tok", remote_ip="1.2.3.4")).ok is True

    _patch_client(lambda: _FakeResp(200, {"success": False}))
    r_fail = await v.verify("tok")
    assert r_fail.ok is False and r_fail.unavailable is False

    _patch_client(lambda: _FakeResp(500, {}))
    r_500 = await v.verify("tok")
    assert r_500.ok is False and r_500.unavailable is True

    _patch_client(lambda: _FakeResp(200, raise_json=True))
    r_bad_json = await v.verify("tok")
    assert r_bad_json.ok is False and r_bad_json.unavailable is True

    def _boom():
        raise httpx.ConnectError("down")

    _patch_client(_boom)
    r_net = await v.verify("tok")
    assert r_net.ok is False and r_net.unavailable is True


# ---------- LLMAdapter ----------


@pytest.mark.asyncio
async def test_llm_adapter_mock_empty_and_unconfigured() -> None:
    s_mock = Settings(ai_mode="mock")
    ad_mock = LLMAdapter(s_mock)
    empty = await ad_mock.extract_claims([])
    assert empty.claims == [] and empty.mode == "rules"

    c = Clause(id=1, text="Build a website.", start=0, end=16)
    prop = await ad_mock.extract_claims([c])
    assert prop.mode == "model" and prop.model_id == "mock-deterministic-v1"
    assert any(cl["quote"] == "website" for cl in prop.claims)

    s_unconf = Settings(ai_mode="prototype", openrouter_api_key="")
    prop_u = await LLMAdapter(s_unconf).extract_claims([c])
    assert prop_u.mode == "rules" and prop_u.model_id == "rules-fallback"


@pytest.mark.asyncio
async def test_llm_adapter_fences_retry_404_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    clause = Clause(id=1, text="Build a website.", start=0, end=16)
    settings = Settings(
        ai_mode="prototype",
        openrouter_api_key="fake-key",
        openrouter_model="test/model",
        llm_total_timeout_seconds=1.5,
    )
    adapter = LLMAdapter(settings)

    class _Resp:
        def __init__(self, status_code: int, content: str):
            self.status_code = status_code
            self._content = content

        def json(self) -> dict[str, Any]:
            return {"choices": [{"message": {"content": self._content}}]}

    calls = 0

    def _setup(handlers: list[Any]) -> None:
        nonlocal calls
        calls = 0

        class _Client:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            async def __aenter__(self) -> _Client:
                return self

            async def __aexit__(self, *args: Any) -> None:
                pass

            async def post(self, *args: Any, **kwargs: Any) -> Any:
                nonlocal calls
                h = handlers[min(calls, len(handlers) - 1)]
                calls += 1
                if callable(h):
                    return await h()
                return h

        monkeypatch.setattr(httpx, "AsyncClient", _Client)

    # 1. Markdown code-fence JSON accepted
    fenced = (
        '```json\n{"claims":[{"clause_id":1,"quote":"website","slot":"deliverables",'
        '"polarity":"INCLUDE","asserted":true,"vague":false}]}\n```'
    )
    _setup([_Resp(200, fenced)])
    ok = await adapter.extract_claims([clause])
    assert ok.mode == "model" and ok.model_id == "test/model" and len(ok.claims) == 1

    # 2. 500 retries once and succeeds
    _setup([_Resp(500, ""), _Resp(200, '{"claims":[]}')])
    retried = await adapter.extract_claims([clause])
    assert calls == 2 and retried.mode == "model"

    # 3. 404 does NOT retry and falls back to rules
    _setup([_Resp(404, "")])
    fb_404 = await adapter.extract_claims([clause])
    assert calls == 1 and fb_404.mode == "rules" and fb_404.model_id == "rules-fallback"

    # 4. Invalid schema falls back after retry
    _setup([_Resp(200, '{"wrong_key": 1}')])
    fb_bad = await adapter.extract_claims([clause])
    assert fb_bad.mode == "rules" and fb_bad.model_id == "rules-fallback"

    # 5. Timeout triggers rules fallback
    async def _slow() -> _Resp:
        await asyncio.sleep(5)
        return _Resp(200, '{"claims":[]}')

    _setup([_slow])
    fb_to = await adapter.extract_claims([clause])
    assert fb_to.mode == "rules" and fb_to.model_id == "rules-fallback"

    # 6. draft_questions parses fenced JSON and falls back on 500
    q_fenced = (
        '```json\n{"questions":[{"slot":"pages","body":"How many pages?",'
        '"options":["1 page","5 pages"]}]}\n```'
    )
    _setup([_Resp(200, q_fenced)])
    qs, mid = await adapter.draft_questions([("pages", None)])
    assert mid == "test/model" and qs[0]["slot"] == "pages"

    _setup([_Resp(500, "")])
    qs_fb, mid_fb = await adapter.draft_questions([("pages", None)])
    assert mid_fb == "static-library-v1" and len(qs_fb) == 1
