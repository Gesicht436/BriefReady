from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from briefready.config import get_settings
from briefready.db.session import reset_engine
from briefready.main import create_app


def _setup(monkeypatch: pytest.MonkeyPatch, **overrides: str) -> TestClient:
    env = {
        "APP_ENV": "test",
        "APP_ORIGIN": "http://testserver",
        "AI_MODE": "mock",
        "COOKIE_SECURE": "false",
        "IP_HASH_SECRET": f"test-s5-ip-{uuid.uuid4().hex}",
        "PURGE_CRON_SECRET": "test-s5-purge",
        "TURNSTILE_SECRET_KEY": "1x0000000000000000000000000000000AA",
        "DAILY_GLOBAL_MODEL_CALL_CAP": "200",
    }
    env.update(overrides)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    reset_engine()
    return TestClient(create_app())


def _create_ws_and_proj(client: TestClient, title: str, body: str) -> tuple[str, dict]:
    ws = client.post("/api/workspace", headers={"X-Captcha-Token": "test-pass"})
    assert ws.status_code == 200
    csrf = ws.json()["csrf_token"]
    proj = client.post(
        "/api/projects",
        headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
        json={"title": title, "text": body},
    )
    assert proj.status_code == 201, proj.text
    return csrf, proj.json()


def _delete_ws(client: TestClient, csrf: str) -> None:
    client.request(
        "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf}, json={"confirm": True}
    )


def test_stage5_pre_lock_reply_produces_no_changes_and_post_lock_diffs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _setup(monkeypatch)
    other = TestClient(create_app())
    csrf, proj = _create_ws_and_proj(
        client,
        "Bakery v1",
        "Build a 5-page website. Launch 15 May.",
    )
    other_csrf, _ = _create_ws_and_proj(other, "Other", "Build an app.")
    pid = proj["id"]

    try:
        # 1. Before any scope version is locked, pasting REPLY creates NO changes
        pre_reply = client.post(
            f"/api/projects/{pid}/messages",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={"kind": "REPLY", "text": "Also add a logo.", "revision": proj["revision"]},
        )
        assert pre_reply.status_code == 200
        assert pre_reply.json()["changes"] == []

        # 2. Lock v1
        rev = pre_reply.json()["revision"]
        v1 = client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": rev},
        )
        assert v1.status_code == 201
        v1_id = v1.json()["id"]

        # Create an approval link for v1 (should be revoked when a change is accepted!)
        tok1 = (
            client.post(
                f"/api/scope-versions/{v1_id}/approval-links",
                headers={"X-CSRF-Token": csrf},
            )
            .json()["url"]
            .split("#", 1)[1]
        )

        # 3. Paste FOLLOWUP with CHANGED (8 pages), REMOVES/NEW, REPEAT (website), and Unclear
        rev = client.get(f"/api/projects/{pid}").json()["revision"]
        follow = client.post(
            f"/api/projects/{pid}/messages",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={
                "kind": "FOLLOWUP",
                "text": ("Make it a 8-page website quickly. We don't need a logo. Launch 20 June."),
                "revision": rev,
            },
        )
        assert follow.status_code == 200, follow.text
        data = follow.json()

        # Verify FOLLOWUP kind persisted in messages
        assert any(m["kind"] == "FOLLOWUP" for m in data["messages"])

        # Unclear follow-up claim ("quickly") triggered unapproved AI draft question!
        assert any(q["slot"] == "dates" and q["approved"] is False for q in data["questions"])

        changes = data["changes"]
        assert len(changes) >= 3
        outcomes_by_quote = {c["new_quote"].lower(): c for c in changes}
        assert outcomes_by_quote["8-page"]["outcome"] == "CHANGED"
        assert outcomes_by_quote["8-page"]["old_quote"] == "5-page"
        assert outcomes_by_quote["20 june"]["outcome"] == "CHANGED"
        assert outcomes_by_quote["website"]["outcome"] == "REPEAT"
        assert outcomes_by_quote["logo"]["outcome"] == "REMOVES"

        # 4. Cross-workspace PATCH /api/changes/{id} returns 404
        chg_pages = outcomes_by_quote["8-page"]
        assert (
            other.patch(
                f"/api/changes/{chg_pages['id']}",
                headers={"X-CSRF-Token": other_csrf},
                json={"decision": "ACCEPTED", "revision": chg_pages["revision"]},
            ).status_code
            == 404
        )

        # 5. Accept CHANGED (8 pages) -> creates v2 and revokes v1 approval link!
        acc = client.patch(
            f"/api/changes/{chg_pages['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"decision": "ACCEPTED", "revision": chg_pages["revision"]},
        )
        assert acc.status_code == 200, acc.text
        acc_body = acc.json()
        assert acc_body["change"]["decision"] == "ACCEPTED"
        assert acc_body["new_version_id"] is not None

        # Stale / already decided -> 409
        assert (
            client.patch(
                f"/api/changes/{chg_pages['id']}",
                headers={"X-CSRF-Token": csrf},
                json={"decision": "REJECTED", "revision": chg_pages["revision"]},
            ).status_code
            == 409
        )

        # v1 approval link is now revoked (410 Gone)
        assert (
            client.get(
                "/api/client/approval", headers={"Authorization": f"Bearer {tok1}"}
            ).status_code
            == 410
        )

        # Verify v2 snapshot has 8-page, v1 keeps 5-page, and live Brief hides superseded 5-page
        det = client.get(f"/api/projects/{pid}").json()
        sv1 = next(sv for sv in det["scope_versions"] if sv["sequence"] == 1)
        sv2 = next(sv for sv in det["scope_versions"] if sv["sequence"] == 2)
        assert any(i["quote"] == "5-page" for i in sv1["content"]["confirmed_inclusions"])
        assert any(i["quote"] == "8-page" for i in sv2["content"]["confirmed_inclusions"])
        assert not any(i["quote"] == "5-page" for i in sv2["content"]["confirmed_inclusions"])
        live_quotes = {i["quote"].lower() for i in det["analysis"]["items"]}
        assert "8-page" in live_quotes
        assert "5-page" not in live_quotes

        # 6. Accept REPEAT -> ALSO creates new scope version v3 (user choice A2)
        chg_rep = outcomes_by_quote["website"]
        acc_rep = client.patch(
            f"/api/changes/{chg_rep['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"decision": "ACCEPTED", "revision": chg_rep["revision"]},
        )
        assert acc_rep.status_code == 200
        assert acc_rep.json()["new_version_id"] is not None
        assert len(client.get(f"/api/projects/{pid}").json()["scope_versions"]) == 3

        # 7. Reject REMOVES -> does NOT create a new scope version
        chg_rem = outcomes_by_quote["logo"]
        rej = client.patch(
            f"/api/changes/{chg_rem['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"decision": "REJECTED", "revision": chg_rem["revision"]},
        )
        assert rej.status_code == 200
        assert rej.json()["new_version_id"] is None
        assert rej.json()["change"]["decision"] == "REJECTED"
        assert len(client.get(f"/api/projects/{pid}").json()["scope_versions"]) == 3

        # 8. Confirm change_decided event recorded in content-free events table
        owner_engine = create_engine(get_settings().database_migration_url, future=True)
        try:
            with owner_engine.connect() as conn:
                cnt = conn.execute(
                    text("SELECT count(*) FROM events WHERE event_type = 'change_decided'")
                ).scalar_one()
                assert cnt >= 3
        finally:
            owner_engine.dispose()
    finally:
        _delete_ws(client, csrf)
        _delete_ws(other, other_csrf)


def test_stage5_review_change_requires_explicit_outcome_and_reply_triggers_diff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _setup(monkeypatch)
    csrf, proj = _create_ws_and_proj(client, "Review test", "Build a 5-page website.")
    pid = proj["id"]
    try:
        v1 = client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": proj["revision"]},
        ).json()
        locked_website_id = v1["content"]["confirmed_inclusions"][0]["id"]

        # Paste REPLY (user choice A1: REPLY also diffs against locked version!)
        rev = client.get(f"/api/projects/{pid}").json()["revision"]
        reply = client.post(
            f"/api/projects/{pid}/messages",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={
                "kind": "REPLY",
                "text": "Actually make it a web dashboard portal.",
                "revision": rev,
            },
        )
        assert reply.status_code == 200
        changes = reply.json()["changes"]
        review_chg = next((c for c in changes if c["outcome"] == "REVIEW"), None)
        assert review_chg is not None

        # Accepting REVIEW without confirming concrete outcome -> 422
        bad = client.patch(
            f"/api/changes/{review_chg['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"decision": "ACCEPTED", "revision": review_chg["revision"]},
        )
        assert bad.status_code == 422

        # Confirming outcome=CHANGED + locked_item_id -> 200 + v2 created
        ok = client.patch(
            f"/api/changes/{review_chg['id']}",
            headers={"X-CSRF-Token": csrf},
            json={
                "decision": "ACCEPTED",
                "outcome": "CHANGED",
                "locked_item_id": locked_website_id,
                "revision": review_chg["revision"],
            },
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["change"]["outcome"] == "CHANGED"
        assert ok.json()["new_version_id"] is not None
    finally:
        _delete_ws(client, csrf)


def test_stage5_stale_second_change_on_superseded_item_returns_409(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _setup(monkeypatch)
    csrf, proj = _create_ws_and_proj(client, "Stale change test", "Build a 5-page website.")
    pid = proj["id"]
    try:
        client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": proj["revision"]},
        )
        # Follow-up 1 proposes changing 5-page -> 8-page
        rev = client.get(f"/api/projects/{pid}").json()["revision"]
        f1 = client.post(
            f"/api/projects/{pid}/messages",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={"kind": "FOLLOWUP", "text": "Make it an 8-page site.", "revision": rev},
        ).json()
        c1 = next(c for c in f1["changes"] if c["new_quote"].lower() == "8-page")

        # Follow-up 2 ALSO proposes changing the same v1 5-page -> 10-page
        f2 = client.post(
            f"/api/projects/{pid}/messages",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={
                "kind": "FOLLOWUP",
                "text": "Make it a 10-page site.",
                "revision": f1["revision"],
            },
        ).json()
        c2 = next(c for c in f2["changes"] if c["new_quote"].lower() == "10-page")

        # Accept c1 -> supersedes 5-page and creates v2
        r1 = client.patch(
            f"/api/changes/{c1['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"decision": "ACCEPTED", "revision": c1["revision"]},
        )
        assert r1.status_code == 200, r1.text

        # Now accepting stale c2 (targets v1's 5-page which is no longer in v2) -> 409
        r2 = client.patch(
            f"/api/changes/{c2['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"decision": "ACCEPTED", "revision": c2["revision"]},
        )
        assert r2.status_code == 409
    finally:
        _delete_ws(client, csrf)
