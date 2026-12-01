"""SQLAlchemy models for ServerMind v2.0."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ServerProfile(Base, TimestampMixin):
    __tablename__ = "server_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=22, nullable=False)
    username: Mapped[str] = mapped_column(String(80), nullable=False)
    auth_method: Mapped[str] = mapped_column(String(24), default="ppk", nullable=False)
    ppk_file_path: Mapped[str | None] = mapped_column(Text)
    password_enc: Mapped[str | None] = mapped_column(Text)
    sudo_password_enc: Mapped[str | None] = mapped_column(Text)
    passphrase_enc: Mapped[str | None] = mapped_column(Text)
    keepalive_transport_interval: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    keepalive_app_interval: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    connection_timeout: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    max_reconnect_attempts: Mapped[int | None] = mapped_column(Integer)
    reconnect_base_delay: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(24), default="teal", nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    server_class: Mapped[str] = mapped_column(
        String(32), default="unclassified", nullable=False
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Fleet identity and lifecycle (FLT-01..FLT-21)
    environment: Mapped[str] = mapped_column(String(24), default="dev", nullable=False)
    bastion_profile_id: Mapped[str | None] = mapped_column(String(36))
    credential_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    credential_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    certificate_path: Mapped[str | None] = mapped_column(Text)
    certificate_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    agent_forwarding: Mapped[str] = mapped_column(
        String(24), default="disabled", nullable=False
    )
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    maintenance_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    maintenance_note: Mapped[str | None] = mapped_column(Text)
    blueprint_id: Mapped[str | None] = mapped_column(String(36))
    decommissioned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    published_servers: Mapped[list[PublishedServer]] = relationship(
        back_populates="profile", cascade="save-update, merge"
    )


class Agent(Base, TimestampMixin):
    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    key_prefix: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    profile: Mapped[str] = mapped_column(String(32), default="operator", nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text)
    approval_mode: Mapped[str] = mapped_column(String(24), default="review", nullable=False)
    rate_limit_per_minute: Mapped[int | None] = mapped_column(Integer)
    max_concurrent_calls: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    max_output_bytes: Mapped[int | None] = mapped_column(Integer)
    tool_allowlist: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    argument_policies: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    team: Mapped[str | None] = mapped_column(String(80))
    max_active_leases: Mapped[int | None] = mapped_column(Integer)
    max_queued_leases: Mapped[int | None] = mapped_column(Integer)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_ip: Mapped[str | None] = mapped_column(String(64))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    leases: Mapped[list[Lease]] = relationship(back_populates="agent")


class PublishedServer(Base, TimestampMixin):
    __tablename__ = "published_servers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    alias: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(24), default="CONNECTING", nullable=False, index=True
    )
    connection_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    auto_start: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(80), default="operator", nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    profile: Mapped[ServerProfile] = relationship(back_populates="published_servers")
    leases: Mapped[list[Lease]] = relationship(
        back_populates="published_server", cascade="all, delete-orphan"
    )
    metrics: Mapped[list[ServerMetric]] = relationship(
        back_populates="published_server", cascade="all, delete-orphan"
    )


class Lease(Base, TimestampMixin):
    __tablename__ = "leases"
    __table_args__ = (
        Index(
            "uq_active_exclusive_lease_per_server",
            "published_server_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE' AND mode = 'EXCLUSIVE'"),
        ),
        Index("ix_leases_agent_status", "agent_id", "status"),
        Index("ix_leases_expires", "status", "expires_at"),
        Index("ix_leases_bundle", "bundle_id"),
        Index("ix_leases_reservation", "reservation_id"),
        Index("ix_leases_pool", "pool_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    published_server_id: Mapped[str] = mapped_column(
        ForeignKey("published_servers.id", ondelete="CASCADE"), nullable=False
    )
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    mode: Mapped[str] = mapped_column(String(24), default="EXCLUSIVE", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    preemptible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    capabilities: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    intent: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    bundle_id: Mapped[str | None] = mapped_column(String(36))
    reservation_id: Mapped[str | None] = mapped_column(String(36))
    pool_id: Mapped[str | None] = mapped_column(String(36))
    is_break_glass: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    justification: Mapped[str | None] = mapped_column(Text)
    preempted_by: Mapped[str | None] = mapped_column(String(36))
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ttl_seconds: Mapped[int] = mapped_column(Integer, default=900, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    grace_seconds: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    last_renewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    release_reason: Mapped[str | None] = mapped_column(String(120))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    published_server: Mapped[PublishedServer] = relationship(back_populates="leases")
    agent: Mapped[Agent] = relationship(back_populates="leases")


class ServerPool(Base, TimestampMixin):
    """A named group of published servers treated as one capacity pool."""

    __tablename__ = "server_pools"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    member_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    max_slots: Mapped[int | None] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class LeaseQueue(Base, TimestampMixin):
    """A fair-share wait queue for a busy server or pool."""

    __tablename__ = "lease_queue"
    __table_args__ = (
        Index("ix_queue_server_status", "published_server_id", "status", "priority", "created_at"),
        Index("ix_queue_pool_status", "pool_id", "status", "priority", "created_at"),
        Index("ix_queue_agent_status", "agent_id", "status"),
        Index("ix_queue_expires", "status", "expires_at"),
        Index(
            "uq_waiting_queue_server_agent",
            "published_server_id",
            "agent_id",
            unique=True,
            sqlite_where=text("status = 'WAITING' AND published_server_id IS NOT NULL"),
        ),
        Index(
            "uq_waiting_queue_pool_agent",
            "pool_id",
            "agent_id",
            unique=True,
            sqlite_where=text("status = 'WAITING' AND pool_id IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    published_server_id: Mapped[str | None] = mapped_column(
        ForeignKey("published_servers.id", ondelete="CASCADE")
    )
    pool_id: Mapped[str | None] = mapped_column(
        ForeignKey("server_pools.id", ondelete="CASCADE")
    )
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), default="WAITING", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    mode: Mapped[str] = mapped_column(String(24), default="EXCLUSIVE", nullable=False)
    requested_ttl_seconds: Mapped[int | None] = mapped_column(Integer)
    requested_capabilities: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    intent: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    preemptible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_break_glass: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    justification: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    granted_lease_id: Mapped[str | None] = mapped_column(String(36))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    agent: Mapped[Agent] = relationship()
    published_server: Mapped[PublishedServer | None] = relationship()
    pool: Mapped[ServerPool | None] = relationship()


class LeaseReservation(Base, TimestampMixin):
    """A scheduled window that holds capacity for one agent."""

    __tablename__ = "lease_reservations"
    __table_args__ = (
        Index("ix_reservations_status_start", "status", "starts_at"),
        Index("ix_reservations_server_status", "published_server_id", "status"),
        Index("ix_reservations_agent_status", "agent_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    published_server_id: Mapped[str] = mapped_column(
        ForeignKey("published_servers.id", ondelete="CASCADE"), nullable=False
    )
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), default="SCHEDULED", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    mode: Mapped[str] = mapped_column(String(24), default="EXCLUSIVE", nullable=False)
    capabilities: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    intent: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    justification: Mapped[str | None] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_id: Mapped[str | None] = mapped_column(String(36))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class LeaseBundle(Base, TimestampMixin):
    """An all-or-nothing group of leases claimed across several servers."""

    __tablename__ = "lease_bundles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    server_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    lease_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccessRequest(Base, TimestampMixin):
    __tablename__ = "access_requests"
    __table_args__ = (
        Index(
            "uq_pending_request_per_agent_profile",
            "agent_id",
            "profile_id",
            unique=True,
            sqlite_where=text("status = 'PENDING'"),
        ),
        Index("ix_access_requests_status", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    requested_ttl: Mapped[int] = mapped_column(Integer, default=900, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[str | None] = mapped_column(String(80))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    published_server_id: Mapped[str | None] = mapped_column(String(36))

    agent: Mapped[Agent] = relationship()
    profile: Mapped[ServerProfile] = relationship()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_ts", "ts"),
        Index("ix_audit_category_level", "category", "level", "ts"),
        Index("ix_audit_agent_ts", "agent_id", "ts"),
        Index("ix_audit_correlation", "correlation_id"),
        Index("ix_audit_seq", "seq", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    # Tamper-evident hash chain (OBS-14)
    seq: Mapped[int | None] = mapped_column(Integer)
    prev_hash: Mapped[str | None] = mapped_column(String(64))
    entry_hash: Mapped[str | None] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), default="SYSTEM", nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(80))
    actor_name: Mapped[str | None] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    profile_id: Mapped[str | None] = mapped_column(String(36), index=True)
    published_server_id: Mapped[str | None] = mapped_column(String(36), index=True)
    connection_id: Mapped[str | None] = mapped_column(String(36), index=True)
    lease_id: Mapped[str | None] = mapped_column(String(36), index=True)
    agent_id: Mapped[str | None] = mapped_column(String(36))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class CommandRecord(Base):
    __tablename__ = "command_records"
    __table_args__ = (
        Index("ix_commands_created", "created_at"),
        Index("ix_commands_agent", "agent_id", "created_at"),
        Index("ix_commands_connection", "connection_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    command_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    connection_id: Mapped[str | None] = mapped_column(String(36))
    published_server_id: Mapped[str | None] = mapped_column(String(36))
    lease_id: Mapped[str | None] = mapped_column(String(36))
    agent_id: Mapped[str | None] = mapped_column(String(36))
    actor_type: Mapped[str] = mapped_column(String(16), default="OPERATOR", nullable=False)
    mode: Mapped[str] = mapped_column(String(16), default="EXEC", nullable=False)
    command_preview: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="RUNNING", nullable=False)
    exit_code: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stdout_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stderr_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    truncated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class Workflow(Base, TimestampMixin):
    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    nodes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    edges: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    variables: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    template_key: Mapped[str | None] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    published: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    published_version: Mapped[int | None] = mapped_column(Integer)
    inputs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    outputs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    concurrency_group: Mapped[str | None] = mapped_column(String(80))

    executions: Mapped[list[WorkflowExecution]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    versions: Mapped[list[WorkflowVersion]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    triggers: Mapped[list[WorkflowTrigger]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )


class WorkflowVersion(Base):
    __tablename__ = "workflow_versions"
    __table_args__ = (
        Index("uq_workflow_version", "workflow_id", "version", unique=True),
        Index("ix_workflow_versions_created", "workflow_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    nodes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    edges: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    variables: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    inputs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    outputs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    concurrency_group: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    workflow: Mapped[Workflow] = relationship(back_populates="versions")


class WorkflowTrigger(Base, TimestampMixin):
    __tablename__ = "workflow_triggers"
    __table_args__ = (Index("ix_workflow_triggers_kind", "workflow_id", "kind"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), default="webhook", nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    secret: Mapped[str | None] = mapped_column(String(160))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    workflow: Mapped[Workflow] = relationship(back_populates="triggers")


class WorkflowSecret(Base, TimestampMixin):
    __tablename__ = "workflow_secrets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    value_enc: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)


class WorkflowHttpAuth(Base, TimestampMixin):
    __tablename__ = "workflow_http_auth"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), default="bearer", nullable=False)
    username: Mapped[str | None] = mapped_column(String(160))
    secret_enc: Mapped[str | None] = mapped_column(Text)
    header_name: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)


class WorkflowSnippet(Base, TimestampMixin):
    __tablename__ = "workflow_snippets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="general", nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    node: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)



class WorkflowExecution(Base, TimestampMixin):
    __tablename__ = "workflow_executions"
    __table_args__ = (
        Index("ix_exec_workflow_started", "workflow_id", "started_at"),
        Index("ix_exec_status", "status", "started_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(
        ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    target_connection_id: Mapped[str | None] = mapped_column(String(36))
    target_published_server_id: Mapped[str | None] = mapped_column(String(36))
    target_label: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    variables: Mapped[dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    logs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    triggered_by: Mapped[str] = mapped_column(String(80), default="operator", nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    workflow_version: Mapped[int | None] = mapped_column(Integer)
    graph: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    outputs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    artifacts: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    trigger: Mapped[str] = mapped_column(String(40), default="manual", nullable=False)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    mode: Mapped[str] = mapped_column(String(24), default="RUN", nullable=False)
    parent_execution_id: Mapped[str | None] = mapped_column(String(36))
    resumed_from: Mapped[str | None] = mapped_column(String(36))
    pause_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    step_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    concurrency_group: Mapped[str | None] = mapped_column(String(80))
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    compensations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )

    workflow: Mapped[Workflow] = relationship(back_populates="executions")


class WorkflowNodeApproval(Base, TimestampMixin):
    """A human decision required by an approval node inside an execution."""

    __tablename__ = "workflow_node_approvals"
    __table_args__ = (
        Index("ix_workflow_approvals_execution", "execution_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    execution_id: Mapped[str] = mapped_column(
        ForeignKey("workflow_executions.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str] = mapped_column(String(120), nullable=False)
    node_label: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text)


class UploadArtifact(Base):
    __tablename__ = "upload_artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ServerMetric(Base):
    __tablename__ = "server_metrics"
    __table_args__ = (
        Index("ix_metrics_server_ts", "published_server_id", "ts"),
        Index("ix_metrics_ts", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    published_server_id: Mapped[str] = mapped_column(
        ForeignKey("published_servers.id", ondelete="CASCADE"), nullable=False
    )
    connection_id: Mapped[str] = mapped_column(String(36), nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    cpu_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mem_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mem_used_mb: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mem_total_mb: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    disk_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    disk_used_gb: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    disk_total_gb: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    load_1: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    load_5: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    load_15: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    rx_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tx_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    uptime: Mapped[str | None] = mapped_column(String(255))
    os_name: Mapped[str | None] = mapped_column(String(255))
    kernel: Mapped[str | None] = mapped_column(String(255))
    processes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cpu_cores: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    published_server: Mapped[PublishedServer] = relationship(back_populates="metrics")


class TunnelRecord(Base):
    __tablename__ = "tunnels"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    connection_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    local_port: Mapped[int] = mapped_column(Integer, nullable=False)
    remote_host: Mapped[str] = mapped_column(String(255), default="localhost", nullable=False)
    remote_port: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    owner_type: Mapped[str] = mapped_column(String(16), default="OPERATOR", nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(36), index=True)
    lease_id: Mapped[str | None] = mapped_column(String(36), index=True)
    auto_stop: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApprovalRequest(Base, TimestampMixin):
    """Human-in-the-loop decision for a risky agent action."""

    __tablename__ = "approval_requests"
    __table_args__ = (
        Index("ix_approvals_status_created", "status", "created_at"),
        Index("ix_approvals_agent_status", "agent_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    risk_level: Mapped[str] = mapped_column(String(24), default="medium", nullable=False)
    risk_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    required_approvals: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[str | None] = mapped_column(String(120))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IdempotencyRecord(Base):
    """Cached result for a mutating tool call with an idempotency key."""

    __tablename__ = "idempotency_records"
    __table_args__ = (
        Index("uq_idempotency_agent_tool_key", "agent_id", "tool", "key", unique=True),
        Index("ix_idempotency_expires", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    tool: Mapped[str] = mapped_column(String(80), nullable=False)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AgentContext(Base, TimestampMixin):
    """Server-side workspace context so stateless MCP calls share intent."""

    __tablename__ = "agent_contexts"

    agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True
    )
    label: Mapped[str | None] = mapped_column(String(160))
    task: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


# ---------------------------------------------------------------------------
# Fleet management (FLT-01..FLT-21)
# ---------------------------------------------------------------------------


class ServerGroup(Base, TimestampMixin):
    """An operator-defined bundle of server profiles for bulk operations."""

    __tablename__ = "server_groups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(24), default="teal", nullable=False)
    member_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)


class ServerRunbook(Base, TimestampMixin):
    """Operational knowledge attached to a server profile."""

    __tablename__ = "server_runbooks"
    __table_args__ = (Index("ix_runbooks_profile", "profile_id", "sort_order"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), default="note", nullable=False)
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class ServerBlueprint(Base, TimestampMixin):
    """A repeatable provisioning baseline for new hosts."""

    __tablename__ = "server_blueprints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    spec: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    last_applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TopologyEdge(Base, TimestampMixin):
    """A dependency or access edge between two server profiles."""

    __tablename__ = "topology_edges"
    __table_args__ = (
        Index("ix_topology_source", "source_profile_id"),
        Index("ix_topology_target", "target_profile_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="CASCADE"), nullable=False
    )
    target_profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), default="depends_on", nullable=False)
    label: Mapped[str | None] = mapped_column(String(160))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class InventorySnapshot(Base):
    """A point-in-time package or service inventory for one server profile."""

    __tablename__ = "inventory_snapshots"
    __table_args__ = (Index("ix_inventory_profile_kind", "profile_id", "kind", "captured_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="CASCADE"), nullable=False
    )
    published_server_id: Mapped[str | None] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="command", nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class DesiredState(Base, TimestampMixin):
    """The declared baseline used to detect drift on a server."""

    __tablename__ = "desired_states"

    profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="CASCADE"), primary_key=True
    )
    spec: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="UNKNOWN", nullable=False)
    drift: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MetricAlertRule(Base, TimestampMixin):
    """A threshold rule evaluated against scheduled metric snapshots."""

    __tablename__ = "metric_alert_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    metric: Mapped[str] = mapped_column(String(40), default="cpu_percent", nullable=False)
    operator: Mapped[str] = mapped_column(String(8), default=">", nullable=False)
    threshold: Mapped[float] = mapped_column(Float, default=90.0, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="warning", nullable=False)
    scope: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    sustained_samples: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    cooldown_sec: Mapped[int] = mapped_column(Integer, default=1800, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    channels: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    last_fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MetricAlert(Base):
    """One fired metric alert."""

    __tablename__ = "metric_alerts"
    __table_args__ = (Index("ix_metric_alerts_created", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    rule_id: Mapped[str | None] = mapped_column(
        ForeignKey("metric_alert_rules.id", ondelete="SET NULL")
    )
    published_server_id: Mapped[str | None] = mapped_column(String(36))
    profile_id: Mapped[str | None] = mapped_column(String(36))
    metric: Mapped[str] = mapped_column(String(40), nullable=False)
    value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="warning", nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by: Mapped[str | None] = mapped_column(String(120))


class SshCertificate(Base, TimestampMixin):
    """Metadata for a short-lived SSH user certificate."""

    __tablename__ = "ssh_certificates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    profile_id: Mapped[str | None] = mapped_column(String(36))
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    key_id: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    principals: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    certificate_path: Mapped[str | None] = mapped_column(Text)
    public_key_path: Mapped[str | None] = mapped_column(Text)
    serial: Mapped[int | None] = mapped_column(Integer)
    valid_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    issued_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class HostKeyRecord(Base, TimestampMixin):
    """Pinned host-key trust state and change requests."""

    __tablename__ = "host_key_records"
    __table_args__ = (
        Index("uq_host_key_host_port", "hostname", "port", unique=True),
        Index("ix_host_key_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=22, nullable=False)
    key_type: Mapped[str | None] = mapped_column(String(64))
    fingerprint: Mapped[str | None] = mapped_column(String(160))
    previous_fingerprint: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(24), default="trusted", nullable=False)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(String(120))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class AddressRecord(Base, TimestampMixin):
    """Resolved addresses for a profile, used to detect dynamic-host drift."""

    __tablename__ = "address_records"

    profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="CASCADE"), primary_key=True
    )
    addresses: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    previous_addresses: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    changed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)


class DiscoveryJob(Base, TimestampMixin):
    """A network discovery run that requires explicit operator approval."""

    __tablename__ = "discovery_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    cidr: Mapped[str] = mapped_column(String(255), nullable=False)
    ports: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default="PENDING_APPROVAL", nullable=False
    )
    found: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(String(120))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class FleetImport(Base, TimestampMixin):
    """A parsed import waiting for operator review."""

    __tablename__ = "fleet_imports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source: Mapped[str] = mapped_column(String(24), nullable=False)
    filename: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(24), default="PREVIEW", nullable=False)
    entries: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DecommissionJob(Base, TimestampMixin):
    """The drain, archive, revoke, delete lifecycle for a server profile."""

    __tablename__ = "decommission_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(String(36), nullable=False)
    profile_name: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(24), default="DRAINING", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    archive_path: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SessionRecording(Base):
    """A command transcript recorded for accountability across jump hosts."""

    __tablename__ = "session_recordings"
    __table_args__ = (Index("ix_recordings_started", "started_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    connection_id: Mapped[str | None] = mapped_column(String(36))
    profile_id: Mapped[str | None] = mapped_column(String(36))
    published_server_id: Mapped[str | None] = mapped_column(String(36))
    lease_id: Mapped[str | None] = mapped_column(String(36))
    actor_type: Mapped[str] = mapped_column(String(16), default="SYSTEM", nullable=False)
    actor_name: Mapped[str | None] = mapped_column(String(120))
    agent_id: Mapped[str | None] = mapped_column(String(36))
    jump_path: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    entries: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    byte_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------------------
# Observability (OBS-01..OBS-16)
# ---------------------------------------------------------------------------


class TraceSpan(Base):
    """One unit of work in a distributed trace."""

    __tablename__ = "trace_spans"
    __table_args__ = (
        Index("ix_spans_trace", "trace_id", "start_at"),
        Index("ix_spans_start", "start_at"),
        Index("ix_spans_name", "name", "start_at"),
        Index("ix_spans_correlation", "correlation_id"),
        Index("ix_spans_execution", "workflow_execution_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    trace_id: Mapped[str] = mapped_column(String(32), nullable=False)
    span_id: Mapped[str] = mapped_column(String(16), nullable=False)
    parent_span_id: Mapped[str | None] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default="internal", nullable=False)
    component: Mapped[str] = mapped_column(String(32), default="app", nullable=False)
    status: Mapped[str] = mapped_column(String(8), default="OK", nullable=False)
    start_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    end_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), default="SYSTEM", nullable=False)
    actor_name: Mapped[str | None] = mapped_column(String(120))
    agent_id: Mapped[str | None] = mapped_column(String(36))
    lease_id: Mapped[str | None] = mapped_column(String(36))
    published_server_id: Mapped[str | None] = mapped_column(String(36))
    workflow_execution_id: Mapped[str | None] = mapped_column(String(36))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    events: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)


class ServiceObjective(Base, TimestampMixin):
    """An SLO with an error budget over a rolling window."""

    __tablename__ = "service_objectives"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(32), default="success_rate", nullable=False)
    target: Mapped[float] = mapped_column(Float, default=99.0, nullable=False)
    threshold_ms: Mapped[int] = mapped_column(Integer, default=2000, nullable=False)
    threshold_sec: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    scope: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SavedSearch(Base, TimestampMixin):
    """A reusable observability or audit filter."""

    __tablename__ = "saved_searches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), default="audit", nullable=False)
    query: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    owner: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AlertDelivery(Base):
    """One attempt to deliver an alert to a chat, email, or webhook channel."""

    __tablename__ = "alert_deliveries"
    __table_args__ = (Index("ix_alert_deliveries_created", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    alert_id: Mapped[str | None] = mapped_column(String(36))
    rule_id: Mapped[str | None] = mapped_column(String(36))
    channel: Mapped[str] = mapped_column(String(24), nullable=False)
    target: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="SENT", nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class AuditAnchor(Base):
    """A signed-off chain head that makes later truncation detectable."""

    __tablename__ = "audit_anchors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


# ---------------------------------------------------------------------------
# Deployment and release engineering (DEP-01..DEP-24)
# ---------------------------------------------------------------------------


class DeploymentTarget(Base, TimestampMixin):
    """Declares how one application is deployed to one server."""

    __tablename__ = "deployment_targets"
    __table_args__ = (
        Index("uq_deployment_target_name", "name", unique=True),
        Index("ix_deployment_target_profile", "profile_id"),
        Index("ix_deployment_target_status", "archived", "frozen"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    app_name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("server_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    published_server_id: Mapped[str | None] = mapped_column(String(36))
    environment: Mapped[str] = mapped_column(String(24), default="staging", nullable=False)
    stack: Mapped[str] = mapped_column(String(32), default="custom", nullable=False)
    app_root: Mapped[str] = mapped_column(String(500), default="/var/www/app", nullable=False)
    releases_dir: Mapped[str] = mapped_column(String(500), default="releases", nullable=False)
    shared_dir: Mapped[str] = mapped_column(String(500), default="shared", nullable=False)
    current_symlink: Mapped[str] = mapped_column(String(120), default="current", nullable=False)
    previous_symlink: Mapped[str] = mapped_column(String(120), default="previous", nullable=False)
    shared_paths: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    supervisor: Mapped[str] = mapped_column(String(32), default="systemd", nullable=False)
    service_name: Mapped[str | None] = mapped_column(String(160))
    reload_command: Mapped[str | None] = mapped_column(Text)
    reload_use_sudo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    health_url: Mapped[str | None] = mapped_column(Text)
    health_command: Mapped[str | None] = mapped_column(Text)
    health_release_field: Mapped[str] = mapped_column(
        String(120), default="release_id", nullable=False
    )
    health_timeout_sec: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    health_retries: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    health_interval_sec: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    health_max_latency_ms: Mapped[int] = mapped_column(Integer, default=3000, nullable=False)
    critical_routes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    smoke_checks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    retention_count: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    retention_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    strategy: Mapped[str] = mapped_column(String(24), default="symlink", nullable=False)
    default_channel: Mapped[str] = mapped_column(String(80), default="stable", nullable=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    two_person: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_agent_deploy: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    agent_grants: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    frozen: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    freeze_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    freeze_reason: Mapped[str | None] = mapped_column(Text)
    pinned_release_id: Mapped[str | None] = mapped_column(String(120))
    build_command: Mapped[str | None] = mapped_column(Text)
    build_output_dir: Mapped[str | None] = mapped_column(String(500))
    dependency_command: Mapped[str | None] = mapped_column(Text)
    migration_command: Mapped[str | None] = mapped_column(Text)
    backup_command: Mapped[str | None] = mapped_column(Text)
    quality_gate_command: Mapped[str | None] = mapped_column(Text)
    env_file: Mapped[str] = mapped_column(String(500), default="shared/.env", nullable=False)
    env_keys: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    dependency_files: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    include_patterns: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    exclude_patterns: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    secret_patterns: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    notify_channels: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    current_release_id: Mapped[str | None] = mapped_column(String(120))
    previous_release_id: Mapped[str | None] = mapped_column(String(120))
    last_deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    drift_status: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    drift_details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_drift_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class DeploymentChannel(Base, TimestampMixin):
    """A named release stream such as stable, canary, or a tenant channel."""

    __tablename__ = "deployment_channels"
    __table_args__ = (
        Index("uq_deployment_channel", "target_id", "name", unique=True),
        Index("ix_deployment_channel_release", "release_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    target_id: Mapped[str] = mapped_column(
        ForeignKey("deployment_targets.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    tenant: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    release_id: Mapped[str | None] = mapped_column(String(120))
    pinned_release_id: Mapped[str | None] = mapped_column(String(120))
    app_root: Mapped[str | None] = mapped_column(String(500))
    frozen: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    freeze_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    freeze_reason: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class DeploymentRelease(Base, TimestampMixin):
    """One immutable, hash-addressed artifact."""

    __tablename__ = "deployment_releases"
    __table_args__ = (
        Index("uq_deployment_release_id", "release_id", unique=True),
        Index("ix_deployment_release_target", "target_id", "built_at"),
        Index("ix_deployment_release_app", "app_name", "built_at"),
        Index("ix_deployment_release_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    release_id: Mapped[str] = mapped_column(String(120), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(36))
    app_name: Mapped[str] = mapped_column(String(120), nullable=False)
    channel: Mapped[str] = mapped_column(String(80), default="stable", nullable=False)
    artifact_id: Mapped[str | None] = mapped_column(String(36))
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    artifact_signature: Mapped[str | None] = mapped_column(String(128))
    signature_algorithm: Mapped[str] = mapped_column(
        String(32), default="hmac-sha256", nullable=False
    )
    commit_sha: Mapped[str | None] = mapped_column(String(80))
    branch: Mapped[str | None] = mapped_column(String(160))
    built_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    built_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    runtime: Mapped[str | None] = mapped_column(String(120))
    dependency_fingerprint: Mapped[str | None] = mapped_column(String(64))
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    migrations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    env_keys: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    dependencies: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="BUILT", nullable=False)
    workflow_execution_id: Mapped[str | None] = mapped_column(String(36))
    notes: Mapped[str | None] = mapped_column(Text)
    release_notes: Mapped[str | None] = mapped_column(Text)
    previous_release_id: Mapped[str | None] = mapped_column(String(120))
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_dir: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class DeploymentRun(Base, TimestampMixin):
    """One attempt to put one release on one target."""

    __tablename__ = "deployment_runs"
    __table_args__ = (
        Index("ix_deployment_run_target", "target_id", "created_at"),
        Index("ix_deployment_run_status", "status"),
        Index("ix_deployment_run_correlation", "correlation_id"),
        Index("ix_deployment_run_rollout", "rollout_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    release_id: Mapped[str] = mapped_column(String(120), nullable=False)
    channel_id: Mapped[str | None] = mapped_column(String(36))
    channel: Mapped[str] = mapped_column(String(80), default="stable", nullable=False)
    phase: Mapped[str] = mapped_column(String(32), default="QUEUED", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(32))
    trigger: Mapped[str] = mapped_column(String(32), default="console", nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), default="OPERATOR", nullable=False)
    actor_name: Mapped[str | None] = mapped_column(String(120))
    agent_id: Mapped[str | None] = mapped_column(String(36))
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy: Mapped[str] = mapped_column(String(24), default="symlink", nullable=False)
    canary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(36))
    rollout_id: Mapped[str | None] = mapped_column(String(36))
    parent_run_id: Mapped[str | None] = mapped_column(String(36))
    rollback_of: Mapped[str | None] = mapped_column(String(36))
    rollback_release_id: Mapped[str | None] = mapped_column(String(120))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    health: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    diff: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    migration_plan: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    preflight: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    parity: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cancellable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class DeploymentStep(Base):
    """Per-phase status, duration, output, and failure reason."""

    __tablename__ = "deployment_steps"
    __table_args__ = (Index("ix_deployment_step_run", "run_id", "order_index"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("deployment_runs.id", ondelete="CASCADE"), nullable=False
    )
    phase: Mapped[str] = mapped_column(String(48), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class DeploymentLock(Base):
    """Exclusive mutation lock per target, independent of lease TTL."""

    __tablename__ = "deployment_locks"
    __table_args__ = (
        Index(
            "uq_active_deployment_lock",
            "target_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE'"),
        ),
        Index("ix_deployment_lock_status", "status", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(36))
    owner: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    released_by: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text)


class DeploymentApproval(Base, TimestampMixin):
    """A pending or resolved deployment approval decision."""

    __tablename__ = "deployment_approvals"
    __table_args__ = (
        Index("ix_deployment_approval_status", "status", "created_at"),
        Index("ix_deployment_approval_target", "target_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    release_id: Mapped[str] = mapped_column(String(120), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(36))
    channel: Mapped[str] = mapped_column(String(80), default="stable", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    requested_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), default="OPERATOR", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    required_approvals: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    approvals: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    diff: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    health_plan: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)


class DeploymentSchedule(Base, TimestampMixin):
    """Off-peak or recurring deployment calendar entry."""

    __tablename__ = "deployment_schedules"
    __table_args__ = (
        Index("ix_deployment_schedule_due", "enabled", "next_run_at"),
        Index("ix_deployment_schedule_target", "target_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    channel: Mapped[str] = mapped_column(String(80), default="stable", nullable=False)
    kind: Mapped[str] = mapped_column(String(24), default="daily", nullable=False)
    cron: Mapped[str | None] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64), default="local", nullable=False)
    days: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    window_start: Mapped[str | None] = mapped_column(String(8))
    window_end: Mapped[str | None] = mapped_column(String(8))
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    release_mode: Mapped[str] = mapped_column(String(24), default="latest", nullable=False)
    release_id: Mapped[str | None] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_id: Mapped[str | None] = mapped_column(String(36))
    created_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class DeploymentRollout(Base, TimestampMixin):
    """A canary-first or parallel fleet deployment of one release."""

    __tablename__ = "deployment_rollouts"
    __table_args__ = (Index("ix_deployment_rollout_status", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    release_id: Mapped[str] = mapped_column(String(120), nullable=False)
    target_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    strategy: Mapped[str] = mapped_column(String(24), default="canary", nullable=False)
    max_parallel: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    halt_on_failure: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    canary_target_id: Mapped[str | None] = mapped_column(String(36))
    channel: Mapped[str] = mapped_column(String(80), default="stable", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    child_run_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class DeploymentWebhook(Base, TimestampMixin):
    """A signed inbound deployment trigger."""

    __tablename__ = "deployment_webhooks"
    __table_args__ = (Index("uq_deployment_webhook_name", "name", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    channel: Mapped[str] = mapped_column(String(80), default="stable", nullable=False)
    secret_enc: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_id: Mapped[str | None] = mapped_column(String(36))
    created_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)


# ---------------------------------------------------------------------------
# Data & persistence (DAT-01..DAT-12)
# ---------------------------------------------------------------------------


class SchemaMigration(Base):
    """One applied schema migration, including its rollback guidance."""

    __tablename__ = "schema_migrations"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rollback_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    applied_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class DomainEvent(Base):
    """Transactional outbox entry for reliable integration delivery."""

    __tablename__ = "domain_events"
    __table_args__ = (
        Index("ix_domain_events_status", "status", "available_at"),
        Index("ix_domain_events_type", "event_type", "created_at"),
        Index("ix_domain_events_aggregate", "aggregate_type", "aggregate_id"),
        Index("uq_domain_event_idempotency", "idempotency_key", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    aggregate_type: Mapped[str | None] = mapped_column(String(80))
    aggregate_id: Mapped[str | None] = mapped_column(String(80))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(160))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class EventSubscription(Base, TimestampMixin):
    """An outbound webhook consumer for the event store."""

    __tablename__ = "event_subscriptions"
    __table_args__ = (Index("uq_event_subscription_name", "name", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    event_types: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    secret_enc: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(24))
    last_error: Mapped[str | None] = mapped_column(Text)


class DataBackup(Base, TimestampMixin):
    """A backup file plus the result of its restore verification."""

    __tablename__ = "data_backups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), default="manual", nullable=False)
    dialect: Mapped[str] = mapped_column(String(24), default="sqlite", nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)


class WalArchive(Base):
    """A SQLite WAL frame snapshot used for point-in-time recovery."""

    __tablename__ = "wal_archives"
    __table_args__ = (Index("ix_wal_archives_base", "base_id", "sequence"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    base_id: Mapped[str | None] = mapped_column(String(36))
    sequence: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    base_filename: Mapped[str | None] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    checkpoint_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class RetentionPolicy(Base, TimestampMixin):
    """Per-table hot-data retention policy."""

    __tablename__ = "retention_policies"

    table_name: Mapped[str] = mapped_column(String(80), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    retention_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    max_rows: Mapped[int | None] = mapped_column(Integer)
    archive_before_delete: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_deleted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_archived: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class RetentionRun(Base):
    """The immutable result of one retention pass."""

    __tablename__ = "retention_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    table_name: Mapped[str] = mapped_column(String(80), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), default="apply", nullable=False)
    deleted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    archived: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="SUCCEEDED", nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ArchiveBundle(Base, TimestampMixin):
    """A cold archive of rows removed from a hot operational table."""

    __tablename__ = "archive_bundles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    table_name: Mapped[str] = mapped_column(String(80), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(16), default="jsonl.gz", nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    cutoff: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), default="SEALED", nullable=False)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)


class EncryptionKeyRecord(Base, TimestampMixin):
    """Fingerprint metadata for one Fernet key in the key ring."""

    __tablename__ = "encryption_keys"
    __table_args__ = (Index("uq_encryption_key_fingerprint", "fingerprint", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    fingerprint: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KeyRotationJob(Base, TimestampMixin):
    """A resumable re-encryption job across every encrypted column."""

    __tablename__ = "key_rotation_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    from_fingerprint: Mapped[str | None] = mapped_column(String(24))
    to_fingerprint: Mapped[str | None] = mapped_column(String(24))
    fields_scanned: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    values_reencrypted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    actor: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)


class WorkspaceRecord(Base, TimestampMixin):
    """A named data directory that can be activated on restart."""

    __tablename__ = "workspace_records"
    __table_args__ = (Index("uq_workspace_slug", "slug", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class AgentMemory(Base, TimestampMixin):
    """Per-agent, per-server scratchpad for continuity across sessions."""

    __tablename__ = "agent_memory"
    __table_args__ = (
        Index(
            "uq_agent_memory_scope",
            "agent_id",
            "published_server_id",
            "namespace",
            "key",
            unique=True,
        ),
        Index("ix_agent_memory_server", "published_server_id", "updated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agent_id: Mapped[str | None] = mapped_column(String(36))
    published_server_id: Mapped[str | None] = mapped_column(String(36))
    namespace: Mapped[str] = mapped_column(String(80), default="default", nullable=False)
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(120), default="agent", nullable=False)


class ApprovalVote(Base):
    """One operator vote on a quorum approval request."""

    __tablename__ = "approval_votes"
    __table_args__ = (
        Index("uq_approval_vote_actor", "approval_id", "voter", unique=True),
        Index("ix_approval_votes_approval", "approval_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    approval_id: Mapped[str] = mapped_column(String(36), nullable=False)
    voter: Mapped[str] = mapped_column(String(120), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), default="APPROVE", nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class CollaborationComment(Base, TimestampMixin):
    """A comment attached to a run, release, incident, or other evidence."""

    __tablename__ = "collaboration_comments"
    __table_args__ = (
        Index("ix_collab_comment_entity", "entity_type", "entity_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(160), nullable=False)
    author_type: Mapped[str] = mapped_column(String(16), default="OPERATOR", nullable=False)
    author_name: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class HandoffNote(Base, TimestampMixin):
    """A shift handoff scoped to a server, run, release, or the whole plane."""

    __tablename__ = "handoff_notes"
    __table_args__ = (Index("ix_handoff_scope", "scope_type", "scope_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    from_actor: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    to_actor: Mapped[str | None] = mapped_column(String(120))
    scope_type: Mapped[str] = mapped_column(String(24), default="plane", nullable=False)
    scope_id: Mapped[str | None] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ShareLink(Base, TimestampMixin):
    """A scoped, expiring read-only link to a session or run."""

    __tablename__ = "share_links"
    __table_args__ = (
        Index("uq_share_token", "token_hash", unique=True),
        Index("ix_share_scope", "scope_type", "scope_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(24), nullable=False)
    scope_id: Mapped[str] = mapped_column(String(160), nullable=False)
    permissions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    uses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)


class OnCallSchedule(Base, TimestampMixin):
    """A rotation of operators with an escalation policy."""

    __tablename__ = "on_call_schedules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    timezone: Mapped[str] = mapped_column(String(60), default="UTC", nullable=False)
    members: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    rotation_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    escalation: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class IncidentChannel(Base, TimestampMixin):
    """A durable thread linked to an incident, run, or deployment."""

    __tablename__ = "incident_channels"
    __table_args__ = (Index("ix_incident_channel_link", "linked_type", "linked_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", nullable=False)
    linked_type: Mapped[str | None] = mapped_column(String(24))
    linked_id: Mapped[str | None] = mapped_column(String(160))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[str | None] = mapped_column(Text)


class TeamWorkspace(Base, TimestampMixin):
    """A team-scoped workspace grant over a ServerMind data workspace."""

    __tablename__ = "team_workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    workspace_id: Mapped[str | None] = mapped_column(String(36))
    members: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    permissions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AuditReview(Base, TimestampMixin):
    """A periodic audit review with operator sign-off."""

    __tablename__ = "audit_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), default="OPEN", nullable=False)
    reviewer: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    entry_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    signed_off_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PostmortemTemplate(Base, TimestampMixin):
    """A reusable postmortem section template."""

    __tablename__ = "postmortem_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)


class Postmortem(Base, TimestampMixin):
    """A postmortem linked to an audit correlation and timeline."""

    __tablename__ = "postmortems"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    template_id: Mapped[str | None] = mapped_column(String(36))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), default="DRAFT", nullable=False)
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    signed_off_by: Mapped[str | None] = mapped_column(String(120))
    signed_off_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BackgroundJob(Base):
    """A durable unit of background work for the worker pool."""

    __tablename__ = "background_jobs"
    __table_args__ = (
        Index("ix_background_jobs_status", "status", "priority", "created_at"),
        Index("ix_background_jobs_kind", "kind", "created_at"),
        Index("uq_background_job_idempotency", "idempotency_key", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    worker: Mapped[str | None] = mapped_column(String(80))
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MetricRollup(Base):
    """A monthly aggregate used for partitioned reporting and retention."""

    __tablename__ = "metric_rollups"
    __table_args__ = (
        Index("uq_metric_rollup", "bucket", "name", unique=True),
        Index("ix_metric_rollup_name", "name", "bucket"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    bucket: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class AIDecision(Base):
    """Grounded explanation trace for one automated suggestion or action."""

    __tablename__ = "ai_decisions"
    __table_args__ = (
        Index("ix_ai_decisions_kind", "kind", "created_at"),
        Index("ix_ai_decisions_status", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), default="OPERATOR", nullable=False)
    actor_name: Mapped[str | None] = mapped_column(String(120))
    autonomy_level: Mapped[str] = mapped_column(String(24), default="suggest", nullable=False)
    input: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    output: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="SUGGESTED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class IntegrationDelivery(Base):
    """One test, send, or action attempt for an integration provider."""

    __tablename__ = "integration_deliveries"
    __table_args__ = (
        Index("ix_integration_deliveries_id", "integration_id", "created_at"),
        Index("ix_integration_deliveries_status", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    integration_id: Mapped[str] = mapped_column(String(80), nullable=False)
    action: Mapped[str] = mapped_column(String(40), default="send", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="SENT", nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class WebhookDelivery(Base):
    """One outbound webhook attempt, including the dead-letter trail."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        Index("ix_webhook_deliveries_event", "event_id", "created_at"),
        Index("ix_webhook_deliveries_subscription", "subscription_id", "created_at"),
        Index("ix_webhook_deliveries_status", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    subscription_id: Mapped[str | None] = mapped_column(String(36))
    subscription_name: Mapped[str | None] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class DataTransfer(Base, TimestampMixin):
    """A workspace export or import artifact."""

    __tablename__ = "data_transfers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    workspace_id: Mapped[str | None] = mapped_column(String(36))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(16), default="json.gz", nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="COMPLETED", nullable=False)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)


__all__ = [
    "AIDecision",
    "AccessRequest",
    "AddressRecord",
    "Agent",
    "AgentContext",
    "AgentMemory",
    "AlertDelivery",
    "AppSetting",
    "ApprovalRequest",
    "ApprovalVote",
    "ArchiveBundle",
    "AuditAnchor",
    "AuditEvent",
    "AuditReview",
    "BackgroundJob",
    "Base",
    "CollaborationComment",
    "CommandRecord",
    "DataBackup",
    "DataTransfer",
    "DecommissionJob",
    "DeploymentApproval",
    "DeploymentChannel",
    "DeploymentLock",
    "DeploymentRelease",
    "DeploymentRollout",
    "DeploymentRun",
    "DeploymentSchedule",
    "DeploymentStep",
    "DeploymentTarget",
    "DeploymentWebhook",
    "DesiredState",
    "DiscoveryJob",
    "DomainEvent",
    "EncryptionKeyRecord",
    "EventSubscription",
    "FleetImport",
    "HandoffNote",
    "HostKeyRecord",
    "IdempotencyRecord",
    "IncidentChannel",
    "IntegrationDelivery",
    "InventorySnapshot",
    "KeyRotationJob",
    "Lease",
    "LeaseBundle",
    "LeaseQueue",
    "LeaseReservation",
    "MetricAlert",
    "MetricAlertRule",
    "MetricRollup",
    "OnCallSchedule",
    "Postmortem",
    "PostmortemTemplate",
    "PublishedServer",
    "RetentionPolicy",
    "RetentionRun",
    "SavedSearch",
    "SchemaMigration",
    "ServerBlueprint",
    "ServerGroup",
    "ServerMetric",
    "ServerPool",
    "ServerProfile",
    "ServerRunbook",
    "ServiceObjective",
    "SessionRecording",
    "ShareLink",
    "SshCertificate",
    "TeamWorkspace",
    "TopologyEdge",
    "TraceSpan",
    "TunnelRecord",
    "UploadArtifact",
    "WalArchive",
    "WebhookDelivery",
    "Workflow",
    "WorkflowExecution",
    "WorkflowHttpAuth",
    "WorkflowNodeApproval",
    "WorkflowSecret",
    "WorkflowSnippet",
    "WorkflowTrigger",
    "WorkflowVersion",
    "WorkspaceRecord",
    "new_id",
    "utcnow",
]
