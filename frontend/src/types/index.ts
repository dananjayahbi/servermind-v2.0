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
  auth_method: "ppk" | "password";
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
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface ProfileInput {
  display_name: string;
  hostname: string;
  port: number;
  username: string;
  auth_method: "ppk" | "password";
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
    tags: string[];
  };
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
}

export interface LogQueryResult {
  items: LogEntry[];
  total: number;
  limit: number;
  offset: number;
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
  | "delay"
  | "note"
  | "validation";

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
  target_connection_id: string | null;
  target_published_server_id: string | null;
  target_label: string | null;
  status: WorkflowStatus;
  variables: Record<string, string>;
  logs: WFNodeLog[];
  error: string | null;
  triggered_by: string;
  started_at: string;
  completed_at: string | null;
  created_at: string;
}

export interface LiveEvent {
  type: string;
  payload: Record<string, unknown>;
  timestamp?: string;
}
