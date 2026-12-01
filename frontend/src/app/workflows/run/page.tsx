"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock3,
  GitBranch,
  History,
  Loader2,
  Play,
  RadioTower,
  RotateCcw,
  Server,
  Square,
  Pause,
  StepForward,
  TerminalSquare,
  Timer,
  XCircle,
  Zap,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/controls";
import { TerminalSkeleton, ListSkeleton, RunPageSkeleton } from "@/components/ui/skeleton";
import {
  useConnections,
  useExecution,
  useExecutions,
  usePublished,
  useWorkflow,
} from "@/lib/queries";
import { apiPost } from "@/lib/api";
import { cn, errorMessage, formatDate, relative } from "@/lib/utils";
import type { WFNodeLog, WorkflowExecution } from "@/types";

export default function WorkflowRunPage() {
  const router = useRouter();
  const client = useQueryClient();
  const [workflowId, setWorkflowId] = useState<string | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [targetKey, setTargetKey] = useState<string | null>(null);
  const [parallel, setParallel] = useState(false);
  const [extraTargets, setExtraTargets] = useState<string[]>([]);
  const [variables, setVariables] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const bootQuery = useRef(false);

  const workflow = useWorkflow(workflowId ?? undefined);
  const published = usePublished();
  const connections = useConnections();
  const executions = useExecutions(workflowId ?? undefined);
  const execution = useExecution(activeId ?? undefined);

  useEffect(() => {
    if (bootQuery.current) return;
    bootQuery.current = true;
    const params = new URLSearchParams(window.location.search);
    setWorkflowId(params.get("id"));
    setActiveId(params.get("execution"));
    if (params.get("parallel") === "1") setParallel(true);
  }, []);

  useEffect(() => {
    if (!workflow.data) return;
    const defaults: Record<string, string> = {};
    for (const variable of workflow.data.variables) {
      defaults[variable.key] = variable.default ?? "";
    }
    setVariables(defaults);
  }, [workflow.data]);

  const targets = useMemo(() => {
    const items: {
      key: string;
      label: string;
      sub: string;
      kind: "published" | "connection";
      status: string;
      warning?: string;
      payload: Record<string, string>;
      connectionId: string;
    }[] = [];
    for (const server of published.data ?? []) {
      if (["AVAILABLE", "LEASED"].includes(server.status)) {
        items.push({
          key: `pub:${server.id}`,
          label: server.alias,
          sub: `${server.profile.username}@${server.profile.hostname}`,
          kind: "published",
          status: server.status,
          warning: server.active_lease ? `Leased by ${server.active_lease.agent_name ?? "an agent"}` : undefined,
          payload: { published_server_id: server.id },
          connectionId: server.connection_id,
        });
      }
    }
    for (const connection of connections.data ?? []) {
      if (connection.state === "CONNECTED" && connection.kind !== "published") {
        items.push({
          key: `conn:${connection.id}`,
          label: connection.display_name,
          sub: `${connection.username}@${connection.hostname}`,
          kind: "connection",
          status: connection.state,
          payload: { connection_id: connection.id },
          connectionId: connection.id,
        });
      }
    }
    return items;
  }, [published.data, connections.data]);

  useEffect(() => {
    if (!targetKey && targets.length) setTargetKey(targets[0].key);
  }, [targets, targetKey]);

  const selectedTargets = parallel
    ? targets.filter((target) => extraTargets.includes(target.key) || target.key === targetKey)
    : targets.filter((target) => target.key === targetKey);

  const run = useMutation({
    mutationFn: async () => {
      if (!workflowId) throw new Error("No workflow");
      if (!selectedTargets.length) throw new Error("Select at least one target");
      const targetPayload = selectedTargets.map((target) => target.payload);
      if (parallel) {
        return apiPost<WorkflowExecution[]>(`/api/v1/workflows/${workflowId}/run-many`, {
          targets: targetPayload,
          variables,
        });
      }
      return apiPost<WorkflowExecution>(`/api/v1/workflows/${workflowId}/run`, {
        ...targetPayload[0],
        variables,
      });
    },
    onSuccess: (result) => {
      const first = Array.isArray(result) ? result[0] : result;
      setActiveId(first.id);
      setError(null);
      client.invalidateQueries({ queryKey: ["executions"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      toast.success(Array.isArray(result) ? `${result.length} runs started` : "Workflow started", {
        description: Array.isArray(result) ? "Parallel executions are now running." : first.target_label ?? undefined,
      });
      const url = new URL(window.location.href);
      url.searchParams.set("execution", first.id);
      window.history.replaceState({}, "", url.toString());
    },
    onError: (err) => {
      setError(errorMessage(err));
      toast.error("Could not start workflow", { description: errorMessage(err) });
    },
  });

  const cancel = useMutation({
    mutationFn: (id: string) => apiPost(`/api/v1/executions/${id}/cancel`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["executions"] });
      toast.success("Cancellation requested");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const pause = useMutation({
    mutationFn: (id: string) => apiPost(`/api/v1/executions/${id}/pause`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["executions"] });
      toast.success("Execution paused");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const resume = useMutation({
    mutationFn: (id: string) => apiPost(`/api/v1/executions/${id}/resume`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["executions"] });
      toast.success("Execution resumed");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const step = useMutation({
    mutationFn: (id: string) => apiPost(`/api/v1/executions/${id}/step`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["executions"] });
      toast.success("Stepping one node");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const current = execution.data;
  const logs = current?.logs ?? [];
  const completed = logs.filter((log) => ["success", "failed", "skipped"].includes(log.status)).length;
  const total = logs.length || Math.max(0, (workflow.data?.nodes.length ?? 1) - 1);
  const progress = current?.status === "SUCCEEDED" ? 100 : total ? Math.round((completed / total) * 100) : 0;
  const running = current?.status === "RUNNING" || current?.status === "PENDING" || current?.status === "WAITING_APPROVAL" || current?.status === "PAUSED";

  if (workflowId && workflow.isLoading) {
    return <RunPageSkeleton />;
  }

  if (!workflowId) {
    return (
      <div className="p-8">
        <EmptyState
          icon={<GitBranch size={22} />}
          title="Choose a workflow to run"
          description="Open a workflow from the gallery, then press Run."
          action={<Link href="/workflows"><Button>Browse workflows</Button></Link>}
        />
      </div>
    );
  }

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-violet" />
            Execution
          </>
        }
        title={workflow.data?.name ?? "Run workflow"}
        description={workflow.data?.description || "Choose a target, fill variables, and watch each node execute."}
        meta={
          <>
            <Badge tone="violet">{workflow.data?.nodes.length ?? 0} nodes</Badge>
            <Badge tone="teal">{targets.length} targets ready</Badge>
            {current ? <StatusBadge status={current.status} /> : <Badge tone="muted">not started</Badge>}
          </>
        }
        actions={
          <>
            <Link href={`/workflows/builder?id=${workflowId}`}>
              <Button variant="secondary"><GitBranch size={14} /> Builder</Button>
            </Link>
            <Link href={`/workflows/parallel?workflow=${workflowId}`}>
              <Button variant="secondary"><Zap size={14} /> Parallel</Button>
            </Link>
            {running ? (
              <>
                {current?.status === "PAUSED" ? (
                  <Button variant="secondary" onClick={() => resume.mutate(current.id)} loading={resume.isPending}>
                    <Play size={13} /> Resume
                  </Button>
                ) : (
                  <Button variant="secondary" onClick={() => current && pause.mutate(current.id)} loading={pause.isPending}>
                    <Pause size={13} /> Pause
                  </Button>
                )}
                <Button variant="secondary" onClick={() => current && step.mutate(current.id)} loading={step.isPending}>
                  <StepForward size={13} /> Step
                </Button>
                <Button variant="danger" onClick={() => current && cancel.mutate(current.id)} loading={cancel.isPending}>
                  <Square size={13} /> Cancel run
                </Button>
              </>
            ) : (
              <Button onClick={() => run.mutate()} loading={run.isPending} disabled={!selectedTargets.length || !targets.length}>
                <Play size={14} /> {parallel ? `Run ${selectedTargets.length || ""} targets` : "Run workflow"}
              </Button>
            )}
          </>
        }
      />

      <div className="grid gap-4 px-5 sm:px-7 xl:grid-cols-[360px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card>
            <CardHeader icon={<RadioTower size={15} />} title="Target" subtitle="Where this run executes" />
            <CardBody className="space-y-3 pt-4">
              <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted/60 px-3 py-2">
                <div>
                  <p className="text-[10.5px] font-semibold text-ink">Parallel targets</p>
                  <p className="text-[9px] text-muted">Run the same graph on many servers</p>
                </div>
                <Switch checked={parallel} onCheckedChange={setParallel} />
              </div>
              {!targets.length ? (
                <EmptyState compact icon={<Server size={18} />} title="No target available" description="Publish a server or open a workflow connection first." />
              ) : (
                <div className="max-h-[260px] space-y-1.5 overflow-y-auto pr-1">
                  {targets.map((target) => {
                    const selected = parallel
                      ? extraTargets.includes(target.key) || target.key === targetKey
                      : target.key === targetKey;
                    return (
                      <button
                        key={target.key}
                        onClick={() => {
                          if (parallel) {
                            if (target.key === targetKey) return;
                            setExtraTargets((current) =>
                              current.includes(target.key)
                                ? current.filter((key) => key !== target.key)
                                : [...current, target.key],
                            );
                          } else {
                            setTargetKey(target.key);
                          }
                        }}
                        className={cn(
                          "flex w-full items-start gap-2.5 rounded-xl border p-2.5 text-left transition-colors",
                          selected ? "border-coral/30 bg-coral-50/60" : "border-line bg-surface hover:bg-surface-muted",
                        )}
                      >
                        <span className={cn("mt-0.5 flex h-4 w-4 items-center justify-center rounded border", selected ? "border-coral bg-coral text-white" : "border-line-strong bg-surface")}>
                          {selected ? <CheckCircle2 size={11} /> : null}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-1.5">
                            <span className="truncate text-[11px] font-semibold text-ink">{target.label}</span>
                            <Badge tone={target.kind === "published" ? "coral" : "teal"}>{target.kind}</Badge>
                          </span>
                          <span className="block truncate font-mono text-[9px] text-muted">{target.sub}</span>
                          {target.warning ? (
                            <span className="mt-0.5 flex items-center gap-1 text-[9px] text-amber">
                              <AlertTriangle size={9} /> {target.warning}
                            </span>
                          ) : null}
                        </span>
                        <StatusBadge status={target.status} />
                      </button>
                    );
                  })}
                </div>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Timer size={15} />} title="Variables" subtitle="Values are interpolated as {{key}}" />
            <CardBody className="space-y-3 pt-4">
              {workflow.data?.variables.length ? (
                workflow.data.variables.map((variable) => (
                  <Field key={variable.key} label={variable.label || variable.key} required={variable.required}>
                    <Input
                      value={variables[variable.key] ?? ""}
                      onChange={(event) => setVariables((current) => ({ ...current, [variable.key]: event.target.value }))}
                      placeholder={variable.default || variable.description || ""}
                      className="text-[11px]"
                    />
                  </Field>
                ))
              ) : (
                <p className="text-[11px] text-muted">This workflow has no variables.</p>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              icon={<History size={15} />}
              title="Recent runs"
              subtitle="Latest executions for this workflow"
              action={<Badge tone="muted">{executions.data?.length ?? 0}</Badge>}
            />
            <CardBody className="pt-3">
              {executions.isLoading ? (
                <ListSkeleton rows={4} />
              ) : !executions.data?.length ? (
                <p className="py-4 text-center text-[11px] text-muted">No runs yet.</p>
              ) : (
                <div className="space-y-1.5">
                  {executions.data.slice(0, 8).map((item) => (
                    <button
                      key={item.id}
                      onClick={() => {
                        setActiveId(item.id);
                        const url = new URL(window.location.href);
                        url.searchParams.set("execution", item.id);
                        window.history.replaceState({}, "", url.toString());
                      }}
                      className={cn(
                        "flex w-full items-center gap-2 rounded-xl border p-2.5 text-left transition-colors",
                        activeId === item.id ? "border-coral/30 bg-coral-50/50" : "border-line hover:bg-surface-muted",
                      )}
                    >
                      <StatusBadge status={item.status} />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[10.5px] font-semibold text-ink">{item.target_label ?? item.id.slice(0, 8)}</span>
                        <span className="block text-[9px] text-muted">{relative(item.started_at)}</span>
                      </span>
                      <span className="text-[9px] font-mono text-muted-soft">{item.id.slice(0, 6)}</span>
                    </button>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>
        </div>

        <div className="space-y-4">
          {error ? <InlineError title="Run failed to start" message={error} /> : null}

          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-center gap-3 border-b border-line p-5">
              <div className="flex items-center gap-2">
                <span className={cn("flex h-9 w-9 items-center justify-center rounded-xl", running ? "bg-amber/10 text-[#9A6411]" : current?.status === "SUCCEEDED" ? "bg-mint/10 text-[#177A46]" : current?.status === "FAILED" ? "bg-danger/10 text-danger" : "bg-surface-muted text-muted")}>
                  {running ? <Loader2 size={16} className="animate-spin" /> : current?.status === "SUCCEEDED" ? <CheckCircle2 size={16} /> : current?.status === "FAILED" ? <XCircle size={16} /> : <Clock3 size={16} />}
                </span>
                <div>
                  <p className="text-[13px] font-bold text-ink">
                    {current ? `${current.status.toLowerCase()} execution` : "Ready to run"}
                  </p>
                  <p className="text-[10px] text-muted">
                    {current ? `${current.target_label ?? "target"} · ${relative(current.started_at)}` : "Select a target and press Run"}
                  </p>
                </div>
              </div>
              <div className="ml-auto flex items-center gap-3">
                <span className="text-[10.5px] text-muted">{completed}/{total} nodes</span>
                <div className="h-2 w-32 overflow-hidden rounded-full bg-[#F1EEE7]">
                  <div className={cn("h-full rounded-full transition-all duration-500", current?.status === "FAILED" ? "bg-danger" : current?.status === "SUCCEEDED" ? "bg-mint" : "bg-coral")} style={{ width: `${progress}%` }} />
                </div>
                <span className="w-8 text-right text-[10.5px] font-bold text-ink tabular">{progress}%</span>
              </div>
            </div>

            <div className="grid gap-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.9fr)]">
              <div className="border-b border-line p-4 lg:border-b-0 lg:border-r">
                <p className="mb-2 text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">Node timeline</p>
                {!current ? (
                  <EmptyState compact icon={<Play size={18} />} title="No execution selected" description="Start a run or pick one from Recent runs." />
                ) : execution.isLoading && !logs.length ? (
                  <ListSkeleton rows={5} />
                ) : !logs.length ? (
                  <EmptyState compact icon={<Loader2 size={18} />} title="Waiting for first node" description="The runner will append logs here as each node starts." />
                ) : (
                  <div className="space-y-1.5">
                    {logs.map((log) => (
                      <NodeLogRow
                        key={`${log.node_id}-${log.started_at}`}
                        log={log}
                        expanded={Boolean(expanded[log.node_id])}
                        onToggle={() => setExpanded((current) => ({ ...current, [log.node_id]: !current[log.node_id] }))}
                      />
                    ))}
                  </div>
                )}
              </div>
              <div className="terminal-shell flex min-h-[380px] flex-col">
                <div className="flex items-center gap-2 border-b border-white/10 px-4 py-2.5">
                  <div className="flex gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#FF6B6B]/60" />
                    <span className="h-2.5 w-2.5 rounded-full bg-[#F2C94C]/60" />
                    <span className="h-2.5 w-2.5 rounded-full bg-[#2FBF71]/60" />
                  </div>
                  <span className="ml-2 font-mono text-[10px] text-white/40">workflow · {current?.id.slice(0, 10) ?? "idle"}</span>
                </div>
                <div className="flex-1 overflow-y-auto p-4 font-mono text-[10.5px] leading-relaxed">
                  {!current ? (
                    <span className="text-white/25">Run the workflow to see the terminal mirror.</span>
                  ) : (
                    <>
                      <div className="text-[#2FBF71]">━━━ {workflow.data?.name} ━━━</div>
                      <div className="mb-2 text-white/30">started {formatDate(current.started_at)}</div>
                      {logs.map((log) => (
                        <div key={`${log.node_id}-term`} className="mb-1.5">
                          {log.command_text ? (
                            <div className="flex flex-wrap">
                              <span className="mr-1 font-bold text-[#2FBF71]">server:~$</span>
                              <span className="break-all text-white/85">{log.command_text}</span>
                            </div>
                          ) : null}
                          {log.output ? <pre className="m-0 whitespace-pre-wrap break-all text-white/55">{log.output}</pre> : null}
                          {log.error ? <pre className="m-0 whitespace-pre-wrap break-all text-[#FF8787]">{log.error}</pre> : null}
                        </div>
                      ))}
                      {running ? <div className="flex items-center gap-1 text-[#F2C94C]"><span>executing</span><span className="animate-blink">▌</span></div> : null}
                    </>
                  )}
                </div>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function NodeLogRow({
  log,
  expanded,
  onToggle,
}: {
  log: WFNodeLog;
  expanded: boolean;
  onToggle: () => void;
}) {
  const hasOutput = Boolean(log.output || log.error);
  const progressMatch = log.status === "running" && log.output ? log.output.match(/^\[([█░]+)\]\s+(\d+)%/) : null;
  return (
    <div
      className={cn(
        "rounded-xl border transition-all",
        log.status === "failed"
          ? "border-danger/25 bg-danger/5"
          : log.status === "success"
            ? "border-mint/20 bg-mint/5"
            : log.status === "running"
              ? "border-amber/25 bg-amber/5"
              : "border-line bg-surface-muted/50",
      )}
    >
      <div className="flex items-center gap-2.5 px-3 py-2.5">
        {log.status === "success" ? <CheckCircle2 size={14} className="text-mint" /> : log.status === "failed" ? <XCircle size={14} className="text-danger" /> : log.status === "running" ? <Loader2 size={14} className="animate-spin text-amber" /> : <Clock3 size={14} className="text-muted-soft" />}
        <p className="min-w-0 flex-1 truncate text-[11px] font-semibold text-ink">{log.node_label}</p>
        <StatusBadge status={log.status} />
        {log.completed_at ? (
          <span className="hidden text-[9px] text-muted-soft sm:block">
            {((new Date(log.completed_at).getTime() - new Date(log.started_at).getTime()) / 1000).toFixed(1)}s
          </span>
        ) : null}
        {hasOutput && !progressMatch ? (
          <button onClick={onToggle} className="text-muted-soft hover:text-ink">
            {expanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
          </button>
        ) : null}
      </div>
      {progressMatch ? (
        <div className="px-3 pb-2.5">
          <div className="mb-1 flex justify-between text-[9px]">
            <span className="text-muted">transfer</span>
            <span className="font-bold text-coral">{progressMatch[2]}%</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-[#E9E5DC]">
            <div className="h-full rounded-full bg-gradient-to-r from-coral to-amber transition-all" style={{ width: `${progressMatch[2]}%` }} />
          </div>
        </div>
      ) : null}
      {expanded && hasOutput ? (
        <div className="space-y-1.5 px-3 pb-2.5">
          {log.output ? <pre className="max-h-40 overflow-auto rounded-lg bg-[#101720] p-2.5 font-mono text-[9.5px] whitespace-pre-wrap break-all text-white/60">{log.output}</pre> : null}
          {log.error ? <pre className="max-h-40 overflow-auto rounded-lg bg-danger/10 p-2.5 font-mono text-[9.5px] whitespace-pre-wrap break-all text-danger">{log.error}</pre> : null}
        </div>
      ) : null}
    </div>
  );
}
