"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Check,
  CheckCircle2,
  Clock3,
  KeyRound,
  MessageSquare,
  RefreshCw,
  ShieldCheck,
  Timer,
  UserRound,
  X,
  XCircle,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardBody } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Tabs } from "@/components/ui/controls";
import { ListSkeleton } from "@/components/ui/skeleton";
import { useAccessRequests } from "@/lib/queries";
import { apiPost } from "@/lib/api";
import { cn, errorMessage, relative } from "@/lib/utils";
import type { AccessRequest } from "@/types";

export default function AccessPage() {
  const client = useQueryClient();
  const [status, setStatus] = useState("PENDING");
  const access = useAccessRequests(status === "ALL" ? undefined : status);
  const [approving, setApproving] = useState<AccessRequest | null>(null);
  const [rejecting, setRejecting] = useState<AccessRequest | null>(null);
  const [alias, setAlias] = useState("");
  const [note, setNote] = useState("");

  const approve = useMutation({
    mutationFn: (request: AccessRequest) =>
      apiPost(`/api/v1/access-requests/${request.id}/approve`, {
        alias: alias.trim() || null,
        note: note.trim() || null,
      }),
    onSuccess: () => {
      toast.success("Access approved", { description: "The server is now published for the agent." });
      client.invalidateQueries({ queryKey: ["access"] });
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      client.invalidateQueries({ queryKey: ["connections"] });
      setApproving(null);
      setAlias("");
      setNote("");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const reject = useMutation({
    mutationFn: (request: AccessRequest) =>
      apiPost(`/api/v1/access-requests/${request.id}/reject`, { note: note.trim() || null }),
    onSuccess: () => {
      toast.success("Request rejected");
      client.invalidateQueries({ queryKey: ["access"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      setRejecting(null);
      setNote("");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const rows = access.data ?? [];
  const pending = rows.filter((request) => request.status === "PENDING");

  function openApprove(request: AccessRequest) {
    setApproving(request);
    setAlias("");
    setNote("");
  }

  function openReject(request: AccessRequest) {
    setRejecting(request);
    setNote("");
  }

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-amber" />
            Approval queue
          </>
        }
        title="Access requests"
        description="Agents can ask; only you can publish. Review the reason before opening a server."
        meta={
          <>
            <Badge tone={pending.length ? "coral" : "muted"} dot>{pending.length} pending</Badge>
            <Badge tone="teal">Manual approval enforced</Badge>
          </>
        }
        actions={
          <Button variant="secondary" onClick={() => access.refetch()}>
            <RefreshCw size={14} className={access.isFetching ? "animate-spin" : ""} />
            Refresh
          </Button>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <Tabs
          value={status}
          onValueChange={setStatus}
          tabs={[
            { value: "PENDING", label: "Pending" },
            { value: "APPROVED", label: "Approved" },
            { value: "REJECTED", label: "Rejected" },
            { value: "ALL", label: "All" },
          ]}
        />

        {access.isError ? <InlineError title="Could not load requests" message={String(access.error)} /> : null}

        {access.isLoading ? (
          <ListSkeleton rows={5} />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck size={22} />}
            title={status === "PENDING" ? "No pending requests" : "Nothing here"}
            description={
              status === "PENDING"
                ? "When an agent asks for a server that is not published, the request lands here with its reason."
                : "Approved and rejected requests will appear here for the audit trail."
            }
          />
        ) : (
          <div className="space-y-3">
            {rows.map((request) => (
              <Card key={request.id} className="overflow-hidden">
                <div className="flex flex-col gap-4 p-5 lg:flex-row lg:items-start">
                  <div className="flex min-w-0 flex-1 items-start gap-3.5">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-amber/10 text-[#9A6411]">
                      <KeyRound size={18} />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-[13.5px] font-bold text-ink">
                          {request.agent_name} <span className="font-normal text-muted">wants</span> {request.profile_name}
                        </p>
                        <StatusBadge status={request.status} />
                        <Badge tone="teal">{request.requested_ttl}s TTL</Badge>
                      </div>
                      <p className="mt-0.5 font-mono text-[10.5px] text-muted">
                        {request.username}@{request.hostname}
                      </p>
                      <div className="mt-3 rounded-xl border border-line bg-surface-muted/60 p-3">
                        <div className="flex items-start gap-2">
                          <MessageSquare size={13} className="mt-0.5 shrink-0 text-muted-soft" />
                          <p className="text-[11.5px] leading-relaxed text-ink-soft">{request.reason}</p>
                        </div>
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-3 text-[10px] text-muted-soft">
                        <span className="inline-flex items-center gap-1"><Clock3 size={10} /> {relative(request.created_at)}</span>
                        {request.resolved_at ? <span>resolved {relative(request.resolved_at)}</span> : null}
                        {request.resolved_by ? <span>by {request.resolved_by}</span> : null}
                      </div>
                    </div>
                  </div>
                  {request.status === "PENDING" ? (
                    <div className="flex shrink-0 gap-2 lg:flex-col">
                      <Button onClick={() => openApprove(request)}>
                        <Check size={14} /> Approve & publish
                      </Button>
                      <Button variant="secondary" onClick={() => openReject(request)}>
                        <X size={14} /> Reject
                      </Button>
                    </div>
                  ) : (
                    <div className="rounded-xl border border-line bg-surface-muted/60 px-3 py-2 text-[10.5px] text-muted">
                      {request.resolution_note || "No note"}
                    </div>
                  )}
                </div>
              </Card>
            ))}
          </div>
        )}
      </div>

      <Modal
        open={Boolean(approving)}
        onOpenChange={(open) => !open && setApproving(null)}
        title={`Approve access for ${approving?.agent_name}`}
        description="Approval opens a live SSH session and publishes it to the agent board."
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setApproving(null)}>Cancel</Button>
            <Button onClick={() => approving && approve.mutate(approving)} loading={approve.isPending}>
              <CheckCircle2 size={14} /> Approve & publish
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="rounded-xl border border-line bg-surface-muted/60 p-3 text-[11.5px]">
            <div className="flex items-center gap-2">
              <UserRound size={13} className="text-muted" />
              <span className="font-semibold text-ink">{approving?.agent_name}</span>
              <span className="text-muted">→</span>
              <span className="font-semibold text-ink">{approving?.profile_name}</span>
            </div>
            <p className="mt-2 leading-relaxed text-muted">{approving?.reason}</p>
            <div className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-amber/10 px-2 py-0.5 text-[10px] font-semibold text-[#9A6411]">
              <Timer size={10} /> requested TTL {approving?.requested_ttl}s
            </div>
          </div>
          <Field label="Server alias" hint="optional — generated if blank">
            <Input value={alias} onChange={(event) => setAlias(event.target.value)} placeholder="production-web" />
          </Field>
          <Field label="Note to record" hint="optional">
            <Textarea value={note} onChange={(event) => setNote(event.target.value)} rows={2} placeholder="Approved for the migration window." />
          </Field>
        </div>
      </Modal>

      <Modal
        open={Boolean(rejecting)}
        onOpenChange={(open) => !open && setRejecting(null)}
        title={`Reject ${rejecting?.agent_name}'s request`}
        description="The agent will see the rejection and your note."
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setRejecting(null)}>Cancel</Button>
            <Button variant="danger" onClick={() => rejecting && reject.mutate(rejecting)} loading={reject.isPending}>
              <XCircle size={14} /> Reject request
            </Button>
          </>
        }
      >
        <Field label="Reason" hint="optional">
          <Textarea value={note} onChange={(event) => setNote(event.target.value)} rows={3} placeholder="Not needed right now." />
        </Field>
      </Modal>
    </div>
  );
}
