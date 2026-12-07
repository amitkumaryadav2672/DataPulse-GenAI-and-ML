import os
from collections.abc import Generator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, JSON, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def _ensure_postgres_client_on_path() -> None:
    """On Windows, ensure official PostgreSQL libpq.dll is discoverable if installed."""
    if os.name != "nt":
        return
    pg_root = Path(r"C:\Program Files\PostgreSQL")
    if not pg_root.exists():
        return
    for bin_dir in sorted(pg_root.glob("*/bin"), reverse=True):
        if (bin_dir / "libpq.dll").exists():
            bin_str = str(bin_dir)
            if bin_str not in os.environ.get("PATH", ""):
                os.environ["PATH"] = f"{bin_str};{os.environ.get('PATH', '')}"
            break


@lru_cache
def get_engine() -> Engine:
    """Lazily create and cache the SQLAlchemy Engine."""
    _ensure_postgres_client_on_path()
    settings = get_settings()
    return create_engine(
        settings.DATABASE_URL,
        pool_pre_ping=True,
        future=True,
    )


def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(
        bind=get_engine(),
        autocommit=False,
        autoflush=False,
        class_=Session,
    )


def get_db() -> Generator[Session, None, None]:
    """Provide a transactional database session per request."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
