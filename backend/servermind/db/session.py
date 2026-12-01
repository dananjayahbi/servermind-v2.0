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

SCHEMA_VERSION = 7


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


def _add_missing_columns(engine: Engine) -> None:
    """Apply additive column migrations that create_all cannot perform."""
    additions: dict[str, list[tuple[str, str]]] = {
        "agents": [
            ("profile", "VARCHAR(32) NOT NULL DEFAULT 'operator'"),
            ("instructions", "TEXT"),
            ("approval_mode", "VARCHAR(24) NOT NULL DEFAULT 'review'"),
            ("rate_limit_per_minute", "INTEGER"),
            ("max_concurrent_calls", "INTEGER NOT NULL DEFAULT 4"),
            ("max_output_bytes", "INTEGER"),
            ("tool_allowlist", "JSON NOT NULL DEFAULT '[]'"),
            ("argument_policies", "JSON NOT NULL DEFAULT '{}'"),
            ("team", "VARCHAR(80)"),
            ("max_active_leases", "INTEGER"),
            ("max_queued_leases", "INTEGER"),
        ],
        "server_profiles": [
            ("server_class", "VARCHAR(32) NOT NULL DEFAULT 'unclassified'"),
            ("environment", "VARCHAR(24) NOT NULL DEFAULT 'dev'"),
            ("bastion_profile_id", "VARCHAR(36)"),
            ("credential_expires_at", "DATETIME"),
            ("credential_rotated_at", "DATETIME"),
            ("certificate_path", "TEXT"),
            ("certificate_expires_at", "DATETIME"),
            ("agent_forwarding", "VARCHAR(24) NOT NULL DEFAULT 'disabled'"),
            ("maintenance_mode", "BOOLEAN NOT NULL DEFAULT 0"),
            ("maintenance_until", "DATETIME"),
            ("maintenance_note", "TEXT"),
            ("blueprint_id", "VARCHAR(36)"),
            ("decommissioned_at", "DATETIME"),
        ],
        "tunnels": [
            ("owner_type", "VARCHAR(16) NOT NULL DEFAULT 'OPERATOR'"),
            ("agent_id", "VARCHAR(36)"),
            ("lease_id", "VARCHAR(36)"),
            ("auto_stop", "BOOLEAN NOT NULL DEFAULT 1"),
        ],
        "workflows": [
            ("version", "INTEGER NOT NULL DEFAULT 1"),
            ("published", "BOOLEAN NOT NULL DEFAULT 0"),
            ("published_version", "INTEGER"),
            ("inputs", "JSON NOT NULL DEFAULT '[]'"),
            ("outputs", "JSON NOT NULL DEFAULT '{}'"),
            ("limits", "JSON NOT NULL DEFAULT '{}'"),
            ("concurrency_group", "VARCHAR(80)"),
        ],
        "workflow_executions": [
            ("workflow_version", "INTEGER"),
            ("graph", "JSON NOT NULL DEFAULT '{}'"),
            ("checkpoint", "JSON NOT NULL DEFAULT '{}'"),
            ("outputs", "JSON NOT NULL DEFAULT '{}'"),
            ("artifacts", "JSON NOT NULL DEFAULT '[]'"),
            ("trigger", "VARCHAR(40) NOT NULL DEFAULT 'manual'"),
            ("dry_run", "BOOLEAN NOT NULL DEFAULT 0"),
            ("mode", "VARCHAR(24) NOT NULL DEFAULT 'RUN'"),
            ("parent_execution_id", "VARCHAR(36)"),
            ("resumed_from", "VARCHAR(36)"),
            ("pause_requested", "BOOLEAN NOT NULL DEFAULT 0"),
            ("step_mode", "BOOLEAN NOT NULL DEFAULT 0"),
            ("concurrency_group", "VARCHAR(80)"),
            ("limits", "JSON NOT NULL DEFAULT '{}'"),
            ("metrics", "JSON NOT NULL DEFAULT '{}'"),
            ("compensations", "JSON NOT NULL DEFAULT '[]'"),
        ],
        "leases": [
            ("mode", "VARCHAR(24) NOT NULL DEFAULT 'EXCLUSIVE'"),
            ("priority", "INTEGER NOT NULL DEFAULT 50"),
            ("preemptible", "BOOLEAN NOT NULL DEFAULT 1"),
            ("capabilities", "JSON NOT NULL DEFAULT '[]'"),
            ("intent", "JSON NOT NULL DEFAULT '{}'"),
            ("bundle_id", "VARCHAR(36)"),
            ("reservation_id", "VARCHAR(36)"),
            ("pool_id", "VARCHAR(36)"),
            ("is_break_glass", "BOOLEAN NOT NULL DEFAULT 0"),
            ("justification", "TEXT"),
            ("preempted_by", "VARCHAR(36)"),
            ("checkpoint", "JSON NOT NULL DEFAULT '{}'"),
            ("heartbeat_at", "DATETIME"),
            ("grace_seconds", "INTEGER NOT NULL DEFAULT 30"),
        ],
        "audit_events": [
            ("seq", "INTEGER"),
            ("prev_hash", "VARCHAR(64)"),
            ("entry_hash", "VARCHAR(64)"),
        ],
        "metric_alert_rules": [
            ("channels", "JSON NOT NULL DEFAULT '[]'"),
        ],
    }
    with engine.begin() as conn:
        for table, columns in additions.items():
            existing = {
                row[1] for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            }
            if not existing:
                continue
            for name, ddl in columns:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
        # Backfill lease heartbeat values for rows created before the column existed.
        conn.execute(
            text(
                "UPDATE leases SET heartbeat_at = COALESCE(last_renewed_at, issued_at) "
                "WHERE heartbeat_at IS NULL"
            )
        )
        conn.execute(text("UPDATE leases SET capabilities = '[]' WHERE capabilities IS NULL"))
        conn.execute(
            text(
                "UPDATE leases SET capabilities = "
                "'[\"commands\",\"files\",\"deploy\",\"terminal\",\"observe\"]' "
                "WHERE capabilities = '[]'"
            )
        )


def _migrate_lease_indexes(engine: Engine) -> None:
    """Allow shared read observers next to one exclusive writer."""
    with engine.begin() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type = 'table'")
            ).fetchall()
        }
        if "leases" not in tables:
            return
        conn.execute(text("DROP INDEX IF EXISTS uq_active_lease_per_published_server"))
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_active_exclusive_lease_per_server "
                "ON leases (published_server_id) "
                "WHERE status = 'ACTIVE' AND mode = 'EXCLUSIVE'"
            )
        )


def _migrate_observability_indexes(engine: Engine) -> None:
    """Add indexes that create_all cannot add to pre-existing tables."""
    with engine.begin() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type = 'table'")
            ).fetchall()
        }
        if "audit_events" not in tables:
            return
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_audit_seq "
                "ON audit_events (seq)"
            )
        )


def _migrate_deployment_indexes(engine: Engine) -> None:
    """Keep one active mutation lock per target on upgraded databases."""
    with engine.begin() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type = 'table'")
            ).fetchall()
        }
        if "deployment_locks" not in tables:
            return
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_active_deployment_lock "
                "ON deployment_locks (target_id) WHERE status = 'ACTIVE'"
            )
        )


def init_database(paths: Paths, *, seed: bool = True) -> int:
    """Create tables, apply migrations, and optionally seed defaults."""
    paths.ensure()
    engine = configure_database(paths.db)
    current = _user_version(engine)
    if current == 0 and paths.db.exists() and paths.db.stat().st_size > 0:
        _backup_db(paths)

    Base.metadata.create_all(engine)

    # Migrations are additive and idempotent, so they are safe to re-run.
    if current < SCHEMA_VERSION:
        _add_missing_columns(engine)
        _migrate_lease_indexes(engine)
        _migrate_observability_indexes(engine)
        _migrate_deployment_indexes(engine)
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
