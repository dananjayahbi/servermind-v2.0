"use client";

import { useMemo, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Archive,
  ArrowRightLeft,
  Database,
  Download,
  HardDriveDownload,
  History,
  KeyRound,
  Layers,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Upload,
  Webhook,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { ListSkeleton, TableSkeleton } from "@/components/ui/skeleton";
import {
  useArchives,
  useDataBackups,
  useDataOverview,
  useDataTables,
  useDataTransfers,
  useDomainEvents,
  useEventSubscriptions,
  useKeyStatus,
  useMigrations,
  useOutboxStats,
  useReplicaStatus,
  useRetentionPolicies,
  useRetentionRuns,
  useWalArchives,
  useWorkspaces,
} from "@/lib/queries";
import { apiDelete, apiPost, apiPut, apiUpload, ensureToken } from "@/lib/api";
import { cn, errorMessage, formatDate, relative } from "@/lib/utils";

const TABS = [
  { value: "overview", label: "Overview" },
  { value: "backups", label: "Backups & recovery" },
  { value: "retention", label: "Retention" },
  { value: "outbox", label: "Outbox" },
  { value: "workspaces", label: "Workspaces" },
  { value: "security", label: "Security & schema" },
];

function bytes(value: number) {
  if (!value) return "0 B";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 * 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
  return `${(value / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function tone(status?: string) {
  const value = (status || "").toUpperCase();
  if (["VERIFIED", "SUCCEEDED", "COMPLETED", "DELIVERED", "SEALED", "ACTIVE"].includes(value)) {
    return "mint" as const;
  }
  if (["PENDING", "FAILED", "PARTIAL", "RETIRED", "CREATED"].includes(value)) {
    return value === "FAILED" ? ("danger" as const) : ("amber" as const);
  }
  if (["DEAD", "MISSING"].includes(value)) return "danger" as const;
  return "muted" as const;
}

async function downloadFile(path: string, filename: string) {
  const token = await ensureToken();
  const response = await fetch(path, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error("Download failed");
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

export default function DataPage() {
  const [tab, setTab] = useState("overview");
  const [backupNote, setBackupNote] = useState("");
  const [restoreId, setRestoreId] = useState<string | null>(null);
  const [restoreActivate, setRestoreActivate] = useState(false);
  const [walTarget, setWalTarget] = useState(() => new Date().toISOString().slice(0, 16));
  const [workspaceName, setWorkspaceName] = useState("");
  const [workspaceDescription, setWorkspaceDescription] = useState("");
  const [subForm, setSubForm] = useState({ name: "", url: "", event_types: "" });
  const [replicaUrl, setReplicaUrl] = useState("");
  const [rotateOpen, setRotateOpen] = useState(false);
  const [deleteWorkspace, setDeleteWorkspace] = useState<{ id: string; name: string } | null>(null);
  const importRef = useRef<HTMLInputElement | null>(null);

  const overview = useDataOverview();
  const backups = useDataBackups();
  const wal = useWalArchives();
  const retention = useRetentionPolicies();
  const runs = useRetentionRuns();
  const archives = useArchives();
  const events = useDomainEvents();
  const outbox = useOutboxStats();
  const subscriptions = useEventSubscriptions();
  const keys = useKeyStatus();
  const workspaces = useWorkspaces();
  const transfers = useDataTransfers();
  const replica = useReplicaStatus();
  const migrations = useMigrations();
  const tables = useDataTables();
  const client = useQueryClient();

  const refresh = (key: string[] = []) => {
    client.invalidateQueries({ queryKey: ["data", ...key] });
    if (!key.length) client.invalidateQueries({ queryKey: ["data"] });
  };

  const action = useMutation({
    mutationFn: async ({ path, body, method = "POST" }: { path: string; body?: unknown; method?: string }) => {
      if (method === "PUT") return apiPut(path, body);
      if (method === "DELETE") return apiDelete(path);
      return apiPost(path, body);
    },
    onSuccess: () => refresh(),
    onError: (error) => toast.error("Data action failed", { description: errorMessage(error) }),
  });

  const importMutation = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiUpload(`/api/v1/data/workspaces/import?activate=false`, form);
    },
    onSuccess: () => {
      refresh(["workspaces"]);
      refresh(["transfers"]);
      toast.success("Workspace imported");
    },
    onError: (error) => toast.error("Import failed", { description: errorMessage(error) }),
  });

  const createBackup = useMutation({
    mutationFn: () => apiPost("/api/v1/data/backups", { kind: "manual", note: backupNote || undefined }),
    onSuccess: () => {
      setBackupNote("");
      refresh(["backups"]);
      toast.success("Backup created and verified");
    },
    onError: (error) => toast.error("Backup failed", { description: errorMessage(error) }),
  });

  const applyRetention = useMutation({
    mutationFn: ({ table, dryRun }: { table: string; dryRun: boolean }) =>
      apiPost("/api/v1/data/retention/run", { table, dry_run: dryRun }),
    onSuccess: () => {
      refresh(["retention"]);
      refresh(["archives"]);
      refresh(["overview"]);
      toast.success("Retention pass completed");
    },
    onError: (error) => toast.error("Retention failed", { description: errorMessage(error) }),
  });

  const updatePolicy = useMutation({
    mutationFn: ({ table, patch }: { table: string; patch: Record<string, unknown> }) =>
      apiPut(`/api/v1/data/retention/${table}`, patch),
    onSuccess: () => refresh(["retention"]),
    onError: (error) => toast.error("Could not update policy", { description: errorMessage(error) }),
  });

  const data = overview.data;
  const pendingWorkspaces = useMemo(
    () => (workspaces.data ?? []).filter((item) => item.restart_required),
    [workspaces.data],
  );

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Data plane"
        title="Data & recovery"
        description="Backups, point-in-time recovery, retention, event delivery, encryption keys, and isolated workspaces."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                refresh();
                toast.success("Data refreshed");
              }}
            >
              <RefreshCw size={14} /> Refresh
            </Button>
            <Button size="sm" onClick={() => setTab("backups")}>
              <HardDriveDownload size={14} /> New backup
            </Button>
          </div>
        }
        meta={
          <>
            <Badge tone={data?.schema.compatible ? "mint" : "danger"}>
              schema v{data?.schema.current ?? "—"}
            </Badge>
            <Badge tone={data?.database.sqlite ? "teal" : "amber"}>
              {data?.database.dialect ?? "sqlite"}
            </Badge>
            {pendingWorkspaces.length ? (
              <Badge tone="amber">restart pending · {pendingWorkspaces[0].name}</Badge>
            ) : null}
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        {data && !data.schema.compatible ? (
          <div className="rounded-2xl border border-danger/30 bg-danger/5 p-4 text-[12px] font-semibold text-danger">
            <ShieldAlert size={15} className="mr-2 inline" />
            This database is newer than the running application. Upgrade ServerMind before writing.
          </div>
        ) : null}

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard
            icon={HardDriveDownload}
            label="Verified backups"
            value={data?.backups.verified ?? 0}
            suffix={`/ ${data?.backups.total ?? 0}`}
            sub={data?.backups.latest ? `latest ${relative(data.backups.latest.created_at)}` : "no backup yet"}
            tone="teal"
            delay={0}
          />
          <KpiCard
            icon={Archive}
            label="Cold archives"
            value={data?.archives ?? 0}
            sub={`${data?.retention_runs ?? 0} retention passes`}
            tone="coral"
            delay={1}
          />
          <KpiCard
            icon={Webhook}
            label="Outbox pending"
            value={data?.events.pending ?? 0}
            sub={`${data?.events.dead ?? 0} dead-lettered`}
            tone={(data?.events.dead ?? 0) > 0 ? "amber" : "mint"}
            delay={2}
          />
          <KpiCard
            icon={Layers}
            label="Workspaces"
            value={data?.workspaces.count ?? 1}
            sub={data?.workspaces.pending ? `pending: ${data.workspaces.pending}` : data?.workspaces.active ?? "default"}
            tone="teal"
            delay={3}
          />
        </div>

        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {tab === "overview" ? (
          <div className="grid gap-4 xl:grid-cols-[1.35fr_1fr]">
            <Card>
              <CardHeader
                icon={<Database size={16} />}
                title="Database"
                subtitle="Active backend and schema compatibility."
                action={<Badge tone={data?.schema.compatible ? "mint" : "danger"}>{data?.schema.compatible ? "compatible" : "blocked"}</Badge>}
              />
              <CardBody className="space-y-3 pt-4">
                <div className="grid gap-2 text-[12px] sm:grid-cols-2">
                  <Info label="Dialect" value={data?.database.dialect ?? "—"} />
                  <Info label="Driver" value={data?.database.driver ?? "—"} />
                  <Info label="Schema" value={`v${data?.schema.current ?? 0} / supported v${data?.schema.supported ?? 0}`} />
                  <Info label="Migrations" value={`${data?.schema.migrations_recorded ?? 0} recorded`} />
                  <Info label="Pool" value={`${data?.database.pool?.size ?? 0} · ${data?.database.pool?.checked_out ?? 0} checked out`} />
                  <Info label="Profiles" value={String(data?.profiles ?? 0)} />
                </div>
                <div className="rounded-xl border border-line bg-surface-muted/40 p-3 text-[11px] text-muted">
                  <p className="font-semibold text-ink">Connection</p>
                  <p className="mt-1 break-all font-mono text-[10.5px]">{data?.database.url ?? "sqlite local"}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/data/vacuum" })}>
                    <Database size={14} /> Vacuum
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => setTab("security")}>
                    <History size={14} /> Migration history
                  </Button>
                </div>
              </CardBody>
            </Card>

            <Card>
              <CardHeader
                icon={<ArrowRightLeft size={16} />}
                title="Analytics replica"
                subtitle="Read-only reporting without touching the write path."
                action={<Badge tone={replica.data?.reachable ? "mint" : replica.data?.configured ? "amber" : "muted"}>{replica.data?.reachable ? "reachable" : replica.data?.configured ? "unreachable" : "not configured"}</Badge>}
              />
              <CardBody className="space-y-3 pt-4">
                {replica.data?.configured ? (
                  <div className="space-y-1 text-[11.5px] text-muted">
                    <p className="break-all font-mono text-[10.5px] text-ink">{replica.data.url}</p>
                    <p>engine: {replica.data.engine} · leased servers: {replica.data.leased_servers ?? "—"}</p>
                    <p>refreshed: {replica.data.refreshed_at ? formatDate(replica.data.refreshed_at) : "never"}</p>
                    {replica.data.error ? <p className="text-danger">{replica.data.error}</p> : null}
                  </div>
                ) : (
                  <p className="rounded-xl border border-dashed border-line bg-surface-muted/40 p-3 text-[11px] text-muted">
                    Set <code className="font-mono">analytics_replica_url</code> in Settings to route analytics reads to a replica.
                  </p>
                )}
                <div className="flex gap-2">
                  <Input
                    value={replicaUrl}
                    onChange={(event) => setReplicaUrl(event.target.value)}
                    placeholder="sqlite:///E:/data/replica.db"
                  />
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() =>
                      action.mutate({
                        path: "/api/v1/settings",
                        method: "PUT",
                        body: { analytics_replica_url: replicaUrl },
                      })
                    }
                  >
                    <Save size={14} /> Save
                  </Button>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/data/replica/refresh" })}>
                    <RefreshCw size={14} /> Refresh replica
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/data/replica/test" })}>
                    <ShieldCheck size={14} /> Test
                  </Button>
                </div>
              </CardBody>
            </Card>

            <Card className="xl:col-span-2">
              <CardHeader icon={<Database size={16} />} title="Largest tables" subtitle="Quick signal for hot data growth." />
              <CardBody className="pt-4">
                {tables.isLoading ? (
                  <TableSkeleton rows={6} />
                ) : (
                  <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {(tables.data ?? []).slice(0, 12).map((table) => (
                      <div key={table.table} className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/30 px-3 py-2">
                        <span className="truncate font-mono text-[10.5px] text-muted">{table.table}</span>
                        <span className="text-[11px] font-bold text-ink">{table.rows.toLocaleString()}</span>
                      </div>
                    ))}
                  </div>
                )}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "backups" ? (
          <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
            <Card>
              <CardHeader
                icon={<HardDriveDownload size={16} />}
                title="Backups"
                subtitle="WAL-safe SQLite snapshots with integrity verification."
                action={
                  <div className="flex gap-2">
                    <Input value={backupNote} onChange={(event) => setBackupNote(event.target.value)} placeholder="optional note" className="w-40" />
                    <Button size="sm" onClick={() => createBackup.mutate()} disabled={createBackup.isPending}>
                      <HardDriveDownload size={14} /> Create
                    </Button>
                  </div>
                }
              />
              <CardBody className="pt-4">
                {backups.isLoading ? (
                  <ListSkeleton rows={6} />
                ) : !backups.data?.length ? (
                  <EmptyState compact icon={<HardDriveDownload size={17} />} title="No backups yet" description="Create a verified snapshot before the next migration." />
                ) : (
                  <div className="space-y-2">
                    {backups.data.map((backup) => (
                      <div key={backup.id} className="rounded-xl border border-line p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <Badge tone={tone(backup.status)}>{backup.status}</Badge>
                              <Badge tone="muted">{backup.kind}</Badge>
                              <span className="text-[11px] font-semibold text-ink">{bytes(backup.size_bytes)}</span>
                            </div>
                            <p className="mt-1 truncate font-mono text-[10.5px] text-muted">{backup.filename}</p>
                            <p className="mt-0.5 text-[10.5px] text-muted">
                              schema v{backup.schema_version} · {backup.verified_at ? relative(backup.verified_at) : "not verified"}
                              {backup.note ? ` · ${backup.note}` : ""}
                            </p>
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            <Button size="sm" variant="ghost" onClick={() => action.mutate({ path: `/api/v1/data/backups/${backup.id}/verify` })}>
                              <ShieldCheck size={13} /> Verify
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => downloadFile(`/api/v1/data/backups/${backup.id}/download`, backup.filename).catch((error) => toast.error(errorMessage(error)))}>
                              <Download size={13} /> Download
                            </Button>
                            <Button size="sm" variant="secondary" onClick={() => setRestoreId(backup.id)}>
                              <RotateCcw size={13} /> Restore
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => action.mutate({ path: `/api/v1/data/backups/${backup.id}`, method: "DELETE" })}>
                              <Trash2 size={13} />
                            </Button>
                          </div>
                        </div>
                        {backup.verification?.error ? <p className="mt-1 text-[10.5px] text-danger">{backup.verification.error}</p> : null}
                      </div>
                    ))}
                  </div>
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader
                icon={<History size={16} />}
                title="Point-in-time recovery"
                subtitle="WAL-safe base snapshots and replayable WAL frames."
                action={
                  <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/data/wal/archive", body: { force: true } })}>
                    <Archive size={14} /> Archive now
                  </Button>
                }
              />
              <CardBody className="space-y-3 pt-4">
                <div className="flex items-end gap-2">
                  <Field label="Restore to (UTC)">
                    <Input type="datetime-local" value={walTarget} onChange={(event) => setWalTarget(event.target.value)} />
                  </Field>
                  <Button
                    size="sm"
                    disabled={!walTarget}
                    onClick={() =>
                      action.mutate({
                        path: "/api/v1/data/wal/restore",
                        body: { target: new Date(walTarget).toISOString(), confirm: true },
                      })
                    }
                  >
                    <RotateCcw size={14} /> Recover
                  </Button>
                </div>
                <div className="max-h-[380px] space-y-1.5 overflow-y-auto pr-1">
                  {wal.isLoading ? <ListSkeleton rows={5} /> : null}
                  {(wal.data ?? []).slice(0, 30).map((item) => (
                    <div key={item.id} className="flex items-center justify-between rounded-lg border border-line bg-surface-muted/30 px-2.5 py-2 text-[10.5px]">
                      <div className="flex items-center gap-2">
                        <Badge tone={item.is_base ? "teal" : "muted"}>{item.is_base ? "base" : `wal ${item.sequence}`}</Badge>
                        <span className="font-mono text-muted">{item.filename || "empty"}</span>
                      </div>
                      <span className="text-muted">{item.checkpoint_at ? relative(item.checkpoint_at) : ""}</span>
                    </div>
                  ))}
                  {!wal.data?.length && !wal.isLoading ? <EmptyState compact icon={<Archive size={16} />} title="No recovery points" /> : null}
                </div>
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "retention" ? (
          <div className="space-y-4">
            <Card>
              <CardHeader icon={<History size={16} />} title="Retention policies" subtitle="Hot data is bounded per table; archives keep the history." />
              <CardBody className="pt-4">
                {retention.isLoading ? (
                  <TableSkeleton rows={7} />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-[11.5px]">
                      <thead className="text-[9px] uppercase tracking-[0.14em] text-muted-soft">
                        <tr>
                          <th className="pb-2">Table</th>
                          <th className="pb-2">Rows</th>
                          <th className="pb-2">Days</th>
                          <th className="pb-2">Max rows</th>
                          <th className="pb-2">Archive first</th>
                          <th className="pb-2">Last run</th>
                          <th className="pb-2 text-right">Run</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(retention.data ?? []).map((policy) => (
                          <tr key={policy.table_name} className="border-t border-line/70">
                            <td className="py-2 font-mono text-[10.5px] text-ink">{policy.table_name}</td>
                            <td className="py-2 text-muted">{policy.rows.toLocaleString()}</td>
                            <td className="py-2">
                              <Input
                                className="w-16"
                                type="number"
                                value={policy.retention_days}
                                onChange={(event) =>
                                  updatePolicy.mutate({ table: policy.table_name, patch: { retention_days: Number(event.target.value) } })
                                }
                              />
                            </td>
                            <td className="py-2">
                              <Input
                                className="w-20"
                                type="number"
                                value={policy.max_rows ?? ""}
                                placeholder="unlimited"
                                onChange={(event) =>
                                  updatePolicy.mutate({ table: policy.table_name, patch: { max_rows: event.target.value || null } })
                                }
                              />
                            </td>
                            <td className="py-2">
                              <Badge tone={policy.archive_before_delete ? "mint" : "amber"}>{policy.archive_before_delete ? "yes" : "no"}</Badge>
                            </td>
                            <td className="py-2 text-muted">{policy.last_run_at ? relative(policy.last_run_at) : "never"}</td>
                            <td className="py-2">
                              <div className="flex justify-end gap-1">
                                <Button size="sm" variant="ghost" onClick={() => applyRetention.mutate({ table: policy.table_name, dryRun: true })}>
                                  Preview
                                </Button>
                                <Button size="sm" variant="secondary" onClick={() => applyRetention.mutate({ table: policy.table_name, dryRun: false })}>
                                  Run
                                </Button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </CardBody>
            </Card>

            <div className="grid gap-4 xl:grid-cols-2">
              <Card>
                <CardHeader icon={<Archive size={16} />} title="Cold archives" subtitle="Compressed JSONL with checksums." />
                <CardBody className="space-y-2 pt-4">
                  {archives.isLoading ? <ListSkeleton rows={4} /> : null}
                  {(archives.data ?? []).map((archive) => (
                    <div key={archive.id} className="flex items-center justify-between rounded-xl border border-line p-2.5">
                      <div className="min-w-0">
                        <p className="text-[11.5px] font-semibold text-ink">{archive.table_name}</p>
                        <p className="truncate font-mono text-[10px] text-muted">
                          {archive.row_count.toLocaleString()} rows · {bytes(archive.size_bytes)} · {archive.filename}
                        </p>
                      </div>
                      <Button size="sm" variant="ghost" onClick={() => action.mutate({ path: `/api/v1/data/archives/${archive.id}/restore` })}>
                        <RotateCcw size={13} /> Restore
                      </Button>
                    </div>
                  ))}
                  {!archives.data?.length && !archives.isLoading ? <EmptyState compact icon={<Archive size={16} />} title="No archives yet" /> : null}
                </CardBody>
              </Card>

              <Card>
                <CardHeader icon={<History size={16} />} title="Recent runs" subtitle="Every retention pass is recorded." />
                <CardBody className="space-y-2 pt-4">
                  {runs.isLoading ? <ListSkeleton rows={4} /> : null}
                  {(runs.data ?? []).map((run) => (
                    <div key={run.id} className="flex items-center justify-between rounded-xl border border-line px-3 py-2 text-[11px]">
                      <div>
                        <p className="font-semibold text-ink">{run.table_name}</p>
                        <p className="text-[10px] text-muted">
                          {run.mode} · deleted {run.deleted} · archived {run.archived}
                        </p>
                      </div>
                      <div className="text-right">
                        <Badge tone={tone(run.status)}>{run.status}</Badge>
                        <p className="mt-1 text-[10px] text-muted">{run.finished_at ? relative(run.finished_at) : "running"}</p>
                      </div>
                    </div>
                  ))}
                  {!runs.data?.length && !runs.isLoading ? <EmptyState compact icon={<History size={16} />} title="No retention runs yet" /> : null}
                </CardBody>
              </Card>
            </div>
          </div>
        ) : null}

        {tab === "outbox" ? (
          <div className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
            <Card>
              <CardHeader
                icon={<Webhook size={16} />}
                title="Domain events"
                subtitle="At-least-once delivery with retries and dead-letter handling."
                action={
                  <div className="flex gap-2">
                    <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/data/events/dispatch", body: {} })}>
                      <RefreshCw size={14} /> Dispatch
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/data/events/replay", body: {} })}>
                      <RotateCcw size={14} /> Replay
                    </Button>
                  </div>
                }
              />
              <CardBody className="pt-4">
                {events.isLoading ? (
                  <TableSkeleton rows={6} />
                ) : !events.data?.length ? (
                  <EmptyState compact icon={<Webhook size={17} />} title="Outbox is empty" />
                ) : (
                  <div className="max-h-[520px] space-y-2 overflow-y-auto pr-1">
                    {events.data.map((event) => (
                      <div key={event.id} className="rounded-xl border border-line p-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <Badge tone={tone(event.status)}>{event.status}</Badge>
                            <span className="font-mono text-[10.5px] text-ink">{event.event_type}</span>
                            <span className="text-[10px] text-muted">attempts {event.attempts}</span>
                          </div>
                          <div className="flex gap-1">
                            <Button size="sm" variant="ghost" onClick={() => action.mutate({ path: `/api/v1/data/events/${event.id}/retry` })}>
                              <RefreshCw size={12} /> Retry
                            </Button>
                          </div>
                        </div>
                        <p className="mt-1 text-[10px] text-muted">
                          {event.aggregate_type || "event"} {event.aggregate_id ? `· ${event.aggregate_id}` : ""} · {event.created_at ? relative(event.created_at) : ""}
                        </p>
                        {event.last_error ? <p className="mt-1 text-[10px] text-danger">{event.last_error}</p> : null}
                      </div>
                    ))}
                  </div>
                )}
              </CardBody>
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader icon={<ShieldCheck size={16} />} title="Delivery health" />
                <CardBody className="grid grid-cols-2 gap-2 pt-4 text-[11px]">
                  <Stat label="Pending" value={outbox.data?.pending ?? 0} />
                  <Stat label="Failed" value={outbox.data?.failed ?? 0} />
                  <Stat label="Delivered" value={outbox.data?.delivered ?? 0} />
                  <Stat label="Dead" value={outbox.data?.dead ?? 0} />
                </CardBody>
              </Card>

              <Card>
                <CardHeader icon={<Webhook size={16} />} title="Subscriptions" subtitle="Signed with HMAC-SHA256." />
                <CardBody className="space-y-2 pt-4">
                  {(subscriptions.data ?? []).map((subscription) => (
                    <div key={subscription.id} className="rounded-xl border border-line p-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-[11.5px] font-semibold text-ink">{subscription.name}</p>
                          <p className="truncate font-mono text-[10px] text-muted">{subscription.url}</p>
                          <p className="text-[10px] text-muted">{subscription.event_types.join(", ") || "all events"}</p>
                        </div>
                        <Button size="sm" variant="ghost" onClick={() => action.mutate({ path: `/api/v1/data/subscriptions/${subscription.id}`, method: "DELETE" })}>
                          <Trash2 size={13} />
                        </Button>
                      </div>
                    </div>
                  ))}
                  {!subscriptions.data?.length ? <p className="text-[11px] text-muted">No subscriptions.</p> : null}
                  <div className="space-y-2 rounded-xl border border-dashed border-line p-2.5">
                    <Input value={subForm.name} onChange={(event) => setSubForm({ ...subForm, name: event.target.value })} placeholder="Name" />
                    <Input value={subForm.url} onChange={(event) => setSubForm({ ...subForm, url: event.target.value })} placeholder="https://hooks.example.com/servermind" />
                    <Input value={subForm.event_types} onChange={(event) => setSubForm({ ...subForm, event_types: event.target.value })} placeholder="deployment.changed, lease.changed" />
                    <Button
                      size="sm"
                      disabled={!subForm.name || !subForm.url}
                      onClick={() => {
                        action.mutate({
                          path: "/api/v1/data/subscriptions",
                          body: {
                            name: subForm.name,
                            url: subForm.url,
                            event_types: subForm.event_types.split(",").map((item) => item.trim()).filter(Boolean),
                          },
                        });
                        setSubForm({ name: "", url: "", event_types: "" });
                      }}
                    >
                      <Webhook size={14} /> Add subscription
                    </Button>
                  </div>
                </CardBody>
              </Card>
            </div>
          </div>
        ) : null}

        {tab === "workspaces" ? (
          <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
            <Card>
              <CardHeader icon={<Layers size={16} />} title="Workspaces" subtitle="Separate contexts with independent databases and keys." />
              <CardBody className="space-y-2 pt-4">
                {workspaces.isLoading ? <ListSkeleton rows={4} /> : null}
                {(workspaces.data ?? []).map((workspace) => (
                  <div key={workspace.id} className="rounded-xl border border-line p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <p className="text-[12px] font-bold text-ink">{workspace.name}</p>
                          {workspace.active ? <Badge tone="mint">active</Badge> : null}
                          {workspace.restart_required ? <Badge tone="amber">next start</Badge> : null}
                          {workspace.is_default ? <Badge tone="muted">default</Badge> : null}
                        </div>
                        <p className="mt-0.5 break-all font-mono text-[10px] text-muted">{workspace.path}</p>
                        <p className="text-[10.5px] text-muted">{bytes(workspace.size_bytes)} · created {workspace.created_at ? relative(workspace.created_at) : "—"}</p>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {!workspace.active ? (
                          <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: `/api/v1/data/workspaces/${workspace.id}/activate` })}>
                            <ArrowRightLeft size={13} /> Activate
                          </Button>
                        ) : null}
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            action
                              .mutateAsync({ path: `/api/v1/data/workspaces/${workspace.id}/export`, body: {} })
                              .then((result) => {
                                const transfer = result as { id: string; filename: string };
                                refresh(["transfers"]);
                                return downloadFile(`/api/v1/data/transfers/${transfer.id}/download`, transfer.filename);
                              })
                              .catch((error) => toast.error("Export failed", { description: errorMessage(error) }))
                          }
                        >
                          <Download size={13} /> Export
                        </Button>
                        {!workspace.is_default && !workspace.active ? (
                          <Button size="sm" variant="ghost" onClick={() => setDeleteWorkspace({ id: workspace.id, name: workspace.name })}>
                            <Trash2 size={13} />
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ))}
              </CardBody>
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader icon={<Layers size={16} />} title="Create workspace" />
                <CardBody className="space-y-2 pt-4">
                  <Input value={workspaceName} onChange={(event) => setWorkspaceName(event.target.value)} placeholder="Workspace name" />
                  <Input value={workspaceDescription} onChange={(event) => setWorkspaceDescription(event.target.value)} placeholder="Optional description" />
                  <Button
                    size="sm"
                    disabled={!workspaceName}
                    onClick={() => {
                      action.mutate({ path: "/api/v1/data/workspaces", body: { name: workspaceName, description: workspaceDescription || null } });
                      setWorkspaceName("");
                      setWorkspaceDescription("");
                    }}
                  >
                    <Layers size={14} /> Create
                  </Button>
                </CardBody>
              </Card>

              <Card>
                <CardHeader icon={<Upload size={16} />} title="Import workspace" subtitle="Validated JSON bundles with table checksums." />
                <CardBody className="space-y-2 pt-4">
                  <input
                    ref={importRef}
                    type="file"
                    accept=".gz,.json"
                    className="hidden"
                    onChange={(event) => {
                      const file = event.target.files?.[0];
                      if (file) importMutation.mutate(file);
                      event.target.value = "";
                    }}
                  />
                  <Button size="sm" variant="secondary" onClick={() => importRef.current?.click()} disabled={importMutation.isPending}>
                    <Upload size={14} /> Choose bundle
                  </Button>
                  <p className="text-[10.5px] text-muted">
                    Import creates a new workspace. Activate it afterwards; the running process keeps the current workspace until restart.
                  </p>
                </CardBody>
              </Card>

              <Card>
                <CardHeader icon={<Download size={16} />} title="Transfers" />
                <CardBody className="space-y-1.5 pt-4">
                  {(transfers.data ?? []).slice(0, 8).map((transfer) => (
                    <div key={transfer.id} className="flex items-center justify-between rounded-lg border border-line px-2.5 py-2 text-[10.5px]">
                      <div className="min-w-0">
                        <p className="truncate font-mono text-ink">{transfer.filename}</p>
                        <p className="text-muted">{transfer.kind} · {bytes(transfer.size_bytes)}</p>
                      </div>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => downloadFile(`/api/v1/data/transfers/${transfer.id}/download`, transfer.filename).catch((error) => toast.error(errorMessage(error)))}
                      >
                        <Download size={13} />
                      </Button>
                    </div>
                  ))}
                  {!transfers.data?.length ? <p className="text-[11px] text-muted">No transfers yet.</p> : null}
                </CardBody>
              </Card>
            </div>
          </div>
        ) : null}

        {tab === "security" ? (
          <div className="grid gap-4 xl:grid-cols-[1fr_1.4fr]">
            <Card>
              <CardHeader
                icon={<KeyRound size={16} />}
                title="Encryption key ring"
                subtitle="Rotation keeps old ciphertext readable while re-encrypting in place."
                action={<Badge tone={keys.data?.verification.ok ? "mint" : "danger"}>{keys.data?.verification.ok ? "all readable" : "attention"}</Badge>}
              />
              <CardBody className="space-y-3 pt-4">
                <div className="rounded-xl border border-line bg-surface-muted/30 p-3">
                  <p className="text-[10px] font-bold uppercase tracking-[0.13em] text-muted-soft">Primary</p>
                  <p className="mt-1 font-mono text-[11px] text-ink">{keys.data?.primary ?? "—"}</p>
                  <p className="mt-1 text-[10.5px] text-muted">
                    {keys.data?.verification.decryptable ?? 0} / {keys.data?.verification.total ?? 0} encrypted values readable
                  </p>
                </div>
                <div className="space-y-1.5">
                  {(keys.data?.keys ?? []).map((key) => (
                    <div key={key.id} className="flex items-center justify-between rounded-lg border border-line px-2.5 py-2 text-[10.5px]">
                      <span className="font-mono text-muted">{key.id}</span>
                      <Badge tone={key.primary ? "mint" : "muted"}>{key.status}</Badge>
                    </div>
                  ))}
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/data/keys/verify" })}>
                    <ShieldCheck size={14} /> Verify
                  </Button>
                  <Button size="sm" onClick={() => setRotateOpen(true)}>
                    <KeyRound size={14} /> Rotate key
                  </Button>
                </div>
                {keys.data?.jobs?.length ? (
                  <div className="space-y-1">
                    <p className="text-[10px] font-bold uppercase tracking-[0.13em] text-muted-soft">Recent jobs</p>
                    {keys.data.jobs.slice(0, 4).map((job) => (
                      <div key={job.id} className="flex items-center justify-between text-[10.5px]">
                        <span className="text-muted">{job.values_reencrypted} values · {job.failures} failures</span>
                        <Badge tone={tone(job.status)}>{job.status}</Badge>
                      </div>
                    ))}
                  </div>
                ) : null}
              </CardBody>
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader
                  icon={<History size={16} />}
                  title="Schema migrations"
                  subtitle="Versioned history with rollback notes."
                  action={<Badge tone={migrations.data?.compatibility.compatible ? "mint" : "danger"}>v{migrations.data?.schema_version ?? 0}</Badge>}
                />
                <CardBody className="space-y-2 pt-4">
                  {migrations.isLoading ? <ListSkeleton rows={5} /> : null}
                  {(migrations.data?.applied ?? []).slice().reverse().map((migration) => (
                    <details key={migration.version} className="rounded-xl border border-line px-3 py-2">
                      <summary className="cursor-pointer list-none">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[11.5px] font-semibold text-ink">v{migration.version} · {migration.name}</span>
                          <span className="text-[10px] text-muted">{migration.applied_at ? relative(migration.applied_at) : ""}</span>
                        </div>
                        <p className="mt-0.5 text-[10.5px] text-muted">{migration.description}</p>
                      </summary>
                      <p className="mt-2 rounded-lg bg-amber/5 p-2 text-[10.5px] leading-relaxed text-amber">
                        Rollback: {migration.rollback_notes}
                      </p>
                    </details>
                  ))}
                </CardBody>
              </Card>

              <Card>
                <CardHeader icon={<ShieldAlert size={16} />} title="Compatibility" />
                <CardBody className="space-y-2 pt-4 text-[11.5px] text-muted">
                  <p>Current: v{migrations.data?.compatibility.current ?? 0}</p>
                  <p>Supported: v{migrations.data?.compatibility.supported ?? 0}</p>
                  <p>Reason: {migrations.data?.compatibility.reason ?? "ok"}</p>
                  <p className="text-[10.5px]">
                    Startup refuses to run if the database schema is newer than the application.
                  </p>
                </CardBody>
              </Card>
            </div>
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={Boolean(restoreId)}
        onOpenChange={(open) => !open && setRestoreId(null)}
        title="Restore this backup?"
        description="A safety backup is created first. Activation replaces the live database and requires a restart of dependent connections."
        confirmLabel="Restore backup"
        onConfirm={() => {
          if (!restoreId) return;
          action.mutate({
            path: `/api/v1/data/backups/${restoreId}/restore`,
            body: { confirm: true, activate: restoreActivate },
          });
          setRestoreId(null);
        }}
      >
        <label className="flex items-center gap-2 text-[11.5px] text-muted">
          <input type="checkbox" checked={restoreActivate} onChange={(event) => setRestoreActivate(event.target.checked)} />
          Activate the restored copy now
        </label>
      </ConfirmDialog>

      <ConfirmDialog
        open={rotateOpen}
        onOpenChange={setRotateOpen}
        title="Rotate the encryption key?"
        description="A fresh primary key is promoted and every encrypted value is re-encrypted. Old keys stay available for decryption."
        confirmLabel="Rotate and re-encrypt"
        onConfirm={() => {
          action.mutate({ path: "/api/v1/data/keys/rotate", body: { confirm: true, reason: "operator rotation" } });
          setRotateOpen(false);
        }}
      />

      <ConfirmDialog
        open={Boolean(deleteWorkspace)}
        onOpenChange={(open) => !open && setDeleteWorkspace(null)}
        title={`Delete ${deleteWorkspace?.name ?? "workspace"}?`}
        description="The registry entry is removed. Files are kept unless you confirm deletion here."
        confirmLabel="Delete workspace"
        onConfirm={() => {
          if (deleteWorkspace) {
            action.mutate({ path: `/api/v1/data/workspaces/${deleteWorkspace.id}?delete_files=false`, method: "DELETE" });
          }
          setDeleteWorkspace(null);
        }}
      />
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface-muted/25 px-3 py-2">
      <p className="text-[9px] font-bold uppercase tracking-[0.13em] text-muted-soft">{label}</p>
      <p className="mt-0.5 text-[11.5px] font-semibold text-ink">{value}</p>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className={cn("rounded-xl border border-line bg-surface-muted/30 px-3 py-2")}>
      <p className="text-[9px] font-bold uppercase tracking-[0.13em] text-muted-soft">{label}</p>
      <p className="mt-0.5 text-[16px] font-bold text-ink">{value}</p>
    </div>
  );
}
