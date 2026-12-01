"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import {
  Activity,
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Clock3,
  Cpu,
  GitBranch,
  KeyRound,
  Layers3,
  Plus,
  RadioTower,
  RefreshCw,
  Server,
  ShieldCheck,
  TerminalSquare,
  Timer,
  Users,
  Waypoints,
  Zap,
} from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader, SectionTitle } from "@/components/ui/card";
import { EmptyState, Spinner, InlineError } from "@/components/ui/feedback";
import { KpiCard, Donut, MiniBars } from "@/components/charts";
import { CommandAreaChart } from "@/components/charts/command-chart";
import {
  ChartSkeleton,
  KpiSkeleton,
  ListSkeleton,
  TableSkeleton,
} from "@/components/ui/skeleton";
import {
  useAccessRequests,
  useAgents,
  useAnalytics,
  useConnections,
  useLogs,
  useProfiles,
  usePublished,
} from "@/lib/queries";
import { apiPost } from "@/lib/api";
import { cn, pct, relative, statusTone } from "@/lib/utils";
import type { AnalyticsSummary, PublishedServer } from "@/types";
import { PublishDialog } from "@/components/servers/PublishDialog";

const quickActions = [
  { label: "Publish server", href: "/servers?publish=1", icon: RadioTower, tone: "bg-coral-50 text-coral" },
  { label: "Add profile", href: "/servers?new=1", icon: Plus, tone: "bg-teal-50 text-teal" },
  { label: "Agent key", href: "/agents?new=1", icon: Bot, tone: "bg-mint/10 text-[#177A46]" },
  { label: "New workflow", href: "/workflows?new=1", icon: GitBranch, tone: "bg-violet/10 text-violet" },
  { label: "Open terminal", href: "/terminal", icon: TerminalSquare, tone: "bg-sky/10 text-sky" },
  { label: "MCP setup", href: "/mcp", icon: Waypoints, tone: "bg-amber/10 text-[#9A6411]" },
];

function series(data: AnalyticsSummary | undefined): number[] {
  const values = data?.command_series.map((point) => point.total) ?? [];
  if (values.length >= 2) return values.slice(-18);
  return [0, 0, 1, 0, 2, 1, 3, 2, 4, 2, 5, 3, 6, 4, 5, 7, 6, 8];
}

export default function DashboardPage() {
  const router = useRouter();
  const client = useQueryClient();
  const analytics = useAnalytics();
  const published = usePublished();
  const connections = useConnections();
  const access = useAccessRequests("PENDING");
  const profiles = useProfiles();
  const agents = useAgents();
  const logs = useLogs({ limit: 7 });
  const [publishOpen, setPublishOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const data = analytics.data;
  const kpis = data?.kpis;
  const spark = useMemo(() => series(data), [data]);
  const publishedServers = published.data ?? [];
  const activeConnections = (connections.data ?? []).filter((connection) => connection.state !== "DISCONNECTED");

  const approve = useMutation({
    mutationFn: (requestId: string) =>
      apiPost(`/api/v1/access-requests/${requestId}/approve`, {}),
    onSuccess: () => {
      toast.success("Access approved", { description: "The server was published for the agent." });
      client.invalidateQueries({ queryKey: ["access"] });
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      client.invalidateQueries({ queryKey: ["connections"] });
    },
    onError: (error) => toast.error(String(error)),
  });

  async function refresh() {
    setRefreshing(true);
    try {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["analytics"] }),
        client.invalidateQueries({ queryKey: ["published"] }),
        client.invalidateQueries({ queryKey: ["connections"] }),
        client.invalidateQueries({ queryKey: ["logs"] }),
      ]);
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-mint" />
            Live operations
          </>
        }
        title="Control room"
        description="One calm surface for every exposed server, lease, agent, and command."
        meta={
          <>
            <Badge tone={data?.health.status === "ok" ? "mint" : "danger"} dot>
              Backend {data?.health.status ?? "checking"}
            </Badge>
            <Badge tone="teal" dot>
              MCP gateway {data?.health.mcp_enabled ? "armed" : "disabled"}
            </Badge>
            <Badge tone="muted">Loopback only</Badge>
            <span className="text-[10.5px] text-muted-soft">
              Uptime {Math.floor((data?.health.uptime_sec ?? 0) / 60)}m · {agents.data?.filter((agent) => agent.status === "ACTIVE").length ?? 0} active agents
            </span>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={refresh} disabled={refreshing}>
              <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
              Refresh
            </Button>
            <Button onClick={() => setPublishOpen(true)}>
              <RadioTower size={15} />
              Publish server
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        {analytics.isError ? (
          <InlineError
            title="The backend is not responding"
            message={String(analytics.error)}
            action={
              <Button size="sm" variant="secondary" onClick={() => analytics.refetch()}>
                Try again
              </Button>
            }
          />
        ) : null}

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {analytics.isLoading ? (
            <>
              <KpiSkeleton />
              <KpiSkeleton />
              <KpiSkeleton />
              <KpiSkeleton />
            </>
          ) : (
            <>
              <KpiCard
                icon={Server}
                label="Published servers"
                value={kpis?.published_total ?? 0}
                sub={`${kpis?.published_available ?? 0} available · ${kpis?.published_leased ?? 0} leased · ${kpis?.published_fault ?? 0} fault`}
                tone="coral"
                delay={0}
              >
                <div className="mt-4 grid grid-cols-3 gap-1.5 text-[9px]">
                  <div className="rounded-lg bg-surface-muted px-2 py-1.5">
                    <span className="block text-muted-soft">free</span>
                    <span className="font-bold text-ink tabular">{kpis?.published_available ?? 0}</span>
                  </div>
                  <div className="rounded-lg bg-surface-muted px-2 py-1.5">
                    <span className="block text-muted-soft">leased</span>
                    <span className="font-bold text-ink tabular">{kpis?.published_leased ?? 0}</span>
                  </div>
                  <div className="rounded-lg bg-surface-muted px-2 py-1.5">
                    <span className="block text-muted-soft">fault</span>
                    <span className="font-bold text-ink tabular">{kpis?.published_fault ?? 0}</span>
                  </div>
                </div>
              </KpiCard>
              <KpiCard
                icon={ShieldCheck}
                label="Active leases"
                value={kpis?.active_leases ?? 0}
                sub={`${pct(kpis?.lease_utilization)} utilization`}
                tone="teal"
                delay={0.05}
              >
                <div className="mt-4 grid grid-cols-3 gap-1.5 text-[9px]">
                  <div className="rounded-lg bg-surface-muted px-2 py-1.5">
                    <span className="block text-muted-soft">active</span>
                    <span className="font-bold text-ink tabular">{kpis?.active_leases ?? 0}</span>
                  </div>
                  <div className="rounded-lg bg-surface-muted px-2 py-1.5">
                    <span className="block text-muted-soft">free</span>
                    <span className="font-bold text-ink tabular">{kpis?.published_available ?? 0}</span>
                  </div>
                  <div className="rounded-lg bg-surface-muted px-2 py-1.5">
                    <span className="block text-muted-soft">agents</span>
                    <span className="font-bold text-ink tabular">{kpis?.agents_active ?? 0}</span>
                  </div>
                </div>
              </KpiCard>
              <KpiCard
                icon={Zap}
                label="Commands · 24h"
                value={kpis?.commands_24h ?? 0}
                sub={`${kpis?.errors_24h ?? 0} failures · ${kpis?.error_rate ?? 0}% error rate`}
                tone="amber"
                spark={data?.command_series.slice(-18).map((point) => point.success) ?? []}
                delay={0.1}
              />
              <KpiCard
                icon={Timer}
                label="Mean response"
                value={((kpis?.avg_duration_ms ?? 0) / 1000).toFixed(2)}
                suffix="s"
                sub={`${kpis?.commands_total ?? 0} commands recorded`}
                tone="violet"
                delay={0.15}
              >
                <div className="mt-4 flex h-1.5 overflow-hidden rounded-full bg-[#F1EEE7]">
                  <span
                    className="rounded-full bg-mint"
                    style={{
                      width: kpis?.commands_total
                        ? `${Math.max(0, Math.min(100, 100 - (kpis.error_rate ?? 0)))}%`
                        : "0%",
                    }}
                  />
                  <span
                    className="rounded-full bg-danger"
                    style={{
                      width: kpis?.commands_total
                        ? `${Math.max(0, Math.min(100, kpis.error_rate ?? 0))}%`
                        : "0%",
                    }}
                  />
                </div>
              </KpiCard>
            </>
          )}
        </div>

        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_330px]">
          <div className="space-y-4">
            {analytics.isLoading ? (
              <ChartSkeleton />
            ) : (
              <Card className="overflow-hidden">
                <div className="flex flex-wrap items-start justify-between gap-4 p-5 pb-0">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-coral-50 text-coral">
                        <Activity size={14} />
                      </span>
                      <h3 className="text-[14px] font-bold text-ink">Command throughput</h3>
                    </div>
                    <p className="mt-1 text-[11.5px] text-muted">
                      Commands executed by agents and workflows over the last 24 hours.
                    </p>
                  </div>
                  <div className="flex items-center gap-3 text-[10px] font-medium text-muted">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-full bg-coral" /> total
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-full bg-teal" /> successful
                    </span>
                  </div>
                </div>
                <div className="px-2 pb-2 pt-3">
                  {data?.command_series.length ? (
                    <CommandAreaChart data={data.command_series} height={250} />
                  ) : (
                    <div className="flex h-[250px] items-center justify-center text-[12px] text-muted">
                      No commands yet. Claim a server from an agent to start the stream.
                    </div>
                  )}
                </div>
              </Card>
            )}

            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.9fr)]">
              <Card>
                <CardHeader
                  icon={<Layers3 size={15} />}
                  title="Exposure board"
                  subtitle="Published servers and current load"
                  action={
                    <Link href="/servers" className="text-[10.5px] font-semibold text-coral hover:underline">
                      Manage
                    </Link>
                  }
                />
                <CardBody className="pt-4">
                  {published.isLoading ? (
                    <div className="flex h-40 items-end gap-3">
                      {[0, 1, 2, 3].map((index) => (
                        <div key={index} className="flex-1 space-y-2">
                          <div className="skeleton mx-auto h-32 w-full rounded-t-2xl" />
                          <div className="skeleton mx-auto h-2.5 w-2/3" />
                        </div>
                      ))}
                    </div>
                  ) : publishedServers.length === 0 ? (
                    <EmptyState
                      compact
                      icon={<RadioTower size={18} />}
                      title="No servers published"
                      description="Publish a profile so agents can see it and request a lease."
                      action={
                        <Button size="sm" onClick={() => setPublishOpen(true)}>
                          <Plus size={13} /> Publish first server
                        </Button>
                      }
                    />
                  ) : (
                    <div className="flex h-44 items-end gap-2.5">
                      {publishedServers.slice(0, 7).map((server, index) => {
                        const load = server.metrics?.cpu_percent ?? null;
                        const height = load == null ? 38 + ((index * 13) % 34) : Math.min(100, Math.max(12, load));
                        const color = server.status === "FAULT" ? "#E5484D" : server.status === "LEASED" ? "#F26B3A" : "#0E4B57";
                        return (
                          <Link
                            key={server.id}
                            href={`/servers`}
                            className="group flex h-full flex-1 flex-col items-center justify-end gap-2"
                          >
                            <span className="text-[10px] font-bold text-ink tabular opacity-0 transition-opacity group-hover:opacity-100">
                              {load == null ? "—" : `${Math.round(load)}%`}
                            </span>
                            <motion.div
                              initial={{ height: 0 }}
                              animate={{ height: `${height}%` }}
                              transition={{ duration: 0.7, delay: index * 0.04, ease: "easeOut" }}
                              className="relative w-full max-w-[62px] overflow-hidden rounded-t-2xl rounded-b-md"
                              style={{ backgroundColor: color }}
                            >
                              <div className="absolute inset-x-0 top-0 h-1/3 bg-white/10" />
                              <div className="absolute inset-x-0 bottom-0 h-1/2 bg-black/5" />
                            </motion.div>
                            <span className="max-w-full truncate text-[9.5px] font-medium text-muted">
                              {server.alias}
                            </span>
                          </Link>
                        );
                      })}
                    </div>
                  )}
                </CardBody>
              </Card>

              <Card>
                <CardHeader
                  icon={<KeyRound size={15} />}
                  title="Access requests"
                  subtitle="Agents waiting for your approval"
                  action={<Badge tone={access.data?.length ? "coral" : "muted"}>{access.data?.length ?? 0} pending</Badge>}
                />
                <CardBody className="pt-4">
                  {access.isLoading ? (
                    <ListSkeleton rows={3} />
                  ) : !access.data?.length ? (
                    <EmptyState compact icon={<CheckCircle2 size={18} />} title="Nothing waiting" description="New requests from agents will land here." />
                  ) : (
                    <div className="space-y-2">
                      {access.data.slice(0, 4).map((request) => (
                        <div key={request.id} className="rounded-xl border border-line bg-surface-muted/70 p-3">
                          <div className="flex items-start gap-2.5">
                            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-coral-50 text-[10px] font-bold text-coral">
                              {request.agent_name?.slice(0, 2).toUpperCase() ?? "AI"}
                            </div>
                            <div className="min-w-0 flex-1">
                              <p className="truncate text-[11.5px] font-semibold text-ink">
                                {request.agent_name} → {request.profile_name}
                              </p>
                              <p className="mt-0.5 line-clamp-2 text-[10.5px] leading-relaxed text-muted">
                                {request.reason}
                              </p>
                            </div>
                          </div>
                          <div className="mt-2 flex items-center justify-between">
                            <span className="text-[9.5px] text-muted-soft">{relative(request.created_at)}</span>
                            <Button
                              size="sm"
                              variant="soft"
                              onClick={() => approve.mutate(request.id)}
                              loading={approve.isPending && approve.variables === request.id}
                            >
                              Approve & publish
                            </Button>
                          </div>
                        </div>
                      ))}
                      <Link href="/access" className="block pt-1 text-center text-[10.5px] font-semibold text-coral hover:underline">
                        Review all requests
                      </Link>
                    </div>
                  )}
                </CardBody>
              </Card>
            </div>

            <Card>
              <CardHeader
                icon={<RadioTower size={15} />}
                title="Live connections"
                subtitle="Every SSH session the backend is holding"
                action={
                  <Link href="/sessions" className="text-[10.5px] font-semibold text-coral hover:underline">
                    All sessions
                  </Link>
                }
              />
              {connections.isLoading ? (
                <div className="p-4">
                  <TableSkeleton rows={4} cols={4} />
                </div>
              ) : activeConnections.length === 0 ? (
                <CardBody>
                  <EmptyState compact icon={<Server size={18} />} title="No live connections" description="Publish a server or open a workflow connection." />
                </CardBody>
              ) : (
                <div className="overflow-x-auto px-2 pb-2">
                  <table className="w-full min-w-[620px]">
                    <thead>
                      <tr className="border-b border-line text-left text-[9.5px] font-bold uppercase tracking-[0.12em] text-muted-soft">
                        <th className="px-3 py-2.5">Server</th>
                        <th className="px-3 py-2.5">State</th>
                        <th className="px-3 py-2.5">Owner</th>
                        <th className="px-3 py-2.5">Uptime</th>
                        <th className="px-3 py-2.5 text-right">Commands</th>
                        <th className="px-3 py-2.5" />
                      </tr>
                    </thead>
                    <tbody>
                      {activeConnections.slice(0, 5).map((connection) => (
                        <tr key={connection.id} className="border-b border-line/70 text-[11.5px] last:border-0 hover:bg-surface-muted/60">
                          <td className="px-3 py-3">
                            <div className="flex items-center gap-2">
                              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-teal-50 text-[9px] font-bold text-teal">
                                {connection.display_name.slice(0, 2).toUpperCase()}
                              </span>
                              <div>
                                <p className="font-semibold text-ink">{connection.display_name}</p>
                                <p className="font-mono text-[9.5px] text-muted-soft">
                                  {connection.username}@{connection.hostname}
                                </p>
                              </div>
                            </div>
                          </td>
                          <td className="px-3 py-3"><StatusBadge status={connection.state} /></td>
                          <td className="px-3 py-3">
                            <span className="capitalize text-muted">{connection.kind}</span>
                          </td>
                          <td className="px-3 py-3 text-muted">
                            {connection.connected_at ? relative(connection.connected_at) : "—"}
                          </td>
                          <td className="px-3 py-3 text-right font-semibold text-ink tabular">{connection.commands_executed}</td>
                          <td className="px-3 py-3 text-right">
                            <Link href={`/terminal?connection=${connection.id}`}>
                              <Button size="iconSm" variant="ghost" aria-label="Open terminal">
                                <TerminalSquare size={13} />
                              </Button>
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>

          <div className="space-y-4">
            <Card>
              <CardHeader icon={<Zap size={15} />} title="Quick actions" subtitle="The next useful move" />
              <CardBody className="grid grid-cols-3 gap-2 pt-4">
                {quickActions.map((action, index) => {
                  const Icon = action.icon;
                  return (
                    <motion.button
                      key={action.label}
                      initial={{ opacity: 0, scale: 0.94 }}
                      animate={{ opacity: 1, scale: 1 }}
                      transition={{ delay: 0.05 + index * 0.04 }}
                      onClick={() => router.push(action.href)}
                      className="group flex flex-col items-center gap-2 rounded-xl px-1 py-2.5 text-center transition-colors hover:bg-surface-muted"
                    >
                      <span className={cn("flex h-10 w-10 items-center justify-center rounded-full transition-transform group-hover:-translate-y-0.5", action.tone)}>
                        <Icon size={16} />
                      </span>
                      <span className="text-[9.5px] font-semibold leading-tight text-ink-soft">{action.label}</span>
                    </motion.button>
                  );
                })}
              </CardBody>
            </Card>

            <Card>
              <CardHeader icon={<Bot size={15} />} title="Fleet mix" subtitle="Lease status distribution" />
              <CardBody className="flex items-center gap-5 pt-4">
                <Donut
                  size={124}
                  segments={[
                    { value: kpis?.published_available ?? 0, color: "#2FBF71", label: "Available" },
                    { value: kpis?.published_leased ?? 0, color: "#F26B3A", label: "Leased" },
                    { value: kpis?.published_fault ?? 0, color: "#E5484D", label: "Fault" },
                    { value: Math.max(0, (kpis?.published_total ?? 0) - (kpis?.published_available ?? 0) - (kpis?.published_leased ?? 0) - (kpis?.published_fault ?? 0)), color: "#DED9CE", label: "Other" },
                  ]}
                  centerValue={kpis?.published_total ?? 0}
                  centerLabel="servers"
                />
                <div className="flex-1 space-y-2.5">
                  {[
                    { label: "Available", value: kpis?.published_available ?? 0, color: "#2FBF71" },
                    { label: "Leased", value: kpis?.published_leased ?? 0, color: "#F26B3A" },
                    { label: "Fault", value: kpis?.published_fault ?? 0, color: "#E5484D" },
                    { label: "Agents", value: kpis?.agents_active ?? 0, color: "#0E4B57" },
                  ].map((item) => (
                    <div key={item.label} className="flex items-center gap-2 text-[11px]">
                      <span className="h-2 w-2 rounded-full" style={{ background: item.color }} />
                      <span className="text-muted">{item.label}</span>
                      <span className="ml-auto font-bold text-ink tabular">{item.value}</span>
                    </div>
                  ))}
                </div>
              </CardBody>
            </Card>

            <Card>
              <CardHeader
                icon={<Clock3 size={15} />}
                title="Recent activity"
                subtitle="Audit stream"
                action={
                  <Link href="/logs" className="text-[10.5px] font-semibold text-coral hover:underline">
                    Open log
                  </Link>
                }
              />
              <CardBody className="pt-3">
                {logs.isLoading ? (
                  <ListSkeleton rows={5} />
                ) : !logs.data?.items.length ? (
                  <EmptyState compact icon={<Activity size={18} />} title="Quiet so far" description="Session, lease, and command events will appear here." />
                ) : (
                  <div className="relative space-y-0">
                    <div className="absolute bottom-2 left-[5px] top-2 w-px bg-line" />
                    {logs.data.items.slice(0, 7).map((entry) => (
                      <div key={entry.id} className="relative flex gap-3 py-2">
                        <span
                          className={cn(
                            "relative z-10 mt-1 h-[11px] w-[11px] shrink-0 rounded-full border-2 border-surface",
                            entry.level === "ERROR" || entry.level === "CRITICAL"
                              ? "bg-danger"
                              : entry.level === "WARNING"
                                ? "bg-amber"
                                : entry.actor_type === "AGENT"
                                  ? "bg-teal"
                                  : "bg-mint",
                          )}
                        />
                        <div className="min-w-0 flex-1">
                          <p className="text-[11px] leading-snug text-ink-soft">
                            <span className="font-semibold text-ink">{entry.actor_name ?? entry.actor_type}</span>{" "}
                            {entry.message}
                          </p>
                          <p className="mt-0.5 text-[9px] text-muted-soft">
                            {relative(entry.timestamp)} · {entry.category.toLowerCase()}
                          </p>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardBody>
            </Card>
          </div>
        </div>

        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader
              icon={<Cpu size={15} />}
              title="Server pressure"
              subtitle="Latest sampled CPU and memory per published server"
              action={<Badge tone="muted">{publishedServers.length} targets</Badge>}
            />
            <CardBody className="pt-4">
              {publishedServers.length === 0 ? (
                <EmptyState compact icon={<Server size={18} />} title="No metrics yet" description="Publish a server and collect stats or let agents call get_server_stats." />
              ) : (
                <div className="space-y-3">
                  {publishedServers.slice(0, 6).map((server) => (
                    <div key={server.id} className="rounded-xl border border-line bg-surface-muted/50 p-3">
                      <div className="flex items-center gap-2">
                        <span className="h-2 w-2 rounded-full" style={{ background: server.status === "FAULT" ? "#E5484D" : server.status === "LEASED" ? "#F26B3A" : "#2FBF71" }} />
                        <span className="text-[11.5px] font-semibold text-ink">{server.alias}</span>
                        <span className="font-mono text-[9.5px] text-muted-soft">{server.profile.hostname}</span>
                        <StatusBadge status={server.status} className="ml-auto" />
                      </div>
                      <div className="mt-2.5 grid grid-cols-2 gap-4">
                        <div>
                          <div className="mb-1 flex justify-between text-[9.5px] text-muted">
                            <span>CPU</span>
                            <span className="font-semibold text-ink tabular">{pct(server.metrics?.cpu_percent)}</span>
                          </div>
                          <div className="h-1.5 overflow-hidden rounded-full bg-[#E9E5DC]">
                            <div className="h-full rounded-full bg-coral transition-all duration-700" style={{ width: `${Math.min(100, server.metrics?.cpu_percent ?? 0)}%` }} />
                          </div>
                        </div>
                        <div>
                          <div className="mb-1 flex justify-between text-[9.5px] text-muted">
                            <span>Memory</span>
                            <span className="font-semibold text-ink tabular">{pct(server.metrics?.mem_percent)}</span>
                          </div>
                          <div className="h-1.5 overflow-hidden rounded-full bg-[#E9E5DC]">
                            <div className="h-full rounded-full bg-teal transition-all duration-700" style={{ width: `${Math.min(100, server.metrics?.mem_percent ?? 0)}%` }} />
                          </div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Users size={15} />} title="Top servers" subtitle="Commands in the last 24h" />
            <CardBody className="pt-4">
              {!data?.top_servers?.length ? (
                <EmptyState compact icon={<Activity size={18} />} title="No traffic yet" description="Command volume by server appears here." />
              ) : (
                <div className="space-y-3">
                  {data.top_servers.map((server, index) => {
                    const max = Math.max(...data.top_servers.map((item) => item.count), 1);
                    return (
                      <div key={server.published_server_id}>
                        <div className="mb-1 flex items-center justify-between text-[11px]">
                          <span className="font-medium text-ink-soft">{server.alias}</span>
                          <span className="font-bold text-ink tabular">{server.count}</span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-[#F1EEE7]">
                          <motion.div
                            initial={{ width: 0 }}
                            animate={{ width: `${(server.count / max) * 100}%` }}
                            transition={{ duration: 0.7, delay: index * 0.06 }}
                            className="h-full rounded-full"
                            style={{ background: index === 0 ? "#F26B3A" : index === 1 ? "#0E4B57" : "#8A94A0" }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardBody>
          </Card>
        </div>
      </div>

      <PublishDialog
        open={publishOpen}
        onOpenChange={setPublishOpen}
        profiles={profiles.data ?? []}
        onPublished={() => undefined}
      />
    </div>
  );
}
