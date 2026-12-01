"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  CircleCheck,
  CircleSlash,
  CloudOff,
  HeartPulse,
  History,
  ListChecks,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  ShieldAlert,
  Siren,
  Zap,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { Tabs } from "@/components/ui/controls";
import { ListSkeleton } from "@/components/ui/skeleton";
import { useReliabilityRunbooks, useReliabilityStatus } from "@/lib/queries";
import { apiDelete, apiPost } from "@/lib/api";
import { errorMessage, relative } from "@/lib/utils";

const TABS = [
  { value: "status", label: "Status" },
  { value: "breakers", label: "Circuit breakers" },
  { value: "runbooks", label: "Runbooks" },
  { value: "chaos", label: "Chaos" },
  { value: "drills", label: "Drills" },
];

const CHAOS_IDS = ["backend-restart", "ssh-timeout", "event-drop", "backup-corruption"];

export default function ReliabilityPage() {
  const [tab, setTab] = useState("status");
  const [runbookResult, setRunbookResult] = useState<Record<string, unknown> | null>(null);
  const [chaosResult, setChaosResult] = useState<Record<string, unknown> | null>(null);
  const status = useReliabilityStatus();
  const runbooks = useReliabilityRunbooks();
  const client = useQueryClient();

  const action = useMutation({
    mutationFn: async ({ path, body, method }: { path: string; body?: unknown; method?: string }) =>
      method === "DELETE" ? apiDelete(path) : apiPost(path, body),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["reliability"] });
      toast.success("Reliability action completed");
    },
    onError: (error) => toast.error("Reliability action failed", { description: errorMessage(error) }),
  });

  const data = status.data;
  const checks = data?.dependencies?.checks ?? [];
  const breakers = data?.breakers ?? [];
  const openBreakers = breakers.filter((item) => item.state === "OPEN");
  const budgets = (data?.error_budgets ?? {}) as Record<string, unknown>;
  const alerts = (budgets.alerts ?? []) as Array<Record<string, unknown>>;
  const drills = (data?.restore_drills ?? {}) as Record<string, unknown>;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Reliability"
        title="Operations"
        description="Supervision, startup reconciliation, per-host circuit breakers, dependency checks, chaos drills, restore verification, and error-budget alerts."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => client.invalidateQueries({ queryKey: ["reliability"] })}><RefreshCw size={14} /> Refresh</Button>
            <Button size="sm" onClick={() => action.mutate({ path: "/api/v1/reliability/reconcile" })}><RotateCcw size={14} /> Reconcile</Button>
          </div>
        }
        meta={
          <>
            <Badge tone={data?.status === "ok" ? "mint" : "danger"}>
              {data?.status === "ok" ? "healthy" : "degraded"}
            </Badge>
            <Badge tone="teal">{breakers.length} breakers</Badge>
            <Badge tone="muted">{String(data?.sample?.at ? relative(String(data.sample.at)) : "starting")}</Badge>
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard icon={HeartPulse} label="Dependencies" value={`${checks.filter((item) => item.ok).length}/${checks.length}`} sub={data ? (data.dependencies.ok ? "all healthy" : "attention needed") : "checking"} tone="mint" />
          <KpiCard icon={Zap} label="Open breakers" value={openBreakers.length} sub={`${breakers.length} tracked hosts`} tone={openBreakers.length ? "coral" : "teal"} />
          <KpiCard icon={AlertTriangle} label="Budget alerts" value={alerts.length} sub={`threshold ${String(budgets.threshold_percent ?? 20)}%`} tone={alerts.length ? "amber" : "mint"} />
          <KpiCard icon={History} label="History samples" value={data?.history?.length ?? 0} sub={`${data?.sample?.active_leases ?? 0} active leases`} tone="coral" />
        </div>

        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {tab === "status" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<ListChecks size={16} />} title="Dependency checks" subtitle="Run at startup and on demand." action={<Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/reliability/synthetic" })}><Activity size={13} /> Sample</Button>} />
              <CardBody className="space-y-2 pt-4">
                {status.isLoading ? <ListSkeleton rows={4} /> : null}
                {checks.map((check) => (
                  <div key={check.name} className="flex items-center justify-between gap-2 rounded-xl border border-line px-3 py-2">
                    <div>
                      <p className="text-[11.5px] font-semibold text-ink">{check.name}</p>
                      <p className="text-[9.5px] text-muted">{check.detail}</p>
                    </div>
                    {check.ok ? <CircleCheck size={15} className="text-mint" /> : <CircleSlash size={15} className="text-danger" />}
                  </div>
                ))}
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<ShieldCheck size={16} />} title="Supervision" subtitle="Desktop restarts the sidecar with backoff; headless uses a process supervisor." />
              <CardBody className="space-y-2 pt-4 text-[11.5px] text-muted">
                <p><span className="font-semibold text-ink">Restart policy:</span> {JSON.stringify((data?.supervisor ?? {}).restart_policy ?? {})}</p>
                <p><span className="font-semibold text-ink">Interrupted workflows:</span> {data?.sample?.interrupted_workflows ?? 0}</p>
                <p><span className="font-semibold text-ink">Degradations:</span> {(data?.degradations ?? []).length ? JSON.stringify(data?.degradations) : "none"}</p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/reliability/resume-interrupted", body: {} })}><RotateCcw size={13} /> Resume interrupted</Button>
                  <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/reliability/breakers/reset", body: {} })}><CircleCheck size={13} /> Reset breakers</Button>
                </div>
              </CardBody>
            </Card>
            <Card className="xl:col-span-2">
              <CardHeader icon={<History size={16} />} title="Health history" subtitle="Bounded in-memory samples from the synthetic monitor." />
              <CardBody className="pt-4">
                {data?.history?.length ? (
                  <div className="space-y-1.5">
                    {[...data.history].reverse().slice(0, 12).map((sample, index) => (
                      <div key={`${sample.at}-${index}`} className="flex items-center justify-between gap-2 rounded-lg border border-line px-3 py-1.5 text-[10.5px]">
                        <span className="text-muted">{relative(sample.at)}</span>
                        <span className="text-muted">{sample.dependencies.filter((item) => item.ok).length}/{sample.dependencies.length} checks</span>
                        <Badge tone={sample.status === "ok" ? "mint" : "danger"}>{sample.status}</Badge>
                      </div>
                    ))}
                  </div>
                ) : (
                  <EmptyState compact icon={<History size={16} />} title="No samples yet" />
                )}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "breakers" ? (
          <Card>
            <CardHeader icon={<ShieldAlert size={16} />} title="Per-host circuit breakers" subtitle="Repeated failures open a host circuit so one server cannot stall the fleet." action={<Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/reliability/breakers/reset", body: {} })}><CircleCheck size={13} /> Reset all</Button>} />
            <CardBody className="space-y-2 pt-4">
              {breakers.length ? breakers.map((breaker) => (
                <div key={breaker.key} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3 py-2">
                  <div>
                    <p className="text-[11.5px] font-semibold text-ink">{breaker.key}</p>
                    <p className="text-[9.5px] text-muted">{breaker.failures} failures · {breaker.successes} successes · cooldown {breaker.cooldown_sec}s{breaker.last_error ? ` · ${breaker.last_error}` : ""}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={breaker.state === "OPEN" ? "danger" : breaker.state === "HALF_OPEN" ? "amber" : "mint"}>{breaker.state}</Badge>
                    <Button size="sm" variant="ghost" onClick={() => action.mutate({ path: "/api/v1/reliability/breakers/reset", body: { key: breaker.key } })}><RotateCcw size={13} /></Button>
                  </div>
                </div>
              )) : <EmptyState compact icon={<ShieldCheck size={16} />} title="No circuit breakers recorded" />}
            </CardBody>
          </Card>
        ) : null}

        {tab === "runbooks" ? (
          <div className="grid gap-4 xl:grid-cols-[1fr_360px]">
            <Card>
              <CardHeader icon={<BookOpen size={16} />} title="Failure runbooks" subtitle="Known signatures with safe automated diagnostics and next steps." />
              <CardBody className="space-y-2 pt-4">
                {runbooks.isLoading ? <ListSkeleton rows={5} /> : null}
                {(runbooks.data ?? []).map((runbook) => (
                  <div key={runbook.signature} className="rounded-xl border border-line px-3 py-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-[11.5px] font-semibold text-ink">{runbook.signature}</p>
                      <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: `/api/v1/reliability/runbooks/${runbook.signature}`, body: {} }, { onSuccess: (result) => setRunbookResult(result as Record<string, unknown>) })}>Run</Button>
                    </div>
                    <p className="mt-1 text-[10.5px] text-muted">{runbook.action}</p>
                    <p className="mt-0.5 text-[9.5px] text-muted-soft">Automated: {runbook.automated}</p>
                  </div>
                ))}
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<ListChecks size={16} />} title="Runbook result" subtitle="Diagnostic steps and findings." />
              <CardBody className="pt-4">
                {runbookResult ? (
                  <pre className="max-h-[420px] overflow-auto rounded-xl border border-line bg-ink p-3 font-mono text-[10px] text-white">{JSON.stringify(runbookResult, null, 2)}</pre>
                ) : (
                  <p className="text-[11px] text-muted">Run a runbook to see its automated diagnostics.</p>
                )}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "chaos" ? (
          <div className="grid gap-4 xl:grid-cols-[1fr_360px]">
            <Card>
              <CardHeader icon={<Siren size={16} />} title="Chaos harness" subtitle="Inject a fault and verify the failure path recovers predictably." />
              <CardBody className="grid gap-2 pt-4 sm:grid-cols-2">
                {CHAOS_IDS.map((id) => (
                  <Button key={id} variant="secondary" size="sm" onClick={() => action.mutate({ path: `/api/v1/reliability/chaos/${id}` }, { onSuccess: (result) => setChaosResult(result as Record<string, unknown>) })}>
                    <Zap size={13} /> {id}
                  </Button>
                ))}
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<ListChecks size={16} />} title="Chaos result" subtitle="Injection outcome and evidence." />
              <CardBody className="pt-4">
                {chaosResult ? (
                  <pre className="max-h-[420px] overflow-auto rounded-xl border border-line bg-ink p-3 font-mono text-[10px] text-white">{JSON.stringify(chaosResult, null, 2)}</pre>
                ) : (
                  <p className="text-[11px] text-muted">Run a scenario to inspect its result.</p>
                )}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "drills" ? (
          <Card>
            <CardHeader icon={<CloudOff size={16} />} title="Restore drills" subtitle="Scheduled verification restores a backup copy and checks integrity." action={<Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/reliability/restore-drill", body: {} })}><RotateCcw size={13} /> Run drill</Button>} />
            <CardBody className="space-y-2 pt-4 text-[11.5px] text-muted">
              <p><span className="font-semibold text-ink">Schedule:</span> every {String(drills.interval_hours ?? 168)}h · next {String(drills.next_run_at ?? "—")}</p>
              <p><span className="font-semibold text-ink">Last drill:</span> {data?.last_restore_drill ? JSON.stringify(data.last_restore_drill) : "none yet"}</p>
              <div className="flex flex-wrap gap-2 pt-1">
                <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/reliability/restore-drill/copy", method: "DELETE" })}>Delete drill copy</Button>
                <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/reliability/error-budgets" })}><AlertTriangle size={13} /> Check budgets</Button>
              </div>
              {alerts.length ? (
                <div className="space-y-1.5 pt-2">
                  {alerts.map((alert, index) => (
                    <div key={`${String(alert.slo)}-${index}`} className="rounded-lg border border-danger/30 bg-danger/5 px-3 py-2">
                      <p className="text-[11px] font-semibold text-danger">{String(alert.slo)}</p>
                      <p className="text-[10px] text-muted">{String(alert.message)} Remaining: {String(alert.remaining_percent)}%</p>
                    </div>
                  ))}
                </div>
              ) : null}
            </CardBody>
          </Card>
        ) : null}
      </div>
    </div>
  );
}
