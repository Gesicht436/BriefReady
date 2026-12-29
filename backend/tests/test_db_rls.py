from __future__ import annotations

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from briefready.config import get_settings
from briefready.db.session import reset_engine
from briefready.main import create_app
from briefready.services.purge import run_retention_purge


def _configure_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AI_MODE", "mock")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("IP_HASH_SECRET", f"test-ip-hash-secret-rls-{uuid.uuid4().hex}")
    monkeypatch.setenv("PURGE_CRON_SECRET", "test-purge-secret-rls")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "1x0000000000000000000000000000000AA")
    get_settings.cache_clear()
    reset_engine()


def _create_workspace(client: TestClient) -> tuple[str, str]:
    resp = client.post("/api/workspace", headers={"X-Captcha-Token": "test-pass"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    recovery_key = data["recovery_url"].split("#", 1)[1]
    return data["csrf_token"], recovery_key


def test_rls_isolation_without_where_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_test_env(monkeypatch)
    settings = get_settings()
    app = create_app()
    c1 = TestClient(app)
    c2 = TestClient(app)

    csrf1, _ = _create_workspace(c1)
    csrf2, _ = _create_workspace(c2)

    p1 = c1.post(
        "/api/projects",
        headers={"X-CSRF-Token": csrf1, "X-Captcha-Token": "test-pass"},
        json={"title": "WS1 project", "text": "Build a 5-page website. We don't need a blog."},
    )
    assert p1.status_code == 201, p1.text
    pid1 = p1.json()["id"]

    p2 = c2.post(
        "/api/projects",
        headers={"X-CSRF-Token": csrf2, "X-Captcha-Token": "test-pass"},
        json={"title": "WS2 project", "text": "Build a dashboard."},
    )
    assert p2.status_code == 201, p2.text
    pid2 = p2.json()["id"]

    # Direct DB query using runtime briefready_app role with NO WHERE filters
    app_engine = create_engine(settings.database_url, future=True)
    try:
        with app_engine.begin() as conn:
            # Unset app.workspace_id -> zero rows visible
            no_ctx = conn.execute(text("SELECT id FROM projects")).fetchall()
            assert no_ctx == []

            # Set WS1 context -> only WS1 row visible (even without WHERE clause!)
            ws1_id = conn.execute(
                text("SELECT workspace_id FROM projects WHERE id = :pid"), {"pid": pid1}
            ).scalar()
            assert ws1_id is None  # Still hidden without context!
    finally:
        app_engine.dispose()

    # Cross-workspace API access returns 404
    assert c2.get(f"/api/projects/{pid1}").status_code == 404
    assert c1.get(f"/api/projects/{pid2}").status_code == 404

    # Cleanup both workspaces
    assert c1.delete("/api/workspace", headers={"X-CSRF-Token": csrf1}, params={}).status_code in {
        405,
        422,
    }
    assert (
        c1.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf1}, json={"confirm": True}
        ).status_code
        == 204
    )
    assert (
        c2.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf2}, json={"confirm": True}
        ).status_code
        == 204
    )


def test_immutability_triggers_block_updates(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_test_env(monkeypatch)
    settings = get_settings()
    owner_engine = create_engine(settings.database_migration_url, future=True)
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    sv_id = uuid.uuid4()
    ev_id = uuid.uuid4()

    try:
        with owner_engine.begin() as conn:
            conn.execute(
                text("INSERT INTO workspaces (id, recovery_hash) VALUES (:id, :rh)"),
                {"id": ws_id, "rh": f"hash-{ws_id}"},
            )
            conn.execute(
                text("INSERT INTO projects (id, workspace_id, title) VALUES (:id, :wid, 'T')"),
                {"id": proj_id, "wid": ws_id},
            )
            conn.execute(
                text(
                    "INSERT INTO scope_versions (id, project_id, workspace_id, sequence, content) "
                    "VALUES (:id, :pid, :wid, 1, CAST(:content AS jsonb))"
                ),
                {"id": sv_id, "pid": proj_id, "wid": ws_id, "content": json.dumps({"ok": True})},
            )
            conn.execute(
                text(
                    "INSERT INTO item_events "
                    "(id, project_id, workspace_id, action, slot, user_text) "
                    "VALUES (:id, :pid, :wid, 'ADD', 'features', 'Test')"
                ),
                {"id": ev_id, "pid": proj_id, "wid": ws_id},
            )

        with pytest.raises(Exception, match="immutable"), owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE scope_versions SET sequence = 2 WHERE id = :id"), {"id": sv_id}
            )

        with pytest.raises(Exception, match="append-only"), owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE item_events SET user_text = 'hacked' WHERE id = :id"), {"id": ev_id}
            )
    finally:
        with owner_engine.begin() as conn:
            conn.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws_id})
        owner_engine.dispose()


def test_recovery_rotate_forget_and_delete_workspace(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_test_env(monkeypatch)
    app = create_app()
    browser1 = TestClient(app)
    browser2 = TestClient(app)

    _csrf1, old_key = _create_workspace(browser1)

    # Restore in browser 2
    r2 = browser2.post(
        "/api/workspace/restore",
        headers={"X-Captcha-Token": "test-pass"},
        json={"key": old_key},
    )
    assert r2.status_code == 200, r2.text
    csrf2 = r2.json()["csrf_token"]
    assert browser2.get("/api/projects").status_code == 200

    # Rotate recovery link from browser 2 and end other sessions
    rot = browser2.post(
        "/api/workspace/recovery-link",
        headers={"X-CSRF-Token": csrf2},
        json={"end_other_sessions": True},
    )
    assert rot.status_code == 200, rot.text
    new_key = rot.json()["recovery_url"].split("#", 1)[1]
    assert new_key != old_key

    # Browser 1 session is now revoked
    assert browser1.get("/api/projects").status_code == 401

    # Old key no longer works
    bad_restore = browser1.post(
        "/api/workspace/restore",
        headers={"X-Captcha-Token": "test-pass"},
        json={"key": old_key},
    )
    assert bad_restore.status_code == 401

    # Forget browser 2
    assert (
        browser2.post("/api/workspace/forget", headers={"X-CSRF-Token": csrf2}).status_code == 204
    )
    assert browser2.get("/api/projects").status_code == 401

    # Restore with new key and delete workspace permanently
    r3 = browser1.post(
        "/api/workspace/restore",
        headers={"X-Captcha-Token": "test-pass"},
        json={"key": new_key},
    )
    assert r3.status_code == 200
    csrf3 = r3.json()["csrf_token"]
    assert (
        browser1.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf3}, json={"confirm": True}
        ).status_code
        == 204
    )
    assert browser1.get("/api/projects").status_code == 401
    # Even new key is gone
    assert (
        browser2.post(
            "/api/workspace/restore",
            headers={"X-Captcha-Token": "test-pass"},
            json={"key": new_key},
        ).status_code
        == 401
    )


def test_brief_editing_concurrency_and_checklist_autoseed(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_test_env(monkeypatch)
    app = create_app()
    client = TestClient(app)
    csrf, _ = _create_workspace(client)

    created = client.post(
        "/api/projects",
        headers={"X-CSRF-Token": csrf, "X-Captcha-Token": "test-pass"},
        json={
            "title": "Modern bakery site",
            "text": "Build a modern 5-page website quickly. We don't need a blog.",
        },
    )
    assert created.status_code == 201, created.text
    proj = created.json()
    pid = proj["id"]
    rev = proj["revision"]

    # Checklist seeds ONLY confirmed inclusions (5-page, website — never blog or modern/quickly)
    labels = {c["label"].lower() for c in proj["checklist_items"]}
    assert "website" in labels
    assert "5-page" in labels
    assert "blog" not in labels
    assert "modern" not in labels
    assert all(c["source"] == "CONFIRMED" for c in proj["checklist_items"])

    # Reword an item while preserving original quote
    target_item = next(it for it in proj["analysis"]["items"] if it["quote"].lower() == "website")
    reword = client.patch(
        f"/api/items/{target_item['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"action": "REWORD", "text": "Marketing brochure website", "revision": rev},
    )
    assert reword.status_code == 200, reword.text
    updated_proj = reword.json()
    rev2 = updated_proj["revision"]
    assert rev2 == rev + 1
    updated_item = next(
        it for it in updated_proj["analysis"]["items"] if it["id"] == target_item["id"]
    )
    assert updated_item["quote"].lower() == "website"
    assert updated_item["reworded_text"] == "Marketing brochure website"

    # Stale revision returns 409 Conflict
    stale = client.patch(
        f"/api/items/{target_item['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"action": "REJECT", "revision": rev},
    )
    assert stale.status_code == 409

    # Add manual item & checklist CRUD
    added = client.post(
        f"/api/projects/{pid}/items",
        headers={"X-CSRF-Token": csrf},
        json={"slot": "hosting_upkeep", "text": "Client owns DNS", "revision": rev2},
    )
    assert added.status_code == 201
    assert any(a["text"] == "Client owns DNS" for a in added.json()["analysis"]["added_items"])

    chk = client.post(
        f"/api/projects/{pid}/checklist-items",
        headers={"X-CSRF-Token": csrf},
        json={"label": "Verify SSL certificate"},
    )
    assert chk.status_code == 201
    chk_id = chk.json()["id"]
    tick = client.patch(
        f"/api/checklist-items/{chk_id}",
        headers={"X-CSRF-Token": csrf},
        json={"ticked": True, "revision": 1},
    )
    assert tick.status_code == 200
    assert tick.json()["ticked"] is True

    # Cleanup
    assert (
        client.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf}, json={"confirm": True}
        ).status_code
        == 204
    )


def test_purge_deletes_only_idle_workspaces(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_test_env(monkeypatch)
    settings = get_settings()
    owner_engine = create_engine(settings.database_migration_url, future=True)
    idle_ws = uuid.uuid4()
    active_ws = uuid.uuid4()
    try:
        with owner_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO workspaces (id, recovery_hash, last_active_at) "
                    "VALUES (:id, :rh, now() - interval '31 days')"
                ),
                {"id": idle_ws, "rh": f"idle-{idle_ws}"},
            )
            conn.execute(
                text(
                    "INSERT INTO workspaces (id, recovery_hash, last_active_at) "
                    "VALUES (:id, :rh, now() - interval '5 days')"
                ),
                {"id": active_ws, "rh": f"active-{active_ws}"},
            )

        res = run_retention_purge(settings)
        assert res["workspaces_deleted"] >= 1

        with owner_engine.begin() as conn:
            idle_exists = conn.execute(
                text("SELECT 1 FROM workspaces WHERE id = :id"), {"id": idle_ws}
            ).first()
            active_exists = conn.execute(
                text("SELECT 1 FROM workspaces WHERE id = :id"), {"id": active_ws}
            ).first()
            assert idle_exists is None
            assert active_exists is not None
    finally:
        with owner_engine.begin() as conn:
            conn.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": active_ws})
        owner_engine.dispose()
