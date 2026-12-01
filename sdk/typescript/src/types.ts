export interface SessionBootstrap {
  token: string;
  app_version?: string;
  data_dir?: string;
  [key: string]: unknown;
}

export interface HealthInfo {
  status: string;
  version: string;
  uptime_sec: number;
  database: boolean;
  [key: string]: unknown;
}

export interface Profile {
  id: string;
  display_name: string;
  hostname: string;
  port: number;
  username: string;
  environment?: string;
  [key: string]: unknown;
}

export interface PublishedServer {
  id: string;
  alias: string;
  status: string;
  profile_id: string;
  [key: string]: unknown;
}

export interface Agent {
  id: string;
  name: string;
  status: string;
  profile: string;
  scopes: string[];
  api_key?: string;
  [key: string]: unknown;
}

export interface Lease {
  id: string;
  status: string;
  mode?: string;
  published_server_id?: string;
  expires_at?: string;
  [key: string]: unknown;
}

export interface Workflow {
  id: string;
  name: string;
  published?: boolean;
  [key: string]: unknown;
}

export interface WorkflowExecution {
  id: string;
  workflow_id: string;
  status: string;
  [key: string]: unknown;
}

export interface DeploymentTarget {
  id: string;
  name: string;
  app_name: string;
  stack: string;
  [key: string]: unknown;
}

export interface DeploymentRelease {
  id: string;
  release_id: string;
  app_name: string;
  status: string;
  [key: string]: unknown;
}

export interface DataOverview {
  database: Record<string, unknown>;
  schema: Record<string, unknown>;
  backups: Record<string, unknown>;
  events: Record<string, unknown>;
  [key: string]: unknown;
}

export interface DomainEvent {
  id: string;
  event_type: string;
  status: string;
  attempts: number;
  [key: string]: unknown;
}

export interface RequestOptions {
  idempotencyKey?: string;
  signal?: AbortSignal;
}
