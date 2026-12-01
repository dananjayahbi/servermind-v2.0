"use client";

import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  Bug,
  CalendarClock,
  Database,
  Download,
  Gauge,
  KeyRound,
  Layers3,
  LockKeyhole,
  Monitor,
  Plus,
  Radar,
  RefreshCw,
  Rocket,
  RotateCcw,
  Save,
  Server,
  Settings2,
  ShieldCheck,
  Timer,
  Trash2,
  Upload,
  Waypoints,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/controls";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useSettings } from "@/lib/queries";
import { apiPost, apiPut } from "@/lib/api";
import { cn, errorMessage } from "@/lib/utils";
import type { AppSettings, QuotaRule, SafeWindow, TtlClassRule } from "@/types";

const WEEKDAYS = [
  { id: "mon", label: "M" },
  { id: "tue", label: "T" },
  { id: "wed", label: "W" },
  { id: "thu", label: "T" },
  { id: "fri", label: "F" },
  { id: "sat", label: "S" },
  { id: "sun", label: "S" },
];

const PROFILES = ["observer", "operator", "deployer", "incident_responder", "custom"];

function WindowEditor({
  windows,
  onChange,
  emptyHint,
}: {
  windows: SafeWindow[];
  onChange: (windows: SafeWindow[]) => void;
  emptyHint: string;
}) {
  function update(index: number, patch: Partial<SafeWindow>) {
    onChange(windows.map((window, position) => (position === index ? { ...window, ...patch } : window)));
  }
  function toggleDay(index: number, day: string) {
    const days = windows[index].days ?? [];
    update(index, { days: days.includes(day) ? days.filter((item) => item !== day) : [...days, day] });
  }
  return (
    <div className="space-y-2">
      {windows.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line bg-surface-muted/40 p-3 text-[10.5px] leading-relaxed text-muted">
          {emptyHint}
        </p>
      ) : null}
      {windows.map((window, index) => (
        <div key={index} className="rounded-xl border border-line bg-surface-muted/30 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <Input
              value={window.name}
              onChange={(event) => update(index, { name: event.target.value })}
              placeholder="Window name"
              className="w-40"
            />
            <div className="flex items-center gap-1">
              {WEEKDAYS.map((day) => {
                const selected = (window.days ?? []).includes(day.id);
                return (
                  <button
                    key={day.id}
                    onClick={() => toggleDay(index, day.id)}
                    className={cn(
                      "flex h-6 w-6 items-center justify-center rounded-md border text-[9px] font-bold uppercase transition-colors",
                      selected ? "border-teal/30 bg-teal/10 text-teal" : "border-line bg-surface text-muted-soft",
                    )}
                  >
                    {day.label}
                  </button>
                );
              })}
            </div>
            <Input
              type="time"
              value={window.start}
              onChange={(event) => update(index, { start: event.target.value })}
              className="w-28"
            />
            <span className="text-[10px] text-muted">to</span>
            <Input
              type="time"
              value={window.end}
              onChange={(event) => update(index, { end: event.target.value })}
              className="w-28"
            />
            <Input
              value={window.timezone}
              onChange={(event) => update(index, { timezone: event.target.value })}
              placeholder="local"
              className="w-24"
            />
            <button
              onClick={() => onChange(windows.filter((_, position) => position !== index))}
              className="ml-auto flex h-7 w-7 items-center justify-center rounded-lg text-muted-soft hover:bg-danger/10 hover:text-danger"
            >
              <Trash2 size={13} />
            </button>
          </div>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <Input
              value={(window.servers ?? []).join(", ")}
              onChange={(event) =>
                update(index, {
                  servers: event.target.value.split(",").map((item) => item.trim()).filter(Boolean),
                })
              }
              placeholder="Servers (alias globs, blank = all)"
            />
            <Input
              value={(window.classes ?? []).join(", ")}
              onChange={(event) =>
                update(index, {
                  classes: event.target.value.split(",").map((item) => item.trim()).filter(Boolean),
                })
              }
              placeholder="Classes (prod, lab, blank = all)"
            />
          </div>
        </div>
      ))}
      <Button
        variant="secondary"
        size="sm"
        onClick={() =>
          onChange([
            ...windows,
            {
              name: `window-${windows.length + 1}`,
              days: ["mon", "tue", "wed", "thu", "fri"],
              start: "09:00",
              end: "17:00",
              timezone: "local",
              servers: [],
              classes: [],
            },
          ])
        }
      >
        <Plus size={13} /> Add window
      </Button>
    </div>
  );
}

function QuotaEditor({
  quotas,
  onChange,
  placeholder,
  suggestions,
}: {
  quotas: Record<string, QuotaRule>;
  onChange: (quotas: Record<string, QuotaRule>) => void;
  placeholder: string;
  suggestions?: string[];
}) {
  const entries = Object.entries(quotas);
  function rename(oldKey: string, newKey: string) {
    if (!newKey || (newKey !== oldKey && newKey in quotas)) return;
    const next: Record<string, QuotaRule> = {};
    for (const [key, value] of entries) next[key === oldKey ? newKey : key] = value;
    onChange(next);
  }
  function update(key: string, patch: Partial<QuotaRule>) {
    onChange({ ...quotas, [key]: { ...quotas[key], ...patch } });
  }
  return (
    <div className="space-y-2">
      {entries.length === 0 ? <p className="text-[10px] text-muted-soft">No overrides. Zero means unlimited.</p> : null}
      {entries.map(([key, value]) => (
        <div key={key} className="flex items-center gap-2">
          {suggestions ? (
            <Select value={key} onChange={(event) => rename(key, event.target.value)} className="w-40">
              {suggestions.map((item) => <option key={item} value={item}>{item}</option>)}
            </Select>
          ) : (
            <Input value={key} onChange={(event) => rename(key, event.target.value)} placeholder={placeholder} className="w-40" />
          )}
          <Input
            type="number"
            min={0}
            value={value.active}
            onChange={(event) => update(key, { active: Number(event.target.value) || 0 })}
            placeholder="active"
            className="w-24"
          />
          <Input
            type="number"
            min={0}
            value={value.queued}
            onChange={(event) => update(key, { queued: Number(event.target.value) || 0 })}
            placeholder="queued"
            className="w-24"
          />
          <button
            onClick={() => {
              const next = { ...quotas };
              delete next[key];
              onChange(next);
            }}
            className="flex h-7 w-7 items-center justify-center rounded-lg text-muted-soft hover:bg-danger/10 hover:text-danger"
          >
            <Trash2 size={13} />
          </button>
        </div>
      ))}
      <Button
        variant="secondary"
        size="sm"
        onClick={() => {
          const base = suggestions?.find((item) => !(item in quotas)) ?? `team-${entries.length + 1}`;
          onChange({ ...quotas, [base]: { active: 0, queued: 0 } });
        }}
      >
        <Plus size={13} /> Add override
      </Button>
    </div>
  );
}

export default function SettingsPage() {
  const client = useQueryClient();
  const settings = useSettings();
  const [form, setForm] = useState<AppSettings | null>(null);
  const [resetOpen, setResetOpen] = useState(false);
  const [desktop, setDesktop] = useState<{
    settings?: Record<string, unknown>;
    portable?: boolean;
    dataDir?: string;
    version?: string;
    status?: Record<string, unknown>;
  } | null>(null);
  const [remoteDraft, setRemoteDraft] = useState({ mode: "local", url: "" });

  useEffect(() => {
    if (settings.data) setForm(settings.data);
  }, [settings.data]);

  useEffect(() => {
    const bridge = window.servermindDesktop;
    if (!bridge) return;
    void bridge.getInfo().then((info) => {
      const value = info as typeof desktop;
      setDesktop(value);
      const desktopSettings = (value?.settings ?? {}) as Record<string, unknown>;
      setRemoteDraft({
        mode: String(desktopSettings.backendMode ?? "local"),
        url: String(desktopSettings.remoteUrl ?? ""),
      });
    });
  }, []);

  const saveDesktop = async (patch: Record<string, unknown>) => {
    const bridge = window.servermindDesktop;
    if (!bridge) return;
    const next = (await bridge.updateSettings(patch)) as Record<string, unknown>;
    setDesktop((current) => ({ ...(current ?? {}), settings: next }));
    toast.success("Desktop preference saved");
  };

  const checkUpdates = async () => {
    const bridge = window.servermindDesktop;
    if (!bridge) return;
    const result = (await bridge.checkForUpdates()) as Record<string, unknown>;
    if (result.available) toast.success(`Update ${String(result.version)} is available`);
    else toast.message("No update available", { description: String(result.reason ?? result.error ?? "You are current.") });
  };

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
  const ttlClasses = Object.entries(form.lease_ttl_classes ?? {});

  function updateTtlClass(name: string, patch: Partial<TtlClassRule>) {
    setForm((current) =>
      current
        ? {
            ...current,
            lease_ttl_classes: {
              ...current.lease_ttl_classes,
              [name]: { ...current.lease_ttl_classes[name], ...patch },
            },
          }
        : current,
    );
  }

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
              <Field label="Approval risk threshold" hint="0–100">
                <Input type="number" min={0} max={100} value={form.approval_risk_threshold} onChange={(event) => set("approval_risk_threshold", Number(event.target.value))} />
              </Field>
              <Field label="Agent concurrency" hint="default per key">
                <Input type="number" min={1} max={64} value={form.agent_concurrency_default} onChange={(event) => set("agent_concurrency_default", Number(event.target.value))} />
              </Field>
              <Field label="Agent output budget" hint="bytes, default per key">
                <Input type="number" value={form.agent_output_default_bytes} onChange={(event) => set("agent_output_default_bytes", Number(event.target.value))} />
              </Field>
              <Field label="Max file read" hint="bytes">
                <Input type="number" value={form.file_read_max_bytes} onChange={(event) => set("file_read_max_bytes", Number(event.target.value))} />
              </Field>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Gauge size={15} />} title="Lease policy" subtitle="Sliding TTL, grace, and per-class limits" />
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
              <Field label="Grace window (s)" hint="extra time after expiry">
                <Input type="number" value={form.lease_grace_sec} onChange={(event) => set("lease_grace_sec", Number(event.target.value))} />
              </Field>
              <Field label="Dead agent after (s)" hint="0 disables reclaim">
                <Input type="number" value={form.lease_dead_agent_sec} onChange={(event) => set("lease_dead_agent_sec", Number(event.target.value))} />
              </Field>
              <Field label="Shared read max TTL (s)">
                <Input type="number" value={form.lease_shared_read_max_ttl_sec} onChange={(event) => set("lease_shared_read_max_ttl_sec", Number(event.target.value))} />
              </Field>
              <Field label="Break-glass max TTL (s)">
                <Input type="number" value={form.lease_break_glass_max_ttl_sec} onChange={(event) => set("lease_break_glass_max_ttl_sec", Number(event.target.value))} />
              </Field>
              <div className="flex flex-col justify-end">
                <p className="rounded-xl border border-line bg-surface-muted p-2.5 text-[10px] leading-relaxed text-muted">
                  Every authorized action slides the lease forward. Expired and dead-agent leases are swept every 5 seconds.
                </p>
              </div>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Require approval for break-glass</p>
                  <p className="text-[9.5px] text-muted">Justification is always mandatory; this adds an operator approval.</p>
                </div>
                <Switch checked={form.lease_break_glass_requires_approval} onCheckedChange={(value) => set("lease_break_glass_requires_approval", value)} />
              </div>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Break-glass bypasses quotas</p>
                  <p className="text-[9.5px] text-muted">Emergency access is still audited and time-boxed.</p>
                </div>
                <Switch checked={form.lease_break_glass_ignores_quota} onCheckedChange={(value) => set("lease_break_glass_ignores_quota", value)} />
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<CalendarClock size={15} />} title="Scheduling" subtitle="Queues, fair share, preemption, and reservations" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Enable wait queues</p>
                  <p className="text-[9.5px] text-muted">Busy targets accept waiters when the agent asks.</p>
                </div>
                <Switch checked={form.lease_queue_enabled} onCheckedChange={(value) => set("lease_queue_enabled", value)} />
              </div>
              <Field label="Default priority" hint="0–100">
                <Input type="number" min={0} max={100} value={form.lease_queue_default_priority} onChange={(event) => set("lease_queue_default_priority", Number(event.target.value))} />
              </Field>
              <Field label="Queue wait TTL (s)">
                <Input type="number" value={form.lease_queue_wait_ttl_sec} onChange={(event) => set("lease_queue_wait_ttl_sec", Number(event.target.value))} />
              </Field>
              <Field label="Fallback estimate (s)" hint="when no history exists">
                <Input type="number" value={form.lease_queue_estimate_sec} onChange={(event) => set("lease_queue_estimate_sec", Number(event.target.value))} />
              </Field>
              <Field label="Fair-share window (s)">
                <Input type="number" value={form.lease_fair_share_window_sec} onChange={(event) => set("lease_fair_share_window_sec", Number(event.target.value))} />
              </Field>
              <Field label="Reservation lead (s)" hint="block new claims before a window">
                <Input type="number" value={form.lease_reservation_lead_sec} onChange={(event) => set("lease_reservation_lead_sec", Number(event.target.value))} />
              </Field>
              <Field label="Max reservation (days)">
                <Input type="number" value={form.lease_max_reservation_days} onChange={(event) => set("lease_max_reservation_days", Number(event.target.value))} />
              </Field>
              <Field label="Analytics window (days)">
                <Input type="number" value={form.lease_analytics_window_days} onChange={(event) => set("lease_analytics_window_days", Number(event.target.value))} />
              </Field>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Fair-share ordering</p>
                  <p className="text-[9.5px] text-muted">Lower recent grant counts win ties.</p>
                </div>
                <Switch checked={form.lease_fair_share_enabled} onCheckedChange={(value) => set("lease_fair_share_enabled", value)} />
              </div>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Allow preemption</p>
                  <p className="text-[9.5px] text-muted">Higher priority claims can interrupt preemptible leases.</p>
                </div>
                <Switch checked={form.lease_preemption_enabled} onCheckedChange={(value) => set("lease_preemption_enabled", value)} />
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Layers3 size={15} />} title="Fleet governance" subtitle="Discovery, trust, recording, and environment guards" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Enable fleet management</p>
                  <p className="text-[9.5px] text-muted">Imports, discovery, health, inventory, drift, certificates, and lifecycle.</p>
                </div>
                <Switch checked={form.fleet_enabled} onCheckedChange={(value) => set("fleet_enabled", value)} />
              </div>
              <Field label="Default environment">
                <Select value={form.fleet_default_environment} onChange={(event) => set("fleet_default_environment", event.target.value)}>
                  <option value="dev">Development</option>
                  <option value="staging">Staging</option>
                  <option value="prod">Production</option>
                  <option value="lab">Lab</option>
                </Select>
              </Field>
              <Field label="Import row limit">
                <Input type="number" value={form.fleet_import_max_rows} onChange={(event) => set("fleet_import_max_rows", Number(event.target.value))} />
              </Field>
              <Field label="Discovery max hosts">
                <Input type="number" value={form.fleet_discovery_max_hosts} onChange={(event) => set("fleet_discovery_max_hosts", Number(event.target.value))} />
              </Field>
              <Field label="Discovery timeout (ms)">
                <Input type="number" value={form.fleet_discovery_timeout_ms} onChange={(event) => set("fleet_discovery_timeout_ms", Number(event.target.value))} />
              </Field>
              <Field label="Preflight timeout (s)">
                <Input type="number" value={form.fleet_preflight_timeout_sec} onChange={(event) => set("fleet_preflight_timeout_sec", Number(event.target.value))} />
              </Field>
              <Field label="Credential warning (days)">
                <Input type="number" value={form.fleet_credential_warn_days} onChange={(event) => set("fleet_credential_warn_days", Number(event.target.value))} />
              </Field>
              <Field label="Certificate warning (days)">
                <Input type="number" value={form.fleet_certificate_warn_days} onChange={(event) => set("fleet_certificate_warn_days", Number(event.target.value))} />
              </Field>
              <Field label="Certificate default TTL (s)">
                <Input type="number" value={form.fleet_certificate_default_ttl_sec} onChange={(event) => set("fleet_certificate_default_ttl_sec", Number(event.target.value))} />
              </Field>
              <Field label="SSH CA key path" hint="leave blank to disable issuance" className="sm:col-span-2">
                <Input value={form.fleet_ssh_ca_key_path} onChange={(event) => set("fleet_ssh_ca_key_path", event.target.value)} placeholder="C:\\keys\\servermind-ca" />
              </Field>
              <Field label="Metrics interval (s)">
                <Input type="number" value={form.fleet_metrics_interval_sec} onChange={(event) => set("fleet_metrics_interval_sec", Number(event.target.value))} />
              </Field>
              <Field label="Address check interval (s)">
                <Input type="number" value={form.fleet_address_check_interval_sec} onChange={(event) => set("fleet_address_check_interval_sec", Number(event.target.value))} />
              </Field>
              <Field label="Recording entry limit">
                <Input type="number" value={form.fleet_session_recording_max_entries} onChange={(event) => set("fleet_session_recording_max_entries", Number(event.target.value))} />
              </Field>
              <Field label="Runbook max characters">
                <Input type="number" value={form.fleet_runbook_max_chars} onChange={(event) => set("fleet_runbook_max_chars", Number(event.target.value))} />
              </Field>
              {([
                ["fleet_discovery_private_only", "Discovery private ranges only"],
                ["fleet_session_recording", "Record command sessions"],
                ["fleet_agent_forwarding_allowed", "Allow agent forwarding"],
                ["fleet_blueprint_apply_requires_approval", "Require blueprint confirmation"],
                ["fleet_metrics_enabled", "Scheduled metric snapshots"],
                ["fleet_alerts_enabled", "Evaluate metric alerts"],
              ] as const).map(([key, label]) => (
                <div key={key} className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                  <p className="text-[11px] font-semibold text-ink">{label}</p>
                  <Switch checked={Boolean(form[key])} onCheckedChange={(value) => set(key, value as never)} />
                </div>
              ))}
              <div className="sm:col-span-2">
                <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Environment guards</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  {(["prod", "staging", "dev", "lab"] as const).map((env) => {
                    const guard = form.fleet_environment_guards?.[env] ?? { require_approval: false, allowed_profiles: [], blocked_actions: [] };
                    return (
                      <div key={env} className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-2.5">
                        <div>
                          <p className="text-[11px] font-semibold capitalize text-ink">{env}</p>
                          <p className="text-[9.5px] text-muted">Agent changes require approval</p>
                        </div>
                        <Switch
                          checked={guard.require_approval}
                          onCheckedChange={(value) =>
                            setForm((current) =>
                              current
                                ? {
                                    ...current,
                                    fleet_environment_guards: {
                                      ...current.fleet_environment_guards,
                                      [env]: { ...guard, require_approval: value },
                                    },
                                  }
                                : current,
                            )
                          }
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Layers3 size={15} />} title="TTL classes" subtitle="Shorter in production, longer in the lab" />
            <CardBody className="space-y-3 pt-4">
              <p className="text-[10.5px] leading-relaxed text-muted">
                Assign a class to each server profile. Classes without a rule use the global TTL policy above.
              </p>
              {ttlClasses.length === 0 ? <p className="text-[10px] text-muted-soft">No class rules yet.</p> : null}
              {ttlClasses.map(([name, rule]) => (
                <div key={name} className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-surface-muted/30 p-2.5">
                  <span className="w-24 truncate font-mono text-[10.5px] font-semibold text-ink">{name}</span>
                  <Input type="number" value={rule.min} onChange={(event) => updateTtlClass(name, { min: Number(event.target.value) })} className="w-24" />
                  <Input type="number" value={rule.default} onChange={(event) => updateTtlClass(name, { default: Number(event.target.value) })} className="w-24" />
                  <Input type="number" value={rule.max} onChange={(event) => updateTtlClass(name, { max: Number(event.target.value) })} className="w-24" />
                  <span className="text-[9px] text-muted-soft">min · default · max (seconds)</span>
                  <button
                    onClick={() =>
                      setForm((current) => {
                        if (!current) return current;
                        const next = { ...current.lease_ttl_classes };
                        delete next[name];
                        return { ...current, lease_ttl_classes: next };
                      })
                    }
                    className="ml-auto flex h-7 w-7 items-center justify-center rounded-lg text-muted-soft hover:bg-danger/10 hover:text-danger"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
              <div className="flex flex-wrap items-center gap-2">
                <Input id="new-ttl-class" placeholder="class name" className="w-36" />
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    const input = document.getElementById("new-ttl-class") as HTMLInputElement | null;
                    const name = input?.value.trim();
                    if (!name) return;
                    setForm((current) =>
                      current
                        ? {
                            ...current,
                            lease_ttl_classes: {
                              ...current.lease_ttl_classes,
                              [name]: { min: 60, default: 900, max: 3600 },
                            },
                          }
                        : current,
                    );
                    if (input) input.value = "";
                  }}
                >
                  <Plus size={13} /> Add class
                </Button>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<ShieldCheck size={15} />} title="Safe hours & blackouts" subtitle="Empty means the feature is disabled" />
            <CardBody className="space-y-5 pt-4">
              <div>
                <p className="mb-2 text-[11.5px] font-semibold text-ink">Safe hours</p>
                <p className="mb-2 text-[10px] leading-relaxed text-muted">
                  When configured, exclusive claims and mutating actions must fall inside at least one window.
                </p>
                <WindowEditor
                  windows={form.lease_safe_windows}
                  onChange={(windows) => set("lease_safe_windows", windows)}
                  emptyHint="Not configured. Agents may claim and deploy at any hour."
                />
              </div>
              <div>
                <p className="mb-2 text-[11.5px] font-semibold text-ink">Blackout windows</p>
                <p className="mb-2 text-[10px] leading-relaxed text-muted">
                  Matching windows block exclusive claims and mutating actions unless a justified break-glass lease is used.
                </p>
                <WindowEditor
                  windows={form.lease_blackout_windows}
                  onChange={(windows) => set("lease_blackout_windows", windows)}
                  emptyHint="Not configured. No blackout windows are enforced."
                />
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Activity size={15} />} title="Lease quotas" subtitle="Per agent, role, and team · zero means unlimited" />
            <CardBody className="space-y-4 pt-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Default max active" hint="0 = unlimited">
                  <Input type="number" min={0} value={form.lease_quota_default_active} onChange={(event) => set("lease_quota_default_active", Number(event.target.value))} />
                </Field>
                <Field label="Default max queued" hint="0 = unlimited">
                  <Input type="number" min={0} value={form.lease_quota_default_queued} onChange={(event) => set("lease_quota_default_queued", Number(event.target.value))} />
                </Field>
              </div>
              <div>
                <p className="mb-2 text-[11px] font-semibold text-ink-soft">Role overrides</p>
                <QuotaEditor quotas={form.lease_quota_profiles} onChange={(quotas) => set("lease_quota_profiles", quotas)} placeholder="profile" suggestions={PROFILES} />
              </div>
              <div>
                <p className="mb-2 text-[11px] font-semibold text-ink-soft">Team overrides</p>
                <QuotaEditor quotas={form.lease_quota_teams} onChange={(quotas) => set("lease_quota_teams", quotas)} placeholder="team name" />
              </div>
              <p className="rounded-xl border border-line bg-surface-muted p-2.5 text-[10px] leading-relaxed text-muted">
                Per-key limits are set on the Agents page. The lowest applicable limit wins.
              </p>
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
            <CardHeader icon={<Radar size={15} />} title="Observability" subtitle="Tracing, Prometheus, alerting, and forecasting" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Capture traces</p>
                  <p className="text-[9.5px] text-muted">Root spans for API and MCP requests, plus SSH and workflow child spans</p>
                </div>
                <Switch checked={form.observability_enabled} onCheckedChange={(value) => set("observability_enabled", value)} />
              </div>
              <Field label="Trace sample rate" hint="0 to 1">
                <Input type="number" step="0.05" min="0" max="1" value={form.observability_trace_sample_rate} onChange={(event) => set("observability_trace_sample_rate", Number(event.target.value))} />
              </Field>
              <Field label="Trace retention (days)">
                <Input type="number" value={form.observability_trace_retention_days} onChange={(event) => set("observability_trace_retention_days", Number(event.target.value))} />
              </Field>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Prometheus endpoint</p>
                  <p className="text-[9.5px] text-muted">Expose <span className="font-mono">/metrics</span> on loopback for standard dashboards</p>
                </div>
                <Switch checked={form.prometheus_enabled} onCheckedChange={(value) => set("prometheus_enabled", value)} />
              </div>
              <Field label="Prometheus namespace">
                <Input value={form.prometheus_namespace} onChange={(event) => set("prometheus_namespace", event.target.value)} />
              </Field>
              <Field label="Alert delivery timeout (sec)">
                <Input type="number" value={form.alert_delivery_timeout_sec} onChange={(event) => set("alert_delivery_timeout_sec", Number(event.target.value))} />
              </Field>
              <Field label="Anomaly sigma">
                <Input type="number" step="0.1" value={form.anomaly_sigma_threshold} onChange={(event) => set("anomaly_sigma_threshold", Number(event.target.value))} />
              </Field>
              <Field label="Anomaly minimum samples">
                <Input type="number" value={form.anomaly_min_samples} onChange={(event) => set("anomaly_min_samples", Number(event.target.value))} />
              </Field>
              <Field label="Cost per minute">
                <Input type="number" step="0.001" value={form.cost_rate_per_minute} onChange={(event) => set("cost_rate_per_minute", Number(event.target.value))} />
              </Field>
              <Field label="Cost per workflow run">
                <Input type="number" step="0.001" value={form.cost_workflow_run} onChange={(event) => set("cost_workflow_run", Number(event.target.value))} />
              </Field>
              <Field label="Currency">
                <Input value={form.cost_currency} onChange={(event) => set("cost_currency", event.target.value)} />
              </Field>
              <Field label="Forecast horizon (days)">
                <Input type="number" value={form.forecast_horizon_days} onChange={(event) => set("forecast_horizon_days", Number(event.target.value))} />
              </Field>
              <Field label="Log tail maximum lines">
                <Input type="number" value={form.log_tail_max_lines} onChange={(event) => set("log_tail_max_lines", Number(event.target.value))} />
              </Field>
              <Field label="Default SIEM format">
                <Select value={form.siem_export_format} onChange={(event) => set("siem_export_format", event.target.value)}>
                  <option value="jsonl">JSONL</option>
                  <option value="cef">CEF</option>
                  <option value="syslog">Syslog</option>
                </Select>
              </Field>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Tamper-evident audit chain</p>
                  <p className="text-[9.5px] text-muted">Hash every audit entry and verify anchors on the Observability page</p>
                </div>
                <Switch checked={form.audit_chain_enabled} onCheckedChange={(value) => set("audit_chain_enabled", value)} />
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Rocket size={15} />} title="Deployments" subtitle="Native zero-downtime delivery defaults" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Enable deployment pipelines</p>
                  <p className="text-[9.5px] text-muted">Local build, signed artifact, atomic switch, health gate, rollback</p>
                </div>
                <Switch checked={form.deployment_enabled} onCheckedChange={(value) => set("deployment_enabled", value)} />
              </div>
              <Field label="Default retention count">
                <Input type="number" value={form.deployment_default_retention} onChange={(event) => set("deployment_default_retention", Number(event.target.value))} />
              </Field>
              <Field label="Lock TTL (sec)">
                <Input type="number" value={form.deployment_lock_ttl_sec} onChange={(event) => set("deployment_lock_ttl_sec", Number(event.target.value))} />
              </Field>
              <Field label="Health timeout (sec)">
                <Input type="number" value={form.deployment_health_timeout_sec} onChange={(event) => set("deployment_health_timeout_sec", Number(event.target.value))} />
              </Field>
              <Field label="Health retries">
                <Input type="number" value={form.deployment_health_retries} onChange={(event) => set("deployment_health_retries", Number(event.target.value))} />
              </Field>
              <Field label="Health interval (sec)">
                <Input type="number" value={form.deployment_health_interval_sec} onChange={(event) => set("deployment_health_interval_sec", Number(event.target.value))} />
              </Field>
              <Field label="Smoke timeout (sec)">
                <Input type="number" value={form.deployment_smoke_timeout_sec} onChange={(event) => set("deployment_smoke_timeout_sec", Number(event.target.value))} />
              </Field>
              <Field label="Build root" hint="blank uses the data directory">
                <Input value={form.deployment_build_root} onChange={(event) => set("deployment_build_root", event.target.value)} />
              </Field>
              <Field label="Schedule timezone">
                <Input value={form.deployment_schedule_timezone} onChange={(event) => set("deployment_schedule_timezone", event.target.value)} />
              </Field>
              {[
                ["deployment_secret_scan_enabled", "Scan artifacts for secrets"],
                ["deployment_build_cache_enabled", "Reuse the dependency build cache"],
                ["deployment_notify_on_start", "Notify on deploy start"],
                ["deployment_notify_on_failure", "Notify on failure or rollback"],
                ["deployment_agent_execute_default", "Allow agent deploys by default"],
                ["deployment_allow_force_rollback", "Allow forced rollback past unsafe migrations"],
              ].map(([key, label]) => (
                <div key={key} className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                  <p className="text-[11.5px] font-semibold text-ink">{label}</p>
                  <Switch checked={Boolean(form[key as keyof AppSettings])} onCheckedChange={(value) => set(key as keyof AppSettings, value)} />
                </div>
              ))}
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Database size={15} />} title="Data & recovery" subtitle="Backups, retention, outbox, and read replicas" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Enable scheduled backups</p>
                  <p className="text-[9.5px] text-muted">WAL-safe snapshots with integrity verification</p>
                </div>
                <Switch checked={form.backup_enabled} onCheckedChange={(value) => set("backup_enabled", value)} />
              </div>
              <Field label="Backup interval (hours)">
                <Input type="number" value={form.backup_schedule_hours} onChange={(event) => set("backup_schedule_hours", Number(event.target.value))} />
              </Field>
              <Field label="Keep backups">
                <Input type="number" value={form.backup_retention_count} onChange={(event) => set("backup_retention_count", Number(event.target.value))} />
              </Field>
              <Field label="WAL archive interval (sec)">
                <Input type="number" value={form.wal_archive_interval_sec} onChange={(event) => set("wal_archive_interval_sec", Number(event.target.value))} />
              </Field>
              <Field label="WAL base interval (sec)">
                <Input type="number" value={form.wal_base_interval_sec} onChange={(event) => set("wal_base_interval_sec", Number(event.target.value))} />
              </Field>
              <Field label="Archive retention (days)">
                <Input type="number" value={form.archive_retention_days} onChange={(event) => set("archive_retention_days", Number(event.target.value))} />
              </Field>
              <Field label="Outbox retention (days)">
                <Input type="number" value={form.outbox_retention_days} onChange={(event) => set("outbox_retention_days", Number(event.target.value))} />
              </Field>
              <Field label="Outbox max attempts">
                <Input type="number" value={form.outbox_max_attempts} onChange={(event) => set("outbox_max_attempts", Number(event.target.value))} />
              </Field>
              <Field label="Analytics replica URL" hint="blank disables the replica">
                <Input value={form.analytics_replica_url} onChange={(event) => set("analytics_replica_url", event.target.value)} placeholder="sqlite:///E:/data/replica.db" />
              </Field>
              {[
                ["backup_verify_after_create", "Verify every backup after creation"],
                ["wal_archive_enabled", "Archive WAL recovery points"],
                ["retention_enabled", "Run per-table retention daily"],
                ["outbox_enabled", "Persist and deliver domain events"],
                ["analytics_replica_enabled", "Route analytics reads to the replica"],
                ["data_require_confirm_restore", "Require confirmation for restores"],
              ].map(([key, label]) => (
                <div key={key} className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                  <p className="text-[11.5px] font-semibold text-ink">{label}</p>
                  <Switch checked={Boolean(form[key as keyof AppSettings])} onCheckedChange={(value) => set(key as keyof AppSettings, value)} />
                </div>
              ))}
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Waypoints size={15} />} title="Developer platform" subtitle="Plugins, custom tools, and GitHub App" />
            <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Enable plugins</p>
                  <p className="text-[9.5px] text-muted">Load local modules and entry points registered under servermind.plugins</p>
                </div>
                <Switch checked={form.plugins_enabled} onCheckedChange={(value) => set("plugins_enabled", value)} />
              </div>
              <Field label="Plugin modules" hint="one importable module per line" className="sm:col-span-2">
                <Textarea
                  value={form.plugin_modules.join("\n")}
                  onChange={(event) => set("plugin_modules", event.target.value.split("\n").map((line) => line.trim()).filter(Boolean))}
                  rows={3}
                  className="font-mono text-[10.5px]"
                />
              </Field>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <p className="text-[11.5px] font-semibold text-ink">Discover installed entry points</p>
                <Switch checked={form.plugin_allow_entry_points} onCheckedChange={(value) => set("plugin_allow_entry_points", value)} />
              </div>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Enable GitHub App</p>
                  <p className="text-[9.5px] text-muted">Signed push and pull-request webhooks dispatch mapped workflows</p>
                </div>
                <Switch checked={form.github_enabled} onCheckedChange={(value) => set("github_enabled", value)} />
              </div>
              <Field label="GitHub App ID">
                <Input value={form.github_app_id} onChange={(event) => set("github_app_id", event.target.value)} />
              </Field>
              <Field label="Webhook secret name" hint="workflow secret">
                <Input value={form.github_webhook_secret_secret} onChange={(event) => set("github_webhook_secret_secret", event.target.value)} />
              </Field>
              <Field label="Private key secret name" hint="workflow secret">
                <Input value={form.github_private_key_secret} onChange={(event) => set("github_private_key_secret", event.target.value)} />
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
              <Field label="Allowed services" hint="systemd unit globs, one per line">
                <Textarea
                  value={form.service_allowlist.join("\n")}
                  onChange={(event) => set("service_allowlist", event.target.value.split("\n").map((line) => line.trim()).filter(Boolean))}
                  rows={3}
                  className="font-mono text-[10.5px]"
                  placeholder={"nginx\napi-*\npostgresql"}
                />
              </Field>
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                <div>
                  <p className="text-[11.5px] font-semibold text-ink">Use sudo for service changes</p>
                  <p className="text-[9.5px] text-muted">Runs sudo -n for mutating service actions</p>
                </div>
                <Switch checked={form.service_use_sudo} onCheckedChange={(value) => set("service_use_sudo", value)} />
              </div>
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

          {desktop ? (
            <Card>
              <CardHeader icon={<Monitor size={15} />} title="Desktop" subtitle="Shell, updates, notifications, and startup" />
              <CardBody className="grid gap-4 pt-4 sm:grid-cols-2">
                <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3 sm:col-span-2">
                  <div>
                    <p className="text-[11.5px] font-semibold text-ink">Remote backend</p>
                    <p className="text-[9.5px] text-muted">Keep the desktop UI and connect to another ServerMind engine</p>
                  </div>
                  <Switch
                    checked={remoteDraft.mode === "remote"}
                    onCheckedChange={(value) => setRemoteDraft({ ...remoteDraft, mode: value ? "remote" : "local" })}
                  />
                </div>
                <Field label="Backend mode">
                  <Select value={remoteDraft.mode} onChange={(event) => setRemoteDraft({ ...remoteDraft, mode: event.target.value })}>
                    <option value="local">Local sidecar</option>
                    <option value="remote">Remote backend</option>
                  </Select>
                </Field>
                <Field label="Remote URL" hint="https:// recommended">
                  <Input value={remoteDraft.url} onChange={(event) => setRemoteDraft({ ...remoteDraft, url: event.target.value })} placeholder="https://servermind.example" />
                </Field>
                <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                  <p className="text-[11.5px] font-semibold text-ink">Launch at login</p>
                  <Switch checked={Boolean((desktop.settings as Record<string, unknown>)?.launchAtLogin)} onCheckedChange={(value) => saveDesktop({ launchAtLogin: value })} />
                </div>
                <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                  <p className="text-[11.5px] font-semibold text-ink">Desktop notifications</p>
                  <Switch checked={Boolean((desktop.settings as Record<string, unknown>)?.notifications ?? true)} onCheckedChange={(value) => saveDesktop({ notifications: value })} />
                </div>
                <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3.5 py-3">
                  <div>
                    <p className="text-[11.5px] font-semibold text-ink">Crash reports</p>
                    <p className="text-[9.5px] text-muted">Local dumps only; off by default</p>
                  </div>
                  <Switch
                    checked={Boolean((desktop.settings as Record<string, unknown>)?.crashReports)}
                    onCheckedChange={async (value) => {
                      const bridge = window.servermindDesktop;
                      if (!bridge) return;
                      const next = (await bridge.toggleCrashReports(value)) as Record<string, unknown>;
                      setDesktop((current) => ({ ...(current ?? {}), settings: next }));
                    }}
                  />
                </div>
                <div className="flex flex-wrap gap-2 sm:col-span-2">
                  <Button size="sm" variant="secondary" onClick={() => saveDesktop({ backendMode: remoteDraft.mode, remoteUrl: remoteDraft.url })}>
                    <Save size={14} /> Save desktop connection
                  </Button>
                  <Button size="sm" variant="secondary" onClick={checkUpdates}><Download size={14} /> Check updates</Button>
                  <Button size="sm" variant="ghost" onClick={() => window.servermindDesktop?.diagnostics().then((info) => toast.message("Diagnostics", { description: JSON.stringify(info).slice(0, 300) }))}>
                    <Bug size={14} /> Diagnostics
                  </Button>
                  {desktop.portable ? <Badge tone="amber">portable</Badge> : null}
                  {desktop.status ? <Badge tone={desktop.status.healthy ? "mint" : "danger"}>{desktop.status.healthy ? "backend online" : "offline"}</Badge> : null}
                </div>
              </CardBody>
            </Card>
          ) : null}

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
