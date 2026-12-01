import { ServerMindError, TransportError, errorFromResponse } from "./errors";
import type {
  Agent,
  DataOverview,
  DeploymentRelease,
  DeploymentTarget,
  DomainEvent,
  HealthInfo,
  Lease,
  Profile,
  PublishedServer,
  RequestOptions,
  SessionBootstrap,
  Workflow,
  WorkflowExecution,
} from "./types";

export interface ClientOptions {
  baseUrl?: string;
  token?: string;
  timeoutMs?: number;
  retries?: number;
  fetchImpl?: typeof fetch;
}

export class AgentClient {
  readonly baseUrl: string;
  private readonly apiKey: string;
  private readonly timeoutMs: number;
  private readonly fetchImpl: typeof fetch;

  constructor(apiKey: string, options: Omit<ClientOptions, "token"> = {}) {
    this.baseUrl = (options.baseUrl ?? "http://127.0.0.1:47831").replace(/\/$/, "");
    this.apiKey = apiKey;
    this.timeoutMs = options.timeoutMs ?? 60_000;
    this.fetchImpl = options.fetchImpl ?? fetch;
  }

  async call<T = Record<string, unknown>>(method: string, args: Record<string, unknown> = {}): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    try {
      const response = await this.fetchImpl(`${this.baseUrl}/api/v1/agent/ops`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${this.apiKey}`,
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({ method, args }),
        signal: controller.signal,
      });
      const text = await response.text();
      const payload = text ? JSON.parse(text) : null;
      if (!response.ok) throw errorFromResponse(response.status, payload);
      return payload as T;
    } finally {
      clearTimeout(timer);
    }
  }

  capabilities(): Promise<Record<string, unknown>> {
    return this.call("get_capabilities");
  }

  async listServers(): Promise<Record<string, unknown>[]> {
    const result = await this.call<{ servers?: Record<string, unknown>[] }>("list_servers");
    return result.servers ?? [];
  }

  claimServer(server: string, ttlSeconds = 900): Promise<Record<string, unknown>> {
    return this.call("claim_server", { server, ttl_seconds: ttlSeconds });
  }

  releaseLease(leaseId: string): Promise<Record<string, unknown>> {
    return this.call("release_lease", { lease_id: leaseId });
  }

  executeCommand(
    leaseId: string,
    command: string,
    options: { dryRun?: boolean; timeoutSec?: number } = {},
  ): Promise<Record<string, unknown>> {
    return this.call("execute_command", {
      lease_id: leaseId,
      command,
      dry_run: options.dryRun ?? false,
      timeout_sec: options.timeoutSec,
    });
  }
}

export class ServerMindClient {
  readonly baseUrl: string;
  token?: string;
  private readonly timeoutMs: number;
  private readonly retries: number;
  private readonly fetchImpl: typeof fetch;

  constructor(options: ClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? "http://127.0.0.1:47831").replace(/\/$/, "");
    this.token = options.token;
    this.timeoutMs = options.timeoutMs ?? 30_000;
    this.retries = Math.max(0, options.retries ?? 2);
    this.fetchImpl = options.fetchImpl ?? fetch;
  }

  async session(): Promise<SessionBootstrap> {
    return this.request<SessionBootstrap>("GET", "/api/v1/auth/session", { authenticated: false });
  }

  private async ensureToken(): Promise<string> {
    if (!this.token) {
      const session = await this.session();
      this.token = session.token;
    }
    if (!this.token) throw new ServerMindError("Could not obtain an operator token");
    return this.token;
  }

  private async request<T>(
    method: string,
    path: string,
    options: {
      body?: unknown;
      params?: Record<string, unknown>;
      idempotencyKey?: string;
      authenticated?: boolean;
      signal?: AbortSignal;
    } = {},
  ): Promise<T> {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(options.params ?? {})) {
      if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
    }
    const query = params.toString();
    const url = `${this.baseUrl}${path}${query ? `?${query}` : ""}`;
    const headers: Record<string, string> = { Accept: "application/json" };
    if (options.authenticated !== false) headers.Authorization = `Bearer ${await this.ensureToken()}`;
    if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
    if (options.body !== undefined) headers["Content-Type"] = "application/json";

    let lastError: unknown;
    for (let attempt = 0; attempt <= this.retries; attempt += 1) {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), this.timeoutMs);
      try {
        const response = await this.fetchImpl(url, {
          method,
          headers,
          body: options.body === undefined ? undefined : JSON.stringify(options.body),
          signal: options.signal ?? controller.signal,
        });
        if ([429, 500, 502, 503, 504].includes(response.status) && attempt < this.retries) {
          await new Promise((resolve) => setTimeout(resolve, 400 * 2 ** attempt));
          continue;
        }
        if (response.status === 204) return undefined as T;
        const text = await response.text();
        const payload = text ? JSON.parse(text) : null;
        if (!response.ok) throw errorFromResponse(response.status, payload);
        return payload as T;
      } catch (error) {
        if (error instanceof ServerMindError) throw error;
        lastError = error;
        if (attempt >= this.retries) throw new TransportError(String(error));
        await new Promise((resolve) => setTimeout(resolve, 400 * 2 ** attempt));
      } finally {
        clearTimeout(timeout);
      }
    }
    throw new TransportError(String(lastError ?? "request failed"));
  }

  private get<T>(path: string, params?: Record<string, unknown>): Promise<T> {
    return this.request<T>("GET", path, { params });
  }

  private post<T>(path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
    return this.request<T>("POST", path, {
      body,
      idempotencyKey: options.idempotencyKey,
      signal: options.signal,
    });
  }

  health(): Promise<HealthInfo> {
    return this.request<HealthInfo>("GET", "/api/v1/health", { authenticated: false });
  }

  analytics(): Promise<Record<string, unknown>> {
    return this.get("/api/v1/analytics/summary");
  }

  settings(): Promise<Record<string, unknown>> {
    return this.get("/api/v1/settings");
  }

  updateSettings(values: Record<string, unknown>): Promise<Record<string, unknown>> {
    return this.request("PUT", "/api/v1/settings", { body: values });
  }

  listProfiles(): Promise<Profile[]> {
    return this.get("/api/v1/profiles");
  }

  createProfile(payload: Record<string, unknown>, options?: RequestOptions): Promise<Profile> {
    return this.post("/api/v1/profiles", payload, options);
  }

  listPublished(): Promise<PublishedServer[]> {
    return this.get("/api/v1/servers/published");
  }

  publishServer(payload: Record<string, unknown>, options?: RequestOptions): Promise<PublishedServer> {
    return this.post("/api/v1/servers/published", payload, options);
  }

  listAgents(): Promise<Agent[]> {
    return this.get("/api/v1/agents");
  }

  createAgent(payload: Record<string, unknown>, options?: RequestOptions): Promise<Agent> {
    return this.post("/api/v1/agents", payload, options);
  }

  async revokeAgent(agentId: string): Promise<Record<string, unknown>> {
    return this.post(`/api/v1/agents/${agentId}/revoke`);
  }

  listLeases(params?: { status?: string }): Promise<Lease[]> {
    return this.get("/api/v1/leases", params);
  }

  claimLease(
    server: string,
    options: { ttlSeconds?: number; mode?: string; capabilities?: string[]; idempotencyKey?: string } = {},
  ): Promise<Lease> {
    return this.post(
      "/api/v1/leases/claim",
      {
        server,
        ttl_seconds: options.ttlSeconds,
        mode: options.mode ?? "EXCLUSIVE",
        capabilities: options.capabilities,
      },
      { idempotencyKey: options.idempotencyKey },
    );
  }

  releaseLease(leaseId: string): Promise<Record<string, unknown>> {
    return this.post(`/api/v1/leases/${leaseId}/release`);
  }

  renewLease(leaseId: string, ttlSeconds?: number): Promise<Lease> {
    return this.post(`/api/v1/leases/${leaseId}/renew`, { ttl_seconds: ttlSeconds });
  }

  listWorkflows(): Promise<Workflow[]> {
    return this.get("/api/v1/workflows");
  }

  runWorkflow(
    workflowId: string,
    options: { inputs?: Record<string, unknown>; target?: string; dryRun?: boolean; idempotencyKey?: string } = {},
  ): Promise<WorkflowExecution> {
    return this.post(
      `/api/v1/workflows/${workflowId}/run`,
      { inputs: options.inputs ?? {}, target: options.target, dry_run: options.dryRun ?? false },
      { idempotencyKey: options.idempotencyKey },
    );
  }

  listExecutions(workflowId?: string): Promise<WorkflowExecution[]> {
    return this.get("/api/v1/workflows/executions", { workflow_id: workflowId });
  }

  deploymentOverview(): Promise<Record<string, unknown>> {
    return this.get("/api/v1/deployments/overview");
  }

  listDeployTargets(): Promise<DeploymentTarget[]> {
    return this.get("/api/v1/deployments/targets");
  }

  listReleases(): Promise<DeploymentRelease[]> {
    return this.get("/api/v1/deployments/releases");
  }

  startDeployment(payload: Record<string, unknown>, options?: RequestOptions): Promise<Record<string, unknown>> {
    return this.post("/api/v1/deployments/run", payload, options);
  }

  rollbackDeployment(targetId: string, releaseId: string): Promise<Record<string, unknown>> {
    return this.post(`/api/v1/deployments/targets/${targetId}/rollback`, { release_id: releaseId });
  }

  traces(params?: { correlationId?: string; limit?: number }): Promise<Record<string, unknown>[]> {
    return this.get("/api/v1/observability/traces", {
      correlation_id: params?.correlationId,
      limit: params?.limit ?? 50,
    });
  }

  dataOverview(): Promise<DataOverview> {
    return this.get("/api/v1/data/overview");
  }

  listBackups(): Promise<Record<string, unknown>[]> {
    return this.get("/api/v1/data/backups");
  }

  createBackup(note?: string): Promise<Record<string, unknown>> {
    return this.post("/api/v1/data/backups", { kind: "sdk", note });
  }

  listEvents(status?: string): Promise<DomainEvent[]> {
    return this.get("/api/v1/data/events", { status });
  }

  listWorkspaces(): Promise<Record<string, unknown>[]> {
    return this.get("/api/v1/data/workspaces");
  }

  replicaStatus(): Promise<Record<string, unknown>> {
    return this.get("/api/v1/data/replica");
  }

  aiOverview(): Promise<Record<string, unknown>> {
    return this.get("/api/v1/ai/overview");
  }

  aiExplain(command: string): Promise<Record<string, unknown>> {
    return this.post("/api/v1/ai/explain", { command });
  }

  aiDraftWorkflow(prompt: string, save = false): Promise<Record<string, unknown>> {
    return this.post("/api/v1/ai/workflows/draft", { prompt, save });
  }

  aiTriage(hours = 24): Promise<Record<string, unknown>> {
    return this.get("/api/v1/ai/triage", { hours });
  }

  aiSearch(query: string, limit = 20): Promise<Record<string, unknown>> {
    return this.get("/api/v1/ai/search", { q: query, limit });
  }

  aiDeployRisk(releaseId: string, targetId: string): Promise<Record<string, unknown>> {
    return this.get("/api/v1/ai/deploy-risk", { release_id: releaseId, target_id: targetId });
  }

  aiDecisions(kind?: string, limit = 50): Promise<Record<string, unknown>[]> {
    return this.get("/api/v1/ai/decisions", { kind, limit });
  }
}
