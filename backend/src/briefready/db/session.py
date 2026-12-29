from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from briefready.config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine, _session_factory
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
            future=True,
        )
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        get_engine()
    assert _session_factory is not None
    return _session_factory


def reset_engine() -> None:
    """Dispose cached engine (used by tests when swapping DATABASE_URL)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


@contextmanager
def db_session() -> Iterator[Session]:
    factory = get_session_factory()
    with factory() as session:
        yield session


def set_workspace_context(session: Session, workspace_id: uuid.UUID) -> None:
    """Scope current transaction to one workspace under FORCE ROW LEVEL SECURITY."""
    session.execute(
        text("SELECT set_config('app.workspace_id', :wid, true)"),
        {"wid": str(workspace_id)},
    )
