"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  BarChart3,
  Boxes,
  Database,
  Gauge,
  Layers,
  Play,
  Plus,
  RefreshCw,
  ServerCog,
  Trash2,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { ListSkeleton } from "@/components/ui/skeleton";
import { useScaleJobs, useScaleOverview } from "@/lib/queries";
import { apiGet, apiPost } from "@/lib/api";
import { errorMessage, relative } from "@/lib/utils";

const TABS = [
  { value: "overview", label: "Overview" },
  { value: "jobs", label: "Jobs" },
  { value: "load", label: "Load test" },
  { value: "partitions", label: "Partitions" },
];

export default function ScalePage() {
  const [tab, setTab] = useState("overview");
  const [job, setJob] = useState({ kind: "callback", priority: 50 });
  const [test, setTest] = useState({ concurrency: 20, iterations: 100 });
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [partitions, setPartitions] = useState<Record<string, unknown> | null>(null);
  const overview = useScaleOverview();
  const jobs = useScaleJobs();
  const client = useQueryClient();

  const action = useMutation({
    mutationFn: async ({ path, body }: { path: string; body?: unknown }) => apiPost(path, body),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["scale"] });
      toast.success("Scale action completed");
    },
    onError: (error) => toast.error("Scale action failed", { description: errorMessage(error) }),
  });

  const data = overview.data;
  const cache = (data?.cache ?? {}) as Record<string, unknown>;
  const admission = (data?.admission ?? {}) as Record<string, unknown>;
  const events = (data?.events ?? {}) as Record<string, unknown>;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Throughput"
        title="Scale"
        description="Background workers, durable jobs, cache, admission, output spill, event bus health, partitions, and a repeatable load harness."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => client.invalidateQueries({ queryKey: ["scale"] })}><RefreshCw size={14} /> Refresh</Button>
            <Button size="sm" onClick={() => action.mutate({ path: "/api/v1/scale/partitions/rollup", body: {} })}><BarChart3 size={14} /> Roll up</Button>
          </div>
        }
        meta={
          <>
            <Badge tone="mint">{data?.workers ?? 0} workers</Badge>
            <Badge tone="teal">{data?.queue_backend ?? "database"} queue</Badge>
            <Badge tone="muted">{String(data?.worker_id ?? "starting")}</Badge>
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard icon={ServerCog} label="Workers" value={data?.workers ?? 0} sub={String(data?.worker_id ?? "—")} tone="teal" />
          <KpiCard icon={Layers} label="Pending jobs" value={Number(data?.jobs?.PENDING ?? 0)} sub={`${Number(data?.jobs?.RUNNING ?? 0)} running`} tone="amber" />
          <KpiCard icon={Boxes} label="Cache hit rate" value={`${cache.hit_rate ?? 0}%`} sub={`${cache.entries ?? 0} entries`} tone="mint" />
          <KpiCard icon={Activity} label="Event drops" value={Number(events.dropped ?? 0)} sub={`${events.subscribers ?? 0} subscribers`} tone="coral" />
        </div>

        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {tab === "overview" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Gauge size={16} />} title="Admission and backpressure" subtitle="Per-agent concurrency is bounded by the budget manager." />
              <CardBody className="grid gap-2 pt-4 text-[11.5px] sm:grid-cols-2">
                <Info label="Accepted" value={String(admission.accepted ?? 0)} />
                <Info label="Rejected" value={String(admission.rejected ?? 0)} />
                <Info label="Max queue" value={String(admission.max_queue ?? 0)} />
                <Info label="Wait seconds" value={String(admission.wait_sec ?? 0)} />
                <Info label="Peak queue" value={String(admission.peak_queue ?? 0)} />
                <Info label="Connections" value={String((data?.connections as Record<string, unknown>)?.total ?? 0)} />
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Boxes size={16} />} title="Runtime" subtitle="Workers, event bus, gateway, and cache." />
              <CardBody className="space-y-2 pt-4 text-[11.5px] text-muted">
                <p><span className="font-semibold text-ink">Gateway:</span> {String((data?.gateway as Record<string, unknown>)?.instance ?? "—")} · stateless</p>
                <p><span className="font-semibold text-ink">Events:</span> {String(events.delivered ?? 0)} delivered · {String(events.dropped ?? 0)} dropped · batch {String(events.batch_ms ?? 0)}ms</p>
                <p><span className="font-semibold text-ink">Fairness:</span> {String((data?.fairness as Record<string, unknown>)?.policy ?? "—")}</p>
                <p><span className="font-semibold text-ink">Cache:</span> {String(cache.hits ?? 0)} hits · {String(cache.misses ?? 0)} misses · {String(cache.evictions ?? 0)} evictions</p>
                <div className="flex gap-2 pt-1">
                  <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/scale/cache/clear" })}><Trash2 size={13} /> Clear cache</Button>
                </div>
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "jobs" ? (
          <div className="grid gap-4 xl:grid-cols-[320px_1fr]">
            <Card>
              <CardHeader icon={<Plus size={16} />} title="Enqueue job" subtitle="Durable work survives an API restart." />
              <CardBody className="space-y-2 pt-4">
                <Field label="Kind">
                  <Select value={job.kind} onChange={(event) => setJob({ ...job, kind: event.target.value })}>
                    <option value="callback">callback</option>
                    <option value="backup">backup</option>
                    <option value="deployment">deployment</option>
                    <option value="workflow_run">workflow run</option>
                  </Select>
                </Field>
                <Field label="Priority"><Input type="number" value={job.priority} onChange={(event) => setJob({ ...job, priority: Number(event.target.value) })} /></Field>
                <Button size="sm" onClick={() => action.mutate({ path: "/api/v1/scale/jobs", body: { kind: job.kind, payload: {}, priority: job.priority } })}><Play size={14} /> Enqueue</Button>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Database size={16} />} title="Jobs" subtitle="Claimed by the worker pool in priority order." />
              <CardBody className="space-y-2 pt-4">
                {jobs.isLoading ? <ListSkeleton rows={6} /> : null}
                {(jobs.data ?? []).map((item) => (
                  <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3 py-2">
                    <div>
                      <p className="text-[11.5px] font-semibold text-ink">{item.kind}</p>
                      <p className="text-[9.5px] text-muted">{item.id.slice(0, 8)} · attempts {item.attempts}/{item.max_attempts} · {item.worker || "unclaimed"}</p>
                      {item.error ? <p className="text-[9.5px] text-danger">{item.error}</p> : null}
                    </div>
                    <div className="text-right">
                      <Badge tone={item.status === "SUCCEEDED" ? "mint" : item.status === "FAILED" ? "danger" : item.status === "RUNNING" ? "teal" : "amber"}>{item.status}</Badge>
                      <p className="mt-0.5 text-[9.5px] text-muted">{item.created_at ? relative(item.created_at) : ""}</p>
                    </div>
                  </div>
                ))}
                {!jobs.data?.length && !jobs.isLoading ? <EmptyState compact icon={<Database size={16} />} title="No jobs yet" /> : null}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "load" ? (
          <Card>
            <CardHeader icon={<Activity size={16} />} title="100-agent load harness" subtitle="Repeatable concurrency check against the loopback health endpoint or an injected task." />
            <CardBody className="space-y-3 pt-4">
              <div className="grid gap-2 sm:grid-cols-3">
                <Field label="Concurrency"><Input type="number" value={test.concurrency} onChange={(event) => setTest({ ...test, concurrency: Number(event.target.value) })} /></Field>
                <Field label="Iterations"><Input type="number" value={test.iterations} onChange={(event) => setTest({ ...test, iterations: Number(event.target.value) })} /></Field>
                <div className="flex items-end"><Button size="sm" onClick={() => action.mutate({ path: "/api/v1/scale/load-test", body: test })}><Play size={14} /> Run</Button></div>
              </div>
              <Button
                size="sm"
                variant="secondary"
                onClick={() =>
                  apiPost<Record<string, unknown>>("/api/v1/scale/load-test", test)
                    .then((response) => {
                      setResult(response);
                      toast.success("Load test complete");
                    })
                    .catch((error) => toast.error("Load test failed", { description: errorMessage(error) }))
                }
              >
                <Activity size={14} /> Run and show
              </Button>
              {result ? (
                <div className="grid gap-2 pt-2 text-[11.5px] sm:grid-cols-3">
                  <Info label="Throughput" value={`${String(result.throughput_per_sec)}/s`} />
                  <Info label="p50" value={`${String(result.p50_ms)} ms`} />
                  <Info label="p95" value={`${String(result.p95_ms)} ms`} />
                  <Info label="Max" value={`${String(result.max_ms)} ms`} />
                  <Info label="Errors" value={String(result.errors)} />
                  <Info label="Elapsed" value={`${String(result.elapsed_sec)} s`} />
                </div>
              ) : null}
            </CardBody>
          </Card>
        ) : null}

        {tab === "partitions" ? (
          <Card>
            <CardHeader icon={<BarChart3 size={16} />} title="Partitioned reporting" subtitle="Monthly rollups keep hot queries fast at millions of rows." action={<Button size="sm" variant="secondary" onClick={() => apiGet<Record<string, unknown>>("/api/v1/scale/partitions").then(setPartitions)}><RefreshCw size={13} /> Load</Button>} />
            <CardBody className="space-y-2 pt-4">
              {partitions ? (
                <pre className="max-h-[420px] overflow-auto rounded-xl border border-line bg-ink p-3 font-mono text-[10px] text-white">{JSON.stringify(partitions, null, 2)}</pre>
              ) : (
                <p className="text-[11px] text-muted">Load partition rollups or run a rollup from the header.</p>
              )}
            </CardBody>
          </Card>
        ) : null}
      </div>
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface-muted/30 px-3 py-2">
      <p className="text-[9px] font-bold uppercase tracking-[0.13em] text-muted-soft">{label}</p>
      <p className="mt-0.5 text-[12px] font-bold text-ink">{value}</p>
    </div>
  );
}
