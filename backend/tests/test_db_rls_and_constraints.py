from __future__ import annotations

import json
import subprocess
import sys
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from briefready.config import get_settings
from briefready.db.session import reset_engine
from briefready.main import create_app
from briefready.services.purge import run_retention_purge

TENANT_TABLES = [
    "workspaces",
    "sessions",
    "projects",
    "messages",
    "analyses",
    "items",
    "item_events",
    "questions",
    "checklist_items",
    "scope_versions",
    "links",
    "answers",
    "approvals",
    "changes",
]


def _configure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AI_MODE", "mock")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("IP_HASH_SECRET", f"test-rls-ip-{uuid.uuid4().hex}")
    monkeypatch.setenv("PURGE_CRON_SECRET", "test-rls-purge")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "1x0000000000000000000000000000000AA")
    get_settings.cache_clear()
    reset_engine()


def _create_ws(client: TestClient) -> tuple[str, str]:
    r = client.post("/api/workspace", headers={"X-Captcha-Token": "test-pass"})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"], r.json()["recovery_url"].split("#", 1)[1]


def test_app_role_is_least_privilege_and_public_functions_revoked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(monkeypatch)
    settings = get_settings()
    owner_engine = create_engine(settings.database_migration_url, future=True)
    try:
        with owner_engine.connect() as conn:
            role = conn.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'briefready_app'")
            ).one()
            assert role[0] is False
            assert role[1] is False

            # Every tenant table must have RLS enabled and FORCED
            for tbl in TENANT_TABLES:
                rls = conn.execute(
                    text(
                        "SELECT relrowsecurity, relforcerowsecurity "
                        "FROM pg_class WHERE relname = :t"
                    ),
                    {"t": tbl},
                ).one()
                assert rls[0] is True, f"{tbl} missing ENABLE ROW LEVEL SECURITY"
                assert rls[1] is True, f"{tbl} missing FORCE ROW LEVEL SECURITY"

            # PUBLIC must not have EXECUTE on SECURITY DEFINER lookup functions
            for fn in (
                "lookup_session_by_hash(text)",
                "lookup_workspace_by_recovery_hash(text)",
                "lookup_link_by_hash(text)",
            ):
                has_pub = conn.execute(
                    text("SELECT has_function_privilege('public', :fn, 'EXECUTE')"),
                    {"fn": fn},
                ).scalar_one()
                assert has_pub is False, f"PUBLIC should not execute {fn}"

            # Migration 0002: security_audit & rate_limits FORCE RLS + revoked grants
            for tbl in ("security_audit", "rate_limits"):
                rls = conn.execute(
                    text(
                        "SELECT relrowsecurity, relforcerowsecurity "
                        "FROM pg_class WHERE relname = :t"
                    ),
                    {"t": tbl},
                ).one()
                assert rls[0] is True and rls[1] is True, f"{tbl} missing FORCE RLS"

            assert (
                conn.execute(
                    text("SELECT has_table_privilege('briefready_app', 'security_audit', 'SELECT')")
                ).scalar_one()
                is False
            )
            assert (
                conn.execute(
                    text("SELECT has_table_privilege('briefready_app', 'events', 'SELECT')")
                ).scalar_one()
                is False
            )
            for imm_tbl in ("item_events", "scope_versions", "rate_limits", "global_counters"):
                assert (
                    conn.execute(
                        text("SELECT has_table_privilege('briefready_app', :t, 'DELETE')"),
                        {"t": imm_tbl},
                    ).scalar_one()
                    is False
                )
            assert (
                conn.execute(
                    text(
                        "SELECT has_table_privilege("
                        "'briefready_purge', 'global_counters', 'DELETE')"
                    )
                ).scalar_one()
                is False
            )
    finally:
        owner_engine.dispose()


def test_rls_blocks_unset_context_and_isolates_where_less_select_update_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(monkeypatch)
    settings = get_settings()
    app = create_app()
    c1, c2 = TestClient(app), TestClient(app)
    csrf1, _ = _create_ws(c1)
    csrf2, _ = _create_ws(c2)

    p1 = c1.post(
        "/api/projects",
        headers={"X-CSRF-Token": csrf1, "X-Captcha-Token": "test-pass"},
        json={"title": "WS1", "text": "Build a 5-page website."},
    ).json()
    p2 = c2.post(
        "/api/projects",
        headers={"X-CSRF-Token": csrf2, "X-Captcha-Token": "test-pass"},
        json={"title": "WS2", "text": "Build a dashboard."},
    ).json()

    owner_engine = create_engine(settings.database_migration_url, future=True)
    app_engine = create_engine(settings.database_url, future=True)
    try:
        with owner_engine.connect() as conn:
            ws1_id = conn.execute(
                text("SELECT workspace_id FROM projects WHERE id = :pid"), {"pid": p1["id"]}
            ).scalar_one()

        # Without app.workspace_id, briefready_app sees 0 rows across all tenant tables
        with app_engine.begin() as conn:
            for tbl in TENANT_TABLES:
                cnt = conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one()  # noqa: S608
                assert cnt == 0, f"Unset context leaked {cnt} rows in {tbl}"

        # With WS1 context and NO WHERE clause, only WS1 rows are seen/updated/deleted
        with app_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.workspace_id', :wid, true)"), {"wid": str(ws1_id)}
            )
            seen_ids = {str(r[0]) for r in conn.execute(text("SELECT id FROM projects")).all()}
            assert seen_ids == {p1["id"]}
            assert p2["id"] not in seen_ids

            upd = conn.execute(text("UPDATE projects SET title = 'Renamed'"))
            assert upd.rowcount == 1
            dele = conn.execute(text("DELETE FROM projects"))
            assert dele.rowcount == 1

        # WS2's project is completely untouched!
        assert c2.get(f"/api/projects/{p2['id']}").json()["title"] == "WS2"
    finally:
        owner_engine.dispose()
        app_engine.dispose()
        c1.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf1}, json={"confirm": True}
        )
        c2.request(
            "DELETE", "/api/workspace", headers={"X-CSRF-Token": csrf2}, json={"confirm": True}
        )


def test_db_triggers_and_check_constraints(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure(monkeypatch)
    settings = get_settings()
    owner_engine = create_engine(settings.database_migration_url, future=True)
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    msg_id = uuid.uuid4()
    aid = uuid.uuid4()
    sv_id = uuid.uuid4()
    ev_id = uuid.uuid4()

    try:
        with owner_engine.begin() as conn:
            conn.execute(
                text("INSERT INTO workspaces (id, recovery_hash) VALUES (:id, :rh)"),
                {"id": ws_id, "rh": f"rh-{ws_id}"},
            )
            conn.execute(
                text("INSERT INTO projects (id, workspace_id, title) VALUES (:id, :wid, 'C')"),
                {"id": proj_id, "wid": ws_id},
            )
            conn.execute(
                text(
                    "INSERT INTO messages (id, project_id, workspace_id, kind, body) "
                    "VALUES (:id, :pid, :wid, 'REQUEST', 'hello')"
                ),
                {"id": msg_id, "pid": proj_id, "wid": ws_id},
            )
            conn.execute(
                text(
                    "INSERT INTO analyses "
                    "(id, message_id, project_id, workspace_id, mode, model_id, rule_version) "
                    "VALUES (:id, :mid, :pid, :wid, 'rules', 'r', '1.0.0')"
                ),
                {"id": aid, "mid": msg_id, "pid": proj_id, "wid": ws_id},
            )
            conn.execute(
                text(
                    "INSERT INTO scope_versions (id, project_id, workspace_id, sequence, content) "
                    "VALUES (:id, :pid, :wid, 1, CAST(:c AS jsonb))"
                ),
                {"id": sv_id, "pid": proj_id, "wid": ws_id, "c": json.dumps({"ok": True})},
            )
            conn.execute(
                text(
                    "INSERT INTO item_events "
                    "(id, project_id, workspace_id, action, slot, user_text) "
                    "VALUES (:id, :pid, :wid, 'ADD', 'features', 'x')"
                ),
                {"id": ev_id, "pid": proj_id, "wid": ws_id},
            )

        # 1. Immutability triggers
        with pytest.raises(DBAPIError, match="immutable"), owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE scope_versions SET sequence = 2 WHERE id = :id"), {"id": sv_id}
            )
        with pytest.raises(DBAPIError, match="append-only"), owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE item_events SET user_text = 'y' WHERE id = :id"), {"id": ev_id}
            )

        # 2. items_unclear_requires_reason CHECK
        with pytest.raises(IntegrityError), owner_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO items "
                    "(id, analysis_id, project_id, workspace_id, clause_no, slot, "
                    "polarity, start_cp, end_cp, status, reason, source) "
                    "VALUES (:id, :aid, :pid, :wid, 1, 'features', 'INCLUDE', 0, 5, "
                    "'UNCLEAR', NULL, 'CLIENT_MESSAGE')"
                ),
                {"id": uuid.uuid4(), "aid": aid, "pid": proj_id, "wid": ws_id},
            )

        # 3. messages.body length CHECK (0 and 10001 rejected)
        for bad_body in ("", "a" * 10_001):
            with pytest.raises(IntegrityError), owner_engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO messages (id, project_id, workspace_id, kind, body) "
                        "VALUES (:id, :pid, :wid, 'REQUEST', :body)"
                    ),
                    {"id": uuid.uuid4(), "pid": proj_id, "wid": ws_id, "body": bad_body},
                )

        # 4. links_purpose_payload CHECK
        with pytest.raises(IntegrityError), owner_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO links (id, token_hash, purpose, project_id, workspace_id, "
                    "scope_version_id, expires_at) "
                    "VALUES (:id, :th, 'ANSWER', :pid, :wid, :sv, now() + interval '1 day')"
                ),
                {
                    "id": uuid.uuid4(),
                    "th": f"th-{uuid.uuid4()}",
                    "pid": proj_id,
                    "wid": ws_id,
                    "sv": sv_id,
                },
            )
        with pytest.raises(IntegrityError), owner_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO links (id, token_hash, purpose, project_id, workspace_id, "
                    "scope_version_id, expires_at) "
                    "VALUES (:id, :th, 'APPROVE_SCOPE', :pid, :wid, NULL, now() + interval '1 day')"
                ),
                {"id": uuid.uuid4(), "th": f"th-{uuid.uuid4()}", "pid": proj_id, "wid": ws_id},
            )

        # 5. links_one_open_answer_per_project partial unique index
        with owner_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO links (id, token_hash, purpose, project_id, workspace_id, "
                    "scope_version_id, expires_at) "
                    "VALUES (:id, :th, 'ANSWER', :pid, :wid, NULL, now() + interval '1 day')"
                ),
                {"id": uuid.uuid4(), "th": f"open1-{ws_id}", "pid": proj_id, "wid": ws_id},
            )
        with pytest.raises(IntegrityError), owner_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO links (id, token_hash, purpose, project_id, workspace_id, "
                    "scope_version_id, expires_at) "
                    "VALUES (:id, :th, 'ANSWER', :pid, :wid, NULL, now() + interval '1 day')"
                ),
                {"id": uuid.uuid4(), "th": f"open2-{ws_id}", "pid": proj_id, "wid": ws_id},
            )

        # 6. events and security_audit have no content/body/quote columns
        with owner_engine.connect() as conn:
            for tbl in ("events", "security_audit"):
                cols = {
                    r[0]
                    for r in conn.execute(
                        text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_name = :t"
                        ),
                        {"t": tbl},
                    ).all()
                }
                assert cols.isdisjoint({"body", "text", "quote", "content", "payload"})
    finally:
        with owner_engine.begin() as conn:
            conn.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws_id})
        owner_engine.dispose()


def test_retention_purge_deletes_only_aged_rows_and_cli_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(monkeypatch)
    settings = get_settings()
    owner_engine = create_engine(settings.database_migration_url, future=True)

    idle_ws, active_ws = uuid.uuid4(), uuid.uuid4()
    old_ev, new_ev = uuid.uuid4(), uuid.uuid4()
    old_au, new_au = uuid.uuid4(), uuid.uuid4()
    old_rl = f"old-rl-{uuid.uuid4().hex}"
    new_rl = f"new-rl-{uuid.uuid4().hex}"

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
            conn.execute(
                text(
                    "INSERT INTO events (id, workspace_id, event_type, created_at) "
                    "VALUES (:id, NULL, 'old', now() - interval '91 days')"
                ),
                {"id": old_ev},
            )
            conn.execute(
                text(
                    "INSERT INTO events (id, workspace_id, event_type, created_at) "
                    "VALUES (:id, NULL, 'new', now() - interval '10 days')"
                ),
                {"id": new_ev},
            )
            conn.execute(
                text(
                    "INSERT INTO security_audit (id, workspace_id, action, actor, created_at) "
                    "VALUES (:id, NULL, 'old', 'system', now() - interval '181 days')"
                ),
                {"id": old_au},
            )
            conn.execute(
                text(
                    "INSERT INTO security_audit (id, workspace_id, action, actor, created_at) "
                    "VALUES (:id, NULL, 'new', 'system', now() - interval '10 days')"
                ),
                {"id": new_au},
            )
            conn.execute(
                text(
                    "INSERT INTO rate_limits (bucket_key, window_start, count) "
                    "VALUES (:b, now() - interval '3 days', 1)"
                ),
                {"b": old_rl},
            )
            conn.execute(
                text(
                    "INSERT INTO rate_limits (bucket_key, window_start, count) "
                    "VALUES (:b, now() - interval '1 hour', 1)"
                ),
                {"b": new_rl},
            )

        res = run_retention_purge(settings)
        assert res["workspaces_deleted"] >= 1
        assert res["events_deleted"] >= 1
        assert res["audit_deleted"] >= 1
        assert res["rate_limits_deleted"] >= 1

        with owner_engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT 1 FROM workspaces WHERE id = :id"), {"id": idle_ws}
                ).first()
                is None
            )
            assert (
                conn.execute(
                    text("SELECT 1 FROM workspaces WHERE id = :id"), {"id": active_ws}
                ).first()
                is not None
            )
            assert (
                conn.execute(text("SELECT 1 FROM events WHERE id = :id"), {"id": old_ev}).first()
                is None
            )
            assert (
                conn.execute(text("SELECT 1 FROM events WHERE id = :id"), {"id": new_ev}).first()
                is not None
            )
            assert (
                conn.execute(
                    text("SELECT 1 FROM security_audit WHERE id = :id"), {"id": old_au}
                ).first()
                is None
            )
            assert (
                conn.execute(
                    text("SELECT 1 FROM security_audit WHERE id = :id"), {"id": new_au}
                ).first()
                is not None
            )
            assert (
                conn.execute(
                    text("SELECT 1 FROM rate_limits WHERE bucket_key = :b"), {"b": old_rl}
                ).first()
                is None
            )
            assert (
                conn.execute(
                    text("SELECT 1 FROM rate_limits WHERE bucket_key = :b"), {"b": new_rl}
                ).first()
                is not None
            )

        # Smoke test CLI entrypoint
        proc = subprocess.run(
            [sys.executable, "-m", "briefready.services.purge"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert "workspaces_deleted" in proc.stdout
    finally:
        with owner_engine.begin() as conn:
            conn.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": active_ws})
            conn.execute(text("DELETE FROM events WHERE id = :id"), {"id": new_ev})
            conn.execute(text("DELETE FROM security_audit WHERE id = :id"), {"id": new_au})
            conn.execute(text("DELETE FROM rate_limits WHERE bucket_key = :b"), {"b": new_rl})
        owner_engine.dispose()
