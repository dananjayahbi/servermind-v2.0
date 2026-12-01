"use client";

import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  Anchor,
  BellRing,
  Boxes,
  Braces,
  Check,
  ChevronRight,
  Clock3,
  Download,
  FileDown,
  Fingerprint,
  Gauge,
  GitBranch,
  Play,
  Pause,
  Plus,
  Radar,
  RefreshCw,
  Search,
  ShieldCheck,
  Siren,
  Square,
  TerminalSquare,
  Trash2,
  TrendingDown,
  TrendingUp,
  Waves,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { CardGridSkeleton, ListSkeleton, TableSkeleton } from "@/components/ui/skeleton";
import {
  useAlertDeliveries,
  useAnomalies,
  useAuditIntegrity,
  useContentionReport,
  useCorrelation,
  useCostAttribution,
  useFleetAlertRules,
  useForecast,
  useFleetRecordings,
  useLatencyReport,
  useObservabilityOverview,
  useProfiles,
  usePublished,
  useRecordingPlayback,
  useSavedSearches,
  useServiceObjectives,
  useTimeline,
  useTrace,
  useTraceStats,
  useTraces,
} from "@/lib/queries";
import { apiDelete, apiGet, apiPost, apiPut, apiText } from "@/lib/api";
import { useAppStore } from "@/lib/store";
import { cn, downloadText, errorMessage, formatDate, relative } from "@/lib/utils";
import type {
  AnomalyItem,
  AuditIntegrity,
  CostEntry,
  ForecastItem,
  IncidentTimeline,
  LatencySummary,
  RecordingPlayback,
  SavedSearch,
  ServiceObjective,
  TraceSpan,
  TraceSummary,
} from "@/types";

const TABS = [
  { value: "pulse", label: "Pulse" },
  { value: "traces", label: "Traces" },
  { value: "timeline", label: "Timeline" },
  { value: "reliability", label: "Reliability" },
  { value: "evidence", label: "Evidence" },
  { value: "saved", label: "Saved searches" },
];

const severityTone: Record<string, "mint" | "amber" | "danger" | "teal" | "muted" | "coral"> = {
  info: "teal",
  debug: "muted",
  warning: "amber",
  error: "danger",
  critical: "danger",
  healthy: "mint",
  at_risk: "amber",
  breach: "danger",
  exhausted: "danger",
  no_data: "muted",
};

function toneFor(value: string) {
  return severityTone[value.toLowerCase()] ?? "muted";
}

function duration(ms: number) {
  if (!ms) return "0 ms";
  if (ms < 1000) return `${ms.toFixed(ms < 10 ? 2 : 0)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export default function ObservabilityPage() {
  const [tab, setTab] = useState("pulse");
  const overview = useObservabilityOverview();

  return (
    <div className="pb-12">
      <PageHeader
        eyebrow={
          <>
            <Radar size={13} />
            Live observability
          </>
        }
        title="Observability"
        description="Traces, timelines, SLOs, anomalies, capacity forecasts, and tamper-evident evidence in one place."
        meta={
          <>
            <Badge tone="mint" dot>
              {overview.data?.traces_24h ?? 0} traces / 24h
            </Badge>
            <Badge tone={(overview.data?.slos_at_risk ?? 0) > 0 ? "amber" : "teal"}>
              {overview.data?.slos_at_risk ?? 0} SLOs at risk
            </Badge>
            <Badge tone={(overview.data?.open_alerts ?? 0) > 0 ? "danger" : "muted"}>
              {overview.data?.open_alerts ?? 0} open alerts
            </Badge>
          </>
        }
        actions={
          <Button variant="secondary" onClick={() => overview.refetch()}>
            <RefreshCw size={14} className={overview.isFetching ? "animate-spin" : ""} />
            Refresh
          </Button>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />
        {overview.isError ? (
          <InlineError title="Could not load observability" message={String(overview.error)} />
        ) : null}
        {tab === "pulse" ? <PulseTab /> : null}
        {tab === "traces" ? <TracesTab /> : null}
        {tab === "timeline" ? <TimelineTab /> : null}
        {tab === "reliability" ? <ReliabilityTab /> : null}
        {tab === "evidence" ? <EvidenceTab /> : null}
        {tab === "saved" ? <SavedTab /> : null}
      </div>
    </div>
  );
}

function PulseTab() {
  const overview = useObservabilityOverview();
  const anomalies = useAnomalies();
  const forecast = useForecast(7);
  const cost = useCostAttribution(30);

  if (overview.isLoading) return <CardGridSkeleton count={4} />;

  const data = overview.data;
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard icon={Waves} label="Traces 24h" value={data?.traces_24h ?? 0} sub={`${data?.trace_errors_24h ?? 0} errors`} tone="coral" />
        <KpiCard icon={Gauge} label="Avg disk" value={`${(data?.average_disk ?? 0).toFixed(1)}%`} sub={`CPU ${(data?.average_cpu ?? 0).toFixed(1)}% · mem ${(data?.average_mem ?? 0).toFixed(1)}%`} tone="teal" delay={0.05} />
        <KpiCard icon={Siren} label="Anomalies" value={data?.anomaly_count ?? 0} sub="z-score outliers" tone="amber" delay={0.1} />
        <KpiCard icon={Fingerprint} label="Audit head" value={data?.audit_head?.seq ?? 0} suffix="entries" sub={`${data?.audit_anchors ?? 0} anchors`} tone="violet" delay={0.15} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.15fr_1fr]">
        <Card>
          <CardHeader icon={<Gauge size={15} />} title="Service objectives" subtitle="Attainment and remaining error budget" action={<Button variant="ghost" size="sm" onClick={() => overview.refetch()}><RefreshCw size={12} /> Refresh</Button>} />
          <CardBody className="space-y-3 pt-4">
            {(data?.slo_cards ?? []).length === 0 ? (
              <EmptyState compact icon={<ShieldCheck size={20} />} title="No SLOs yet" description="Create one on the Reliability tab to start tracking a budget." />
            ) : (
              (data?.slo_cards ?? []).map((slo) => (
                <div key={slo.id} className="rounded-xl border border-line bg-surface p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[12px] font-semibold text-ink">{slo.name}</span>
                    <Badge tone={toneFor(slo.status)}>{slo.status.replaceAll("_", " ")}</Badge>
                    <span className="ml-auto font-mono text-[11px] text-muted">{slo.attainment.toFixed(2)}% / {slo.target}%</span>
                  </div>
                  <div className="mt-2 h-2 overflow-hidden rounded-full bg-surface-muted">
                    <div
                      className={cn("h-full rounded-full transition-all", slo.budget_remaining > 40 ? "bg-mint" : slo.budget_remaining > 15 ? "bg-amber" : "bg-danger")}
                      style={{ width: `${Math.max(2, Math.min(100, slo.budget_remaining))}%` }}
                    />
                  </div>
                  <p className="mt-1 text-[10px] text-muted-soft">{slo.budget_remaining.toFixed(1)}% budget remaining</p>
                </div>
              ))
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader icon={<AlertTriangle size={15} />} title="Anomalies" subtitle="Server metrics and command latency outliers" />
          <CardBody className="space-y-2 pt-4">
            {anomalies.isLoading ? <ListSkeleton rows={4} /> : (anomalies.data?.items ?? []).length === 0 ? (
              <EmptyState compact icon={<Check size={20} />} title="Nothing unusual" description="No metric is beyond the configured sigma threshold." />
            ) : (
              (anomalies.data?.items ?? []).slice(0, 6).map((item, index) => <AnomalyRow key={`${item.metric}-${index}`} item={item} />)
            )}
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.15fr_1fr]">
        <Card>
          <CardHeader icon={<TrendingUp size={15} />} title="Capacity forecast" subtitle={`Projected ${forecast.data?.horizon_days ?? 7} days ahead`} />
          <CardBody className="pt-4">
            {forecast.isLoading ? <TableSkeleton rows={4} cols={4} /> : (
              <ForecastTable items={(forecast.data?.items ?? []).filter((item) => item.metric === "disk_percent" || item.metric === "mem_percent").slice(0, 6)} />
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader icon={<Boxes size={15} />} title="Cost attribution" subtitle={`${cost.data?.currency ?? "USD"} at ${cost.data?.rate_per_minute ?? 0}/min`} action={<Badge tone="violet">{cost.data?.total_estimated_cost?.toFixed(2) ?? "0.00"}</Badge>} />
          <CardBody className="space-y-2 pt-4">
            {cost.isLoading ? <ListSkeleton rows={4} /> : <CostRows rows={(cost.data?.agents ?? []).slice(0, 5)} />}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function AnomalyRow({ item }: { item: AnomalyItem }) {
  const text = item.kind === "command_latency" ? "command p95" : `${item.alias ?? "server"} · ${item.metric.replace("_percent", "")}`;
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-surface px-3 py-2">
      <span className={cn("flex h-7 w-7 items-center justify-center rounded-lg", item.direction === "spike" ? "bg-danger/10 text-danger" : "bg-teal/5 text-teal")}>
        {item.direction === "spike" ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
      </span>
      <div className="min-w-0">
        <p className="truncate text-[11.5px] font-semibold text-ink">{text}</p>
        <p className="text-[10px] text-muted">observed {item.observed} · baseline {item.baseline}</p>
      </div>
      <Badge tone={item.severity === "critical" ? "danger" : "amber"} className="ml-auto">z {item.zscore.toFixed(1)}</Badge>
    </div>
  );
}

function ForecastTable({ items }: { items: ForecastItem[] }) {
  if (!items.length) return <EmptyState compact icon={<TrendingUp size={20} />} title="Not enough samples" description="Forecasting needs at least twelve metric samples." />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-left text-[11px]">
        <thead>
          <tr className="border-b border-line text-[9.5px] uppercase tracking-[0.12em] text-muted-soft">
            <th className="py-2">Target</th>
            <th className="py-2">Now</th>
            <th className="py-2">Projected</th>
            <th className="py-2">Threshold</th>
            <th className="py-2 text-right">Confidence</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={`${item.published_server_id}-${item.metric}`} className="border-b border-line/60">
              <td className="py-2">
                <p className="font-semibold text-ink">{item.alias}</p>
                <p className="text-[9.5px] text-muted-soft">{item.metric.replace("_percent", "")}</p>
              </td>
              <td className="py-2 font-mono text-ink">{item.current.toFixed(1)}%</td>
              <td className="py-2 font-mono text-ink">{item.projected.toFixed(1)}%</td>
              <td className="py-2">
                {item.days_to_threshold == null ? <span className="text-muted-soft">stable</span> : (
                  <Badge tone={item.days_to_threshold < 7 ? "danger" : item.days_to_threshold < 30 ? "amber" : "teal"}>
                    {item.days_to_threshold < 1 ? "< 1 day" : `${Math.round(item.days_to_threshold)} days`}
                  </Badge>
                )}
              </td>
              <td className="py-2 text-right font-mono text-[10px] text-muted">{(item.confidence * 100).toFixed(0)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CostRows({ rows }: { rows: CostEntry[] }) {
  if (!rows.length) return <EmptyState compact icon={<Boxes size={20} />} title="No attributed usage" description="Run commands or workflows to populate attribution." />;
  const max = Math.max(...rows.map((row) => row.estimated_cost), 0.0001);
  return (
    <div className="space-y-2">
      {rows.map((row) => (
        <div key={row.name}>
          <div className="flex items-center gap-2 text-[11px]">
            <span className="truncate font-semibold text-ink">{row.name}</span>
            <span className="ml-auto font-mono text-muted">{row.estimated_cost.toFixed(3)}</span>
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-muted">
            <div className="h-full rounded-full bg-violet/70" style={{ width: `${Math.max(3, (row.estimated_cost / max) * 100)}%` }} />
          </div>
          <p className="mt-0.5 text-[9.5px] text-muted-soft">{row.commands} commands · {row.leases} leases · {row.workflow_runs} runs</p>
        </div>
      ))}
    </div>
  );
}

function TracesTab() {
  const [component, setComponent] = useState("");
  const [status, setStatus] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [correlation, setCorrelation] = useState("");
  const [lookup, setLookup] = useState<string | null>(null);
  const traces = useTraces({ limit: 60, component, status });
  const trace = useTrace(selected ?? undefined);
  const found = useCorrelation(lookup ?? undefined);
  const stats = useTraceStats();

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <MiniStat label="Spans / 24h" value={Object.values(stats.data?.components ?? {}).reduce((sum, value) => sum + value, 0)} icon={<Waves size={14} />} />
        <MiniStat label="Root p95" value={duration(stats.data?.p95_ms ?? 0)} icon={<Clock3 size={14} />} />
        <MiniStat label="Slowest" value={duration(stats.data?.slowest_ms ?? 0)} icon={<Gauge size={14} />} />
      </div>

      <Card>
        <CardHeader icon={<Search size={15} />} title="Correlation search" subtitle="Follow one request across HTTP, MCP, SSH, leases, and workflows" />
        <CardBody className="pt-4">
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              setLookup(correlation.trim() || null);
            }}
          >
            <Input value={correlation} onChange={(event) => setCorrelation(event.target.value)} placeholder="correlation id or prefix" className="min-w-[240px] flex-1" />
            <Button type="submit"><Search size={14} /> Trace it</Button>
          </form>
          {found.data ? (
            <div className="mt-4 rounded-xl border border-line bg-surface-muted/40 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={found.data.found ? "mint" : "muted"} dot>{found.data.found ? "found" : "not found"}</Badge>
                <span className="font-mono text-[10.5px] text-ink">{found.data.correlation_id}</span>
                <span className="ml-auto text-[10px] text-muted">{found.data.audit.length} audit · {found.data.commands.length} commands · {found.data.traces.length} traces</span>
              </div>
              <div className="mt-3 max-h-56 space-y-1.5 overflow-auto">
                {found.data.timeline.slice(-30).map((event) => (
                  <div key={event.id} className="flex items-start gap-2 text-[10.5px]">
                    <Badge tone={toneFor(event.severity)} className="mt-0.5 shrink-0">{event.kind}</Badge>
                    <span className="min-w-0 flex-1 text-ink-soft">{event.title}</span>
                    <span className="shrink-0 text-[9px] text-muted-soft">{relative(event.ts)}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </CardBody>
      </Card>

      <div className="flex flex-wrap items-center gap-2">
        <Select value={component} onChange={(event) => setComponent(event.target.value)} className="h-10 w-[160px] text-[11.5px]">
          <option value="">All components</option>
          <option value="http">http</option>
          <option value="mcp">mcp</option>
          <option value="ssh">ssh</option>
          <option value="workflow">workflow</option>
        </Select>
        <Select value={status} onChange={(event) => setStatus(event.target.value)} className="h-10 w-[140px] text-[11.5px]">
          <option value="">Any status</option>
          <option value="OK">OK</option>
          <option value="ERROR">ERROR</option>
        </Select>
        <span className="ml-auto text-[10.5px] text-muted-soft">{traces.data?.length ?? 0} traces</span>
      </div>

      {traces.isLoading ? <TableSkeleton rows={6} cols={5} /> : (traces.data ?? []).length === 0 ? (
        <EmptyState icon={<Waves size={22} />} title="No traces yet" description="Traces appear as API, MCP, SSH, and workflow activity flows through the gateway." />
      ) : (
        <div className="grid gap-4 xl:grid-cols-[1fr_1.2fr]">
          <Card className="overflow-hidden">
            <div className="max-h-[620px] overflow-y-auto">
              {(traces.data ?? []).map((item) => (
                <button
                  key={item.trace_id}
                  onClick={() => setSelected(item.trace_id)}
                  className={cn("flex w-full items-center gap-3 border-b border-line/60 px-4 py-2.5 text-left transition-colors hover:bg-surface-muted/50", selected === item.trace_id && "bg-coral-50/50")}
                >
                  <span className={cn("h-2 w-2 shrink-0 rounded-full", item.status === "ERROR" ? "bg-danger" : "bg-mint")} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[11.5px] font-semibold text-ink">{item.name}</span>
                    <span className="block truncate font-mono text-[9.5px] text-muted-soft">{item.trace_id} · {item.span_count} spans</span>
                  </span>
                  <span className="shrink-0 text-right">
                    <span className="block font-mono text-[10.5px] text-ink">{duration(item.duration_ms)}</span>
                    <span className="block text-[9px] text-muted-soft">{relative(item.start_at)}</span>
                  </span>
                  <ChevronRight size={13} className="shrink-0 text-muted-soft" />
                </button>
              ))}
            </div>
          </Card>
          <Card>
            <CardHeader icon={<GitBranch size={15} />} title={trace.data?.found ? trace.data.name : "Trace detail"} subtitle={trace.data?.found ? `${trace.data.spans.length} spans · ${duration(trace.data.duration_ms)}` : "Choose a trace to inspect its waterfall"} />
            <CardBody className="pt-4">
              {!selected ? (
                <EmptyState compact icon={<GitBranch size={20} />} title="No trace selected" />
              ) : trace.isLoading ? <ListSkeleton rows={6} /> : trace.data?.found ? (
                <div className="max-h-[520px] space-y-1 overflow-y-auto">
                  {trace.data.spans.map((span) => <SpanRow key={span.id} span={span} total={Math.max(trace.data?.duration_ms ?? 1, 1)} />)}
                </div>
              ) : (
                <EmptyState compact icon={<AlertTriangle size={20} />} title="Trace not found" />
              )}
            </CardBody>
          </Card>
        </div>
      )}
    </div>
  );
}

function SpanRow({ span, total }: { span: TraceSpan; total: number }) {
  const left = Math.max(0, Math.min(96, (span.offset_ms / total) * 100));
  const width = Math.max(1.5, Math.min(100 - left, (span.duration_ms / total) * 100));
  return (
    <div className="rounded-lg border border-line/70 px-2.5 py-2">
      <div className="flex items-center gap-2">
        <Badge tone={span.status === "ERROR" ? "danger" : span.component === "ssh" ? "amber" : span.component === "workflow" ? "violet" : "teal"}>{span.component}</Badge>
        <span className="min-w-0 flex-1 truncate text-[10.5px] font-semibold text-ink">{span.name}</span>
        <span className="font-mono text-[9.5px] text-muted">{duration(span.duration_ms)}</span>
      </div>
      <div className="relative mt-1.5 h-1.5 rounded-full bg-surface-muted">
        <div className={cn("absolute h-full rounded-full", span.status === "ERROR" ? "bg-danger/70" : "bg-teal/60")} style={{ left: `${left}%`, width: `${width}%` }} />
      </div>
    </div>
  );
}

function MiniStat({ label, value, icon }: { label: string; value: ReactNode; icon: ReactNode }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-surface p-3">
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-coral-50 text-coral">{icon}</span>
      <div>
        <p className="text-[9.5px] font-semibold uppercase tracking-[0.14em] text-muted-soft">{label}</p>
        <p className="font-display text-[18px] font-bold text-ink">{value}</p>
      </div>
    </div>
  );
}

function TimelineTab() {
  const published = usePublished();
  const [serverId, setServerId] = useState("");
  const [correlation, setCorrelation] = useState("");
  const timeline = useTimeline({ published_server_id: serverId || undefined, correlation_id: correlation || undefined, limit: 250 });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Select value={serverId} onChange={(event) => setServerId(event.target.value)} className="h-10 w-[220px] text-[11.5px]">
          <option value="">All servers</option>
          {(published.data ?? []).map((server) => <option key={server.id} value={server.id}>{server.alias}</option>)}
        </Select>
        <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
          <Search size={14} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-soft" />
          <Input value={correlation} onChange={(event) => setCorrelation(event.target.value)} placeholder="Correlation id…" className="pl-9" />
        </div>
        <Button variant="secondary" onClick={() => timeline.refetch()}><RefreshCw size={14} className={timeline.isFetching ? "animate-spin" : ""} /> Refresh</Button>
      </div>

      {timeline.isLoading ? <ListSkeleton rows={8} /> : timeline.isError ? (
        <InlineError title="Timeline unavailable" message={String(timeline.error)} />
      ) : (timeline.data?.events ?? []).length === 0 ? (
        <EmptyState icon={<Clock3 size={22} />} title="No events in the window" description="Adjust the server or correlation filter, or generate activity." />
      ) : (
        <div className="grid gap-4 xl:grid-cols-[1fr_260px]">
          <Card>
            <CardBody className="pt-5">
              {timeline.data ? <TimelineList timeline={timeline.data} /> : null}
            </CardBody>
          </Card>
          <Card>
            <CardHeader icon={<Activity size={15} />} title="Event mix" subtitle="Last 24 hours" />
            <CardBody className="space-y-2 pt-4">
              {Object.entries(timeline.data?.counts ?? {}).map(([kind, count]) => (
                <div key={kind} className="flex items-center gap-2">
                  <Badge tone="muted">{kind}</Badge>
                  <span className="ml-auto font-mono text-[11px] text-ink">{count}</span>
                </div>
              ))}
            </CardBody>
          </Card>
        </div>
      )}
    </div>
  );
}

function TimelineList({ timeline }: { timeline: IncidentTimeline }) {
  return (
    <div className="relative space-y-3">
      <div className="absolute bottom-2 left-[7px] top-2 w-px bg-line" />
      {timeline.events.map((event) => (
        <div key={event.id} className="relative flex gap-3">
          <span className={cn("relative z-10 mt-1.5 h-3.5 w-3.5 shrink-0 rounded-full border-2 border-surface", event.severity === "error" || event.severity === "critical" ? "bg-danger" : event.severity === "warning" ? "bg-amber" : "bg-teal")} />
          <div className="min-w-0 flex-1 rounded-xl border border-line bg-surface px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={toneFor(event.severity)}>{event.kind}</Badge>
              <span className="min-w-0 flex-1 truncate text-[11.5px] font-semibold text-ink">{event.title}</span>
              <span className="text-[9.5px] text-muted-soft">{formatDate(event.ts)}</span>
            </div>
            {event.detail ? <p className="mt-1 truncate font-mono text-[9.5px] text-muted">{event.detail}</p> : null}
            <div className="mt-1 flex flex-wrap gap-2 text-[9px] text-muted-soft">
              <span>{event.actor}</span>
              {event.correlation_id ? <span className="font-mono">corr {event.correlation_id.slice(0, 18)}</span> : null}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

function ReliabilityTab() {
  const slos = useServiceObjectives();
  const rules = useFleetAlertRules();
  const deliveries = useAlertDeliveries();
  const latency = useLatencyReport(24);
  const contention = useContentionReport(30);
  const client = useQueryClient();
  const [form, setForm] = useState({ name: "", kind: "success_rate", target: "99", threshold_ms: "2000", window_days: "30" });
  const [channel, setChannel] = useState({ kind: "webhook", target: "", message: "" });
  const [ruleEdit, setRuleEdit] = useState<{ id: string; name: string; channels: string } | null>(null);

  const createSlo = useMutation({
    mutationFn: () => apiPost("/api/v1/observability/slos", {
      name: form.name,
      kind: form.kind,
      target: Number(form.target),
      threshold_ms: Number(form.threshold_ms),
      window_days: Number(form.window_days),
    }),
    onSuccess: () => {
      toast.success("SLO created");
      setForm({ name: "", kind: "success_rate", target: "99", threshold_ms: "2000", window_days: "30" });
      client.invalidateQueries({ queryKey: ["observability"] });
    },
    onError: (error) => toast.error("Could not create SLO", { description: errorMessage(error) }),
  });

  const removeSlo = useMutation({
    mutationFn: (id: string) => apiDelete(`/api/v1/observability/slos/${id}`),
    onSuccess: () => {
      toast.success("SLO removed");
      client.invalidateQueries({ queryKey: ["observability"] });
    },
    onError: (error) => toast.error("Could not remove SLO", { description: errorMessage(error) }),
  });

  const testChannel = useMutation({
    mutationFn: () => apiPost("/api/v1/observability/alerts/test-channel", channel),
    onSuccess: (result) => {
      const data = result as { status?: string; error?: string };
      if (data.status === "SENT") toast.success("Channel delivered");
      else toast.error("Channel delivery failed", { description: data.error });
      client.invalidateQueries({ queryKey: ["observability"] });
    },
    onError: (error) => toast.error("Could not test channel", { description: errorMessage(error) }),
  });

  const saveChannels = useMutation({
    mutationFn: () => {
      if (!ruleEdit) throw new Error("No rule selected");
      let channels: unknown;
      try {
        channels = JSON.parse(ruleEdit.channels);
      } catch {
        throw new Error("Channels must be valid JSON");
      }
      return apiPut(`/api/v1/fleet/alert-rules/${ruleEdit.id}`, { channels });
    },
    onSuccess: () => {
      toast.success("Alert channels saved");
      setRuleEdit(null);
      client.invalidateQueries({ queryKey: ["fleet", "alert-rules"] });
      client.invalidateQueries({ queryKey: ["observability"] });
    },
    onError: (error) => toast.error("Could not save channels", { description: errorMessage(error) }),
  });

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MiniStat label="SLOs" value={slos.data?.length ?? 0} icon={<ShieldCheck size={14} />} />
        <MiniStat label="Open alerts" value={deliveries.data?.filter((item) => item.status === "FAILED").length ?? 0} icon={<BellRing size={14} />} />
        <MiniStat label="Command p95" value={duration(latency.data?.overall.p95_ms ?? 0)} icon={<Clock3 size={14} />} />
        <MiniStat label="Preemptions" value={contention.data?.leases.preemptions ?? 0} icon={<Square size={14} />} />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader icon={<ShieldCheck size={15} />} title="Service objectives" subtitle="Rolling attainment and error budgets" />
          <CardBody className="space-y-3 pt-4">
            {slos.isLoading ? <ListSkeleton rows={3} /> : (slos.data ?? []).map((slo) => <SloCard key={slo.id} slo={slo} onDelete={() => removeSlo.mutate(slo.id)} />)}
            <div className="rounded-xl border border-dashed border-line p-3">
              <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.14em] text-muted-soft">New objective</p>
              <div className="grid gap-2 sm:grid-cols-2">
                <Input value={form.name} onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))} placeholder="Name" />
                <Select value={form.kind} onChange={(event) => setForm((current) => ({ ...current, kind: event.target.value }))}>
                  <option value="success_rate">Success rate</option>
                  <option value="latency">Latency under threshold</option>
                  <option value="queue_wait">Queue wait under threshold</option>
                  <option value="workflow_success">Workflow success</option>
                </Select>
                <Input value={form.target} onChange={(event) => setForm((current) => ({ ...current, target: event.target.value }))} placeholder="Target %" />
                <Input value={form.threshold_ms} onChange={(event) => setForm((current) => ({ ...current, threshold_ms: event.target.value }))} placeholder="Threshold ms" />
              </div>
              <Button className="mt-2" size="sm" onClick={() => createSlo.mutate()} loading={createSlo.isPending} disabled={!form.name}><Plus size={13} /> Add objective</Button>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader icon={<BellRing size={15} />} title="Alert channels" subtitle="Rules from the Fleet workspace deliver to chat, email, or webhooks" />
          <CardBody className="space-y-3 pt-4">
            {rules.isLoading ? <ListSkeleton rows={3} /> : (rules.data ?? []).slice(0, 5).map((rule) => (
              <div key={rule.id} className="rounded-xl border border-line bg-surface p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[11.5px] font-semibold text-ink">{rule.name}</span>
                  <Badge tone={toneFor(rule.severity)}>{rule.severity}</Badge>
                  <span className="ml-auto font-mono text-[10px] text-muted">{rule.metric} {rule.operator} {rule.threshold}</span>
                  <Button size="iconSm" variant="ghost" aria-label={`Edit channels for ${rule.name}`} onClick={() => setRuleEdit({ id: rule.id, name: rule.name, channels: JSON.stringify(rule.channels ?? [], null, 2) })}>
                    <Braces size={12} />
                  </Button>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {(rule.channels ?? []).length ? rule.channels.map((item, index) => (
                    <Badge key={`${rule.id}-${index}`} tone={item.enabled ? "teal" : "muted"}>{item.kind}</Badge>
                  )) : <span className="text-[9.5px] text-muted-soft">No delivery channel</span>}
                </div>
              </div>
            ))}
            {ruleEdit ? (
              <div className="rounded-xl border border-coral/20 bg-coral-50/30 p-3">
                <div className="flex items-center gap-2">
                  <span className="text-[10px] font-bold uppercase tracking-[0.14em] text-coral-700">{ruleEdit.name} channels</span>
                  <button onClick={() => setRuleEdit(null)} className="ml-auto text-[9.5px] text-muted hover:text-ink">Cancel</button>
                </div>
                <Textarea rows={5} className="mt-2 font-mono text-[10px]" value={ruleEdit.channels} onChange={(event) => setRuleEdit((current) => current ? { ...current, channels: event.target.value } : current)} />
                <p className="mt-1 text-[9px] text-muted-soft">JSON array of {"{kind, target, enabled}"} entries. Kinds: webhook, slack, discord, teams, email.</p>
                <Button className="mt-2" size="sm" onClick={() => saveChannels.mutate()} loading={saveChannels.isPending}><Check size={13} /> Save channels</Button>
              </div>
            ) : null}
            <div className="rounded-xl border border-dashed border-line p-3">
              <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.14em] text-muted-soft">Test a channel</p>
              <div className="grid gap-2 sm:grid-cols-2">
                <Select value={channel.kind} onChange={(event) => setChannel((current) => ({ ...current, kind: event.target.value }))}>
                  <option value="webhook">Webhook</option>
                  <option value="slack">Slack</option>
                  <option value="discord">Discord</option>
                  <option value="teams">Teams</option>
                  <option value="email">Email</option>
                </Select>
                <Input value={channel.target} onChange={(event) => setChannel((current) => ({ ...current, target: event.target.value }))} placeholder={channel.kind === "email" ? "ops@example.com" : "https://…"} />
              </div>
              <Button className="mt-2" size="sm" variant="secondary" onClick={() => testChannel.mutate()} loading={testChannel.isPending} disabled={!channel.target}><BellRing size={13} /> Send test</Button>
              {deliveries.data?.length ? (
                <p className="mt-2 text-[9.5px] text-muted-soft">Last: {deliveries.data[0].channel} · {deliveries.data[0].status}</p>
              ) : null}
            </div>
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader icon={<Clock3 size={15} />} title="Command latency" subtitle="Percentiles and buckets over 24 hours" />
          <CardBody className="pt-4">
            {latency.isLoading ? <TableSkeleton rows={4} cols={3} /> : latency.data ? <LatencyView summary={latency.data.overall} /> : null}
          </CardBody>
        </Card>
        <Card>
          <CardHeader icon={<Square size={15} />} title="Lease contention" subtitle="Queue waiting, preemption, and hold time" />
          <CardBody className="pt-4">
            {contention.isLoading ? <ListSkeleton rows={4} /> : contention.data ? (
              <div className="grid grid-cols-2 gap-2">
                <ContentionStat label="Avg wait" value={`${contention.data.queue.avg_wait_sec.toFixed(1)} s`} />
                <ContentionStat label="p95 wait" value={`${contention.data.queue.p95_wait_sec.toFixed(1)} s`} />
                <ContentionStat label="Waiting now" value={String(contention.data.queue.waiting)} />
                <ContentionStat label="Held hours" value={contention.data.leases.held_hours.toFixed(1)} />
                <ContentionStat label="Shared readers" value={String(contention.data.leases.shared_read)} />
                <ContentionStat label="Break-glass" value={String(contention.data.leases.break_glass)} />
              </div>
            ) : null}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function SloCard({ slo, onDelete }: { slo: ServiceObjective; onDelete: () => void }) {
  const status = slo.status;
  return (
    <div className="rounded-xl border border-line bg-surface p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[11.5px] font-semibold text-ink">{slo.name}</span>
        <Badge tone={toneFor(status?.status ?? "no_data")}>{status?.status?.replaceAll("_", " ") ?? "unknown"}</Badge>
        <button onClick={onDelete} className="ml-auto text-muted-soft transition-colors hover:text-danger" aria-label="Delete SLO"><Trash2 size={12} /></button>
      </div>
      <div className="mt-1 flex items-center gap-2 text-[10px] text-muted">
        <span>{slo.kind.replaceAll("_", " ")}</span>
        <span>target {slo.target}%</span>
        <span>{slo.window_days}d</span>
        <span className="ml-auto font-mono">{status?.attainment?.toFixed(2) ?? "0"}%</span>
      </div>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-muted">
        <div className={cn("h-full rounded-full", (status?.budget_remaining ?? 0) > 40 ? "bg-mint" : (status?.budget_remaining ?? 0) > 15 ? "bg-amber" : "bg-danger")} style={{ width: `${Math.max(2, Math.min(100, status?.budget_remaining ?? 0))}%` }} />
      </div>
      <div className="mt-1 flex justify-between text-[9px] text-muted-soft">
        <span>{status?.good ?? 0}/{status?.total ?? 0} good</span>
        <span>{(status?.budget_remaining ?? 0).toFixed(1)}% budget</span>
      </div>
    </div>
  );
}

function LatencyView({ summary }: { summary: LatencySummary }) {
  const max = Math.max(...summary.histogram.map((row) => row.count), 1);
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2">
        {[["p50", summary.p50_ms], ["p90", summary.p90_ms], ["p95", summary.p95_ms], ["p99", summary.p99_ms]].map(([label, value]) => (
          <div key={String(label)} className="rounded-lg bg-surface-muted/60 px-2 py-1.5 text-center">
            <p className="text-[9px] uppercase tracking-[0.1em] text-muted-soft">{label}</p>
            <p className="font-mono text-[12px] font-semibold text-ink">{duration(Number(value))}</p>
          </div>
        ))}
      </div>
      <div className="flex h-24 items-end gap-1">
        {summary.histogram.map((row, index) => (
          <div key={index} className="flex flex-1 flex-col items-center gap-1">
            <div className="w-full rounded-t bg-teal/50" style={{ height: `${Math.max(2, (row.count / max) * 72)}px` }} title={`${row.count} commands`} />
            <span className="text-[7.5px] text-muted-soft">{row.le == null ? "∞" : row.le >= 1000 ? `${row.le / 1000}s` : `${row.le}ms`}</span>
          </div>
        ))}
      </div>
      <p className="text-[10px] text-muted">{summary.count} commands · avg {duration(summary.avg_ms)} · max {duration(summary.max_ms)}</p>
    </div>
  );
}

function ContentionStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface-muted/40 px-3 py-2">
      <p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-muted-soft">{label}</p>
      <p className="font-display text-[16px] font-bold text-ink">{value}</p>
    </div>
  );
}

function EvidenceTab() {
  const client = useQueryClient();
  const [verify, setVerify] = useState(false);
  const integrity = useAuditIntegrity(verify);
  const recordings = useFleetRecordings();
  const [selected, setSelected] = useState<string | null>(null);
  const playback = useRecordingPlayback(selected ?? undefined);
  const [anchorNote, setAnchorNote] = useState("");
  const published = usePublished();
  const [tail, setTail] = useState({ published_server_id: "", source: "journal", unit: "", path: "", lines: "120" });
  const [tailResult, setTailResult] = useState<{ lines: string[]; command: string; count: number } | null>(null);

  const anchor = useMutation({
    mutationFn: () => apiPost("/api/v1/observability/audit/anchor", { note: anchorNote || null }),
    onSuccess: () => {
      toast.success("Chain head anchored");
      setAnchorNote("");
      setVerify(true);
      client.invalidateQueries({ queryKey: ["observability"] });
    },
    onError: (error) => toast.error("Could not anchor", { description: errorMessage(error) }),
  });

  const runTail = useMutation({
    mutationFn: () => apiPost("/api/v1/observability/log-tail", {
      published_server_id: tail.published_server_id,
      source: tail.source,
      lines: Number(tail.lines),
      unit: tail.unit || null,
      path: tail.path || null,
    }),
    onSuccess: (result) => setTailResult(result as { lines: string[]; command: string; count: number }),
    onError: (error) => toast.error("Log tail failed", { description: errorMessage(error) }),
  });

  async function exportSiem(format: "jsonl" | "cef") {
    try {
      const text = await apiText(`/api/v1/observability/export/siem?format=${format}&limit=5000`);
      downloadText(`servermind-siem-${Date.now()}.${format}`, text);
      toast.success(`Exported ${format.toUpperCase()}`);
    } catch (error) {
      toast.error("Export failed", { description: errorMessage(error) });
    }
  }

  async function exportOtlp() {
    try {
      const data = await apiGet<Record<string, unknown>>("/api/v1/observability/export/otlp?limit=2000");
      downloadText(`servermind-otlp-${Date.now()}.json`, JSON.stringify(data, null, 2), "application/json");
      toast.success("Exported OTLP JSON");
    } catch (error) {
      toast.error("Export failed", { description: errorMessage(error) });
    }
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-4 xl:grid-cols-[1fr_1fr]">
        <Card>
          <CardHeader icon={<Fingerprint size={15} />} title="Audit integrity" subtitle="SHA-256 hash chain with operator anchors" action={<Button size="sm" variant="secondary" onClick={() => setVerify(true)} loading={integrity.isFetching}><ShieldCheck size={13} /> Verify chain</Button>} />
          <CardBody className="space-y-3 pt-4">
            {!verify ? (
              <EmptyState compact icon={<Fingerprint size={20} />} title="Verification not run" description="Verify the chain to recompute every entry hash and compare anchors." />
            ) : integrity.isLoading ? <ListSkeleton rows={3} /> : integrity.data ? <IntegrityView data={integrity.data} /> : null}
            <div className="rounded-xl border border-dashed border-line p-3">
              <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.14em] text-muted-soft">Anchor the current head</p>
              <div className="flex gap-2">
                <Input value={anchorNote} onChange={(event) => setAnchorNote(event.target.value)} placeholder="Change ticket or reason" />
                <Button variant="dark" onClick={() => anchor.mutate()} loading={anchor.isPending}><Anchor size={13} /> Anchor</Button>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => exportSiem("jsonl")}><FileDown size={13} /> SIEM JSONL</Button>
              <Button size="sm" variant="secondary" onClick={() => exportSiem("cef")}><FileDown size={13} /> CEF</Button>
              <Button size="sm" variant="secondary" onClick={exportOtlp}><Download size={13} /> OTLP JSON</Button>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader icon={<TerminalSquare size={15} />} title="Per-server log tail" subtitle="Journald, file, or container logs without a second terminal" />
          <CardBody className="space-y-2 pt-4">
            <Select value={tail.published_server_id} onChange={(event) => setTail((current) => ({ ...current, published_server_id: event.target.value }))}>
              <option value="">Choose a published server</option>
              {(published.data ?? []).map((server) => <option key={server.id} value={server.id}>{server.alias}</option>)}
            </Select>
            <div className="grid gap-2 sm:grid-cols-3">
              <Select value={tail.source} onChange={(event) => setTail((current) => ({ ...current, source: event.target.value }))}>
                <option value="journal">journald</option>
                <option value="file">file</option>
                <option value="docker">docker</option>
              </Select>
              <Input value={tail.lines} onChange={(event) => setTail((current) => ({ ...current, lines: event.target.value }))} placeholder="Lines" />
              {tail.source === "journal" ? <Input value={tail.unit} onChange={(event) => setTail((current) => ({ ...current, unit: event.target.value }))} placeholder="Unit (optional)" /> : tail.source === "file" ? <Input value={tail.path} onChange={(event) => setTail((current) => ({ ...current, path: event.target.value }))} placeholder="/var/log/app.log" /> : <Input value={tail.unit} onChange={(event) => setTail((current) => ({ ...current, unit: event.target.value }))} placeholder="Container" />}
            </div>
            <Button size="sm" onClick={() => runTail.mutate()} loading={runTail.isPending} disabled={!tail.published_server_id}><Play size={13} /> Read logs</Button>
            {tailResult ? (
              <div className="mt-2">
                <p className="mb-1 font-mono text-[9px] text-muted-soft">{tailResult.command} · {tailResult.count} lines</p>
                <pre className="max-h-56 overflow-auto rounded-xl bg-[#101720] p-3 font-mono text-[9.5px] leading-relaxed text-white/75">{tailResult.lines.join("\n")}</pre>
              </div>
            ) : null}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader icon={<Play size={15} />} title="Session recordings" subtitle="Play back exactly what an agent or operator ran" />
        <CardBody className="pt-4">
          {recordings.isLoading ? <TableSkeleton rows={4} cols={4} /> : (recordings.data ?? []).length === 0 ? (
            <EmptyState compact icon={<Play size={20} />} title="No recordings" description="Enable fleet session recording to capture command transcripts." />
          ) : (
            <div className="grid gap-4 xl:grid-cols-[280px_1fr]">
              <div className="max-h-[380px] space-y-1 overflow-y-auto">
                {(recordings.data ?? []).map((recording) => (
                  <button key={recording.id} onClick={() => setSelected(recording.id)} className={cn("w-full rounded-xl border border-line px-3 py-2 text-left transition-colors hover:bg-surface-muted/50", selected === recording.id && "border-coral/30 bg-coral-50/40")}>
                    <p className="truncate text-[11px] font-semibold text-ink">{recording.actor_name ?? recording.actor_type}</p>
                    <p className="text-[9.5px] text-muted-soft">{recording.entry_count} commands · {relative(recording.started_at)}</p>
                  </button>
                ))}
              </div>
              <div>
                {!selected ? <EmptyState compact icon={<Play size={20} />} title="Choose a recording" /> : playback.isLoading ? <ListSkeleton rows={4} /> : playback.data ? (
                  <RecordingPlayer data={playback.data} />
                ) : null}
              </div>
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function IntegrityView({ data }: { data: AuditIntegrity }) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={data.valid ? "mint" : "danger"} dot>{data.valid ? "chain valid" : "chain broken"}</Badge>
        <span className="text-[10.5px] text-muted">{data.verified}/{data.total} entries verified</span>
        <span className="ml-auto font-mono text-[9.5px] text-muted-soft">head #{data.head.seq}</span>
      </div>
      {data.broken ? (
        <div className="rounded-lg border border-danger/20 bg-danger/5 p-2 text-[10.5px] text-danger">
          Broken at seq {data.broken.seq}: {data.broken.reason.replaceAll("_", " ")}
        </div>
      ) : null}
      <div className="space-y-1">
        {data.anchors.slice(-4).map((item) => (
          <div key={item.id} className="flex items-center gap-2 rounded-lg border border-line px-2 py-1.5 text-[10px]">
            <Badge tone={item.pruned ? "muted" : item.valid ? "mint" : "danger"}>{item.pruned ? "pruned" : item.valid ? "ok" : "mismatch"}</Badge>
            <span className="text-ink">#{item.seq}</span>
            <span className="truncate text-muted">{item.note || item.actor}</span>
            <span className="ml-auto shrink-0 text-muted-soft">{relative(item.created_at)}</span>
          </div>
        ))}
      </div>
      <p className="font-mono text-[9px] text-muted-soft">{data.algorithm} · {data.head.entry_hash.slice(0, 24)}…</p>
    </div>
  );
}

function RecordingPlayer({ data }: { data: RecordingPlayback }) {
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const events = data.events;
  const current = events[index];

  useEffect(() => {
    if (!playing) return;
    const timer = window.setTimeout(() => {
      setIndex((value) => {
        if (value + 1 >= events.length) {
          setPlaying(false);
          return value;
        }
        return value + 1;
      });
    }, Math.max(500, Number(current?.duration_ms ?? 800)));
    return () => window.clearTimeout(timer);
  }, [playing, index, events.length, current?.duration_ms]);

  if (!events.length) return <EmptyState compact icon={<Play size={20} />} title="Recording is empty" />;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant={playing ? "secondary" : "primary"} onClick={() => setPlaying((value) => !value)}>
          {playing ? <Pause size={13} /> : <Play size={13} />} {playing ? "Pause" : "Play"}
        </Button>
        <input type="range" min={0} max={Math.max(0, events.length - 1)} value={index} onChange={(event) => setIndex(Number(event.target.value))} className="min-w-[140px] flex-1 accent-coral" />
        <span className="font-mono text-[10px] text-muted">{index + 1}/{events.length}</span>
      </div>
      <div className="max-h-[300px] overflow-auto rounded-xl bg-[#101720] p-3 font-mono text-[10px] leading-relaxed text-white/75">
        {events.slice(0, index + 1).map((event) => (
          <div key={event.index} className="mb-2">
            <p className="text-mint">$ {event.command}</p>
            {event.stdout ? <pre className="whitespace-pre-wrap text-white/70">{event.stdout}</pre> : null}
            {event.stderr ? <pre className="whitespace-pre-wrap text-[#FF9A9A]">{event.stderr}</pre> : null}
          </div>
        ))}
      </div>
      <p className="text-[9.5px] text-muted-soft">{duration(current?.offset_ms ?? 0)} into the session · {duration(data.duration_ms)} total</p>
    </div>
  );
}

function SavedTab() {
  const searches = useSavedSearches();
  const client = useQueryClient();
  const liveLogs = useAppStore((state) => state.logs);
  const [form, setForm] = useState({ name: "", kind: "audit", query: '{"level":"WARNING","limit":100}' });
  const [run, setRun] = useState<{ name: string; items: unknown[] } | null>(null);
  const [liveFilter, setLiveFilter] = useState("");

  const create = useMutation({
    mutationFn: () => {
      let query: Record<string, unknown>;
      try {
        query = JSON.parse(form.query) as Record<string, unknown>;
      } catch {
        throw new Error("Query must be valid JSON");
      }
      return apiPost("/api/v1/observability/saved-searches", { name: form.name, kind: form.kind, query });
    },
    onSuccess: () => {
      toast.success("Saved search created");
      setForm((current) => ({ ...current, name: "" }));
      client.invalidateQueries({ queryKey: ["observability"] });
    },
    onError: (error) => toast.error("Could not save", { description: errorMessage(error) }),
  });

  const execute = useMutation({
    mutationFn: (id: string) => apiPost<{ name: string; items: unknown[] }>(`/api/v1/observability/saved-searches/${id}/run`),
    onSuccess: (data) => setRun(data),
    onError: (error) => toast.error("Could not run search", { description: errorMessage(error) }),
  });

  const remove = useMutation({
    mutationFn: (id: string) => apiDelete(`/api/v1/observability/saved-searches/${id}`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["observability"] }),
  });

  const live = useMemo(() => {
    if (!liveFilter) return liveLogs.slice(0, 20);
    const needle = liveFilter.toLowerCase();
    return liveLogs.filter((entry) => `${entry.message} ${entry.action} ${entry.category}`.toLowerCase().includes(needle)).slice(0, 20);
  }, [liveFilter, liveLogs]);

  return (
    <div className="grid gap-4 xl:grid-cols-[1.1fr_1fr]">
      <Card>
        <CardHeader icon={<Braces size={15} />} title="Saved searches" subtitle="Reusable audit, timeline, trace, and correlation views" />
        <CardBody className="space-y-3 pt-4">
          {searches.isLoading ? <ListSkeleton rows={4} /> : (searches.data ?? []).length === 0 ? (
            <EmptyState compact icon={<Braces size={20} />} title="No saved searches" />
          ) : (
            (searches.data ?? []).map((item) => <SavedSearchRow key={item.id} item={item} onRun={() => execute.mutate(item.id)} onDelete={() => remove.mutate(item.id)} />)
          )}
          <div className="rounded-xl border border-dashed border-line p-3">
            <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.14em] text-muted-soft">New saved search</p>
            <div className="grid gap-2 sm:grid-cols-2">
              <Input value={form.name} onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))} placeholder="Name" />
              <Select value={form.kind} onChange={(event) => setForm((current) => ({ ...current, kind: event.target.value }))}>
                <option value="audit">Audit</option>
                <option value="traces">Traces</option>
                <option value="timeline">Timeline</option>
                <option value="correlation">Correlation</option>
              </Select>
            </div>
            <Textarea rows={4} className="mt-2 font-mono text-[10px]" value={form.query} onChange={(event) => setForm((current) => ({ ...current, query: event.target.value }))} />
            <Button className="mt-2" size="sm" onClick={() => create.mutate()} loading={create.isPending} disabled={!form.name}><Plus size={13} /> Save</Button>
          </div>
          {run ? (
            <div className="rounded-xl border border-line bg-surface-muted/40 p-3">
              <p className="mb-2 text-[10.5px] font-semibold text-ink">{run.name}</p>
              <div className="max-h-56 space-y-1 overflow-y-auto">
                {run.items.length === 0 ? <p className="text-[10px] text-muted-soft">No matches.</p> : run.items.map((item, index) => (
                  <pre key={index} className="truncate rounded bg-surface px-2 py-1 font-mono text-[9px] text-muted">{JSON.stringify(item)}</pre>
                ))}
              </div>
            </div>
          ) : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader icon={<Activity size={15} />} title="Live tail" subtitle="Filter the audit stream as it arrives" action={<Badge tone="mint" dot>{liveLogs.length} buffered</Badge>} />
        <CardBody className="space-y-2 pt-4">
          <div className="relative">
            <Search size={14} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-soft" />
            <Input value={liveFilter} onChange={(event) => setLiveFilter(event.target.value)} placeholder="Filter messages, actions, categories…" className="pl-9" />
          </div>
          <div className="max-h-[420px] space-y-1.5 overflow-y-auto">
            {live.length === 0 ? <EmptyState compact icon={<Activity size={20} />} title="No live events" description="Open the console and keep this page open to watch the stream." /> : live.map((entry) => (
              <div key={entry.id} className="rounded-lg border border-line bg-surface px-2.5 py-1.5">
                <div className="flex items-center gap-2">
                  <Badge tone={toneFor(entry.level)}>{entry.level}</Badge>
                  <span className="truncate text-[10.5px] font-semibold text-ink">{entry.message}</span>
                  <span className="ml-auto shrink-0 text-[9px] text-muted-soft">{relative(entry.timestamp)}</span>
                </div>
                <p className="truncate font-mono text-[9px] text-muted-soft">{entry.action} · {entry.category}</p>
              </div>
            ))}
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

function SavedSearchRow({ item, onRun, onDelete }: { item: SavedSearch; onRun: () => void; onDelete: () => void }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2">
      <Badge tone="teal">{item.kind}</Badge>
      <div className="min-w-0 flex-1">
        <p className="truncate text-[11px] font-semibold text-ink">{item.name}</p>
        <p className="truncate font-mono text-[9px] text-muted-soft">{JSON.stringify(item.query)}</p>
      </div>
      <Button size="iconSm" variant="ghost" onClick={onRun} aria-label="Run saved search"><Play size={12} /></Button>
      <Button size="iconSm" variant="ghost" onClick={onDelete} aria-label="Delete saved search"><Trash2 size={12} /></Button>
    </div>
  );
}
