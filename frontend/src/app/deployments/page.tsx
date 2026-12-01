"use client";

import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  ArrowRightLeft,
  Boxes,
  CalendarClock,
  Check,
  ChevronRight,
  Clock3,
  FileDiff,
  GitBranch,
  History,
  KeyRound,
  Layers,
  Lock,
  Package,
  Pin,
  Play,
  Plus,
  RefreshCw,
  Rocket,
  RotateCcw,
  ShieldCheck,
  Snowflake,
  Trash2,
  Webhook,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { Modal } from "@/components/ui/modal";
import { CardGridSkeleton, ListSkeleton, TableSkeleton } from "@/components/ui/skeleton";
import {
  useDeploymentApprovals,
  useDeploymentChannels,
  useDeploymentLocks,
  useDeploymentOverview,
  useDeploymentPresets,
  useDeploymentRelease,
  useDeploymentReleases,
  useDeploymentRollout,
  useDeploymentRollouts,
  useDeploymentRun,
  useDeploymentRuns,
  useDeploymentSchedules,
  useDeploymentTarget,
  useDeploymentTargets,
  useDeploymentWebhooks,
  useProfiles,
} from "@/lib/queries";
import { apiDelete, apiGet, apiPost, apiPut } from "@/lib/api";
import { cn, errorMessage, formatDate, relative } from "@/lib/utils";
import type {
  DeploymentApproval,
  DeploymentDiff,
  DeploymentPreset,
  DeploymentRelease,
  DeploymentRollout,
  DeploymentRun,
  DeploymentSchedule,
  DeploymentTarget,
} from "@/types";

const TABS = [
  { value: "targets", label: "Targets" },
  { value: "releases", label: "Releases" },
  { value: "runs", label: "Runs" },
  { value: "approvals", label: "Approvals" },
  { value: "delivery", label: "Schedules & rollout" },
];

function bytes(value: number) {
  if (!value) return "0 B";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 * 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
  return `${(value / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function duration(ms: number) {
  if (!ms) return "0 ms";
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`;
}

function tone(status?: string) {
  const value = (status || "").toUpperCase();
  if (["SUCCEEDED", "SUCCESS", "IN_SYNC", "APPROVED", "PROMOTED", "BUILT"].includes(value)) {
    return "mint" as const;
  }
  if (["ROLLED_BACK", "PARTIAL", "PENDING_APPROVAL", "BLOCKED", "SKIPPED"].includes(value)) {
    return "amber" as const;
  }
  if (["FAILED", "NEEDS_ATTENTION", "REJECTED", "DRIFT", "UNREACHABLE", "ROLLBACK_FAILED"].includes(value)) {
    return "danger" as const;
  }
  if (["RUNNING", "ROLLING_BACK", "PENDING"].includes(value)) return "teal" as const;
  return "muted" as const;
}

function shortRelease(value?: string | null) {
  return value ? value.slice(0, 21) : "—";
}

const emptyTarget = {
  name: "",
  profile_id: "",
  app_name: "",
  stack: "custom",
  app_root: "/var/www/app",
  health_url: "",
  default_channel: "stable",
  retention_count: 5,
  requires_approval: false,
  two_person: false,
  allow_agent_deploy: false,
};

export default function DeploymentsPage() {
  const [tab, setTab] = useState("targets");
  const [targetModal, setTargetModal] = useState(false);
  const [releaseModal, setReleaseModal] = useState(false);
  const [deployModal, setDeployModal] = useState<DeploymentTarget | null>(null);
  const [diffOpen, setDiffOpen] = useState(false);
  const [manifest, setManifest] = useState<DeploymentRelease | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [targetId, setTargetId] = useState<string | null>(null);
  const [scheduleModal, setScheduleModal] = useState(false);
  const [rolloutModal, setRolloutModal] = useState(false);
  const [webhookModal, setWebhookModal] = useState(false);
  const [rolloutId, setRolloutId] = useState<string | null>(null);
  const [parityForm, setParityForm] = useState({ source: "", target: "" });
  const [parityResult, setParityResult] = useState<{
    ok: boolean;
    missing_env_keys: string[];
    extra_env_keys: string[];
    warnings: string[];
    blockers: string[];
  } | null>(null);
  const [parityError, setParityError] = useState<string | null>(null);

  const overview = useDeploymentOverview();
  const targets = useDeploymentTargets();
  const releases = useDeploymentReleases();
  const runs = useDeploymentRuns();
  const approvals = useDeploymentApprovals();
  const pendingApprovals = useMemo(
    () =>
      (approvals.data ?? []).filter((item) =>
        ["PENDING", "PENDING_APPROVAL"].includes(item.status),
      ),
    [approvals.data],
  );
  const locks = useDeploymentLocks();
  const schedules = useDeploymentSchedules();
  const rollouts = useDeploymentRollouts();
  const webhooks = useDeploymentWebhooks();
  const presets = useDeploymentPresets();
  const profiles = useProfiles();
  const queryClient = useQueryClient();

  const [targetForm, setTargetForm] = useState({ ...emptyTarget });
  const [releaseForm, setReleaseForm] = useState({
    target_id: "",
    app_name: "",
    source_dir: "",
    notes: "",
  });
  const [deployForm, setDeployForm] = useState({ release_id: "", channel: "stable", dry_run: false });
  const [diffForm, setDiffForm] = useState({ left: "", right: "" });
  const [scheduleForm, setScheduleForm] = useState({
    name: "Nightly window",
    target_id: "",
    kind: "daily",
    window_start: "02:00",
    window_end: "05:00",
    days: "mon,tue,wed,thu,fri",
    cron: "",
    release_mode: "latest",
  });
  const [rolloutForm, setRolloutForm] = useState({
    name: "Canary rollout",
    release_id: "",
    target_ids: [] as string[],
    strategy: "canary",
    max_parallel: 1,
    halt_on_failure: true,
  });
  const [webhookForm, setWebhookForm] = useState({
    name: "",
    target_id: "",
    channel: "stable",
    secret: "",
  });

  const selectedTarget = useDeploymentTarget(targetId ?? undefined);
  const selectedRun = useDeploymentRun(runId ?? undefined);
  const selectedRollout = useDeploymentRollout(rolloutId ?? undefined);

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["deployments"] });
  };

  const createTarget = useMutation({
    mutationFn: () => apiPost<DeploymentTarget>("/api/v1/deployments/targets", targetForm),
    onSuccess: () => {
      toast.success("Deployment target created");
      setTargetModal(false);
      setTargetForm({ ...emptyTarget });
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const buildRelease = useMutation({
    mutationFn: () =>
      apiPost<DeploymentRelease>("/api/v1/deployments/releases", {
        ...releaseForm,
        target_id: releaseForm.target_id || null,
        app_name: releaseForm.app_name || null,
      }),
    onSuccess: (release) => {
      toast.success(`Release ${release.release_id} built`, {
        description: `${bytes(release.artifact_bytes)} · ${release.file_count} files`,
      });
      setReleaseModal(false);
      setReleaseForm({ target_id: "", app_name: "", source_dir: "", notes: "" });
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const startDeploy = useMutation({
    mutationFn: (target: DeploymentTarget) =>
      apiPost<DeploymentRun>("/api/v1/deployments/runs", {
        target_id: target.id,
        release_id: deployForm.release_id,
        channel: deployForm.channel,
        dry_run: deployForm.dry_run,
      }),
    onSuccess: (run) => {
      toast.success("Deployment started", { description: `${run.phase} · ${run.correlation_id}` });
      setDeployModal(null);
      setRunId(run.id);
      setTab("runs");
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const action = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) =>
      apiPost<Record<string, unknown>>(path, body),
    onSuccess: () => {
      toast.success("Action completed");
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const rollback = useMutation({
    mutationFn: ({ targetId: id, releaseId }: { targetId: string; releaseId?: string }) =>
      apiPost<DeploymentRun>(`/api/v1/deployments/targets/${id}/rollback`, {
        release_id: releaseId,
      }),
    onSuccess: (run) => {
      toast.success("Rollback started", { description: run.correlation_id });
      setRunId(run.id);
      setTab("runs");
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const approve = useMutation({
    mutationFn: ({ approval, approved, note }: { approval: DeploymentApproval; approved: boolean; note: string }) =>
      apiPost(`/api/v1/deployments/approvals/${approval.id}/${approved ? "approve" : "reject"}`, {
        note,
      }),
    onSuccess: (_data, variables) => {
      toast.success(variables.approved ? "Approval recorded" : "Deployment rejected");
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const cancelRun = useMutation({
    mutationFn: (id: string) => apiPost(`/api/v1/deployments/runs/${id}/cancel`),
    onSuccess: () => {
      toast.success("Cancellation requested");
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createSchedule = useMutation({
    mutationFn: () =>
      apiPost<DeploymentSchedule>("/api/v1/deployments/schedules", {
        ...scheduleForm,
        days: scheduleForm.days
          .split(",")
          .map((item) => item.trim().toLowerCase())
          .filter(Boolean),
        cron: scheduleForm.cron || null,
      }),
    onSuccess: () => {
      toast.success("Deployment calendar created");
      setScheduleModal(false);
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createRollout = useMutation({
    mutationFn: () =>
      apiPost<DeploymentRollout>("/api/v1/deployments/rollouts", {
        ...rolloutForm,
      }),
    onSuccess: (rollout) => {
      toast.success("Rollout started");
      setRolloutModal(false);
      setRolloutId(rollout.id);
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createWebhook = useMutation({
    mutationFn: () =>
      apiPost("/api/v1/deployments/webhooks", {
        ...webhookForm,
      }),
    onSuccess: () => {
      toast.success("Signed deployment webhook created");
      setWebhookModal(false);
      setWebhookForm({ name: "", target_id: "", channel: "stable", secret: "" });
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const breakLock = useMutation({
    mutationFn: (id: string) =>
      apiPost(`/api/v1/deployments/locks/${id}/break`, { note: "Broken from console" }),
    onSuccess: () => {
      toast.success("Lock broken");
      invalidate();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const releaseOptions = useMemo(() => releases.data ?? [], [releases.data]);
  const targetOptions = useMemo(() => targets.data ?? [], [targets.data]);
  const deployableReleases = useMemo(() => {
    if (!deployModal) return releaseOptions;
    return releaseOptions.filter(
      (release) => !release.target_id || release.target_id === deployModal.id,
    );
  }, [deployModal, releaseOptions]);

  const applyPreset = (key: string) => {
    const preset = presets.data?.find((item) => item.key === key) as DeploymentPreset | undefined;
    setTargetForm((current) => ({
      ...current,
      stack: key,
      app_root: current.app_root || "/var/www/app",
      health_url: preset?.health_url || current.health_url,
    }));
  };

  const runParity = async () => {
    setParityError(null);
    try {
      const result = await apiGet<{
        ok: boolean;
        missing_env_keys: string[];
        extra_env_keys: string[];
        warnings: string[];
        blockers: string[];
      }>(
        `/api/v1/deployments/parity?source_target_id=${encodeURIComponent(parityForm.source)}&target_id=${encodeURIComponent(parityForm.target)}`,
      );
      setParityResult(result);
    } catch (error) {
      setParityError(errorMessage(error));
    }
  };

  return (
    <div className="pb-12">
      <PageHeader
        eyebrow={
          <>
            <Rocket size={13} />
            Native delivery
          </>
        }
        title="Deployments"
        description="Build locally, ship one hash-addressed artifact, switch atomically, and roll back in a second."
        meta={
          <>
            <Badge tone="teal">{overview.data?.targets ?? 0} targets</Badge>
            <Badge tone={(overview.data?.pending_approvals ?? 0) > 0 ? "amber" : "muted"}>
              {overview.data?.pending_approvals ?? 0} approvals
            </Badge>
            <Badge tone={(overview.data?.drifting_targets ?? 0) > 0 ? "danger" : "mint"}>
              {overview.data?.drifting_targets ?? 0} drifting
            </Badge>
          </>
        }
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                invalidate();
                toast.success("Refreshed");
              }}
            >
              <RefreshCw size={14} /> Refresh
            </Button>
            <Button size="sm" onClick={() => setTargetModal(true)}>
              <Plus size={14} /> New target
            </Button>
          </div>
        }
      />

      <div className="mb-5 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          icon={Rocket}
          label="Deployments / 24h"
          value={overview.data?.deployments_24h ?? 0}
          sub={`${overview.data?.success_rate ?? 0}% success`}
          tone="teal"
        />
        <KpiCard
          icon={RotateCcw}
          label="Rollbacks / 24h"
          value={overview.data?.rollbacks_24h ?? 0}
          sub={`${overview.data?.failures_24h ?? 0} failed attempts`}
          tone={(overview.data?.rollbacks_24h ?? 0) > 0 ? "amber" : "mint"}
        />
        <KpiCard
          icon={Package}
          label="Releases retained"
          value={overview.data?.releases ?? 0}
          sub="Immutable, hash-addressed"
          tone="coral"
        />
        <KpiCard
          icon={Lock}
          label="Active locks"
          value={overview.data?.active_locks ?? 0}
          sub={`${overview.data?.frozen_targets ?? 0} frozen targets`}
          tone={(overview.data?.active_locks ?? 0) > 0 ? "amber" : "mint"}
        />
      </div>

      <Tabs tabs={TABS} value={tab} onValueChange={setTab} className="mb-5" />

      {tab === "targets" && (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1.45fr)_minmax(340px,0.75fr)]">
          <Card>
            <CardHeader
              title="Deployment targets"
              subtitle="One application, one server, one declared deployment policy."
              icon={<Layers size={16} />}
              action={
                <Button size="sm" variant="secondary" onClick={() => setTargetModal(true)}>
                  <Plus size={14} /> Add
                </Button>
              }
            />
            <CardBody className="pt-4">
              {targets.isLoading ? (
                <TableSkeleton rows={6} />
              ) : targets.isError ? (
                <InlineError message={errorMessage(targets.error)} />
              ) : !targetOptions.length ? (
                <EmptyState
                  icon={<Rocket size={18} />}
                  title="No deployment targets"
                  description="Register an application root, supervisor, health URL, and retention policy."
                  action={
                    <Button size="sm" onClick={() => setTargetModal(true)}>
                      <Plus size={14} /> New target
                    </Button>
                  }
                />
              ) : (
                <div className="space-y-2">
                  {targetOptions.map((target) => (
                    <button
                      key={target.id}
                      onClick={() => setTargetId(target.id)}
                      className={cn(
                        "flex w-full items-center justify-between gap-4 rounded-2xl border p-3.5 text-left transition-all",
                        targetId === target.id
                          ? "border-coral/35 bg-coral-50/60 shadow-sm"
                          : "border-line bg-surface hover:border-line-strong hover:bg-surface-muted/50",
                      )}
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[13.5px] font-bold text-ink">{target.name}</span>
                          <Badge tone="muted">{target.environment}</Badge>
                          <Badge tone="teal">{target.stack}</Badge>
                          {target.frozen ? <Badge tone="amber">frozen</Badge> : null}
                          {target.requires_approval ? <Badge tone="violet">approval</Badge> : null}
                          <Badge tone={tone(target.drift_status)}>{target.drift_status}</Badge>
                        </div>
                        <p className="mt-1 truncate text-[11.5px] text-muted">
                          {target.app_root} · current {shortRelease(target.current_release_id)} ·{" "}
                          {target.last_deployed_at ? relative(target.last_deployed_at) : "never deployed"}
                        </p>
                      </div>
                      <ChevronRight size={16} className="shrink-0 text-muted-soft" />
                    </button>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>

          <div className="space-y-5">
            {selectedTarget.data ? (
              <TargetPanel
                target={selectedTarget.data}
                onDeploy={(target) => {
                  setDeployModal(target);
                  const latest = releaseOptions.find(
                    (release) => !release.target_id || release.target_id === target.id,
                  );
                  setDeployForm({
                    release_id: latest?.release_id || "",
                    channel: target.default_channel,
                    dry_run: false,
                  });
                }}
                onAction={(path, body) => action.mutate({ path, body })}
                onRollback={() =>
                  rollback.mutate({ targetId: selectedTarget.data!.id })
                }
                onOpenRelease={(releaseId) => {
                  const found = releaseOptions.find((release) => release.release_id === releaseId);
                  if (found) setManifest(found);
                }}
              />
            ) : (
              <Card>
                <CardBody>
                  <EmptyState
                    compact
                    icon={<ChevronRight size={17} />}
                    title="Select a target"
                    description="Inspect releases, drift, channels, and one-click actions."
                  />
                </CardBody>
              </Card>
            )}
          </div>
        </div>
      )}

      {tab === "releases" && (
        <Card>
          <CardHeader
            title="Release registry"
            subtitle="Every release is immutable, signed, and recorded with its manifest."
            icon={<Package size={16} />}
            action={
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    setDiffForm({
                      left: releaseOptions[1]?.release_id || "",
                      right: releaseOptions[0]?.release_id || "",
                    });
                    setDiffOpen(true);
                  }}
                >
                  <FileDiff size={14} /> Compare
                </Button>
                <Button size="sm" onClick={() => setReleaseModal(true)}>
                  <Package size={14} /> Build release
                </Button>
              </div>
            }
          />
          <CardBody className="pt-4">
            {releases.isLoading ? (
              <ListSkeleton rows={7} />
            ) : !releaseOptions.length ? (
              <EmptyState
                icon={<Package size={18} />}
                title="No releases yet"
                description="Build an artifact from a local source directory. It is packaged and signed before transfer."
                action={
                  <Button size="sm" onClick={() => setReleaseModal(true)}>
                    <Package size={14} /> Build release
                  </Button>
                }
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[900px] text-left text-[12px]">
                  <thead className="text-[10px] uppercase tracking-[0.12em] text-muted-soft">
                    <tr>
                      <th className="pb-2 pr-3 font-semibold">Release</th>
                      <th className="pb-2 pr-3 font-semibold">App</th>
                      <th className="pb-2 pr-3 font-semibold">Status</th>
                      <th className="pb-2 pr-3 font-semibold">Files</th>
                      <th className="pb-2 pr-3 font-semibold">Size</th>
                      <th className="pb-2 pr-3 font-semibold">Built</th>
                      <th className="pb-2 font-semibold">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {releaseOptions.map((release) => (
                      <tr key={release.id} className="border-t border-line/70">
                        <td className="py-2.5 pr-3">
                          <div className="flex items-center gap-2">
                            <code className="rounded-md bg-surface-muted px-1.5 py-0.5 text-[11px] text-ink">
                              {release.release_id}
                            </code>
                            {release.cache_hit ? <Badge tone="mint">cache</Badge> : null}
                            {release.migrations.some((item) => item.unsafe) ? (
                              <Badge tone="danger">unsafe migration</Badge>
                            ) : null}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-ink-soft">{release.app_name}</td>
                        <td className="py-2.5 pr-3">
                          <Badge tone={tone(release.status)}>{release.status}</Badge>
                        </td>
                        <td className="py-2.5 pr-3 text-muted">{release.file_count}</td>
                        <td className="py-2.5 pr-3 text-muted">{bytes(release.artifact_bytes)}</td>
                        <td className="py-2.5 pr-3 text-muted">{relative(release.built_at)}</td>
                        <td className="py-2.5">
                          <div className="flex items-center gap-1">
                            <Button size="iconSm" variant="ghost" onClick={() => setManifest(release)}>
                              <Boxes size={13} />
                            </Button>
                            <Button
                              size="iconSm"
                              variant="ghost"
                              title="Roll back to this release"
                              onClick={() => {
                                if (!release.target_id) return;
                                rollback.mutate({
                                  targetId: release.target_id,
                                  releaseId: release.release_id,
                                });
                              }}
                            >
                              <RotateCcw size={13} />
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
      )}

      {tab === "runs" && (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1.2fr)_minmax(380px,0.8fr)]">
          <Card>
            <CardHeader
              title="Deployment runs"
              subtitle="One correlated trail from preflight to promotion."
              icon={<History size={16} />}
            />
            <CardBody className="pt-4">
              {runs.isLoading ? (
                <ListSkeleton rows={8} />
              ) : !runs.data?.length ? (
                <EmptyState compact icon={<History size={17} />} title="No runs yet" />
              ) : (
                <div className="space-y-2">
                  {runs.data.map((run) => (
                    <button
                      key={run.id}
                      onClick={() => setRunId(run.id)}
                      className={cn(
                        "flex w-full items-center justify-between gap-3 rounded-xl border p-3 text-left transition-all",
                        runId === run.id
                          ? "border-coral/35 bg-coral-50/60"
                          : "border-line bg-surface hover:bg-surface-muted/50",
                      )}
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge status={run.status} />
                          <Badge tone="muted">{run.phase}</Badge>
                          <span className="text-[12px] font-semibold text-ink">
                            {shortRelease(run.release_id)}
                          </span>
                        </div>
                        <p className="mt-1 truncate text-[11px] text-muted">
                          {run.actor_name || run.actor_type} · {run.trigger} · {relative(run.created_at)}
                        </p>
                      </div>
                      <span className="shrink-0 text-[11px] text-muted">{duration(run.duration_ms)}</span>
                    </button>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Run timeline" subtitle="Phase-level steps and failure reasons." icon={<Clock3 size={16} />} />
            <CardBody className="pt-4">
              {!runId ? (
                <EmptyState compact icon={<Clock3 size={17} />} title="Select a run" />
              ) : selectedRun.isLoading ? (
                <ListSkeleton rows={8} />
              ) : selectedRun.data ? (
                <RunTimeline
                  run={selectedRun.data}
                  onCancel={() => cancelRun.mutate(selectedRun.data!.id)}
                />
              ) : (
                <InlineError message="Run not found" />
              )}
            </CardBody>
          </Card>
        </div>
      )}

      {tab === "approvals" && (
        <Card>
          <CardHeader
            title="Pending approvals"
            subtitle="High-risk targets can require one operator or a two-person rule."
            icon={<ShieldCheck size={16} />}
          />
          <CardBody className="pt-4">
            {approvals.isLoading ? (
              <ListSkeleton rows={4} />
            ) : !pendingApprovals.length ? (
              <EmptyState compact icon={<Check size={17} />} title="No pending approvals" />
            ) : (
              <div className="space-y-3">
                {pendingApprovals.map((approval) => (
                  <div key={approval.id} className="rounded-2xl border border-line p-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <p className="text-[13px] font-bold text-ink">
                          {approval.target_name || approval.target_id} · {shortRelease(approval.release_id)}
                        </p>
                        <p className="mt-1 text-[11.5px] text-muted">
                          {approval.requested_by} · {relative(approval.created_at)} ·{" "}
                          {approval.approvals.length}/{approval.required_approvals} approvals
                        </p>
                      </div>
                      <Badge tone={tone(approval.status)}>{approval.status}</Badge>
                    </div>
                    <div className="mt-3 grid gap-2 text-[11.5px] text-muted md:grid-cols-3">
                      <span>Files +{approval.diff?.files?.added_count ?? 0}</span>
                      <span>Migrations {(approval.diff?.migrations?.added ?? []).length}</span>
                      <span>Env keys +{(approval.diff?.env_keys?.added ?? []).length}</span>
                    </div>
                    <div className="mt-3 flex gap-2">
                      <Button
                        size="sm"
                        variant="dark"
                        loading={approve.isPending}
                        onClick={() => approve.mutate({ approval, approved: true, note: "Approved in console" })}
                      >
                        <Check size={14} /> Approve
                      </Button>
                      <Button
                        size="sm"
                        variant="outlineDanger"
                        onClick={() => approve.mutate({ approval, approved: false, note: "Rejected in console" })}
                      >
                        <X size={14} /> Reject
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardBody>
        </Card>
      )}

      {tab === "delivery" && (
        <div className="grid gap-5 xl:grid-cols-2">
          <Card>
            <CardHeader
              title="Off-peak schedules"
              subtitle="Daily windows, cron expressions, or one-time deployments."
              icon={<CalendarClock size={16} />}
              action={
                <Button size="sm" variant="secondary" onClick={() => setScheduleModal(true)}>
                  <Plus size={14} /> Add
                </Button>
              }
            />
            <CardBody className="space-y-2 pt-4">
              {schedules.isLoading ? (
                <ListSkeleton rows={3} />
              ) : !schedules.data?.length ? (
                <EmptyState compact icon={<CalendarClock size={17} />} title="No deployment calendars" />
              ) : (
                schedules.data.map((schedule) => (
                  <div key={schedule.id} className="flex items-center justify-between rounded-xl border border-line p-3">
                    <div>
                      <p className="text-[12.5px] font-semibold text-ink">{schedule.name}</p>
                      <p className="mt-0.5 text-[11px] text-muted">
                        {schedule.kind} · {schedule.cron || `${schedule.window_start}–${schedule.window_end}`} ·{" "}
                        next {schedule.next_run_at ? relative(schedule.next_run_at) : "—"}
                      </p>
                    </div>
                    <Badge tone={schedule.enabled ? "mint" : "muted"}>
                      {schedule.enabled ? "enabled" : "paused"}
                    </Badge>
                  </div>
                ))
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Fleet rollouts"
              subtitle="Canary first, then bounded parallel fan-out with a halt policy."
              icon={<Layers size={16} />}
              action={
                <Button size="sm" variant="secondary" onClick={() => setRolloutModal(true)}>
                  <Plus size={14} /> New rollout
                </Button>
              }
            />
            <CardBody className="space-y-2 pt-4">
              {rollouts.isLoading ? (
                <ListSkeleton rows={3} />
              ) : !rollouts.data?.length ? (
                <EmptyState compact icon={<Layers size={17} />} title="No rollouts" />
              ) : (
                rollouts.data.map((rollout) => (
                  <button
                    key={rollout.id}
                    onClick={() => setRolloutId(rollout.id)}
                    className="flex w-full items-center justify-between rounded-xl border border-line p-3 text-left hover:bg-surface-muted/50"
                  >
                    <div>
                      <p className="text-[12.5px] font-semibold text-ink">{rollout.name}</p>
                      <p className="mt-0.5 text-[11px] text-muted">
                        {rollout.strategy} · {rollout.summary?.succeeded ?? 0}/{rollout.target_ids.length} succeeded
                      </p>
                    </div>
                    <StatusBadge status={rollout.status} />
                  </button>
                ))
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Signed webhooks"
              subtitle="Trigger a deployment on a merge or tagged release."
              icon={<Webhook size={16} />}
              action={
                <Button size="sm" variant="secondary" onClick={() => setWebhookModal(true)}>
                  <Plus size={14} /> Add
                </Button>
              }
            />
            <CardBody className="space-y-2 pt-4">
              {!webhooks.data?.length ? (
                <EmptyState compact icon={<Webhook size={17} />} title="No deployment webhooks" />
              ) : (
                webhooks.data.map((webhook) => (
                  <div key={webhook.id} className="flex items-center justify-between rounded-xl border border-line p-3">
                    <div>
                      <p className="text-[12.5px] font-semibold text-ink">{webhook.name}</p>
                      <p className="mt-0.5 text-[11px] text-muted">
                        channel {webhook.channel} ·{" "}
                        {webhook.last_received_at ? `last ${relative(webhook.last_received_at)}` : "never used"}
                      </p>
                    </div>
                    <Button size="iconSm" variant="ghost" onClick={() => apiDelete(`/api/v1/deployments/webhooks/${webhook.id}`).then(invalidate)}>
                      <Trash2 size={13} />
                    </Button>
                  </div>
                ))
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Deployment locks"
              subtitle="A lock protects mutation independently of lease TTL."
              icon={<Lock size={16} />}
            />
            <CardBody className="space-y-2 pt-4">
              {!locks.data?.length ? (
                <EmptyState compact icon={<Lock size={17} />} title="No deployment locks" />
              ) : (
                locks.data.slice(0, 12).map((lock) => (
                  <div key={lock.id} className="flex items-center justify-between rounded-xl border border-line p-3">
                    <div>
                      <p className="text-[12px] font-semibold text-ink">
                        {lock.owner} · {lock.status}
                      </p>
                      <p className="mt-0.5 text-[11px] text-muted">
                        acquired {relative(lock.acquired_at)} · expires {relative(lock.expires_at)}
                      </p>
                    </div>
                    {lock.status === "ACTIVE" ? (
                      <Button size="sm" variant="outlineDanger" onClick={() => breakLock.mutate(lock.id)}>
                        Break
                      </Button>
                    ) : (
                      <Badge tone="muted">{lock.status}</Badge>
                    )}
                  </div>
                ))
              )}
            </CardBody>
          </Card>
          <Card>
            <CardHeader
              title="Environment parity"
              subtitle="Catch missing variables and service mismatches before promotion."
              icon={<ArrowRightLeft size={16} />}
            />
            <CardBody className="space-y-3 pt-4">
              <div className="grid gap-2 md:grid-cols-2">
                <Field label="Source environment">
                  <Select
                    value={parityForm.source}
                    onChange={(event) => setParityForm({ ...parityForm, source: event.target.value })}
                  >
                    <option value="">Select source</option>
                    {targetOptions.map((target) => (
                      <option key={target.id} value={target.id}>
                        {target.name}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Promotion target">
                  <Select
                    value={parityForm.target}
                    onChange={(event) => setParityForm({ ...parityForm, target: event.target.value })}
                  >
                    <option value="">Select target</option>
                    {targetOptions.map((target) => (
                      <option key={target.id} value={target.id}>
                        {target.name}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
              <Button
                size="sm"
                variant="secondary"
                disabled={!parityForm.source || !parityForm.target}
                onClick={runParity}
              >
                <ArrowRightLeft size={14} /> Compare environments
              </Button>
              {parityError ? <InlineError message={parityError} /> : null}
              {parityResult ? (
                <div className="space-y-2 text-[11.5px]">
                  <Badge tone={parityResult.ok ? "mint" : "danger"}>
                    {parityResult.ok ? "parity ok" : "blocked"}
                  </Badge>
                  {parityResult.missing_env_keys.length ? (
                    <p className="text-danger">Missing: {parityResult.missing_env_keys.join(", ")}</p>
                  ) : null}
                  {parityResult.extra_env_keys.length ? (
                    <p className="text-muted">Extra: {parityResult.extra_env_keys.join(", ")}</p>
                  ) : null}
                  {parityResult.warnings.map((warning) => (
                    <p key={warning} className="text-amber">
                      {warning}
                    </p>
                  ))}
                  {parityResult.blockers.map((blocker) => (
                    <p key={blocker} className="text-danger">
                      {blocker}
                    </p>
                  ))}
                </div>
              ) : null}
            </CardBody>
          </Card>
        </div>
      )}
      <Modal
        open={targetModal}
        onOpenChange={setTargetModal}
        title="New deployment target"
        description="Declare the app root, supervisor, health gate, and safety policy."
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setTargetModal(false)}>
              Cancel
            </Button>
            <Button loading={createTarget.isPending} onClick={() => createTarget.mutate()}>
              <Plus size={14} /> Create target
            </Button>
          </>
        }
      >
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Name" required>
            <Input
              value={targetForm.name}
              onChange={(event) => setTargetForm({ ...targetForm, name: event.target.value })}
              placeholder="storefront-prod"
            />
          </Field>
          <Field label="Application name" required>
            <Input
              value={targetForm.app_name}
              onChange={(event) => setTargetForm({ ...targetForm, app_name: event.target.value })}
              placeholder="storefront"
            />
          </Field>
          <Field label="Server profile" required>
            <Select
              value={targetForm.profile_id}
              onChange={(event) => setTargetForm({ ...targetForm, profile_id: event.target.value })}
            >
              <option value="">Select a profile</option>
              {(profiles.data ?? []).map((profile) => (
                <option key={profile.id} value={profile.id}>
                  {profile.display_name} · {profile.hostname}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Stack preset">
            <Select value={targetForm.stack} onChange={(event) => applyPreset(event.target.value)}>
              {(presets.data ?? []).map((preset) => (
                <option key={preset.key} value={preset.key}>
                  {preset.label || preset.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Application root" required>
            <Input
              value={targetForm.app_root}
              onChange={(event) => setTargetForm({ ...targetForm, app_root: event.target.value })}
            />
          </Field>
          <Field label="Health URL">
            <Input
              value={targetForm.health_url}
              onChange={(event) => setTargetForm({ ...targetForm, health_url: event.target.value })}
              placeholder="https://app.example.com/health"
            />
          </Field>
          <Field label="Default channel">
            <Input
              value={targetForm.default_channel}
              onChange={(event) =>
                setTargetForm({ ...targetForm, default_channel: event.target.value })
              }
            />
          </Field>
          <Field label="Retention count">
            <Input
              type="number"
              min={1}
              value={targetForm.retention_count}
              onChange={(event) =>
                setTargetForm({ ...targetForm, retention_count: Number(event.target.value) })
              }
            />
          </Field>
        </div>
        <div className="mt-4 grid gap-2 md:grid-cols-3">
          {[
            ["requires_approval", "Require approval"],
            ["two_person", "Two-person rule"],
            ["allow_agent_deploy", "Allow agent deploys"],
          ].map(([key, label]) => (
            <label key={key} className="flex items-center gap-2 rounded-xl border border-line px-3 py-2 text-[12px] text-ink-soft">
              <input
                type="checkbox"
                checked={Boolean(targetForm[key as keyof typeof targetForm])}
                onChange={(event) =>
                  setTargetForm({ ...targetForm, [key]: event.target.checked })
                }
              />
              {label}
            </label>
          ))}
        </div>
      </Modal>

      {/* Release build */}
      <Modal
        open={releaseModal}
        onOpenChange={setReleaseModal}
        title="Build a release"
        description="ServerMind packages locally, scans for secrets, signs the checksum, and records the manifest."
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setReleaseModal(false)}>
              Cancel
            </Button>
            <Button loading={buildRelease.isPending} onClick={() => buildRelease.mutate()}>
              <Package size={14} /> Build
            </Button>
          </>
        }
      >
        <div className="grid gap-4">
          <Field label="Target (optional)">
            <Select
              value={releaseForm.target_id}
              onChange={(event) => setReleaseForm({ ...releaseForm, target_id: event.target.value })}
            >
              <option value="">No target · build only</option>
              {targetOptions.map((target) => (
                <option key={target.id} value={target.id}>
                  {target.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Application name" hint="Required when no target is selected">
            <Input
              value={releaseForm.app_name}
              onChange={(event) => setReleaseForm({ ...releaseForm, app_name: event.target.value })}
            />
          </Field>
          <Field label="Local source directory" required>
            <Input
              value={releaseForm.source_dir}
              onChange={(event) => setReleaseForm({ ...releaseForm, source_dir: event.target.value })}
              placeholder="E:\\apps\\storefront"
            />
          </Field>
          <Field label="Release notes">
            <Textarea
              value={releaseForm.notes}
              onChange={(event) => setReleaseForm({ ...releaseForm, notes: event.target.value })}
              placeholder="What changed in this release?"
            />
          </Field>
        </div>
      </Modal>

      {/* Deploy */}
      <Modal
        open={Boolean(deployModal)}
        onOpenChange={(open) => !open && setDeployModal(null)}
        title={`Deploy to ${deployModal?.name ?? ""}`}
        description="The current release stays live until the switch. Health failure triggers automatic rollback."
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeployModal(null)}>
              Cancel
            </Button>
            <Button
              loading={startDeploy.isPending}
              disabled={!deployForm.release_id}
              onClick={() => deployModal && startDeploy.mutate(deployModal)}
            >
              <Play size={14} /> {deployForm.dry_run ? "Dry run" : "Deploy"}
            </Button>
          </>
        }
      >
        <div className="grid gap-4">
          <Field label="Release" required>
            <Select
              value={deployForm.release_id}
              onChange={(event) => setDeployForm({ ...deployForm, release_id: event.target.value })}
            >
              <option value="">Select a release</option>
              {deployableReleases.map((release) => (
                <option key={release.id} value={release.release_id}>
                  {release.release_id} · {release.file_count} files · {bytes(release.artifact_bytes)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Channel">
            <Input
              value={deployForm.channel}
              onChange={(event) => setDeployForm({ ...deployForm, channel: event.target.value })}
            />
          </Field>
          <label className="flex items-center gap-2 rounded-xl border border-line px-3 py-2 text-[12px] text-ink-soft">
            <input
              type="checkbox"
              checked={deployForm.dry_run}
              onChange={(event) => setDeployForm({ ...deployForm, dry_run: event.target.checked })}
            />
            Dry run only (no remote mutation)
          </label>
          {deployModal?.frozen ? (
            <InlineError
              title="Target is frozen"
              message={deployModal.freeze_reason || "Unfreeze before deploying. Rollback stays available."}
            />
          ) : null}
        </div>
      </Modal>

      {/* Diff */}
      <Modal
        open={diffOpen}
        onOpenChange={setDiffOpen}
        title="Release diff"
        description="Files, migrations, dependencies, and environment keys between two releases."
        size="xl"
        footer={
          <Button variant="ghost" onClick={() => setDiffOpen(false)}>
            Close
          </Button>
        }
      >
        <DiffView left={diffForm.left} right={diffForm.right} onChange={setDiffForm} releases={releaseOptions} />
      </Modal>

      {/* Manifest */}
      <Modal
        open={Boolean(manifest)}
        onOpenChange={(open) => !open && setManifest(null)}
        title={manifest ? `Release ${manifest.release_id}` : "Release"}
        description="Immutable artifact identity, provenance, and manifest."
        size="xl"
        footer={
          <Button variant="ghost" onClick={() => setManifest(null)}>
            Close
          </Button>
        }
      >
        {manifest ? <ManifestView release={manifest} /> : null}
      </Modal>

      {/* Schedule */}
      <Modal
        open={scheduleModal}
        onOpenChange={setScheduleModal}
        title="New deployment calendar"
        description="Deploy in a safe window, on a cron, or once at a chosen time."
        footer={
          <>
            <Button variant="ghost" onClick={() => setScheduleModal(false)}>
              Cancel
            </Button>
            <Button loading={createSchedule.isPending} onClick={() => createSchedule.mutate()}>
              <Plus size={14} /> Create
            </Button>
          </>
        }
      >
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Name">
            <Input
              value={scheduleForm.name}
              onChange={(event) => setScheduleForm({ ...scheduleForm, name: event.target.value })}
            />
          </Field>
          <Field label="Target">
            <Select
              value={scheduleForm.target_id}
              onChange={(event) => setScheduleForm({ ...scheduleForm, target_id: event.target.value })}
            >
              <option value="">Select a target</option>
              {targetOptions.map((target) => (
                <option key={target.id} value={target.id}>
                  {target.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Kind">
            <Select
              value={scheduleForm.kind}
              onChange={(event) => setScheduleForm({ ...scheduleForm, kind: event.target.value })}
            >
              <option value="daily">Daily window</option>
              <option value="cron">Cron</option>
              <option value="once">One time</option>
            </Select>
          </Field>
          <Field label="Release mode">
            <Select
              value={scheduleForm.release_mode}
              onChange={(event) => setScheduleForm({ ...scheduleForm, release_mode: event.target.value })}
            >
              <option value="latest">Latest release</option>
              <option value="channel">Channel pointer</option>
            </Select>
          </Field>
          {scheduleForm.kind === "cron" ? (
            <Field label="Cron expression" hint="minute hour day month weekday" className="md:col-span-2">
              <Input
                value={scheduleForm.cron}
                onChange={(event) => setScheduleForm({ ...scheduleForm, cron: event.target.value })}
                placeholder="0 3 * * 2"
              />
            </Field>
          ) : (
            <>
              <Field label="Window start">
                <Input
                  type="time"
                  value={scheduleForm.window_start}
                  onChange={(event) => setScheduleForm({ ...scheduleForm, window_start: event.target.value })}
                />
              </Field>
              <Field label="Window end">
                <Input
                  type="time"
                  value={scheduleForm.window_end}
                  onChange={(event) => setScheduleForm({ ...scheduleForm, window_end: event.target.value })}
                />
              </Field>
              <Field label="Days" hint="comma separated" className="md:col-span-2">
                <Input
                  value={scheduleForm.days}
                  onChange={(event) => setScheduleForm({ ...scheduleForm, days: event.target.value })}
                />
              </Field>
            </>
          )}
        </div>
      </Modal>

      {/* Rollout */}
      <Modal
        open={rolloutModal}
        onOpenChange={setRolloutModal}
        title="New fleet rollout"
        description="The same artifact is promoted to every selected target."
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={() => setRolloutModal(false)}>
              Cancel
            </Button>
            <Button
              loading={createRollout.isPending}
              disabled={!rolloutForm.release_id || !rolloutForm.target_ids.length}
              onClick={() => createRollout.mutate()}
            >
              <Rocket size={14} /> Start rollout
            </Button>
          </>
        }
      >
        <div className="grid gap-4">
          <Field label="Name">
            <Input
              value={rolloutForm.name}
              onChange={(event) => setRolloutForm({ ...rolloutForm, name: event.target.value })}
            />
          </Field>
          <Field label="Release" required>
            <Select
              value={rolloutForm.release_id}
              onChange={(event) => setRolloutForm({ ...rolloutForm, release_id: event.target.value })}
            >
              <option value="">Select a release</option>
              {releaseOptions.map((release) => (
                <option key={release.id} value={release.release_id}>
                  {release.release_id} · {release.app_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Targets" required>
            <div className="grid max-h-56 gap-1 overflow-y-auto rounded-xl border border-line p-2">
              {targetOptions.map((target) => (
                <label key={target.id} className="flex items-center gap-2 rounded-lg px-2 py-1 text-[12px] text-ink-soft hover:bg-surface-muted">
                  <input
                    type="checkbox"
                    checked={rolloutForm.target_ids.includes(target.id)}
                    onChange={(event) =>
                      setRolloutForm({
                        ...rolloutForm,
                        target_ids: event.target.checked
                          ? [...rolloutForm.target_ids, target.id]
                          : rolloutForm.target_ids.filter((id) => id !== target.id),
                      })
                    }
                  />
                  {target.name} · {target.environment}
                </label>
              ))}
            </div>
          </Field>
          <div className="grid gap-4 md:grid-cols-2">
            <Field label="Strategy">
              <Select
                value={rolloutForm.strategy}
                onChange={(event) => setRolloutForm({ ...rolloutForm, strategy: event.target.value })}
              >
                <option value="canary">Canary first</option>
                <option value="parallel">Parallel</option>
              </Select>
            </Field>
            <Field label="Max parallel">
              <Input
                type="number"
                min={1}
                value={rolloutForm.max_parallel}
                onChange={(event) =>
                  setRolloutForm({ ...rolloutForm, max_parallel: Number(event.target.value) })
                }
              />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-[12px] text-ink-soft">
            <input
              type="checkbox"
              checked={rolloutForm.halt_on_failure}
              onChange={(event) =>
                setRolloutForm({ ...rolloutForm, halt_on_failure: event.target.checked })
              }
            />
            Halt the rollout on the first failure
          </label>
        </div>
      </Modal>

      {/* Webhook */}
      <Modal
        open={webhookModal}
        onOpenChange={setWebhookModal}
        title="New signed deployment webhook"
        description="POST with X-ServerMind-Signature: sha256=<HMAC of the raw body>."
        footer={
          <>
            <Button variant="ghost" onClick={() => setWebhookModal(false)}>
              Cancel
            </Button>
            <Button loading={createWebhook.isPending} onClick={() => createWebhook.mutate()}>
              <Webhook size={14} /> Create
            </Button>
          </>
        }
      >
        <div className="grid gap-4">
          <Field label="Name" required>
            <Input
              value={webhookForm.name}
              onChange={(event) => setWebhookForm({ ...webhookForm, name: event.target.value })}
              placeholder="merge-main"
            />
          </Field>
          <Field label="Target" required>
            <Select
              value={webhookForm.target_id}
              onChange={(event) => setWebhookForm({ ...webhookForm, target_id: event.target.value })}
            >
              <option value="">Select a target</option>
              {targetOptions.map((target) => (
                <option key={target.id} value={target.id}>
                  {target.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Channel">
            <Input
              value={webhookForm.channel}
              onChange={(event) => setWebhookForm({ ...webhookForm, channel: event.target.value })}
            />
          </Field>
          <Field label="Shared secret" required>
            <Input
              type="password"
              value={webhookForm.secret}
              onChange={(event) => setWebhookForm({ ...webhookForm, secret: event.target.value })}
            />
          </Field>
        </div>
      </Modal>

      {/* Rollout detail */}
      <Modal
        open={Boolean(rolloutId)}
        onOpenChange={(open) => !open && setRolloutId(null)}
        title={selectedRollout.data?.name || "Rollout"}
        description="Per-target results and halt policy outcome."
        size="lg"
        footer={
          <Button variant="ghost" onClick={() => setRolloutId(null)}>
            Close
          </Button>
        }
      >
        {selectedRollout.data ? (
          <div className="space-y-2">
            {(selectedRollout.data.runs ?? []).map((run) => (
              <div key={run.id} className="flex items-center justify-between rounded-xl border border-line p-3">
                <div>
                  <p className="text-[12px] font-semibold text-ink">{run.target_id}</p>
                  <p className="text-[11px] text-muted">
                    {run.phase} · {duration(run.duration_ms)}
                  </p>
                </div>
                <StatusBadge status={run.status} />
              </div>
            ))}
            {!selectedRollout.data.runs?.length ? (
              <EmptyState compact icon={<Layers size={17} />} title="No child runs yet" />
            ) : null}
          </div>
        ) : (
          <ListSkeleton rows={3} />
        )}
      </Modal>
    </div>
  );
}

function TargetPanel({
  target,
  onDeploy,
  onAction,
  onRollback,
  onOpenRelease,
}: {
  target: DeploymentTarget;
  onDeploy: (target: DeploymentTarget) => void;
  onAction: (path: string, body?: unknown) => void;
  onRollback: () => void;
  onOpenRelease: (releaseId: string) => void;
}) {
  const channels = useDeploymentChannels(target.id);
  return (
    <Card>
      <CardHeader
        title={target.name}
        subtitle={`${target.app_name} · ${target.environment} · ${target.stack}`}
        icon={<Rocket size={16} />}
        action={<StatusBadge status={target.drift_status} />}
      />
      <CardBody className="space-y-4 pt-4">
        <div className="rounded-2xl border border-line bg-surface-muted/50 p-3">
          <div className="flex items-center justify-between text-[11px] uppercase tracking-[0.12em] text-muted-soft">
            <span>Current release</span>
            <span>Previous</span>
          </div>
          <div className="mt-1 flex items-center justify-between gap-2">
            <button
              className="text-left font-mono text-[11.5px] font-semibold text-ink hover:text-coral"
              onClick={() => target.current_release_id && onOpenRelease(target.current_release_id)}
            >
              {target.current_release_id || "none"}
            </button>
            <button
              className="text-right font-mono text-[11px] text-muted hover:text-ink"
              onClick={() => target.previous_release_id && onOpenRelease(target.previous_release_id)}
            >
              {target.previous_release_id || "none"}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2 text-[11.5px]">
          <Info label="Root" value={target.app_root} />
          <Info label="Supervisor" value={`${target.supervisor}${target.service_name ? ` · ${target.service_name}` : ""}`} />
          <Info label="Health" value={target.health_url || "not configured"} />
          <Info label="Retention" value={`${target.retention_count} releases`} />
          <Info label="Channel" value={target.default_channel} />
          <Info label="Agent deploys" value={target.allow_agent_deploy ? "enabled" : "disabled"} />
        </div>

        {target.frozen ? (
          <div className="flex items-start gap-2 rounded-xl border border-amber/30 bg-amber/5 p-3 text-[11.5px] text-[#8A5A0C]">
            <Snowflake size={15} className="mt-0.5 shrink-0" />
            <span>{target.freeze_reason || "Target is frozen. Rollback is still allowed."}</span>
          </div>
        ) : null}

        <div className="rounded-2xl border border-line p-3">
          <div className="flex items-center justify-between">
            <p className="text-[10px] font-bold uppercase tracking-[0.12em] text-muted-soft">
              Release channels
            </p>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                const name = window.prompt("Channel name (for example: canary or tenant-a)");
                if (!name) return;
                const root = window.prompt("Optional channel app root (blank uses the target root)");
                onAction(`/api/v1/deployments/targets/${target.id}/channels`, {
                  name,
                  app_root: root || null,
                });
              }}
            >
              <Plus size={13} /> Add
            </Button>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {(channels.data ?? []).map((channel) => (
              <Badge
                key={channel.id}
                tone={channel.frozen ? "amber" : channel.name === target.default_channel ? "teal" : "muted"}
              >
                {channel.name}
                {channel.tenant ? ` · ${channel.tenant}` : ""}
                {channel.release_id ? ` · ${channel.release_id.slice(-8)}` : ""}
              </Badge>
            ))}
            {!channels.data?.length ? <span className="text-[11px] text-muted">—</span> : null}
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => onDeploy(target)}>
            <Play size={14} /> Deploy
          </Button>
          <Button size="sm" variant="secondary" onClick={onRollback} disabled={!target.previous_release_id}>
            <RotateCcw size={14} /> Rollback
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => {
              const raw = window.prompt("Rotate env keys as KEY=VALUE lines");
              if (!raw) return;
              const keys: Record<string, string> = {};
              for (const line of raw.split("\n")) {
                const [key, ...rest] = line.split("=");
                if (key?.trim() && rest.length) keys[key.trim()] = rest.join("=").trim();
              }
              if (Object.keys(keys).length) {
                onAction(`/api/v1/deployments/targets/${target.id}/rotate-secrets`, { keys });
              }
            }}
          >
            <KeyRound size={14} /> Rotate secrets
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => onAction(`/api/v1/deployments/targets/${target.id}/test`)}
          >
            <Activity size={14} /> Test
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => onAction(`/api/v1/deployments/targets/${target.id}/drift`)}
          >
            <GitBranch size={14} /> Drift
          </Button>
          <Button
            size="sm"
            variant={target.frozen ? "soft" : "secondary"}
            onClick={() =>
              onAction(`/api/v1/deployments/targets/${target.id}/freeze`, {
                frozen: !target.frozen,
                reason: target.frozen ? null : "Frozen from console",
              })
            }
          >
            <Snowflake size={14} /> {target.frozen ? "Unfreeze" : "Freeze"}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => onAction(`/api/v1/deployments/targets/${target.id}/prune`)}
          >
            <Trash2 size={14} /> Prune
          </Button>
          <Button
            size="sm"
            variant={target.pinned_release_id ? "soft" : "ghost"}
            onClick={() => onAction(`/api/v1/deployments/targets/${target.id}/pin`, { release_id: null })}
          >
            <Pin size={14} /> {target.pinned_release_id ? "Unpin" : "Pin"}
          </Button>
        </div>

        {target.drift_status === "drift" ? (
          <div className="rounded-xl border border-danger/20 bg-danger/5 p-3 text-[11.5px] text-danger">
            <div className="flex items-center gap-2 font-semibold">
              <AlertTriangle size={14} /> Target drift detected
            </div>
            <p className="mt-1 text-danger/80">
              Observed {String(target.drift_details?.observed_release || "unknown")} but the registry
              expects {target.current_release_id || "none"}.
            </p>
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-line px-2.5 py-2">
      <p className="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-muted-soft">{label}</p>
      <p className="mt-0.5 truncate font-mono text-[11px] text-ink-soft" title={value}>
        {value}
      </p>
    </div>
  );
}

function RunTimeline({ run, onCancel }: { run: DeploymentRun; onCancel: () => void }) {
  const steps = run.steps ?? [];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={run.status} />
        <Badge tone="muted">{run.trigger}</Badge>
        <Badge tone="muted">{run.actor_name || run.actor_type}</Badge>
        <Badge tone="muted">{duration(run.duration_ms)}</Badge>
        {run.canary ? <Badge tone="violet">canary</Badge> : null}
        {run.cancel_requested ? <Badge tone="amber">cancel requested</Badge> : null}
      </div>
      <p className="font-mono text-[10.5px] text-muted">{run.correlation_id}</p>
      {run.error ? <InlineError title="Deployment error" message={run.error} /> : null}
      <div className="space-y-1.5">
        {steps.map((step) => (
          <div
            key={step.id}
            className={cn(
              "flex items-start justify-between gap-3 rounded-xl border px-3 py-2",
              step.status === "FAILED"
                ? "border-danger/25 bg-danger/5"
                : step.status === "RUNNING"
                  ? "border-amber/30 bg-amber/5"
                  : "border-line bg-surface",
            )}
          >
            <div className="min-w-0">
              <p className="text-[11.5px] font-semibold text-ink">{step.label}</p>
              <p className="mt-0.5 line-clamp-2 text-[10.5px] text-muted">
                {step.error || step.output || "—"}
              </p>
            </div>
            <div className="shrink-0 text-right">
              <Badge tone={tone(step.status)}>{step.status}</Badge>
              <p className="mt-1 text-[10px] text-muted-soft">{duration(step.duration_ms)}</p>
            </div>
          </div>
        ))}
      </div>
      {run.cancellable && ["PENDING", "RUNNING", "BLOCKED"].includes(run.status) ? (
        <Button size="sm" variant="outlineDanger" onClick={onCancel}>
          <X size={14} /> Cancel before switch
        </Button>
      ) : null}
      <div className="grid grid-cols-2 gap-2 text-[11px]">
        <Info label="Health" value={run.health?.ok === false ? "failed" : run.health?.ok ? "ok" : "pending"} />
        <Info
          label="Migration"
          value={String(run.migration_plan?.safe === false ? "unsafe" : run.migration_plan?.count ?? 0)}
        />
      </div>
    </div>
  );
}

function DiffView({
  left,
  right,
  releases,
  onChange,
}: {
  left: string;
  right: string;
  releases: DeploymentRelease[];
  onChange: (value: { left: string; right: string }) => void;
}) {
  const [diff, setDiff] = useState<DeploymentDiff | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const compare = async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await apiGet<DeploymentDiff>(
        `/api/v1/deployments/releases/diff?left=${encodeURIComponent(left)}&right=${encodeURIComponent(right)}`,
      );
      setDiff(result);
    } catch (exc) {
      setError(errorMessage(exc));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-[1fr_auto_1fr_auto] md:items-end">
        <Field label="Baseline">
          <Select value={left} onChange={(event) => onChange({ left: event.target.value, right })}>
            <option value="">Select release</option>
            {releases.map((release) => (
              <option key={release.id} value={release.release_id}>
                {release.release_id}
              </option>
            ))}
          </Select>
        </Field>
        <ArrowRightLeft size={16} className="mb-3 hidden text-muted md:block" />
        <Field label="Candidate">
          <Select value={right} onChange={(event) => onChange({ left, right: event.target.value })}>
            <option value="">Select release</option>
            {releases.map((release) => (
              <option key={release.id} value={release.release_id}>
                {release.release_id}
              </option>
            ))}
          </Select>
        </Field>
        <Button loading={loading} disabled={!left || !right} onClick={compare}>
          Compare
        </Button>
      </div>
      {error ? <InlineError message={error} /> : null}
      {diff ? (
        <div className="grid gap-3 md:grid-cols-2">
          <DiffBlock title={`Files +${diff.files.added_count} / −${diff.files.removed_count} / ~${diff.files.changed_count}`} items={[
            ...diff.files.added.map((item) => `+ ${item}`),
            ...diff.files.removed.map((item) => `− ${item}`),
            ...diff.files.changed.map((item) => `~ ${item}`),
          ]} />
          <DiffBlock title={`Migrations (${diff.migrations.added.length})`} items={diff.migrations.added} />
          <DiffBlock title={`Dependencies (${diff.dependencies.added.length} added)`} items={[
            ...diff.dependencies.added.map((item) => `+ ${item}`),
            ...diff.dependencies.removed.map((item) => `− ${item}`),
          ]} />
          <DiffBlock title={`Env keys (${diff.env_keys.added.length} added)`} items={[
            ...diff.env_keys.added.map((item) => `+ ${item}`),
            ...diff.env_keys.removed.map((item) => `− ${item}`),
          ]} />
        </div>
      ) : null}
    </div>
  );
}

function DiffBlock({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="rounded-xl border border-line p-3">
      <p className="text-[11px] font-bold uppercase tracking-[0.1em] text-muted-soft">{title}</p>
      <div className="mt-2 max-h-44 space-y-0.5 overflow-y-auto font-mono text-[10.5px] text-ink-soft">
        {items.length ? items.slice(0, 200).map((item) => <p key={item}>{item}</p>) : <p className="text-muted-soft">No changes</p>}
      </div>
    </div>
  );
}

function ManifestView({ release }: { release: DeploymentRelease }) {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 text-[11.5px] md:grid-cols-4">
        <Info label="SHA-256" value={release.artifact_sha256} />
        <Info label="Bytes" value={bytes(release.artifact_bytes)} />
        <Info label="Files" value={String(release.file_count)} />
        <Info label="Runtime" value={release.runtime || "—"} />
        <Info label="Commit" value={release.commit_sha || "—"} />
        <Info label="Branch" value={release.branch || "—"} />
        <Info label="Dependency hash" value={release.dependency_fingerprint || "—"} />
        <Info label="Built" value={formatDate(release.built_at)} />
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        <DiffBlock title={`Migrations (${release.migrations.length})`} items={release.migrations.map((item) => `${item.unsafe ? "!" : "·"} ${item.id}`)} />
        <DiffBlock title={`Environment keys (${release.env_keys.length})`} items={release.env_keys} />
      </div>
      <div>
        <p className="mb-1 text-[11px] font-bold uppercase tracking-[0.1em] text-muted-soft">Release notes</p>
        <pre className="max-h-64 overflow-auto rounded-xl border border-line bg-surface-muted/50 p-3 text-[11px] leading-relaxed text-ink-soft">
          {release.release_notes || "No notes recorded."}
        </pre>
      </div>
    </div>
  );
}
