export type ConnectionState =
  | "DISCONNECTED"
  | "CONNECTING"
  | "CONNECTED"
  | "RECONNECTING"
  | "FAULT";

export type PublishedStatus =
  | "OFFLINE"
  | "CONNECTING"
  | "AVAILABLE"
  | "LEASED"
  | "RECONNECTING"
  | "FAULT";

export type LeaseStatus =
  | "ACTIVE"
  | "RELEASED"
  | "EXPIRED"
  | "REVOKED"
  | "PREEMPTED";

export type LeaseMode = "EXCLUSIVE" | "SHARED_READ";

export type LeaseCapability =
  | "commands"
  | "files"
  | "deploy"
  | "terminal"
  | "observe";

export type WorkflowStatus =
  | "PENDING"
  | "RUNNING"
  | "SUCCEEDED"
  | "FAILED"
  | "CANCELLED";

export interface SessionBootstrap {
  status: string;
  token: string;
  port: number;
  host: string;
  url: string;
  ws_url: string;
  mcp_url: string;
  version: string;
  theme: "light";
}

export interface ServerProfile {
  id: string;
  display_name: string;
  hostname: string;
  port: number;
  username: string;
  auth_method: "ppk" | "password" | "certificate";
  ppk_file_path: string | null;
  has_password: boolean;
  has_sudo_password: boolean;
  has_passphrase: boolean;
  keepalive_transport_interval: number;
  keepalive_app_interval: number;
  connection_timeout: number;
  max_reconnect_attempts: number | null;
  reconnect_base_delay: number;
  notes: string | null;
  color: string;
  tags: string[];
  server_class: string;
  environment: string;
  bastion_profile_id: string | null;
  credential_expires_at: string | null;
  credential_rotated_at: string | null;
  certificate_path: string | null;
  certificate_expires_at: string | null;
  agent_forwarding: "disabled" | "enabled" | string;
  maintenance_mode: boolean;
  maintenance_until: string | null;
  maintenance_note: string | null;
  blueprint_id: string | null;
  decommissioned_at: string | null;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface ProfileInput {
  display_name: string;
  hostname: string;
  port: number;
  username: string;
  auth_method: "ppk" | "password" | "certificate";
  ppk_file_path?: string | null;
  password?: string | null;
  sudo_password?: string | null;
  passphrase?: string | null;
  keepalive_transport_interval: number;
  keepalive_app_interval: number;
  connection_timeout: number;
  max_reconnect_attempts: number | null;
  reconnect_base_delay: number;
  notes?: string | null;
  color?: string;
  tags?: string[];
  server_class?: string;
  environment?: string;
  bastion_profile_id?: string | null;
  credential_expires_at?: string | null;
  credential_rotated_at?: string | null;
  certificate_path?: string | null;
  certificate_expires_at?: string | null;
  agent_forwarding?: string;
  maintenance_mode?: boolean;
  maintenance_until?: string | null;
  maintenance_note?: string | null;
  blueprint_id?: string | null;
}

export interface PublishedServer {
  id: string;
  profile_id: string;
  alias: string;
  description: string | null;
  status: PublishedStatus;
  connection_id: string;
  auto_start: boolean;
  last_error: string | null;
  last_connected_at: string | null;
  created_at: string;
  updated_at: string;
  profile: {
    display_name: string;
    hostname: string;
    port: number;
    username: string;
    color: string;
    server_class: string | null;
    environment?: string | null;
    tags: string[];
    bastion_profile_id?: string | null;
    credential_expires_at?: string | null;
    certificate_expires_at?: string | null;
    agent_forwarding?: string | null;
  };
  maintenance?: boolean;
  maintenance_until?: string | null;
  maintenance_note?: string | null;
  active_lease: {
    id: string;
    agent_id: string;
    agent_name: string | null;
    expires_at: string;
    ttl_seconds: number;
    mode?: LeaseMode;
    priority?: number;
    capabilities?: string[];
    intent?: Record<string, unknown>;
    is_break_glass?: boolean;
    preemptible?: boolean;
  } | null;
  shared_leases: {
    id: string;
    agent_id: string;
    agent_name: string | null;
    expires_at: string;
  }[];
  queue_length: number;
  metrics: {
    cpu_percent: number;
    mem_percent: number;
    disk_percent: number;
    load_1: number;
    ts: string;
  } | null;
}

export interface Connection {
  id: string;
  profile_id: string;
  display_name: string;
  hostname: string;
  port: number;
  username: string;
  kind: "published" | "workflow" | "terminal" | "operator";
  state: ConnectionState;
  connected_at: string | null;
  last_keepalive_at: string | null;
  last_command_at: string | null;
  commands_executed: number;
  reconnect_attempts: number;
  error: string | null;
  created_at: string;
}

export interface Agent {
  id: string;
  name: string;
  description: string | null;
  key_prefix: string;
  status: "ACTIVE" | "REVOKED";
  scopes: string[];
  profile: AgentProfile;
  approval_mode: "review" | "auto";
  instructions: string;
  rate_limit_per_minute: number | null;
  max_concurrent_calls: number;
  max_output_bytes: number | null;
  tool_allowlist: string[];
  argument_policies: Record<string, unknown>;
  team: string;
  max_active_leases: number | null;
  max_queued_leases: number | null;
  last_seen_at: string | null;
  last_used_ip: string | null;
  expires_at: string | null;
  request_count: number;
  created_at: string;
  updated_at: string;
  active_lease?: {
    id: string;
    published_server_id: string;
    expires_at: string;
  } | null;
  api_key?: string;
}

export type AgentProfile =
  | "observer"
  | "operator"
  | "deployer"
  | "incident_responder"
  | "custom";

export interface AgentProfileInfo {
  label: string;
  description: string;
  scopes: string[];
}

export interface AgentMeta {
  scopes: Record<string, string>;
  profiles: Record<AgentProfile, AgentProfileInfo>;
  approval_modes: string[];
  lease_capabilities: Record<LeaseCapability, string>;
  lease_modes: LeaseMode[];
  catalog: {
    catalog_version: string;
    tools: {
      name: string;
      summary: string;
      version: string;
      scopes: string[];
      category: string;
      mutating: boolean;
      supports_dry_run: boolean;
      deprecated: boolean;
    }[];
  };
}

export interface Approval {
  id: string;
  agent_id: string;
  action: string;
  summary: string;
  payload: Record<string, unknown>;
  status: "PENDING" | "APPROVED" | "AUTO_APPROVED" | "REJECTED" | "EXPIRED" | "USED";
  risk_level: "low" | "medium" | "high" | "critical";
  risk_score: number;
  required_approvals: number;
  expires_at: string;
  created_at: string;
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_note: string | null;
  used_at: string | null;
}

export interface Lease {
  id: string;
  status: LeaseStatus;
  mode: LeaseMode;
  priority: number;
  preemptible: boolean;
  capabilities: LeaseCapability[];
  intent: {
    task?: string;
    ticket?: string;
    expected_duration_sec?: number;
    requester?: string;
    tags?: string[];
  };
  bundle_id: string | null;
  reservation_id: string | null;
  pool_id: string | null;
  is_break_glass: boolean;
  justification: string | null;
  preempted_by: string | null;
  checkpoint: Record<string, unknown>;
  published_server_id: string;
  server_alias: string | null;
  server_status: string | null;
  server_class: string | null;
  server_display_name: string | null;
  hostname: string | null;
  username: string | null;
  agent_id: string;
  agent_name: string | null;
  ttl_seconds: number;
  grace_seconds: number;
  issued_at: string;
  expires_at: string;
  deadline: string;
  heartbeat_at: string;
  last_renewed_at: string;
  released_at: string | null;
  release_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface QueueEntry {
  id: string;
  status: "WAITING" | "GRANTED" | "CANCELLED" | "EXPIRED";
  agent_id: string;
  agent_name: string | null;
  published_server_id: string | null;
  server_alias: string | null;
  pool_id: string | null;
  pool_name: string | null;
  priority: number;
  mode: LeaseMode;
  requested_ttl_seconds: number | null;
  requested_capabilities: string[];
  intent: Record<string, unknown>;
  preemptible: boolean;
  is_break_glass: boolean;
  justification: string | null;
  created_at: string;
  expires_at: string;
  granted_at: string | null;
  granted_lease_id: string | null;
  meta: Record<string, unknown>;
  position?: number;
  estimated_wait_sec?: number | null;
}

export interface Reservation {
  id: string;
  status:
    | "SCHEDULED"
    | "ACTIVE"
    | "WAITING"
    | "COMPLETED"
    | "CANCELLED"
    | "EXPIRED";
  published_server_id: string;
  server_alias: string | null;
  agent_id: string;
  agent_name: string | null;
  priority: number;
  mode: LeaseMode;
  capabilities: string[];
  intent: Record<string, unknown>;
  justification: string | null;
  starts_at: string;
  ends_at: string;
  activated_at: string | null;
  cancelled_at: string | null;
  lease_id: string | null;
  created_at: string;
}

export interface ServerPoolMember {
  published_server_id: string;
  alias: string;
  status: string;
  active: boolean;
  server_class: string | null;
  tags: string[];
}

export interface ServerPool {
  id: string;
  name: string;
  description: string | null;
  enabled: boolean;
  max_slots: number | null;
  member_ids: string[];
  members: ServerPoolMember[];
  active_slots: number;
  created_at: string;
  updated_at: string;
}

export interface LeaseAnalytics {
  window_days: number;
  generated_at: string;
  summary: {
    leases: number;
    active_now: number;
    waiting_now: number;
    reservations: number;
    avg_hold_sec: number;
    avg_wait_sec: number;
    longest_wait_sec: number;
    preemptions: number;
    break_glass_leases: number;
    shared_read_leases: number;
    utilization_percent: number;
  };
  status_counts: Record<string, number>;
  heatmap: { day: number; hour: number; minutes: number; leases: number }[];
  daily: { day: string; joined: number; granted: number; leases?: number }[];
  utilization: {
    published_server_id: string;
    alias: string;
    utilization_percent: number;
    leased_minutes: number;
  }[];
  contention: {
    published_server_id: string;
    alias: string;
    queue_joins: number;
    active: boolean;
  }[];
  top_agents: { agent_id: string; agent_name: string; leases: number }[];
}

export interface SafeWindow {
  name: string;
  days: string[];
  start: string;
  end: string;
  timezone: string;
  servers: string[];
  classes: string[];
}

export interface TtlClassRule {
  min: number;
  default: number;
  max: number;
}

export interface QuotaRule {
  active: number;
  queued: number;
}

export interface AccessRequest {
  id: string;
  status: "PENDING" | "APPROVED" | "REJECTED";
  agent_id: string;
  agent_name: string | null;
  profile_id: string;
  profile_name: string | null;
  hostname: string | null;
  username: string | null;
  reason: string;
  requested_ttl: number;
  created_at: string;
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_note: string | null;
  published_server_id: string | null;
}

export interface LogEntry {
  id: string;
  seq?: number | null;
  timestamp: string;
  category: string;
  level: "DEBUG" | "INFO" | "WARNING" | "ERROR" | "CRITICAL";
  actor_type: "OPERATOR" | "AGENT" | "SYSTEM";
  actor_id: string | null;
  actor_name: string | null;
  action: string;
  message: string;
  profile_id: string | null;
  published_server_id: string | null;
  connection_id: string | null;
  lease_id: string | null;
  agent_id: string | null;
  correlation_id: string | null;
  payload: Record<string, unknown> | null;
  prev_hash?: string | null;
  entry_hash?: string | null;
}

export interface LogQueryResult {
  items: LogEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface EnvironmentGuard {
  require_approval: boolean;
  allowed_profiles: string[];
  blocked_actions: string[];
}

export interface FleetHealthFactor {
  key: string;
  label: string;
  penalty: number;
  tone: string;
  detail: string;
}

export interface FleetHealthServer {
  id: string;
  display_name: string;
  hostname: string;
  username: string;
  environment: string;
  server_class: string;
  tags: string[];
  score: number;
  grade: string;
  status: "healthy" | "watch" | "degraded" | "critical";
  badges: { key: string; label: string; tone: string }[];
  factors: FleetHealthFactor[];
  maintenance: boolean;
  active_leases: number;
  published: { id: string; alias: string; status: string; last_error: string | null } | null;
  credential: { status: string; days_left: number | null; detail: string };
  certificate: { status: string; days_left: number | null; detail: string };
  host_key: { status: string; fingerprint: string | null };
  drift: { status: string; checked_at: string | null };
  address: { changed: boolean; addresses: string[] };
  checked_at: string;
}

export interface FleetHealth {
  average_score: number;
  counts: Record<string, number>;
  servers: FleetHealthServer[];
  generated_at: string;
}

export interface FleetOverview {
  average_score: number;
  health: Record<string, number>;
  servers: number;
  environments: Record<string, number>;
  maintenance: { id: string; display_name: string; maintenance_until?: string | null }[];
  open_alerts: number;
  address_changes: number;
  host_key_changes: number;
  drift: number;
  pending_discovery: number;
  active_decommissions: number;
  active_certificates: number;
  open_recordings: number;
  expiring_credentials: {
    id: string;
    display_name: string;
    status: string;
    days_left: number | null;
    detail: string;
    expires_at: string;
  }[];
  generated_at: string;
}

export interface ServerGroup {
  id: string;
  name: string;
  description: string | null;
  color: string;
  tags: string[];
  member_ids: string[];
  members: {
    id: string;
    display_name: string;
    hostname: string;
    environment: string;
    tags: string[];
  }[];
  member_count: number;
  created_at: string;
  updated_at: string;
}

export interface ServerRunbook {
  id: string;
  profile_id: string;
  title: string;
  kind: string;
  content: string;
  tags: string[];
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface BlueprintStep {
  index: number;
  kind: string;
  description: string;
  command: string | null;
  risky: boolean;
  status?: string;
  exit_code?: number | null;
  stdout?: string;
  stderr?: string;
  error?: string;
}

export interface ServerBlueprint {
  id: string;
  name: string;
  description: string | null;
  spec: Record<string, unknown>;
  version: number;
  last_applied_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FleetImportEntry {
  display_name: string;
  hostname: string;
  port: number;
  username: string;
  auth_method: string;
  ppk_file_path?: string | null;
  environment: string;
  tags: string[];
  server_class: string;
  bastion_alias?: string | null;
  group?: string | null;
  duplicate?: boolean;
  name_conflict?: boolean;
  valid?: boolean;
}

export interface FleetImport {
  id: string;
  source: "ssh_config" | "ansible" | "csv" | string;
  filename: string | null;
  status: string;
  entries: FleetImportEntry[];
  summary: {
    total?: number;
    valid?: number;
    duplicates?: number;
    invalid?: number;
    groups?: string[];
    created?: number;
    skipped?: number;
    errors?: number;
  };
  created_at: string;
  committed_at: string | null;
}

export interface DiscoveryJob {
  id: string;
  cidr: string;
  ports: number[];
  status: "PENDING_APPROVAL" | "APPROVED" | "RUNNING" | "COMPLETED" | "FAILED" | string;
  found: { hostname: string; address: string; reverse_dns: string | null; ports: number[] }[];
  error: string | null;
  meta: Record<string, unknown>;
  approved_at: string | null;
  approved_by: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface TopologyEdge {
  id: string;
  source_profile_id: string;
  target_profile_id: string;
  kind: string;
  label: string | null;
  meta: Record<string, unknown>;
}

export interface FleetTopology {
  nodes: {
    id: string;
    display_name: string;
    hostname: string;
    environment: string;
    server_class: string;
    tags: string[];
    maintenance: boolean;
    published: boolean;
  }[];
  edges: TopologyEdge[];
  groups: { id: string; name: string; member_ids: string[] }[];
  generated_at: string;
}

export interface InventorySnapshot {
  id: string;
  profile_id: string;
  kind: "packages" | "services" | string;
  items: { name: string; version?: string; active?: string; enabled?: string }[];
  count: number;
  source: string;
  captured_at: string;
}

export interface LatestInventory {
  profile_id: string;
  packages: InventorySnapshot | null;
  services: InventorySnapshot | null;
}

export interface DesiredState {
  profile_id: string;
  spec: Record<string, unknown>;
  status: string;
  drift: { kind: string; name: string; issue: string; expected?: string | null; actual?: string | null }[];
  last_checked_at: string | null;
  updated_at: string;
}

export interface DriftResult {
  profile_id: string;
  status: string;
  drift: DesiredState["drift"];
  checked_at: string;
}

export interface MetricAlertRule {
  id: string;
  name: string;
  metric: string;
  operator: string;
  threshold: number;
  severity: string;
  scope: Record<string, unknown>;
  sustained_samples: number;
  cooldown_sec: number;
  enabled: boolean;
  channels: { kind: string; target: string; enabled: boolean }[];
  last_fired_at: string | null;
  created_at: string;
}

export interface MetricAlert {
  id: string;
  rule_id: string | null;
  published_server_id: string | null;
  profile_id: string | null;
  metric: string;
  value: number;
  threshold: number;
  severity: string;
  message: string;
  created_at: string;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
}

export interface SshCertificate {
  id: string;
  profile_id: string | null;
  name: string;
  key_id: string;
  principals: string[];
  certificate_path: string | null;
  public_key_path: string | null;
  serial: number | null;
  valid_after: string | null;
  valid_before: string | null;
  days_left: number | null;
  status: string;
  issued_by: string;
  revoked_at: string | null;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface SessionRecording {
  id: string;
  connection_id: string | null;
  profile_id: string | null;
  published_server_id: string | null;
  lease_id: string | null;
  actor_type: string;
  actor_name: string | null;
  agent_id: string | null;
  jump_path: string[];
  status: string;
  entry_count: number;
  byte_count: number;
  started_at: string;
  ended_at: string | null;
  entries?: {
    at: string;
    command: string;
    status: string | null;
    exit_code: number | null;
    duration_ms: number | null;
    stdout: string;
    stderr: string;
    truncated: boolean;
  }[];
}

export interface DecommissionJob {
  id: string;
  profile_id: string;
  profile_name: string | null;
  status: string;
  reason: string | null;
  requested_by: string;
  steps: { stage: string; at: string; detail: string }[];
  archive_path: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface HostKeyRecord {
  id: string;
  hostname: string;
  port: number;
  key_type: string | null;
  fingerprint: string | null;
  previous_fingerprint: string | null;
  status: string;
  first_seen: string | null;
  last_seen: string | null;
  changed_at: string | null;
  approved_at: string | null;
  approved_by: string | null;
  meta: Record<string, unknown>;
}

export interface AddressChange {
  profile_id: string;
  profile_name: string | null;
  hostname: string | null;
  addresses: string[];
  previous_addresses: string[];
  changed: boolean;
  last_checked_at: string | null;
  last_changed_at: string | null;
  acknowledged_at: string | null;
  note: string | null;
}

export interface PreflightCheck {
  id: string;
  label: string;
  status: "ok" | "warn" | "failed";
  detail: string;
}

export interface PreflightResult {
  profile_id: string;
  checks: PreflightCheck[];
  summary: { ok: number; warnings: number; failed: number };
  jump_path: string[];
  generated_at: string;
}

export interface AppSettings {
  default_command_timeout_sec: number;
  max_output_bytes: number;
  log_buffer_size: number;
  log_retention_days: number;
  audit_to_file: boolean;
  lease_default_ttl_sec: number;
  lease_min_ttl_sec: number;
  lease_max_ttl_sec: number;
  lease_grace_sec: number;
  lease_dead_agent_sec: number;
  lease_queue_enabled: boolean;
  lease_queue_default_priority: number;
  lease_queue_wait_ttl_sec: number;
  lease_queue_estimate_sec: number;
  lease_fair_share_enabled: boolean;
  lease_fair_share_window_sec: number;
  lease_preemption_enabled: boolean;
  lease_reservation_lead_sec: number;
  lease_max_reservation_days: number;
  lease_shared_read_max_ttl_sec: number;
  lease_break_glass_max_ttl_sec: number;
  lease_break_glass_requires_approval: boolean;
  lease_break_glass_ignores_quota: boolean;
  lease_ttl_classes: Record<string, TtlClassRule>;
  lease_quota_default_active: number;
  lease_quota_default_queued: number;
  lease_quota_profiles: Record<string, QuotaRule>;
  lease_quota_teams: Record<string, QuotaRule>;
  lease_safe_windows: SafeWindow[];
  lease_blackout_windows: SafeWindow[];
  lease_analytics_window_days: number;
  agent_rate_limit_per_minute: number;
  metrics_retention_days: number;
  workflow_retention_days: number;
  artifact_retention_days: number;
  allow_agent_local_upload: boolean;
  agent_upload_roots: string[];
  auto_start_published_servers: boolean;
  theme: "light";
  mcp_enabled: boolean;
  keepalive_transport_sec: number;
  keepalive_app_sec: number;
  max_parallel_workflows: number;
  max_parallel_workflows_per_workflow: number;
  approval_risk_threshold: number;
  approval_ttl_sec: number;
  agent_concurrency_default: number;
  agent_output_default_bytes: number;
  agent_max_tunnels_per_agent: number;
  agent_tunnel_allowed_ports: number[];
  agent_command_deny_patterns: string[];
  service_allowlist: string[];
  service_use_sudo: boolean;
  mcp_idempotency_ttl_sec: number;
  file_read_max_bytes: number;
  fleet_enabled: boolean;
  fleet_default_environment: string;
  fleet_import_max_rows: number;
  fleet_discovery_max_hosts: number;
  fleet_discovery_timeout_ms: number;
  fleet_discovery_ports: number[];
  fleet_discovery_private_only: boolean;
  fleet_preflight_timeout_sec: number;
  fleet_credential_warn_days: number;
  fleet_certificate_warn_days: number;
  fleet_certificate_default_ttl_sec: number;
  fleet_ssh_ca_key_path: string;
  fleet_session_recording: boolean;
  fleet_session_recording_max_entries: number;
  fleet_agent_forwarding_allowed: boolean;
  fleet_blueprint_apply_requires_approval: boolean;
  fleet_metrics_enabled: boolean;
  fleet_metrics_interval_sec: number;
  fleet_address_check_interval_sec: number;
  fleet_alerts_enabled: boolean;
  fleet_runbook_max_chars: number;
  fleet_environment_guards: Record<string, EnvironmentGuard>;
  workflow_max_parallel_nodes: number;
  workflow_max_duration_sec: number;
  workflow_concurrency_default: number;
  workflow_smtp_host: string;
  workflow_smtp_port: number;
  workflow_smtp_user: string;
  workflow_smtp_password_secret: string;
  workflow_smtp_from: string;
  workflow_smtp_tls: boolean;
  observability_enabled: boolean;
  observability_trace_sample_rate: number;
  observability_trace_retention_days: number;
  observability_max_spans_per_trace: number;
  prometheus_enabled: boolean;
  prometheus_namespace: string;
  alert_delivery_timeout_sec: number;
  slo_default_window_days: number;
  anomaly_sigma_threshold: number;
  anomaly_min_samples: number;
  cost_rate_per_minute: number;
  cost_workflow_run: number;
  cost_currency: string;
  forecast_horizon_days: number;
  forecast_window_days: number;
  forecast_min_points: number;
  log_tail_max_lines: number;
  siem_export_format: string;
  audit_chain_enabled: boolean;
  deployment_enabled: boolean;
  deployment_build_root: string;
  deployment_default_retention: number;
  deployment_lock_ttl_sec: number;
  deployment_health_timeout_sec: number;
  deployment_health_retries: number;
  deployment_health_interval_sec: number;
  deployment_artifact_max_bytes: number;
  deployment_secret_scan_enabled: boolean;
  deployment_build_cache_enabled: boolean;
  deployment_notify_on_start: boolean;
  deployment_notify_on_failure: boolean;
  deployment_schedule_timezone: string;
  deployment_agent_execute_default: boolean;
  deployment_signature_algorithm: string;
  deployment_smoke_timeout_sec: number;
  deployment_allow_force_rollback: boolean;
  backup_enabled: boolean;
  backup_schedule_hours: number;
  backup_retention_count: number;
  backup_verify_after_create: boolean;
  wal_archive_enabled: boolean;
  wal_archive_interval_sec: number;
  wal_base_interval_sec: number;
  wal_archive_retention_count: number;
  retention_enabled: boolean;
  retention_default_days: number;
  archive_retention_days: number;
  outbox_enabled: boolean;
  outbox_max_attempts: number;
  outbox_retention_days: number;
  analytics_replica_url: string;
  analytics_replica_enabled: boolean;
  key_rotation_reminder_days: number;
  schema_compatibility_check: boolean;
  data_require_confirm_restore: boolean;
  plugins_enabled: boolean;
  plugin_modules: string[];
  plugin_allow_entry_points: boolean;
  github_enabled: boolean;
  github_app_id: string;
  github_webhook_secret_secret: string;
  github_private_key_secret: string;
  github_workflow_map: Record<string, unknown>;
  integrations_enabled: boolean;
  integration_configs: Record<string, unknown>;
  integration_delivery_timeout_sec: number;
  app_version: string;
  data_dir: string;
  mcp_url: string;
  port: number;
}

export interface HealthInfo {
  status: "ok" | "degraded";
  version: string;
  uptime_sec: number;
  database: boolean;
  connections: Record<string, number>;
  events_subscribers: number;
  data_dir: string;
  mcp_enabled: boolean;
}

export interface AnalyticsSummary {
  kpis: {
    published_total: number;
    published_available: number;
    published_leased: number;
    published_fault: number;
    agents_active: number;
    agents_revoked: number;
    active_leases: number;
    pending_access_requests: number;
    workflows: number;
    running_workflows: number;
    commands_24h: number;
    commands_total: number;
    errors_24h: number;
    avg_duration_ms: number;
    error_rate: number;
    lease_utilization: number;
  };
  command_series: { bucket: string; total: number; success: number; failed: number }[];
  command_daily: { bucket: string; total: number }[];
  top_servers: { published_server_id: string; alias: string; count: number }[];
  workflow_status: Record<string, number>;
  latest_metrics: Record<
    string,
    {
      cpu_percent: number;
      mem_percent: number;
      disk_percent: number;
      load_1: number;
      ts: string;
    }
  >;
  runtime: {
    connections: Record<string, number>;
    leases: Record<string, number>;
    access_requests: Record<string, number>;
    agents: number;
    workflows: { workflows: number; running: number; executions: number };
    artifacts: number;
  };
  health: HealthInfo;
  generated_at: string;
}

export interface HostStats {
  cpu_percent: number;
  mem_used_mb: number;
  mem_total_mb: number;
  mem_percent: number;
  disk_used_gb: number;
  disk_total_gb: number;
  disk_percent: number;
  load_1: number;
  load_5: number;
  load_15: number;
  uptime: string;
  os_name: string;
  kernel: string;
  logged_users: number;
  processes: number;
  cpu_cores: number;
  rx_bytes: number;
  tx_bytes: number;
  collected_at: string;
  connection_id: string;
  published_server_id: string | null;
}

export interface Artifact {
  id: string;
  filename: string;
  stored_name: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
  exists: boolean;
}

export interface Tunnel {
  id: string;
  connection_id: string;
  local_port: number;
  remote_host: string;
  remote_port: number;
  status: "ACTIVE" | "STOPPED";
  url: string;
  created_at: string;
  stopped_at: string | null;
}

export interface McpClientSnippet {
  id: string;
  name: string;
  transport: "streamable-http" | "stdio";
  description: string;
  snippet: string;
  command: string | null;
  file: string | null;
}

export interface McpInfo {
  enabled: boolean;
  url: string;
  transport: string;
  stateless: boolean;
  stdio_command: string;
  catalog_version: string;
  clients: McpClientSnippet[];
  tools: string[];
  profiles: Record<string, { label: string; description: string; scopes: string[] }>;
  scopes: Record<string, string>;
}

// ── Workflow types ────────────────────────────────────────────────────────────

export type WFNodeType =
  | "trigger"
  | "command"
  | "script"
  | "file_write"
  | "file_upload"
  | "local_path_upload"
  | "local_build"
  | "variable"
  | "condition"
  | "switch"
  | "delay"
  | "note"
  | "validation"
  | "loop"
  | "pool_loop"
  | "subworkflow"
  | "approval"
  | "http"
  | "database_query"
  | "notification"
  | "wait"
  | "artifact"
  | "compensation";

export interface WFNode {
  id: string;
  type: WFNodeType;
  position: { x: number; y: number };
  data: Record<string, unknown> & { label: string };
}

export interface WFEdge {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string | null;
  targetHandle?: string | null;
  label?: string;
  data?: Record<string, unknown>;
}

export interface WFVariableDef {
  key: string;
  label: string;
  default?: string;
  description?: string;
  required?: boolean;
}

export interface Workflow {
  id: string;
  name: string;
  description: string | null;
  nodes: WFNode[];
  edges: WFEdge[];
  variables: WFVariableDef[];
  tags: string[];
  template_key: string | null;
  version?: number;
  published?: boolean;
  published_version?: number | null;
  inputs?: WFVariableDef[];
  outputs?: Record<string, unknown>;
  limits?: Record<string, unknown>;
  concurrency_group?: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkflowSummary {
  id: string;
  name: string;
  description: string | null;
  tags: string[];
  node_count: number;
  variable_count: number;
  template_key: string | null;
  version?: number;
  published?: boolean;
  published_version?: number | null;
  concurrency_group?: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkflowTemplate extends WorkflowSummary {
  nodes: WFNode[];
  edges: WFEdge[];
  variables: WFVariableDef[];
}

export interface WFNodeLog {
  node_id: string;
  node_label: string;
  node_type: string;
  status: "pending" | "running" | "success" | "failed" | "skipped";
  started_at: string;
  completed_at?: string;
  output?: string;
  error?: string | null;
  command_text?: string;
}

export interface WorkflowExecution {
  id: string;
  workflow_id: string;
  workflow_name: string | null;
  workflow_version?: number | null;
  target_connection_id: string | null;
  target_published_server_id: string | null;
  target_label: string | null;
  status: WorkflowStatus | "PAUSED" | "WAITING_APPROVAL" | "INTERRUPTED";
  variables: Record<string, unknown>;
  logs: WFNodeLog[];
  error: string | null;
  triggered_by: string;
  trigger?: string;
  dry_run?: boolean;
  mode?: string;
  checkpoint?: Record<string, unknown>;
  outputs?: Record<string, unknown>;
  artifacts?: { name: string; path: string; size_bytes: number; sha256: string; node_id: string }[];
  compensations?: { node_id: string; command: string; status: string; at: string }[];
  metrics?: Record<string, unknown>;
  parent_execution_id?: string | null;
  resumed_from?: string | null;
  pause_requested?: boolean;
  step_mode?: boolean;
  concurrency_group?: string | null;
  limits?: Record<string, unknown>;
  started_at: string;
  completed_at: string | null;
  created_at: string;
}

export interface WorkflowVersion {
  id: string;
  workflow_id: string;
  version: number;
  name: string;
  description: string | null;
  nodes: WFNode[];
  edges: WFEdge[];
  variables: WFVariableDef[];
  inputs: WFVariableDef[];
  outputs: Record<string, unknown>;
  limits: Record<string, unknown>;
  concurrency_group: string | null;
  notes: string | null;
  created_by: string;
  created_at: string;
  published_at: string | null;
}

export interface WorkflowTrigger {
  id: string;
  workflow_id: string;
  name: string;
  kind: "webhook" | "cron" | "git" | "file" | "mcp" | "cli";
  config: Record<string, unknown>;
  secret: string | null;
  enabled: boolean;
  last_fired_at: string | null;
  next_run_at: string | null;
  created_at: string;
}

export interface WorkflowSecret {
  id: string;
  name: string;
  description: string | null;
  created_by: string;
  updated_at: string;
}

export interface WorkflowHttpAuth {
  id: string;
  name: string;
  kind: string;
  username: string | null;
  header_name: string | null;
  description: string | null;
  updated_at: string;
}

export interface WorkflowSnippet {
  id: string;
  name: string;
  category: string;
  description: string | null;
  node: Record<string, unknown>;
  tags: string[];
  created_at: string;
}

export interface WorkflowApproval {
  id: string;
  execution_id: string;
  node_id: string;
  node_label: string | null;
  status: string;
  payload: Record<string, unknown>;
  requested_at: string;
}

export interface WorkflowDiff {
  left: { id: string; status: string; duration?: number };
  right: { id: string; status: string; duration?: number };
  differences: {
    node_id: string;
    label: string | null;
    left_status: string | null;
    right_status: string | null;
    left_output: string | null;
    right_output: string | null;
    left_error: string | null;
    right_error: string | null;
  }[];
  same_status: boolean;
}

export interface LiveEvent {
  type: string;
  payload: Record<string, unknown>;
  timestamp?: string;
}

// ── Observability (OBS-01..OBS-16) ───────────────────────────────────────────

export interface TraceSummary {
  trace_id: string;
  name: string;
  component: string;
  status: string;
  start_at: string;
  duration_ms: number;
  span_count: number;
  error_count: number;
  agent_id: string | null;
  actor_name: string | null;
  correlation_id: string | null;
  attributes: Record<string, unknown>;
}

export interface TraceSpan {
  id: string;
  trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  name: string;
  kind: string;
  component: string;
  status: string;
  start_at: string;
  end_at: string;
  duration_ms: number;
  offset_ms: number;
  actor_type: string;
  actor_name: string | null;
  agent_id: string | null;
  lease_id: string | null;
  published_server_id: string | null;
  workflow_execution_id: string | null;
  correlation_id: string | null;
  attributes: Record<string, unknown>;
  events: Record<string, unknown>[];
}

export interface TraceDetail {
  trace_id: string;
  found: boolean;
  name: string;
  status: string;
  start_at: string;
  duration_ms: number;
  spans: TraceSpan[];
}

export interface TraceStats {
  components: Record<string, number>;
  statuses: Record<string, number>;
  p95_ms: number;
  slowest_ms: number;
  since: string;
}

export interface TimelineEvent {
  id: string;
  kind: string;
  ts: string;
  severity: string;
  title: string;
  detail: string;
  actor: string;
  category: string;
  correlation_id: string | null;
  ref_id: string;
  published_server_id: string | null;
  profile_id: string | null;
  payload: Record<string, unknown> | null;
}

export interface IncidentTimeline {
  events: TimelineEvent[];
  counts: Record<string, number>;
  since: string;
  until: string;
  filters: Record<string, string | null>;
}

export interface CorrelationResult {
  correlation_id: string;
  found: boolean;
  audit: LogEntry[];
  commands: CommandRecord[];
  workflows: {
    id: string;
    workflow_id: string;
    status: string;
    trigger: string;
    triggered_by: string;
    started_at: string;
    completed_at: string | null;
  }[];
  leases: {
    id: string;
    published_server_id: string;
    agent_id: string;
    status: string;
    mode: string;
    issued_at: string;
    expires_at: string;
  }[];
  traces: string[];
  spans: TraceSpan[];
  timeline: TimelineEvent[];
}

export interface CommandRecord {
  id?: string;
  command_id: string;
  connection_id: string | null;
  published_server_id: string | null;
  lease_id?: string | null;
  agent_id?: string | null;
  actor_type?: string;
  mode?: string;
  command_preview: string;
  status: string;
  exit_code: number | null;
  duration_ms: number;
  stdout_bytes?: number;
  stderr_bytes?: number;
  truncated?: boolean;
  created_at: string;
}

export interface SloStatus {
  attainment: number;
  target: number;
  status: string;
  total: number;
  good: number;
  bad: number;
  error_budget_total: number;
  budget_consumed: number;
  budget_remaining: number;
  burn_rate: number;
  trend: { bucket: string; attainment: number; total: number }[];
  since: string;
  generated_at: string;
  p50_ms?: number;
  p95_ms?: number;
  threshold_ms?: number;
  p95_wait_sec?: number;
  threshold_sec?: number;
}

export interface ServiceObjective {
  id: string;
  name: string;
  description: string | null;
  kind: string;
  target: number;
  threshold_ms: number;
  threshold_sec: number;
  window_days: number;
  scope: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
  status?: SloStatus;
}

export interface AnomalyItem {
  kind: string;
  published_server_id?: string;
  alias?: string;
  metric: string;
  observed: number;
  baseline: number;
  deviation: number;
  zscore: number;
  direction: string;
  severity: string;
  samples: number;
  observed_at: string;
}

export interface AnomalyResult {
  items: AnomalyItem[];
  sigma: number;
  min_samples: number;
  generated_at: string;
}

export interface CostEntry {
  name: string;
  commands: number;
  duration_ms: number;
  duration_minutes: number;
  output_bytes: number;
  leases: number;
  workflow_runs: number;
  estimated_cost: number;
}

export interface CostAttribution {
  currency: string;
  rate_per_minute: number;
  workflow_run_rate: number;
  window_days: number;
  since: string;
  total_estimated_cost: number;
  agents: CostEntry[];
  servers: CostEntry[];
  workflows: CostEntry[];
  generated_at: string;
}

export interface LatencySummary {
  count: number;
  avg_ms: number;
  min_ms: number;
  max_ms: number;
  p50_ms: number;
  p90_ms: number;
  p95_ms: number;
  p99_ms: number;
  histogram: { le: number | null; count: number }[];
}

export interface LatencyReport {
  window_hours: number;
  since: string;
  overall: LatencySummary;
  by_agent: ({ agent_id: string; agent_name: string } & LatencySummary)[];
  by_server: ({ published_server_id: string; alias: string } & LatencySummary)[];
  hourly: { bucket: string; p95_ms: number; count: number }[];
  generated_at: string;
}

export interface ContentionReport {
  window_days: number;
  since: string;
  queue: {
    requests: number;
    waiting: number;
    granted: number;
    cancelled: number;
    expired: number;
    avg_wait_sec: number;
    p95_wait_sec: number;
    max_wait_sec: number;
  };
  leases: {
    total: number;
    preemptions: number;
    break_glass: number;
    shared_read: number;
    held_hours: number;
  };
  servers: {
    published_server_id: string | null;
    alias: string;
    requests: number;
    granted: number;
    preemptions: number;
    avg_wait_sec: number;
    p95_wait_sec: number;
  }[];
  generated_at: string;
}

export interface SavedSearch {
  id: string;
  name: string;
  kind: string;
  query: Record<string, unknown>;
  pinned: boolean;
  owner: string;
  last_used_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AlertDelivery {
  id: string | null;
  alert_id: string | null;
  rule_id: string | null;
  channel: string;
  target: string | null;
  status: string;
  error: string | null;
  detail: Record<string, unknown>;
  created_at?: string;
}

export interface AuditIntegrity {
  valid: boolean;
  verified: number;
  total: number;
  broken: {
    seq: number;
    id: string;
    reason: string;
    expected?: string;
    found?: string;
  } | null;
  head: { seq: number; entry_hash: string };
  anchors: {
    id: string;
    seq: number;
    entry_hash: string;
    actor: string;
    note: string | null;
    created_at: string;
    valid?: boolean;
    missing?: boolean;
    pruned?: boolean;
  }[];
  algorithm: string;
  generated_at: string;
}

export interface RecordingPlayback {
  recording: Omit<SessionRecording, "entries">;
  events: {
    index: number;
    offset_ms: number;
    at: string;
    command: string;
    status: string;
    exit_code: number | null;
    duration_ms: number | null;
    stdout: string;
    stderr: string;
    truncated: boolean;
  }[];
  duration_ms: number;
  asciicast: string;
}

export interface ForecastItem {
  published_server_id: string;
  alias: string;
  environment: string;
  metric: string;
  current: number;
  slope_per_day: number;
  projected: number;
  horizon_days: number;
  threshold: number;
  days_to_threshold: number | null;
  confidence: number;
  samples: number;
  observed_at: string;
  days_until_full?: number | null;
  free_gb?: number;
  total_gb?: number;
}

export interface ForecastReport {
  horizon_days: number;
  window_days: number;
  min_points: number;
  items: ForecastItem[];
  generated_at: string;
}

export interface ObservabilityOverview {
  traces_24h: number;
  trace_errors_24h: number;
  open_alerts: number;
  alert_deliveries_24h: number;
  failed_deliveries_24h: number;
  slos: number;
  slos_at_risk: number;
  anomalies: AnomalyItem[];
  anomaly_count: number;
  recordings_24h: number;
  saved_searches: number;
  audit_head: { seq: number; entry_hash: string } | null;
  audit_anchors: number;
  average_cpu: number;
  average_mem: number;
  average_disk: number;
  slo_cards: {
    id: string;
    name: string;
    kind: string;
    target: number;
    attainment: number;
    budget_remaining: number;
    status: string;
  }[];
  generated_at: string;
}

export interface LogTailResult {
  published_server_id: string;
  alias: string | null;
  source: string;
  command: string;
  count: number;
  lines: string[];
  stderr: string;
  status: string | null;
  exit_code: number | null;
  truncated: boolean;
  collected_at: string;
}

export interface DeploymentChannel {
  id: string;
  target_id: string;
  name: string;
  tenant: string | null;
  description: string | null;
  release_id: string | null;
  pinned_release_id: string | null;
  app_root: string | null;
  frozen: boolean;
  freeze_until: string | null;
  freeze_reason: string | null;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface DeploymentTarget {
  id: string;
  name: string;
  app_name: string;
  description: string | null;
  profile_id: string;
  published_server_id: string | null;
  environment: string;
  stack: string;
  app_root: string;
  releases_dir: string;
  shared_dir: string;
  current_symlink: string;
  previous_symlink: string;
  shared_paths: { source: string; target: string }[];
  supervisor: string;
  service_name: string | null;
  reload_command: string | null;
  reload_use_sudo: boolean;
  health_url: string | null;
  health_command: string | null;
  health_release_field: string;
  health_timeout_sec: number;
  health_retries: number;
  health_interval_sec: number;
  health_max_latency_ms: number;
  critical_routes: string[];
  smoke_checks: { name?: string; command?: string; url?: string; expect?: string }[];
  retention_count: number;
  retention_days: number;
  strategy: string;
  default_channel: string;
  requires_approval: boolean;
  two_person: boolean;
  allow_agent_deploy: boolean;
  agent_grants: string[];
  frozen: boolean;
  freeze_until: string | null;
  freeze_reason: string | null;
  pinned_release_id: string | null;
  build_command: string | null;
  build_output_dir: string | null;
  dependency_command: string | null;
  migration_command: string | null;
  backup_command: string | null;
  quality_gate_command: string | null;
  env_file: string;
  env_keys: string[];
  dependency_files: string[];
  include_patterns: string[];
  exclude_patterns: string[];
  secret_patterns: string[];
  notify_channels: { kind: string; target: string; enabled: boolean }[];
  current_release_id: string | null;
  previous_release_id: string | null;
  last_deployed_at: string | null;
  drift_status: string;
  drift_details: Record<string, unknown>;
  last_drift_check_at: string | null;
  archived: boolean;
  meta: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DeploymentRelease {
  id: string;
  release_id: string;
  target_id: string | null;
  app_name: string;
  channel: string;
  artifact_id: string | null;
  artifact_sha256: string;
  artifact_bytes: number;
  artifact_signature: string | null;
  signature_algorithm: string;
  commit_sha: string | null;
  branch: string | null;
  built_at: string;
  built_by: string;
  runtime: string | null;
  dependency_fingerprint: string | null;
  manifest?: Record<string, unknown>;
  file_count: number;
  migrations: { id: string; path: string; unsafe?: boolean; reasons?: string[] }[];
  env_keys: string[];
  dependencies: string[];
  status: string;
  workflow_execution_id: string | null;
  notes: string | null;
  release_notes: string | null;
  previous_release_id: string | null;
  cache_hit: boolean;
  source_dir: string | null;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface DeploymentStep {
  id: string;
  run_id: string;
  phase: string;
  label: string;
  status: string;
  order_index: number;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number;
  output: string | null;
  error: string | null;
  detail: Record<string, unknown>;
}

export interface DeploymentRun {
  id: string;
  target_id: string;
  release_id: string;
  channel_id: string | null;
  channel: string;
  phase: string;
  status: string;
  outcome: string | null;
  trigger: string;
  actor_type: string;
  actor_name: string | null;
  agent_id: string | null;
  correlation_id: string;
  strategy: string;
  canary: boolean;
  dry_run: boolean;
  approval_id: string | null;
  rollout_id: string | null;
  parent_run_id: string | null;
  rollback_of: string | null;
  rollback_release_id: string | null;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number;
  health: Record<string, unknown>;
  diff: DeploymentDiff | Record<string, never>;
  migration_plan: MigrationPlan | Record<string, never>;
  preflight: Record<string, unknown>;
  parity: Record<string, unknown>;
  cache_hit: boolean;
  cancel_requested: boolean;
  cancellable: boolean;
  error: string | null;
  notes: string | null;
  meta: Record<string, unknown>;
  created_at: string;
  steps?: DeploymentStep[];
  target?: DeploymentTarget | null;
  release?: DeploymentRelease | null;
  approval?: DeploymentApproval;
}

export interface DeploymentDiff {
  left: string;
  right: string;
  files: {
    added: string[];
    removed: string[];
    changed: string[];
    added_count: number;
    removed_count: number;
    changed_count: number;
  };
  migrations: { added: string[]; removed: string[]; unsafe: string[] };
  dependencies: { added: string[]; removed: string[] };
  env_keys: { added: string[]; removed: string[] };
  runtime: { left: string | null; right: string | null };
  commit: { left: string | null; right: string | null };
}

export interface MigrationPlan {
  release_id: string;
  base_release_id: string | null;
  migrations: { id: string; path: string; unsafe?: boolean; reasons?: string[] }[];
  count: number;
  unsafe: { id: string; path: string; unsafe?: boolean; reasons?: string[] }[];
  safe: boolean;
  action: string;
  requires_backup: boolean;
  guidance: string;
}

export interface DeploymentApproval {
  id: string;
  target_id: string;
  target_name: string | null;
  release_id: string;
  run_id: string | null;
  channel: string;
  status: string;
  requested_by: string;
  actor_type: string;
  reason: string | null;
  required_approvals: number;
  approvals: { by: string; at: string; note?: string | null }[];
  diff: DeploymentDiff | Record<string, never>;
  health_plan: Record<string, unknown>;
  expires_at: string | null;
  decided_at: string | null;
  decision_note: string | null;
  created_at: string;
}

export interface DeploymentLock {
  id: string;
  target_id: string;
  run_id: string | null;
  owner: string;
  reason: string | null;
  status: string;
  acquired_at: string;
  heartbeat_at: string;
  expires_at: string;
  released_at: string | null;
  released_by: string | null;
  note: string | null;
}

export interface DeploymentSchedule {
  id: string;
  name: string;
  target_id: string;
  channel: string;
  kind: string;
  cron: string | null;
  timezone: string;
  days: string[];
  window_start: string | null;
  window_end: string | null;
  at: string | null;
  release_mode: string;
  release_id: string | null;
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_run_id: string | null;
  created_by: string;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface DeploymentRollout {
  id: string;
  name: string;
  release_id: string;
  target_ids: string[];
  strategy: string;
  max_parallel: number;
  halt_on_failure: boolean;
  canary_target_id: string | null;
  channel: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  summary: {
    targets?: number;
    succeeded?: number;
    failed?: number;
    halted?: boolean;
    results?: { run_id: string; target_id: string; status: string }[];
    error?: string;
  };
  child_run_ids: string[];
  created_by: string;
  meta: Record<string, unknown>;
  created_at: string;
  runs?: DeploymentRun[];
}

export interface DeploymentWebhook {
  id: string;
  name: string;
  target_id: string;
  channel: string;
  enabled: boolean;
  last_received_at: string | null;
  last_run_id: string | null;
  created_by: string;
  created_at: string;
}

export interface DeploymentOverview {
  targets: number;
  releases: number;
  deployments_24h: number;
  success_rate: number;
  rollbacks_24h: number;
  failures_24h: number;
  pending_approvals: number;
  active_locks: number;
  drifting_targets: number;
  frozen_targets: number;
  recent_runs: DeploymentRun[];
  generated_at: string;
}

export interface DeploymentPreset {
  key: string;
  name: string;
  label: string;
  runtime: string;
  build_command: string;
  build_output_dir: string;
  dependency_files: string[];
  include_patterns: string[];
  exclude_patterns: string[];
  supervisor: string;
  reload_command: string;
  health_url: string;
  shared_paths: { source: string; target: string }[];
  migration_command?: string;
}

// ---------------------------------------------------------------------------
// Data platform (DAT-01..DAT-12)
// ---------------------------------------------------------------------------

export interface DataBackupVerification {
  ok?: boolean;
  integrity?: boolean;
  checksum_match?: boolean;
  size_match?: boolean;
  quick_check?: string;
  schema_version?: number;
  tables?: number;
  rows?: number;
  replayable?: boolean;
  error?: string;
}

export interface DataBackup {
  id: string;
  filename: string;
  kind: string;
  dialect: string;
  size_bytes: number;
  checksum: string;
  schema_version: number;
  status: string;
  verified_at: string | null;
  verification: DataBackupVerification;
  note: string | null;
  exists: boolean;
  created_at: string | null;
}

export interface WalArchive {
  id: string;
  base_id: string | null;
  sequence: number;
  filename: string;
  base_filename: string | null;
  size_bytes: number;
  checksum: string;
  is_base: boolean;
  checkpoint_at: string | null;
  created_at: string | null;
}

export interface RetentionPolicy {
  table_name: string;
  enabled: boolean;
  retention_days: number;
  max_rows: number | null;
  archive_before_delete: boolean;
  rows: number;
  oldest: string | null;
  last_run_at: string | null;
  last_deleted: number;
  last_archived: number;
}

export interface RetentionRun {
  id: string;
  table_name: string;
  mode: string;
  deleted: number;
  archived: number;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  details: Record<string, unknown>;
}

export interface ArchiveBundle {
  id: string;
  table_name: string;
  filename: string;
  format: string;
  row_count: number;
  size_bytes: number;
  checksum: string;
  cutoff: string | null;
  status: string;
  restored_at: string | null;
  note: string | null;
  created_at: string | null;
}

export interface DomainEvent {
  id: string;
  event_type: string;
  aggregate_type: string | null;
  aggregate_id: string | null;
  status: string;
  attempts: number;
  available_at: string | null;
  delivered_at: string | null;
  last_error: string | null;
  correlation_id: string | null;
  created_at: string | null;
  payload?: Record<string, unknown>;
  idempotency_key?: string | null;
}

export interface OutboxStats {
  pending: number;
  failed: number;
  delivered: number;
  dead: number;
  total: number;
  subscriptions: number;
  oldest_pending_at: string | null;
  top_types: { event_type: string; count: number }[];
}

export interface EventSubscription {
  id: string;
  name: string;
  url: string;
  event_types: string[];
  has_secret: boolean;
  enabled: boolean;
  last_delivery_at: string | null;
  last_status: string | null;
  last_error: string | null;
  created_at: string | null;
}

export interface EncryptionKey {
  id: string;
  status: string;
  primary: boolean;
  activated_at: string | null;
  retired_at: string | null;
}

export interface KeyRotationJob {
  id: string;
  status: string;
  from_fingerprint: string | null;
  to_fingerprint: string | null;
  fields_scanned: number;
  values_reencrypted: number;
  failures: number;
  details: Record<string, unknown>;
  actor: string;
  started_at: string | null;
  completed_at: string | null;
  created_at: string | null;
}

export interface KeyStatus {
  primary: string;
  keys: EncryptionKey[];
  key_count: number;
  jobs: KeyRotationJob[];
  verification: {
    ok: boolean;
    total: number;
    decryptable: number;
    undecryptable: number;
    failures: { table: string; column: string; row_id: string | null }[];
  };
  keyring_path: string;
}

export interface Workspace {
  id: string;
  name: string;
  slug: string;
  path: string;
  description: string | null;
  is_default: boolean;
  active: boolean;
  exists: boolean;
  size_bytes: number;
  db_exists: boolean;
  restart_required: boolean;
  created_at: string;
}

export interface DataTransfer {
  id: string;
  kind: string;
  workspace_id: string | null;
  filename: string;
  format: string;
  size_bytes: number;
  checksum: string;
  status: string;
  stats: Record<string, unknown>;
  note: string | null;
  exists: boolean;
  created_at: string | null;
}

export interface ReplicaStatus {
  configured: boolean;
  enabled: boolean;
  url: string | null;
  reachable: boolean;
  engine: string;
  dialect?: string;
  refreshed_at?: string;
  size_bytes?: number;
  leased_servers?: number | null;
  error?: string;
}

export interface DataOverview {
  database: {
    configured: boolean;
    dialect: string;
    driver: string;
    url: string;
    sqlite: boolean;
    schema_version: number;
    pool?: { size: number; checked_out: number };
  };
  schema: {
    compatible: boolean;
    current: number;
    supported: number;
    reason: string | null;
    dialect: string;
    migrations_recorded: number;
    migration_registry: number;
  };
  backups: {
    total: number;
    verified: number;
    size_bytes: number;
    latest: DataBackup | null;
    schedule_hours: number;
    enabled: boolean;
  };
  wal: { archives: number; enabled: boolean };
  archives: number;
  retention_runs: number;
  rotations: number;
  events: OutboxStats;
  workspaces: { count: number; active: string | null; pending: string | null };
  replica: ReplicaStatus;
  profiles: number;
  generated_at: string;
}

export interface SchemaMigration {
  version: number;
  name: string;
  description: string;
  rollback_notes: string;
  checksum: string;
  duration_ms: number;
  applied_at: string | null;
}

export interface SchemaRegistryItem {
  version: number;
  name: string;
  description: string;
  rollback_notes: string;
}

export interface MigrationInfo {
  schema_version: number;
  compatibility: {
    compatible: boolean;
    current: number;
    supported: number;
    reason: string | null;
    dialect: string;
  };
  applied: SchemaMigration[];
  pending: SchemaRegistryItem[];
  registry: SchemaRegistryItem[];
}

export interface DataTableStat {
  table: string;
  rows: number;
}

// ---------------------------------------------------------------------------
// Developer platform (DEV-01..DEV-16)
// ---------------------------------------------------------------------------

export interface ApiVersionInfo {
  app_version: string;
  catalog_version: string;
  api_version: string;
  status: string;
  supported_versions: string[];
  minimum_sdk_version: string;
  deprecations: {
    path: string;
    sunset: string;
    replacement: string;
    message: string;
  }[];
}

export interface PluginInfo {
  name: string;
  version: string;
  description: string;
  source: string;
  workflow_nodes: string[];
  mcp_tools: string[];
}

export interface PluginNodeInfo {
  type: string;
  label: string;
  description: string;
  category: string;
  version: string;
  inputs: Record<string, unknown>;
  outputs: Record<string, unknown>;
  plugin: string | null;
}

export interface PluginToolInfo {
  name: string;
  summary: string;
  scopes: string[];
  category: string;
  version: string;
  mutating: boolean;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  plugin: string | null;
}

export interface PluginStatus {
  enabled: boolean;
  entry_points: boolean;
  modules: string[];
  plugins: PluginInfo[];
  errors: { source: string; error: string }[];
  workflow_nodes: PluginNodeInfo[];
  mcp_tools: PluginToolInfo[];
  entry_point_group: string;
  mcp_restart_required?: boolean;
}

export interface GitHubStatus {
  enabled: boolean;
  app_id: string;
  webhook_secret_secret: string;
  private_key_secret: string;
  workflow_map: Record<string, unknown>;
  signature_header: string;
  events: string[];
  configured: boolean;
}

export interface IntegrationInfo {
  id: string;
  name: string;
  domain: string;
  kind: string;
  description: string;
  capabilities: string[];
  secret_required: boolean;
  target_required: boolean;
  target_hint?: string;
  managed_by?: string;
  enabled: boolean;
  configured: boolean;
  target: string;
  secret_name: string;
  options: Record<string, unknown>;
  last_delivery: IntegrationDelivery | null;
}

export interface IntegrationDelivery {
  id: string;
  integration_id: string;
  action: string;
  status: string;
  response_status: number | null;
  duration_ms: number;
  error: string | null;
  detail: Record<string, unknown>;
  created_at: string | null;
}

export interface AIDecision {
  id: string;
  kind: string;
  actor_type: string;
  actor_name: string | null;
  autonomy_level: string;
  input: Record<string, unknown>;
  evidence: Record<string, unknown>[];
  output: Record<string, unknown>;
  policy: Record<string, unknown>;
  status: string;
  created_at: string | null;
}

export interface BackgroundJob {
  id: string;
  kind: string;
  status: string;
  priority: number;
  attempts: number;
  max_attempts: number;
  worker: string | null;
  result: Record<string, unknown>;
  error: string | null;
  created_at: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface ScaleOverview {
  worker_id: string;
  workers: number;
  queue_backend: string;
  jobs: Record<string, number>;
  cache: Record<string, unknown>;
  admission: Record<string, unknown>;
  connections: Record<string, unknown>;
  events: Record<string, unknown>;
  fairness: Record<string, unknown>;
  gateway: Record<string, unknown>;
  partitions: Record<string, unknown>;
}

export interface ReliabilityCheck {
  name: string;
  ok: boolean;
  detail: string;
}

export interface ReliabilityBreaker {
  key: string;
  state: string;
  failures: number;
  successes: number;
  last_error?: string | null;
  cooldown_sec: number;
}

export interface ReliabilitySample {
  at: string;
  status: string;
  dependencies: ReliabilityCheck[];
  active_leases: number;
  interrupted_workflows: number;
  breakers: ReliabilityBreaker[];
  degradations: Array<Record<string, unknown>>;
}

export interface ReliabilityStatus {
  status: string;
  sample: ReliabilitySample;
  history: ReliabilitySample[];
  dependencies: { ok: boolean; checks: ReliabilityCheck[]; generated_at: string };
  breakers: ReliabilityBreaker[];
  degradations: Array<Record<string, unknown>>;
  error_budgets: Record<string, unknown>;
  supervisor: Record<string, unknown>;
  last_restore_drill: Record<string, unknown> | null;
  restore_drills: Record<string, unknown>;
}

export interface ReliabilityRunbook {
  signature: string;
  action: string;
  route: string;
  automated: string;
}

export interface EcosystemTemplate {
  id: string;
  kind: "workflow" | "deploy" | "runbook" | "example";
  title: string;
  summary: string;
  tags: string[];
  difficulty: string;
  installable: boolean;
  requires?: string[];
  route?: string;
  payload: Record<string, unknown>;
}

export interface ImportProfilePreview {
  id?: string | null;
  display_name: string;
  hostname: string;
  port: number;
  username: string;
  auth_method: string;
  has_password: boolean;
  has_sudo_password: boolean;
  ppk_file_path: string | null;
  environment: string;
  notes: string;
  status: "ready" | "invalid";
  warnings: string[];
  errors: string[];
}

export interface V1ImportPreview {
  schema_version: number | null;
  ok: boolean;
  counts: { profiles: number; valid: number; invalid: number };
  profiles: ImportProfilePreview[];
  app_settings: Record<string, unknown>;
  warnings: string[];
  note: string;
}

export interface DemoStatus {
  enabled: boolean;
  running: boolean;
  started_at: string | null;
  hosts: Array<Record<string, unknown>>;
  profiles: string[];
  published: string[];
  leftover_marker: boolean;
  note: string;
}

export interface RegistryEntry {
  id: string;
  kind: "template" | "plugin";
  name: string;
  version: string;
  description: string;
  author: string;
  source_url: string;
  sha256: string;
  tags: string[];
  installed: boolean;
  bundled: boolean;
  installable?: boolean;
}

export interface Walkthrough {
  id: string;
  title: string;
  summary: string;
  route: string;
  duration_sec: number;
  steps: string[];
  video_url: string | null;
  has_video: boolean;
}

export interface CertificationSection {
  id: string;
  title: string;
  items: string[];
}

export interface Certification {
  sections: CertificationSection[];
  total: number;
  note: string;
}

export interface DocEntry {
  slug: string;
  title: string;
  summary: string;
  headings: string[];
  words: number;
}

export interface DocPage {
  slug: string;
  title: string;
  content: string;
}

export interface BenchmarkWorkload {
  iterations?: number;
  events?: number;
  errors?: number;
  elapsed_sec?: number;
  throughput_per_sec?: number;
  publish_per_sec?: number;
  p50_ms?: number;
  p95_ms?: number;
  max_ms?: number;
  concurrency?: number;
  commands?: number;
}

export interface BenchmarkResult {
  available: boolean;
  generated_at?: string;
  environment?: Record<string, unknown>;
  workloads?: Record<string, BenchmarkWorkload>;
  serial?: Record<string, BenchmarkWorkload>;
  methodology?: string;
  path?: string;
}

export interface EcosystemOverview {
  templates: number;
  docs: number;
  registry: number;
  demo: DemoStatus;
  walkthroughs: number;
  certification_items: number;
  benchmarks: BenchmarkResult;
}

export interface CollaborationComment {
  id: string;
  entity_type: string;
  entity_id: string;
  author_type: string;
  author_name: string;
  body: string;
  resolved: boolean;
  created_at: string | null;
}

export interface HandoffNote {
  id: string;
  from_actor: string;
  to_actor: string | null;
  scope_type: string;
  scope_id: string | null;
  body: string;
  status: string;
  acknowledged_at: string | null;
  created_at: string | null;
}

export interface ShareLink {
  id: string;
  token_prefix: string;
  scope_type: string;
  scope_id: string;
  permissions: string[];
  expires_at: string;
  max_uses: number;
  uses: number;
  revoked: boolean;
  created_by: string;
  url?: string;
  token?: string;
}

export interface OnCallSchedule {
  id: string;
  name: string;
  timezone: string;
  members: string[];
  rotation_hours: number;
  starts_at: string;
  escalation: Record<string, unknown>[];
  enabled: boolean;
}

export interface IncidentChannel {
  id: string;
  name: string;
  status: string;
  linked_type: string | null;
  linked_id: string | null;
  correlation_id: string | null;
  summary: string | null;
  closed_at: string | null;
  created_at: string | null;
}

export interface TeamWorkspace {
  id: string;
  name: string;
  description: string | null;
  workspace_id: string | null;
  members: string[];
  permissions: Record<string, unknown>;
  enabled: boolean;
}

export interface AuditReview {
  id: string;
  name: string;
  status: string;
  reviewer: string | null;
  notes: string | null;
  entry_ids: string[];
  signed_off_at: string | null;
  created_at: string | null;
}

export interface PostmortemTemplate {
  id: string;
  name: string;
  description: string | null;
  sections: Record<string, unknown>[];
}

export interface Postmortem {
  id: string;
  title: string;
  status: string;
  correlation_id: string | null;
  content: string;
  signed_off_by: string | null;
  signed_off_at: string | null;
  created_at: string | null;
}

export interface AIOverview {
  enabled: boolean;
  autonomy: string;
  autonomy_levels: string[];
  self_heal_policies: number;
  recent_decisions: AIDecision[];
}

export interface WebhookDelivery {
  id: string;
  event_id: string;
  subscription_id: string | null;
  subscription_name: string | null;
  url: string;
  status: string;
  attempt: number;
  response_status: number | null;
  duration_ms: number;
  error: string | null;
  created_at: string | null;
}
