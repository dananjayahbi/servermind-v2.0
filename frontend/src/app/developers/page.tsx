"use client";

import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Braces,
  Boxes,
  Code2,
  Database,
  GitBranch,
  Globe2,
  Plug,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  TerminalSquare,
  Webhook,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/input";
import { Switch, Tabs } from "@/components/ui/controls";
import { CopyButton } from "@/components/ui/copy-button";
import { ListSkeleton, TableSkeleton } from "@/components/ui/skeleton";
import { useApiVersion, useGitHubStatus, usePlugins, useWebhookDeliveries } from "@/lib/queries";
import { apiPost, apiPut } from "@/lib/api";
import { errorMessage, relative } from "@/lib/utils";

const TABS = [
  { value: "overview", label: "Overview" },
  { value: "sdks", label: "SDKs & CLI" },
  { value: "plugins", label: "Plugins" },
  { value: "webhooks", label: "Webhooks" },
  { value: "integrations", label: "GitHub" },
  { value: "sandbox", label: "Sandbox" },
];

const PYTHON_SNIPPET = `from servermind_sdk import ServerMindClient

with ServerMindClient("http://127.0.0.1:47831") as client:
    print(client.health()["status"])
    lease = client.claim_lease("sandbox-1", ttl_seconds=900)
    try:
        print(client.list_leases(status="ACTIVE"))
    finally:
        client.release_lease(lease["id"])`;

const TS_SNIPPET = `import { ServerMindClient } from "@servermind/sdk";

const client = new ServerMindClient({ baseUrl: "http://127.0.0.1:47831" });
const lease = await client.claimLease("sandbox-1", { ttlSeconds: 900 });
try {
  console.log(await client.listLeases({ status: "ACTIVE" }));
} finally {
  await client.releaseLease(lease.id);
}`;

function tone(status?: string) {
  const value = (status || "").toUpperCase();
  if (["DELIVERED", "SUCCEEDED", "READY", "ACTIVE", "STABLE"].includes(value)) return "mint" as const;
  if (["FAILED", "DEAD", "ERROR"].includes(value)) return "danger" as const;
  if (["PENDING", "PARTIAL", "RETIRED"].includes(value)) return "amber" as const;
  return "muted" as const;
}

export default function DevelopersPage() {
  const [tab, setTab] = useState("overview");
  const [deliveryStatus, setDeliveryStatus] = useState("");
  const [githubForm, setGithubForm] = useState({
    enabled: false,
    app_id: "",
    webhook_secret: "",
    private_key_secret: "",
    map: "{}",
  });
  const version = useApiVersion();
  const plugins = usePlugins();
  const deliveries = useWebhookDeliveries(deliveryStatus || undefined);
  const github = useGitHubStatus();
  const client = useQueryClient();

  useEffect(() => {
    if (!github.data) return;
    setGithubForm({
      enabled: github.data.enabled,
      app_id: github.data.app_id,
      webhook_secret: github.data.webhook_secret_secret,
      private_key_secret: github.data.private_key_secret,
      map: JSON.stringify(github.data.workflow_map ?? {}, null, 2),
    });
  }, [github.data]);

  const action = useMutation({
    mutationFn: async ({ path, body }: { path: string; body?: unknown }) => apiPost(path, body),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["developer"] });
      toast.success("Developer action completed");
    },
    onError: (error) => toast.error("Action failed", { description: errorMessage(error) }),
  });

  const saveGithub = useMutation({
    mutationFn: async () => {
      let map: Record<string, unknown> = {};
      try {
        map = JSON.parse(githubForm.map || "{}") as Record<string, unknown>;
      } catch {
        throw new Error("Workflow map must be valid JSON");
      }
      return apiPut("/api/v1/settings", {
        github_enabled: githubForm.enabled,
        github_app_id: githubForm.app_id,
        github_webhook_secret_secret: githubForm.webhook_secret,
        github_private_key_secret: githubForm.private_key_secret,
        github_workflow_map: map,
      });
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["developer"] });
      toast.success("GitHub integration saved");
    },
    onError: (error) => toast.error("Could not save GitHub integration", { description: errorMessage(error) }),
  });

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Developer platform"
        title="Build on ServerMind"
        description="SDKs, plugins, custom workflow nodes, MCP tools, signed webhooks, GitHub, and a local sandbox."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => action.mutate({ path: "/api/v1/plugins/reload" })}>
              <RefreshCw size={14} /> Reload plugins
            </Button>
            <Button size="sm" onClick={() => setTab("sdks")}>
              <Code2 size={14} /> Quickstart
            </Button>
          </div>
        }
        meta={
          <>
            <Badge tone={tone(version.data?.status)}>API v{version.data?.api_version ?? "1"}</Badge>
            <Badge tone="teal">catalog {version.data?.catalog_version ?? "—"}</Badge>
            <Badge tone="muted">SDK {version.data?.minimum_sdk_version ?? "1.0.0"}+</Badge>
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard icon={Plug} label="Plugins" value={plugins.data?.plugins.length ?? 0} sub={`${plugins.data?.workflow_nodes.length ?? 0} custom nodes`} tone="teal" />
          <KpiCard icon={Braces} label="Custom MCP tools" value={plugins.data?.mcp_tools.length ?? 0} sub={plugins.data?.entry_points ? "entry points enabled" : "local modules"} tone="coral" />
          <KpiCard icon={Webhook} label="Webhook attempts" value={deliveries.data?.length ?? 0} sub={`${deliveries.data?.filter((item) => item.status === "FAILED").length ?? 0} failed`} tone="amber" />
          <KpiCard icon={GitBranch} label="GitHub App" value={github.data?.configured ? "ready" : "off"} sub={github.data?.enabled ? "webhooks enabled" : "disabled"} tone={github.data?.configured ? "mint" : "teal"} />
        </div>

        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {tab === "overview" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Code2 size={16} />} title="Versioning policy" subtitle="Stable REST plus an independently versioned MCP catalog." />
              <CardBody className="space-y-2 pt-4">
                <Info label="API" value={`v${version.data?.api_version ?? "1"} · ${version.data?.status ?? "stable"}`} />
                <Info label="Catalog" value={version.data?.catalog_version ?? "—"} />
                <Info label="Supported" value={(version.data?.supported_versions ?? []).join(", ")} />
                <Info label="Minimum SDK" value={version.data?.minimum_sdk_version ?? "—"} />
                {version.data?.deprecations.length ? (
                  <div className="space-y-1.5 pt-2">
                    {version.data.deprecations.map((item) => (
                      <div key={item.path} className="rounded-xl border border-amber/30 bg-amber/5 p-2.5 text-[10.5px]">
                        <p className="font-mono text-ink">{item.path}</p>
                        <p className="text-muted">sunset {item.sunset} → {item.replacement}</p>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-[11px] text-muted">No deprecated routes in this build.</p>
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader icon={<Boxes size={16} />} title="Extension surfaces" subtitle="What plugins can add at runtime." />
              <CardBody className="space-y-2 pt-4 text-[11.5px] text-muted">
                <p><span className="font-semibold text-ink">Workflow nodes</span> — register a typed handler that receives interpolated variables, previous output, and the execution context.</p>
                <p><span className="font-semibold text-ink">MCP tools</span> — register a tool with existing scopes; every call still passes the agent profile, allowlist, and argument policy.</p>
                <p><span className="font-semibold text-ink">Signed webhooks</span> — outbox deliveries are at least once, retried with backoff, and kept in a dead-letter table.</p>
                <p><span className="font-semibold text-ink">Local sandbox</span> — run a mock SSH/SFTP host with <code className="font-mono">servermind sandbox start</code>.</p>
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "sdks" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<TerminalSquare size={16} />} title="Python SDK" subtitle="sdk/python · typed errors and async facade" action={<CopyButton value={PYTHON_SNIPPET} label="Copy" />} />
              <CardBody className="pt-4">
                <pre className="overflow-x-auto rounded-xl bg-ink p-3 font-mono text-[10.5px] leading-relaxed text-white">{PYTHON_SNIPPET}</pre>
                <p className="mt-2 font-mono text-[10.5px] text-muted">pip install -e sdk/python</p>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Braces size={16} />} title="TypeScript SDK" subtitle="sdk/typescript · ESM, typed errors, agent client" action={<CopyButton value={TS_SNIPPET} label="Copy" />} />
              <CardBody className="pt-4">
                <pre className="overflow-x-auto rounded-xl bg-ink p-3 font-mono text-[10.5px] leading-relaxed text-white">{TS_SNIPPET}</pre>
                <p className="mt-2 font-mono text-[10.5px] text-muted">cd sdk/typescript &amp;&amp; npm install &amp;&amp; npm run build</p>
              </CardBody>
            </Card>
            <Card className="xl:col-span-2">
              <CardHeader icon={<TerminalSquare size={16} />} title="CLI" subtitle="Doctor, leases, runs, deploys, logs, completions, sandbox." />
              <CardBody className="space-y-2 pt-4">
                {[
                  "servermind doctor",
                  "servermind profiles list",
                  "servermind leases list --status ACTIVE",
                  "servermind runs list",
                  "servermind deploys list",
                  "servermind logs --limit 30 --category DEPLOYMENT",
                  "servermind completions powershell",
                  "servermind sandbox start --port 2222",
                ].map((line) => (
                  <div key={line} className="flex items-center justify-between gap-2 rounded-lg border border-line bg-surface-muted/30 px-2.5 py-1.5">
                    <code className="truncate font-mono text-[10.5px] text-ink">{line}</code>
                    <CopyButton value={line} label="Copy" variant="ghost" />
                  </div>
                ))}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "plugins" ? (
          <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
            <Card>
              <CardHeader icon={<Plug size={16} />} title="Loaded plugins" subtitle="Modules and entry points discovered at startup." action={<Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/plugins/reload" })}><RefreshCw size={14} /> Reload</Button>} />
              <CardBody className="space-y-2 pt-4">
                {plugins.isLoading ? <ListSkeleton rows={4} /> : null}
                {(plugins.data?.plugins ?? []).map((plugin) => (
                  <div key={plugin.name} className="rounded-xl border border-line p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-[12px] font-bold text-ink">{plugin.name} <span className="text-[10px] font-normal text-muted">v{plugin.version}</span></p>
                        <p className="text-[10.5px] text-muted">{plugin.description || plugin.source}</p>
                      </div>
                      <Badge tone="mint">loaded</Badge>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1">
                      {plugin.workflow_nodes.map((node) => <Badge key={node} tone="teal">node · {node}</Badge>)}
                      {plugin.mcp_tools.map((tool) => <Badge key={tool} tone="coral">tool · {tool}</Badge>)}
                    </div>
                  </div>
                ))}
                {!plugins.data?.plugins.length && !plugins.isLoading ? (
                  <EmptyState compact icon={<Plug size={17} />} title="No plugins loaded" description="Add a module path in Settings → Developer platform." />
                ) : null}
                {plugins.data?.errors.map((error) => (
                  <InlineError key={error.source} message={`${error.source}: ${error.error}`} />
                ))}
              </CardBody>
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader icon={<Braces size={16} />} title="Custom MCP tools" />
                <CardBody className="space-y-1.5 pt-4">
                  {(plugins.data?.mcp_tools ?? []).map((tool) => (
                    <div key={tool.name} className="rounded-lg border border-line px-2.5 py-2">
                      <p className="font-mono text-[10.5px] text-ink">{tool.name}</p>
                      <p className="text-[10px] text-muted">{tool.summary}</p>
                      <p className="text-[9.5px] text-muted">{tool.scopes.join(", ") || "no scopes"}</p>
                    </div>
                  ))}
                  {!plugins.data?.mcp_tools.length ? <p className="text-[11px] text-muted">No custom tools registered.</p> : null}
                </CardBody>
              </Card>
              <Card>
                <CardHeader icon={<Boxes size={16} />} title="Workflow nodes" />
                <CardBody className="flex flex-wrap gap-1.5 pt-4">
                  {(plugins.data?.workflow_nodes ?? []).map((node) => (
                    <Badge key={node.type} tone="teal">{node.type}</Badge>
                  ))}
                  {!plugins.data?.workflow_nodes.length ? <p className="text-[11px] text-muted">No custom nodes.</p> : null}
                </CardBody>
              </Card>
            </div>
          </div>
        ) : null}

        {tab === "webhooks" ? (
          <Card>
            <CardHeader
              icon={<Webhook size={16} />}
              title="Webhook deliveries"
              subtitle="Every attempt is recorded; failures are retried and dead-lettered."
              action={
                <select
                  value={deliveryStatus}
                  onChange={(event) => setDeliveryStatus(event.target.value)}
                  className="rounded-lg border border-line bg-surface px-2 py-1 text-[11px]"
                >
                  <option value="">All statuses</option>
                  <option value="DELIVERED">Delivered</option>
                  <option value="FAILED">Failed</option>
                </select>
              }
            />
            <CardBody className="pt-4">
              {deliveries.isLoading ? (
                <TableSkeleton rows={6} />
              ) : !deliveries.data?.length ? (
                <EmptyState compact icon={<Webhook size={17} />} title="No delivery attempts yet" />
              ) : (
                <div className="space-y-2">
                  {deliveries.data.map((delivery) => (
                    <div key={delivery.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-2.5">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <Badge tone={tone(delivery.status)}>{delivery.status}</Badge>
                          <span className="font-mono text-[10.5px] text-ink">{delivery.subscription_name || "subscription"}</span>
                          <span className="text-[10px] text-muted">attempt {delivery.attempt}</span>
                        </div>
                        <p className="mt-0.5 truncate font-mono text-[10px] text-muted">{delivery.url}</p>
                        <p className="text-[10px] text-muted">
                          {delivery.created_at ? relative(delivery.created_at) : ""} · {delivery.duration_ms} ms
                          {delivery.response_status ? ` · HTTP ${delivery.response_status}` : ""}
                        </p>
                        {delivery.error ? <p className="text-[10px] text-danger">{delivery.error}</p> : null}
                      </div>
                      <Button size="sm" variant="ghost" onClick={() => action.mutate({ path: `/api/v1/data/deliveries/${delivery.id}/replay` })}>
                        <RotateCcw size={13} /> Replay
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>
        ) : null}

        {tab === "integrations" ? (
          <div className="grid gap-4 xl:grid-cols-[1.2fr_1fr]">
            <Card>
              <CardHeader icon={<GitBranch size={16} />} title="GitHub App" subtitle="Repository-aware workflow dispatch with signed webhooks." action={<Badge tone={github.data?.configured ? "mint" : "muted"}>{github.data?.configured ? "configured" : "not configured"}</Badge>} />
              <CardBody className="space-y-3 pt-4">
                <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                  <div>
                    <p className="text-[11.5px] font-semibold text-ink">Enable GitHub webhooks</p>
                    <p className="text-[9.5px] text-muted">Requires a webhook secret and workflow map</p>
                  </div>
                  <Switch checked={githubForm.enabled} onCheckedChange={(value) => setGithubForm({ ...githubForm, enabled: value })} />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="App ID"><Input value={githubForm.app_id} onChange={(event) => setGithubForm({ ...githubForm, app_id: event.target.value })} placeholder="123456" /></Field>
                  <Field label="Webhook secret name" hint="workflow secret"><Input value={githubForm.webhook_secret} onChange={(event) => setGithubForm({ ...githubForm, webhook_secret: event.target.value })} placeholder="github-webhook" /></Field>
                  <Field label="Private key secret name" hint="workflow secret"><Input value={githubForm.private_key_secret} onChange={(event) => setGithubForm({ ...githubForm, private_key_secret: event.target.value })} placeholder="github-app-key" /></Field>
                </div>
                <Field label="Workflow map" hint="repository keys to workflow ids">
                  <Textarea value={githubForm.map} onChange={(event) => setGithubForm({ ...githubForm, map: event.target.value })} rows={6} className="font-mono text-[10.5px]" />
                </Field>
                <Button size="sm" disabled={saveGithub.isPending} onClick={() => saveGithub.mutate()}>
                  <ShieldCheck size={14} /> Save GitHub integration
                </Button>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Globe2 size={16} />} title="Webhook endpoint" subtitle="Add this URL in the GitHub App settings." />
              <CardBody className="space-y-3 pt-4">
                <div className="rounded-xl bg-ink p-3 font-mono text-[10.5px] text-white">
                  POST http://127.0.0.1:47831/api/v1/integrations/github/webhook
                </div>
                <CopyButton value="http://127.0.0.1:47831/api/v1/integrations/github/webhook" label="Copy endpoint" />
                <p className="text-[10.5px] leading-relaxed text-muted">
                  Supported events: push, pull_request, release. The mapping accepts <code className="font-mono">owner/repo</code>, <code className="font-mono">owner/repo#branch</code>, or <code className="font-mono">owner/repo:event</code>. A string maps to a workflow id; an object can set <code className="font-mono">workflow_id</code>, <code className="font-mono">published_server_id</code>, and <code className="font-mono">dry_run</code>.
                </p>
                <p className="text-[10.5px] text-muted">Signature header: X-Hub-Signature-256. Deliveries are idempotent by X-GitHub-Delivery.</p>
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "sandbox" ? (
          <div className="grid gap-4 xl:grid-cols-[1.2fr_1fr]">
            <Card>
              <CardHeader icon={<TerminalSquare size={16} />} title="Local mock SSH fleet" subtitle="Real Paramiko server with exec and SFTP." />
              <CardBody className="space-y-3 pt-4">
                <Code line="servermind sandbox start --port 2222" />
                <Code line="servermind sandbox seed --port 2222 --alias sandbox-1" />
                <p className="text-[11px] text-muted">
                  Starts a loopback-only SSH host with username <code className="font-mono">sandbox</code> and password <code className="font-mono">sandbox</code>. Exec supports echo, whoami, uname, uptime, pwd, ls, cat, and exit status. SFTP is rooted under the sandbox directory.
                </p>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Database size={16} />} title="Reference apps" />
              <CardBody className="space-y-2 pt-4 text-[11.5px] text-muted">
                <p><span className="font-semibold text-ink">examples/python-agent-client</span> — claim, execute, release.</p>
                <p><span className="font-semibold text-ink">examples/typescript-agent-client</span> — same flow in TypeScript.</p>
                <p><span className="font-semibold text-ink">examples/workflow-starter</span> — importable workflow graph.</p>
                <p><span className="font-semibold text-ink">examples/webhook-consumer</span> — signature verification.</p>
                <p><span className="font-semibold text-ink">examples/plugins</span> — one custom node and one MCP tool.</p>
              </CardBody>
            </Card>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/25 px-3 py-2">
      <span className="text-[10px] font-bold uppercase tracking-[0.13em] text-muted-soft">{label}</span>
      <span className="text-[11.5px] font-semibold text-ink">{value}</span>
    </div>
  );
}

function Code({ line }: { line: string }) {
  return (
    <div className="flex items-center justify-between gap-2 rounded-xl border border-line bg-surface-muted/30 px-3 py-2">
      <code className="truncate font-mono text-[10.5px] text-ink">{line}</code>
      <CopyButton value={line} label="Copy" variant="ghost" />
    </div>
  );
}
