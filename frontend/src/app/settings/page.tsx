"use client";

import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  Database,
  Gauge,
  KeyRound,
  LockKeyhole,
  RefreshCw,
  RotateCcw,
  Save,
  Server,
  Settings2,
  ShieldCheck,
  Timer,
  Upload,
  Waypoints,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/controls";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useSettings } from "@/lib/queries";
import { apiPost, apiPut } from "@/lib/api";
import { cn, errorMessage } from "@/lib/utils";
import type { AppSettings } from "@/types";

export default function SettingsPage() {
  const client = useQueryClient();
  const settings = useSettings();
  const [form, setForm] = useState<AppSettings | null>(null);
  const [resetOpen, setResetOpen] = useState(false);

  useEffect(() => {
    if (settings.data) setForm(settings.data);
  }, [settings.data]);

  const save = useMutation({
    mutationFn: () => {
      if (!form) throw new Error("Settings not loaded");
      const { app_version, data_dir, mcp_url, port, ...updates } = form;
      return apiPut<AppSettings>("/api/v1/settings", updates);
    },
    onSuccess: (data) => {
      setForm(data);
      client.invalidateQueries({ queryKey: ["settings"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      toast.success("Settings saved");
    },
    onError: (error) => toast.error("Could not save settings", { description: errorMessage(error) }),
  });

  const reset = useMutation({
    mutationFn: () => apiPost<AppSettings>("/api/v1/settings/reset"),
    onSuccess: (data) => {
      setForm(data);
      client.invalidateQueries({ queryKey: ["settings"] });
      setResetOpen(false);
      toast.success("Settings reset to defaults");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  function set<K extends keyof AppSettings>(key: K, value: AppSettings[K]) {
    setForm((current) => (current ? { ...current, [key]: value } : current));
  }

  if (settings.isLoading || !form) {
    return (
      <div className="space-y-4 p-7">
        <div className="skeleton h-10 w-72 rounded-xl" />
        <div className="grid gap-4 lg:grid-cols-2">
          {[0, 1, 2, 3].map((index) => <div key={index} className="card p-5"><Skeleton className="h-5 w-40" /><div className="mt-5 space-y-3"><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /></div></div>)}
        </div>
      </div>
    );
  }

  const roots = form.agent_upload_roots.join("\n");

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-muted" />
            Local configuration
          </>
        }
        title="Settings"
        description="Command limits, lease policy, retention, upload roots, and the MCP gateway."
        meta={
          <>
            <Badge tone="teal">v{form.app_version}</Badge>
            <Badge tone="muted">Port {form.port}</Badge>
            <Badge tone={form.mcp_enabled ? "mint" : "danger"} dot>{form.mcp_enabled ? "MCP enabled" : "MCP disabled"}</Badge>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => setResetOpen(true)}>
              <RotateCcw size={14} /> Reset
            </Button>
            <Button onClick={() => save.mutate()} loading={save.isPending}>
              <Save size={14} /> Save settings
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        {settings.isError ? <InlineError title="Could not load settings" message={String(settings.error)} /> : null}

        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader icon={<Timer size={15} />} title="Execution limits" subtitle="Applied to operator and agent commands" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <Field label="Default command timeout (s)">
                <Input type="number" value={form.default_command_timeout_sec} onChange={(event) => set("default_command_timeout_sec", Number(event.target.value))} />
              </Field>
              <Field label="Max output bytes" hint="per stream">
                <Input type="number" value={form.max_output_bytes} onChange={(event) => set("max_output_bytes", Number(event.target.value))} />
              </Field>
              <Field label="Agent rate limit" hint="requests / minute">
                <Input type="number" value={form.agent_rate_limit_per_minute} onChange={(event) => set("agent_rate_limit_per_minute", Number(event.target.value))} />
              </Field>
              <Field label="Max parallel workflows">
                <Input type="number" value={form.max_parallel_workflows} onChange={(event) => set("max_parallel_workflows", Number(event.target.value))} />
              </Field>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Gauge size={15} />} title="Lease policy" subtitle="Sliding TTL and enforcement window" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <Field label="Default TTL (s)">
                <Input type="number" value={form.lease_default_ttl_sec} onChange={(event) => set("lease_default_ttl_sec", Number(event.target.value))} />
              </Field>
              <Field label="Maximum TTL (s)">
                <Input type="number" value={form.lease_max_ttl_sec} onChange={(event) => set("lease_max_ttl_sec", Number(event.target.value))} />
              </Field>
              <Field label="Minimum TTL (s)">
                <Input type="number" value={form.lease_min_ttl_sec} onChange={(event) => set("lease_min_ttl_sec", Number(event.target.value))} />
              </Field>
              <div className="flex flex-col justify-end">
                <p className="rounded-xl border border-line bg-surface-muted p-2.5 text-[10px] leading-relaxed text-muted">
                  Every authorized agent action slides the lease expiry forward to the full TTL. Expired leases are swept every 5 seconds.
                </p>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Database size={15} />} title="Retention" subtitle="Housekeeping runs hourly" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <Field label="Audit log (days)">
                <Input type="number" value={form.log_retention_days} onChange={(event) => set("log_retention_days", Number(event.target.value))} />
              </Field>
              <Field label="Workflow runs (days)">
                <Input type="number" value={form.workflow_retention_days} onChange={(event) => set("workflow_retention_days", Number(event.target.value))} />
              </Field>
              <Field label="Metric samples (days)">
                <Input type="number" value={form.metrics_retention_days} onChange={(event) => set("metrics_retention_days", Number(event.target.value))} />
              </Field>
              <Field label="Artifacts (days)">
                <Input type="number" value={form.artifact_retention_days} onChange={(event) => set("artifact_retention_days", Number(event.target.value))} />
              </Field>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<LockKeyhole size={15} />} title="Security & uploads" subtitle="Agent filesystem access" />
            <CardBody className="space-y-4 pt-4">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Allow agent local uploads</p>
                  <p className="text-[9.5px] text-muted">Agents may SFTP files from allowed roots</p>
                </div>
                <Switch checked={form.allow_agent_local_upload} onCheckedChange={(value) => set("allow_agent_local_upload", value)} />
              </div>
              <Field label="Allowed upload roots" hint="one absolute path per line">
                <Textarea
                  value={roots}
                  onChange={(event) => set("agent_upload_roots", event.target.value.split("\n").map((line) => line.trim()).filter(Boolean))}
                  rows={4}
                  className="font-mono text-[10.5px]"
                />
              </Field>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Auto-start published servers</p>
                  <p className="text-[9.5px] text-muted">Reconnect on backend restart</p>
                </div>
                <Switch checked={form.auto_start_published_servers} onCheckedChange={(value) => set("auto_start_published_servers", value)} />
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Waypoints size={15} />} title="MCP gateway" subtitle="Universal agent endpoint" />
            <CardBody className="space-y-4 pt-4">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Enable MCP</p>
                  <p className="text-[9.5px] text-muted">Disabling blocks every /mcp request immediately</p>
                </div>
                <Switch checked={form.mcp_enabled} onCheckedChange={(value) => set("mcp_enabled", value)} />
              </div>
              <div className="rounded-xl border border-line p-3">
                <p className="text-[9px] font-bold uppercase tracking-wider text-muted-soft">Endpoint</p>
                <code className="mt-1 block break-all font-mono text-[11px] text-ink">{form.mcp_url}</code>
              </div>
              <div className="flex items-start gap-2 rounded-xl bg-coral-50 p-3 text-[10.5px] leading-relaxed text-coral-700">
                <ShieldCheck size={13} className="mt-0.5 shrink-0" />
                Every MCP request is authenticated with an agent key. A disabled or revoked key is rejected before any tool runs.
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Server size={15} />} title="System" subtitle="Where ServerMind keeps state" />
            <CardBody className="space-y-3 pt-4">
              <div className="rounded-xl border border-line p-3">
                <p className="text-[9px] font-bold uppercase tracking-wider text-muted-soft">Data directory</p>
                <code className="mt-1 block break-all font-mono text-[10.5px] text-ink">{form.data_dir}</code>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="rounded-xl border border-line p-3">
                  <p className="text-[9px] font-bold uppercase tracking-wider text-muted-soft">Version</p>
                  <p className="mt-1 text-[12px] font-bold text-ink">{form.app_version}</p>
                </div>
                <div className="rounded-xl border border-line p-3">
                  <p className="text-[9px] font-bold uppercase tracking-wider text-muted-soft">Port</p>
                  <p className="mt-1 text-[12px] font-bold text-ink">{form.port}</p>
                </div>
              </div>
              <div className="rounded-xl border border-amber/20 bg-amber/5 p-3 text-[10px] leading-relaxed text-[#7A4F0D]">
                <AlertTriangle size={12} className="mr-1 inline" />
                Changing the port or data directory requires a backend restart and is intentionally not editable in the console.
              </div>
            </CardBody>
          </Card>
        </div>
      </div>

      <ConfirmDialog
        open={resetOpen}
        onOpenChange={setResetOpen}
        title="Reset all settings?"
        description="Lease policy, retention, upload roots, and MCP settings return to documented defaults. Profiles, agents, and workflows are untouched."
        confirmLabel="Reset settings"
        danger
        loading={reset.isPending}
        onConfirm={() => reset.mutate()}
      />
    </div>
  );
}
