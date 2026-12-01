"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  CheckCircle2,
  GitBranch,
  Layers3,
  Loader2,
  Play,
  Server,
  SplitSquareHorizontal,
  XCircle,
  Zap,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { useConnections, usePublished, useWorkflows } from "@/lib/queries";
import { apiGet, apiPost } from "@/lib/api";
import { cn, errorMessage, relative } from "@/lib/utils";
import type { WorkflowExecution } from "@/types";

export default function ParallelWorkflowPage() {
  const client = useQueryClient();
  const workflows = useWorkflows();
  const published = usePublished();
  const connections = useConnections();
  const [workflowId, setWorkflowId] = useState("");
  const [targets, setTargets] = useState<string[]>([]);
  const [variables, setVariables] = useState<Record<string, string>>({});
  const [executionIds, setExecutionIds] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const bootQuery = useRef(false);

  useEffect(() => {
    if (bootQuery.current) return;
    bootQuery.current = true;
    const id = new URLSearchParams(window.location.search).get("workflow");
    if (id) setWorkflowId(id);
  }, []);

  useEffect(() => {
    if (!workflowId && workflows.data?.length) setWorkflowId(workflows.data[0].id);
  }, [workflowId, workflows.data]);

  const selectedWorkflow = workflows.data?.find((workflow) => workflow.id === workflowId);

  const targetsList = [
    ...(published.data ?? [])
      .filter((server) => ["AVAILABLE", "LEASED"].includes(server.status))
      .map((server) => ({
        key: `pub:${server.id}`,
        label: server.alias,
        sub: `${server.profile.username}@${server.profile.hostname}`,
        payload: { published_server_id: server.id },
        status: server.status,
        warning: server.active_lease ? `leased by ${server.active_lease.agent_name}` : undefined,
      })),
    ...(connections.data ?? [])
      .filter((connection) => connection.state === "CONNECTED" && connection.kind !== "published")
      .map((connection) => ({
        key: `conn:${connection.id}`,
        label: connection.display_name,
        sub: `${connection.username}@${connection.hostname}`,
        payload: { connection_id: connection.id },
        status: connection.state,
        warning: undefined,
      })),
  ];

  const run = useMutation({
    mutationFn: () =>
      apiPost<WorkflowExecution[]>(`/api/v1/workflows/${workflowId}/run-many`, {
        targets: targetsList.filter((target) => targets.includes(target.key)).map((target) => target.payload),
        variables,
      }),
    onSuccess: (executions) => {
      setExecutionIds(executions.map((execution) => execution.id));
      setError(null);
      client.invalidateQueries({ queryKey: ["executions"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      toast.success(`${executions.length} parallel runs started`);
    },
    onError: (err) => {
      setError(errorMessage(err));
      toast.error("Parallel run failed", { description: errorMessage(err) });
    },
  });

  const results = useQueries({
    queries: executionIds.map((id) => ({
      queryKey: ["executions", "detail", id],
      queryFn: () => apiGet<WorkflowExecution>(`/api/v1/executions/${id}`),
      refetchInterval: 2000,
    })),
  });

  const finished = results.filter((result) => result.data && ["SUCCEEDED", "FAILED", "CANCELLED"].includes(result.data.status)).length;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-violet" />
            Fan-out
          </>
        }
        title="Parallel launcher"
        description="Run one workflow across many published servers or workflow connections at once."
        meta={
          <>
            <Badge tone="violet">{targetsList.length} targets</Badge>
            {executionIds.length ? <Badge tone="mint" dot>{finished}/{executionIds.length} finished</Badge> : null}
          </>
        }
        actions={
          <>
            <Link href="/workflows">
              <Button variant="secondary"><ArrowLeft size={14} /> Workflows</Button>
            </Link>
            <Button
              onClick={() => run.mutate()}
              loading={run.isPending}
              disabled={!workflowId || targets.length === 0}
            >
              <Zap size={14} /> Start {targets.length || ""} parallel run{targets.length === 1 ? "" : "s"}
            </Button>
          </>
        }
      />

      <div className="grid gap-4 px-5 sm:px-7 xl:grid-cols-[400px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card>
            <CardHeader icon={<GitBranch size={15} />} title="Workflow" subtitle="The graph to fan out" />
            <CardBody className="pt-4">
              <Select value={workflowId} onChange={(event) => setWorkflowId(event.target.value)}>
                <option value="">Select a workflow…</option>
                {workflows.data?.map((workflow) => (
                  <option key={workflow.id} value={workflow.id}>{workflow.name}</option>
                ))}
              </Select>
              {selectedWorkflow ? (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  <Badge tone="muted">{selectedWorkflow.node_count} nodes</Badge>
                  <Badge tone="muted">{selectedWorkflow.variable_count} variables</Badge>
                  {selectedWorkflow.tags.slice(0, 3).map((tag) => <Badge key={tag} tone="teal">{tag}</Badge>)}
                </div>
              ) : null}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              icon={<Server size={15} />}
              title="Targets"
              subtitle="Select every server to run on"
              action={
                <button
                  onClick={() => setTargets(targets.length === targetsList.length ? [] : targetsList.map((target) => target.key))}
                  className="text-[10px] font-semibold text-coral hover:underline"
                >
                  {targets.length === targetsList.length ? "clear" : "select all"}
                </button>
              }
            />
            <CardBody className="pt-4">
              {!targetsList.length ? (
                <EmptyState compact icon={<Server size={18} />} title="No targets" description="Publish servers or open connections first." />
              ) : (
                <div className="max-h-[360px] space-y-1.5 overflow-y-auto pr-1">
                  {targetsList.map((target) => {
                    const selected = targets.includes(target.key);
                    return (
                      <button
                        key={target.key}
                        onClick={() =>
                          setTargets((current) =>
                            current.includes(target.key)
                              ? current.filter((key) => key !== target.key)
                              : [...current, target.key],
                          )
                        }
                        className={cn(
                          "flex w-full items-center gap-2.5 rounded-xl border p-2.5 text-left transition-colors",
                          selected ? "border-coral/30 bg-coral-50/60" : "border-line hover:bg-surface-muted",
                        )}
                      >
                        <span className={cn("flex h-4 w-4 items-center justify-center rounded border", selected ? "border-coral bg-coral text-white" : "border-line-strong")}>
                          {selected ? <CheckCircle2 size={11} /> : null}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[11px] font-semibold text-ink">{target.label}</span>
                          <span className="block truncate font-mono text-[9px] text-muted">{target.sub}</span>
                          {target.warning ? <span className="block text-[9px] text-amber">{target.warning}</span> : null}
                        </span>
                        <StatusBadge status={target.status} />
                      </button>
                    );
                  })}
                </div>
              )}
            </CardBody>
          </Card>
        </div>

        <div className="space-y-4">
          {error ? <InlineError title="Parallel launch failed" message={error} /> : null}

          <Card>
            <CardHeader
              icon={<SplitSquareHorizontal size={15} />}
              title="Live fan-out"
              subtitle="Each card is an isolated execution against its own server"
              action={executionIds.length ? <Badge tone="teal">{results.filter((result) => result.data?.status === "RUNNING").length} running</Badge> : null}
            />
            <CardBody className="pt-4">
              {!executionIds.length ? (
                <EmptyState
                  icon={<Layers3 size={22} />}
                  title="No parallel run yet"
                  description="Pick a workflow and at least two targets, then start the fan-out. Each target gets its own execution record, logs, and terminal mirror."
                />
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  {results.map((result, index) => {
                    const execution = result.data;
                    const completed = execution?.logs.filter((log) => ["success", "failed", "skipped"].includes(log.status)).length ?? 0;
                    const total = execution?.logs.length || 1;
                    return (
                      <div key={executionIds[index]} className="rounded-2xl border border-line bg-surface p-4">
                        <div className="flex items-center gap-2">
                          <span className={cn("flex h-8 w-8 items-center justify-center rounded-lg", execution?.status === "SUCCEEDED" ? "bg-mint/10 text-mint" : execution?.status === "FAILED" ? "bg-danger/10 text-danger" : "bg-amber/10 text-amber")}>
                            {execution?.status === "RUNNING" || !execution ? <Loader2 size={14} className="animate-spin" /> : execution.status === "SUCCEEDED" ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                          </span>
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[11.5px] font-bold text-ink">{execution?.target_label ?? targetsList.find((target) => target.key === targets[index])?.label ?? "Target"}</p>
                            <p className="text-[9px] text-muted">{execution ? relative(execution.started_at) : "starting"}</p>
                          </div>
                          <StatusBadge status={execution?.status ?? "PENDING"} />
                        </div>
                        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-[#F1EEE7]">
                          <div className={cn("h-full rounded-full", execution?.status === "FAILED" ? "bg-danger" : execution?.status === "SUCCEEDED" ? "bg-mint" : "bg-coral")} style={{ width: `${Math.round((completed / total) * 100)}%` }} />
                        </div>
                        {execution ? (
                          <div className="mt-3 flex items-center gap-2">
                            <Link href={`/workflows/run?id=${workflowId}&execution=${execution.id}`} className="flex-1">
                              <Button size="sm" variant="secondary" className="w-full">Inspect</Button>
                            </Link>
                            <span className="font-mono text-[9px] text-muted-soft">{execution.id.slice(0, 6)}</span>
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              )}
            </CardBody>
          </Card>

          <Card className="border-violet/15 bg-violet/5 p-4">
            <div className="flex items-start gap-3">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-violet/10 text-violet">
                <Zap size={15} />
              </div>
              <div>
                <p className="text-[12px] font-semibold text-ink">Bounded fan-out</p>
                <p className="mt-1 max-w-3xl text-[11.5px] leading-relaxed text-muted">
                  The backend caps parallel targets with the <span className="font-mono">max_parallel_workflows</span> setting.
                  Each execution has its own logs and can be cancelled independently from the run page.
                </p>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
