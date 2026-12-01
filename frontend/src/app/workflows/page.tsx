"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowRight,
  Clock3,
  Copy,
  GitBranch,
  Layers3,
  MoreHorizontal,
  Play,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  SplitSquareHorizontal,
  Trash2,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Dropdown, DropdownItem, DropdownLabel, DropdownSeparator } from "@/components/ui/dropdown";
import { Modal } from "@/components/ui/modal";
import { Input } from "@/components/ui/input";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { CardGridSkeleton } from "@/components/ui/skeleton";
import { useTemplates, useWorkflows } from "@/lib/queries";
import { apiDelete, apiPost } from "@/lib/api";
import { cn, errorMessage, relative } from "@/lib/utils";
import type { WorkflowSummary, WorkflowTemplate } from "@/types";

function tagTone(tag: string) {
  if (["deploy", "rollout", "update"].includes(tag)) return "coral" as const;
  if (["docker", "nginx", "postgres", "django"].includes(tag)) return "teal" as const;
  if (["security", "audit", "readonly", "backup"].includes(tag)) return "violet" as const;
  return "muted" as const;
}

export default function WorkflowsPage() {
  const router = useRouter();
  const client = useQueryClient();
  const workflows = useWorkflows();
  const templates = useTemplates();
  const [search, setSearch] = useState("");
  const [templatesOpen, setTemplatesOpen] = useState(false);
  const [deleting, setDeleting] = useState<WorkflowSummary | null>(null);
  const bootQuery = useRef(false);

  const createBlank = useMutation({
    mutationFn: () =>
      apiPost<{ id: string }>("/api/v1/workflows", {
        name: "Untitled workflow",
        description: "",
        nodes: [
          {
            id: "trigger-start",
            type: "trigger",
            position: { x: 120, y: 220 },
            data: { label: "Start", description: "Workflow entry point" },
          },
        ],
        edges: [],
        variables: [],
        tags: [],
      }),
    onSuccess: (workflow) => {
      router.push(`/workflows/builder?id=${workflow.id}`);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  useEffect(() => {
    if (bootQuery.current) return;
    bootQuery.current = true;
    if (new URLSearchParams(window.location.search).get("new") === "1") {
      createBlank.mutate();
    }
  }, [createBlank]);

  const fromTemplate = useMutation({
    mutationFn: (template: WorkflowTemplate) =>
      apiPost<{ id: string }>("/api/v1/workflows", {
        name: template.name,
        description: template.description,
        nodes: template.nodes,
        edges: template.edges,
        variables: template.variables,
        tags: template.tags,
      }),
    onSuccess: (workflow) => {
      setTemplatesOpen(false);
      router.push(`/workflows/builder?id=${workflow.id}`);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const duplicate = useMutation({
    mutationFn: (workflow: WorkflowSummary) =>
      apiPost<{ id: string }>(`/api/v1/workflows/${workflow.id}/duplicate`),
    onSuccess: (workflow) => {
      client.invalidateQueries({ queryKey: ["workflows"] });
      toast.success("Workflow duplicated");
      router.push(`/workflows/builder?id=${workflow.id}`);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const remove = useMutation({
    mutationFn: (workflow: WorkflowSummary) => apiDelete(`/api/v1/workflows/${workflow.id}`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["workflows"] });
      setDeleting(null);
      toast.success("Workflow deleted");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const rows = (workflows.data ?? []).filter((workflow) => {
    const term = search.trim().toLowerCase();
    return (
      !term ||
      `${workflow.name} ${workflow.description ?? ""} ${workflow.tags.join(" ")}`
        .toLowerCase()
        .includes(term)
    );
  });

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-violet" />
            Automation
          </>
        }
        title="Workflows"
        description="Visual server pipelines with variables, validation, uploads, and live execution."
        meta={
          <>
            <Badge tone="violet">{workflows.data?.length ?? 0} workflows</Badge>
            <Badge tone="teal">{templates.data?.length ?? 0} templates</Badge>
            <Link href="/workflows/parallel" className="text-[10.5px] font-semibold text-coral hover:underline">
              <SplitSquareHorizontal size={11} className="mr-1 inline" /> Parallel launcher
            </Link>
            <Link href="/workflows/automation" className="text-[10.5px] font-semibold text-coral hover:underline">
              <Clock3 size={11} className="mr-1 inline" /> Automation control
            </Link>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => workflows.refetch()}>
              <RefreshCw size={14} className={workflows.isFetching ? "animate-spin" : ""} />
              Refresh
            </Button>
            <Button variant="secondary" onClick={() => setTemplatesOpen(true)}>
              <Sparkles size={14} /> Templates
            </Button>
            <Button onClick={() => createBlank.mutate()} loading={createBlank.isPending}>
              <Plus size={14} /> New workflow
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="relative max-w-md">
          <Search size={14} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-soft" />
          <Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search workflows and tags…" className="pl-9" />
        </div>

        {workflows.isError ? <InlineError title="Could not load workflows" message={String(workflows.error)} /> : null}

        {workflows.isLoading ? (
          <CardGridSkeleton count={6} />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<GitBranch size={22} />}
            title={workflows.data?.length ? "No matching workflows" : "No workflows yet"}
            description={
              workflows.data?.length
                ? "Try a different search."
                : "Start from a template or build a graph with commands, scripts, uploads, conditions, and validation."
            }
            action={
              <div className="flex gap-2">
                <Button onClick={() => createBlank.mutate()}><Plus size={14} /> Blank workflow</Button>
                <Button variant="secondary" onClick={() => setTemplatesOpen(true)}><Sparkles size={14} /> Browse templates</Button>
              </div>
            }
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {rows.map((workflow) => (
              <div key={workflow.id} className="card card-hover group flex flex-col overflow-hidden">
                <div className="relative flex-1 p-5">
                  <div className="flex items-start gap-3">
                    <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-violet/10 text-violet">
                      <GitBranch size={19} />
                    </div>
                    <div className="min-w-0 flex-1">
                      <h3 className="truncate text-[13.5px] font-bold text-ink">{workflow.name}</h3>
                      <p className="mt-0.5 line-clamp-2 min-h-[28px] text-[10.5px] leading-relaxed text-muted">
                        {workflow.description || "No description"}
                      </p>
                    </div>
                    <Dropdown
                      trigger={
                        <button className="flex h-8 w-8 items-center justify-center rounded-lg text-muted-soft hover:bg-surface-muted hover:text-ink">
                          <MoreHorizontal size={16} />
                        </button>
                      }
                    >
                      <DropdownLabel>Workflow</DropdownLabel>
                      <DropdownItem onSelect={() => router.push(`/workflows/builder?id=${workflow.id}`)}>
                        <GitBranch size={14} /> Open builder
                      </DropdownItem>
                      <DropdownItem onSelect={() => duplicate.mutate(workflow)}>
                        <Copy size={14} /> Duplicate
                      </DropdownItem>
                      <DropdownSeparator />
                      <DropdownItem danger onSelect={() => setDeleting(workflow)}>
                        <Trash2 size={14} /> Delete
                      </DropdownItem>
                    </Dropdown>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {workflow.tags.slice(0, 4).map((tag) => (
                      <Badge key={tag} tone={tagTone(tag)}>{tag}</Badge>
                    ))}
                    {workflow.tags.length === 0 ? <Badge tone="muted">untagged</Badge> : null}
                  </div>
                  <div className="mt-4 grid grid-cols-3 gap-2">
                    <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                      <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Nodes</p>
                      <p className="mt-0.5 text-[12px] font-bold text-ink tabular">{workflow.node_count}</p>
                    </div>
                    <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                      <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Variables</p>
                      <p className="mt-0.5 text-[12px] font-bold text-ink tabular">{workflow.variable_count}</p>
                    </div>
                    <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                      <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Updated</p>
                      <p className="mt-0.5 truncate text-[10px] font-bold text-ink">{relative(workflow.updated_at)}</p>
                    </div>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2 border-t border-line p-3">
                  <Button size="sm" variant="secondary" onClick={() => router.push(`/workflows/builder?id=${workflow.id}`)}>
                    <GitBranch size={13} /> Builder
                  </Button>
                  <Button size="sm" onClick={() => router.push(`/workflows/run?id=${workflow.id}`)}>
                    <Play size={13} /> Run
                  </Button>
                  <Link href={`/workflows/parallel?workflow=${workflow.id}`} className="col-span-2">
                    <Button size="sm" variant="soft" className="w-full">
                      <SplitSquareHorizontal size={13} /> Run in parallel
                    </Button>
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <Modal
        open={templatesOpen}
        onOpenChange={setTemplatesOpen}
        title="Workflow templates"
        description="Start with a proven graph. Templates become editable copies; the originals stay untouched."
        size="lg"
      >
        {templates.isLoading ? (
          <CardGridSkeleton count={4} />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {templates.data?.map((template) => (
              <button
                key={template.id}
                onClick={() => fromTemplate.mutate(template)}
                className="group rounded-2xl border border-line bg-surface p-4 text-left transition-all hover:-translate-y-0.5 hover:border-coral/30 hover:shadow-lift"
              >
                <div className="flex items-start gap-3">
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet/10 text-violet">
                    <Layers3 size={16} />
                  </div>
                  <div>
                    <p className="text-[12.5px] font-bold text-ink">{template.name}</p>
                    <p className="mt-0.5 line-clamp-2 text-[10.5px] leading-relaxed text-muted">{template.description}</p>
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap gap-1">
                  {template.tags.map((tag) => <Badge key={tag} tone={tagTone(tag)}>{tag}</Badge>)}
                  <Badge tone="muted">{template.node_count} nodes</Badge>
                </div>
              </button>
            ))}
          </div>
        )}
      </Modal>

      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={`Delete ${deleting?.name}?`}
        description="The workflow and its execution history are removed. Cancel running executions first."
        confirmLabel="Delete workflow"
        danger
        loading={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting)}
      />
    </div>
  );
}
