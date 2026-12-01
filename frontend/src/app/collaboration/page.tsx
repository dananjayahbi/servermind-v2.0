"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ClipboardCheck,
  Clock3,
  Handshake,
  Link2,
  MessageSquare,
  Plus,
  RadioTower,
  ShieldCheck,
  StickyNote,
  Trash2,
  Users,
} from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { CopyButton } from "@/components/ui/copy-button";
import { ListSkeleton } from "@/components/ui/skeleton";
import { apiDelete, apiGet, apiPost } from "@/lib/api";
import { errorMessage, relative } from "@/lib/utils";
import type {
  AuditReview,
  CollaborationComment,
  HandoffNote,
  IncidentChannel,
  OnCallSchedule,
  Postmortem,
  PostmortemTemplate,
  ShareLink,
  TeamWorkspace,
} from "@/types";

const TABS = [
  { value: "board", label: "Comments & handoffs" },
  { value: "shares", label: "Share links" },
  { value: "oncall", label: "On-call" },
  { value: "incidents", label: "Incidents" },
  { value: "teams", label: "Teams" },
  { value: "reviews", label: "Audit review" },
  { value: "postmortems", label: "Postmortems" },
];

export default function CollaborationPage() {
  const [tab, setTab] = useState("board");
  const [comments, setComments] = useState<CollaborationComment[]>([]);
  const [handoffs, setHandoffs] = useState<HandoffNote[]>([]);
  const [presence, setPresence] = useState<Record<string, unknown>[]>([]);
  const [shares, setShares] = useState<ShareLink[]>([]);
  const [schedules, setSchedules] = useState<OnCallSchedule[]>([]);
  const [current, setCurrent] = useState<Record<string, unknown>[]>([]);
  const [incidents, setIncidents] = useState<IncidentChannel[]>([]);
  const [teams, setTeams] = useState<TeamWorkspace[]>([]);
  const [reviews, setReviews] = useState<AuditReview[]>([]);
  const [templates, setTemplates] = useState<PostmortemTemplate[]>([]);
  const [postmortems, setPostmortems] = useState<Postmortem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [entity, setEntity] = useState({ type: "run", id: "", body: "" });
  const [handoff, setHandoff] = useState({ scope_type: "plane", scope_id: "", body: "" });
  const [share, setShare] = useState({ scope_type: "run", scope_id: "", ttl_seconds: 86400 });
  const [schedule, setSchedule] = useState({ name: "", members: "", rotation_hours: 24 });
  const [incident, setIncident] = useState({ name: "", linked_type: "run", linked_id: "" });
  const [team, setTeam] = useState({ name: "", members: "" });
  const [review, setReview] = useState({ name: "" });
  const [postmortem, setPostmortem] = useState({ title: "", correlation_id: "", content: "" });

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      if (tab === "board") {
        const [c, h, p] = await Promise.all([
          entity.id
            ? apiGet<CollaborationComment[]>(
                `/api/v1/collaboration/comments?entity_type=${encodeURIComponent(entity.type)}&entity_id=${encodeURIComponent(entity.id)}`,
              )
            : Promise.resolve([]),
          apiGet<HandoffNote[]>("/api/v1/collaboration/handoffs"),
          apiGet<Record<string, unknown>[]>("/api/v1/collaboration/presence"),
        ]);
        setComments(c);
        setHandoffs(h);
        setPresence(p);
      }
      if (tab === "shares") setShares(await apiGet("/api/v1/collaboration/shares"));
      if (tab === "oncall") {
        setSchedules(await apiGet("/api/v1/collaboration/oncall"));
        setCurrent(await apiGet("/api/v1/collaboration/oncall/current"));
      }
      if (tab === "incidents") setIncidents(await apiGet("/api/v1/collaboration/incidents"));
      if (tab === "teams") setTeams(await apiGet("/api/v1/collaboration/teams"));
      if (tab === "reviews") setReviews(await apiGet("/api/v1/collaboration/reviews"));
      if (tab === "postmortems") {
        setTemplates(await apiGet("/api/v1/collaboration/postmortem-templates"));
        setPostmortems(await apiGet("/api/v1/collaboration/postmortems"));
      }
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  const act = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await load();
      toast.success("Collaboration updated");
    } catch (err) {
      toast.error("Action failed", { description: errorMessage(err) });
    }
  };

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Team surface"
        title="Collaboration"
        description="Keep context on the evidence: comments, handoffs, scoped shares, on-call, incident threads, team workspaces, audit sign-off, and postmortems."
        meta={
          <>
            <Badge tone="teal">{handoffs.length} handoffs</Badge>
            <Badge tone="muted">{incidents.filter((item) => item.status === "OPEN").length} open incidents</Badge>
            <Badge tone="mint">{current[0] ? `on-call · ${String(current[0].current)}` : "no rotation"}</Badge>
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />
        {error ? <InlineError message={error} /> : null}

        {tab === "board" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<MessageSquare size={16} />} title="Comments" subtitle="Attach context to a run, release, incident, or session." />
              <CardBody className="space-y-2 pt-4">
                <div className="grid gap-2 sm:grid-cols-2">
                  <Select value={entity.type} onChange={(event) => setEntity({ ...entity, type: event.target.value })}>
                    {["run", "release", "incident", "session", "deployment"].map((item) => <option key={item} value={item}>{item}</option>)}
                  </Select>
                  <Input value={entity.id} onChange={(event) => setEntity({ ...entity, id: event.target.value })} placeholder="Entity id" />
                </div>
                <Textarea value={entity.body} onChange={(event) => setEntity({ ...entity, body: event.target.value })} rows={2} placeholder="Add a comment..." />
                <Button size="sm" disabled={!entity.id || !entity.body} onClick={() => act(() => apiPost("/api/v1/collaboration/comments", { entity_type: entity.type, entity_id: entity.id, body: entity.body }))}>
                  <Plus size={14} /> Add comment
                </Button>
                {loading ? <ListSkeleton rows={4} /> : null}
                {comments.map((comment) => (
                  <div key={comment.id} className="rounded-xl border border-line p-3">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge tone={comment.resolved ? "mint" : "amber"}>{comment.resolved ? "resolved" : "open"}</Badge>
                        <span className="text-[10.5px] font-semibold text-ink">{comment.author_name}</span>
                      </div>
                      <div className="flex gap-1">
                        <Button size="iconSm" variant="ghost" onClick={() => act(() => apiPost(`/api/v1/collaboration/comments/${comment.id}/resolve`))}><CheckCircle2 size={12} /></Button>
                        <Button size="iconSm" variant="ghost" onClick={() => act(() => apiDelete(`/api/v1/collaboration/comments/${comment.id}`))}><Trash2 size={12} /></Button>
                      </div>
                    </div>
                    <p className="mt-1 text-[11px] text-muted">{comment.body}</p>
                    <p className="mt-0.5 text-[9.5px] text-muted-soft">{comment.created_at ? relative(comment.created_at) : ""}</p>
                  </div>
                ))}
                {!comments.length && !loading && entity.id ? <EmptyState compact icon={<MessageSquare size={16} />} title="No comments on this entity" /> : null}
              </CardBody>
            </Card>

            <Card>
              <CardHeader icon={<Handshake size={16} />} title="Handoff notes" subtitle="Shift changes with a clear owner and acknowledgement." />
              <CardBody className="space-y-2 pt-4">
                <div className="grid gap-2 sm:grid-cols-2">
                  <Select value={handoff.scope_type} onChange={(event) => setHandoff({ ...handoff, scope_type: event.target.value })}>
                    {["plane", "server", "run", "release", "incident"].map((item) => <option key={item} value={item}>{item}</option>)}
                  </Select>
                  <Input value={handoff.scope_id} onChange={(event) => setHandoff({ ...handoff, scope_id: event.target.value })} placeholder="Scope id (optional)" />
                </div>
                <Textarea value={handoff.body} onChange={(event) => setHandoff({ ...handoff, body: event.target.value })} rows={2} placeholder="What the next operator needs to know..." />
                <Button size="sm" disabled={!handoff.body} onClick={() => act(() => apiPost("/api/v1/collaboration/handoffs", handoff))}>
                  <StickyNote size={14} /> Add handoff
                </Button>
                {handoffs.map((item) => (
                  <div key={item.id} className="rounded-xl border border-line p-3">
                    <div className="flex items-center justify-between gap-2">
                      <Badge tone={item.status === "OPEN" ? "amber" : "mint"}>{item.status}</Badge>
                      {item.status === "OPEN" ? <Button size="sm" variant="ghost" onClick={() => act(() => apiPost(`/api/v1/collaboration/handoffs/${item.id}/ack`))}><CheckCircle2 size={13} /> Acknowledge</Button> : null}
                    </div>
                    <p className="mt-1 text-[11px] text-muted">{item.body}</p>
                    <p className="text-[9.5px] text-muted-soft">{item.from_actor} · {item.scope_type}{item.scope_id ? `:${item.scope_id}` : ""} · {item.created_at ? relative(item.created_at) : ""}</p>
                  </div>
                ))}
              </CardBody>
            </Card>
            <Card className="xl:col-span-2">
              <CardHeader icon={<RadioTower size={16} />} title="Presence" subtitle="Active operators and the screen they are on. Heartbeats expire after 90 seconds." />
              <CardBody className="flex flex-wrap gap-2 pt-4">
                {presence.length ? presence.map((item) => (
                  <div key={String(item.actor)} className="flex items-center gap-2 rounded-xl border border-line px-3 py-2">
                    <span className="h-2 w-2 rounded-full bg-mint" />
                    <span className="text-[11px] font-semibold text-ink">{String(item.actor)}</span>
                    <span className="text-[9.5px] text-muted">{String(item.location)}</span>
                  </div>
                )) : <p className="text-[11px] text-muted">No active presence heartbeats yet.</p>}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "shares" ? (
          <Card>
            <CardHeader icon={<Link2 size={16} />} title="Scoped share links" subtitle="Read-only, expiring links to a session or run. Revoke any time." />
            <CardBody className="space-y-3 pt-4">
              <div className="grid gap-2 sm:grid-cols-4">
                <Select value={share.scope_type} onChange={(event) => setShare({ ...share, scope_type: event.target.value })}>
                  {["run", "release", "session", "incident"].map((item) => <option key={item} value={item}>{item}</option>)}
                </Select>
                <Input value={share.scope_id} onChange={(event) => setShare({ ...share, scope_id: event.target.value })} placeholder="Scope id" />
                <Input type="number" value={share.ttl_seconds} onChange={(event) => setShare({ ...share, ttl_seconds: Number(event.target.value) })} />
                <Button size="sm" disabled={!share.scope_id} onClick={() => act(() => apiPost("/api/v1/collaboration/shares", share))}><Link2 size={14} /> Create</Button>
              </div>
              {shares.map((item) => (
                <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3">
                  <div className="min-w-0">
                    <p className="text-[11.5px] font-semibold text-ink">{item.scope_type} · {item.scope_id}</p>
                    <p className="text-[9.5px] text-muted">prefix {item.token_prefix} · uses {item.uses} · expires {item.expires_at ? relative(item.expires_at) : ""}</p>
                    {item.url ? <p className="break-all font-mono text-[9.5px] text-muted">{item.url}</p> : null}
                  </div>
                  <div className="flex gap-1">
                    {item.url ? <CopyButton value={item.url} label="Copy" variant="ghost" /> : null}
                    {!item.revoked ? <Button size="sm" variant="ghost" onClick={() => act(() => apiPost(`/api/v1/collaboration/shares/${item.id}/revoke`))}>Revoke</Button> : <Badge tone="danger">revoked</Badge>}
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
        ) : null}

        {tab === "oncall" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Clock3 size={16} />} title="On-call schedules" action={<Badge tone="teal">{current.length} active</Badge>} />
              <CardBody className="space-y-2 pt-4">
                <div className="grid gap-2 sm:grid-cols-3">
                  <Input value={schedule.name} onChange={(event) => setSchedule({ ...schedule, name: event.target.value })} placeholder="Name" />
                  <Input value={schedule.members} onChange={(event) => setSchedule({ ...schedule, members: event.target.value })} placeholder="alice, bob" />
                  <Button size="sm" disabled={!schedule.name || !schedule.members} onClick={() => act(() => apiPost("/api/v1/collaboration/oncall", { name: schedule.name, members: schedule.members.split(",").map((item) => item.trim()).filter(Boolean), rotation_hours: schedule.rotation_hours }))}><Plus size={14} /> Add</Button>
                </div>
                {schedules.map((item) => (
                  <div key={item.id} className="rounded-xl border border-line p-3">
                    <p className="text-[11.5px] font-semibold text-ink">{item.name}</p>
                    <p className="text-[9.5px] text-muted">{item.members.join(" → ")} · {item.rotation_hours}h</p>
                  </div>
                ))}
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<RadioTower size={16} />} title="Currently on call" />
              <CardBody className="space-y-2 pt-4">
                {current.length ? current.map((item) => (
                  <div key={String(item.schedule_id)} className="rounded-xl border border-line p-3">
                    <p className="text-[11.5px] font-semibold text-ink">{String(item.current)}</p>
                    <p className="text-[9.5px] text-muted">{String(item.name)} · next {String(item.next)}</p>
                  </div>
                )) : <EmptyState compact icon={<RadioTower size={16} />} title="No active rotation" />}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "incidents" ? (
          <Card>
            <CardHeader icon={<ShieldCheck size={16} />} title="Incident channels" subtitle="One thread per incident, linked to the run or deploy that caused it." />
            <CardBody className="space-y-2 pt-4">
              <div className="grid gap-2 sm:grid-cols-3">
                <Input value={incident.name} onChange={(event) => setIncident({ ...incident, name: event.target.value })} placeholder="Incident name" />
                <Input value={incident.linked_id} onChange={(event) => setIncident({ ...incident, linked_id: event.target.value })} placeholder="Linked run id" />
                <Button size="sm" disabled={!incident.name} onClick={() => act(() => apiPost("/api/v1/collaboration/incidents", incident))}><Plus size={14} /> Open incident</Button>
              </div>
              {incidents.map((item) => (
                <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3">
                  <div>
                    <p className="text-[11.5px] font-semibold text-ink">{item.name}</p>
                    <p className="text-[9.5px] text-muted">{item.linked_type}{item.linked_id ? `:${item.linked_id}` : ""} · {item.created_at ? relative(item.created_at) : ""}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={item.status === "OPEN" ? "amber" : "mint"}>{item.status}</Badge>
                    {item.status === "OPEN" ? <Button size="sm" variant="ghost" onClick={() => act(() => apiPost(`/api/v1/collaboration/incidents/${item.id}/close`, { note: "closed from console" }))}>Close</Button> : null}
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
        ) : null}

        {tab === "teams" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Users size={16} />} title="Team workspaces" subtitle="Shared members and permissions over a data workspace." />
              <CardBody className="space-y-2 pt-4">
                <Input value={team.name} onChange={(event) => setTeam({ ...team, name: event.target.value })} placeholder="Team name" />
                <Input value={team.members} onChange={(event) => setTeam({ ...team, members: event.target.value })} placeholder="alice, bob" />
                <Button size="sm" disabled={!team.name} onClick={() => act(() => apiPost("/api/v1/collaboration/teams", { name: team.name, members: team.members.split(",").map((item) => item.trim()).filter(Boolean) }))}><Plus size={14} /> Create team</Button>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Users size={16} />} title="Teams" />
              <CardBody className="space-y-2 pt-4">
                {teams.map((item) => (
                  <div key={item.id} className="flex items-center justify-between rounded-xl border border-line p-3">
                    <div>
                      <p className="text-[11.5px] font-semibold text-ink">{item.name}</p>
                      <p className="text-[9.5px] text-muted">{item.members.join(", ") || "no members"}</p>
                    </div>
                    <Badge tone={item.enabled ? "mint" : "muted"}>{item.enabled ? "enabled" : "off"}</Badge>
                  </div>
                ))}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "reviews" ? (
          <Card>
            <CardHeader icon={<ClipboardCheck size={16} />} title="Audit review mode" subtitle="Periodic review with explicit operator sign-off." />
            <CardBody className="space-y-2 pt-4">
              <div className="flex gap-2">
                <Input value={review.name} onChange={(event) => setReview({ ...review, name: event.target.value })} placeholder="Review name" />
                <Button size="sm" disabled={!review.name} onClick={() => act(() => apiPost("/api/v1/collaboration/reviews", review))}><Plus size={14} /> Create review</Button>
              </div>
              {reviews.map((item) => (
                <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3">
                  <div>
                    <p className="text-[11.5px] font-semibold text-ink">{item.name}</p>
                    <p className="text-[9.5px] text-muted">{item.entry_ids.length} entries · {item.reviewer || "unassigned"}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={item.status === "SIGNED_OFF" ? "mint" : "amber"}>{item.status}</Badge>
                    {item.status !== "SIGNED_OFF" ? <Button size="sm" variant="ghost" onClick={() => act(() => apiPost(`/api/v1/collaboration/reviews/${item.id}/sign-off`, { notes: "signed off from console" }))}>Sign off</Button> : null}
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
        ) : null}

        {tab === "postmortems" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<StickyNote size={16} />} title="Create postmortem" subtitle="Generate from the audit timeline or paste your own." />
              <CardBody className="space-y-2 pt-4">
                <Input value={postmortem.title} onChange={(event) => setPostmortem({ ...postmortem, title: event.target.value })} placeholder="Title" />
                <Input value={postmortem.correlation_id} onChange={(event) => setPostmortem({ ...postmortem, correlation_id: event.target.value })} placeholder="Correlation id (optional)" />
                <Textarea value={postmortem.content} onChange={(event) => setPostmortem({ ...postmortem, content: event.target.value })} rows={5} placeholder="Leave blank to generate from the timeline." />
                {templates.length ? (
                  <p className="text-[10px] text-muted">Templates: {templates.map((item) => item.name).join(", ")}</p>
                ) : null}
                <Button size="sm" disabled={!postmortem.title} onClick={() => act(() => apiPost("/api/v1/collaboration/postmortems", postmortem))}><Plus size={14} /> Create</Button>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<StickyNote size={16} />} title="Postmortems" />
              <CardBody className="space-y-2 pt-4">
                {postmortems.map((item) => (
                  <details key={item.id} className="rounded-xl border border-line p-3">
                    <summary className="flex cursor-pointer list-none items-center justify-between gap-2">
                      <span className="text-[11.5px] font-semibold text-ink">{item.title}</span>
                      <Badge tone={item.status === "SIGNED_OFF" ? "mint" : "amber"}>{item.status}</Badge>
                    </summary>
                    <pre className="mt-2 max-h-[220px] overflow-auto whitespace-pre-wrap text-[10px] text-muted">{item.content}</pre>
                    {item.status !== "SIGNED_OFF" ? <Button size="sm" variant="ghost" onClick={() => act(() => apiPost(`/api/v1/collaboration/postmortems/${item.id}/sign-off`))}>Sign off</Button> : null}
                  </details>
                ))}
              </CardBody>
            </Card>
          </div>
        ) : null}
      </div>
    </div>
  );
}
