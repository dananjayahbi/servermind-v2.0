"""Database engine, sessions, and seed/bootstrap helpers."""

from __future__ import annotations

import logging
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from servermind.core.config import Paths
from servermind.db.models import Base, ServerProfile

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_lock = threading.Lock()

SCHEMA_VERSION = 1


def _pragma(connection: Any) -> None:
    cursor = connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.execute("PRAGMA temp_store=MEMORY")
    finally:
        cursor.close()


def configure_database(db_path: Path, *, echo: bool = False, pool_size: int = 20) -> Engine:
    global _engine, _session_factory
    with _lock:
        if _engine is not None:
            _engine.dispose()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        engine = _EngineFactory.create(db_path, echo=echo, pool_size=pool_size)
        event.listen(engine, "connect", lambda conn, _record: _pragma(conn))
        _engine = engine
        _session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        return engine


class _EngineFactory:
    @staticmethod
    def create(db_path: Path, *, echo: bool, pool_size: int) -> Engine:
        from sqlalchemy import create_engine

        return create_engine(
            f"sqlite+pysqlite:///{db_path.as_posix()}",
            echo=echo,
            future=True,
            connect_args={"check_same_thread": False, "timeout": 30},
            poolclass=QueuePool,
            pool_size=max(5, pool_size),
            max_overflow=max(10, pool_size),
            pool_pre_ping=True,
        )


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("Database is not configured")
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        raise RuntimeError("Database is not configured")
    return _session_factory


@contextmanager
def session_scope() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def _user_version(engine: Engine) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text("PRAGMA user_version")).scalar_one())


def _set_user_version(engine: Engine, version: int) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"PRAGMA user_version={int(version)}"))


def _backup_db(paths: Paths) -> Path | None:
    if not paths.db.exists() or paths.db.stat().st_size == 0:
        return None
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    target = paths.backups / f"servermind-{stamp}.db"
    try:
        shutil.copy2(paths.db, target)
        return target
    except OSError as exc:
        logger.warning("Could not back up database: %s", exc)
        return None


def init_database(paths: Paths, *, seed: bool = True) -> int:
    """Create tables, apply migrations, and optionally seed defaults."""
    paths.ensure()
    engine = configure_database(paths.db)
    current = _user_version(engine)
    if current == 0 and paths.db.exists() and paths.db.stat().st_size > 0:
        _backup_db(paths)

    Base.metadata.create_all(engine)

    # Future migrations are applied here, in order, when SCHEMA_VERSION grows.
    if current < SCHEMA_VERSION:
        _set_user_version(engine, SCHEMA_VERSION)

    if seed:
        seed_defaults()
    return SCHEMA_VERSION


def seed_defaults() -> None:
    from servermind.db.models import Workflow
    from servermind.services.settings import DEFAULT_SETTINGS, ensure_default_settings
    from servermind.workflows.templates import build_default_templates

    ensure_default_settings()

    with session_scope() as db:
        existing = db.query(Workflow).filter(Workflow.template_key.isnot(None)).count()
        if existing == 0:
            for template in build_default_templates():
                db.add(
                    Workflow(
                        name=template["name"],
                        description=template.get("description"),
                        nodes=template.get("nodes", []),
                        edges=template.get("edges", []),
                        variables=template.get("variables", []),
                        tags=template.get("tags", []),
                        template_key=template.get("id"),
                    )
                )
        # Touch defaults so settings exist even on upgraded databases.
        for key, value in DEFAULT_SETTINGS.items():
            # ensure_default_settings already handles this; kept for clarity.
            del key, value
        if db.query(ServerProfile).count() == 0:
            logger.info("No server profiles yet")


def quick_check(path: Path) -> bool:
    try:
        with sqlite3.connect(path) as conn:
            return conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    except Exception:
        return False
