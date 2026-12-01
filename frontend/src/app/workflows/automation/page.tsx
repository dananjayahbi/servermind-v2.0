"use client";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Bell,
  BookOpen,
  Check,
  Clock3,
  Copy,
  Database,
  GitCompare,
  KeyRound,
  Link2,
  Play,
  Plus,
  RefreshCw,
  Repeat,
  Rocket,
  ShieldCheck,
  Trash2,
  Webhook,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { ListSkeleton } from "@/components/ui/skeleton";
import {
  useExecutions,
  useWorkflow,
  useWorkflowApprovals,
  useWorkflowDiff,
  useWorkflowHttpAuth,
  useWorkflowSecrets,
  useWorkflowSnippets,
  useWorkflowTriggers,
  useWorkflowVersions,
  useWorkflows,
} from "@/lib/queries";
import { apiDelete, apiPost, apiPut } from "@/lib/api";
import { errorMessage, relative } from "@/lib/utils";
import type { WorkflowExecution, WorkflowSummary } from "@/types";

const TABS = [
  { value: "triggers", label: "Triggers" },
  { value: "versions", label: "Versions" },
  { value: "contract", label: "Contract" },
  { value: "approvals", label: "Approvals" },
  { value: "secrets", label: "Secrets" },
  { value: "snippets", label: "Snippets" },
  { value: "replay", label: "Replay & diff" },
];

export default function WorkflowAutomationPage() {
  const client = useQueryClient();
  const [tab, setTab] = useState("triggers");
  const workflows = useWorkflows();
  const executions = useExecutions();
  const approvals = useWorkflowApprovals();
  const secrets = useWorkflowSecrets();
  const httpAuth = useWorkflowHttpAuth();
  const snippets = useWorkflowSnippets();
  const [workflowId, setWorkflowId] = useState("");
  const selected = useMemo(
    () => (workflows.data ?? []).find((item) => item.id === workflowId) ?? null,
    [workflowId, workflows.data],
  );
  const fullWorkflow = useWorkflow(workflowId || undefined);
  const versions = useWorkflowVersions(workflowId || undefined);
  const triggers = useWorkflowTriggers(workflowId || undefined);
  const [contractForm, setContractForm] = useState({ inputs: "[]", outputs: "{}", limits: '{"max_parallel_nodes": 4, "max_duration_sec": 0}', concurrency_group: "" });

  useEffect(() => {
    if (!workflowId && workflows.data?.length) setWorkflowId(workflows.data[0].id);
  }, [workflowId, workflows.data]);

  useEffect(() => {
    if (!fullWorkflow.data) return;
    setContractForm({
      inputs: JSON.stringify(fullWorkflow.data.inputs ?? [], null, 2),
      outputs: JSON.stringify(fullWorkflow.data.outputs ?? {}, null, 2),
      limits: JSON.stringify(fullWorkflow.data.limits ?? {}, null, 2),
      concurrency_group: fullWorkflow.data.concurrency_group ?? "",
    });
  }, [fullWorkflow.data]);

  const [triggerForm, setTriggerForm] = useState({ name: "", kind: "webhook", expression: "* * * * *", path: "", published_server_id: "", payload: "{}" });
  const [secretForm, setSecretForm] = useState({ name: "", value: "", description: "" });
  const [authForm, setAuthForm] = useState({ name: "", kind: "bearer", secret: "", username: "", header_name: "" });
  const [snippetForm, setSnippetForm] = useState({ name: "", category: "general", description: "", node: '{"type":"command","data":{"label":"Command","command":"echo hello"}}' });
  const [diffLeft, setDiffLeft] = useState("");
  const [diffRight, setDiffRight] = useState("");
  const [replaySource, setReplaySource] = useState("");
  const diff = useWorkflowDiff(diffLeft || undefined, diffRight || undefined);

  const refresh = () => client.invalidateQueries({ queryKey: ["workflows"] });

  const publish = useMutation({
    mutationFn: () => apiPost(`/api/v1/workflows/${workflowId}/publish`, { notes: "Published from automation console" }),
    onSuccess: () => {
      toast.success("Workflow published");
      client.invalidateQueries({ queryKey: ["workflows", workflowId, "versions"] });
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const restore = useMutation({
    mutationFn: (version: number) => apiPost(`/api/v1/workflows/${workflowId}/versions/${version}/restore`),
    onSuccess: () => {
      toast.success("Version restored as draft");
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const saveContract = useMutation({
    mutationFn: () => {
      let inputs: unknown;
      let outputs: unknown;
      let limits: unknown;
      try {
        inputs = JSON.parse(contractForm.inputs);
        outputs = JSON.parse(contractForm.outputs);
        limits = JSON.parse(contractForm.limits);
      } catch {
        throw new Error("Inputs, outputs, and limits must be valid JSON");
      }
      return apiPut(`/api/v1/workflows/${workflowId}`, {
        inputs,
        outputs,
        limits,
        concurrency_group: contractForm.concurrency_group || null,
      });
    },
    onSuccess: () => {
      toast.success("Workflow contract saved");
      client.invalidateQueries({ queryKey: ["workflows"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createTrigger = useMutation({
    mutationFn: () => {
      const config: Record<string, unknown> = { published_server_id: triggerForm.published_server_id || undefined };
      if (triggerForm.kind === "cron") config.expression = triggerForm.expression;
      if (triggerForm.kind === "file") config.path = triggerForm.path;
      if (triggerForm.payload.trim()) {
        try {
          config.variables = JSON.parse(triggerForm.payload);
        } catch {
          throw new Error("Payload must be valid JSON");
        }
      }
      return apiPost(`/api/v1/workflows/${workflowId}/triggers`, {
        name: triggerForm.name || undefined,
        kind: triggerForm.kind,
        config,
      });
    },
    onSuccess: () => {
      toast.success("Trigger created");
      setTriggerForm((current) => ({ ...current, name: "" }));
      client.invalidateQueries({ queryKey: ["workflows", "triggers"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const fireTrigger = useMutation({
    mutationFn: (id: string) => apiPost(`/api/v1/workflow-triggers/${id}/fire`, { payload: {} }),
    onSuccess: () => {
      toast.success("Trigger fired");
      client.invalidateQueries({ queryKey: ["executions"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const removeTrigger = useMutation({
    mutationFn: (id: string) => apiDelete(`/api/v1/workflow-triggers/${id}`),
    onSuccess: () => {
      toast.success("Trigger deleted");
      client.invalidateQueries({ queryKey: ["workflows", "triggers"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const decideApproval = useMutation({
    mutationFn: ({ executionId, nodeId, approved }: { executionId: string; nodeId: string; approved: boolean }) =>
      apiPost(`/api/v1/executions/${executionId}/approvals/${nodeId}`, { approved, note: approved ? "Approved in automation console" : "Rejected in automation console" }),
    onSuccess: () => {
      toast.success("Approval recorded");
      client.invalidateQueries({ queryKey: ["workflows", "approvals"] });
      client.invalidateQueries({ queryKey: ["executions"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createSecret = useMutation({
    mutationFn: () => apiPost("/api/v1/workflow-secrets", secretForm),
    onSuccess: () => {
      toast.success("Secret stored");
      setSecretForm({ name: "", value: "", description: "" });
      client.invalidateQueries({ queryKey: ["workflows", "secrets"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const removeSecret = useMutation({
    mutationFn: (id: string) => apiDelete(`/api/v1/workflow-secrets/${id}`),
    onSuccess: () => {
      toast.success("Secret deleted");
      client.invalidateQueries({ queryKey: ["workflows", "secrets"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createAuth = useMutation({
    mutationFn: () => apiPost("/api/v1/workflow-http-auth", authForm),
    onSuccess: () => {
      toast.success("HTTP auth profile created");
      setAuthForm({ name: "", kind: "bearer", secret: "", username: "", header_name: "" });
      client.invalidateQueries({ queryKey: ["workflows", "http-auth"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const removeAuth = useMutation({
    mutationFn: (id: string) => apiDelete(`/api/v1/workflow-http-auth/${id}`),
    onSuccess: () => {
      toast.success("HTTP auth profile deleted");
      client.invalidateQueries({ queryKey: ["workflows", "http-auth"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createSnippet = useMutation({
    mutationFn: () => {
      let node: Record<string, unknown>;
      try {
        node = JSON.parse(snippetForm.node);
      } catch {
        throw new Error("Snippet node must be valid JSON");
      }
      return apiPost("/api/v1/workflow-snippets", { ...snippetForm, node });
    },
    onSuccess: () => {
      toast.success("Snippet saved");
      setSnippetForm((current) => ({ ...current, name: "" }));
      client.invalidateQueries({ queryKey: ["workflows", "snippets"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const removeSnippet = useMutation({
    mutationFn: (id: string) => apiDelete(`/api/v1/workflow-snippets/${id}`),
    onSuccess: () => {
      toast.success("Snippet deleted");
      client.invalidateQueries({ queryKey: ["workflows", "snippets"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const replay = useMutation({
    mutationFn: (id: string) => apiPost(`/api/v1/executions/${id}/replay`, { execute_remaining: false }),
    onSuccess: () => {
      toast.success("Replay queued");
      client.invalidateQueries({ queryKey: ["executions"] });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const executionOptions = executions.data ?? [];

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-violet" />
            Automation control
          </>
        }
        title="Workflow automation"
        description="Triggers, versions, approvals, secrets, snippets, replay, and execution diff."
        meta={
          <>
            <Badge tone="teal">{workflows.data?.length ?? 0} workflows</Badge>
            <Badge tone={approvals.data?.length ? "amber" : "muted"} dot>
              {approvals.data?.length ?? 0} approvals
            </Badge>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => refresh()}><RefreshCw size={14} /> Refresh</Button>
            <Button onClick={() => publish.mutate()} disabled={!workflowId} loading={publish.isPending}><Rocket size={14} /> Publish</Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-[260px] flex-1">
            <Select value={workflowId} onChange={(event) => setWorkflowId(event.target.value)}>
              <option value="">Select workflow</option>
              {(workflows.data ?? []).map((workflow) => (
                <option key={workflow.id} value={workflow.id}>
                  {workflow.name} {workflow.published ? `· v${workflow.published_version ?? workflow.version ?? 1}` : "· draft"}
                </option>
              ))}
            </Select>
          </div>
          {selected ? (
            <>
              <Badge tone={selected.published ? "mint" : "muted"}>{selected.published ? `published v${selected.published_version ?? selected.version ?? 1}` : "draft"}</Badge>
              <Badge tone="teal">{selected.node_count ?? 0} nodes</Badge>
              {selected.concurrency_group ? <Badge tone="violet">group {selected.concurrency_group}</Badge> : null}
            </>
          ) : null}
        </div>

        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {tab === "triggers" ? (
          <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
            <Card>
              <CardHeader icon={<Webhook size={15} />} title="Triggers" subtitle="Webhook, cron, git, file, MCP, and CLI entry points" />
              <CardBody className="space-y-2 pt-4">
                {triggers.isLoading ? <ListSkeleton rows={3} /> : null}
                {(triggers.data ?? []).length === 0 ? (
                  <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No triggers for this workflow.</p>
                ) : (triggers.data ?? []).map((trigger) => (
                  <div key={trigger.id} className="rounded-xl border border-line bg-surface px-3.5 py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="violet">{trigger.kind}</Badge>
                      <p className="min-w-0 flex-1 truncate text-[12px] font-semibold text-ink">{trigger.name}</p>
                      <Badge tone={trigger.enabled ? "mint" : "muted"}>{trigger.enabled ? "enabled" : "disabled"}</Badge>
                      <Button size="sm" variant="ghost" onClick={() => fireTrigger.mutate(trigger.id)}><Play size={12} /> Fire</Button>
                      <Button size="sm" variant="ghost" onClick={() => removeTrigger.mutate(trigger.id)}><Trash2 size={12} /></Button>
                    </div>
                    <p className="mt-1 text-[10px] text-muted">
                      {trigger.kind === "webhook" || trigger.kind === "git" ? `POST /api/v1/workflows/${workflowId}/webhook/${trigger.secret}` : JSON.stringify(trigger.config)}
                    </p>
                    <p className="text-[10px] text-muted-soft">{trigger.last_fired_at ? `last fired ${relative(trigger.last_fired_at)}` : "never fired"}</p>
                  </div>
                ))}
              </CardBody>
            </Card>

            <Card>
              <CardHeader icon={<Plus size={15} />} title="New trigger" subtitle="A secret token is generated for webhooks" />
              <CardBody className="space-y-3 pt-4">
                <Field label="Name"><Input value={triggerForm.name} onChange={(event) => setTriggerForm((current) => ({ ...current, name: event.target.value }))} placeholder="Deploy hook" /></Field>
                <Field label="Kind">
                  <Select value={triggerForm.kind} onChange={(event) => setTriggerForm((current) => ({ ...current, kind: event.target.value }))}>
                    <option value="webhook">Webhook</option>
                    <option value="cron">Cron</option>
                    <option value="git">Git event</option>
                    <option value="file">File watch</option>
                    <option value="mcp">MCP</option>
                    <option value="cli">CLI</option>
                  </Select>
                </Field>
                {triggerForm.kind === "cron" ? <Field label="Cron expression"><Input value={triggerForm.expression} onChange={(event) => setTriggerForm((current) => ({ ...current, expression: event.target.value }))} className="font-mono" /></Field> : null}
                {triggerForm.kind === "file" ? <Field label="File path"><Input value={triggerForm.path} onChange={(event) => setTriggerForm((current) => ({ ...current, path: event.target.value }))} className="font-mono" /></Field> : null}
                <Field label="Target server id" hint="published server id">
                  <Input value={triggerForm.published_server_id} onChange={(event) => setTriggerForm((current) => ({ ...current, published_server_id: event.target.value }))} placeholder="published server id" />
                </Field>
                <Field label="Variables (JSON)"><Textarea rows={4} className="font-mono text-[11px]" value={triggerForm.payload} onChange={(event) => setTriggerForm((current) => ({ ...current, payload: event.target.value }))} /></Field>
                <Button onClick={() => createTrigger.mutate()} loading={createTrigger.isPending} disabled={!workflowId}><Plus size={14} /> Create trigger</Button>
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "versions" ? (
          <Card>
            <CardHeader icon={<BookOpen size={15} />} title="Published versions" subtitle="Runs can pin a version for deterministic execution" action={<Button size="sm" onClick={() => publish.mutate()} loading={publish.isPending}><Rocket size={13} /> Publish current draft</Button>} />
            <CardBody className="space-y-2 pt-4">
              {versions.isLoading ? <ListSkeleton rows={3} /> : null}
              {(versions.data ?? []).length === 0 ? (
                <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No published versions yet.</p>
              ) : (versions.data ?? []).map((version) => (
                <div key={version.id} className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-3">
                  <Badge tone="teal">v{version.version}</Badge>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[12px] font-semibold text-ink">{version.name}</p>
                    <p className="text-[10px] text-muted">{version.notes || "no notes"} · {relative(version.published_at ?? version.created_at)}</p>
                  </div>
                  <Button size="sm" variant="secondary" onClick={() => restore.mutate(version.version)}>Restore</Button>
                </div>
              ))}
            </CardBody>
          </Card>
        ) : null}

        {tab === "approvals" ? (
          <Card>
            <CardHeader icon={<ShieldCheck size={15} />} title="Pending approvals" subtitle="Approval nodes pause the run until a human decides." />
            <CardBody className="space-y-2 pt-4">
              {approvals.isLoading ? <ListSkeleton rows={3} /> : null}
              {(approvals.data ?? []).length === 0 ? (
                <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No pending approvals.</p>
              ) : (approvals.data ?? []).map((approval) => (
                <div key={approval.id} className="rounded-xl border border-line bg-surface px-3.5 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="amber">pending</Badge>
                    <p className="min-w-0 flex-1 truncate text-[12px] font-semibold text-ink">{approval.node_label || approval.node_id}</p>
                    <span className="text-[10px] text-muted-soft">{relative(approval.requested_at)}</span>
                  </div>
                  <p className="mt-1 text-[10.5px] text-muted">{String(approval.payload?.message ?? "Approve this step")}</p>
                  <div className="mt-2 flex gap-2">
                    <Button size="sm" onClick={() => decideApproval.mutate({ executionId: approval.execution_id, nodeId: approval.node_id, approved: true })}><Check size={12} /> Approve</Button>
                    <Button size="sm" variant="ghost" onClick={() => decideApproval.mutate({ executionId: approval.execution_id, nodeId: approval.node_id, approved: false })}><X size={12} /> Reject</Button>
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
        ) : null}

        {tab === "secrets" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<KeyRound size={15} />} title="Workflow secrets" subtitle="Referenced as {{secret.NAME}} at runtime" />
              <CardBody className="space-y-2 pt-4">
                {(secrets.data ?? []).length === 0 ? <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No secrets stored.</p> : (secrets.data ?? []).map((secret) => (
                  <div key={secret.id} className="flex items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2.5">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-mono text-[11px] font-semibold text-ink">{secret.name}</p>
                      <p className="text-[10px] text-muted">{secret.description || "no description"} · {relative(secret.updated_at)}</p>
                    </div>
                    <Button size="sm" variant="ghost" onClick={() => removeSecret.mutate(secret.id)}><Trash2 size={12} /></Button>
                  </div>
                ))}
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Plus size={15} />} title="Add secret" subtitle="Values are encrypted at rest and never returned" />
              <CardBody className="space-y-3 pt-4">
                <Field label="Name"><Input value={secretForm.name} onChange={(event) => setSecretForm((current) => ({ ...current, name: event.target.value }))} placeholder="API_TOKEN" /></Field>
                <Field label="Value"><Input type="password" value={secretForm.value} onChange={(event) => setSecretForm((current) => ({ ...current, value: event.target.value }))} /></Field>
                <Field label="Description"><Input value={secretForm.description} onChange={(event) => setSecretForm((current) => ({ ...current, description: event.target.value }))} /></Field>
                <Button onClick={() => createSecret.mutate()} loading={createSecret.isPending}><KeyRound size={14} /> Store secret</Button>
              </CardBody>
            </Card>
            <Card className="xl:col-span-2">
              <CardHeader icon={<Link2 size={15} />} title="HTTP auth profiles" subtitle="Bearer, basic, or custom header profiles for HTTP nodes" />
              <CardBody className="space-y-2 pt-4">
                {(httpAuth.data ?? []).map((auth) => (
                  <div key={auth.id} className="flex items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2.5">
                    <Badge tone="violet">{auth.kind}</Badge>
                    <p className="min-w-0 flex-1 font-mono text-[11px] text-ink">{auth.name}</p>
                    <Button size="sm" variant="ghost" onClick={() => removeAuth.mutate(auth.id)}><Trash2 size={12} /></Button>
                  </div>
                ))}
                <div className="mt-2 grid gap-2 sm:grid-cols-4">
                  <Input placeholder="name" value={authForm.name} onChange={(event) => setAuthForm((current) => ({ ...current, name: event.target.value }))} />
                  <Select value={authForm.kind} onChange={(event) => setAuthForm((current) => ({ ...current, kind: event.target.value }))}><option value="bearer">bearer</option><option value="basic">basic</option><option value="header">header</option></Select>
                  <Input placeholder="secret" type="password" value={authForm.secret} onChange={(event) => setAuthForm((current) => ({ ...current, secret: event.target.value }))} />
                  <Button onClick={() => createAuth.mutate()} loading={createAuth.isPending}><Plus size={13} /> Add</Button>
                </div>
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "snippets" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Repeat size={15} />} title="Node snippets" subtitle="Reusable node templates across workflows" />
              <CardBody className="space-y-2 pt-4">
                {(snippets.data ?? []).map((snippet) => (
                  <div key={snippet.id} className="flex items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2.5">
                    <Badge tone="teal">{snippet.category}</Badge>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[11.5px] font-semibold text-ink">{snippet.name}</p>
                      <p className="text-[10px] text-muted">{snippet.description || "no description"}</p>
                    </div>
                    <Button size="sm" variant="ghost" onClick={() => removeSnippet.mutate(snippet.id)}><Trash2 size={12} /></Button>
                  </div>
                ))}
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Plus size={15} />} title="Save snippet" subtitle="Node JSON is reused by the builder" />
              <CardBody className="space-y-3 pt-4">
                <Field label="Name"><Input value={snippetForm.name} onChange={(event) => setSnippetForm((current) => ({ ...current, name: event.target.value }))} /></Field>
                <Field label="Category"><Input value={snippetForm.category} onChange={(event) => setSnippetForm((current) => ({ ...current, category: event.target.value }))} /></Field>
                <Field label="Node JSON"><Textarea rows={8} className="font-mono text-[11px]" value={snippetForm.node} onChange={(event) => setSnippetForm((current) => ({ ...current, node: event.target.value }))} /></Field>
                <Button onClick={() => createSnippet.mutate()} loading={createSnippet.isPending}><Plus size={14} /> Save snippet</Button>
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "contract" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<GitCompare size={15} />} title="Inputs" subtitle="Typed contract shown to callers at run time" />
              <CardBody className="pt-4">
                <Textarea rows={10} className="font-mono text-[11px]" value={contractForm.inputs} onChange={(event) => setContractForm((current) => ({ ...current, inputs: event.target.value }))} />
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<GitCompare size={15} />} title="Outputs" subtitle="Map variables or node outputs to the run result" />
              <CardBody className="pt-4">
                <Textarea rows={10} className="font-mono text-[11px]" value={contractForm.outputs} onChange={(event) => setContractForm((current) => ({ ...current, outputs: event.target.value }))} />
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Clock3 size={15} />} title="Resource limits" subtitle="Parallel nodes, duration, and concurrency group" />
              <CardBody className="space-y-3 pt-4">
                <Textarea rows={7} className="font-mono text-[11px]" value={contractForm.limits} onChange={(event) => setContractForm((current) => ({ ...current, limits: event.target.value }))} />
                <Field label="Concurrency group"><Input value={contractForm.concurrency_group} onChange={(event) => setContractForm((current) => ({ ...current, concurrency_group: event.target.value }))} placeholder="release" /></Field>
                <Button onClick={() => saveContract.mutate()} loading={saveContract.isPending} disabled={!workflowId}><Check size={14} /> Save contract</Button>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<BookOpen size={15} />} title="Contract notes" subtitle="How this workflow is called" />
              <CardBody className="space-y-2 pt-4 text-[11px] text-muted">
                <p>Inputs are validated at run time by type, required flag, enum options, and regex pattern.</p>
                <p>Secrets use <span className="font-mono text-coral-700">{"{{secret.NAME}}"}</span> and are resolved only while the node runs.</p>
                <p>Outputs can reference <span className="font-mono text-coral-700">{"{{node.&lt;id&gt;.output}}"}</span> or a variable key.</p>
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "replay" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Play size={15} />} title="Replay" subtitle="Reuse recorded node outputs without side effects" />
              <CardBody className="space-y-3 pt-4">
                <Field label="Execution">
                  <Select value={replaySource} onChange={(event) => setReplaySource(event.target.value)}>
                    <option value="">Select execution</option>
                    {executionOptions.map((execution) => <option key={execution.id} value={execution.id}>{execution.id.slice(0, 8)} · {execution.workflow_name ?? execution.workflow_id} · {execution.status}</option>)}
                  </Select>
                </Field>
                <Button disabled={!replaySource} onClick={() => replay.mutate(replaySource)} loading={replay.isPending}><Play size={14} /> Replay</Button>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<GitCompare size={15} />} title="Diff executions" subtitle="Compare node status, output, and errors" />
              <CardBody className="space-y-3 pt-4">
                <div className="grid gap-2 sm:grid-cols-2">
                  <Select value={diffLeft} onChange={(event) => setDiffLeft(event.target.value)}><option value="">Left execution</option>{executionOptions.map((execution) => <option key={execution.id} value={execution.id}>{execution.id.slice(0, 8)} · {execution.status}</option>)}</Select>
                  <Select value={diffRight} onChange={(event) => setDiffRight(event.target.value)}><option value="">Right execution</option>{executionOptions.map((execution) => <option key={execution.id} value={execution.id}>{execution.id.slice(0, 8)} · {execution.status}</option>)}</Select>
                </div>
                {diff.data ? (
                  <div className="space-y-2">
                    <div className="flex gap-2">
                      <Badge tone={diff.data.same_status ? "mint" : "amber"}>{diff.data.same_status ? "same status" : "different status"}</Badge>
                      <Badge tone="muted">{diff.data.differences.length} differences</Badge>
                    </div>
                    {diff.data.differences.map((item) => (
                      <div key={item.node_id} className="rounded-xl border border-line bg-surface px-3 py-2">
                        <p className="text-[11px] font-semibold text-ink">{item.label || item.node_id}</p>
                        <p className="text-[10px] text-muted">{item.left_status ?? "—"} → {item.right_status ?? "—"}</p>
                        {item.left_error || item.right_error ? <p className="text-[10px] text-danger">{item.left_error || item.right_error}</p> : null}
                      </div>
                    ))}
                  </div>
                ) : null}
              </CardBody>
            </Card>
          </div>
        ) : null}
      </div>
    </div>
  );
}
