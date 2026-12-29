from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from briefready.config import get_settings
from briefready.db.session import reset_engine
from briefready.main import create_app


def _setup(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AI_MODE", "mock")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("IP_HASH_SECRET", f"test-stage4-ip-{uuid.uuid4().hex}")
    monkeypatch.setenv("PURGE_CRON_SECRET", "test-stage4-purge-secret")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "1x0000000000000000000000000000000AA")
    get_settings.cache_clear()
    reset_engine()
    return TestClient(create_app())


def _create_ws_and_project(client: TestClient, title: str, text: str) -> tuple[str, dict]:
    ws = client.post("/api/workspace", headers={"X-Captcha-Token": "test-pass"})
    assert ws.status_code == 200
    csrf = ws.json()["csrf_token"]
    proj = client.post(
        "/api/projects",
        headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
        json={"title": title, "text": text},
    )
    assert proj.status_code == 201, proj.text
    return csrf, proj.json()


def test_stage4_scope_lock_immutability_and_approval_link_revocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_client = _setup(monkeypatch)
    other_ws_client = TestClient(create_app())
    client_browser = TestClient(create_app())

    csrf, proj = _create_ws_and_project(
        app_client,
        "Bakery website scope",
        "Build a modern 5-page website quickly. We don't need a blog.",
    )
    other_csrf, _ = _create_ws_and_project(other_ws_client, "Other", "Build an app.")
    pid = proj["id"]

    try:
        # 1. Stale revision returns 409
        bad_lock = app_client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": proj["revision"] + 99},
        )
        assert bad_lock.status_code == 409

        # 2. Lock v1
        lock1 = app_client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": proj["revision"]},
        )
        assert lock1.status_code == 201, lock1.text
        v1 = lock1.json()
        assert v1["sequence"] == 1
        assert len(v1["content"]["confirmed_inclusions"]) >= 1
        assert len(v1["content"]["to_be_confirmed"]) >= 1
        rev_after_v1 = app_client.get(f"/api/projects/{pid}").json()["revision"]

        # Dashboard state is now 'locked'
        assert app_client.get(f"/api/projects/{pid}").json()["state"] == "locked"

        # 3. Cross-workspace access returns 404
        assert (
            other_ws_client.post(
                f"/api/scope-versions/{v1['id']}/approval-links",
                headers={"X-CSRF-Token": other_csrf},
            ).status_code
            == 404
        )

        # 4. Create approval link for v1
        ap_link1 = app_client.post(
            f"/api/scope-versions/{v1['id']}/approval-links",
            headers={"X-CSRF-Token": csrf},
        )
        assert ap_link1.status_code == 201
        tok1 = ap_link1.json()["url"].split("#", 1)[1]

        # Unified link purpose check returns APPROVE_SCOPE
        purpose = client_browser.get(
            "/api/client/link", headers={"Authorization": f"Bearer {tok1}"}
        )
        assert purpose.status_code == 200
        assert purpose.json()["purpose"] == "APPROVE_SCOPE"

        # 5. Edit brief AFTER v1 locked -> v1 snapshot stays untouched!
        added = app_client.post(
            f"/api/projects/{pid}/items",
            headers={"X-CSRF-Token": csrf},
            json={
                "slot": "hosting_upkeep",
                "text": "Added after v1",
                "revision": rev_after_v1,
            },
        )
        assert added.status_code == 201
        rev_after_add = added.json()["revision"]

        # 6. Lock v2 -> MUST revoke v1's unused approval link!
        lock2 = app_client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": rev_after_add},
        )
        assert lock2.status_code == 201
        v2 = lock2.json()
        assert v2["sequence"] == 2
        assert len(v2["content"]["proposed_by_freelancer"]) == 1

        # Verify v1 snapshot STILL has 0 freelancer proposals
        detail = app_client.get(f"/api/projects/{pid}").json()
        stored_v1 = next(sv for sv in detail["scope_versions"] if sv["sequence"] == 1)
        assert stored_v1["content"]["proposed_by_freelancer"] == []

        # v1 approval link is now revoked -> 410 Gone
        assert (
            client_browser.get(
                "/api/client/approval", headers={"Authorization": f"Bearer {tok1}"}
            ).status_code
            == 410
        )

        # 7. Create approval link for v2 and approve offline
        ap_link2 = app_client.post(
            f"/api/scope-versions/{v2['id']}/approval-links",
            headers={"X-CSRF-Token": csrf},
        )
        assert ap_link2.status_code == 201
        tok2 = ap_link2.json()["url"].split("#", 1)[1]

        view2 = client_browser.get(
            "/api/client/approval", headers={"Authorization": f"Bearer {tok2}"}
        )
        assert view2.status_code == 200
        assert view2.json()["sequence"] == 2

        # Requesting changes without comment -> 422
        missing_comment = client_browser.post(
            "/api/client/approval",
            headers={"Authorization": f"Bearer {tok2}", "Idempotency-Key": "ap-err"},
            json={"decision": "CHANGES_REQUESTED", "comment": "   "},
        )
        assert missing_comment.status_code == 422

        # Approve with Idempotency-Key
        ok = client_browser.post(
            "/api/client/approval",
            headers={"Authorization": f"Bearer {tok2}", "Idempotency-Key": "ap-ok-1"},
            json={"decision": "APPROVED", "comment": "Looks great!"},
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["decision"] == "APPROVED"

        # Replay returns exact same decided_at
        replay = client_browser.post(
            "/api/client/approval",
            headers={"Authorization": f"Bearer {tok2}", "Idempotency-Key": "ap-ok-1"},
            json={"decision": "APPROVED", "comment": "Looks great!"},
        )
        assert replay.status_code == 200
        assert replay.json()["decided_at"] == ok.json()["decided_at"]

        # Same key with different payload -> 409
        conflict = client_browser.post(
            "/api/client/approval",
            headers={"Authorization": f"Bearer {tok2}", "Idempotency-Key": "ap-ok-1"},
            json={"decision": "CHANGES_REQUESTED", "comment": "Actually wait"},
        )
        assert conflict.status_code == 409

        # New key on consumed link -> 410
        gone = client_browser.post(
            "/api/client/approval",
            headers={"Authorization": f"Bearer {tok2}", "Idempotency-Key": "ap-ok-2"},
            json={"decision": "APPROVED"},
        )
        assert gone.status_code == 410

        # Project state is now 'approved'
        assert app_client.get(f"/api/projects/{pid}").json()["state"] == "approved"
    finally:
        app_client.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf}, json={"confirm": True}
        )
        other_ws_client.request(
            "DELETE",
            "/api/workspace",
            headers={"X-CSRF-Token": other_csrf},
            json={"confirm": True},
        )


def test_stage4_pasted_reply_approval(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _setup(monkeypatch)
    csrf, proj = _create_ws_and_project(client, "Logo kit", "Design a logo.")
    pid = proj["id"]
    try:
        lock = client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": proj["revision"]},
        )
        vid = lock.json()["id"]

        rec = client.post(
            f"/api/scope-versions/{vid}/approvals",
            headers={"X-CSRF-Token": csrf},
            json={
                "reply_text": "Please change the deadline to 20 June before we proceed.",
                "decision": "CHANGES_REQUESTED",
            },
        )
        assert rec.status_code == 201, rec.text
        data = rec.json()
        assert data["method"] == "PASTED_REPLY"
        assert data["decision"] == "CHANGES_REQUESTED"

        detail = client.get(f"/api/projects/{pid}").json()
        assert detail["scope_versions"][0]["approvals"][0]["method"] == "PASTED_REPLY"
    finally:
        client.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf}, json={"confirm": True}
        )
