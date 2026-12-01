"""Database engine, sessions, and seed/bootstrap helpers."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from servermind.core.config import Paths
from servermind.db.models import Base, ServerProfile

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_lock = threading.Lock()
_database_url: str | None = None

SCHEMA_VERSION = 13

# DAT-06: every schema transition carries an operator-facing rollback note.
MIGRATIONS: dict[int, dict[str, str]] = {
    1: {
        "name": "foundation",
        "description": "Profiles, published servers, leases, agents, audit, artefacts.",
        "rollback_notes": "Restore the pre-migration backup. Foundation tables hold the only copies of credentials and lease history.",
    },
    2: {
        "name": "fleet",
        "description": "Fleet inventory, blueprints, certificates, host keys, recordings.",
        "rollback_notes": "Restore the backup; dropping fleet tables also removes discovery history and trust decisions.",
    },
    3: {
        "name": "workflow-engine",
        "description": "Workflow graphs, executions, secrets, triggers, approvals.",
        "rollback_notes": "Restore the backup. Workflow secrets are encrypted with the active key ring; keep the key file alongside the rollback.",
    },
    4: {
        "name": "observability",
        "description": "Trace spans, SLOs, alerts, saved searches, audit anchors.",
        "rollback_notes": "Restore the backup. Audit anchors must be restored with the audit table or chain verification reports a break.",
    },
    5: {
        "name": "mcp-platform",
        "description": "Agent profiles, idempotency ledger, contexts, federation metadata.",
        "rollback_notes": "Restore the backup. Regenerate agent keys after a rollback if any key was issued after the snapshot.",
    },
    6: {
        "name": "leases-scheduling",
        "description": "Queues, reservations, pools, bundles, shared reads, preemption checkpoints.",
        "rollback_notes": "Restore the backup before restoring older application code; active leases are not portable across schema versions.",
    },
    7: {
        "name": "deployment",
        "description": "Targets, releases, runs, approvals, schedules, rollouts, locks, webhooks.",
        "rollback_notes": "Restore the backup. Release artifacts live on disk; keep the artefacts directory until the rollback is accepted.",
    },
    8: {
        "name": "data-platform",
        "description": "Event outbox, backups, WAL archives, retention policies, cold archives, key ring, workspaces.",
        "rollback_notes": "Restore the pre-migration backup and remove the DAT tables with the matching downgrade script if a manual rollback is required.",
    },
    9: {
        "name": "developer-platform",
        "description": "Webhook delivery audit trail with response status, timing, and dead-letter history.",
        "rollback_notes": "Restore the pre-migration backup. Plugin modules and webhook subscriptions live in settings and can be re-applied after rollback.",
    },
    10: {
        "name": "integrations",
        "description": "Integration provider configuration, test/send history, and external delivery records.",
        "rollback_notes": "Restore the pre-migration backup. Provider tokens are workflow secrets and are not removed by a schema rollback.",
    },
    11: {
        "name": "ai-native",
        "description": "Agent memory scratchpads and grounded AI decision/explanation traces.",
        "rollback_notes": "Restore the pre-migration backup. AI decisions are advisory records; removing them does not affect leases or deployments.",
    },
    12: {
        "name": "collaboration",
        "description": "Comments, handoffs, share links, approval votes/quorum, on-call, incident channels, team workspaces, audit reviews, and postmortems.",
        "rollback_notes": "Restore the pre-migration backup. Share links should be revoked before a rollback; approval votes are tied to the restored approval rows.",
    },
    13: {
        "name": "scale",
        "description": "Durable background jobs, worker metadata, and monthly metric rollups.",
        "rollback_notes": "Restore the pre-migration backup. Stop workers before rollback so no job is claimed against an older schema.",
    },
}


def _pragma(connection: Any) -> None:
    cursor = connection.cursor()
    try:
        # journal_mode is persisted in the database file and is set once at configure
        # time; doing it on every new connection takes a write lock and serializes
        # concurrent opens.
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.execute("PRAGMA temp_store=MEMORY")
    finally:
        cursor.close()


def configure_database(
    db_path: Path | None = None,
    *,
    database_url: str | None = None,
    echo: bool = False,
    pool_size: int | None = None,
) -> Engine:
    global _engine, _session_factory, _database_url
    with _lock:
        if _engine is not None:
            _engine.dispose()
        resolved_pool = pool_size or int(os.environ.get("SERVERMIND_DB_POOL_SIZE", "50"))
        resolved_pool = max(5, min(200, resolved_pool))
        resolved = (database_url or os.environ.get("SERVERMIND_DATABASE_URL") or "").strip()
        if resolved:
            engine = _EngineFactory.create_url(resolved, echo=echo, pool_size=resolved_pool)
            _database_url = resolved
        else:
            if db_path is None:
                raise RuntimeError("A SQLite path or database URL is required")
            db_path.parent.mkdir(parents=True, exist_ok=True)
            engine = _EngineFactory.create(db_path, echo=echo, pool_size=resolved_pool)
            _database_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
        if engine.dialect.name == "sqlite":
            event.listen(engine, "connect", lambda conn, _record: _pragma(conn))
            with engine.connect() as connection:
                connection.exec_driver_sql("PRAGMA journal_mode=WAL")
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
            pool_timeout=10,
            pool_pre_ping=False,
        )

    @staticmethod
    def create_url(url: str, *, echo: bool, pool_size: int) -> Engine:
        """Create an engine for the optional PostgreSQL backend (DAT-01)."""
        from sqlalchemy import create_engine

        normalized = url
        if normalized.startswith("postgres://"):
            normalized = normalized.replace("postgres://", "postgresql+psycopg://", 1)
        elif normalized.startswith("postgresql://"):
            normalized = normalized.replace("postgresql://", "postgresql+psycopg://", 1)
        kwargs: dict[str, Any] = {
            "echo": echo,
            "future": True,
            "pool_pre_ping": True,
            "pool_size": max(5, pool_size),
            "max_overflow": max(10, pool_size),
        }
        if normalized.startswith("sqlite"):
            db_path = normalized.rsplit("///", 1)[-1]
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        try:
            return create_engine(normalized, **kwargs)
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "The configured database URL needs its driver. Install 'psycopg[binary]' "
                "for PostgreSQL, then restart ServerMind."
            ) from exc


def current_database_url() -> str | None:
    return _database_url


def is_sqlite(engine: Engine | None = None) -> bool:
    target = engine or _engine
    return bool(target is not None and target.dialect.name == "sqlite")


def database_info() -> dict[str, Any]:
    engine = _engine
    if engine is None:
        return {"configured": False}
    url = _database_url or ""
    redacted = url
    if "@" in redacted:
        scheme, rest = redacted.split("://", 1) if "://" in redacted else ("", redacted)
        credentials, host = rest.split("@", 1)
        user = credentials.split(":", 1)[0]
        redacted = f"{scheme}://{user}:***@{host}"
    return {
        "configured": True,
        "dialect": engine.dialect.name,
        "driver": engine.dialect.driver,
        "url": redacted,
        "sqlite": engine.dialect.name == "sqlite",
        "schema_version": SCHEMA_VERSION,
        "pool": {
            "size": getattr(engine.pool, "size", lambda: 0)(),
            "checked_out": getattr(engine.pool, "checkedout", lambda: 0)(),
        },
    }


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


def _schema_version(engine: Engine) -> int:
    """Return the persisted schema version for either SQLite or PostgreSQL."""
    inspector = inspect(engine)
    if "schema_migrations" in inspector.get_table_names():
        from servermind.db.models import SchemaMigration

        with Session(engine) as db:
            version = db.query(SchemaMigration.version).order_by(
                SchemaMigration.version.desc()
            ).first()
            if version is not None:
                return int(version[0])
    if engine.dialect.name == "sqlite":
        with engine.connect() as conn:
            return int(conn.execute(text("PRAGMA user_version")).scalar_one())
    return 0


def _set_schema_version(engine: Engine, version: int) -> None:
    if engine.dialect.name == "sqlite":
        with engine.begin() as conn:
            conn.execute(text(f"PRAGMA user_version={int(version)}"))


def _record_migrations(engine: Engine, *, current: int = 0) -> None:
    """Persist DAT-06 migration history with rollback notes."""
    from servermind.db.models import SchemaMigration

    with Session(engine) as db:
        existing = {int(row.version) for row in db.query(SchemaMigration).all()}
        now = datetime.now(UTC)
        for version in sorted(MIGRATIONS):
            if version > SCHEMA_VERSION or version in existing or version <= current:
                continue
            meta = MIGRATIONS[version]
            db.add(
                SchemaMigration(
                    version=version,
                    name=meta["name"],
                    description=meta["description"],
                    rollback_notes=meta["rollback_notes"],
                    checksum=hashlib.sha256(
                        f"{version}:{meta['name']}:{meta['description']}".encode()
                    ).hexdigest(),
                    duration_ms=0,
                    applied_at=now,
                )
            )
        db.commit()


def check_schema_compatibility(engine: Engine | None = None) -> dict[str, Any]:
    """DAT-12: refuse to run against a database from a newer ServerMind."""
    target = engine or _engine
    if target is None:
        return {
            "compatible": False,
            "reason": "database_not_configured",
            "current": 0,
            "supported": SCHEMA_VERSION,
        }
    current = _schema_version(target)
    compatible = current <= SCHEMA_VERSION
    return {
        "compatible": compatible,
        "current": current,
        "supported": SCHEMA_VERSION,
        "reason": None if compatible else "database_newer_than_application",
        "dialect": target.dialect.name,
    }


def _backup_db(paths: Paths) -> Path | None:
    if not paths.db.exists() or paths.db.stat().st_size == 0:
        return None
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    target = paths.backups / f"servermind-{stamp}.db"
    try:
        # The SQLite backup API is WAL-safe; a raw copy can miss frames.
        source = sqlite3.connect(paths.db)
        try:
            destination = sqlite3.connect(target)
            try:
                source.backup(destination)
            finally:
                destination.close()
        finally:
            source.close()
        return target
    except (OSError, sqlite3.Error) as exc:
        logger.warning("Could not back up database: %s", exc)
        try:
            shutil.copy2(paths.db, target)
            return target
        except OSError:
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
        "approval_requests": [
            ("required_approvals", "INTEGER NOT NULL DEFAULT 1"),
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


def _migrate_postgres_indexes(engine: Engine) -> None:
    """Create partial unique indexes that SQLAlchemy does not emit for PG."""
    if engine.dialect.name != "postgresql":
        return
    statements = [
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_active_exclusive_lease_per_server "
        "ON leases (published_server_id) WHERE status = 'ACTIVE' AND mode = 'EXCLUSIVE'",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_active_deployment_lock "
        "ON deployment_locks (target_id) WHERE status = 'ACTIVE'",
    ]
    with engine.begin() as conn:
        for statement in statements:
            try:
                conn.execute(text(statement))
            except Exception:  # pragma: no cover - optional backend
                logger.warning("PostgreSQL index migration skipped: %s", statement)


def init_database(
    paths: Paths,
    *,
    seed: bool = True,
    database_url: str | None = None,
) -> int:
    """Create tables, apply migrations, and optionally seed defaults.

    DAT-01: pass ``database_url`` (or set ``SERVERMIND_DATABASE_URL``) to use
    PostgreSQL. SQLite remains the default desktop backend.
    """
    from servermind.core.errors import SchemaTooNewError

    resolved_url = (database_url or os.environ.get("SERVERMIND_DATABASE_URL") or "").strip()
    if not resolved_url:
        paths.ensure()
    engine = configure_database(paths.db, database_url=resolved_url or None)
    current = _schema_version(engine)
    if current > SCHEMA_VERSION:
        raise SchemaTooNewError(current, SCHEMA_VERSION)
    if current > 0 and current < SCHEMA_VERSION and is_sqlite(engine):
        _backup_db(paths)

    Base.metadata.create_all(engine)

    # Legacy additive migrations are SQLite-specific; fresh PostgreSQL
    # databases are created correctly by create_all.
    if current < SCHEMA_VERSION:
        if is_sqlite(engine):
            _add_missing_columns(engine)
            _migrate_lease_indexes(engine)
            _migrate_observability_indexes(engine)
            _migrate_deployment_indexes(engine)
        else:
            _migrate_postgres_indexes(engine)
        _record_migrations(engine, current=current)
        _set_schema_version(engine, SCHEMA_VERSION)
    else:
        _record_migrations(engine, current=0 if current == 0 else current)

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
