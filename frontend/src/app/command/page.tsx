"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  CalendarDays,
  Check,
  GitBranch,
  Layers,
  Rocket,
  Server,
  Settings2,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  Users,
  Waypoints,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { Dropdown, DropdownItem, DropdownLabel, DropdownSeparator } from "@/components/ui/dropdown";
import { CardGridSkeleton } from "@/components/ui/skeleton";
import {
  useAnalytics,
  useDeploymentOverview,
  useDeploymentRuns,
  useFleetTopology,
  useLeases,
  useWorkflows,
} from "@/lib/queries";
import { useAppStore, DEFAULT_WIDGETS } from "@/lib/store";
import { cn, relative } from "@/lib/utils";

const INTENTS = [
  {
    title: "Claim a server",
    body: "Take an exclusive, time-boxed lease and start working.",
    href: "/leases",
    icon: ShieldCheck,
    tone: "bg-teal text-white",
  },
  {
    title: "Run automation",
    body: "Start a workflow or inspect the last execution.",
    href: "/workflows",
    icon: GitBranch,
    tone: "bg-coral text-white",
  },
  {
    title: "Ship a release",
    body: "Build, transfer, switch, and verify a release.",
    href: "/deployments",
    icon: Rocket,
    tone: "bg-ink text-white",
  },
  {
    title: "Connect an agent",
    body: "Create a key and copy the MCP configuration.",
    href: "/connect",
    icon: Waypoints,
    tone: "bg-violet text-white",
  },
];

function dayLabel(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value.slice(-5) : date.toLocaleDateString(undefined, { weekday: "short" });
}

export default function CommandCenterPage() {
  const analytics = useAnalytics();
  const leases = useLeases();
  const deployments = useDeploymentOverview();
  const runs = useDeploymentRuns();
  const workflows = useWorkflows();
  const topology = useFleetTopology();
  const widgets = useAppStore((state) => state.widgets);
  const setWidgets = useAppStore((state) => state.setWidgets);
  const [customizing, setCustomizing] = useState(false);

  const activeLeases = useMemo(() => (leases.data ?? []).filter((lease) => lease.status === "ACTIVE").slice(0, 5), [leases.data]);
  const recentRuns = useMemo(() => (runs.data ?? []).slice(0, 5), [runs.data]);
  const daily = analytics.data?.command_daily ?? [];
  const maxDaily = Math.max(1, ...daily.map((item) => item.total));
  const visible = (id: string) => widgets.includes(id);

  const toggle = (id: string) => {
    setWidgets(widgets.includes(id) ? widgets.filter((item) => item !== id) : [...widgets, id]);
  };

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Intent first"
        title="Command center"
        description="Start from what you want to do. Every action lands in a leased, audited boundary."
        actions={
          <Dropdown
            trigger={
              <Button variant="secondary" size="sm">
                <Settings2 size={14} /> Widgets
              </Button>
            }
          >
            <DropdownLabel>Dashboard widgets</DropdownLabel>
            {[
              ["kpis", "Key signals"],
              ["heatmap", "Activity heatmap"],
              ["leases", "Active leases"],
              ["deployments", "Release timeline"],
              ["topology", "Fleet topology"],
              ["activity", "Recent automation"],
            ].map(([id, label]) => (
              <DropdownItem key={id} onSelect={() => toggle(id)}>
                <span className={cn("flex h-4 w-4 items-center justify-center rounded border", visible(id) ? "border-mint bg-mint text-white" : "border-line")}>
                  {visible(id) ? <Check size={11} /> : null}
                </span>
                {label}
              </DropdownItem>
            ))}
            <DropdownSeparator />
            <DropdownItem onSelect={() => setWidgets(DEFAULT_WIDGETS)}>Reset layout</DropdownItem>
          </Dropdown>
        }
        meta={
          <>
            <Badge tone="mint" dot>{analytics.data?.kpis.active_leases ?? 0} active leases</Badge>
            <Badge tone="teal">{analytics.data?.kpis.published_available ?? 0} available</Badge>
            <Badge tone="muted">{workflows.data?.length ?? 0} workflows</Badge>
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {INTENTS.map((intent) => {
            const Icon = intent.icon;
            return (
              <Link key={intent.title} href={intent.href} className="card card-hover group p-4">
                <div className="flex items-start justify-between gap-3">
                  <span className={cn("flex h-10 w-10 items-center justify-center rounded-xl shadow-sm", intent.tone)}>
                    <Icon size={18} />
                  </span>
                  <ArrowRight size={16} className="text-muted-soft transition-transform group-hover:translate-x-1 group-hover:text-coral" />
                </div>
                <p className="mt-3 text-[13px] font-bold text-ink">{intent.title}</p>
                <p className="mt-1 text-[11px] leading-relaxed text-muted">{intent.body}</p>
              </Link>
            );
          })}
        </div>

        {analytics.isLoading ? (
          <CardGridSkeleton count={4} />
        ) : (
          <>
            {visible("kpis") ? (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <KpiCard icon={Server} label="Available servers" value={analytics.data?.kpis.published_available ?? 0} sub={`${analytics.data?.kpis.published_total ?? 0} published`} tone="teal" />
                <KpiCard icon={ShieldCheck} label="Active leases" value={analytics.data?.kpis.active_leases ?? 0} sub={`${analytics.data?.kpis.lease_utilization ?? 0}% utilization`} tone="coral" />
                <KpiCard icon={Activity} label="Commands (24h)" value={analytics.data?.kpis.commands_24h ?? 0} sub={`${analytics.data?.kpis.error_rate ?? 0}% errors`} tone="mint" />
                <KpiCard icon={Users} label="Active agents" value={analytics.data?.kpis.agents_active ?? 0} sub={`${analytics.data?.kpis.running_workflows ?? 0} workflows running`} tone="violet" />
              </div>
            ) : null}

            <div className="grid gap-4 xl:grid-cols-3">
              {visible("heatmap") ? (
                <Card className="xl:col-span-2">
                  <CardHeader icon={<CalendarDays size={16} />} title="Activity heatmap" subtitle="Commands per day over the last week." />
                  <CardBody className="pt-4">
                    <div className="grid grid-cols-7 gap-2">
                      {daily.map((item) => {
                        const intensity = item.total / maxDaily;
                        return (
                          <div key={item.bucket} className="text-center">
                            <div
                              className="mx-auto flex h-20 w-full items-end rounded-xl border border-line bg-surface-muted/40 p-1"
                              title={`${item.total} commands on ${item.bucket}`}
                            >
                              <div
                                className="w-full rounded-lg bg-gradient-to-t from-teal to-mint transition-all"
                                style={{ height: `${Math.max(8, intensity * 100)}%`, opacity: 0.35 + intensity * 0.65 }}
                              />
                            </div>
                            <p className="mt-1 text-[9px] font-semibold text-muted">{dayLabel(item.bucket)}</p>
                            <p className="text-[10px] font-bold text-ink">{item.total}</p>
                          </div>
                        );
                      })}
                      {!daily.length ? <p className="col-span-7 text-[11px] text-muted">No command activity yet.</p> : null}
                    </div>
                    <div className="mt-3 flex flex-wrap gap-3 text-[10px] text-muted">
                      <span>{analytics.data?.kpis.commands_total ?? 0} total commands</span>
                      <span>{analytics.data?.kpis.avg_duration_ms ?? 0} ms average</span>
                      <span>{analytics.data?.kpis.pending_access_requests ?? 0} pending access</span>
                    </div>
                  </CardBody>
                </Card>
              ) : null}

              {visible("leases") ? (
                <Card>
                  <CardHeader
                    icon={<ShieldCheck size={16} />}
                    title="Active leases"
                    subtitle="One writer, many observers."
                    action={<Link href="/leases" className="text-[10.5px] font-semibold text-coral">View all</Link>}
                  />
                  <CardBody className="space-y-1.5 pt-4">
                    {activeLeases.map((lease) => (
                      <div key={lease.id} className="flex items-center justify-between rounded-lg border border-line px-2.5 py-2">
                        <div className="min-w-0">
                          <p className="truncate text-[11px] font-semibold text-ink">{lease.server_alias ?? lease.published_server_id}</p>
                          <p className="text-[9.5px] text-muted">{lease.agent_name ?? "agent"} · {lease.mode}</p>
                        </div>
                        <Badge tone={lease.mode === "SHARED_READ" ? "amber" : "mint"}>{lease.mode === "SHARED_READ" ? "read" : "write"}</Badge>
                      </div>
                    ))}
                    {!activeLeases.length ? <EmptyState compact icon={<ShieldCheck size={16} />} title="No active leases" action={<Link href="/leases" className="text-[10.5px] font-semibold text-coral">Claim a server</Link>} /> : null}
                  </CardBody>
                </Card>
              ) : null}
            </div>

            <div className="grid gap-4 xl:grid-cols-2">
              {visible("deployments") ? (
                <Card>
                  <CardHeader
                    icon={<Rocket size={16} />}
                    title="Release timeline"
                    subtitle={`${deployments.data?.success_rate ?? 0}% success over 24h`}
                    action={<Link href="/deployments" className="text-[10.5px] font-semibold text-coral">Open</Link>}
                  />
                  <CardBody className="space-y-2 pt-4">
                    {recentRuns.map((run) => (
                      <div key={run.id} className="flex items-center gap-2">
                        <span className={cn("h-2 w-2 shrink-0 rounded-full", run.status === "SUCCEEDED" ? "bg-mint" : run.status === "FAILED" ? "bg-danger" : "bg-amber")} />
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[11px] font-semibold text-ink">{run.release_id}</p>
                          <p className="text-[9.5px] text-muted">{run.phase} · {run.status} · {run.created_at ? relative(run.created_at) : ""}</p>
                        </div>
                      </div>
                    ))}
                    {!recentRuns.length ? <EmptyState compact icon={<Rocket size={16} />} title="No deployment runs yet" /> : null}
                  </CardBody>
                </Card>
              ) : null}

              {visible("topology") ? (
                <Card>
                  <CardHeader
                    icon={<Layers size={16} />}
                    title="Fleet topology"
                    subtitle={`${topology.data?.nodes.length ?? 0} nodes · ${topology.data?.edges.length ?? 0} edges`}
                    action={<Link href="/fleet" className="text-[10.5px] font-semibold text-coral">Inspect</Link>}
                  />
                  <CardBody className="pt-4">
                    {topology.data?.nodes.length ? (
                      <div className="relative h-[210px] overflow-hidden rounded-xl border border-line bg-surface-muted/30">
                        <svg viewBox="0 0 400 210" className="h-full w-full">
                          {(topology.data.edges ?? []).slice(0, 30).map((edge, index) => {
                            const source = topology.data!.nodes.findIndex((node) => node.id === edge.source_profile_id);
                            const target = topology.data!.nodes.findIndex((node) => node.id === edge.target_profile_id);
                            const sx = 40 + (source % 5) * 80;
                            const sy = 30 + Math.floor(source / 5) * 60;
                            const tx = 40 + (target % 5) * 80;
                            const ty = 30 + Math.floor(target / 5) * 60;
                            return <line key={`${edge.source_profile_id}-${edge.target_profile_id}-${index}`} x1={sx} y1={sy} x2={tx} y2={ty} stroke="#DED9CE" strokeWidth="1.4" />;
                          })}
                          {topology.data.nodes.slice(0, 15).map((node, index) => (
                            <g key={node.id}>
                              <circle cx={40 + (index % 5) * 80} cy={30 + Math.floor(index / 5) * 60} r={8} fill={node.maintenance ? "#F2A93B" : node.published ? "#0E4B57" : "#98A1AA"} opacity={0.9} />
                              <text x={40 + (index % 5) * 80} y={50 + Math.floor(index / 5) * 60} textAnchor="middle" fontSize="7" fill="#6D7783">{node.display_name.slice(0, 14)}</text>
                            </g>
                          ))}
                        </svg>
                      </div>
                    ) : (
                      <EmptyState compact icon={<Layers size={16} />} title="No topology yet" description="Add edges in Fleet → Topology." />
                    )}
                  </CardBody>
                </Card>
              ) : null}
            </div>

            {visible("activity") ? (
              <Card>
                <CardHeader icon={<TerminalSquare size={16} />} title="Recent automation" subtitle="Published workflows and their latest runs." action={<Link href="/workflows" className="text-[10.5px] font-semibold text-coral">Open workflows</Link>} />
                <CardBody className="grid gap-2 pt-4 sm:grid-cols-2 lg:grid-cols-3">
                  {(workflows.data ?? []).slice(0, 6).map((workflow) => (
                    <Link key={workflow.id} href={`/workflows/run?id=${workflow.id}`} className="rounded-xl border border-line p-3 transition-colors hover:bg-surface-muted">
                      <div className="flex items-center justify-between gap-2">
                        <p className="truncate text-[11.5px] font-semibold text-ink">{workflow.name}</p>
                        <Badge tone={workflow.published ? "mint" : "amber"}>{workflow.published ? "published" : "draft"}</Badge>
                      </div>
                      <p className="mt-1 line-clamp-2 text-[10px] text-muted">{workflow.description || "No description"}</p>
                    </Link>
                  ))}
                  {!workflows.data?.length ? <p className="text-[11px] text-muted">No workflows yet.</p> : null}
                </CardBody>
              </Card>
            ) : null}
          </>
        )}

        <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-dashed border-line bg-surface/60 p-3 text-[10.5px] text-muted">
          <Sparkles size={14} className="text-coral" />
          Press <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 text-[9px]">?</kbd> for shortcuts, <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 text-[9px]">g</kbd> then a letter to jump, or use Preferences for density, motion, palette, and language.
        </div>
      </div>
    </div>
  );
}
