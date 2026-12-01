"use client";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  ArrowRightLeft,
  CalendarClock,
  Clock3,
  Flame,
  Layers3,
  LockKeyhole,
  Plus,
  RefreshCw,
  ShieldCheck,
  ShieldOff,
  Timer,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { TableSkeleton, Skeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Modal } from "@/components/ui/modal";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import {
  useAgents,
  useLeaseAnalytics,
  useLeaseQueue,
  useLeases,
  usePublished,
  useReservations,
  useServerPools,
} from "@/lib/queries";
import { apiDelete, apiPost } from "@/lib/api";
import { cn, errorMessage, formatDate, relative } from "@/lib/utils";
import type { Lease, QueueEntry, Reservation, ServerPool } from "@/types";

type View = "active" | "history" | "queue" | "reservations" | "pools" | "analytics";

const VIEWS: { id: View; label: string }[] = [
  { id: "active", label: "Active" },
  { id: "queue", label: "Queue" },
  { id: "reservations", label: "Reservations" },
  { id: "pools", label: "Pools" },
  { id: "analytics", label: "Analytics" },
  { id: "history", label: "History" },
];

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function remaining(expiresAt: string): number {
  return Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000));
}

function Countdown({ expiresAt }: { expiresAt: string }) {
  const [seconds, setSeconds] = useState(() => remaining(expiresAt));
  useEffect(() => {
    const interval = setInterval(() => setSeconds(remaining(expiresAt)), 1000);
    return () => clearInterval(interval);
  }, [expiresAt]);
  const minutes = Math.floor(seconds / 60);
  const clock = `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  const tone = seconds === 0 ? "text-danger" : seconds < 120 ? "text-amber" : "text-ink";
  return <span className={cn("font-mono text-[13px] font-bold tabular", tone)}>{clock}</span>;
}

function duration(seconds: number): string {
  if (!seconds) return "—";
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  return `${(seconds / 3600).toFixed(1)}h`;
}

function localInput(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export default function LeasesPage() {
  const client = useQueryClient();
  const [view, setView] = useState<View>("active");
  const [historyStatus, setHistoryStatus] = useState("ALL");
  const leases = useLeases({ status: view === "history" && historyStatus !== "ALL" ? historyStatus : undefined });
  const queue = useLeaseQueue("WAITING");
  const reservations = useReservations();
  const pools = useServerPools();
  const published = usePublished();
  const agents = useAgents();
  const analytics = useLeaseAnalytics(30);

  const [revoking, setRevoking] = useState<Lease | null>(null);
  const [handoff, setHandoff] = useState<Lease | null>(null);
  const [handoffTarget, setHandoffTarget] = useState("");
  const [handoffReason, setHandoffReason] = useState("shift change");
  const [cancellingQueue, setCancellingQueue] = useState<QueueEntry | null>(null);
  const [cancellingReservation, setCancellingReservation] = useState<Reservation | null>(null);
  const [deletingPool, setDeletingPool] = useState<ServerPool | null>(null);
  const [reservationOpen, setReservationOpen] = useState(false);
  const [poolOpen, setPoolOpen] = useState(false);
  const [reservationServer, setReservationServer] = useState("");
  const [reservationAgent, setReservationAgent] = useState("");
  const [reservationStart, setReservationStart] = useState(() => localInput(new Date(Date.now() + 5 * 60_000)));
  const [reservationEnd, setReservationEnd] = useState(() => localInput(new Date(Date.now() + 45 * 60_000)));
  const [reservationPriority, setReservationPriority] = useState("60");
  const [reservationIntent, setReservationIntent] = useState("");
  const [poolName, setPoolName] = useState("");
  const [poolDescription, setPoolDescription] = useState("");
  const [poolSlots, setPoolSlots] = useState("");
  const [poolMembers, setPoolMembers] = useState<string[]>([]);

  const rows = leases.data ?? [];
  const active = rows.filter((lease) => lease.status === "ACTIVE");
  const expiring = active.filter((lease) => remaining(lease.expires_at) < 180);
  const uniqueAgents = new Set(active.map((lease) => lease.agent_id)).size;
  const uniqueServers = new Set(active.map((lease) => lease.published_server_id)).size;
  const queueRows = queue.data ?? [];
  const reservationRows = reservations.data ?? [];
  const poolRows = pools.data ?? [];

  const refreshAll = () => {
    leases.refetch();
    queue.refetch();
    reservations.refetch();
    pools.refetch();
    analytics.refetch();
  };

  const revoke = useMutation({
    mutationFn: (lease: Lease) => apiDelete(`/api/v1/leases/${lease.id}`),
    onSuccess: () => {
      toast.success("Lease revoked", { description: "The server is available again." });
      client.invalidateQueries({ queryKey: ["leases"] });
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      setRevoking(null);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const handoffMutation = useMutation({
    mutationFn: () =>
      apiPost(`/api/v1/leases/${handoff?.id}/handoff`, {
        to_agent: handoffTarget,
        reason: handoffReason,
      }),
    onSuccess: () => {
      toast.success("Lease handed off");
      client.invalidateQueries({ queryKey: ["leases"] });
      client.invalidateQueries({ queryKey: ["published"] });
      setHandoff(null);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const cancelQueue = useMutation({
    mutationFn: (entry: QueueEntry) => apiDelete(`/api/v1/leases/queue/${entry.id}`),
    onSuccess: () => {
      toast.success("Queue entry cancelled");
      client.invalidateQueries({ queryKey: ["leases"] });
      setCancellingQueue(null);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createReservation = useMutation({
    mutationFn: () =>
      apiPost("/api/v1/lease-reservations", {
        published_server_id: reservationServer,
        agent_id: reservationAgent,
        starts_at: new Date(reservationStart).toISOString(),
        ends_at: new Date(reservationEnd).toISOString(),
        priority: Number(reservationPriority) || 50,
        intent: reservationIntent ? { task: reservationIntent } : {},
      }),
    onSuccess: () => {
      toast.success("Reservation scheduled");
      client.invalidateQueries({ queryKey: ["leases"] });
      setReservationOpen(false);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const cancelReservation = useMutation({
    mutationFn: (reservation: Reservation) =>
      apiDelete(`/api/v1/lease-reservations/${reservation.id}`),
    onSuccess: () => {
      toast.success("Reservation cancelled");
      client.invalidateQueries({ queryKey: ["leases"] });
      setCancellingReservation(null);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createPool = useMutation({
    mutationFn: () =>
      apiPost("/api/v1/server-pools", {
        name: poolName,
        description: poolDescription || null,
        member_ids: poolMembers,
        max_slots: poolSlots ? Number(poolSlots) : null,
      }),
    onSuccess: () => {
      toast.success("Pool created");
      client.invalidateQueries({ queryKey: ["leases"] });
      client.invalidateQueries({ queryKey: ["published"] });
      setPoolOpen(false);
      setPoolName("");
      setPoolDescription("");
      setPoolSlots("");
      setPoolMembers([]);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const deletePool = useMutation({
    mutationFn: (pool: ServerPool) => apiDelete(`/api/v1/server-pools/${pool.id}`),
    onSuccess: () => {
      toast.success("Pool deleted");
      client.invalidateQueries({ queryKey: ["leases"] });
      setDeletingPool(null);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  useEffect(() => {
    if (view === "reservations" && !reservationServer && published.data?.length) {
      setReservationServer(published.data[0].id);
    }
    if (view === "reservations" && !reservationAgent && agents.data?.length) {
      const first = agents.data.find((agent) => agent.status === "ACTIVE") ?? agents.data[0];
      setReservationAgent(first.id);
    }
  }, [view, published.data, agents.data, reservationServer, reservationAgent]);

  const heat = useMemo(() => {
    const grid = new Map<string, { minutes: number; leases: number }>();
    for (const cell of analytics.data?.heatmap ?? []) {
      grid.set(`${cell.day}-${cell.hour}`, { minutes: cell.minutes, leases: cell.leases });
    }
    return grid;
  }, [analytics.data]);
  const heatMax = Math.max(1, ...Array.from(heat.values()).map((cell) => cell.minutes));

  function togglePoolMember(id: string) {
    setPoolMembers((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  }

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-coral" />
            Scheduled capacity
          </>
        }
        title="Leases"
        description="Exclusive writers, read-only observers, wait queues, reservations, pools, and preemption."
        meta={
          <>
            <Badge tone="coral" dot>{active.length} active</Badge>
            <Badge tone="amber">{expiring.length} expiring soon</Badge>
            <Badge tone="violet">{queueRows.length} waiting</Badge>
            <Badge tone="teal">{uniqueAgents} agents · {uniqueServers} servers</Badge>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={refreshAll}>
              <RefreshCw size={14} className={leases.isFetching ? "animate-spin" : ""} />
              Refresh
            </Button>
            {view === "reservations" ? (
              <Button onClick={() => setReservationOpen(true)}><Plus size={14} /> Reserve</Button>
            ) : null}
            {view === "pools" ? (
              <Button onClick={() => setPoolOpen(true)}><Plus size={14} /> New pool</Button>
            ) : null}
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            { label: "Active leases", value: active.length, icon: LockKeyhole, tone: "bg-coral-50 text-coral" },
            { label: "Waiting in queue", value: queueRows.length, icon: Clock3, tone: "bg-amber/10 text-[#9A6411]" },
            { label: "Reservations", value: reservationRows.filter((row) => ["SCHEDULED", "ACTIVE", "WAITING"].includes(row.status)).length, icon: CalendarClock, tone: "bg-violet/10 text-violet" },
            { label: "Pool capacity", value: poolRows.reduce((sum, pool) => sum + (pool.max_slots ?? pool.members.length), 0), icon: Layers3, tone: "bg-teal-50 text-teal" },
          ].map((item) => (
            <Card key={item.label} className="flex items-center gap-3 p-4">
              <div className={cn("flex h-10 w-10 items-center justify-center rounded-xl", item.tone)}>
                <item.icon size={16} />
              </div>
              <div>
                <p className="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-muted">{item.label}</p>
                <p className="font-display text-xl font-bold text-ink tabular">{item.value}</p>
              </div>
            </Card>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1 rounded-xl border border-line bg-surface p-1">
          {VIEWS.map((item) => (
            <button
              key={item.id}
              onClick={() => setView(item.id)}
              className={cn(
                "rounded-lg px-3 py-1.5 text-[10.5px] font-semibold uppercase tracking-wide transition-colors",
                view === item.id ? "bg-coral-50 text-coral-700" : "text-muted hover:text-ink",
              )}
            >
              {item.label}
            </button>
          ))}
          {view === "history" ? (
            <div className="ml-auto flex items-center gap-1 pr-2">
              {["ACTIVE", "RELEASED", "EXPIRED", "PREEMPTED", "REVOKED", "ALL"].map((value) => (
                <button
                  key={value}
                  onClick={() => setHistoryStatus(value)}
                  className={cn(
                    "rounded-md px-2 py-1 text-[9.5px] font-semibold uppercase tracking-wide",
                    historyStatus === value ? "bg-surface-muted text-ink" : "text-muted-soft hover:text-ink",
                  )}
                >
                  {value === "ALL" ? "all" : value.toLowerCase()}
                </button>
              ))}
            </div>
          ) : (
            <span className="ml-auto pr-2 text-[10.5px] text-muted-soft">
              {view === "active" ? `${rows.length} records` : null}
            </span>
          )}
        </div>

        {leases.isError ? <InlineError title="Could not load leases" message={String(leases.error)} /> : null}

        {view === "active" || view === "history" ? (
          leases.isLoading ? (
            <TableSkeleton rows={6} cols={7} />
          ) : (view === "active" ? active : rows).length === 0 ? (
            <EmptyState
              icon={<ShieldCheck size={22} />}
              title={view === "active" ? "No active leases" : "No lease records"}
              description="When an agent claims a published server, the lease appears here with its mode, capabilities, and TTL."
            />
          ) : (
            <Card className="overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1080px]">
                  <thead>
                    <tr className="border-b border-line bg-surface-muted/50 text-left text-[9.5px] font-bold uppercase tracking-[0.12em] text-muted-soft">
                      <th className="px-4 py-3">Server</th>
                      <th className="px-4 py-3">Agent</th>
                      <th className="px-4 py-3">Mode</th>
                      <th className="px-4 py-3">Intent</th>
                      <th className="px-4 py-3">Caps</th>
                      <th className="px-4 py-3">Expires</th>
                      <th className="px-4 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(view === "active" ? active : rows).map((lease) => {
                      const isActive = lease.status === "ACTIVE";
                      return (
                        <tr key={lease.id} className="border-b border-line/70 text-[12px] last:border-0 hover:bg-surface-muted/40">
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-2.5">
                              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-50 text-teal">
                                <LockKeyhole size={14} />
                              </div>
                              <div>
                                <p className="font-semibold text-ink">{lease.server_alias ?? "deleted server"}</p>
                                <p className="font-mono text-[9.5px] text-muted-soft">
                                  {lease.server_class ?? "unclassified"} · {lease.username && lease.hostname ? `${lease.username}@${lease.hostname}` : lease.published_server_id.slice(0, 8)}
                                </p>
                              </div>
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-2">
                              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-coral-50 text-[9px] font-bold text-coral">
                                {lease.agent_name?.slice(0, 2).toUpperCase() ?? "AI"}
                              </span>
                              <span className="font-medium text-ink-soft">{lease.agent_name ?? "unknown"}</span>
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex flex-wrap items-center gap-1">
                              <Badge tone={lease.mode === "SHARED_READ" ? "violet" : "teal"}>
                                {lease.mode === "SHARED_READ" ? "observer" : "writer"}
                              </Badge>
                              {lease.is_break_glass ? <Badge tone="danger">break-glass</Badge> : null}
                              <span className="text-[9.5px] text-muted-soft">p{lease.priority}</span>
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            <p className="max-w-[220px] truncate text-[11px] text-ink-soft">
                              {lease.intent?.task || lease.intent?.ticket || lease.justification || "—"}
                            </p>
                            {lease.intent?.ticket ? (
                              <p className="font-mono text-[9px] text-muted-soft">{lease.intent.ticket}</p>
                            ) : null}
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex max-w-[150px] flex-wrap gap-1">
                              {(lease.capabilities ?? []).map((cap) => (
                                <span key={cap} className="rounded bg-surface-muted px-1.5 py-0.5 font-mono text-[8.5px] uppercase text-muted">
                                  {cap}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td className="px-4 py-3">
                            {isActive ? (
                              <div>
                                <Countdown expiresAt={lease.expires_at} />
                                <p className="text-[9px] text-muted-soft">grace {lease.grace_seconds}s</p>
                              </div>
                            ) : (
                              <div>
                                <StatusBadge status={lease.status} />
                                <p className="text-[9px] text-muted-soft">{lease.release_reason ?? "—"}</p>
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-3 text-right">
                            {isActive ? (
                              <div className="flex justify-end gap-1.5">
                                <Button size="sm" variant="soft" onClick={() => {
                                  setHandoff(lease);
                                  setHandoffTarget("");
                                  setHandoffReason("shift change");
                                }}>
                                  <ArrowRightLeft size={13} /> Hand off
                                </Button>
                                <Button size="sm" variant="outlineDanger" onClick={() => setRevoking(lease)}>
                                  <ShieldOff size={13} /> Revoke
                                </Button>
                              </div>
                            ) : (
                              <span className="text-[10px] text-muted-soft">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Card>
          )
        ) : null}

        {view === "queue" ? (
          queue.isLoading ? (
            <TableSkeleton rows={5} cols={6} />
          ) : queueRows.length === 0 ? (
            <EmptyState
              icon={<Clock3 size={22} />}
              title="The queue is empty"
              description="Agents that claim a busy server with wait=true appear here in priority and fair-share order."
            />
          ) : (
            <Card className="overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[900px]">
                  <thead>
                    <tr className="border-b border-line bg-surface-muted/50 text-left text-[9.5px] font-bold uppercase tracking-[0.12em] text-muted-soft">
                      <th className="px-4 py-3">#</th>
                      <th className="px-4 py-3">Target</th>
                      <th className="px-4 py-3">Agent</th>
                      <th className="px-4 py-3">Priority</th>
                      <th className="px-4 py-3">Waited</th>
                      <th className="px-4 py-3">Estimate</th>
                      <th className="px-4 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {queueRows.map((entry) => (
                      <tr key={entry.id} className="border-b border-line/70 text-[12px] last:border-0 hover:bg-surface-muted/40">
                        <td className="px-4 py-3 font-display text-[15px] font-bold text-coral">{entry.position ?? "—"}</td>
                        <td className="px-4 py-3">
                          <p className="font-semibold text-ink">{entry.server_alias ?? entry.pool_name ?? "unknown"}</p>
                          <p className="text-[9.5px] text-muted-soft">{entry.mode === "SHARED_READ" ? "observer" : "writer"}</p>
                        </td>
                        <td className="px-4 py-3 text-ink-soft">{entry.agent_name ?? entry.agent_id.slice(0, 8)}</td>
                        <td className="px-4 py-3"><Badge tone="amber">p{entry.priority}</Badge></td>
                        <td className="px-4 py-3 text-[10.5px] text-muted">{relative(entry.created_at)}</td>
                        <td className="px-4 py-3 text-[10.5px] text-muted">{duration(entry.estimated_wait_sec ?? 0)}</td>
                        <td className="px-4 py-3 text-right">
                          <Button size="sm" variant="outlineDanger" onClick={() => setCancellingQueue(entry)}>
                            <X size={13} /> Cancel
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )
        ) : null}

        {view === "reservations" ? (
          reservations.isLoading ? (
            <TableSkeleton rows={4} cols={6} />
          ) : reservationRows.length === 0 ? (
            <EmptyState
              icon={<CalendarClock size={22} />}
              title="No reservations"
              description="Reserve a server for a maintenance window. When the window starts, the lease activates and preempts lower priority work."
              action={<Button onClick={() => setReservationOpen(true)}><Plus size={14} /> Schedule a window</Button>}
            />
          ) : (
            <Card className="overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[960px]">
                  <thead>
                    <tr className="border-b border-line bg-surface-muted/50 text-left text-[9.5px] font-bold uppercase tracking-[0.12em] text-muted-soft">
                      <th className="px-4 py-3">Server</th>
                      <th className="px-4 py-3">Agent</th>
                      <th className="px-4 py-3">Window</th>
                      <th className="px-4 py-3">Priority</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reservationRows.map((row) => (
                      <tr key={row.id} className="border-b border-line/70 text-[12px] last:border-0 hover:bg-surface-muted/40">
                        <td className="px-4 py-3 font-semibold text-ink">{row.server_alias ?? "deleted server"}</td>
                        <td className="px-4 py-3 text-ink-soft">{row.agent_name ?? "unknown"}</td>
                        <td className="px-4 py-3">
                          <p className="text-[10.5px] text-ink-soft">{formatDate(row.starts_at)}</p>
                          <p className="text-[9.5px] text-muted-soft">to {formatDate(row.ends_at)}</p>
                        </td>
                        <td className="px-4 py-3"><Badge tone="violet">p{row.priority}</Badge></td>
                        <td className="px-4 py-3"><StatusBadge status={row.status} /></td>
                        <td className="px-4 py-3 text-right">
                          {["SCHEDULED", "WAITING"].includes(row.status) ? (
                            <Button size="sm" variant="outlineDanger" onClick={() => setCancellingReservation(row)}>
                              <X size={13} /> Cancel
                            </Button>
                          ) : <span className="text-[10px] text-muted-soft">—</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )
        ) : null}

        {view === "pools" ? (
          pools.isLoading ? (
            <div className="grid gap-4 md:grid-cols-2">
              {[0, 1].map((index) => <div key={index} className="card p-5"><Skeleton className="h-5 w-40" /><Skeleton className="mt-4 h-24 w-full" /></div>)}
            </div>
          ) : poolRows.length === 0 ? (
            <EmptyState
              icon={<Layers3 size={22} />}
              title="No server pools"
              description="Group identical hosts into a pool so agents claim one unit of capacity instead of naming a host."
              action={<Button onClick={() => setPoolOpen(true)}><Plus size={14} /> Create a pool</Button>}
            />
          ) : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {poolRows.map((pool) => (
                <Card key={pool.id} className="overflow-hidden">
                  <div className="p-5">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-center gap-2.5">
                        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-teal-50 text-teal"><Layers3 size={16} /></div>
                        <div>
                          <h3 className="text-[13.5px] font-bold text-ink">{pool.name}</h3>
                          <p className="text-[10px] text-muted-soft">{pool.description || "No description"}</p>
                        </div>
                      </div>
                      <Badge tone={pool.enabled ? "mint" : "muted"}>{pool.enabled ? "enabled" : "disabled"}</Badge>
                    </div>
                    <div className="mt-4 flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3 py-2">
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-muted">Slots</span>
                      <span className="font-display text-[15px] font-bold text-ink tabular">{pool.active_slots} / {pool.max_slots ?? pool.members.length}</span>
                    </div>
                    <div className="mt-3 space-y-1.5">
                      {pool.members.map((member) => (
                        <div key={member.published_server_id} className="flex items-center justify-between rounded-lg border border-line/70 px-2.5 py-1.5">
                          <span className="font-mono text-[10.5px] text-ink-soft">{member.alias}</span>
                          <div className="flex items-center gap-1.5">
                            {member.tags.map((tag) => <span key={tag} className="rounded bg-surface-muted px-1 py-0.5 text-[8.5px] text-muted">{tag}</span>)}
                            <span className={cn("h-1.5 w-1.5 rounded-full", member.active ? "bg-coral" : "bg-mint")} />
                          </div>
                        </div>
                      ))}
                    </div>
                    <div className="mt-3 flex justify-end">
                      <Button size="sm" variant="outlineDanger" onClick={() => setDeletingPool(pool)}>
                        <Trash2 size={13} /> Delete
                      </Button>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )
        ) : null}

        {view === "analytics" ? (
          analytics.isLoading ? (
            <div className="grid gap-4 lg:grid-cols-2">
              {[0, 1, 2, 3].map((index) => <div key={index} className="card p-5"><Skeleton className="h-5 w-40" /><Skeleton className="mt-4 h-28 w-full" /></div>)}
            </div>
          ) : analytics.isError || !analytics.data ? (
            <InlineError title="Could not load lease analytics" message={String(analytics.error)} />
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {[
                  { label: "Utilization", value: `${analytics.data.summary.utilization_percent}%`, icon: Activity },
                  { label: "Avg hold", value: duration(Math.round(analytics.data.summary.avg_hold_sec)), icon: Timer },
                  { label: "Avg wait", value: duration(Math.round(analytics.data.summary.avg_wait_sec)), icon: Clock3 },
                  { label: "Preemptions", value: analytics.data.summary.preemptions, icon: Flame },
                ].map((item) => (
                  <Card key={item.label} className="flex items-center gap-3 p-4">
                    <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-50 text-teal"><item.icon size={15} /></div>
                    <div>
                      <p className="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-muted">{item.label}</p>
                      <p className="font-display text-lg font-bold text-ink tabular">{item.value}</p>
                    </div>
                  </Card>
                ))}
              </div>

              <Card className="p-5">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-[13px] font-bold text-ink">Contention heatmap</h3>
                    <p className="text-[10.5px] text-muted">Leased minutes by weekday and hour · last {analytics.data.window_days} days</p>
                  </div>
                  <Badge tone="muted">{analytics.data.summary.leases} leases</Badge>
                </div>
                <div className="mt-4 overflow-x-auto">
                  <div className="min-w-[760px]">
                    <div className="ml-9 grid gap-1 text-center text-[8.5px] text-muted-soft" style={{ gridTemplateColumns: "repeat(24, minmax(0, 1fr))" }}>
                      {Array.from({ length: 24 }, (_, hour) => <span key={hour}>{hour % 3 === 0 ? hour : ""}</span>)}
                    </div>
                    <div className="mt-1 space-y-1">
                      {DAYS.map((day, dayIndex) => (
                        <div key={day} className="flex items-center gap-1">
                          <span className="w-8 text-right text-[9px] font-semibold uppercase text-muted">{day}</span>
                          <div className="grid flex-1 gap-1" style={{ gridTemplateColumns: "repeat(24, minmax(0, 1fr))" }}>
                            {Array.from({ length: 24 }, (_, hour) => {
                              const cell = heat.get(`${dayIndex}-${hour}`);
                              const intensity = cell ? Math.max(0.08, cell.minutes / heatMax) : 0;
                              return (
                                <div
                                  key={hour}
                                  title={cell ? `${day} ${hour}:00 · ${cell.minutes} min · ${cell.leases} leases` : `${day} ${hour}:00 · idle`}
                                  className="h-5 rounded-[3px] border border-line/40 transition-transform hover:scale-110"
                                  style={{ backgroundColor: cell ? `rgba(224, 122, 95, ${intensity})` : "#F4F1EA" }}
                                />
                              );
                            })}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </Card>

              <div className="grid gap-4 lg:grid-cols-2">
                <Card className="p-5">
                  <h3 className="text-[13px] font-bold text-ink">Utilization by server</h3>
                  <div className="mt-3 space-y-2.5">
                    {analytics.data.utilization.length === 0 ? <p className="text-[11px] text-muted">No leases in this window.</p> : analytics.data.utilization.slice(0, 8).map((row) => (
                      <div key={row.published_server_id}>
                        <div className="flex items-center justify-between text-[10.5px]">
                          <span className="font-mono text-ink-soft">{row.alias}</span>
                          <span className="font-semibold text-ink tabular">{row.utilization_percent}%</span>
                        </div>
                        <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-muted">
                          <div className="h-full rounded-full bg-teal" style={{ width: `${Math.max(2, row.utilization_percent)}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </Card>

                <Card className="p-5">
                  <h3 className="text-[13px] font-bold text-ink">Contention</h3>
                  <div className="mt-3 space-y-2">
                    {analytics.data.contention.filter((row) => row.queue_joins > 0).length === 0 ? <p className="text-[11px] text-muted">No queue contention in this window.</p> : analytics.data.contention.filter((row) => row.queue_joins > 0).slice(0, 8).map((row) => (
                      <div key={row.published_server_id} className="flex items-center justify-between rounded-lg border border-line/70 px-3 py-2">
                        <div className="flex items-center gap-2">
                          <span className={cn("h-1.5 w-1.5 rounded-full", row.active ? "bg-coral" : "bg-mint")} />
                          <span className="font-mono text-[10.5px] text-ink-soft">{row.alias}</span>
                        </div>
                        <Badge tone={row.queue_joins > 3 ? "danger" : "amber"}>{row.queue_joins} joins</Badge>
                      </div>
                    ))}
                  </div>
                  <div className="mt-4 rounded-xl border border-line bg-surface-muted/60 p-3">
                    <p className="text-[9px] font-bold uppercase tracking-wider text-muted-soft">Top agents</p>
                    <div className="mt-2 space-y-1.5">
                      {analytics.data.top_agents.slice(0, 5).map((row) => (
                        <div key={row.agent_id} className="flex items-center justify-between text-[10.5px]">
                          <span className="flex items-center gap-1.5 text-ink-soft"><Users size={11} /> {row.agent_name}</span>
                          <span className="font-semibold text-ink tabular">{row.leases}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </Card>
              </div>
            </>
          )
        ) : null}

        <Card className="border-coral/15 bg-coral-50/40 p-4">
          <div className="flex items-start gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-coral-50 text-coral">
              <AlertTriangle size={15} />
            </div>
            <div>
              <p className="text-[12px] font-semibold text-ink">How scheduling works</p>
              <p className="mt-1 max-w-4xl text-[11.5px] leading-relaxed text-muted">
                One exclusive writer per server, plus any number of read-only observers. Busy claims can
                queue in priority and fair-share order, preempt a lower-priority lease, or wait for a
                reservation. Every action slides the lease forward by its TTL; heartbeats add a grace
                window; dead agents are reclaimed automatically. Safe hours and blackout windows apply
                only after you configure them.
              </p>
            </div>
          </div>
        </Card>
      </div>

      <ConfirmDialog
        open={Boolean(revoking)}
        onOpenChange={(open) => !open && setRevoking(null)}
        title={`Revoke lease on ${revoking?.server_alias}?`}
        description="The agent loses access immediately. Any in-flight command may still finish on the remote host."
        confirmLabel="Revoke lease"
        danger
        loading={revoke.isPending}
        onConfirm={() => revoking && revoke.mutate(revoking)}
      />

      <Modal
        open={Boolean(handoff)}
        onOpenChange={(open) => !open && setHandoff(null)}
        title={`Hand off ${handoff?.server_alias ?? "lease"}`}
        description="Transfer the active lease to another agent. The old owner's tunnels close immediately."
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setHandoff(null)}>Cancel</Button>
            <Button onClick={() => handoffMutation.mutate()} loading={handoffMutation.isPending} disabled={!handoffTarget}>
              <ArrowRightLeft size={14} /> Hand off
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Target agent" required>
            <Select value={handoffTarget} onChange={(event) => setHandoffTarget(event.target.value)}>
              <option value="">Choose an agent</option>
              {(agents.data ?? []).filter((agent) => agent.status === "ACTIVE" && agent.id !== handoff?.agent_id).map((agent) => (
                <option key={agent.id} value={agent.id}>{agent.name} · {agent.profile}</option>
              ))}
            </Select>
          </Field>
          <Field label="Reason" hint="recorded in the audit trail">
            <Input value={handoffReason} onChange={(event) => setHandoffReason(event.target.value)} />
          </Field>
        </div>
      </Modal>

      <Modal
        open={reservationOpen}
        onOpenChange={setReservationOpen}
        title="Schedule a lease window"
        description="When the window starts the server is reserved for this agent. Lower priority leases can be preempted."
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setReservationOpen(false)}>Cancel</Button>
            <Button onClick={() => createReservation.mutate()} loading={createReservation.isPending} disabled={!reservationServer || !reservationAgent}>
              <CalendarClock size={14} /> Reserve
            </Button>
          </>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Server" required className="sm:col-span-2">
            <Select value={reservationServer} onChange={(event) => setReservationServer(event.target.value)}>
              {(published.data ?? []).map((server) => (
                <option key={server.id} value={server.id}>{server.alias} · {server.profile.server_class}</option>
              ))}
            </Select>
          </Field>
          <Field label="Agent" required>
            <Select value={reservationAgent} onChange={(event) => setReservationAgent(event.target.value)}>
              {(agents.data ?? []).map((agent) => (
                <option key={agent.id} value={agent.id}>{agent.name}</option>
              ))}
            </Select>
          </Field>
          <Field label="Priority" hint="0–100">
            <Input type="number" min={0} max={100} value={reservationPriority} onChange={(event) => setReservationPriority(event.target.value)} />
          </Field>
          <Field label="Starts" required>
            <Input type="datetime-local" value={reservationStart} onChange={(event) => setReservationStart(event.target.value)} />
          </Field>
          <Field label="Ends" required>
            <Input type="datetime-local" value={reservationEnd} onChange={(event) => setReservationEnd(event.target.value)} />
          </Field>
          <Field label="Task" hint="optional" className="sm:col-span-2">
            <Input value={reservationIntent} onChange={(event) => setReservationIntent(event.target.value)} placeholder="Quarterly database upgrade" />
          </Field>
        </div>
      </Modal>

      <Modal
        open={poolOpen}
        onOpenChange={setPoolOpen}
        title="Create a server pool"
        description="A pool is a single unit of capacity. Agents claim the pool and ServerMind picks an eligible member."
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setPoolOpen(false)}>Cancel</Button>
            <Button onClick={() => createPool.mutate()} loading={createPool.isPending} disabled={!poolName.trim() || poolMembers.length === 0}>
              <Layers3 size={14} /> Create pool
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Pool name" required>
              <Input value={poolName} onChange={(event) => setPoolName(event.target.value)} placeholder="web-tier" />
            </Field>
            <Field label="Slots" hint="blank = member count">
              <Input type="number" min={1} value={poolSlots} onChange={(event) => setPoolSlots(event.target.value)} placeholder="auto" />
            </Field>
          </div>
          <Field label="Description">
            <Textarea value={poolDescription} onChange={(event) => setPoolDescription(event.target.value)} rows={2} placeholder="Identical web hosts behind the load balancer." />
          </Field>
          <div>
            <p className="mb-2 text-[11.5px] font-semibold text-ink-soft">Members</p>
            <div className="max-h-52 space-y-1.5 overflow-y-auto rounded-xl border border-line p-2">
              {(published.data ?? []).map((server) => {
                const selected = poolMembers.includes(server.id);
                return (
                  <button
                    key={server.id}
                    onClick={() => togglePoolMember(server.id)}
                    className={cn(
                      "flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left text-[11px] transition-colors",
                      selected ? "border-teal/30 bg-teal/5" : "border-line bg-surface hover:bg-surface-muted",
                    )}
                  >
                    <span className="flex items-center gap-2">
                      <span className={cn("flex h-3.5 w-3.5 items-center justify-center rounded border", selected ? "border-teal bg-teal text-white" : "border-line")}>
                        {selected ? "✓" : ""}
                      </span>
                      <span className="font-mono text-ink-soft">{server.alias}</span>
                    </span>
                    <span className="text-[9px] text-muted-soft">{server.profile.server_class}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(cancellingQueue)}
        onOpenChange={(open) => !open && setCancellingQueue(null)}
        title="Cancel this queue entry?"
        description="The agent drops its position in the wait queue. It can join again later."
        confirmLabel="Cancel entry"
        danger
        loading={cancelQueue.isPending}
        onConfirm={() => cancellingQueue && cancelQueue.mutate(cancellingQueue)}
      />

      <ConfirmDialog
        open={Boolean(cancellingReservation)}
        onOpenChange={(open) => !open && setCancellingReservation(null)}
        title="Cancel this reservation?"
        description="The reserved capacity is released. An active reservation also releases its lease at the next sweep."
        confirmLabel="Cancel reservation"
        danger
        loading={cancelReservation.isPending}
        onConfirm={() => cancellingReservation && cancelReservation.mutate(cancellingReservation)}
      />

      <ConfirmDialog
        open={Boolean(deletingPool)}
        onOpenChange={(open) => !open && setDeletingPool(null)}
        title={`Delete pool ${deletingPool?.name}?`}
        description="Waiting entries for this pool are removed. Active leases are not affected."
        confirmLabel="Delete pool"
        danger
        loading={deletePool.isPending}
        onConfirm={() => deletingPool && deletePool.mutate(deletingPool)}
      />
    </div>
  );
}
