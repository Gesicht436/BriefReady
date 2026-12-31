import os
from collections.abc import Iterator
from threading import Lock

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Base

# Serverless functions have a read-only filesystem except /tmp.
_DEFAULT_SQLITE_URL = (
    "sqlite:////tmp/briefready.db" if os.getenv("VERCEL") else "sqlite:///./briefready.db"
)
DATABASE_URL = os.getenv("DATABASE_URL") or _DEFAULT_SQLITE_URL
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.removeprefix("postgres://")
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.removeprefix("postgresql://")

engine_options: dict[str, object] = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite:"):
    engine_options["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
_tables_ready = False
_tables_lock = Lock()


def create_tables() -> None:
    global _tables_ready
    with _tables_lock:
        if not _tables_ready:
            Base.metadata.create_all(bind=engine)
            _tables_ready = True


def get_db() -> Iterator[Session]:
    if not _tables_ready:
        create_tables()
    with SessionLocal() as session:
        yield session