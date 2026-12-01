"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import type {
  AccessRequest,
  Agent,
  AgentMeta,
  AnalyticsSummary,
  AppSettings,
  Approval,
  Artifact,
  Connection,
  HealthInfo,
  HostStats,
  Lease,
  LeaseAnalytics,
  LogQueryResult,
  McpInfo,
  PublishedServer,
  QueueEntry,
  Reservation,
  ServerPool,
  ServerProfile,
  Tunnel,
  Workflow,
  WorkflowExecution,
  WorkflowSummary,
  WorkflowTemplate,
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
  stats: (connectionId: string) => ["stats", connectionId] as const,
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
