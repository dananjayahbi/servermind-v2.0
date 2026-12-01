"use client";

import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Cpu,
  Gauge,
  HardDrive,
  MemoryStick,
  RefreshCw,
  Server,
  Timer,
  TrendingUp,
  Users,
  Zap,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { ChartSkeleton, KpiSkeleton, TableSkeleton } from "@/components/ui/skeleton";
import { CommandAreaChart, DailyBars } from "@/components/charts/command-chart";
import { KpiCard, Donut, MiniBars } from "@/components/charts";
import { useAnalytics, usePublished } from "@/lib/queries";
import { apiPost } from "@/lib/api";
import { cn, pct, relative } from "@/lib/utils";
import { toast } from "sonner";
import { errorMessage } from "@/lib/utils";

export default function AnalyticsPage() {
  const client = useQueryClient();
  const analytics = useAnalytics();
  const published = usePublished();
  const [collecting, setCollecting] = useState<string | null>(null);

  const collect = useMutation({
    mutationFn: (serverId: string) => apiPost(`/api/v1/servers/published/${serverId}/collect`),
    onSuccess: () => {
      toast.success("Metrics sampled");
      client.invalidateQueries({ queryKey: ["analytics"] });
      client.invalidateQueries({ queryKey: ["published"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
    onSettled: () => setCollecting(null),
  });

  const data = analytics.data;
  const kpis = data?.kpis;
  const commandSpark = useMemo(() => data?.command_series.slice(-18).map((point) => point.total) ?? [], [data]);
  const successSpark = useMemo(() => data?.command_series.slice(-18).map((point) => point.success) ?? [], [data]);
  const failureSpark = useMemo(() => data?.command_series.slice(-18).map((point) => point.failed) ?? [], [data]);

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-mint" />
            Observability
          </>
        }
        title="Analytics"
        description="Command volume, agent pressure, lease utilization, and host health in one view."
        meta={
          <>
            <Badge tone="mint" dot>Live aggregates</Badge>
            <Badge tone="muted">Sampled {data ? relative(data.generated_at) : "…"}</Badge>
            <Badge tone="teal">{data?.runtime.artifacts ?? 0} artifacts</Badge>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => analytics.refetch()}>
              <RefreshCw size={14} className={analytics.isFetching ? "animate-spin" : ""} />
              Refresh
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                const servers = published.data ?? [];
                for (const server of servers) collect.mutate(server.id);
              }}
              disabled={!published.data?.length || collect.isPending}
            >
              <Cpu size={14} /> Sample all servers
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        {analytics.isError ? <InlineError title="Could not load analytics" message={String(analytics.error)} /> : null}

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {analytics.isLoading ? (
            <><KpiSkeleton /><KpiSkeleton /><KpiSkeleton /><KpiSkeleton /></>
          ) : (
            <>
              <KpiCard icon={Zap} label="Commands · 24h" value={kpis?.commands_24h ?? 0} sub={`${kpis?.commands_total ?? 0} all time`} tone="coral" spark={commandSpark} delay={0} />
              <KpiCard icon={TrendingUp} label="Success volume" value={Math.max(0, (kpis?.commands_24h ?? 0) - (kpis?.errors_24h ?? 0))} sub={`${100 - (kpis?.error_rate ?? 0)}% success rate`} tone="mint" spark={successSpark} delay={0.05} />
              <KpiCard icon={Timer} label="Mean duration" value={((kpis?.avg_duration_ms ?? 0) / 1000).toFixed(2)} suffix="s" sub="per command" tone="teal" spark={failureSpark} delay={0.1} />
              <KpiCard icon={Gauge} label="Lease utilization" value={pct(kpis?.lease_utilization, 1)} sub={`${kpis?.published_available ?? 0} free · ${kpis?.published_leased ?? 0} leased`} tone="violet" spark={commandSpark.map((value) => value * 0.4)} delay={0.15} />
            </>
          )}
        </div>

        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
          {analytics.isLoading ? (
            <ChartSkeleton height={300} />
          ) : (
            <Card>
              <CardHeader
                icon={<Activity size={15} />}
                title="Command throughput"
                subtitle="Total and successful executions over 24 hours"
                action={
                  <div className="flex items-center gap-3 text-[10px] text-muted">
                    <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-coral" /> total</span>
                    <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-teal" /> success</span>
                  </div>
                }
              />
              <CardBody className="pt-2">
                <CommandAreaChart data={data?.command_series ?? []} height={320} />
              </CardBody>
            </Card>
          )}

          <Card>
            <CardHeader icon={<Users size={15} />} title="Agent & workflow load" subtitle="Current distribution" />
            <CardBody className="flex flex-col items-center gap-5 pt-5">
              <Donut
                size={160}
                thickness={14}
                segments={[
                  { value: kpis?.active_leases ?? 0, color: "#F26B3A", label: "Leased" },
                  { value: kpis?.published_available ?? 0, color: "#2FBF71", label: "Available" },
                  { value: kpis?.agents_active ?? 0, color: "#0E4B57", label: "Agents" },
                  { value: kpis?.running_workflows ?? 0, color: "#7C5CFC", label: "Runs" },
                  { value: kpis?.published_fault ?? 0, color: "#E5484D", label: "Fault" },
                ]}
                centerValue={`${kpis?.agents_active ?? 0}`}
                centerLabel="agents"
              />
              <div className="grid w-full grid-cols-2 gap-2">
                {[
                  { label: "Active leases", value: kpis?.active_leases ?? 0, color: "#F26B3A" },
                  { label: "Available", value: kpis?.published_available ?? 0, color: "#2FBF71" },
                  { label: "Workflow runs", value: kpis?.running_workflows ?? 0, color: "#7C5CFC" },
                  { label: "Faults", value: kpis?.published_fault ?? 0, color: "#E5484D" },
                ].map((item) => (
                  <div key={item.label} className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                    <div className="flex items-center gap-1.5 text-[9px] text-muted">
                      <span className="h-1.5 w-1.5 rounded-full" style={{ background: item.color }} />
                      {item.label}
                    </div>
                    <p className="mt-1 text-[15px] font-bold text-ink tabular">{item.value}</p>
                  </div>
                ))}
              </div>
            </CardBody>
          </Card>
        </div>

        <div className="grid gap-4 lg:grid-cols-3">
          <Card>
            <CardHeader icon={<BarChart3 size={15} />} title="Week volume" subtitle="Commands per day" />
            <CardBody className="pt-4">
              <DailyBars data={data?.command_daily ?? []} height={180} />
            </CardBody>
          </Card>
          <Card>
            <CardHeader icon={<AlertTriangle size={15} />} title="Errors · 24h" subtitle="Failed commands and exit codes" />
            <CardBody className="flex h-full flex-col items-center justify-center gap-2 pt-4">
              <p className="font-display text-[46px] font-extrabold leading-none text-danger tabular">{kpis?.errors_24h ?? 0}</p>
              <p className="text-[11px] font-semibold text-muted">{pct(kpis?.error_rate, 1)} of all commands</p>
              <div className="mt-2 w-full">
                <MiniBars data={failureSpark} color="#E5484D" height={54} />
              </div>
            </CardBody>
          </Card>
          <Card>
            <CardHeader icon={<Server size={15} />} title="Top servers" subtitle="By command volume" />
            <CardBody className="space-y-3 pt-4">
              {!data?.top_servers.length ? (
                <EmptyState compact icon={<Activity size={18} />} title="No traffic" description="Command volume by server will appear here." />
              ) : (
                data.top_servers.map((server, index) => {
                  const max = Math.max(...data.top_servers.map((item) => item.count), 1);
                  return (
                    <div key={server.published_server_id}>
                      <div className="mb-1 flex justify-between text-[10.5px]">
                        <span className="font-medium text-ink-soft">{server.alias}</span>
                        <span className="font-bold text-ink tabular">{server.count}</span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-[#F1EEE7]">
                        <div className="h-full rounded-full" style={{ width: `${(server.count / max) * 100}%`, background: index === 0 ? "#F26B3A" : index === 1 ? "#0E4B57" : "#8A94A0" }} />
                      </div>
                    </div>
                  );
                })
              )}
            </CardBody>
          </Card>
        </div>

        <Card>
          <CardHeader
            icon={<Cpu size={15} />}
            title="Host pressure"
            subtitle="Latest sampled metrics per published server"
            action={<Badge tone="muted">{published.data?.length ?? 0} servers</Badge>}
          />
          {published.isLoading ? (
            <div className="p-4"><TableSkeleton rows={4} cols={6} /></div>
          ) : !published.data?.length ? (
            <CardBody><EmptyState compact icon={<Server size={18} />} title="No published servers" description="Publish a server to start sampling host metrics." /></CardBody>
          ) : (
            <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
              {published.data.map((server) => (
                <div key={server.id} className="rounded-2xl border border-line bg-surface-muted/40 p-4">
                  <div className="flex items-center gap-2">
                    <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-50 text-teal"><Server size={14} /></span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[11.5px] font-bold text-ink">{server.alias}</p>
                      <p className="truncate font-mono text-[9px] text-muted">{server.profile.hostname}</p>
                    </div>
                    <StatusBadge status={server.status} />
                  </div>
                  <div className="mt-3 space-y-2.5">
                    {[
                      { label: "CPU", value: server.metrics?.cpu_percent, icon: Cpu, color: "bg-coral" },
                      { label: "Memory", value: server.metrics?.mem_percent, icon: MemoryStick, color: "bg-teal" },
                      { label: "Disk", value: server.metrics?.disk_percent, icon: HardDrive, color: "bg-violet" },
                    ].map((item) => (
                      <div key={item.label}>
                        <div className="mb-1 flex justify-between text-[9px] text-muted">
                          <span className="inline-flex items-center gap-1"><item.icon size={9} /> {item.label}</span>
                          <span className="font-semibold text-ink tabular">{pct(item.value ?? null)}</span>
                        </div>
                        <div className="h-1.5 overflow-hidden rounded-full bg-[#E9E5DC]">
                          <div className={cn("h-full rounded-full", item.color)} style={{ width: `${Math.min(100, item.value ?? 0)}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    className="mt-3 w-full"
                    loading={collect.isPending && collecting === server.id}
                    onClick={() => { setCollecting(server.id); collect.mutate(server.id); }}
                  >
                    <RefreshCw size={12} /> Sample now
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
