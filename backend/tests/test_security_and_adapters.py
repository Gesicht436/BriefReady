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

    prod = Settings(
        app_env="production",
        cookie_secure=True,
        app_origin="https://app.example/",
        ip_hash_secret="p" * 32,
        purge_cron_secret="q" * 32,
        turnstile_site_key="0x4AAAAAA_REAL_SITE_KEY",
        turnstile_secret_key="0x4AAAAAA_REAL_SECRET_KEY",
    )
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
        monkeypatch,
        APP_ENV="production",
        COOKIE_SECURE="true",
        APP_ORIGIN="https://app.example",
        IP_HASH_SECRET="p" * 32,
        PURGE_CRON_SECRET="q" * 32,
        TURNSTILE_SITE_KEY="0x4AAAAAA_REAL_SITE_KEY",
        TURNSTILE_SECRET_KEY="0x4AAAAAA_REAL_SECRET_KEY",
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
        monkeypatch,
        APP_ENV="production",
        COOKIE_SECURE="true",
        APP_ORIGIN="https://app.example",
        IP_HASH_SECRET="p" * 32,
        PURGE_CRON_SECRET="q" * 32,
        TURNSTILE_SITE_KEY="0x4AAAAAA_REAL_SITE_KEY",
        TURNSTILE_SECRET_KEY="0x4AAAAAA_REAL_SECRET_KEY",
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
        def __init__(
            self,
            status_code: int,
            payload: object = None,
            raise_json: bool = False,
            raw_bytes: bytes | None = None,
        ):
            self.status_code = status_code
            self._payload = payload
            self._raise_json = raise_json
            self._raw = raw_bytes

        async def __aenter__(self) -> _FakeResp:
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def aiter_bytes(self):
            if self._raw is not None:
                yield self._raw
            elif self._raise_json:
                yield b"{not-json"
            else:
                yield json.dumps(self._payload).encode("utf-8")

    def _patch_client(handler):
        class _FakeClient:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            async def __aenter__(self) -> _FakeClient:
                return self

            async def __aexit__(self, *args: Any) -> None:
                pass

            def stream(self, *args: Any, **kwargs: Any) -> Any:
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

    _patch_client(lambda: _FakeResp(200, raw_bytes=b"x" * 20_000))
    r_big = await v.verify("tok")
    assert r_big.ok is False and r_big.unavailable is True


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
        def __init__(self, status_code: int, content: str, raw_bytes: bytes | None = None):
            self.status_code = status_code
            self._content = content
            self._raw = raw_bytes

        async def __aenter__(self) -> _Resp:
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def aiter_bytes(self):
            if self._raw is not None:
                yield self._raw
            else:
                payload = {"choices": [{"message": {"content": self._content}}]}
                yield json.dumps(payload).encode("utf-8")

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

            def stream(self, *args: Any, **kwargs: Any) -> Any:
                nonlocal calls
                h = handlers[min(calls, len(handlers) - 1)]
                calls += 1
                if callable(h):

                    class _AsyncWrap:
                        async def __aenter__(self) -> Any:
                            return await h()

                        async def __aexit__(self, *args_inner: Any) -> None:
                            pass

                    return _AsyncWrap()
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


# ---------- High/Medium security regression tests ----------


def test_production_config_fails_closed_on_weak_or_test_values() -> None:
    base: dict[str, Any] = {
        "app_env": "production",
        "cookie_secure": True,
        "app_origin": "https://app.example",
        "ip_hash_secret": "a" * 32,
        "purge_cron_secret": "b" * 32,
        "turnstile_site_key": "0x4AAAAAA_REAL_SITE_KEY",
        "turnstile_secret_key": "0x4AAAAAA_REAL_SECRET_KEY",
    }
    Settings(**base)  # Valid prod config passes

    for bad_override in (
        {"cookie_secure": False},
        {"app_origin": "http://app.example"},
        {"ip_hash_secret": "short"},
        {"purge_cron_secret": "", "cron_secret": ""},
        {"turnstile_site_key": "1x00000000000000000000AA"},
        {"turnstile_secret_key": "1x0000000000000000000000000000000AA"},
        {"ai_mode": "live", "paid_llm_base_url": "http://insecure.example/v1"},
    ):
        with pytest.raises(ValueError, match="Invalid production configuration"):
            Settings(**{**base, **bad_override})


def test_xff_spoofing_uses_rightmost_trusted_hop() -> None:
    from starlette.requests import Request

    from briefready.api.deps import get_client_ip_hash

    settings = Settings(ip_hash_secret="k" * 32, trusted_proxy_hops=1)

    def _req(xff: str) -> Request:
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [(b"x-forwarded-for", xff.encode("latin1"))],
            "client": ("10.0.0.1", 1234),
        }
        return Request(scope)

    h1 = get_client_ip_hash(_req("1.1.1.1, 203.0.113.9"), settings)
    h2 = get_client_ip_hash(_req("9.9.9.9, 203.0.113.9"), settings)
    h_real = get_client_ip_hash(_req("203.0.113.9"), settings)
    assert h1 == h2 == h_real


@pytest.mark.asyncio
async def test_llm_adapter_caps_oversized_response_and_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clause = Clause(id=1, text="Build a website.", start=0, end=16)
    settings = Settings(
        ai_mode="prototype",
        openrouter_api_key="fake-key",
        openrouter_model="test/model",
        llm_total_timeout_seconds=2.0,
    )
    adapter = LLMAdapter(settings)

    class _StreamResp:
        def __init__(self, raw: bytes):
            self.status_code = 200
            self._raw = raw

        async def __aenter__(self) -> _StreamResp:
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def aiter_bytes(self):
            yield self._raw

    def _patch(raw: bytes) -> None:
        class _Client:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            async def __aenter__(self) -> _Client:
                return self

            async def __aexit__(self, *args: Any) -> None:
                pass

            def stream(self, *args: Any, **kwargs: Any) -> _StreamResp:
                return _StreamResp(raw)

        monkeypatch.setattr(httpx, "AsyncClient", _Client)

    # Response exceeding 256 KB falls back to rules
    _patch(b"x" * 270_000)
    fb_big = await adapter.extract_claims([clause])
    assert fb_big.mode == "rules" and fb_big.model_id == "rules-fallback"

    # Array exceeding 200 claims falls back to rules
    too_many = {
        "claims": [{"clause_id": 1, "quote": "website", "slot": "deliverables"} for _ in range(205)]
    }
    outer = json.dumps({"choices": [{"message": {"content": json.dumps(too_many)}}]}).encode()
    _patch(outer)
    fb_many = await adapter.extract_claims([clause])
    assert fb_many.mode == "rules" and fb_many.model_id == "rules-fallback"


def test_workspace_get_csrf_stable_and_nul_stripped_on_questions_and_link_expiry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _make_client(monkeypatch)
    ws = client.post("/api/workspace", headers={"X-Captcha-Token": "test-pass"})
    assert ws.status_code == 200
    csrf_initial = ws.json()["csrf_token"]
    try:
        # GET /api/workspace returns stable CSRF token across tabs (no rotation invalidation)
        g1 = client.get("/api/workspace")
        g2 = client.get("/api/workspace")
        assert g1.status_code == 200 and g2.status_code == 200
        assert g1.json()["csrf_token"] == csrf_initial
        assert g2.json()["csrf_token"] == csrf_initial

        proj = client.post(
            "/api/projects",
            headers={"X-CSRF-Token": csrf_initial, "X-Captcha-Token": "test-pass"},
            json={"title": "Sec test", "text": "Build a website."},
        ).json()
        pid = proj["id"]

        # NUL bytes in custom question body/options stripped (never 500!)
        q = client.post(
            f"/api/projects/{pid}/questions",
            headers={"X-CSRF-Token": csrf_initial},
            json={
                "slot": "features",
                "text": "Need\x00 gallery?",
                "options": [{"label": "Yes\x00 please"}, {"label": "No\x00 thanks"}],
            },
        )
        assert q.status_code == 201, q.text
        assert "\x00" not in q.json()["text"]
        assert all("\x00" not in o["label"] for o in q.json()["options"])

        # Approve & create link, verify naive and >30d expiry rejected with 422
        client.patch(
            f"/api/questions/{q.json()['id']}",
            headers={"X-CSRF-Token": csrf_initial},
            json={"approved": True, "revision": 1},
        )
        lk = client.post(
            f"/api/projects/{pid}/answer-links",
            headers={"X-CSRF-Token": csrf_initial},
            json={},
        ).json()

        r_naive = client.patch(
            f"/api/links/{lk['id']}",
            headers={"X-CSRF-Token": csrf_initial},
            json={"expires_at": "2027-01-05T00:00:00"},
        )
        assert r_naive.status_code == 422

        r_far = client.patch(
            f"/api/links/{lk['id']}",
            headers={"X-CSRF-Token": csrf_initial},
            json={"expires_at": "2099-01-01T00:00:00+00:00"},
        )
        assert r_far.status_code == 422
    finally:
        client.request(
            "DELETE",
            "/api/workspace",
            headers={"X-CSRF-Token": csrf_initial},
            json={"confirm": True},
        )


def test_turnstile_disabled_toggle_and_neon_url_normalization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = Settings(
        app_env="production",
        cookie_secure=True,
        app_origin="https://briefready.vercel.app",
        ip_hash_secret="a" * 32,
        cron_secret="b" * 32,
        turnstile_enabled=False,
        turnstile_site_key="",
        turnstile_secret_key="",
        database_url="postgres://u:p@ep-cool.neon.tech/neondb?sslmode=require",
        database_migration_url="postgresql://u:p@ep-cool.neon.tech/neondb?sslmode=require",
        database_purge_url="postgresql://purge:p@ep-cool.neon.tech/neondb?sslmode=require",
    )
    assert s.database_url.startswith("postgresql+psycopg://")
    assert s.database_migration_url.startswith("postgresql+psycopg://")
    assert s.database_purge_url.startswith("postgresql+psycopg://")

    client = _make_client(
        monkeypatch,
        APP_ENV="production",
        COOKIE_SECURE="true",
        APP_ORIGIN="https://briefready.vercel.app",
        IP_HASH_SECRET="a" * 32,
        CRON_SECRET="b" * 32,
        TURNSTILE_ENABLED="false",
        TURNSTILE_SITE_KEY="",
        TURNSTILE_SECRET_KEY="",
    )
    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    assert cfg.json()["turnstile_enabled"] is False
    # Works without X-Captcha-Token when TURNSTILE_ENABLED=false
    ws = client.post("/api/workspace", headers={"origin": "https://briefready.vercel.app"})
    assert ws.status_code == 200, ws.text
    csrf = ws.json()["csrf_token"]
    client.request(
        "DELETE",
        "/api/workspace",
        headers={"origin": "https://briefready.vercel.app", "X-CSRF-Token": csrf},
        json={"confirm": True},
    )
