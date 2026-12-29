"""Initial BriefReady schema with strict RLS, triggers, and SECURITY DEFINER lookups.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE workspaces (
            id uuid PRIMARY KEY,
            recovery_hash text NOT NULL UNIQUE,
            created_at timestamptz NOT NULL DEFAULT now(),
            last_active_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE sessions (
            token_hash text PRIMARY KEY,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            csrf_hash text NOT NULL,
            expires_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_sessions_workspace ON sessions(workspace_id);

        CREATE TABLE projects (
            id uuid PRIMARY KEY,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
            revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_projects_workspace_updated ON projects(workspace_id, updated_at DESC, id DESC);

        CREATE TABLE messages (
            id uuid PRIMARY KEY,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            kind text NOT NULL CHECK (kind IN ('REQUEST','REPLY','LINK_ANSWER','FOLLOWUP','APPROVAL_REPLY')),
            body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 10000),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_messages_project ON messages(project_id, created_at);

        CREATE TABLE analyses (
            id uuid PRIMARY KEY,
            message_id uuid NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            mode text NOT NULL CHECK (mode IN ('model','rules')),
            model_id text NOT NULL,
            rule_version text NOT NULL,
            clauses jsonb NOT NULL DEFAULT '[]'::jsonb,
            files_mentioned jsonb NOT NULL DEFAULT '[]'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_analyses_message ON analyses(message_id);
        CREATE INDEX idx_analyses_project ON analyses(project_id);

        CREATE TABLE items (
            id uuid PRIMARY KEY,
            analysis_id uuid NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            clause_no integer NOT NULL CHECK (clause_no >= 1),
            slot text NOT NULL CHECK (slot IN (
                'deliverables','features','pages','content_provider','dates',
                'definition_of_done','goal','constraints','responsibilities',
                'design_direction','hosting_upkeep','budget','other'
            )),
            polarity text NOT NULL CHECK (polarity IN ('INCLUDE','EXCLUDE')),
            start_cp integer NOT NULL CHECK (start_cp >= 0),
            end_cp integer NOT NULL CHECK (end_cp > start_cp),
            status text NOT NULL CHECK (status IN ('CONFIRMED','UNCLEAR')),
            reason text,
            source text NOT NULL CHECK (source IN ('CLIENT_MESSAGE','PASTED_REPLY','CLIENT_LINK')),
            superseded_by uuid REFERENCES items(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT items_unclear_requires_reason CHECK (
                status = 'CONFIRMED' OR (reason IS NOT NULL AND char_length(reason) > 0)
            )
        );
        CREATE INDEX idx_items_project ON items(project_id);
        CREATE INDEX idx_items_analysis ON items(analysis_id);

        CREATE TABLE item_events (
            id uuid PRIMARY KEY,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            item_id uuid REFERENCES items(id) ON DELETE CASCADE,
            action text NOT NULL CHECK (action IN (
                'REWORD','REJECT','RESTORE','MOVE','ADD','EXCLUDE_CLAUSE','SELECT_CURRENT'
            )),
            slot text,
            user_text text,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_item_events_project ON item_events(project_id, created_at);

        CREATE TABLE questions (
            id uuid PRIMARY KEY,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            slot text NOT NULL,
            body text NOT NULL,
            rank integer NOT NULL CHECK (rank >= 0),
            options jsonb NOT NULL DEFAULT '[]'::jsonb,
            approved boolean NOT NULL DEFAULT false,
            revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_questions_project_rank ON questions(project_id, rank);

        CREATE TABLE checklist_items (
            id uuid PRIMARY KEY,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            item_id uuid REFERENCES items(id) ON DELETE SET NULL,
            label text NOT NULL CHECK (char_length(label) BETWEEN 1 AND 500),
            source text NOT NULL CHECK (source IN ('CONFIRMED','ADDED_BY_US')),
            ticked boolean NOT NULL DEFAULT false,
            removed boolean NOT NULL DEFAULT false,
            revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_checklist_project ON checklist_items(project_id);

        CREATE TABLE scope_versions (
            id uuid PRIMARY KEY,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            sequence integer NOT NULL CHECK (sequence >= 1),
            content jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (project_id, sequence)
        );
        CREATE INDEX idx_scope_versions_project ON scope_versions(project_id, sequence DESC);

        CREATE TABLE links (
            id uuid PRIMARY KEY,
            token_hash text NOT NULL UNIQUE,
            purpose text NOT NULL CHECK (purpose IN ('ANSWER','APPROVE_SCOPE')),
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            scope_version_id uuid REFERENCES scope_versions(id) ON DELETE CASCADE,
            questions jsonb,
            expires_at timestamptz NOT NULL,
            revoked_at timestamptz,
            consumed_at timestamptz,
            idempotency_key text,
            payload_hash text,
            receipt_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT links_purpose_payload CHECK (
                (purpose = 'ANSWER' AND scope_version_id IS NULL)
                OR (purpose = 'APPROVE_SCOPE' AND scope_version_id IS NOT NULL)
            )
        );
        CREATE UNIQUE INDEX idx_links_one_open_answer_per_project
            ON links(project_id)
            WHERE purpose = 'ANSWER' AND revoked_at IS NULL AND consumed_at IS NULL;
        CREATE INDEX idx_links_project ON links(project_id);

        CREATE TABLE answers (
            link_id uuid NOT NULL REFERENCES links(id) ON DELETE CASCADE,
            question_id uuid NOT NULL,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            message_id uuid REFERENCES messages(id) ON DELETE SET NULL,
            kind text NOT NULL CHECK (kind IN ('OPTION','TEXT','NOT_SURE')),
            option_id text,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (link_id, question_id)
        );

        CREATE TABLE approvals (
            id uuid PRIMARY KEY,
            scope_version_id uuid NOT NULL REFERENCES scope_versions(id) ON DELETE CASCADE,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            method text NOT NULL CHECK (method IN ('LINK','PASTED_REPLY')),
            decision text NOT NULL CHECK (decision IN ('APPROVED','CHANGES_REQUESTED')),
            comment text CHECK (comment IS NULL OR char_length(comment) <= 2000),
            message_id uuid REFERENCES messages(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_approvals_version ON approvals(scope_version_id);

        CREATE TABLE changes (
            id uuid PRIMARY KEY,
            base_version_id uuid NOT NULL REFERENCES scope_versions(id) ON DELETE CASCADE,
            project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            item_id uuid NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            locked_item_id uuid,
            outcome text NOT NULL CHECK (outcome IN ('REPEAT','CHANGED','REMOVES','NEW','REVIEW')),
            decision text NOT NULL DEFAULT 'PENDING' CHECK (decision IN ('PENDING','ACCEPTED','REJECTED')),
            revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_changes_base_version ON changes(base_version_id);

        -- Content-free telemetry, audit, rate limits, and global counters
        CREATE TABLE events (
            id uuid PRIMARY KEY,
            workspace_id uuid REFERENCES workspaces(id) ON DELETE CASCADE,
            event_type text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_events_created_at ON events(created_at);

        CREATE TABLE security_audit (
            id uuid PRIMARY KEY,
            workspace_id uuid REFERENCES workspaces(id) ON DELETE SET NULL,
            action text NOT NULL,
            actor text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX idx_security_audit_created_at ON security_audit(created_at);

        CREATE TABLE rate_limits (
            bucket_key text NOT NULL,
            window_start timestamptz NOT NULL,
            count integer NOT NULL DEFAULT 0 CHECK (count >= 0),
            PRIMARY KEY (bucket_key, window_start)
        );
        CREATE INDEX idx_rate_limits_window ON rate_limits(window_start);

        CREATE TABLE global_counters (
            counter_key text NOT NULL,
            day date NOT NULL,
            count integer NOT NULL DEFAULT 0 CHECK (count >= 0),
            PRIMARY KEY (counter_key, day)
        );

        -- Immutability triggers
        CREATE OR REPLACE FUNCTION prevent_scope_version_update()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'scope_versions rows are immutable';
        END;
        $$;

        CREATE TRIGGER trg_scope_versions_no_update
            BEFORE UPDATE ON scope_versions
            FOR EACH ROW EXECUTE FUNCTION prevent_scope_version_update();

        CREATE OR REPLACE FUNCTION prevent_item_event_update()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'item_events rows are append-only';
        END;
        $$;

        CREATE TRIGGER trg_item_events_no_update
            BEFORE UPDATE ON item_events
            FOR EACH ROW EXECUTE FUNCTION prevent_item_event_update();

        -- Helper to read current transaction workspace UUID safely
        CREATE OR REPLACE FUNCTION current_workspace_id()
        RETURNS uuid LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('app.workspace_id', true), '')::uuid;
        $$;

        -- Narrow SECURITY DEFINER hash-lookup functions (cannot enumerate or leak message content)
        CREATE OR REPLACE FUNCTION lookup_session_by_hash(p_token_hash text)
        RETURNS TABLE (
            token_hash text,
            workspace_id uuid,
            csrf_hash text,
            expires_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT s.token_hash, s.workspace_id, s.csrf_hash, s.expires_at
            FROM sessions s
            WHERE s.token_hash = p_token_hash
            LIMIT 1;
        $$;

        CREATE OR REPLACE FUNCTION lookup_workspace_by_recovery_hash(p_recovery_hash text)
        RETURNS TABLE (id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT w.id
            FROM workspaces w
            WHERE w.recovery_hash = p_recovery_hash
            LIMIT 1;
        $$;

        CREATE OR REPLACE FUNCTION lookup_link_by_hash(p_token_hash text)
        RETURNS TABLE (
            id uuid,
            purpose text,
            project_id uuid,
            workspace_id uuid,
            scope_version_id uuid,
            questions jsonb,
            expires_at timestamptz,
            revoked_at timestamptz,
            consumed_at timestamptz,
            idempotency_key text,
            payload_hash text,
            receipt_id uuid
        )
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT l.id, l.purpose, l.project_id, l.workspace_id, l.scope_version_id,
                   l.questions, l.expires_at, l.revoked_at, l.consumed_at,
                   l.idempotency_key, l.payload_hash, l.receipt_id
            FROM links l
            WHERE l.token_hash = p_token_hash
            LIMIT 1;
        $$;

        REVOKE ALL ON FUNCTION lookup_session_by_hash(text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION lookup_workspace_by_recovery_hash(text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION lookup_link_by_hash(text) FROM PUBLIC;

        -- Enable and FORCE Row-Level Security on every tenant table
        ALTER TABLE workspaces ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workspaces FORCE ROW LEVEL SECURITY;
        CREATE POLICY workspaces_tenant ON workspaces
            USING (id = current_workspace_id())
            WITH CHECK (id = current_workspace_id());

        ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE sessions FORCE ROW LEVEL SECURITY;
        CREATE POLICY sessions_tenant ON sessions
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
        ALTER TABLE projects FORCE ROW LEVEL SECURITY;
        CREATE POLICY projects_tenant ON projects
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE messages ENABLE ROW LEVEL SECURITY;
        ALTER TABLE messages FORCE ROW LEVEL SECURITY;
        CREATE POLICY messages_tenant ON messages
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE analyses ENABLE ROW LEVEL SECURITY;
        ALTER TABLE analyses FORCE ROW LEVEL SECURITY;
        CREATE POLICY analyses_tenant ON analyses
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE items ENABLE ROW LEVEL SECURITY;
        ALTER TABLE items FORCE ROW LEVEL SECURITY;
        CREATE POLICY items_tenant ON items
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE item_events ENABLE ROW LEVEL SECURITY;
        ALTER TABLE item_events FORCE ROW LEVEL SECURITY;
        CREATE POLICY item_events_tenant ON item_events
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE questions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE questions FORCE ROW LEVEL SECURITY;
        CREATE POLICY questions_tenant ON questions
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE checklist_items ENABLE ROW LEVEL SECURITY;
        ALTER TABLE checklist_items FORCE ROW LEVEL SECURITY;
        CREATE POLICY checklist_items_tenant ON checklist_items
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE scope_versions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE scope_versions FORCE ROW LEVEL SECURITY;
        CREATE POLICY scope_versions_tenant ON scope_versions
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE links ENABLE ROW LEVEL SECURITY;
        ALTER TABLE links FORCE ROW LEVEL SECURITY;
        CREATE POLICY links_tenant ON links
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE answers ENABLE ROW LEVEL SECURITY;
        ALTER TABLE answers FORCE ROW LEVEL SECURITY;
        CREATE POLICY answers_tenant ON answers
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE approvals ENABLE ROW LEVEL SECURITY;
        ALTER TABLE approvals FORCE ROW LEVEL SECURITY;
        CREATE POLICY approvals_tenant ON approvals
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE changes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE changes FORCE ROW LEVEL SECURITY;
        CREATE POLICY changes_tenant ON changes
            USING (workspace_id = current_workspace_id())
            WITH CHECK (workspace_id = current_workspace_id());

        ALTER TABLE events ENABLE ROW LEVEL SECURITY;
        ALTER TABLE events FORCE ROW LEVEL SECURITY;
        CREATE POLICY events_tenant ON events
            USING (workspace_id IS NULL OR workspace_id = current_workspace_id())
            WITH CHECK (workspace_id IS NULL OR workspace_id = current_workspace_id());

        -- Dedicated least-privilege role grants (if roles exist)
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_app') THEN
                GRANT USAGE ON SCHEMA public TO briefready_app;
                GRANT SELECT, INSERT, UPDATE, DELETE ON
                    workspaces, sessions, projects, messages, analyses, items,
                    item_events, questions, checklist_items, scope_versions,
                    links, answers, approvals, changes, events, rate_limits, global_counters
                TO briefready_app;
                GRANT SELECT, INSERT ON security_audit TO briefready_app;
                GRANT EXECUTE ON FUNCTION current_workspace_id() TO briefready_app;
                GRANT EXECUTE ON FUNCTION lookup_session_by_hash(text) TO briefready_app;
                GRANT EXECUTE ON FUNCTION lookup_workspace_by_recovery_hash(text) TO briefready_app;
                GRANT EXECUTE ON FUNCTION lookup_link_by_hash(text) TO briefready_app;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_purge') THEN
                GRANT USAGE ON SCHEMA public TO briefready_purge;
                GRANT SELECT, DELETE ON workspaces, events, security_audit, rate_limits, global_counters TO briefready_purge;
                -- Purge role policy: may only delete workspaces idle >= 30 days
                CREATE POLICY workspaces_purge ON workspaces
                    FOR SELECT TO briefready_purge
                    USING (last_active_at < now() - interval '30 days');
                CREATE POLICY workspaces_purge_del ON workspaces
                    FOR DELETE TO briefready_purge
                    USING (last_active_at < now() - interval '30 days');
                CREATE POLICY events_purge ON events
                    FOR SELECT TO briefready_purge
                    USING (created_at < now() - interval '90 days');
                CREATE POLICY events_purge_del ON events
                    FOR DELETE TO briefready_purge
                    USING (created_at < now() - interval '90 days');
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS global_counters, rate_limits, security_audit, events,
            changes, approvals, answers, links, scope_versions, checklist_items,
            questions, item_events, items, analyses, messages, projects, sessions, workspaces CASCADE;
        DROP FUNCTION IF EXISTS lookup_link_by_hash(text);
        DROP FUNCTION IF EXISTS lookup_workspace_by_recovery_hash(text);
        DROP FUNCTION IF EXISTS lookup_session_by_hash(text);
        DROP FUNCTION IF EXISTS current_workspace_id();
        DROP FUNCTION IF EXISTS prevent_item_event_update();
        DROP FUNCTION IF EXISTS prevent_scope_version_update();
        """
    )
