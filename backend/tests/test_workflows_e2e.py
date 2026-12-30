from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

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
        "IP_HASH_SECRET": f"test-e2e-ip-{uuid.uuid4().hex}",
        "PURGE_CRON_SECRET": "test-e2e-purge",
        "TURNSTILE_SECRET_KEY": "1x0000000000000000000000000000000AA",
        "DAILY_GLOBAL_MODEL_CALL_CAP": "200",
    }
    env.update(overrides)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    reset_engine()
    return TestClient(create_app())


def _create_ws(client: TestClient) -> tuple[str, str]:
    ws = client.post("/api/workspace", headers={"X-Captcha-Token": "test-pass"})
    assert ws.status_code == 200, ws.text
    return ws.json()["csrf_token"], ws.json()["recovery_url"].split("#", 1)[1]


def _create_project(client: TestClient, csrf: str, title: str, msg: str) -> dict:
    r = client.post(
        "/api/projects",
        headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
        json={"title": title, "text": msg},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _delete_ws(client: TestClient, csrf: str) -> None:
    client.request(
        "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf}, json={"confirm": True}
    )


def test_workspace_rotate_keep_or_end_sessions_forget_and_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup(monkeypatch)
    app = create_app()
    b1, b2 = TestClient(app), TestClient(app)
    csrf1, key1 = _create_ws(b1)

    r2 = b2.post(
        "/api/workspace/restore", headers={"X-Captcha-Token": "test-pass"}, json={"key": key1}
    )
    assert r2.status_code == 200
    csrf2 = r2.json()["csrf_token"]

    # Rotate keeping other sessions
    rot_keep = b2.post(
        "/api/workspace/recovery-link",
        headers={"X-CSRF-Token": csrf2},
        json={"end_other_sessions": False},
    )
    assert rot_keep.status_code == 200
    key2 = rot_keep.json()["recovery_url"].split("#", 1)[1]
    assert key2 != key1
    assert b1.get("/api/projects").status_code == 200
    assert (
        b1.post(
            "/api/workspace/restore", headers={"X-Captcha-Token": "test-pass"}, json={"key": key1}
        ).status_code
        == 401
    )

    # Rotate ending other sessions
    rot_end = b2.post(
        "/api/workspace/recovery-link",
        headers={"X-CSRF-Token": csrf2},
        json={"end_other_sessions": True},
    )
    key3 = rot_end.json()["recovery_url"].split("#", 1)[1]
    assert b1.get("/api/projects").status_code == 401

    # Forget b2
    assert b2.post("/api/workspace/forget", headers={"X-CSRF-Token": csrf2}).status_code == 204
    assert b2.get("/api/projects").status_code == 401

    # Restore with key3 and permanently delete workspace
    r3 = b1.post(
        "/api/workspace/restore", headers={"X-Captcha-Token": "test-pass"}, json={"key": key3}
    )
    assert r3.status_code == 200
    csrf3 = r3.json()["csrf_token"]
    assert (
        b1.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf3}, json={"confirm": True}
        ).status_code
        == 204
    )
    assert b1.get("/api/projects").status_code == 401
    assert (
        b2.post(
            "/api/workspace/restore", headers={"X-Captcha-Token": "test-pass"}, json={"key": key3}
        ).status_code
        == 401
    )
    _ = csrf1


def test_rate_limits_return_429_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _setup(monkeypatch)
    # Recovery limit is 10 per 15 min per IP
    statuses = [
        client.post(
            "/api/workspace/restore",
            headers={"X-Captcha-Token": "test-pass"},
            json={"key": "x" * 32},
        )
        for _ in range(11)
    ]
    assert all(r.status_code == 401 for r in statuses[:10])
    assert statuses[10].status_code == 429
    assert int(statuses[10].headers["retry-after"]) >= 1


def test_global_daily_cap_falls_back_on_project_and_pasted_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Prototype mode with cap=0 (already exhausted) and empty key shouldn't even call HTTP
    client = _setup(
        monkeypatch,
        AI_MODE="prototype",
        OPENROUTER_API_KEY="",
        DAILY_GLOBAL_MODEL_CALL_CAP="0",
    )
    csrf, _ = _create_ws(client)
    try:
        proj = _create_project(client, csrf, "Cap test", "Build a 5-page website.")
        assert proj["analysis"]["mode"] == "rules"
        assert proj["analysis"]["model_id"] == "daily-cap-fallback"

        # Pasted REPLY must ALSO respect global daily cap and record daily-cap-fallback
        reply = client.post(
            f"/api/projects/{proj['id']}/messages",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={
                "kind": "REPLY",
                "text": "Add a contact form and launch 20 June.",
                "revision": proj["revision"],
            },
        )
        assert reply.status_code == 200, reply.text
        owner_engine = create_engine(get_settings().database_migration_url, future=True)
        try:
            with owner_engine.connect() as conn:
                reply_model = conn.execute(
                    text(
                        "SELECT a.model_id FROM analyses a JOIN messages m ON m.id = a.message_id "
                        "WHERE a.project_id = :pid AND m.kind = 'REPLY'"
                    ),
                    {"pid": proj["id"]},
                ).scalar_one()
                assert reply_model == "daily-cap-fallback"
        finally:
            owner_engine.dispose()
    finally:
        _delete_ws(client, csrf)


def test_cursor_pagination_and_full_brief_checklist_editing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _setup(monkeypatch)
    csrf, _ = _create_ws(client)
    try:
        created_ids = [
            _create_project(client, csrf, f"P{i}", f"Build a {i + 2}-page website.")["id"]
            for i in range(5)
        ]

        # Paginate with limit=2 (3 pages: 2, 2, 1)
        seen: list[str] = []
        cursor: str | None = None
        pages = 0
        while True:
            url = "/api/projects?limit=2" + (f"&cursor={cursor}" if cursor else "")
            page = client.get(url)
            assert page.status_code == 200
            body = page.json()
            pages += 1
            seen.extend(p["id"] for p in body["projects"])
            cursor = body["next_cursor"]
            if not cursor:
                break
        assert pages == 3
        assert len(seen) == 5 and set(seen) == set(created_ids)

        # Detailed brief editing on first project
        proj = client.get(f"/api/projects/{created_ids[0]}").json()
        pid = proj["id"]
        rev = proj["revision"]
        target = next(it for it in proj["analysis"]["items"] if it["quote"].lower() == "website")

        # Invalid MOVE slot -> 422 (must NOT silently bump revision)
        bad_move = client.patch(
            f"/api/items/{target['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"action": "MOVE", "slot": "not_a_real_slot", "revision": rev},
        )
        assert bad_move.status_code == 422
        assert client.get(f"/api/projects/{pid}").json()["revision"] == rev

        # REWORD preserves quote
        rew = client.patch(
            f"/api/items/{target['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"action": "REWORD", "text": "Brochure site", "revision": rev},
        )
        assert rew.status_code == 200
        rev = rew.json()["revision"]
        it_rew = next(i for i in rew.json()["analysis"]["items"] if i["id"] == target["id"])
        assert it_rew["quote"].lower() == "website" and it_rew["reworded_text"] == "Brochure site"

        # MOVE valid slot
        mov = client.patch(
            f"/api/items/{target['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"action": "MOVE", "slot": "features", "revision": rev},
        )
        assert mov.status_code == 200
        rev = mov.json()["revision"]
        assert (
            next(i for i in mov.json()["analysis"]["items"] if i["id"] == target["id"])["slot"]
            == "features"
        )

        # REJECT and RESTORE
        rej = client.patch(
            f"/api/items/{target['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"action": "REJECT", "revision": rev},
        )
        assert rej.status_code == 200
        rev = rej.json()["revision"]
        assert (
            next(i for i in rej.json()["analysis"]["items"] if i["id"] == target["id"])["rejected"]
            is True
        )

        rest = client.patch(
            f"/api/items/{target['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"action": "RESTORE", "revision": rev},
        )
        assert rest.status_code == 200
        rev = rest.json()["revision"]
        assert (
            next(i for i in rest.json()["analysis"]["items"] if i["id"] == target["id"])["rejected"]
            is False
        )

        # Stale revision -> 409
        assert (
            client.patch(
                f"/api/items/{target['id']}",
                headers={"X-CSRF-Token": csrf},
                json={"action": "REJECT", "revision": rev - 1},
            ).status_code
            == 409
        )

        # Checklist CRUD + rename + remove + restore + stale 409
        chk = client.post(
            f"/api/projects/{pid}/checklist-items",
            headers={"X-CSRF-Token": csrf},
            json={"label": "Check SSL"},
        )
        assert chk.status_code == 201
        cid = chk.json()["id"]
        c2 = client.patch(
            f"/api/checklist-items/{cid}",
            headers={"X-CSRF-Token": csrf},
            json={"label": "Check HTTPS", "ticked": True, "revision": 1},
        )
        assert c2.status_code == 200 and c2.json()["revision"] == 2
        assert (
            client.patch(
                f"/api/checklist-items/{cid}",
                headers={"X-CSRF-Token": csrf},
                json={"ticked": False, "revision": 1},
            ).status_code
            == 409
        )
        c3 = client.patch(
            f"/api/checklist-items/{cid}",
            headers={"X-CSRF-Token": csrf},
            json={"removed": True, "revision": 2},
        )
        assert c3.status_code == 200 and c3.json()["removed"] is True
        c4 = client.patch(
            f"/api/checklist-items/{cid}",
            headers={"X-CSRF-Token": csrf},
            json={"removed": False, "revision": 3},
        )
        assert c4.status_code == 200 and c4.json()["removed"] is False
    finally:
        _delete_ws(client, csrf)


def test_stage3_concurrent_projects_edge_cases_and_clause_exclusion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_client = _setup(monkeypatch)
    client_browser = TestClient(create_app())
    csrf, _ = _create_ws(app_client)
    try:
        # Two concurrent open projects
        pa = _create_project(
            app_client, csrf, "Project A", "Hi,\nBuild a modern 5-page website quickly."
        )
        pb = _create_project(app_client, csrf, "Project B", "Build an app dashboard.")
        aid, bid = pa["id"], pb["id"]

        # Draft questions on A and approve 2
        da = app_client.post(
            f"/api/projects/{aid}/questions/draft",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={"revision": pa["revision"]},
        )
        assert da.status_code == 200
        q_dates = next(q for q in da.json() if q["slot"] == "dates")
        q_feat = next(q for q in da.json() if q["slot"] == "features")
        for q in (q_dates, q_feat):
            app_client.patch(
                f"/api/questions/{q['id']}",
                headers={"X-CSRF-Token": csrf},
                json={"approved": True, "revision": q["revision"]},
            )

        # Custom question validation: duplicate/reserved options -> 422
        bad_q = app_client.post(
            f"/api/projects/{aid}/questions",
            headers={"X-CSRF-Token": csrf},
            json={
                "slot": "goal",
                "text": "Goal?",
                "options": [{"label": "Same"}, {"label": "same"}],
            },
        )
        assert bad_q.status_code == 422
        bad_res = app_client.post(
            f"/api/projects/{aid}/questions",
            headers={"X-CSRF-Token": csrf},
            json={
                "slot": "goal",
                "text": "Goal?",
                "options": [{"label": "Something else"}, {"label": "Not sure"}],
            },
        )
        assert bad_res.status_code == 422

        # Non-UUID in question_ids -> 422 (NOT 500!)
        bad_ids = app_client.post(
            f"/api/projects/{aid}/answer-links",
            headers={"X-CSRF-Token": csrf},
            json={"question_ids": ["not-a-uuid"]},
        )
        assert bad_ids.status_code == 422

        # Create answer link on A and another on B
        la = app_client.post(
            f"/api/projects/{aid}/answer-links", headers={"X-CSRF-Token": csrf}, json={}
        )
        assert la.status_code == 201
        tok_a = la.json()["url"].split("#", 1)[1]
        link_a_id = la.json()["id"]

        # Draft + approve + link on B
        db = app_client.post(
            f"/api/projects/{bid}/questions/draft",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={"revision": pb["revision"]},
        )
        qb = db.json()[0]
        app_client.patch(
            f"/api/questions/{qb['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"approved": True, "revision": qb["revision"]},
        )
        lb = app_client.post(
            f"/api/projects/{bid}/answer-links", headers={"X-CSRF-Token": csrf}, json={}
        )
        tok_b = lb.json()["url"].split("#", 1)[1]

        # Project A state is 'waiting' on BOTH list and detail
        assert app_client.get(f"/api/projects/{aid}").json()["state"] == "waiting"
        listed = {p["id"]: p["state"] for p in app_client.get("/api/projects").json()["projects"]}
        assert listed[aid] == "waiting"

        # Missing Idempotency-Key -> 400
        no_idem = client_browser.post(
            "/api/client/answers",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"answers": [{"question_id": q_dates["id"], "kind": "NOT_SURE"}]},
        )
        assert no_idem.status_code == 400

        # NUL-only typed text -> 422 (NOT 500!)
        nul_ans = client_browser.post(
            "/api/client/answers",
            headers={"Authorization": f"Bearer {tok_a}", "Idempotency-Key": "k-nul"},
            json={
                "answers": [
                    {"question_id": q_dates["id"], "kind": "TEXT", "text": "   \x00   "},
                    {"question_id": q_feat["id"], "kind": "NOT_SURE"},
                ]
            },
        )
        assert nul_ans.status_code == 422

        # Unknown question_id -> 422
        unk_ans = client_browser.post(
            "/api/client/answers",
            headers={"Authorization": f"Bearer {tok_a}", "Idempotency-Key": "k-unk"},
            json={
                "answers": [
                    {"question_id": q_dates["id"], "kind": "NOT_SURE"},
                    {"question_id": q_feat["id"], "kind": "NOT_SURE"},
                    {"question_id": str(uuid.uuid4()), "kind": "NOT_SURE"},
                ]
            },
        )
        assert unk_ans.status_code == 422

        # Submit valid answer on A (does NOT affect B!)
        opt_feat = next(o for o in q_feat["options"] if o["concrete"])
        sub_a = client_browser.post(
            "/api/client/answers",
            headers={"Authorization": f"Bearer {tok_a}", "Idempotency-Key": "k-ok-a"},
            json={
                "answers": [
                    {"question_id": q_dates["id"], "kind": "TEXT", "text": "25 June"},
                    {"question_id": q_feat["id"], "kind": "OPTION", "option_id": opt_feat["id"]},
                ]
            },
        )
        assert sub_a.status_code == 200, sub_a.text
        assert app_client.get(f"/api/projects/{aid}").json()["state"] == "new_answers"
        assert app_client.get(f"/api/projects/{bid}").json()["state"] == "waiting"

        # Excluding clause 1 ("Hi,") of CLIENT_MESSAGE must NOT exclude CLIENT_LINK items
        det_a = app_client.get(f"/api/projects/{aid}").json()
        excl = app_client.post(
            f"/api/projects/{aid}/clauses/1/exclude",
            headers={"X-CSRF-Token": csrf},
            json={"excluded": True, "revision": det_a["revision"]},
        )
        assert excl.status_code == 200
        link_items = [
            it for it in excl.json()["analysis"]["items"] if it["source"] == "CLIENT_LINK"
        ]
        assert len(link_items) == 2
        assert all(it["clause_excluded"] is False for it in link_items)

        # Wrong-purpose token: ANSWER token rejected on /api/client/approval -> 410
        assert (
            client_browser.get(
                "/api/client/approval", headers={"Authorization": f"Bearer {tok_b}"}
            ).status_code
            == 410
        )

        # Revoke B's link -> 410
        assert (
            app_client.delete(
                f"/api/links/{lb.json()['id']}", headers={"X-CSRF-Token": csrf}
            ).status_code
            == 204
        )
        assert (
            client_browser.get(
                "/api/client/answers", headers={"Authorization": f"Bearer {tok_b}"}
            ).status_code
            == 410
        )

        # Expired link state matches between list and detail (both 'draft', NOT 'waiting')
        _ = link_a_id
        pc = _create_project(app_client, csrf, "Project C", "Build a logo.")
        dc = app_client.post(
            f"/api/projects/{pc['id']}/questions/draft",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={"revision": pc["revision"]},
        )
        qc = dc.json()[0]
        app_client.patch(
            f"/api/questions/{qc['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"approved": True, "revision": qc["revision"]},
        )
        lc = app_client.post(
            f"/api/projects/{pc['id']}/answer-links", headers={"X-CSRF-Token": csrf}, json={}
        )
        past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        app_client.patch(
            f"/api/links/{lc.json()['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"expires_at": past},
        )
        assert app_client.get(f"/api/projects/{pc['id']}").json()["state"] == "draft"
        listed2 = {p["id"]: p["state"] for p in app_client.get("/api/projects").json()["projects"]}
        assert listed2[pc["id"]] == "draft"
    finally:
        _delete_ws(app_client, csrf)


def test_stage3_rejected_confirmed_item_does_not_contradict_client_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_client = _setup(monkeypatch)
    client_browser = TestClient(create_app())
    csrf, _ = _create_ws(app_client)
    try:
        proj = _create_project(app_client, csrf, "Reject then answer", "Build a 5-page website.")
        pid = proj["id"]
        five_page = next(it for it in proj["analysis"]["items"] if it["slot"] == "pages")
        # Freelancer REJECTS the 5-page item
        rej = app_client.patch(
            f"/api/items/{five_page['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"action": "REJECT", "revision": proj["revision"]},
        )
        assert rej.status_code == 200

        q = app_client.post(
            f"/api/projects/{pid}/questions",
            headers={"X-CSRF-Token": csrf},
            json={
                "slot": "pages",
                "text": "Pages?",
                "options": [{"label": "8 pages"}, {"label": "10 pages"}],
            },
        ).json()
        app_client.patch(
            f"/api/questions/{q['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"approved": True, "revision": 1},
        )
        tok = (
            app_client.post(
                f"/api/projects/{pid}/answer-links", headers={"X-CSRF-Token": csrf}, json={}
            )
            .json()["url"]
            .split("#", 1)[1]
        )
        opt8 = next(o for o in q["options"] if o["label"] == "8 pages")
        sub = client_browser.post(
            "/api/client/answers",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "rej-contra-1"},
            json={"answers": [{"question_id": q["id"], "kind": "OPTION", "option_id": opt8["id"]}]},
        )
        assert sub.status_code == 200
        det = app_client.get(f"/api/projects/{pid}").json()
        new_item = next(it for it in det["analysis"]["items"] if it["source"] == "CLIENT_LINK")
        assert new_item["status"] == "CONFIRMED"
    finally:
        _delete_ws(app_client, csrf)


def test_stage4_scope_lock_approval_wrong_purpose_and_state_after_v2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_client = _setup(monkeypatch)
    other = TestClient(create_app())
    client_browser = TestClient(create_app())

    csrf, _ = _create_ws(app_client)
    other_csrf, _ = _create_ws(other)
    try:
        proj = _create_project(
            app_client, csrf, "Scope lifecycle", "Build a modern 5-page website."
        )
        pid = proj["id"]

        # Lock v1
        v1 = app_client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": proj["revision"]},
        ).json()
        assert v1["sequence"] == 1
        assert app_client.get(f"/api/projects/{pid}").json()["state"] == "locked"

        # Cross-workspace 404 on approval link and pasted approval
        assert (
            other.post(
                f"/api/scope-versions/{v1['id']}/approval-links",
                headers={"X-CSRF-Token": other_csrf},
            ).status_code
            == 404
        )
        assert (
            other.post(
                f"/api/scope-versions/{v1['id']}/approvals",
                headers={"X-CSRF-Token": other_csrf},
                json={"reply_text": "Approved", "decision": "APPROVED"},
            ).status_code
            == 404
        )

        # Create approval link for v1
        tok1 = (
            app_client.post(
                f"/api/scope-versions/{v1['id']}/approval-links",
                headers={"X-CSRF-Token": csrf},
            )
            .json()["url"]
            .split("#", 1)[1]
        )

        # Wrong-purpose: APPROVE_SCOPE token rejected on /api/client/answers -> 410
        assert (
            client_browser.get(
                "/api/client/answers", headers={"Authorization": f"Bearer {tok1}"}
            ).status_code
            == 410
        )
        assert (
            client_browser.get(
                "/api/client/link", headers={"Authorization": f"Bearer {tok1}"}
            ).json()["purpose"]
            == "APPROVE_SCOPE"
        )

        # Approve v1 via link
        ap1 = client_browser.post(
            "/api/client/approval",
            headers={"Authorization": f"Bearer {tok1}", "Idempotency-Key": "ap-v1"},
            json={"decision": "APPROVED", "comment": "Signed off v1"},
        )
        assert ap1.status_code == 200
        assert app_client.get(f"/api/projects/{pid}").json()["state"] == "approved"

        # Lock v2 -> project state should revert to 'locked' until v2 is approved!
        rev_now = app_client.get(f"/api/projects/{pid}").json()["revision"]
        v2 = app_client.post(
            f"/api/projects/{pid}/scope-versions",
            headers={"X-CSRF-Token": csrf},
            json={"revision": rev_now},
        ).json()
        assert v2["sequence"] == 2
        assert app_client.get(f"/api/projects/{pid}").json()["state"] == "locked"

        # Pasted approval > 2000 chars truncates comment cleanly, stores full body in messages
        long_reply = "A" * 2500
        pasted = app_client.post(
            f"/api/scope-versions/{v2['id']}/approvals",
            headers={"X-CSRF-Token": csrf},
            json={"reply_text": long_reply, "decision": "CHANGES_REQUESTED"},
        )
        assert pasted.status_code == 201
        assert len(pasted.json()["comment"]) == 2000
        assert pasted.json()["method"] == "PASTED_REPLY"
    finally:
        _delete_ws(app_client, csrf)
        _delete_ws(other, other_csrf)
