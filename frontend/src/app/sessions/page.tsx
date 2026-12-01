"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  Cable,
  CheckCircle2,
  Cpu,
  ExternalLink,
  Globe2,
  HardDrive,
  MemoryStick,
  Plus,
  Power,
  RadioTower,
  RefreshCw,
  Server,
  TerminalSquare,
  Unplug,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError, Spinner } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Tabs } from "@/components/ui/controls";
import { CardGridSkeleton, TerminalSkeleton } from "@/components/ui/skeleton";
import {
  useConnections,
  useHostStats,
  useProfiles,
  usePublished,
  useTunnels,
} from "@/lib/queries";
import { apiDelete, apiPost } from "@/lib/api";
import {
  bytes,
  cn,
  duration,
  errorMessage,
  pct,
  relative,
  uptimeSince,
} from "@/lib/utils";
import type { Connection, HostStats, PublishedServer, Tunnel } from "@/types";

export default function SessionsPage() {
  const client = useQueryClient();
  const connections = useConnections();
  const published = usePublished();
  const profiles = useProfiles();
  const tunnels = useTunnels();
  const [tab, setTab] = useState<"connections" | "tunnels">("connections");
  const [stateFilter, setStateFilter] = useState("ALL");
  const [statsFor, setStatsFor] = useState<Connection | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [profileId, setProfileId] = useState("");
  const [kind, setKind] = useState<"workflow" | "terminal">("workflow");
  const [tunnelFor, setTunnelFor] = useState<Connection | null>(null);
  const [tunnelPort, setTunnelPort] = useState(8888);
  const [tunnelRemoteHost, setTunnelRemoteHost] = useState("localhost");
  const [tunnelRemotePort, setTunnelRemotePort] = useState(80);
  const [disconnectTarget, setDisconnectTarget] = useState<Connection | null>(null);

  const publishedByConnection = useMemo(() => {
    const map = new Map<string, PublishedServer>();
    for (const server of published.data ?? []) map.set(server.connection_id, server);
    return map;
  }, [published.data]);

  const filtered = (connections.data ?? []).filter(
    (connection) => stateFilter === "ALL" || connection.state === stateFilter,
  );

  const create = useMutation({
    mutationFn: () =>
      apiPost<Connection>("/api/v1/connections", { profile_id: profileId, kind }),
    onSuccess: (connection) => {
      toast.success("Connection opening", { description: `${connection.display_name} · ${connection.hostname}` });
      client.invalidateQueries({ queryKey: ["connections"] });
      setCreateOpen(false);
      setProfileId("");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const reconnect = useMutation({
    mutationFn: (connection: Connection) => apiPost(`/api/v1/connections/${connection.id}/reconnect`),
    onSuccess: () => {
      toast.success("Reconnect requested");
      client.invalidateQueries({ queryKey: ["connections"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const disconnect = useMutation({
    mutationFn: (connection: Connection) => apiDelete(`/api/v1/connections/${connection.id}`),
    onSuccess: () => {
      toast.success("Connection closed");
      client.invalidateQueries({ queryKey: ["connections"] });
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      setDisconnectTarget(null);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const startTunnel = useMutation({
    mutationFn: () =>
      apiPost<Tunnel>("/api/v1/tunnels", {
        connection_id: tunnelFor?.id,
        local_port: tunnelPort,
        remote_host: tunnelRemoteHost,
        remote_port: tunnelRemotePort,
      }),
    onSuccess: (tunnel) => {
      toast.success("Tunnel started", { description: tunnel.url });
      client.invalidateQueries({ queryKey: ["tunnels"] });
      setTunnelFor(null);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const stopTunnel = useMutation({
    mutationFn: (tunnel: Tunnel) => apiDelete(`/api/v1/tunnels/${tunnel.id}`),
    onSuccess: () => {
      toast.success("Tunnel stopped");
      client.invalidateQueries({ queryKey: ["tunnels"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const connected = (connections.data ?? []).filter((connection) => connection.state === "CONNECTED");

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-teal" />
            Runtime
          </>
        }
        title="Sessions"
        description="Every live SSH transport, its keep-alive health, and the tunnels built on top."
        meta={
          <>
            <Badge tone="mint" dot>{connections.data?.filter((connection) => connection.state === "CONNECTED").length ?? 0} connected</Badge>
            <Badge tone="amber">{connections.data?.filter((connection) => connection.state === "RECONNECTING").length ?? 0} reconnecting</Badge>
            <Badge tone="muted">{tunnels.data?.filter((tunnel) => tunnel.status === "ACTIVE").length ?? 0} tunnels</Badge>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => connections.refetch()}>
              <RefreshCw size={14} className={connections.isFetching ? "animate-spin" : ""} />
              Refresh
            </Button>
            <Button onClick={() => { setProfileId(profiles.data?.[0]?.id ?? ""); setCreateOpen(true); }}>
              <Plus size={14} /> Open connection
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="flex flex-wrap items-center gap-3">
          <Tabs
            value={tab}
            onValueChange={(value) => setTab(value as "connections" | "tunnels")}
            tabs={[
              { value: "connections", label: `Connections · ${connections.data?.length ?? 0}` },
              { value: "tunnels", label: `Tunnels · ${tunnels.data?.filter((tunnel) => tunnel.status === "ACTIVE").length ?? 0}` },
            ]}
          />
          {tab === "connections" ? (
            <div className="ml-auto flex items-center gap-1 rounded-xl border border-line bg-surface p-1">
              {["ALL", "CONNECTED", "RECONNECTING", "FAULT", "CONNECTING"].map((value) => (
                <button
                  key={value}
                  onClick={() => setStateFilter(value)}
                  className={cn(
                    "rounded-lg px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-wide transition-colors",
                    stateFilter === value ? "bg-coral-50 text-coral-700" : "text-muted hover:text-ink",
                  )}
                >
                  {value === "ALL" ? "all" : value.toLowerCase()}
                </button>
              ))}
            </div>
          ) : null}
        </div>

        {connections.isError ? <InlineError title="Could not load connections" message={String(connections.error)} /> : null}

        {tab === "connections" ? (
          connections.isLoading ? (
            <CardGridSkeleton count={4} />
          ) : filtered.length === 0 ? (
            <EmptyState
              icon={<RadioTower size={22} />}
              title="No connections in this view"
              description="Publish a server or open a workflow connection to create a live SSH transport."
              action={<Button onClick={() => setCreateOpen(true)}><Plus size={14} /> Open connection</Button>}
            />
          ) : (
            <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
              {filtered.map((connection) => {
                const server = publishedByConnection.get(connection.id);
                const active = connection.state === "CONNECTED";
                return (
                  <Card key={connection.id} className="card-hover overflow-hidden">
                    <div className="relative p-5">
                      <div className="flex items-start gap-3">
                        <div className={cn(
                          "flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl",
                          active ? "bg-teal text-white" : connection.state === "FAULT" ? "bg-danger/10 text-danger" : "bg-[#F1EEE7] text-muted",
                        )}>
                          {active ? <Wifi size={19} /> : <WifiOff size={19} />}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h3 className="truncate text-[13.5px] font-bold text-ink">{connection.display_name}</h3>
                            <StatusBadge status={connection.state} />
                          </div>
                          <p className="mt-0.5 truncate font-mono text-[10.5px] text-muted">
                            {connection.username}@{connection.hostname}:{connection.port}
                          </p>
                          <div className="mt-1.5 flex items-center gap-1.5">
                            <Badge tone="teal">{connection.kind}</Badge>
                            {server ? <Badge tone="coral">published · {server.alias}</Badge> : null}
                            {server?.active_lease ? <Badge tone="amber">leased</Badge> : null}
                          </div>
                        </div>
                      </div>

                      <div className="mt-4 grid grid-cols-3 gap-2">
                        <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                          <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Uptime</p>
                          <p className="mt-1 text-[11.5px] font-bold text-ink">{uptimeSince(connection.connected_at)}</p>
                        </div>
                        <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                          <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Commands</p>
                          <p className="mt-1 text-[11.5px] font-bold text-ink tabular">{connection.commands_executed}</p>
                        </div>
                        <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                          <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Keep-alive</p>
                          <p className="mt-1 text-[11.5px] font-bold text-ink">{connection.last_keepalive_at ? relative(connection.last_keepalive_at) : "—"}</p>
                        </div>
                      </div>

                      {connection.error ? (
                        <p className="mt-2 line-clamp-2 rounded-lg bg-danger/5 px-2 py-1.5 text-[10px] text-danger">{connection.error}</p>
                      ) : null}

                      <div className="mt-3 flex flex-wrap gap-2">
                        <Link href={`/terminal?connection=${connection.id}`} className="flex-1">
                          <Button size="sm" variant="dark" className="w-full" disabled={!active}>
                            <TerminalSquare size={13} /> Terminal
                          </Button>
                        </Link>
                        <Button size="sm" variant="secondary" onClick={() => setStatsFor(connection)} disabled={!active}>
                          <Activity size={13} /> Stats
                        </Button>
                        <Button size="sm" variant="secondary" onClick={() => setTunnelFor(connection)} disabled={!active}>
                          <Cable size={13} /> Tunnel
                        </Button>
                        {connection.state === "FAULT" || connection.state === "DISCONNECTED" ? (
                          <Button size="sm" variant="soft" onClick={() => reconnect.mutate(connection)} loading={reconnect.isPending}>
                            <RefreshCw size={13} /> Reconnect
                          </Button>
                        ) : (
                          <Button size="sm" variant="ghost" onClick={() => setDisconnectTarget(connection)}>
                            <Power size={13} /> Close
                          </Button>
                        )}
                      </div>
                    </div>
                    <div className="h-1 w-full bg-[#F3F0E9]">
                      <div
                        className={cn("h-full transition-all", active ? "bg-mint" : connection.state === "FAULT" ? "bg-danger" : "bg-amber")}
                        style={{ width: active ? "100%" : connection.state === "RECONNECTING" ? "45%" : "12%" }}
                      />
                    </div>
                  </Card>
                );
              })}
            </div>
          )
        ) : tunnels.isLoading ? (
          <CardGridSkeleton count={3} />
        ) : !tunnels.data?.length ? (
          <EmptyState
            icon={<Cable size={22} />}
            title="No tunnels"
            description="Forward a local port through any connected SSH session."
            action={<Button onClick={() => { setTunnelFor(connected[0] ?? null); setCreateOpen(false); }} disabled={!connected.length}><Plus size={14} /> New tunnel</Button>}
          />
        ) : (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {tunnels.data.map((tunnel) => {
              const connection = connections.data?.find((item) => item.id === tunnel.connection_id);
              return (
                <Card key={tunnel.id} className="p-4">
                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-sky/10 text-sky">
                      <Globe2 size={17} />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <p className="text-[12.5px] font-bold text-ink">127.0.0.1:{tunnel.local_port}</p>
                        <StatusBadge status={tunnel.status} />
                      </div>
                      <p className="mt-0.5 font-mono text-[10px] text-muted">
                        → {tunnel.remote_host}:{tunnel.remote_port}
                      </p>
                      <p className="mt-1 truncate text-[10px] text-muted-soft">{connection?.display_name ?? tunnel.connection_id}</p>
                    </div>
                  </div>
                  <div className="mt-3 flex items-center gap-2">
                    <a href={tunnel.url} target="_blank" rel="noreferrer" className="flex-1">
                      <Button size="sm" variant="secondary" className="w-full">
                        <ExternalLink size={13} /> Open
                      </Button>
                    </a>
                    <Button size="sm" variant="ghost" onClick={() => stopTunnel.mutate(tunnel)}>Stop</Button>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </div>

      <Modal
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="Open an SSH connection"
        description="Connections created here are for operator workflows and terminals. They are not published to agents."
        footer={
          <>
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button onClick={() => create.mutate()} loading={create.isPending} disabled={!profileId}>
              <RadioTower size={14} /> Open connection
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Profile" required>
            <Select value={profileId} onChange={(event) => setProfileId(event.target.value)}>
              <option value="">Select a profile…</option>
              {profiles.data?.map((profile) => (
                <option key={profile.id} value={profile.id}>
                  {profile.display_name} — {profile.username}@{profile.hostname}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Purpose">
            <Select value={kind} onChange={(event) => setKind(event.target.value as "workflow" | "terminal")}>
              <option value="workflow">Workflow target</option>
              <option value="terminal">Terminal only</option>
            </Select>
          </Field>
        </div>
      </Modal>

      <Modal
        open={Boolean(statsFor)}
        onOpenChange={(open) => !open && setStatsFor(null)}
        title={`Server stats · ${statsFor?.display_name ?? ""}`}
        description="Live metrics sampled over the current SSH connection."
        size="lg"
      >
        <StatsPanel connection={statsFor} />
      </Modal>

      <Modal
        open={Boolean(tunnelFor)}
        onOpenChange={(open) => !open && setTunnelFor(null)}
        title="Start a local tunnel"
        description="Forwards 127.0.0.1:local_port through the SSH session to a remote endpoint."
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setTunnelFor(null)}>Cancel</Button>
            <Button onClick={() => startTunnel.mutate()} loading={startTunnel.isPending} disabled={!tunnelFor}>
              <Cable size={14} /> Start tunnel
            </Button>
          </>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Local port" required className="sm:col-span-2">
            <Input type="number" value={tunnelPort} onChange={(event) => setTunnelPort(Number(event.target.value))} />
          </Field>
          <Field label="Remote host" required>
            <Input value={tunnelRemoteHost} onChange={(event) => setTunnelRemoteHost(event.target.value)} />
          </Field>
          <Field label="Remote port" required>
            <Input type="number" value={tunnelRemotePort} onChange={(event) => setTunnelRemotePort(Number(event.target.value))} />
          </Field>
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(disconnectTarget)}
        onOpenChange={(open) => !open && setDisconnectTarget(null)}
        title={`Close ${disconnectTarget?.display_name}?`}
        description="The SSH transport and any attached shells will be closed. Published servers will go offline."
        confirmLabel="Close connection"
        danger
        loading={disconnect.isPending}
        onConfirm={() => disconnectTarget && disconnect.mutate(disconnectTarget)}
      />
    </div>
  );
}

function StatsPanel({ connection }: { connection: Connection | null }) {
  const stats = useHostStats(connection?.id, Boolean(connection));
  if (!connection) return null;
  if (stats.isLoading) return <TerminalSkeleton />;
  if (stats.isError) return <InlineError title="Could not collect stats" message={String(stats.error)} />;
  const data: HostStats | undefined = stats.data;
  if (!data) return null;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="teal">{data.os_name || "Linux"}</Badge>
        <Badge tone="muted">{data.kernel}</Badge>
        <Badge tone="mint" dot>{data.cpu_cores} cores</Badge>
        <span className="ml-auto text-[10px] text-muted-soft">{relative(data.collected_at)}</span>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          { label: "CPU", value: pct(data.cpu_percent), icon: Cpu, color: "bg-coral" },
          { label: "Memory", value: pct(data.mem_percent), icon: MemoryStick, color: "bg-teal" },
          { label: "Disk /", value: pct(data.disk_percent), icon: HardDrive, color: "bg-violet" },
          { label: "Load 1m", value: data.load_1.toFixed(2), icon: Activity, color: "bg-amber" },
        ].map((item) => (
          <div key={item.label} className="rounded-xl border border-line bg-surface-muted/60 p-3">
            <item.icon size={14} className="text-muted" />
            <p className="mt-2 text-[9px] font-semibold uppercase tracking-wider text-muted-soft">{item.label}</p>
            <p className="text-lg font-bold text-ink tabular">{item.value}</p>
            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-[#E9E5DC]">
              <div className={cn("h-full rounded-full", item.color)} style={{ width: `${Math.min(100, Number.parseFloat(item.value) || 0)}%` }} />
            </div>
          </div>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-line p-3">
          <p className="text-[9px] uppercase tracking-wider text-muted-soft">Memory</p>
          <p className="mt-1 text-[13px] font-bold text-ink">{data.mem_used_mb.toFixed(0)} / {data.mem_total_mb.toFixed(0)} MB</p>
        </div>
        <div className="rounded-xl border border-line p-3">
          <p className="text-[9px] uppercase tracking-wider text-muted-soft">Disk</p>
          <p className="mt-1 text-[13px] font-bold text-ink">{data.disk_used_gb.toFixed(1)} / {data.disk_total_gb.toFixed(1)} GB</p>
        </div>
        <div className="rounded-xl border border-line p-3">
          <p className="text-[9px] uppercase tracking-wider text-muted-soft">Network</p>
          <p className="mt-1 text-[13px] font-bold text-ink">{bytes(data.rx_bytes)} <span className="text-muted">RX</span></p>
        </div>
        <div className="rounded-xl border border-line p-3">
          <p className="text-[9px] uppercase tracking-wider text-muted-soft">Uptime</p>
          <p className="mt-1 text-[13px] font-bold text-ink">{data.uptime || "—"}</p>
        </div>
        <div className="rounded-xl border border-line p-3">
          <p className="text-[9px] uppercase tracking-wider text-muted-soft">Processes</p>
          <p className="mt-1 text-[13px] font-bold text-ink">{data.processes}</p>
        </div>
        <div className="rounded-xl border border-line p-3">
          <p className="text-[9px] uppercase tracking-wider text-muted-soft">Logged users</p>
          <p className="mt-1 text-[13px] font-bold text-ink">{data.logged_users}</p>
        </div>
      </div>
    </div>
  );
}
