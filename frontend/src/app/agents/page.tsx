"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  Bot,
  Check,
  Clock3,
  Copy,
  KeyRound,
  MoreHorizontal,
  Plus,
  RefreshCw,
  RotateCw,
  ShieldOff,
  Sparkles,
  Trash2,
  UserRound,
  Waypoints,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardBody } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { CopyButton } from "@/components/ui/copy-button";
import { Dropdown, DropdownItem, DropdownLabel, DropdownSeparator } from "@/components/ui/dropdown";
import { CardGridSkeleton } from "@/components/ui/skeleton";
import { useAgentMeta, useAgents } from "@/lib/queries";
import { apiDelete, apiPatch, apiPost } from "@/lib/api";
import { cn, errorMessage, relative } from "@/lib/utils";
import type { Agent, AgentProfile } from "@/types";

const SCOPES = [
  { id: "servers:read", label: "List servers" },
  { id: "access:request", label: "Request access" },
  { id: "leases:claim", label: "Claim leases" },
  { id: "leases:release", label: "Release leases" },
  { id: "leases:observe", label: "Observe with shared leases" },
  { id: "leases:queue", label: "Use wait queue" },
  { id: "leases:reserve", label: "Reserve windows" },
  { id: "leases:handoff", label: "Hand off leases" },
  { id: "leases:break_glass", label: "Break-glass leases" },
  { id: "leases:analytics", label: "Lease analytics" },
  { id: "commands:execute", label: "Execute commands" },
  { id: "files:read", label: "Read files" },
  { id: "files:upload", label: "Upload files" },
  { id: "logs:read", label: "Read own audit" },
  { id: "stats:read", label: "Read stats" },
  { id: "terminal:input", label: "Send terminal input" },
  { id: "services:read", label: "Inspect services" },
  { id: "services:manage", label: "Manage services" },
  { id: "tunnels:manage", label: "Manage tunnels" },
  { id: "approvals:request", label: "Request approval" },
  { id: "approvals:auto", label: "Auto-approve risky actions" },
  { id: "context:write", label: "Write context" },
  { id: "diagnostics:read", label: "Run diagnostics" },
  { id: "federation:call", label: "Call peer gateways" },
  { id: "federation:mutate", label: "Mutate peer gateways" },
];

const ALL_SCOPES = SCOPES.map((scope) => scope.id);

const PROFILES: { id: AgentProfile; label: string; hint: string }[] = [
  { id: "observer", label: "Observer", hint: "Read-only visibility" },
  { id: "operator", label: "Operator", hint: "Default working profile" },
  { id: "deployer", label: "Deployer", hint: "Files, commands, services" },
  { id: "incident_responder", label: "Incident responder", hint: "Diagnose and stabilise" },
  { id: "custom", label: "Custom", hint: "Choose scopes yourself" },
];

export default function AgentsPage() {
  const client = useQueryClient();
  const agents = useAgents();
  const meta = useAgentMeta();
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [expires, setExpires] = useState<string>("");
  const [scopes, setScopes] = useState<string[]>(ALL_SCOPES);
  const [profile, setProfile] = useState<AgentProfile>("operator");
  const [approvalMode, setApprovalMode] = useState<"review" | "auto">("review");
  const [concurrency, setConcurrency] = useState("4");
  const [outputBudget, setOutputBudget] = useState("");
  const [team, setTeam] = useState("");
  const [maxActive, setMaxActive] = useState("");
  const [maxQueued, setMaxQueued] = useState("");
  const [revealed, setRevealed] = useState<Agent | null>(null);
  const [revoking, setRevoking] = useState<Agent | null>(null);
  const [deleting, setDeleting] = useState<Agent | null>(null);
  const [editing, setEditing] = useState<Agent | null>(null);
  const [editProfile, setEditProfile] = useState<AgentProfile>("operator");
  const [editApproval, setEditApproval] = useState<"review" | "auto">("review");
  const [editConcurrency, setEditConcurrency] = useState("4");
  const [editOutput, setEditOutput] = useState("");
  const [editTeam, setEditTeam] = useState("");
  const [editMaxActive, setEditMaxActive] = useState("");
  const [editMaxQueued, setEditMaxQueued] = useState("");
  const bootQuery = useRef(false);

  useEffect(() => {
    if (bootQuery.current) return;
    bootQuery.current = true;
    if (new URLSearchParams(window.location.search).get("new") === "1") setCreateOpen(true);
  }, []);

  const create = useMutation({
    mutationFn: () =>
      apiPost<Agent>("/api/v1/agents", {
        name,
        description: description || null,
        expires_in_days: expires ? Number(expires) : null,
        scopes: profile === "custom" ? scopes : undefined,
        profile,
        approval_mode: approvalMode,
        max_concurrent_calls: Number(concurrency) || 4,
        max_output_bytes: outputBudget ? Number(outputBudget) : null,
        team: team || null,
        max_active_leases: maxActive ? Number(maxActive) : null,
        max_queued_leases: maxQueued ? Number(maxQueued) : null,
      }),
    onSuccess: (agent) => {
      setRevealed(agent);
      setCreateOpen(false);
      setName("");
      setDescription("");
      setExpires("");
      setScopes(ALL_SCOPES);
      setProfile("operator");
      setApprovalMode("review");
      setConcurrency("4");
      setOutputBudget("");
      setTeam("");
      setMaxActive("");
      setMaxQueued("");
      client.invalidateQueries({ queryKey: ["agents"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      toast.success("Agent created", { description: "Copy the key now. It is shown only once." });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const updatePolicy = useMutation({
    mutationFn: () =>
      apiPatch<Agent>(`/api/v1/agents/${editing?.id}`, {
        profile: editProfile,
        approval_mode: editApproval,
        max_concurrent_calls: Number(editConcurrency) || 4,
        max_output_bytes: editOutput ? Number(editOutput) : null,
        team: editTeam || null,
        max_active_leases: editMaxActive ? Number(editMaxActive) : null,
        max_queued_leases: editMaxQueued ? Number(editMaxQueued) : null,
      }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["agents"] });
      setEditing(null);
      toast.success("Agent policy updated");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  function chooseProfile(next: AgentProfile) {
    setProfile(next);
    const bundle = meta.data?.profiles?.[next]?.scopes;
    if (next !== "custom" && bundle) setScopes(bundle);
  }

  function openPolicy(agent: Agent) {
    setEditing(agent);
    setEditProfile(agent.profile ?? "operator");
    setEditApproval(agent.approval_mode ?? "review");
    setEditConcurrency(String(agent.max_concurrent_calls ?? 4));
    setEditOutput(agent.max_output_bytes ? String(agent.max_output_bytes) : "");
    setEditTeam(agent.team ?? "");
    setEditMaxActive(agent.max_active_leases ? String(agent.max_active_leases) : "");
    setEditMaxQueued(agent.max_queued_leases ? String(agent.max_queued_leases) : "");
  }

  const rotate = useMutation({
    mutationFn: (agent: Agent) => apiPost<Agent>(`/api/v1/agents/${agent.id}/rotate`),
    onSuccess: (agent) => {
      setRevealed(agent);
      client.invalidateQueries({ queryKey: ["agents"] });
      toast.success("Key rotated", { description: "The previous key is now invalid." });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const revoke = useMutation({
    mutationFn: (agent: Agent) => apiPost(`/api/v1/agents/${agent.id}/revoke`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["agents"] });
      client.invalidateQueries({ queryKey: ["leases"] });
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      setRevoking(null);
      toast.success("Agent revoked", { description: "Its active leases were revoked too." });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const remove = useMutation({
    mutationFn: (agent: Agent) => apiDelete(`/api/v1/agents/${agent.id}`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["agents"] });
      setDeleting(null);
      toast.success("Agent deleted");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const rows = agents.data ?? [];
  const active = rows.filter((agent) => agent.status === "ACTIVE");

  function toggleScope(scope: string) {
    setScopes((current) =>
      current.includes(scope) ? current.filter((item) => item !== scope) : [...current, scope],
    );
  }

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-violet" />
            Agent identities
          </>
        }
        title="Agents"
        description="Named API keys for OpenCode, Claude Code, Cursor, and any MCP client."
        meta={
          <>
            <Badge tone="mint" dot>{active.length} active</Badge>
            <Badge tone="muted">{rows.filter((agent) => agent.status !== "ACTIVE").length} revoked</Badge>
            <Link href="/connect" className="text-[10.5px] font-semibold text-coral hover:underline">
              <Waypoints size={11} className="mr-1 inline" /> Connect a client
            </Link>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => agents.refetch()}>
              <RefreshCw size={14} className={agents.isFetching ? "animate-spin" : ""} />
              Refresh
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus size={14} /> New agent
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        {agents.isError ? <InlineError title="Could not load agents" message={String(agents.error)} /> : null}

        {agents.isLoading ? (
          <CardGridSkeleton count={6} />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<Bot size={22} />}
            title="No agent keys yet"
            description="Create a named key for each agent or workstation. Keys are hashed at rest and can be revoked instantly."
            action={<Button onClick={() => setCreateOpen(true)}><Plus size={14} /> Create first agent</Button>}
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {rows.map((agent) => {
              const revoked = agent.status !== "ACTIVE";
              return (
                <Card key={agent.id} className={cn("card-hover overflow-hidden", revoked && "opacity-70")}>
                  <div className="p-5">
                    <div className="flex items-start gap-3">
                      <div className={cn(
                        "flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl text-[12px] font-bold",
                        revoked ? "bg-[#F1EEE7] text-muted" : "bg-teal text-white",
                      )}>
                        {agent.name.slice(0, 2).toUpperCase()}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <h3 className="truncate text-[13.5px] font-bold text-ink">{agent.name}</h3>
                          <StatusBadge status={agent.status} />
                        </div>
                        <p className="truncate font-mono text-[10px] text-muted">{agent.key_prefix}••••••••</p>
                        <p className="mt-0.5 line-clamp-1 text-[10.5px] text-muted-soft">
                          {agent.description || "No description"}
                        </p>
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          <Badge tone="teal">{agent.profile ?? "operator"}</Badge>
                          <Badge tone={agent.approval_mode === "auto" ? "amber" : "muted"}>
                            {agent.approval_mode === "auto" ? "auto-approve" : "review"}
                          </Badge>
                          <Badge tone="muted">{agent.max_concurrent_calls ?? 4} concurrent</Badge>
                          {agent.team ? <Badge tone="violet">{agent.team}</Badge> : null}
                          {agent.max_active_leases ? (
                            <Badge tone="amber">{agent.max_active_leases} lease cap</Badge>
                          ) : null}
                        </div>
                      </div>
                      <Dropdown
                        trigger={
                          <button className="flex h-8 w-8 items-center justify-center rounded-lg text-muted-soft hover:bg-surface-muted hover:text-ink">
                            <MoreHorizontal size={16} />
                          </button>
                        }
                      >
                        <DropdownLabel>Key</DropdownLabel>
                        <DropdownItem onSelect={() => rotate.mutate(agent)} disabled={revoked}>
                          <RotateCw size={14} /> Rotate key
                        </DropdownItem>
                        <DropdownItem onSelect={() => setRevealed({ ...agent, api_key: undefined })} disabled={revoked}>
                          <KeyRound size={14} /> View prefix
                        </DropdownItem>
                        <DropdownSeparator />
                        <DropdownLabel>Access</DropdownLabel>
                        <DropdownItem onSelect={() => openPolicy(agent)} disabled={revoked}>
                          <ShieldOff size={14} /> Edit policy
                        </DropdownItem>
                        <DropdownItem danger onSelect={() => setRevoking(agent)} disabled={revoked}>
                          <ShieldOff size={14} /> Revoke agent
                        </DropdownItem>
                        <DropdownItem danger onSelect={() => setDeleting(agent)}>
                          <Trash2 size={14} /> Delete record
                        </DropdownItem>
                      </Dropdown>
                    </div>

                    <div className="mt-4 grid grid-cols-3 gap-2">
                      <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                        <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Requests</p>
                        <p className="mt-0.5 text-[12px] font-bold text-ink tabular">{agent.request_count}</p>
                      </div>
                      <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                        <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Last seen</p>
                        <p className="mt-0.5 truncate text-[10.5px] font-bold text-ink">{agent.last_seen_at ? relative(agent.last_seen_at) : "never"}</p>
                      </div>
                      <div className="rounded-xl border border-line bg-surface-muted/60 p-2.5">
                        <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Lease</p>
                        <p className="mt-0.5 truncate text-[10.5px] font-bold text-ink">{agent.active_lease ? "active" : "—"}</p>
                      </div>
                    </div>

                    {agent.active_lease ? (
                      <div className="mt-2 flex items-center gap-2 rounded-lg bg-coral-50 px-2.5 py-1.5 text-[10px] font-medium text-coral-700">
                        <ShieldOff size={11} /> holds a lease · expires {relative(agent.active_lease.expires_at)}
                      </div>
                    ) : null}

                    <div className="mt-3 flex gap-2">
                      <Button size="sm" variant="secondary" className="flex-1" onClick={() => rotate.mutate(agent)} disabled={revoked}>
                        <RotateCw size={13} /> Rotate
                      </Button>
                      <Link href="/connect" className="flex-1">
                        <Button size="sm" variant="soft" className="w-full">
                          <Sparkles size={13} /> Connect
                        </Button>
                      </Link>
                    </div>
                  </div>
                  <div className="h-1 bg-[#F3F0E9]">
                    <div className={cn("h-full", revoked ? "w-1/4 bg-danger" : "w-full bg-mint")} />
                  </div>
                </Card>
              );
            })}
          </div>
        )}

        <Card className="border-violet/15 bg-violet/5 p-4">
          <div className="flex items-start gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-violet/10 text-violet">
              <AlertTriangle size={15} />
            </div>
            <div>
              <p className="text-[12px] font-semibold text-ink">Keys are shown once</p>
              <p className="mt-1 max-w-3xl text-[11.5px] leading-relaxed text-muted">
                ServerMind stores only a SHA-256 hash and a short display prefix. Rotation invalidates
                the old key immediately. Revocation also invalidates every active lease owned by the agent.
              </p>
            </div>
          </div>
        </Card>
      </div>

      <Modal
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="Create an agent key"
        description="Use a name that identifies the client or workstation, not a shared team key."
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button onClick={() => create.mutate()} loading={create.isPending} disabled={!name.trim()}>
              <KeyRound size={14} /> Create key
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Agent name" required>
            <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="opencode-laptop" />
          </Field>
          <Field label="Description" hint="optional">
            <Textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={2} placeholder="What this agent is used for." />
          </Field>
          <Field label="Expires in days" hint="blank = no expiry">
            <Input type="number" value={expires} onChange={(event) => setExpires(event.target.value)} placeholder="90" />
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Role profile" hint="bundled scopes">
              <Select value={profile} onChange={(event) => chooseProfile(event.target.value as AgentProfile)}>
                {PROFILES.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label} — {item.hint}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Approval mode" hint="auto skips review">
              <Select value={approvalMode} onChange={(event) => setApprovalMode(event.target.value as "review" | "auto")}>
                <option value="review">Review risky actions</option>
                <option value="auto">Auto-approve risky actions</option>
              </Select>
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Concurrent calls" hint="1–64">
              <Input type="number" min={1} max={64} value={concurrency} onChange={(event) => setConcurrency(event.target.value)} />
            </Field>
            <Field label="Output budget (bytes)" hint="blank = server default">
              <Input type="number" min={1024} value={outputBudget} onChange={(event) => setOutputBudget(event.target.value)} placeholder="1000000" />
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Team" hint="optional">
              <Input value={team} onChange={(event) => setTeam(event.target.value)} placeholder="platform" />
            </Field>
            <Field label="Max active leases" hint="blank = unlimited">
              <Input type="number" min={1} value={maxActive} onChange={(event) => setMaxActive(event.target.value)} placeholder="unlimited" />
            </Field>
            <Field label="Max queued" hint="blank = unlimited">
              <Input type="number" min={1} value={maxQueued} onChange={(event) => setMaxQueued(event.target.value)} placeholder="unlimited" />
            </Field>
          </div>
          {profile === "custom" ? (
            <div>
              <p className="mb-2 text-[11.5px] font-semibold text-ink-soft">Scopes</p>
              <div className="flex max-h-40 flex-wrap gap-1.5 overflow-y-auto rounded-xl border border-line p-2">
                {SCOPES.map((scope) => {
                  const selected = scopes.includes(scope.id);
                  return (
                    <button
                      key={scope.id}
                      onClick={() => toggleScope(scope.id)}
                      className={cn(
                        "inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[10px] font-semibold transition-colors",
                        selected ? "border-teal/20 bg-teal/5 text-teal" : "border-line bg-surface text-muted",
                      )}
                    >
                      {selected ? <Check size={10} /> : null}
                      {scope.label}
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-line bg-surface-muted/60 p-3">
              <p className="text-[10px] font-bold uppercase tracking-wider text-muted">Profile preset</p>
              <p className="mt-1 text-[11px] leading-relaxed text-muted">
                {meta.data?.profiles?.[profile]?.description ?? PROFILES.find((item) => item.id === profile)?.hint}
                {" "}Use the Custom profile if you need a hand-picked scope set.
              </p>
            </div>
          )}
        </div>
      </Modal>

      <Modal
        open={Boolean(editing)}
        onOpenChange={(open) => !open && setEditing(null)}
        title={`Policy for ${editing?.name ?? "agent"}`}
        description="Profiles change the scope bundle. Approval mode controls whether risky actions wait for you."
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditing(null)}>Cancel</Button>
            <Button onClick={() => updatePolicy.mutate()} loading={updatePolicy.isPending}>
              <Check size={14} /> Save policy
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Role profile">
            <Select value={editProfile} onChange={(event) => setEditProfile(event.target.value as AgentProfile)}>
              {PROFILES.filter((item) => item.id !== "custom").map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label} — {item.hint}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Approval mode">
            <Select value={editApproval} onChange={(event) => setEditApproval(event.target.value as "review" | "auto")}>
              <option value="review">Review risky actions</option>
              <option value="auto">Auto-approve risky actions</option>
            </Select>
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Concurrent calls">
              <Input type="number" min={1} max={64} value={editConcurrency} onChange={(event) => setEditConcurrency(event.target.value)} />
            </Field>
            <Field label="Output budget (bytes)" hint="blank = default">
              <Input type="number" min={1024} value={editOutput} onChange={(event) => setEditOutput(event.target.value)} placeholder="1000000" />
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Team" hint="team quotas apply">
              <Input value={editTeam} onChange={(event) => setEditTeam(event.target.value)} placeholder="platform" />
            </Field>
            <Field label="Max active leases" hint="blank = unlimited">
              <Input type="number" min={1} value={editMaxActive} onChange={(event) => setEditMaxActive(event.target.value)} placeholder="unlimited" />
            </Field>
            <Field label="Max queued" hint="blank = unlimited">
              <Input type="number" min={1} value={editMaxQueued} onChange={(event) => setEditMaxQueued(event.target.value)} placeholder="unlimited" />
            </Field>
          </div>
          <div className="rounded-xl border border-amber/20 bg-amber/5 p-3 text-[10.5px] leading-relaxed text-[#7A4F0D]">
            Auto-approval is equivalent to granting this key the <code className="font-mono">approvals:auto</code> scope.
            Use it only for agents you trust to act without a second pair of eyes.
          </div>
        </div>
      </Modal>

      <Modal
        open={Boolean(revealed)}
        onOpenChange={(open) => !open && setRevealed(null)}
        title={revealed?.api_key ? "Copy this agent key now" : "Agent key prefix"}
        description={
          revealed?.api_key
            ? "This is the only time the full key is visible. Store it in your client configuration."
            : "The full key is not recoverable. Rotate to issue a new one."
        }
        size="md"
        footer={
          <Button variant="secondary" onClick={() => setRevealed(null)}>Done</Button>
        }
      >
        {revealed ? (
          <div className="space-y-4">
            <div className="rounded-xl border border-coral/20 bg-coral-50/60 p-3">
              <p className="text-[10px] font-bold uppercase tracking-wider text-coral-700">Agent</p>
              <p className="mt-0.5 text-[13px] font-semibold text-ink">{revealed.name}</p>
            </div>
            {revealed.api_key ? (
              <>
                <div className="rounded-xl border border-line bg-[#101720] p-4">
                  <p className="mb-2 text-[9px] font-bold uppercase tracking-[0.16em] text-white/40">API key</p>
                  <code className="block break-all font-mono text-[12px] leading-relaxed text-[#8BE2B1]">{revealed.api_key}</code>
                </div>
                <div className="flex flex-wrap gap-2">
                  <CopyButton value={revealed.api_key} label="Copy key" variant="dark" size="md" />
                  <CopyButton
                    value={`servermind-mcp --api-key ${revealed.api_key}`}
                    label="Copy stdio command"
                    variant="secondary"
                    size="md"
                  />
                </div>
                <div className="rounded-xl border border-line bg-surface-muted/60 p-3">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-muted">HTTP header</p>
                  <code className="mt-1 block break-all font-mono text-[10.5px] text-ink-soft">
                    Authorization: Bearer {revealed.api_key}
                  </code>
                </div>
              </>
            ) : (
              <div className="rounded-xl border border-line bg-surface-muted p-4 font-mono text-[12px] text-ink-soft">
                {revealed.key_prefix}••••••••••••
              </div>
            )}
            <div className="flex items-start gap-2 rounded-xl bg-amber/10 p-3 text-[10.5px] leading-relaxed text-[#7A4F0D]">
              <AlertTriangle size={13} className="mt-0.5 shrink-0" />
              Treat this key like a password. Anyone with it can claim available servers within its scopes.
            </div>
          </div>
        ) : null}
      </Modal>

      <ConfirmDialog
        open={Boolean(revoking)}
        onOpenChange={(open) => !open && setRevoking(null)}
        title={`Revoke ${revoking?.name}?`}
        description="The key stops working immediately and every active lease it owns is revoked."
        confirmLabel="Revoke agent"
        danger
        loading={revoke.isPending}
        onConfirm={() => revoking && revoke.mutate(revoking)}
      />

      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={`Delete ${deleting?.name}?`}
        description="This removes the agent record. Revoke it first if it still holds leases."
        confirmLabel="Delete record"
        danger
        loading={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting)}
      />
    </div>
  );
}
