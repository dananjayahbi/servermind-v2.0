"use client";

import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Boxes,
  Cable,
  CheckCircle2,
  Cloud,
  Database,
  GitBranch,
  KeyRound,
  MessageSquare,
  Plug,
  Send,
  ShieldCheck,
  TerminalSquare,
  Workflow,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/input";
import { Switch, Tabs } from "@/components/ui/controls";
import { Modal } from "@/components/ui/modal";
import { ListSkeleton, TableSkeleton } from "@/components/ui/skeleton";
import {
  useIntegrationDeliveries,
  useIntegrations,
} from "@/lib/queries";
import { apiPost, apiPut } from "@/lib/api";
import { errorMessage, relative } from "@/lib/utils";
import type { IntegrationInfo } from "@/types";

const TABS = [
  { value: "all", label: "All" },
  { value: "Notifications", label: "Notifications" },
  { value: "Repositories", label: "Repositories" },
  { value: "Artifacts", label: "Artifacts & secrets" },
  { value: "Operations", label: "Operations" },
];

const ICONS: Record<string, typeof Plug> = {
  Notifications: MessageSquare,
  Repositories: GitBranch,
  Artifacts: Database,
  Secrets: KeyRound,
  Operations: TerminalSquare,
  Inventory: Cloud,
  Events: Cable,
  Incidents: ShieldCheck,
  Automation: Workflow,
  Observability: Boxes,
  Networking: Cloud,
};

function tone(status?: string) {
  const value = (status || "").toUpperCase();
  if (["SENT", "OK", "SUCCESS"].includes(value)) return "mint" as const;
  if (["FAILED", "ERROR"].includes(value)) return "danger" as const;
  return "muted" as const;
}

export default function IntegrationsPage() {
  const [tab, setTab] = useState("all");
  const [editing, setEditing] = useState<IntegrationInfo | null>(null);
  const [form, setForm] = useState({
    enabled: false,
    target: "",
    secret_name: "",
    options: "{}",
  });
  const integrations = useIntegrations();
  const deliveries = useIntegrationDeliveries(editing?.id);
  const client = useQueryClient();

  const grouped = useMemo(() => {
    const rows = integrations.data ?? [];
    if (tab === "all") return rows;
    if (tab === "Artifacts") return rows.filter((item) => ["Artifacts", "Secrets"].includes(item.domain));
    return rows.filter((item) => item.domain === tab);
  }, [integrations.data, tab]);

  const test = useMutation({
    mutationFn: (id: string) => apiPost(`/api/v1/integrations/${id}/test`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["integrations"] });
      toast.success("Integration responded");
    },
    onError: (error) => toast.error("Integration test failed", { description: errorMessage(error) }),
  });

  const save = useMutation({
    mutationFn: async () => {
      if (!editing) throw new Error("No integration selected");
      let options: Record<string, unknown> = {};
      try {
        options = JSON.parse(form.options || "{}") as Record<string, unknown>;
      } catch {
        throw new Error("Options must be valid JSON");
      }
      return apiPut(`/api/v1/integrations/${editing.id}`, {
        enabled: form.enabled,
        target: form.target,
        secret_name: form.secret_name,
        options,
      });
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["integrations"] });
      setEditing(null);
      toast.success("Integration saved");
    },
    onError: (error) => toast.error("Could not save integration", { description: errorMessage(error) }),
  });

  const configured = (integrations.data ?? []).filter((item) => item.configured).length;
  const failing = (deliveries.data ?? []).filter((item) => item.status === "FAILED").length;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Connectivity"
        title="Integrations"
        description="Repositories, chat, incidents, artifacts, secrets, operations, and event buses. Every provider is operator-configured and tested before use."
        actions={
          <Button variant="secondary" size="sm" onClick={() => client.invalidateQueries({ queryKey: ["integrations"] })}>
            <Plug size={14} /> Refresh
          </Button>
        }
        meta={
          <>
            <Badge tone="mint">{configured} configured</Badge>
            <Badge tone="teal">{integrations.data?.length ?? 0} providers</Badge>
            {failing ? <Badge tone="danger">{failing} failed deliveries</Badge> : null}
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard icon={Plug} label="Configured" value={configured} suffix={`/ ${integrations.data?.length ?? 0}`} tone="mint" />
          <KpiCard icon={MessageSquare} label="Notifications" value={(integrations.data ?? []).filter((item) => item.kind === "notify").length} sub="chat, email, push, incidents" tone="coral" />
          <KpiCard icon={GitBranch} label="Repositories" value={(integrations.data ?? []).filter((item) => item.kind === "repo").length} sub="GitHub, GitLab, Bitbucket" tone="teal" />
          <KpiCard icon={Database} label="Artifacts & secrets" value={(integrations.data ?? []).filter((item) => ["artifact", "secret"].includes(item.kind)).length} sub="S3, Vault, 1Password, Bitwarden" tone="amber" />
        </div>

        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {integrations.isLoading ? (
          <Card><CardBody><ListSkeleton rows={6} /></CardBody></Card>
        ) : (
          <div className="grid gap-3 lg:grid-cols-2 xl:grid-cols-3">
            {grouped.map((item) => {
              const Icon = ICONS[item.domain] ?? Plug;
              return (
                <Card key={item.id} className="flex flex-col">
                  <CardHeader
                    icon={<Icon size={16} />}
                    title={item.name}
                    subtitle={item.domain}
                    action={
                      <Badge tone={item.configured ? "mint" : item.enabled ? "amber" : "muted"}>
                        {item.configured ? "ready" : item.enabled ? "incomplete" : "off"}
                      </Badge>
                    }
                  />
                  <CardBody className="flex flex-1 flex-col justify-between gap-3 pt-4">
                    <div>
                      <p className="text-[11.5px] leading-relaxed text-muted">{item.description}</p>
                      <div className="mt-2 flex flex-wrap gap-1">
                        {item.capabilities.map((capability) => <Badge key={capability} tone="muted">{capability}</Badge>)}
                      </div>
                      {item.last_delivery ? (
                        <p className="mt-2 text-[10px] text-muted">
                          last {item.last_delivery.action}: <span className={item.last_delivery.status === "SENT" ? "text-mint" : "text-danger"}>{item.last_delivery.status}</span> · {item.last_delivery.created_at ? relative(item.last_delivery.created_at) : ""}
                        </p>
                      ) : null}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => {
                          setEditing(item);
                          setForm({
                            enabled: item.enabled,
                            target: item.target,
                            secret_name: item.secret_name,
                            options: JSON.stringify(item.options ?? {}, null, 2),
                          });
                        }}
                      >
                        <ShieldCheck size={13} /> Configure
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={!item.configured || test.isPending}
                        onClick={() => test.mutate(item.id)}
                      >
                        <CheckCircle2 size={13} /> Test
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={!item.configured}
                        onClick={() =>
                          apiPost(`/api/v1/integrations/${item.id}/send`, {
                            message: `ServerMind test message from ${item.name}`,
                            severity: "info",
                          })
                            .then(() => {
                              client.invalidateQueries({ queryKey: ["integrations"] });
                              toast.success(`Sent through ${item.name}`);
                            })
                            .catch((error) => toast.error("Send failed", { description: errorMessage(error) }))
                        }
                      >
                        <Send size={13} /> Send
                      </Button>
                    </div>
                  </CardBody>
                </Card>
              );
            })}
          </div>
        )}

        <Card>
          <CardHeader icon={<Workflow size={16} />} title="Recent integration activity" subtitle="Tests, sends, and actions with latency and response codes." />
          <CardBody className="pt-4">
            {deliveries.isLoading ? (
              <TableSkeleton rows={5} />
            ) : !deliveries.data?.length ? (
              <EmptyState compact icon={<Workflow size={17} />} title="No integration activity yet" description="Configure a provider and run Test." />
            ) : (
              <div className="space-y-2">
                {deliveries.data.slice(0, 20).map((delivery) => (
                  <div key={delivery.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3 py-2">
                    <div className="flex items-center gap-2">
                      <Badge tone={tone(delivery.status)}>{delivery.status}</Badge>
                      <span className="font-mono text-[10.5px] text-ink">{delivery.integration_id}</span>
                      <span className="text-[10px] text-muted">{delivery.action}</span>
                    </div>
                    <div className="flex items-center gap-3 text-[10px] text-muted">
                      <span>{delivery.duration_ms} ms</span>
                      {delivery.response_status ? <span>HTTP {delivery.response_status}</span> : null}
                      <span>{delivery.created_at ? relative(delivery.created_at) : ""}</span>
                    </div>
                    {delivery.error ? <p className="w-full text-[10px] text-danger">{delivery.error}</p> : null}
                  </div>
                ))}
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      <Modal
        open={Boolean(editing)}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing ? `Configure ${editing.name}` : "Configure integration"}
        description={editing?.description}
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditing(null)}>Cancel</Button>
            <Button onClick={() => save.mutate()} disabled={save.isPending}>Save integration</Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
            <div>
              <p className="text-[11.5px] font-semibold text-ink">Enabled</p>
              <p className="text-[9.5px] text-muted">A disabled provider is never called by automation.</p>
            </div>
            <Switch checked={form.enabled} onCheckedChange={(value) => setForm({ ...form, enabled: value })} />
          </div>
          <Field label="Target" hint={editing?.target_hint || "URL, host, or identifier"}>
            <Input value={form.target} onChange={(event) => setForm({ ...form, target: event.target.value })} />
          </Field>
          <Field label="Secret name" hint="workflow secret; never stored in settings">
            <Input value={form.secret_name} onChange={(event) => setForm({ ...form, secret_name: event.target.value })} placeholder={editing?.secret_required ? "required" : "optional"} />
          </Field>
          <Field label="Options" hint="JSON object">
            <Textarea value={form.options} onChange={(event) => setForm({ ...form, options: event.target.value })} rows={6} className="font-mono text-[10.5px]" />
          </Field>
          {editing?.id === "github-app" ? (
            <InlineError message="GitHub App credentials are managed on the Developers page. Use this card only to test status." />
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
