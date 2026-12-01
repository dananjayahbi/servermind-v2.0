"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  addEdge,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { toast } from "sonner";
import {
  ArrowLeft,
  Bell,
  Braces,
  Check,
  ChevronDown,
  Clock3,
  Code2,
  Database,
  FileCode2,
  FolderOpen,
  GitBranch,
  Globe,
  Hammer,
  Info,
  Layers,
  Loader2,
  Package,
  Play,
  Plus,
  Repeat,
  Save,
  Settings2,
  ShieldCheck,
  Split,
  StickyNote,
  Tag,
  Terminal,
  Timer,
  Trash2,
  Undo2,
  Upload,
  X,
  Zap,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/controls";
import { useArtifacts, useWorkflow, useWorkflowSnippets } from "@/lib/queries";
import { BuilderSkeleton } from "@/components/ui/skeleton";
import { apiPut, apiUpload } from "@/lib/api";
import { cn, errorMessage, nodeColor } from "@/lib/utils";
import type { WFEdge, WFNode, WFNodeType, Workflow } from "@/types";

type NodeData = Record<string, unknown> & { label: string; nodeType: WFNodeType };

const NODE_LIBRARY: { group: string; items: { type: WFNodeType; label: string; desc: string; icon: React.ElementType }[] }[] = [
  {
    group: "Execution",
    items: [
      { type: "command", label: "Command", desc: "Run a shell command", icon: Terminal },
      { type: "script", label: "Script", desc: "Multi-line bash", icon: Code2 },
      { type: "file_write", label: "Write file", desc: "Create a remote file", icon: FileCode2 },
      { type: "file_upload", label: "Upload artifact", desc: "SFTP a stored file", icon: Upload },
    ],
  },
  {
    group: "Local",
    items: [
      { type: "local_build", label: "Local build", desc: "Run on the host", icon: Hammer },
      { type: "local_path_upload", label: "Path upload", desc: "SFTP a local path", icon: FolderOpen },
    ],
  },
  {
    group: "Logic",
    items: [
      { type: "variable", label: "Set variable", desc: "Define a runtime value", icon: Braces },
      { type: "condition", label: "Condition", desc: "Gate the next steps", icon: ShieldCheck },
      { type: "switch", label: "Switch", desc: "Branch on a value", icon: Split },
      { type: "validation", label: "Validation", desc: "Check output or exit code", icon: Check },
      { type: "delay", label: "Delay", desc: "Wait before continuing", icon: Clock3 },
      { type: "wait", label: "Wait for", desc: "Poll until a condition holds", icon: Timer },
      { type: "note", label: "Note", desc: "Canvas annotation", icon: StickyNote },
    ],
  },
  {
    group: "Compose",
    items: [
      { type: "loop", label: "For each", desc: "Loop over items or a matrix", icon: Repeat },
      { type: "pool_loop", label: "Pool loop", desc: "Run against a server pool", icon: Layers },
      { type: "subworkflow", label: "Sub-workflow", desc: "Call another workflow", icon: GitBranch },
      { type: "approval", label: "Approval", desc: "Wait for a human decision", icon: ShieldCheck },
      { type: "compensation", label: "Compensation", desc: "Rollback step on failure", icon: Undo2 },
    ],
  },
  {
    group: "Integrations",
    items: [
      { type: "http", label: "HTTP request", desc: "Call an API with auth", icon: Globe },
      { type: "database_query", label: "Database query", desc: "Read-only SQL", icon: Database },
      { type: "notification", label: "Notification", desc: "Chat, webhook, or email", icon: Bell },
      { type: "artifact", label: "Collect artifact", desc: "Download a remote output", icon: Package },
    ],
  },
];

const DEFAULTS: Record<WFNodeType, Record<string, unknown>> = {
  trigger: { label: "Start", description: "Workflow entry point" },
  command: { label: "Run command", command: "uname -a", timeout: 300, continue_on_error: false },
  script: { label: "Run script", script: "set -e\necho hello", timeout: 600, continue_on_error: false },
  file_write: { label: "Write file", remote_path: "/tmp/example.conf", content: "", sudo: false },
  file_upload: { label: "Upload artifact", local_file_id: "", remote_path: "", extract: false, extract_to: "" },
  local_path_upload: { label: "Upload local path", local_path: "", remote_path: "", extract: false, extract_to: "" },
  local_build: { label: "Local build", command: "", working_directory: "", timeout: 300, continue_on_error: false },
  variable: { label: "Set variable", key: "var1", value: "" },
  condition: { label: "Condition", condition: "contains(last_output, 'ok')", on_false: "stop" },
  switch: { label: "Switch", expression: "{{route}}", cases: [], default: "default" },
  validation: { label: "Validation", mode: "contains", pattern: "", expect: "ok", on_fail: "stop" },
  delay: { label: "Delay", seconds: 5 },
  note: { label: "Note", text: "Explain this part of the workflow." },
  loop: { label: "For each", items: '["one", "two"]', item_var: "item", max_parallel: 1, continue_on_error: true },
  pool_loop: { label: "Pool loop", pool: "", item_var: "target", max_parallel: 1, continue_on_error: true },
  subworkflow: { label: "Sub-workflow", workflow_id: "", inputs: {}, wait: true, timeout: 3600 },
  approval: { label: "Approval", message: "Approve this step", assignee: "", timeout: 86400 },
  http: { label: "HTTP request", method: "GET", url: "", headers: {}, body: "", expect_status: "", auth_profile: "", timeout: 30 },
  database_query: { label: "Database query", dsn: "sqlite:///", query: "select 1", max_rows: 200 },
  notification: { label: "Notification", channel: "webhook", target: "", message: "Workflow finished", subject: "ServerMind workflow" },
  wait: { label: "Wait for", mode: "command", command: "true", expect: "", interval: 5, timeout: 300 },
  artifact: { label: "Collect artifact", remote_path: "", name: "" },
  compensation: { label: "Compensation", command: "", compensation_for: "" },
};

const nodeTypes = Object.fromEntries(
  Object.keys(DEFAULTS).map((type) => [type, WorkflowNode]),
) as Record<string, React.ComponentType<NodeProps>>;

const NODE_ICONS: Record<WFNodeType, React.ElementType> = {
  trigger: Zap,
  command: Terminal,
  script: Code2,
  file_write: FileCode2,
  file_upload: Upload,
  local_path_upload: FolderOpen,
  local_build: Hammer,
  variable: Braces,
  condition: ShieldCheck,
  switch: Split,
  validation: Check,
  delay: Clock3,
  note: StickyNote,
  loop: Repeat,
  pool_loop: Layers,
  subworkflow: GitBranch,
  approval: ShieldCheck,
  http: Globe,
  database_query: Database,
  notification: Bell,
  wait: Timer,
  artifact: Package,
  compensation: Undo2,
};

function summaryFor(type: WFNodeType, data: Record<string, unknown>): string {
  switch (type) {
    case "command":
      return String(data.command ?? "No command").slice(0, 70);
    case "script":
      return String(data.script ?? "No script").split("\n")[0].slice(0, 70);
    case "file_write":
      return String(data.remote_path ?? "No path");
    case "file_upload":
    case "local_path_upload":
      return String(data.remote_path || data.local_path || "Configure source and destination");
    case "local_build":
      return String(data.command ?? "No command").slice(0, 70);
    case "variable":
      return `${data.key ?? "key"} = ${String(data.value ?? "").slice(0, 40)}`;
    case "condition":
      return String(data.condition ?? "").slice(0, 70);
    case "validation":
      return `${data.mode ?? "contains"}: ${data.pattern || data.expect || "not configured"}`;
    case "delay":
      return `${data.seconds ?? 0} seconds`;
    case "note":
      return String(data.text ?? "").slice(0, 70);
    default:
      return String(data.description ?? "");
  }
}

function WorkflowNode({ data, selected }: NodeProps) {
  const nodeData = data as NodeData;
  const type = nodeData.nodeType ?? "command";
  const Icon = NODE_ICONS[type] ?? Zap;
  const color = nodeColor(type);
  return (
    <div
      className={cn(
        "w-[232px] rounded-2xl border bg-surface p-3.5 shadow-card transition-all",
        selected ? "border-coral ring-4 ring-coral/10" : "border-line hover:border-line-strong",
      )}
    >
      <Handle type="target" position={Position.Left} className="!h-2.5 !w-2.5 !border-2 !border-surface !bg-[#C4BDB0]" />
      <div className="flex items-start gap-2.5">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg" style={{ background: `${color}18`, color }}>
          <Icon size={15} />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[11.5px] font-bold text-ink">{nodeData.label}</p>
          <p className="mt-0.5 line-clamp-2 text-[9.5px] leading-relaxed text-muted">
            {summaryFor(type, nodeData)}
          </p>
        </div>
      </div>
      <div className="mt-2 flex items-center justify-between">
        <span className="rounded-md bg-[#F6F3ED] px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-wider text-muted">
          {type.replaceAll("_", " ")}
        </span>
        {nodeData.continue_on_error ? <Badge tone="amber">continue</Badge> : null}
      </div>
      <Handle type="source" position={Position.Right} className="!h-2.5 !w-2.5 !border-2 !border-surface !bg-coral" />
    </div>
  );
}

function toFlowNodes(nodes: WFNode[]): Node[] {
  return nodes.map((node) => ({
    id: node.id,
    type: node.type,
    position: node.position,
    data: { ...node.data, nodeType: node.type },
  }));
}

function toWorkflowNodes(nodes: Node[]): WFNode[] {
  return nodes.map((node) => {
    const data = { ...(node.data as Record<string, unknown>) };
    const type = (data.nodeType as WFNodeType) ?? (node.type as WFNodeType) ?? "command";
    delete data.nodeType;
    return {
      id: node.id,
      type,
      position: node.position,
      data: { ...data, label: String(data.label ?? type) } as WFNode["data"],
    };
  });
}

function toFlowEdges(edges: WFEdge[]): Edge[] {
  return edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    label: edge.label,
    data: edge.data,
    type: "smoothstep",
    animated: false,
    markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color: "#C4BDB0" },
    style: { stroke: "#CFC8BB", strokeWidth: 1.6 },
  }));
}

function toWorkflowEdges(edges: Edge[]): WFEdge[] {
  return edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    label: typeof edge.label === "string" ? edge.label : undefined,
    data: edge.data as Record<string, unknown> | undefined,
  }));
}

export default function WorkflowBuilderPage() {
  return (
    <ReactFlowProvider>
      <Builder />
    </ReactFlowProvider>
  );
}

function Builder() {
  const router = useRouter();
  const [workflowId, setWorkflowId] = useState<string | null>(null);
  const workflow = useWorkflow(workflowId ?? undefined);
  const artifacts = useArtifacts();
  const snippets = useWorkflowSnippets();
  const [name, setName] = useState("Loading…");
  const [description, setDescription] = useState("");
  const [tags, setTags] = useState<string[]>([]);
  const [tagInput, setTagInput] = useState("");
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [variables, setVariables] = useState<Workflow["variables"]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [panel, setPanel] = useState<"nodes" | "variables" | "settings">("nodes");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const wrapper = useRef<HTMLDivElement>(null);
  const { screenToFlowPosition, fitView } = useReactFlow();
  const bootQuery = useRef(false);
  const nodeSequence = useRef(0);

  useEffect(() => {
    if (bootQuery.current) return;
    bootQuery.current = true;
    const id = new URLSearchParams(window.location.search).get("id");
    if (!id) {
      setError("No workflow id was provided");
      return;
    }
    setWorkflowId(id);
  }, []);

  useEffect(() => {
    if (!workflow.data) return;
    setName(workflow.data.name);
    setDescription(workflow.data.description ?? "");
    setTags(workflow.data.tags ?? []);
    setVariables(workflow.data.variables ?? []);
    setNodes(toFlowNodes(workflow.data.nodes));
    setEdges(toFlowEdges(workflow.data.edges));
    setDirty(false);
    setTimeout(() => fitView({ padding: 0.25, duration: 500 }), 120);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workflow.data]);

  const selected = nodes.find((node) => node.id === selectedId) ?? null;
  const selectedEdge = edges.find((edge) => edge.id === selectedEdgeId) ?? null;
  const selectedType = selected ? ((selected.data as NodeData).nodeType ?? (selected.type as WFNodeType)) : null;

  const save = useCallback(
    async (notify = false) => {
      if (!workflowId) return;
      setSaving(true);
      setError(null);
      try {
        const payload = {
          name,
          description,
          nodes: toWorkflowNodes(nodes),
          edges: toWorkflowEdges(edges),
          variables,
          tags,
        };
        await apiPut(`/api/v1/workflows/${workflowId}`, payload);
        setSaved(true);
        setDirty(false);
        setTimeout(() => setSaved(false), 2000);
        if (notify) toast.success("Workflow saved");
        return true;
      } catch (err) {
        setError(errorMessage(err));
        toast.error("Could not save workflow", { description: errorMessage(err) });
        return false;
      } finally {
        setSaving(false);
      }
    },
    [workflowId, name, description, nodes, edges, variables, tags],
  );

  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (!dirty || !workflowId) return;
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => save(false), 1600);
    return () => {
      if (saveTimer.current) clearTimeout(saveTimer.current);
    };
  }, [dirty, save, workflowId]);

  function addNode(type: WFNodeType, position?: { x: number; y: number }) {
    nodeSequence.current += 1;
    const id = `${type}-${nodeSequence.current}`;
    const node: Node = {
      id,
      type,
      position: position ?? { x: 280 + (nodeSequence.current % 4) * 46, y: 150 + (nodeSequence.current % 5) * 34 },
      data: { ...DEFAULTS[type], label: DEFAULTS[type].label ?? type, nodeType: type },
    };
    setNodes((current) => [...current, node]);
    setSelectedId(id);
    setRightOpen(true);
    setDirty(true);
  }

  function addSnippet(snippet: { node: Record<string, unknown> }) {
    const type = String(snippet.node.type ?? "command") as WFNodeType;
    if (!(type in DEFAULTS)) {
      toast.error("Snippet has an unsupported node type");
      return;
    }
    nodeSequence.current += 1;
    const id = `${type}-snippet-${nodeSequence.current}`;
    const snippetData = (snippet.node.data as Record<string, unknown> | undefined) ?? {};
    const node: Node = {
      id,
      type,
      position: { x: 300, y: 140 + nodeSequence.current * 18 },
      data: {
        ...DEFAULTS[type],
        ...snippetData,
        label: String(snippetData.label ?? DEFAULTS[type].label ?? type),
        nodeType: type,
      },
    };
    setNodes((current) => [...current, node]);
    setSelectedId(id);
    setRightOpen(true);
    setDirty(true);
  }

  const onConnect = useCallback(
    (connection: Connection) =>
      setEdges((current) =>
        addEdge(
          {
            ...connection,
            id: `edge-${Date.now()}`,
            type: "smoothstep",
            markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color: "#C4BDB0" },
            style: { stroke: "#CFC8BB", strokeWidth: 1.6 },
          },
          current,
        ),
      ),
    [setEdges],
  );

  function patchNode(patch: Record<string, unknown>) {
    if (!selectedId) return;
    setNodes((current) =>
      current.map((node) =>
        node.id === selectedId
          ? { ...node, data: { ...node.data, ...patch } }
          : node,
      ),
    );
    setDirty(true);
  }

  function deleteNode(id: string) {
    setNodes((current) => current.filter((node) => node.id !== id));
    setEdges((current) => current.filter((edge) => edge.source !== id && edge.target !== id));
    setSelectedId(null);
    setDirty(true);
  }

  function patchEdge(patch: { label?: string; condition?: string }) {
    if (!selectedEdgeId) return;
    setEdges((current) =>
      current.map((edge) =>
        edge.id === selectedEdgeId ? { ...edge, ...patch } : edge,
      ),
    );
    setDirty(true);
  }

  function onDrop(event: React.DragEvent) {
    event.preventDefault();
    const type = event.dataTransfer.getData("application/servermind-node") as WFNodeType;
    if (!type) return;
    const position = screenToFlowPosition({ x: event.clientX, y: event.clientY });
    addNode(type, position);
  }

  function addTag() {
    const value = tagInput.trim().toLowerCase();
    if (value && !tags.includes(value)) {
      setTags((current) => [...current, value]);
      setDirty(true);
    }
    setTagInput("");
  }

  if (!workflowId) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3">
        <Loader2 className="animate-spin text-coral" />
        <p className="text-[12px] text-muted">{error ?? "Loading workflow…"}</p>
      </div>
    );
  }

  if (workflow.isLoading) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 bg-canvas">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-coral-50">
          <GitBranch className="animate-pulse text-coral" />
        </div>
        <p className="text-[12px] text-muted">Loading workflow graph…</p>
      </div>
    );
  }

  if (workflow.isError) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3">
        <p className="text-[13px] font-semibold text-danger">Could not load workflow</p>
        <Link href="/workflows"><Button variant="secondary">Back to workflows</Button></Link>
      </div>
    );
  }

  return (
    <div className="flex h-[calc(100vh-64px)] flex-col overflow-hidden bg-[#F3F1EB]">
      <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface px-4 py-2.5">
        <Link href="/workflows">
          <Button size="iconSm" variant="ghost" aria-label="Back"><ArrowLeft size={15} /></Button>
        </Link>
        <span className="mx-1 h-5 w-px bg-line" />
        <GitBranch size={15} className="text-violet" />
        <input
          value={name}
          onChange={(event) => { setName(event.target.value); setDirty(true); }}
          className="min-w-[160px] max-w-[300px] flex-1 border-b border-transparent bg-transparent px-1 py-0.5 font-display text-[14px] font-bold text-ink outline-none focus:border-coral/50"
        />
        <Badge tone="muted">{nodes.length} nodes · {edges.length} edges</Badge>
        {saving ? (
          <Badge tone="amber" dot>saving</Badge>
        ) : saved ? (
          <Badge tone="mint" dot>saved</Badge>
        ) : dirty ? (
          <Badge tone="coral" dot>unsaved</Badge>
        ) : (
          <Badge tone="muted">clean</Badge>
        )}
        <div className="ml-auto flex items-center gap-2">
          <Button size="sm" variant="secondary" onClick={() => save(true)} loading={saving}>
            <Save size={13} /> Save
          </Button>
          <Button
            size="sm"
            onClick={async () => {
              const ok = await save(false);
              if (ok) router.push(`/workflows/run?id=${workflowId}`);
            }}
          >
            <Play size={13} /> Run
          </Button>
        </div>
      </div>

      {error ? (
        <div className="border-b border-danger/20 bg-danger/5 px-4 py-2 text-[11px] text-danger">{error}</div>
      ) : null}

      <div className="flex min-h-0 flex-1">
        {leftOpen ? (
          <aside className="flex w-[230px] shrink-0 flex-col overflow-y-auto border-r border-line bg-surface">
            <div className="flex items-center gap-1 border-b border-line p-2">
              {(["nodes", "variables", "settings"] as const).map((value) => (
                <button
                  key={value}
                  onClick={() => setPanel(value)}
                  className={cn(
                    "flex-1 rounded-lg px-2 py-1.5 text-[10px] font-semibold capitalize transition-colors",
                    panel === value ? "bg-coral-50 text-coral-700" : "text-muted hover:text-ink",
                  )}
                >
                  {value}
                </button>
              ))}
            </div>
            {panel === "nodes" ? (
              <div className="space-y-4 p-3">
                {NODE_LIBRARY.map((group) => (
                  <div key={group.group}>
                    <p className="mb-1.5 px-1 text-[9px] font-bold uppercase tracking-[0.16em] text-muted-soft">{group.group}</p>
                    <div className="space-y-1">
                      {group.items.map((item) => (
                        <button
                          key={item.type}
                          draggable
                          onDragStart={(event) => {
                            event.dataTransfer.setData("application/servermind-node", item.type);
                            event.dataTransfer.effectAllowed = "move";
                          }}
                          onClick={() => addNode(item.type)}
                          className="flex w-full cursor-grab items-center gap-2 rounded-xl border border-line bg-surface p-2 text-left transition-all hover:border-coral/30 hover:bg-coral-50/40 active:cursor-grabbing"
                        >
                          <span className="flex h-7 w-7 items-center justify-center rounded-lg" style={{ background: `${nodeColor(item.type)}18`, color: nodeColor(item.type) }}>
                            <item.icon size={13} />
                          </span>
                          <span className="min-w-0">
                            <span className="block text-[10.5px] font-semibold text-ink">{item.label}</span>
                            <span className="block truncate text-[8.5px] text-muted">{item.desc}</span>
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
                <p className="rounded-lg bg-surface-muted p-2 text-[9px] leading-relaxed text-muted">
                  Drag onto the canvas or click to add. Use <span className="font-mono text-coral-700">{"{{variable}}"}</span> in text fields.
                </p>
                {(snippets.data ?? []).length ? (
                  <div>
                    <p className="mb-1.5 px-1 text-[9px] font-bold uppercase tracking-[0.16em] text-muted-soft">Snippets</p>
                    <div className="space-y-1">
                      {(snippets.data ?? []).map((snippet) => (
                        <button
                          key={snippet.id}
                          onClick={() => addSnippet(snippet)}
                          className="flex w-full items-center gap-2 rounded-xl border border-line bg-surface p-2 text-left transition-all hover:border-coral/30 hover:bg-coral-50/40"
                        >
                          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-violet/10 text-violet"><Repeat size={13} /></span>
                          <span className="min-w-0">
                            <span className="block text-[10.5px] font-semibold text-ink">{snippet.name}</span>
                            <span className="block truncate text-[8.5px] text-muted">{snippet.description || snippet.category}</span>
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            ) : panel === "variables" ? (
              <div className="space-y-2 p-3">
                <Label>Workflow variables</Label>
                {variables.map((variable, index) => (
                  <div key={`${variable.key}-${index}`} className="space-y-1.5 rounded-xl border border-line bg-surface-muted/50 p-2">
                    <div className="flex gap-1">
                      <Input
                        value={variable.key}
                        onChange={(event) => {
                          const next = [...variables];
                          next[index] = { ...variable, key: event.target.value };
                          setVariables(next);
                          setDirty(true);
                        }}
                        placeholder="key"
                        className="h-7 text-[10px]"
                      />
                      <button onClick={() => { setVariables(variables.filter((_, i) => i !== index)); setDirty(true); }} className="text-muted-soft hover:text-danger">
                        <X size={13} />
                      </button>
                    </div>
                    <Input
                      value={variable.label}
                      onChange={(event) => {
                        const next = [...variables];
                        next[index] = { ...variable, label: event.target.value };
                        setVariables(next);
                        setDirty(true);
                      }}
                      placeholder="Label"
                      className="h-7 text-[10px]"
                    />
                    <Input
                      value={variable.default ?? ""}
                      onChange={(event) => {
                        const next = [...variables];
                        next[index] = { ...variable, default: event.target.value };
                        setVariables(next);
                        setDirty(true);
                      }}
                      placeholder="Default value"
                      className="h-7 text-[10px]"
                    />
                    <label className="flex items-center gap-2 text-[9.5px] text-muted">
                      <input
                        type="checkbox"
                        checked={Boolean(variable.required)}
                        onChange={(event) => {
                          const next = [...variables];
                          next[index] = { ...variable, required: event.target.checked };
                          setVariables(next);
                          setDirty(true);
                        }}
                        className="accent-[#F26B3A]"
                      />
                      required at run time
                    </label>
                  </div>
                ))}
                <Button
                  size="sm"
                  variant="secondary"
                  className="w-full"
                  onClick={() => {
                    setVariables([...variables, { key: `var${variables.length + 1}`, label: "New variable", default: "", required: false }]);
                    setDirty(true);
                  }}
                >
                  <Plus size={12} /> Add variable
                </Button>
              </div>
            ) : (
              <div className="space-y-3 p-3">
                <div>
                  <Label>Description</Label>
                  <Textarea value={description} onChange={(event) => { setDescription(event.target.value); setDirty(true); }} rows={3} className="text-[11px]" />
                </div>
                <div>
                  <Label>Tags</Label>
                  <div className="mb-1.5 flex flex-wrap gap-1">
                    {tags.map((tag) => (
                      <button key={tag} onClick={() => { setTags(tags.filter((item) => item !== tag)); setDirty(true); }} className="rounded-full bg-teal/5 px-2 py-0.5 text-[9px] font-semibold text-teal">
                        {tag} <X size={8} className="ml-0.5 inline" />
                      </button>
                    ))}
                  </div>
                  <div className="flex gap-1">
                    <Input value={tagInput} onChange={(event) => setTagInput(event.target.value)} onKeyDown={(event) => event.key === "Enter" && addTag()} placeholder="add tag" className="h-7 text-[10px]" />
                    <Button size="iconSm" variant="secondary" onClick={addTag}><Plus size={12} /></Button>
                  </div>
                </div>
                <div className="rounded-lg bg-surface-muted p-2 text-[9px] leading-relaxed text-muted">
                  <Info size={11} className="mb-1 inline" /> Changes autosave after 1.6 seconds when the graph is cleanly connected.
                </div>
              </div>
            )}
          </aside>
        ) : null}

        <div ref={wrapper} className="relative min-w-0 flex-1" onDrop={onDrop} onDragOver={(event) => event.preventDefault()}>
          <button
            onClick={() => setLeftOpen((value) => !value)}
            className="absolute left-2 top-2 z-10 flex h-7 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-[9px] font-semibold text-muted shadow-sm"
          >
            {leftOpen ? <ArrowLeft size={10} /> : <Plus size={10} />} palette
          </button>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={(changes) => { onNodesChange(changes); setDirty(true); }}
            onEdgesChange={(changes) => { onEdgesChange(changes); setDirty(true); }}
            onConnect={onConnect}
            onNodeClick={(_, node) => { setSelectedId(node.id); setSelectedEdgeId(null); setRightOpen(true); }}
            onEdgeClick={(_, edge) => { setSelectedEdgeId(edge.id); setSelectedId(null); setRightOpen(true); }}
            onPaneClick={() => { setSelectedId(null); setSelectedEdgeId(null); }}
            nodeTypes={nodeTypes}
            fitView
            minZoom={0.3}
            maxZoom={1.6}
            proOptions={{ hideAttribution: true }}
            defaultEdgeOptions={{ type: "smoothstep" }}
            style={{ background: "#F6F4EE" }}
          >
            <Background variant={BackgroundVariant.Dots} gap={18} size={1.4} color="#D8D2C6" />
            {/* Light canvas so the builder matches the console theme. */}
            <Controls showInteractive={false} />
            <MiniMap
              pannable
              zoomable
              nodeColor={(node) => nodeColor(((node.data as NodeData)?.nodeType as WFNodeType) ?? "command")}
              maskColor="rgba(247,246,242,0.72)"
              style={{ borderRadius: 12, border: "1px solid #E9E5DC" }}
            />
          </ReactFlow>
        </div>

        {rightOpen ? (
          <aside className="flex w-[280px] shrink-0 flex-col overflow-y-auto border-l border-line bg-surface">
            <div className="flex items-center justify-between border-b border-line px-3 py-2">
              <div className="flex items-center gap-1.5">
                <Settings2 size={12} className="text-muted" />
                <span className="text-[10px] font-bold uppercase tracking-[0.12em] text-muted">Node</span>
              </div>
              <button onClick={() => setRightOpen(false)} className="text-muted-soft hover:text-ink"><X size={13} /></button>
            </div>
            {selectedEdge ? (
              <div className="space-y-3 p-3">
                <div className="rounded-xl border border-line bg-surface-muted/60 p-2">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-muted">Edge</p>
                  <p className="text-[9px] text-muted-soft">{selectedEdge.source} → {selectedEdge.target}</p>
                </div>
                <div><Label>Label / branch</Label><Input value={String(selectedEdge.label ?? "")} onChange={(event) => patchEdge({ label: event.target.value })} placeholder="true, false, blue, default" className="font-mono text-[10px]" /></div>
                <div><Label>Condition</Label><Textarea value={String((selectedEdge.data as Record<string, unknown> | undefined)?.condition ?? "")} onChange={(event) => setEdges((current) => current.map((edge) => edge.id === selectedEdge.id ? { ...edge, data: { ...(edge.data ?? {}), condition: event.target.value } } : edge))} rows={3} className="font-mono text-[10px]" placeholder="last_exit_code == 0" /></div>
                <p className="text-[9px] text-muted">Switch and condition nodes follow edges whose label matches their branch.</p>
              </div>
            ) : selected && selectedType ? (
              <NodeProperties
                type={selectedType}
                data={selected.data as Record<string, unknown>}
                artifacts={artifacts.data ?? []}
                onChange={patchNode}
                onDelete={() => deleteNode(selected.id)}
              />
            ) : (
              <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
                <Settings2 size={22} className="text-muted-soft" />
                <p className="text-[11px] font-medium text-muted">Select a node to edit its properties.</p>
              </div>
            )}
          </aside>
        ) : (
          <button
            onClick={() => setRightOpen(true)}
            className="flex w-9 items-center justify-center border-l border-line bg-surface text-muted hover:text-ink"
            aria-label="Open properties"
          >
            <Settings2 size={14} />
          </button>
        )}
      </div>
    </div>
  );
}

function NodeProperties({
  type,
  data,
  artifacts,
  onChange,
  onDelete,
}: {
  type: WFNodeType;
  data: Record<string, unknown>;
  artifacts: { id: string; filename: string; size_bytes: number }[];
  onChange: (patch: Record<string, unknown>) => void;
  onDelete: () => void;
}) {
  const color = nodeColor(type);
  const TypeIcon = NODE_ICONS[type] ?? Zap;
  return (
    <div className="space-y-3 p-3">
      <div className="flex items-center gap-2 rounded-xl border border-line bg-surface-muted/60 p-2">
        <span className="flex h-8 w-8 items-center justify-center rounded-lg" style={{ background: `${color}18`, color }}>
          <TypeIcon size={14} />
        </span>
        <div>
          <p className="text-[10px] font-bold uppercase tracking-wider text-muted">{type.replaceAll("_", " ")}</p>
          <p className="text-[9px] text-muted-soft">Node {String(data.label ?? "")}</p>
        </div>
      </div>
      <div>
        <Label>Label</Label>
        <Input value={String(data.label ?? "")} onChange={(event) => onChange({ label: event.target.value })} className="text-[11px]" />
      </div>

      {type === "trigger" ? (
        <div>
          <Label>Description</Label>
          <Textarea value={String(data.description ?? "")} onChange={(event) => onChange({ description: event.target.value })} rows={3} className="text-[11px]" />
        </div>
      ) : null}

      {type === "note" ? (
        <div>
          <Label>Note</Label>
          <Textarea value={String(data.text ?? "")} onChange={(event) => onChange({ text: event.target.value })} rows={5} className="text-[11px]" />
        </div>
      ) : null}

      {type === "command" ? (
        <>
          <div>
            <Label>Command</Label>
            <Textarea value={String(data.command ?? "")} onChange={(event) => onChange({ command: event.target.value })} rows={4} className="font-mono text-[10px]" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Timeout (s)</Label><Input type="number" value={Number(data.timeout ?? 300)} onChange={(event) => onChange({ timeout: Number(event.target.value) })} className="text-[11px]" /></div>
            <div className="flex items-end"><ContinueToggle value={Boolean(data.continue_on_error)} onChange={(value) => onChange({ continue_on_error: value })} /></div>
          </div>
        </>
      ) : null}

      {type === "script" ? (
        <>
          <div>
            <Label>Bash script</Label>
            <Textarea value={String(data.script ?? "")} onChange={(event) => onChange({ script: event.target.value })} rows={8} className="font-mono text-[10px]" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Timeout (s)</Label><Input type="number" value={Number(data.timeout ?? 600)} onChange={(event) => onChange({ timeout: Number(event.target.value) })} className="text-[11px]" /></div>
            <div className="flex items-end"><ContinueToggle value={Boolean(data.continue_on_error)} onChange={(value) => onChange({ continue_on_error: value })} /></div>
          </div>
        </>
      ) : null}

      {type === "file_write" ? (
        <>
          <div><Label>Remote path</Label><Input value={String(data.remote_path ?? "")} onChange={(event) => onChange({ remote_path: event.target.value })} className="font-mono text-[10px]" /></div>
          <div><Label>Content</Label><Textarea value={String(data.content ?? "")} onChange={(event) => onChange({ content: event.target.value })} rows={8} className="font-mono text-[10px]" /></div>
          <div className="flex items-center justify-between rounded-lg border border-line px-2 py-1.5"><span className="text-[10px] text-muted">Use sudo</span><Switch checked={Boolean(data.sudo)} onCheckedChange={(value) => onChange({ sudo: value })} /></div>
        </>
      ) : null}

      {type === "file_upload" ? (
        <>
          <div>
            <Label>Artifact</Label>
            <Select value={String(data.local_file_id ?? "")} onChange={(event) => onChange({ local_file_id: event.target.value })} className="text-[10px]">
              <option value="">Select artifact…</option>
              {artifacts.map((artifact) => <option key={artifact.id} value={artifact.id}>{artifact.filename}</option>)}
            </Select>
          </div>
          <ArtifactUploader
            onUploaded={(artifact) => onChange({ local_file_id: artifact.id })}
          />
          <div><Label>Remote path</Label><Input value={String(data.remote_path ?? "")} onChange={(event) => onChange({ remote_path: event.target.value })} placeholder="default: tracked cwd" className="font-mono text-[10px]" /></div>
          <ExtractFields data={data} onChange={onChange} />
        </>
      ) : null}

      {type === "local_path_upload" ? (
        <>
          <div><Label>Local path</Label><Input value={String(data.local_path ?? "")} onChange={(event) => onChange({ local_path: event.target.value })} placeholder="C:\builds\app.tar.gz" className="font-mono text-[10px]" /></div>
          <div><Label>Remote path</Label><Input value={String(data.remote_path ?? "")} onChange={(event) => onChange({ remote_path: event.target.value })} className="font-mono text-[10px]" /></div>
          <ExtractFields data={data} onChange={onChange} />
        </>
      ) : null}

      {type === "local_build" ? (
        <>
          <div><Label>Local command</Label><Textarea value={String(data.command ?? "")} onChange={(event) => onChange({ command: event.target.value })} rows={4} className="font-mono text-[10px]" /></div>
          <div><Label>Working directory</Label><Input value={String(data.working_directory ?? "")} onChange={(event) => onChange({ working_directory: event.target.value })} className="font-mono text-[10px]" /></div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Timeout (s)</Label><Input type="number" value={Number(data.timeout ?? 300)} onChange={(event) => onChange({ timeout: Number(event.target.value) })} className="text-[11px]" /></div>
            <div className="flex items-end"><ContinueToggle value={Boolean(data.continue_on_error)} onChange={(value) => onChange({ continue_on_error: value })} /></div>
          </div>
        </>
      ) : null}

      {type === "variable" ? (
        <div className="grid grid-cols-2 gap-2">
          <div><Label>Key</Label><Input value={String(data.key ?? "")} onChange={(event) => onChange({ key: event.target.value })} className="font-mono text-[10px]" /></div>
          <div><Label>Value</Label><Input value={String(data.value ?? "")} onChange={(event) => onChange({ value: event.target.value })} className="text-[10px]" /></div>
        </div>
      ) : null}

      {type === "condition" ? (
        <>
          <div><Label>Condition</Label><Textarea value={String(data.condition ?? "")} onChange={(event) => onChange({ condition: event.target.value })} rows={3} className="font-mono text-[10px]" /></div>
          <div>
            <Label>On false</Label>
            <Select value={String(data.on_false ?? "stop")} onChange={(event) => onChange({ on_false: event.target.value })} className="text-[11px]">
              <option value="stop">Stop workflow</option>
              <option value="continue">Continue anyway</option>
              <option value="branch">Take the false branch</option>
            </Select>
          </div>
          <p className="text-[9px] leading-relaxed text-muted">Helpers: contains(a,b), matches(a,b), last_output, last_exit_code.</p>
        </>
      ) : null}

      {type === "validation" ? (
        <>
          <div>
            <Label>Mode</Label>
            <Select value={String(data.mode ?? "contains")} onChange={(event) => onChange({ mode: event.target.value })} className="text-[11px]">
              <option value="contains">Output contains</option>
              <option value="regex">Output matches regex</option>
              <option value="exit_code">Exit code equals</option>
            </Select>
          </div>
          <div><Label>Pattern</Label><Input value={String(data.pattern ?? "")} onChange={(event) => onChange({ pattern: event.target.value })} className="font-mono text-[10px]" /></div>
          <div><Label>Expected</Label><Input value={String(data.expect ?? "")} onChange={(event) => onChange({ expect: event.target.value })} className="text-[10px]" /></div>
          <div>
            <Label>On fail</Label>
            <Select value={String(data.on_fail ?? "stop")} onChange={(event) => onChange({ on_fail: event.target.value })} className="text-[11px]">
              <option value="stop">Stop workflow</option>
              <option value="continue">Continue anyway</option>
            </Select>
          </div>
        </>
      ) : null}

      {type === "delay" ? (
        <div><Label>Seconds</Label><Input type="number" value={Number(data.seconds ?? 5)} onChange={(event) => onChange({ seconds: Number(event.target.value) })} className="text-[11px]" /></div>
      ) : null}

      {type === "switch" ? (
        <>
          <div><Label>Expression</Label><Input value={String(data.expression ?? "")} onChange={(event) => onChange({ expression: event.target.value })} className="font-mono text-[10px]" /></div>
          <div><Label>Cases (JSON)</Label><Textarea value={JSON.stringify(data.cases ?? [], null, 2)} onChange={(event) => { try { onChange({ cases: JSON.parse(event.target.value) }); } catch { /* keep typing */ } }} rows={5} className="font-mono text-[10px]" /></div>
          <div><Label>Default label</Label><Input value={String(data.default ?? "default")} onChange={(event) => onChange({ default: event.target.value })} className="text-[10px]" /></div>
          <p className="text-[9px] text-muted">Outgoing edges use the case label as their edge label.</p>
        </>
      ) : null}

      {type === "loop" ? (
        <>
          <div><Label>Items (JSON array or list)</Label><Textarea value={String(data.items ?? "[]")} onChange={(event) => onChange({ items: event.target.value })} rows={4} className="font-mono text-[10px]" /></div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Item variable</Label><Input value={String(data.item_var ?? "item")} onChange={(event) => onChange({ item_var: event.target.value })} className="text-[10px]" /></div>
            <div><Label>Max parallel</Label><Input type="number" value={Number(data.max_parallel ?? 1)} onChange={(event) => onChange({ max_parallel: Number(event.target.value) })} className="text-[11px]" /></div>
          </div>
          <div className="flex items-center justify-between rounded-lg border border-line px-2 py-1.5"><span className="text-[10px] text-muted">Continue on item failure</span><Switch checked={Boolean(data.continue_on_error ?? true)} onCheckedChange={(value) => onChange({ continue_on_error: value })} /></div>
          <p className="text-[9px] text-muted">Add body nodes in the canvas and set their parent loop to this node id, or use data.steps.</p>
        </>
      ) : null}

      {type === "pool_loop" ? (
        <>
          <div><Label>Pool name or id</Label><Input value={String(data.pool ?? "")} onChange={(event) => onChange({ pool: event.target.value })} className="text-[10px]" /></div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Item variable</Label><Input value={String(data.item_var ?? "target")} onChange={(event) => onChange({ item_var: event.target.value })} className="text-[10px]" /></div>
            <div><Label>Max parallel</Label><Input type="number" value={Number(data.max_parallel ?? 1)} onChange={(event) => onChange({ max_parallel: Number(event.target.value) })} className="text-[11px]" /></div>
          </div>
          <p className="text-[9px] text-muted">Each pool member runs in its own connection context; failures stay isolated.</p>
        </>
      ) : null}

      {type === "subworkflow" ? (
        <>
          <div><Label>Workflow id</Label><Input value={String(data.workflow_id ?? "")} onChange={(event) => onChange({ workflow_id: event.target.value })} className="font-mono text-[10px]" /></div>
          <div><Label>Inputs (JSON)</Label><Textarea value={JSON.stringify(data.inputs ?? {}, null, 2)} onChange={(event) => { try { onChange({ inputs: JSON.parse(event.target.value) }); } catch { /* keep typing */ } }} rows={4} className="font-mono text-[10px]" /></div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Timeout (s)</Label><Input type="number" value={Number(data.timeout ?? 3600)} onChange={(event) => onChange({ timeout: Number(event.target.value) })} className="text-[11px]" /></div>
            <div className="flex items-end"><div className="flex w-full items-center justify-between rounded-lg border border-line px-2 py-1.5"><span className="text-[9.5px] text-muted">wait</span><Switch checked={Boolean(data.wait ?? true)} onCheckedChange={(value) => onChange({ wait: value })} /></div></div>
          </div>
        </>
      ) : null}

      {type === "approval" ? (
        <>
          <div><Label>Message</Label><Textarea value={String(data.message ?? "")} onChange={(event) => onChange({ message: event.target.value })} rows={3} className="text-[11px]" /></div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Assignee</Label><Input value={String(data.assignee ?? "")} onChange={(event) => onChange({ assignee: event.target.value })} className="text-[10px]" /></div>
            <div><Label>Timeout (s)</Label><Input type="number" value={Number(data.timeout ?? 86400)} onChange={(event) => onChange({ timeout: Number(event.target.value) })} className="text-[11px]" /></div>
          </div>
        </>
      ) : null}

      {type === "http" ? (
        <>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Method</Label><Select value={String(data.method ?? "GET")} onChange={(event) => onChange({ method: event.target.value })} className="text-[11px]"><option>GET</option><option>POST</option><option>PUT</option><option>PATCH</option><option>DELETE</option></Select></div>
            <div><Label>Auth profile</Label><Input value={String(data.auth_profile ?? "")} onChange={(event) => onChange({ auth_profile: event.target.value })} className="text-[10px]" /></div>
          </div>
          <div><Label>URL</Label><Input value={String(data.url ?? "")} onChange={(event) => onChange({ url: event.target.value })} className="font-mono text-[10px]" /></div>
          <div><Label>Headers (JSON)</Label><Textarea value={JSON.stringify(data.headers ?? {}, null, 2)} onChange={(event) => { try { onChange({ headers: JSON.parse(event.target.value) }); } catch { /* keep typing */ } }} rows={4} className="font-mono text-[10px]" /></div>
          <div><Label>Body</Label><Textarea value={String(data.body ?? "")} onChange={(event) => onChange({ body: event.target.value })} rows={4} className="font-mono text-[10px]" /></div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Expected status</Label><Input value={String(data.expect_status ?? "")} onChange={(event) => onChange({ expect_status: event.target.value })} className="text-[10px]" /></div>
            <div><Label>Timeout (s)</Label><Input type="number" value={Number(data.timeout ?? 30)} onChange={(event) => onChange({ timeout: Number(event.target.value) })} className="text-[11px]" /></div>
          </div>
        </>
      ) : null}

      {type === "database_query" ? (
        <>
          <div><Label>DSN</Label><Input value={String(data.dsn ?? "")} onChange={(event) => onChange({ dsn: event.target.value })} className="font-mono text-[10px]" /></div>
          <div><Label>Read-only query</Label><Textarea value={String(data.query ?? "")} onChange={(event) => onChange({ query: event.target.value })} rows={5} className="font-mono text-[10px]" /></div>
          <div><Label>Max rows</Label><Input type="number" value={Number(data.max_rows ?? 200)} onChange={(event) => onChange({ max_rows: Number(event.target.value) })} className="text-[11px]" /></div>
        </>
      ) : null}

      {type === "notification" ? (
        <>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Channel</Label><Select value={String(data.channel ?? "webhook")} onChange={(event) => onChange({ channel: event.target.value })} className="text-[11px]"><option>webhook</option><option>slack</option><option>discord</option><option>teams</option><option>email</option></Select></div>
            <div><Label>Target</Label><Input value={String(data.target ?? "")} onChange={(event) => onChange({ target: event.target.value })} className="text-[10px]" /></div>
          </div>
          <div><Label>Message</Label><Textarea value={String(data.message ?? "")} onChange={(event) => onChange({ message: event.target.value })} rows={3} className="text-[11px]" /></div>
          <div><Label>Email subject</Label><Input value={String(data.subject ?? "")} onChange={(event) => onChange({ subject: event.target.value })} className="text-[10px]" /></div>
        </>
      ) : null}

      {type === "wait" ? (
        <>
          <div><Label>Mode</Label><Select value={String(data.mode ?? "command")} onChange={(event) => onChange({ mode: event.target.value })} className="text-[11px]"><option value="command">Command</option><option value="expression">Expression</option><option value="http">HTTP</option></Select></div>
          <div><Label>Command / expression / URL</Label><Textarea value={String(data.command ?? data.expression ?? data.url ?? "")} onChange={(event) => onChange(data.mode === "expression" ? { expression: event.target.value } : data.mode === "http" ? { url: event.target.value } : { command: event.target.value })} rows={3} className="font-mono text-[10px]" /></div>
          <div><Label>Expected output</Label><Input value={String(data.expect ?? "")} onChange={(event) => onChange({ expect: event.target.value })} className="text-[10px]" /></div>
          <div className="grid grid-cols-2 gap-2">
            <div><Label>Interval (s)</Label><Input type="number" value={Number(data.interval ?? 5)} onChange={(event) => onChange({ interval: Number(event.target.value) })} className="text-[11px]" /></div>
            <div><Label>Timeout (s)</Label><Input type="number" value={Number(data.timeout ?? 300)} onChange={(event) => onChange({ timeout: Number(event.target.value) })} className="text-[11px]" /></div>
          </div>
        </>
      ) : null}

      {type === "artifact" ? (
        <>
          <div><Label>Remote path</Label><Input value={String(data.remote_path ?? "")} onChange={(event) => onChange({ remote_path: event.target.value })} className="font-mono text-[10px]" /></div>
          <div><Label>Artifact name</Label><Input value={String(data.name ?? "")} onChange={(event) => onChange({ name: event.target.value })} className="text-[10px]" /></div>
        </>
      ) : null}

      {type === "compensation" ? (
        <>
          <div><Label>Compensation for node</Label><Input value={String(data.compensation_for ?? "")} onChange={(event) => onChange({ compensation_for: event.target.value })} className="text-[10px]" /></div>
          <div><Label>Rollback command</Label><Textarea value={String(data.command ?? "")} onChange={(event) => onChange({ command: event.target.value })} rows={4} className="font-mono text-[10px]" /></div>
        </>
      ) : null}

      <div className="rounded-xl border border-line bg-surface-muted/40 p-2.5">
        <p className="mb-2 text-[9px] font-bold uppercase tracking-[0.14em] text-muted">Composition</p>
        <div><Label>Parent loop id</Label><Input value={String(data.parent_loop ?? "")} onChange={(event) => onChange({ parent_loop: event.target.value || undefined })} placeholder="loop node id" className="font-mono text-[10px]" /></div>
        <p className="mt-1 text-[9px] text-muted">Set this to run the node inside a For each or Pool loop.</p>
      </div>

      <div className="rounded-xl border border-line bg-surface-muted/40 p-2.5">
        <p className="mb-2 text-[9px] font-bold uppercase tracking-[0.14em] text-muted">Reliability</p>
        <div className="grid grid-cols-2 gap-2">
          <div><Label>Retries</Label><Input type="number" value={Number((data.retry as Record<string, unknown> | undefined)?.attempts ?? 1)} onChange={(event) => onChange({ retry: { ...(data.retry as Record<string, unknown> | undefined), attempts: Number(event.target.value) } })} className="text-[11px]" /></div>
          <div><Label>Backoff (s)</Label><Input type="number" value={Number((data.retry as Record<string, unknown> | undefined)?.base_delay ?? 2)} onChange={(event) => onChange({ retry: { ...(data.retry as Record<string, unknown> | undefined), base_delay: Number(event.target.value) } })} className="text-[11px]" /></div>
          <div><Label>Node timeout (s)</Label><Input type="number" value={Number(data.node_timeout ?? 0)} onChange={(event) => onChange({ node_timeout: Number(event.target.value) })} className="text-[11px]" /></div>
          <div><Label>Rollback command</Label><Input value={String(data.rollback ?? "")} onChange={(event) => onChange({ rollback: event.target.value })} className="text-[10px]" /></div>
        </div>
      </div>

      <div className="border-t border-line pt-3">
        <Button variant="outlineDanger" size="sm" className="w-full" onClick={onDelete}>
          <Trash2 size={12} /> Delete node
        </Button>
      </div>
    </div>
  );
}

function ContinueToggle({ value, onChange }: { value: boolean; onChange: (value: boolean) => void }) {
  return (
    <div className="flex w-full items-center justify-between rounded-lg border border-line px-2 py-1.5">
      <span className="text-[9.5px] text-muted">continue</span>
      <Switch checked={value} onCheckedChange={onChange} />
    </div>
  );
}

function ArtifactUploader({ onUploaded }: { onUploaded: (artifact: { id: string; filename: string }) => void }) {
  const client = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const data = new FormData();
      data.append("file", file);
      return apiUpload<{ id: string; filename: string }>("/api/v1/artifacts", data);
    },
    onSuccess: (artifact) => {
      toast.success("Artifact uploaded", { description: artifact.filename });
      client.invalidateQueries({ queryKey: ["artifacts"] });
      onUploaded(artifact);
    },
    onError: (error) => toast.error("Artifact upload failed", { description: errorMessage(error) }),
  });
  return (
    <>
      <input
        ref={inputRef}
        type="file"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) upload.mutate(file);
        }}
      />
      <Button
        size="sm"
        variant="secondary"
        className="w-full"
        loading={upload.isPending}
        onClick={() => inputRef.current?.click()}
      >
        <Upload size={12} /> Upload new artifact
      </Button>
    </>
  );
}

function ExtractFields({ data, onChange }: { data: Record<string, unknown>; onChange: (patch: Record<string, unknown>) => void }) {
  return (
    <>
      <div className="flex items-center justify-between rounded-lg border border-line px-2 py-1.5">
        <span className="text-[10px] text-muted">Extract archive</span>
        <Switch checked={Boolean(data.extract)} onCheckedChange={(value) => onChange({ extract: value })} />
      </div>
      {data.extract ? (
        <div><Label>Extract to</Label><Input value={String(data.extract_to ?? "")} onChange={(event) => onChange({ extract_to: event.target.value })} placeholder="default: remote directory" className="font-mono text-[10px]" /></div>
      ) : null}
    </>
  );
}
