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
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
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

    executions: Mapped[list[WorkflowExecution]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )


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

    workflow: Mapped[Workflow] = relationship(back_populates="executions")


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



__all__ = [
    "AccessRequest",
    "Agent",
    "AgentContext",
    "AppSetting",
    "ApprovalRequest",
    "AuditEvent",
    "Base",
    "CommandRecord",
    "IdempotencyRecord",
    "Lease",
    "LeaseBundle",
    "LeaseQueue",
    "LeaseReservation",
    "PublishedServer",
    "ServerMetric",
    "ServerPool",
    "ServerProfile",
    "TunnelRecord",
    "UploadArtifact",
    "Workflow",
    "WorkflowExecution",
    "new_id",
    "utcnow",
]
