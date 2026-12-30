"""Harden RLS policies and revoke excessive role privileges.

Revision ID: 0002_hardening_rls_and_grants
Revises: 0001_initial_schema
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002_hardening_rls_and_grants"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        -- Enable and FORCE RLS on security_audit and rate_limits
        ALTER TABLE security_audit ENABLE ROW LEVEL SECURITY;
        ALTER TABLE security_audit FORCE ROW LEVEL SECURITY;

        ALTER TABLE rate_limits ENABLE ROW LEVEL SECURITY;
        ALTER TABLE rate_limits FORCE ROW LEVEL SECURITY;

        -- Replace overly permissive events policy
        DROP POLICY IF EXISTS events_tenant ON events;

        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_app') THEN
                -- security_audit: INSERT-only for runtime role
                REVOKE SELECT, UPDATE, DELETE ON security_audit FROM briefready_app;
                DROP POLICY IF EXISTS security_audit_app_insert ON security_audit;
                CREATE POLICY security_audit_app_insert ON security_audit
                    FOR INSERT TO briefready_app
                    WITH CHECK (workspace_id IS NULL OR workspace_id = current_workspace_id());

                -- events: INSERT-only for runtime role (blocks cross-tenant/global reads or edits)
                REVOKE SELECT, UPDATE, DELETE ON events FROM briefready_app;
                DROP POLICY IF EXISTS events_app_insert ON events;
                CREATE POLICY events_app_insert ON events
                    FOR INSERT TO briefready_app
                    WITH CHECK (workspace_id IS NULL OR workspace_id = current_workspace_id());

                -- Append-only / immutable tables: revoke direct UPDATE/DELETE from runtime role
                -- (ON DELETE CASCADE from workspaces/projects runs as table owner.)
                REVOKE UPDATE, DELETE ON item_events, scope_versions FROM briefready_app;

                -- rate_limits & global_counters: no direct DELETE by runtime role
                REVOKE DELETE ON rate_limits, global_counters FROM briefready_app;
                DROP POLICY IF EXISTS rate_limits_app_all ON rate_limits;
                CREATE POLICY rate_limits_app_all ON rate_limits
                    FOR ALL TO briefready_app
                    USING (true)
                    WITH CHECK (true);
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_purge') THEN
                -- Purge role must only touch expired rows on security_audit and rate_limits
                REVOKE SELECT, DELETE ON global_counters FROM briefready_purge;

                DROP POLICY IF EXISTS security_audit_purge ON security_audit;
                DROP POLICY IF EXISTS security_audit_purge_del ON security_audit;
                CREATE POLICY security_audit_purge ON security_audit
                    FOR SELECT TO briefready_purge
                    USING (created_at < now() - interval '180 days');
                CREATE POLICY security_audit_purge_del ON security_audit
                    FOR DELETE TO briefready_purge
                    USING (created_at < now() - interval '180 days');

                DROP POLICY IF EXISTS rate_limits_purge ON rate_limits;
                DROP POLICY IF EXISTS rate_limits_purge_del ON rate_limits;
                CREATE POLICY rate_limits_purge ON rate_limits
                    FOR SELECT TO briefready_purge
                    USING (window_start < now() - interval '2 days');
                CREATE POLICY rate_limits_purge_del ON rate_limits
                    FOR DELETE TO briefready_purge
                    USING (window_start < now() - interval '2 days');
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP POLICY IF EXISTS rate_limits_purge_del ON rate_limits;
        DROP POLICY IF EXISTS rate_limits_purge ON rate_limits;
        DROP POLICY IF EXISTS rate_limits_app_all ON rate_limits;
        DROP POLICY IF EXISTS security_audit_purge_del ON security_audit;
        DROP POLICY IF EXISTS security_audit_purge ON security_audit;
        DROP POLICY IF EXISTS security_audit_app_insert ON security_audit;
        DROP POLICY IF EXISTS events_app_insert ON events;

        ALTER TABLE rate_limits NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE rate_limits DISABLE ROW LEVEL SECURITY;
        ALTER TABLE security_audit NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE security_audit DISABLE ROW LEVEL SECURITY;

        CREATE POLICY events_tenant ON events
            USING (workspace_id IS NULL OR workspace_id = current_workspace_id())
            WITH CHECK (workspace_id IS NULL OR workspace_id = current_workspace_id());

        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON
                    item_events, scope_versions, events, rate_limits, global_counters
                TO briefready_app;
                GRANT SELECT, INSERT ON security_audit TO briefready_app;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_purge') THEN
                GRANT SELECT, DELETE ON global_counters TO briefready_purge;
            END IF;
        END
        $$;
        """
    )
