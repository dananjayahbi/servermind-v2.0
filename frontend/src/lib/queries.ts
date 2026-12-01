"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import type {
  AccessRequest,
  AddressChange,
  Agent,
  AIDecision,
  AIOverview,
  ApiVersionInfo,
  BackgroundJob,
  ScaleOverview,
  ReliabilityRunbook,
  ReliabilityStatus,
  BenchmarkResult,
  Certification,
  DemoStatus,
  DocEntry,
  DocPage,
  EcosystemOverview,
  EcosystemTemplate,
  RegistryEntry,
  V1ImportPreview,
  Walkthrough,
  GitHubStatus,
  IntegrationDelivery,
  IntegrationInfo,
  PluginStatus,
  WebhookDelivery,
  AgentMeta,
  AnalyticsSummary,
  AlertDelivery,
  AnomalyResult,
  AppSettings,
  Approval,
  Artifact,
  AuditIntegrity,
  Connection,
  ContentionReport,
  CorrelationResult,
  CostAttribution,
  DataBackup,
  DataOverview,
  DataTableStat,
  DataTransfer,
  DecommissionJob,
  DomainEvent,
  EventSubscription,
  KeyStatus,
  MigrationInfo,
  OutboxStats,
  ReplicaStatus,
  RetentionPolicy,
  RetentionRun,
  ArchiveBundle,
  WalArchive,
  Workspace,
  DeploymentApproval,
  DeploymentChannel,
  DeploymentLock,
  DeploymentOverview,
  DeploymentPreset,
  DeploymentRelease,
  DeploymentRollout,
  DeploymentRun,
  DeploymentSchedule,
  DeploymentTarget,
  DeploymentWebhook,
  DesiredState,
  DiscoveryJob,
  FleetHealth,
  FleetImport,
  FleetOverview,
  FleetTopology,
  ForecastReport,
  HealthInfo,
  HostKeyRecord,
  HostStats,
  IncidentTimeline,
  LatestInventory,
  LatencyReport,
  Lease,
  LeaseAnalytics,
  LogQueryResult,
  McpInfo,
  MetricAlert,
  MetricAlertRule,
  ObservabilityOverview,
  PublishedServer,
  QueueEntry,
  RecordingPlayback,
  Reservation,
  SavedSearch,
  ServerBlueprint,
  ServerGroup,
  ServerPool,
  ServerProfile,
  ServerRunbook,
  ServiceObjective,
  SessionRecording,
  SshCertificate,
  TraceDetail,
  TraceStats,
  TraceSummary,
  Tunnel,
  Workflow,
  WorkflowApproval,
  WorkflowDiff,
  WorkflowExecution,
  WorkflowHttpAuth,
  WorkflowSecret,
  WorkflowSnippet,
  WorkflowSummary,
  WorkflowTemplate,
  WorkflowTrigger,
  WorkflowVersion,
} from "@/types";

export const qk = {
  health: ["health"] as const,
  analytics: ["analytics"] as const,
  profiles: ["profiles"] as const,
  published: ["published"] as const,
  connections: ["connections"] as const,
  connection: (id: string) => ["connections", id] as const,
  agents: ["agents"] as const,
  agentMeta: ["agents", "meta"] as const,
  approvals: ["approvals"] as const,
  leases: ["leases"] as const,
  leaseQueue: (status?: string) => ["leases", "queue", status ?? "all"] as const,
  reservations: ["leases", "reservations"] as const,
  pools: ["leases", "pools"] as const,
  leaseAnalytics: (days: number) => ["leases", "analytics", days] as const,
  access: ["access"] as const,
  logs: (params: string) => ["logs", params] as const,
  logCounts: ["logs-counts"] as const,
  settings: ["settings"] as const,
  mcp: ["mcp"] as const,
  artifacts: ["artifacts"] as const,
  tunnels: ["tunnels"] as const,
  workflows: ["workflows"] as const,
  workflow: (id: string) => ["workflows", id] as const,
  executions: (workflowId?: string) => ["executions", workflowId ?? "all"] as const,
  execution: (id: string) => ["executions", "detail", id] as const,
  workflowVersions: (workflowId: string) => ["workflows", workflowId, "versions"] as const,
  workflowTriggers: (workflowId?: string) => ["workflows", "triggers", workflowId ?? "all"] as const,
  workflowSecrets: ["workflows", "secrets"] as const,
  workflowHttpAuth: ["workflows", "http-auth"] as const,
  workflowSnippets: ["workflows", "snippets"] as const,
  workflowApprovals: ["workflows", "approvals"] as const,
  workflowDiff: (left: string, right: string) => ["workflows", "diff", left, right] as const,
  stats: (connectionId: string) => ["stats", connectionId] as const,
  fleetOverview: ["fleet", "overview"] as const,
  fleetHealth: (environment?: string) => ["fleet", "health", environment ?? "all"] as const,
  fleetGroups: ["fleet", "groups"] as const,
  fleetImports: ["fleet", "imports"] as const,
  fleetDiscovery: ["fleet", "discovery"] as const,
  fleetBlueprints: ["fleet", "blueprints"] as const,
  fleetTopology: ["fleet", "topology"] as const,
  fleetAlerts: (status: string) => ["fleet", "alerts", status] as const,
  fleetAlertRules: ["fleet", "alert-rules"] as const,
  fleetCertificates: ["fleet", "certificates"] as const,
  fleetRecordings: ["fleet", "recordings"] as const,
  fleetDecommissions: ["fleet", "decommissions"] as const,
  fleetHostKeys: (status?: string) => ["fleet", "host-keys", status ?? "all"] as const,
  fleetAddresses: ["fleet", "addresses"] as const,
  runbooks: (profileId: string) => ["fleet", "runbooks", profileId] as const,
  inventory: (profileId: string) => ["fleet", "inventory", profileId] as const,
  desiredState: (profileId: string) => ["fleet", "desired", profileId] as const,
  observabilityOverview: ["observability", "overview"] as const,
  traces: (params: string) => ["observability", "traces", params] as const,
  trace: (id: string) => ["observability", "trace", id] as const,
  traceStats: ["observability", "trace-stats"] as const,
  timeline: (params: string) => ["observability", "timeline", params] as const,
  correlation: (id: string) => ["observability", "correlation", id] as const,
  slos: ["observability", "slos"] as const,
  anomalies: ["observability", "anomalies"] as const,
  cost: (days: number) => ["observability", "cost", days] as const,
  latency: (hours: number) => ["observability", "latency", hours] as const,
  contention: (days: number) => ["observability", "contention", days] as const,
  savedSearches: ["observability", "saved-searches"] as const,
  alertDeliveries: ["observability", "deliveries"] as const,
  auditIntegrity: ["observability", "audit-integrity"] as const,
  forecast: (horizon: number) => ["observability", "forecast", horizon] as const,
  playback: (id: string) => ["observability", "playback", id] as const,
  deploymentsOverview: ["deployments", "overview"] as const,
  deploymentTargets: (includeArchived: boolean) =>
    ["deployments", "targets", includeArchived] as const,
  deploymentTarget: (id: string) => ["deployments", "targets", id] as const,
  deploymentChannels: (id: string) => ["deployments", "targets", id, "channels"] as const,
  deploymentPresets: ["deployments", "presets"] as const,
  deploymentReleases: (targetId?: string) =>
    ["deployments", "releases", targetId ?? "all"] as const,
  deploymentRelease: (id: string) => ["deployments", "releases", "detail", id] as const,
  deploymentRuns: (targetId?: string) => ["deployments", "runs", targetId ?? "all"] as const,
  deploymentRun: (id: string) => ["deployments", "runs", "detail", id] as const,
  deploymentApprovals: (status?: string) =>
    ["deployments", "approvals", status ?? "all"] as const,
  deploymentLocks: ["deployments", "locks"] as const,
  deploymentSchedules: ["deployments", "schedules"] as const,
  deploymentRollouts: ["deployments", "rollouts"] as const,
  deploymentRollout: (id: string) => ["deployments", "rollouts", id] as const,
  deploymentWebhooks: ["deployments", "webhooks"] as const,
  dataOverview: ["data", "overview"] as const,
  dataBackups: ["data", "backups"] as const,
  dataWal: ["data", "wal"] as const,
  dataRetention: ["data", "retention"] as const,
  dataRetentionRuns: ["data", "retention", "runs"] as const,
  dataArchives: ["data", "archives"] as const,
  dataEvents: (status?: string) => ["data", "events", status ?? "all"] as const,
  dataEventStats: ["data", "events", "stats"] as const,
  dataSubscriptions: ["data", "subscriptions"] as const,
  dataKeys: ["data", "keys"] as const,
  dataWorkspaces: ["data", "workspaces"] as const,
  dataTransfers: ["data", "transfers"] as const,
  dataReplica: ["data", "replica"] as const,
  dataMigrations: ["data", "migrations"] as const,
  dataTables: ["data", "tables"] as const,
  apiVersion: ["developer", "version"] as const,
  plugins: ["developer", "plugins"] as const,
  githubStatus: ["developer", "github"] as const,
  webhookDeliveries: (status?: string) => ["developer", "deliveries", status ?? "all"] as const,
  scaleOverview: ["scale", "overview"] as const,
  scaleJobs: (status?: string) => ["scale", "jobs", status ?? "all"] as const,
  reliabilityStatus: ["reliability", "status"] as const,
  reliabilityRunbooks: ["reliability", "runbooks"] as const,
  ecosystemOverview: ["ecosystem", "overview"] as const,
  ecosystemTemplates: (kind?: string) => ["ecosystem", "templates", kind ?? "all"] as const,
  ecosystemDemo: ["ecosystem", "demo"] as const,
  ecosystemRegistry: ["ecosystem", "registry"] as const,
  ecosystemWalkthroughs: ["ecosystem", "walkthroughs"] as const,
  ecosystemCertification: ["ecosystem", "certification"] as const,
  ecosystemBenchmarks: ["ecosystem", "benchmarks"] as const,
  docsIndex: ["docs", "index"] as const,
  docSearch: (query: string) => ["docs", "search", query] as const,
  docPage: (slug: string) => ["docs", "page", slug] as const,
  aiOverview: ["ai", "overview"] as const,
  aiDecisions: (kind?: string) => ["ai", "decisions", kind ?? "all"] as const,
  integrations: ["integrations", "catalog"] as const,
  integrationDeliveries: (id?: string) => ["integrations", "deliveries", id ?? "all"] as const,
};

export function useHealth() {
  return useQuery({
    queryKey: qk.health,
    queryFn: () => apiGet<HealthInfo>("/api/v1/health"),
    refetchInterval: 15000,
    staleTime: 5000,
  });
}

export function useAnalytics() {
  return useQuery({
    queryKey: qk.analytics,
    queryFn: () => apiGet<AnalyticsSummary>("/api/v1/analytics/summary"),
    refetchInterval: 15000,
  });
}

export function useProfiles() {
  return useQuery({
    queryKey: qk.profiles,
    queryFn: () => apiGet<ServerProfile[]>("/api/v1/profiles"),
  });
}

export function usePublished() {
  return useQuery({
    queryKey: qk.published,
    queryFn: () => apiGet<PublishedServer[]>("/api/v1/servers/published"),
    refetchInterval: 10000,
  });
}

export function useConnections() {
  return useQuery({
    queryKey: qk.connections,
    queryFn: () => apiGet<Connection[]>("/api/v1/connections"),
    refetchInterval: 5000,
  });
}

export function useAgents() {
  return useQuery({
    queryKey: qk.agents,
    queryFn: () => apiGet<Agent[]>("/api/v1/agents"),
    refetchInterval: 15000,
  });
}

export function useAgentMeta() {
  return useQuery({
    queryKey: qk.agentMeta,
    queryFn: () => apiGet<AgentMeta>("/api/v1/agents/meta"),
    staleTime: 60000,
  });
}

export function useApprovals(status?: string) {
  return useQuery({
    queryKey: [...qk.approvals, status ?? "all"] as const,
    queryFn: () =>
      apiGet<Approval[]>(
        `/api/v1/approvals${status ? `?status=${encodeURIComponent(status)}` : ""}`,
      ),
    refetchInterval: 5000,
  });
}

export function useLeases(options?: { status?: string; agentId?: string }) {
  const params = new URLSearchParams();
  if (options?.status) params.set("status", options.status);
  if (options?.agentId) params.set("agent_id", options.agentId);
  const suffix = params.toString() ? `?${params}` : "";
  return useQuery({
    queryKey: [...qk.leases, options?.status ?? "all", options?.agentId ?? "all"] as const,
    queryFn: () => apiGet<Lease[]>(`/api/v1/leases${suffix}`),
    refetchInterval: 8000,
  });
}

export function useAccessRequests(status?: string) {
  return useQuery({
    queryKey: [...qk.access, status ?? "all"] as const,
    queryFn: () =>
      apiGet<AccessRequest[]>(
        `/api/v1/access-requests${status ? `?status=${encodeURIComponent(status)}` : ""}`,
      ),
    refetchInterval: 10000,
  });
}

export function useLeaseQueue(status = "WAITING") {
  return useQuery({
    queryKey: qk.leaseQueue(status),
    queryFn: () =>
      apiGet<QueueEntry[]>(
        `/api/v1/leases/queue${status ? `?status=${encodeURIComponent(status)}` : ""}`,
      ),
    refetchInterval: 5000,
  });
}

export function useReservations() {
  return useQuery({
    queryKey: qk.reservations,
    queryFn: () => apiGet<Reservation[]>("/api/v1/lease-reservations"),
    refetchInterval: 15000,
  });
}

export function useServerPools() {
  return useQuery({
    queryKey: qk.pools,
    queryFn: () => apiGet<ServerPool[]>("/api/v1/server-pools"),
    refetchInterval: 15000,
  });
}

export function useLeaseAnalytics(days = 30) {
  return useQuery({
    queryKey: qk.leaseAnalytics(days),
    queryFn: () => apiGet<LeaseAnalytics>(`/api/v1/leases/analytics?days=${days}`),
    refetchInterval: 30000,
  });
}

export function useLogs(params: {
  limit?: number;
  offset?: number;
  category?: string;
  level?: string;
  search?: string;
  agentId?: string;
}) {
  const search = new URLSearchParams();
  if (params.limit) search.set("limit", String(params.limit));
  if (params.offset) search.set("offset", String(params.offset));
  if (params.category) search.set("category", params.category);
  if (params.level) search.set("level", params.level);
  if (params.search) search.set("search", params.search);
  if (params.agentId) search.set("agent_id", params.agentId);
  const suffix = search.toString();
  return useQuery({
    queryKey: qk.logs(suffix),
    queryFn: () => apiGet<LogQueryResult>(`/api/v1/logs${suffix ? `?${suffix}` : ""}`),
    refetchInterval: 10000,
  });
}

export function useLogCounts() {
  return useQuery({
    queryKey: qk.logCounts,
    queryFn: () =>
      apiGet<{ by_level: Record<string, number>; by_category: Record<string, number> }>(
        "/api/v1/logs/counts?hours=24",
      ),
    refetchInterval: 30000,
  });
}

export function useSettings() {
  return useQuery({
    queryKey: qk.settings,
    queryFn: () => apiGet<AppSettings>("/api/v1/settings"),
  });
}

export function useMcpInfo() {
  return useQuery({
    queryKey: qk.mcp,
    queryFn: () => apiGet<McpInfo>("/api/v1/mcp/info"),
  });
}

export function useArtifacts() {
  return useQuery({
    queryKey: qk.artifacts,
    queryFn: () => apiGet<Artifact[]>("/api/v1/artifacts"),
  });
}

export function useTunnels() {
  return useQuery({
    queryKey: qk.tunnels,
    queryFn: () => apiGet<Tunnel[]>("/api/v1/tunnels"),
    refetchInterval: 15000,
  });
}

export function useWorkflows() {
  return useQuery({
    queryKey: qk.workflows,
    queryFn: () => apiGet<WorkflowSummary[]>("/api/v1/workflows"),
  });
}

export function useWorkflow(id?: string) {
  return useQuery({
    queryKey: qk.workflow(id ?? "none"),
    queryFn: () => apiGet<Workflow>(`/api/v1/workflows/${id}`),
    enabled: Boolean(id),
  });
}

export function useTemplates() {
  return useQuery({
    queryKey: ["templates"],
    queryFn: () => apiGet<WorkflowTemplate[]>("/api/v1/workflows/templates"),
    staleTime: 60000,
  });
}

export function useExecutions(workflowId?: string) {
  return useQuery({
    queryKey: qk.executions(workflowId),
    queryFn: () =>
      apiGet<WorkflowExecution[]>(
        `/api/v1/executions?limit=50${workflowId ? `&workflow_id=${workflowId}` : ""}`,
      ),
    refetchInterval: 5000,
  });
}

export function useExecution(id?: string) {
  return useQuery({
    queryKey: qk.execution(id ?? "none"),
    queryFn: () => apiGet<WorkflowExecution>(`/api/v1/executions/${id}`),
    enabled: Boolean(id),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "RUNNING" || status === "PENDING" ? 1500 : false;
    },
  });
}

export function useHostStats(connectionId?: string, enabled = true) {
  return useQuery({
    queryKey: qk.stats(connectionId ?? "none"),
    queryFn: () => apiGet<HostStats>(`/api/v1/connections/${connectionId}/stats`),
    enabled: Boolean(connectionId) && enabled,
    refetchInterval: 10000,
    retry: false,
  });
}

export function useInvalidateAll() {
  const client = useQueryClient();
  return () => client.invalidateQueries();
}

// ── Workflow automation ──────────────────────────────────────────────────────

export function useWorkflowVersions(workflowId?: string) {
  return useQuery({
    queryKey: qk.workflowVersions(workflowId ?? "none"),
    queryFn: () => apiGet<WorkflowVersion[]>(`/api/v1/workflows/${workflowId}/versions`),
    enabled: Boolean(workflowId),
  });
}

export function useWorkflowTriggers(workflowId?: string) {
  return useQuery({
    queryKey: qk.workflowTriggers(workflowId),
    queryFn: () =>
      apiGet<WorkflowTrigger[]>(
        `/api/v1/workflow-triggers${workflowId ? `?workflow_id=${encodeURIComponent(workflowId)}` : ""}`,
      ),
    refetchInterval: 15000,
  });
}

export function useWorkflowSecrets() {
  return useQuery({
    queryKey: qk.workflowSecrets,
    queryFn: () => apiGet<WorkflowSecret[]>("/api/v1/workflow-secrets"),
  });
}

export function useWorkflowHttpAuth() {
  return useQuery({
    queryKey: qk.workflowHttpAuth,
    queryFn: () => apiGet<WorkflowHttpAuth[]>("/api/v1/workflow-http-auth"),
  });
}

export function useWorkflowSnippets() {
  return useQuery({
    queryKey: qk.workflowSnippets,
    queryFn: () => apiGet<WorkflowSnippet[]>("/api/v1/workflow-snippets"),
  });
}

export function useWorkflowApprovals(executionId?: string) {
  return useQuery({
    queryKey: [...qk.workflowApprovals, executionId ?? "all"] as const,
    queryFn: () =>
      apiGet<WorkflowApproval[]>(
        `/api/v1/workflow-approvals${executionId ? `?execution_id=${encodeURIComponent(executionId)}` : ""}`,
      ),
    refetchInterval: 5000,
  });
}

export function useWorkflowDiff(left?: string, right?: string) {
  return useQuery({
    queryKey: qk.workflowDiff(left ?? "none", right ?? "none"),
    queryFn: () => apiGet<WorkflowDiff>(`/api/v1/executions/${left}/diff/${right}`),
    enabled: Boolean(left && right),
  });
}

// ── Fleet ────────────────────────────────────────────────────────────────────

export function useFleetOverview() {
  return useQuery({
    queryKey: qk.fleetOverview,
    queryFn: () => apiGet<FleetOverview>("/api/v1/fleet/overview"),
    refetchInterval: 15000,
  });
}

export function useFleetHealth(environment?: string) {
  return useQuery({
    queryKey: qk.fleetHealth(environment),
    queryFn: () =>
      apiGet<FleetHealth>(
        `/api/v1/fleet/health${environment ? `?environment=${encodeURIComponent(environment)}` : ""}`,
      ),
    refetchInterval: 20000,
  });
}

export function useFleetGroups() {
  return useQuery({
    queryKey: qk.fleetGroups,
    queryFn: () => apiGet<ServerGroup[]>("/api/v1/fleet/groups"),
    refetchInterval: 30000,
  });
}

export function useFleetImports() {
  return useQuery({
    queryKey: qk.fleetImports,
    queryFn: () => apiGet<FleetImport[]>("/api/v1/fleet/imports"),
  });
}

export function useFleetDiscovery() {
  return useQuery({
    queryKey: qk.fleetDiscovery,
    queryFn: () => apiGet<DiscoveryJob[]>("/api/v1/fleet/discovery"),
    refetchInterval: 8000,
  });
}

export function useFleetBlueprints() {
  return useQuery({
    queryKey: qk.fleetBlueprints,
    queryFn: () => apiGet<ServerBlueprint[]>("/api/v1/fleet/blueprints"),
  });
}

export function useFleetTopology() {
  return useQuery({
    queryKey: qk.fleetTopology,
    queryFn: () => apiGet<FleetTopology>("/api/v1/fleet/topology"),
    refetchInterval: 30000,
  });
}

export function useFleetAlerts(status = "open") {
  return useQuery({
    queryKey: qk.fleetAlerts(status),
    queryFn: () => apiGet<MetricAlert[]>(`/api/v1/fleet/alerts?status=${status}`),
    refetchInterval: 10000,
  });
}

export function useFleetAlertRules() {
  return useQuery({
    queryKey: qk.fleetAlertRules,
    queryFn: () => apiGet<MetricAlertRule[]>("/api/v1/fleet/alert-rules"),
  });
}

export function useFleetCertificates() {
  return useQuery({
    queryKey: qk.fleetCertificates,
    queryFn: () => apiGet<SshCertificate[]>("/api/v1/fleet/certificates"),
  });
}

export function useFleetRecordings() {
  return useQuery({
    queryKey: qk.fleetRecordings,
    queryFn: () => apiGet<SessionRecording[]>("/api/v1/fleet/recordings"),
    refetchInterval: 15000,
  });
}

export function useFleetDecommissions() {
  return useQuery({
    queryKey: qk.fleetDecommissions,
    queryFn: () => apiGet<DecommissionJob[]>("/api/v1/fleet/decommissions"),
    refetchInterval: 10000,
  });
}

export function useFleetHostKeys(status?: string) {
  return useQuery({
    queryKey: qk.fleetHostKeys(status),
    queryFn: () =>
      apiGet<HostKeyRecord[]>(
        `/api/v1/fleet/host-keys${status ? `?status=${encodeURIComponent(status)}` : ""}`,
      ),
  });
}

export function useFleetAddresses() {
  return useQuery({
    queryKey: qk.fleetAddresses,
    queryFn: () => apiGet<AddressChange[]>("/api/v1/fleet/addresses"),
    refetchInterval: 20000,
  });
}

export function useRunbooks(profileId?: string) {
  return useQuery({
    queryKey: qk.runbooks(profileId ?? "none"),
    queryFn: () => apiGet<ServerRunbook[]>(`/api/v1/profiles/${profileId}/runbooks`),
    enabled: Boolean(profileId),
  });
}

export function useLatestInventory(profileId?: string) {
  return useQuery({
    queryKey: qk.inventory(profileId ?? "none"),
    queryFn: () => apiGet<LatestInventory>(`/api/v1/profiles/${profileId}/inventory/latest`),
    enabled: Boolean(profileId),
  });
}

export function useDesiredState(profileId?: string) {
  return useQuery({
    queryKey: qk.desiredState(profileId ?? "none"),
    queryFn: () => apiGet<DesiredState | null>(`/api/v1/profiles/${profileId}/desired-state`),
    enabled: Boolean(profileId),
  });
}

// ── Observability ────────────────────────────────────────────────────────────

export function useObservabilityOverview() {
  return useQuery({
    queryKey: qk.observabilityOverview,
    queryFn: () => apiGet<ObservabilityOverview>("/api/v1/observability/overview"),
    refetchInterval: 15000,
  });
}

export function useTraces(params: {
  limit?: number;
  component?: string;
  status?: string;
  correlation_id?: string;
  agent_id?: string;
}) {
  const search = new URLSearchParams();
  if (params.limit) search.set("limit", String(params.limit));
  if (params.component) search.set("component", params.component);
  if (params.status) search.set("status", params.status);
  if (params.correlation_id) search.set("correlation_id", params.correlation_id);
  if (params.agent_id) search.set("agent_id", params.agent_id);
  const suffix = search.toString();
  return useQuery({
    queryKey: qk.traces(suffix),
    queryFn: () => apiGet<TraceSummary[]>(`/api/v1/observability/traces${suffix ? `?${suffix}` : ""}`),
    refetchInterval: 15000,
  });
}

export function useTrace(traceId?: string) {
  return useQuery({
    queryKey: qk.trace(traceId ?? "none"),
    queryFn: () => apiGet<TraceDetail>(`/api/v1/observability/traces/${traceId}`),
    enabled: Boolean(traceId),
  });
}

export function useTraceStats() {
  return useQuery({
    queryKey: qk.traceStats,
    queryFn: () => apiGet<TraceStats>("/api/v1/observability/trace-stats?hours=24"),
    refetchInterval: 30000,
  });
}

export function useTimeline(params: {
  published_server_id?: string;
  correlation_id?: string;
  limit?: number;
}) {
  const search = new URLSearchParams();
  if (params.published_server_id) search.set("published_server_id", params.published_server_id);
  if (params.correlation_id) search.set("correlation_id", params.correlation_id);
  if (params.limit) search.set("limit", String(params.limit));
  const suffix = search.toString();
  return useQuery({
    queryKey: qk.timeline(suffix),
    queryFn: () => apiGet<IncidentTimeline>(`/api/v1/observability/timeline${suffix ? `?${suffix}` : ""}`),
    refetchInterval: 15000,
  });
}

export function useCorrelation(correlationId?: string) {
  return useQuery({
    queryKey: qk.correlation(correlationId ?? "none"),
    queryFn: () => apiGet<CorrelationResult>(`/api/v1/observability/correlation/${correlationId}`),
    enabled: Boolean(correlationId),
  });
}

export function useServiceObjectives() {
  return useQuery({
    queryKey: qk.slos,
    queryFn: () => apiGet<ServiceObjective[]>("/api/v1/observability/slos"),
    refetchInterval: 20000,
  });
}

export function useAnomalies() {
  return useQuery({
    queryKey: qk.anomalies,
    queryFn: () => apiGet<AnomalyResult>("/api/v1/observability/anomalies"),
    refetchInterval: 30000,
  });
}

export function useCostAttribution(days = 30) {
  return useQuery({
    queryKey: qk.cost(days),
    queryFn: () => apiGet<CostAttribution>(`/api/v1/observability/cost?days=${days}`),
    refetchInterval: 60000,
  });
}

export function useLatencyReport(hours = 24) {
  return useQuery({
    queryKey: qk.latency(hours),
    queryFn: () => apiGet<LatencyReport>(`/api/v1/observability/latency?hours=${hours}`),
    refetchInterval: 30000,
  });
}

export function useContentionReport(days = 30) {
  return useQuery({
    queryKey: qk.contention(days),
    queryFn: () => apiGet<ContentionReport>(`/api/v1/observability/contention?days=${days}`),
    refetchInterval: 30000,
  });
}

export function useSavedSearches() {
  return useQuery({
    queryKey: qk.savedSearches,
    queryFn: () => apiGet<SavedSearch[]>("/api/v1/observability/saved-searches"),
  });
}

export function useAlertDeliveries(status?: string) {
  return useQuery({
    queryKey: [...qk.alertDeliveries, status ?? "all"] as const,
    queryFn: () =>
      apiGet<AlertDelivery[]>(
        `/api/v1/observability/alerts/deliveries?limit=100${status ? `&status=${status}` : ""}`,
      ),
    refetchInterval: 20000,
  });
}

export function useAuditIntegrity(enabled = false) {
  return useQuery({
    queryKey: qk.auditIntegrity,
    queryFn: () => apiGet<AuditIntegrity>("/api/v1/observability/audit/integrity"),
    enabled,
    staleTime: 5000,
  });
}

export function useForecast(horizonDays = 7) {
  return useQuery({
    queryKey: qk.forecast(horizonDays),
    queryFn: () => apiGet<ForecastReport>(`/api/v1/observability/forecast?horizon_days=${horizonDays}`),
    refetchInterval: 60000,
  });
}

export function useRecordingPlayback(recordingId?: string) {
  return useQuery({
    queryKey: qk.playback(recordingId ?? "none"),
    queryFn: () =>
      apiGet<RecordingPlayback>(`/api/v1/observability/recordings/${recordingId}/playback`),
    enabled: Boolean(recordingId),
  });
}

// ---------------------------------------------------------------------------
// Deployments
// ---------------------------------------------------------------------------

export function useDeploymentOverview() {
  return useQuery({
    queryKey: qk.deploymentsOverview,
    queryFn: () => apiGet<DeploymentOverview>("/api/v1/deployments/overview"),
    refetchInterval: 15000,
  });
}

export function useDeploymentTargets(includeArchived = false) {
  return useQuery({
    queryKey: qk.deploymentTargets(includeArchived),
    queryFn: () =>
      apiGet<DeploymentTarget[]>(
        `/api/v1/deployments/targets?include_archived=${includeArchived ? "true" : "false"}`,
      ),
    refetchInterval: 20000,
  });
}

export function useDeploymentTarget(id?: string) {
  return useQuery({
    queryKey: qk.deploymentTarget(id ?? "none"),
    queryFn: () => apiGet<DeploymentTarget>(`/api/v1/deployments/targets/${id}`),
    enabled: Boolean(id),
  });
}

export function useDeploymentChannels(targetId?: string) {
  return useQuery({
    queryKey: qk.deploymentChannels(targetId ?? "none"),
    queryFn: () => apiGet<DeploymentChannel[]>(`/api/v1/deployments/targets/${targetId}/channels`),
    enabled: Boolean(targetId),
  });
}

export function useDeploymentPresets() {
  return useQuery({
    queryKey: qk.deploymentPresets,
    queryFn: () => apiGet<DeploymentPreset[]>("/api/v1/deployments/presets"),
    staleTime: 60000,
  });
}

export function useDeploymentReleases(targetId?: string) {
  return useQuery({
    queryKey: qk.deploymentReleases(targetId),
    queryFn: () =>
      apiGet<DeploymentRelease[]>(
        `/api/v1/deployments/releases?limit=100${targetId ? `&target_id=${targetId}` : ""}`,
      ),
    refetchInterval: 20000,
  });
}

export function useDeploymentRelease(releaseId?: string) {
  return useQuery({
    queryKey: qk.deploymentRelease(releaseId ?? "none"),
    queryFn: () => apiGet<DeploymentRelease>(`/api/v1/deployments/releases/${releaseId}`),
    enabled: Boolean(releaseId),
  });
}

export function useDeploymentRuns(targetId?: string) {
  return useQuery({
    queryKey: qk.deploymentRuns(targetId),
    queryFn: () =>
      apiGet<DeploymentRun[]>(
        `/api/v1/deployments/runs?limit=100${targetId ? `&target_id=${targetId}` : ""}`,
      ),
    refetchInterval: 8000,
  });
}

export function useDeploymentRun(runId?: string) {
  return useQuery({
    queryKey: qk.deploymentRun(runId ?? "none"),
    queryFn: () => apiGet<DeploymentRun>(`/api/v1/deployments/runs/${runId}`),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && ["SUCCEEDED", "FAILED", "ROLLED_BACK", "CANCELLED"].includes(status)
        ? false
        : 2500;
    },
  });
}

export function useDeploymentApprovals(status?: string) {
  return useQuery({
    queryKey: qk.deploymentApprovals(status),
    queryFn: () =>
      apiGet<DeploymentApproval[]>(
        `/api/v1/deployments/approvals${status ? `?status=${status}` : ""}`,
      ),
    refetchInterval: 10000,
  });
}

export function useDeploymentLocks() {
  return useQuery({
    queryKey: qk.deploymentLocks,
    queryFn: () => apiGet<DeploymentLock[]>("/api/v1/deployments/locks"),
    refetchInterval: 20000,
  });
}

export function useDeploymentSchedules() {
  return useQuery({
    queryKey: qk.deploymentSchedules,
    queryFn: () => apiGet<DeploymentSchedule[]>("/api/v1/deployments/schedules"),
    refetchInterval: 30000,
  });
}

export function useDeploymentRollouts() {
  return useQuery({
    queryKey: qk.deploymentRollouts,
    queryFn: () => apiGet<DeploymentRollout[]>("/api/v1/deployments/rollouts"),
    refetchInterval: 10000,
  });
}

export function useDeploymentRollout(id?: string) {
  return useQuery({
    queryKey: qk.deploymentRollout(id ?? "none"),
    queryFn: () => apiGet<DeploymentRollout>(`/api/v1/deployments/rollouts/${id}`),
    enabled: Boolean(id),
    refetchInterval: 5000,
  });
}

export function useDeploymentWebhooks() {
  return useQuery({
    queryKey: qk.deploymentWebhooks,
    queryFn: () => apiGet<DeploymentWebhook[]>("/api/v1/deployments/webhooks"),
  });
}

// ---------------------------------------------------------------------------
// Data platform (DAT-01..DAT-12)
// ---------------------------------------------------------------------------

export function useDataOverview() {
  return useQuery({
    queryKey: qk.dataOverview,
    queryFn: () => apiGet<DataOverview>("/api/v1/data/overview"),
    refetchInterval: 20000,
  });
}

export function useDataBackups() {
  return useQuery({
    queryKey: qk.dataBackups,
    queryFn: () => apiGet<DataBackup[]>("/api/v1/data/backups?limit=100"),
    refetchInterval: 15000,
  });
}

export function useWalArchives() {
  return useQuery({
    queryKey: qk.dataWal,
    queryFn: () => apiGet<WalArchive[]>("/api/v1/data/wal?limit=100"),
    refetchInterval: 15000,
  });
}

export function useRetentionPolicies() {
  return useQuery({
    queryKey: qk.dataRetention,
    queryFn: () => apiGet<RetentionPolicy[]>("/api/v1/data/retention"),
  });
}

export function useRetentionRuns() {
  return useQuery({
    queryKey: qk.dataRetentionRuns,
    queryFn: () => apiGet<RetentionRun[]>("/api/v1/data/retention/runs?limit=50"),
    refetchInterval: 20000,
  });
}

export function useArchives() {
  return useQuery({
    queryKey: qk.dataArchives,
    queryFn: () => apiGet<ArchiveBundle[]>("/api/v1/data/archives?limit=100"),
    refetchInterval: 20000,
  });
}

export function useDomainEvents(status?: string) {
  return useQuery({
    queryKey: qk.dataEvents(status),
    queryFn: () =>
      apiGet<DomainEvent[]>(`/api/v1/data/events?limit=100${status ? `&status=${status}` : ""}`),
    refetchInterval: 10000,
  });
}

export function useOutboxStats() {
  return useQuery({
    queryKey: qk.dataEventStats,
    queryFn: () => apiGet<OutboxStats>("/api/v1/data/events/stats"),
    refetchInterval: 10000,
  });
}

export function useEventSubscriptions() {
  return useQuery({
    queryKey: qk.dataSubscriptions,
    queryFn: () => apiGet<EventSubscription[]>("/api/v1/data/subscriptions"),
  });
}

export function useKeyStatus() {
  return useQuery({
    queryKey: qk.dataKeys,
    queryFn: () => apiGet<KeyStatus>("/api/v1/data/keys"),
    refetchInterval: 30000,
  });
}

export function useWorkspaces() {
  return useQuery({
    queryKey: qk.dataWorkspaces,
    queryFn: () => apiGet<Workspace[]>("/api/v1/data/workspaces"),
    refetchInterval: 15000,
  });
}

export function useDataTransfers() {
  return useQuery({
    queryKey: qk.dataTransfers,
    queryFn: () => apiGet<DataTransfer[]>("/api/v1/data/transfers?limit=100"),
    refetchInterval: 20000,
  });
}

export function useReplicaStatus() {
  return useQuery({
    queryKey: qk.dataReplica,
    queryFn: () => apiGet<ReplicaStatus>("/api/v1/data/replica"),
    refetchInterval: 20000,
  });
}

export function useMigrations() {
  return useQuery({
    queryKey: qk.dataMigrations,
    queryFn: () => apiGet<MigrationInfo>("/api/v1/data/migrations"),
  });
}

export function useDataTables() {
  return useQuery({
    queryKey: qk.dataTables,
    queryFn: () => apiGet<DataTableStat[]>("/api/v1/data/tables"),
    refetchInterval: 30000,
  });
}

// ---------------------------------------------------------------------------
// Developer platform (DEV-01..DEV-16)
// ---------------------------------------------------------------------------

export function useApiVersion() {
  return useQuery({
    queryKey: qk.apiVersion,
    queryFn: () => apiGet<ApiVersionInfo>("/api/v1/version"),
    staleTime: 60000,
  });
}

export function usePlugins() {
  return useQuery({
    queryKey: qk.plugins,
    queryFn: () => apiGet<PluginStatus>("/api/v1/plugins"),
    refetchInterval: 30000,
  });
}

export function useGitHubStatus() {
  return useQuery({
    queryKey: qk.githubStatus,
    queryFn: () => apiGet<GitHubStatus>("/api/v1/integrations/github"),
    refetchInterval: 30000,
  });
}

export function useReliabilityStatus() {
  return useQuery({
    queryKey: qk.reliabilityStatus,
    queryFn: () => apiGet<ReliabilityStatus>("/api/v1/reliability/status"),
    refetchInterval: 20000,
  });
}

export function useReliabilityRunbooks() {
  return useQuery({
    queryKey: qk.reliabilityRunbooks,
    queryFn: () => apiGet<ReliabilityRunbook[]>("/api/v1/reliability/runbooks"),
    staleTime: 60000,
  });
}

export function useEcosystemOverview() {
  return useQuery({
    queryKey: qk.ecosystemOverview,
    queryFn: () => apiGet<EcosystemOverview>("/api/v1/ecosystem/overview"),
    refetchInterval: 30000,
  });
}

export function useEcosystemTemplates(kind?: string) {
  return useQuery({
    queryKey: qk.ecosystemTemplates(kind),
    queryFn: () =>
      apiGet<EcosystemTemplate[]>(`/api/v1/ecosystem/templates${kind ? `?kind=${kind}` : ""}`),
    staleTime: 60000,
  });
}

export function useDemoStatus() {
  return useQuery({
    queryKey: qk.ecosystemDemo,
    queryFn: () => apiGet<DemoStatus>("/api/v1/ecosystem/demo"),
    refetchInterval: 15000,
  });
}

export function useEcosystemRegistry() {
  return useQuery({
    queryKey: qk.ecosystemRegistry,
    queryFn: () => apiGet<RegistryEntry[]>("/api/v1/ecosystem/registry"),
    staleTime: 30000,
  });
}

export function useWalkthroughs() {
  return useQuery({
    queryKey: qk.ecosystemWalkthroughs,
    queryFn: () => apiGet<Walkthrough[]>("/api/v1/ecosystem/walkthroughs"),
    staleTime: 60000,
  });
}

export function useCertification() {
  return useQuery({
    queryKey: qk.ecosystemCertification,
    queryFn: () => apiGet<Certification>("/api/v1/ecosystem/certification"),
    staleTime: 300000,
  });
}

export function useBenchmarks() {
  return useQuery({
    queryKey: qk.ecosystemBenchmarks,
    queryFn: () => apiGet<BenchmarkResult>("/api/v1/ecosystem/benchmarks"),
    staleTime: 60000,
  });
}

export function useDocsIndex() {
  return useQuery({
    queryKey: qk.docsIndex,
    queryFn: () => apiGet<DocEntry[]>("/api/v1/ecosystem/docs"),
    staleTime: 120000,
  });
}

export function useDocSearch(query: string) {
  return useQuery({
    queryKey: qk.docSearch(query),
    queryFn: () =>
      apiGet<Array<{ slug: string; title: string; score: number; snippet: string }>>(
        `/api/v1/ecosystem/docs/search?q=${encodeURIComponent(query)}`,
      ),
    enabled: query.trim().length > 0,
  });
}

export function useDocPage(slug: string | null) {
  return useQuery({
    queryKey: qk.docPage(slug ?? ""),
    queryFn: () => apiGet<DocPage>(`/api/v1/ecosystem/docs/${encodeURIComponent(slug ?? "")}`),
    enabled: Boolean(slug),
  });
}

export function useScaleOverview() {
  return useQuery({
    queryKey: qk.scaleOverview,
    queryFn: () => apiGet<ScaleOverview>("/api/v1/scale/overview"),
    refetchInterval: 15000,
  });
}

export function useScaleJobs(status?: string) {
  return useQuery({
    queryKey: qk.scaleJobs(status),
    queryFn: () =>
      apiGet<BackgroundJob[]>(`/api/v1/scale/jobs?limit=100${status ? `&status=${status}` : ""}`),
    refetchInterval: 10000,
  });
}

export function useAIOverview() {
  return useQuery({
    queryKey: qk.aiOverview,
    queryFn: () => apiGet<AIOverview>("/api/v1/ai/overview"),
    refetchInterval: 30000,
  });
}

export function useAIDecisions(kind?: string) {
  return useQuery({
    queryKey: qk.aiDecisions(kind),
    queryFn: () =>
      apiGet<AIDecision[]>(`/api/v1/ai/decisions?limit=100${kind ? `&kind=${kind}` : ""}`),
    refetchInterval: 20000,
  });
}

export function useIntegrations() {
  return useQuery({
    queryKey: qk.integrations,
    queryFn: () => apiGet<IntegrationInfo[]>("/api/v1/integrations"),
    refetchInterval: 20000,
  });
}

export function useIntegrationDeliveries(integrationId?: string) {
  return useQuery({
    queryKey: qk.integrationDeliveries(integrationId),
    queryFn: () =>
      apiGet<IntegrationDelivery[]>(
        `/api/v1/integrations/deliveries?limit=100${integrationId ? `&integration_id=${integrationId}` : ""}`,
      ),
    refetchInterval: 15000,
  });
}

export function useWebhookDeliveries(status?: string) {
  return useQuery({
    queryKey: qk.webhookDeliveries(status),
    queryFn: () =>
      apiGet<WebhookDelivery[]>(
        `/api/v1/data/deliveries?limit=100${status ? `&status=${status}` : ""}`,
      ),
    refetchInterval: 15000,
  });
}
