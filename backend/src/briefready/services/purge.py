from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import create_engine, text

from briefready.config import Settings

logger = logging.getLogger("briefready.purge")


def run_retention_purge(settings: Settings) -> dict[str, Any]:
    """Delete idle workspaces (>=30d) and aged telemetry/audit/rate-limit rows using purge role."""
    engine = create_engine(settings.database_purge_url, pool_pre_ping=True, future=True)
    try:
        with engine.begin() as conn:
            ws_res = conn.execute(
                text("DELETE FROM workspaces WHERE last_active_at < now() - interval '30 days'")
            )
            ev_res = conn.execute(
                text("DELETE FROM events WHERE created_at < now() - interval '90 days'")
            )
            au_res = conn.execute(
                text("DELETE FROM security_audit WHERE created_at < now() - interval '180 days'")
            )
            rl_res = conn.execute(
                text("DELETE FROM rate_limits WHERE window_start < now() - interval '2 days'")
            )
            result = {
                "workspaces_deleted": ws_res.rowcount or 0,
                "events_deleted": ev_res.rowcount or 0,
                "audit_deleted": au_res.rowcount or 0,
                "rate_limits_deleted": rl_res.rowcount or 0,
            }
            logger.info("retention_purge_completed %s", result)
            return result
    finally:
        engine.dispose()


if __name__ == "__main__":
    from briefready.config import get_settings

    logging.basicConfig(level=logging.INFO)
    print(run_retention_purge(get_settings()))
