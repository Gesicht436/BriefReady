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
    monkeypatch.setenv("IP_HASH_SECRET", f"test-stage3-ip-secret-{uuid.uuid4().hex}")
    monkeypatch.setenv("PURGE_CRON_SECRET", "test-stage3-purge-secret")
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


def test_stage3_full_question_link_offline_submit_and_idempotency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_client = _setup(monkeypatch)
    client_browser = TestClient(create_app())  # NO freelancer cookie!

    csrf, proj = _create_ws_and_project(
        app_client,
        "Bakery website",
        "Build a modern website quickly",
    )
    pid = proj["id"]

    try:
        # 1. Draft questions (ordered, deterministic fallback in mock mode)
        draft = app_client.post(
            f"/api/projects/{pid}/questions/draft",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={"revision": proj["revision"]},
        )
        assert draft.status_code == 200, draft.text
        questions = draft.json()
        assert len(questions) >= 5
        # Verify canonical order of first 5 slots per spec §5
        assert [q["slot"] for q in questions[:5]] == [
            "features",
            "pages",
            "content_provider",
            "dates",
            "definition_of_done",
        ]

        # 2. Approve first two questions (pages & dates)
        q_pages = next(q for q in questions if q["slot"] == "pages")
        q_dates = next(q for q in questions if q["slot"] == "dates")
        for q in (q_pages, q_dates):
            up = app_client.patch(
                f"/api/questions/{q['id']}",
                headers={"X-CSRF-Token": csrf},
                json={"approved": True, "revision": q["revision"]},
            )
            assert up.status_code == 200

        # 3. Create first link -> then create second link (first MUST be revoked!)
        link1 = app_client.post(
            f"/api/projects/{pid}/answer-links",
            headers={"X-CSRF-Token": csrf},
            json={},
        )
        assert link1.status_code == 201
        tok1 = link1.json()["url"].split("#", 1)[1]

        link2 = app_client.post(
            f"/api/projects/{pid}/answer-links",
            headers={"X-CSRF-Token": csrf},
            json={},
        )
        assert link2.status_code == 201
        tok2 = link2.json()["url"].split("#", 1)[1]

        # Old link token is revoked -> 410 Gone
        assert (
            client_browser.get(
                "/api/client/answers", headers={"Authorization": f"Bearer {tok1}"}
            ).status_code
            == 410
        )

        # 4. Edit question AFTER link2 created -> frozen copy MUST stay unchanged!
        fresh_pages = app_client.get(f"/api/projects/{pid}").json()["questions"]
        q_pages_fresh = next(q for q in fresh_pages if q["id"] == q_pages["id"])
        app_client.patch(
            f"/api/questions/{q_pages['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"text": "CHANGED AFTER LINK", "revision": q_pages_fresh["revision"]},
        )

        view = client_browser.get(
            "/api/client/answers", headers={"Authorization": f"Bearer {tok2}"}
        )
        assert view.status_code == 200, view.text
        frozen_texts = [q["text"] for q in view.json()["questions"]]
        assert "CHANGED AFTER LINK" not in frozen_texts

        # 5. Client submits while offline (no freelancer cookie) with concrete option + typed answer
        concrete_page_opt = next(o for o in q_pages["options"] if o["concrete"])
        payload = {
            "answers": [
                {
                    "question_id": q_pages["id"],
                    "kind": "OPTION",
                    "option_id": concrete_page_opt["id"],
                },
                {
                    "question_id": q_dates["id"],
                    "kind": "TEXT",
                    "text": "15 May",
                },
            ]
        }
        sub = client_browser.post(
            "/api/client/answers",
            headers={
                "Authorization": f"Bearer {tok2}",
                "Idempotency-Key": "idem-key-123",
            },
            json=payload,
        )
        assert sub.status_code == 200, sub.text
        receipt1 = sub.json()
        assert receipt1["receipt_id"]

        # Idempotent replay with same key & payload returns SAME receipt
        replay = client_browser.post(
            "/api/client/answers",
            headers={
                "Authorization": f"Bearer {tok2}",
                "Idempotency-Key": "idem-key-123",
            },
            json=payload,
        )
        assert replay.status_code == 200
        assert replay.json()["receipt_id"] == receipt1["receipt_id"]

        # Same key with different payload -> 409 Conflict
        diff_sub = client_browser.post(
            "/api/client/answers",
            headers={
                "Authorization": f"Bearer {tok2}",
                "Idempotency-Key": "idem-key-123",
            },
            json={
                "answers": [
                    {"question_id": q_pages["id"], "kind": "NOT_SURE"},
                    {"question_id": q_dates["id"], "kind": "NOT_SURE"},
                ]
            },
        )
        assert diff_sub.status_code == 409

        # Different key after consumption -> 410 Gone
        repeat_new_key = client_browser.post(
            "/api/client/answers",
            headers={
                "Authorization": f"Bearer {tok2}",
                "Idempotency-Key": "idem-key-999",
            },
            json=payload,
        )
        assert repeat_new_key.status_code == 410

        # Freelancer dashboard sees updated project with CLIENT_LINK items & new_answers state
        detail = app_client.get(f"/api/projects/{pid}").json()
        assert detail["state"] == "new_answers"
        link_items = [it for it in detail["analysis"]["items"] if it["source"] == "CLIENT_LINK"]
        assert len(link_items) == 2

        # 6. Pasted email reply passes through gate labelled PASTED_REPLY
        reply = app_client.post(
            f"/api/projects/{pid}/messages",
            headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
            json={
                "kind": "REPLY",
                "text": "We don't need a blog. Add 12 June deadline.",
                "revision": detail["revision"],
            },
        )
        assert reply.status_code == 200, reply.text
        pasted = [it for it in reply.json()["analysis"]["items"] if it["source"] == "PASTED_REPLY"]
        assert any(it["polarity"] == "EXCLUDE" and "blog" in it["quote"].lower() for it in pasted)
    finally:
        app_client.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf}, json={"confirm": True}
        )


def test_stage3_contradiction_marks_both_unclear(monkeypatch: pytest.MonkeyPatch) -> None:
    app_client = _setup(monkeypatch)
    client_browser = TestClient(create_app())

    csrf, proj = _create_ws_and_project(
        app_client,
        "Contradiction check",
        "Build a 5-page website.",
    )
    pid = proj["id"]
    try:
        q = app_client.post(
            f"/api/projects/{pid}/questions",
            headers={"X-CSRF-Token": csrf},
            json={
                "slot": "pages",
                "text": "Confirm total pages?",
                "options": [
                    {"label": "8 pages"},
                    {"label": "10 pages"},
                ],
            },
        )
        assert q.status_code == 201, q.text
        qid = q.json()["id"]
        opt8 = next(o for o in q.json()["options"] if o["label"] == "8 pages")

        app_client.patch(
            f"/api/questions/{qid}",
            headers={"X-CSRF-Token": csrf},
            json={"approved": True, "revision": 1},
        )
        lk = app_client.post(
            f"/api/projects/{pid}/answer-links",
            headers={"X-CSRF-Token": csrf},
            json={},
        )
        tok = lk.json()["url"].split("#", 1)[1]

        sub = client_browser.post(
            "/api/client/answers",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "contra-1"},
            json={"answers": [{"question_id": qid, "kind": "OPTION", "option_id": opt8["id"]}]},
        )
        assert sub.status_code == 200, sub.text

        detail = app_client.get(f"/api/projects/{pid}").json()
        page_items = [it for it in detail["analysis"]["items"] if it["slot"] == "pages"]
        assert len(page_items) == 2
        assert all(it["status"] == "UNCLEAR" for it in page_items)
    finally:
        app_client.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf}, json={"confirm": True}
        )
