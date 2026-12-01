"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  Check,
  Clock3,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Modal } from "@/components/ui/modal";
import { Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useApprovals } from "@/lib/queries";
import { apiPost } from "@/lib/api";
import { cn, errorMessage, relative } from "@/lib/utils";
import type { Approval } from "@/types";

const RISK_TONE: Record<Approval["risk_level"], string> = {
  low: "text-mint bg-mint/10 border-mint/20",
  medium: "text-[#9A6411] bg-amber/10 border-amber/20",
  high: "text-coral-700 bg-coral/10 border-coral/20",
  critical: "text-danger bg-danger/10 border-danger/20",
};

export default function ApprovalsPage() {
  const client = useQueryClient();
  const [filter, setFilter] = useState<"PENDING" | "ALL">("PENDING");
  const approvals = useApprovals(filter === "PENDING" ? "PENDING" : undefined);
  const [rejecting, setRejecting] = useState<Approval | null>(null);
  const [note, setNote] = useState("");

  const approve = useMutation({
    mutationFn: (approval: Approval) =>
      apiPost(`/api/v1/approvals/${approval.id}/approve`, { note: "Approved in console" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["approvals"] });
      client.invalidateQueries({ queryKey: ["agents"] });
      toast.success("Approval granted", { description: "The agent may retry the action once." });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const reject = useMutation({
    mutationFn: (approval: Approval) =>
      apiPost(`/api/v1/approvals/${approval.id}/reject`, {
        note: note.trim() || "Rejected in console",
      }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["approvals"] });
      client.invalidateQueries({ queryKey: ["agents"] });
      setRejecting(null);
      setNote("");
      toast.success("Approval rejected");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const rows = approvals.data ?? [];
  const pending = rows.filter((row) => row.status === "PENDING").length;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-amber" />
            Human in the loop
          </>
        }
        title="Approvals"
        description="Risky agent actions wait here unless the key is configured for automatic approval."
        meta={
          <>
            <Badge tone="amber" dot>{pending} pending</Badge>
            <Badge tone="muted">{rows.length} shown</Badge>
          </>
        }
        actions={
          <>
            <div className="flex rounded-xl border border-line bg-surface p-0.5">
              {(["PENDING", "ALL"] as const).map((value) => (
                <button
                  key={value}
                  onClick={() => setFilter(value)}
                  className={cn(
                    "rounded-[10px] px-3 py-1.5 text-[11px] font-semibold transition-colors",
                    filter === value ? "bg-teal text-white" : "text-muted hover:text-ink",
                  )}
                >
                  {value === "PENDING" ? "Pending" : "All"}
                </button>
              ))}
            </div>
            <Button variant="secondary" onClick={() => approvals.refetch()}>
              <RefreshCw size={14} className={approvals.isFetching ? "animate-spin" : ""} />
              Refresh
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        {approvals.isError ? (
          <InlineError title="Could not load approvals" message={String(approvals.error)} />
        ) : null}

        {approvals.isLoading ? (
          <div className="space-y-3">
            {[0, 1, 2].map((index) => (
              <Card key={index} className="p-5">
                <Skeleton className="h-4 w-40" />
                <Skeleton className="mt-3 h-3 w-3/4" />
                <Skeleton className="mt-2 h-3 w-1/2" />
              </Card>
            ))}
          </div>
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck size={22} />}
            title={filter === "PENDING" ? "Nothing waiting for review" : "No approval history"}
            description="When an agent requests a risky action, it appears here with the exact command, risk score, and remediation."
          />
        ) : (
          <div className="space-y-3">
            {rows.map((approval) => {
              const active = approval.status === "PENDING";
              return (
                <Card key={approval.id} className="overflow-hidden">
                  <div className="flex flex-col gap-4 p-5 lg:flex-row lg:items-start">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={cn(
                          "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wider",
                          RISK_TONE[approval.risk_level],
                        )}>
                          <AlertTriangle size={10} />
                          {approval.risk_level} · {approval.risk_score}
                        </span>
                        <Badge tone={active ? "amber" : approval.status === "APPROVED" || approval.status === "AUTO_APPROVED" ? "mint" : "muted"}>
                          {approval.status.replace("_", " ").toLowerCase()}
                        </Badge>
                        <span className="font-mono text-[10px] text-muted-soft">{approval.action}</span>
                      </div>
                      <p className="mt-2 text-[13px] font-semibold text-ink">{approval.summary || approval.action}</p>
                      <div className="mt-1 flex flex-wrap items-center gap-3 text-[10.5px] text-muted">
                        <span className="inline-flex items-center gap-1">
                          <Clock3 size={11} /> requested {relative(approval.created_at)}
                        </span>
                        <span>agent {approval.agent_id.slice(0, 8)}</span>
                        {approval.resolved_by ? <span>by {approval.resolved_by}</span> : null}
                        {approval.resolution_note ? <span>· {approval.resolution_note}</span> : null}
                      </div>
                      {approval.payload && Object.keys(approval.payload).length ? (
                        <pre className="mt-3 max-h-40 overflow-auto rounded-xl border border-line bg-surface-muted/60 p-3 font-mono text-[10.5px] leading-relaxed text-ink-soft">
                          {JSON.stringify(approval.payload, null, 2)}
                        </pre>
                      ) : null}
                    </div>
                    {active ? (
                      <div className="flex shrink-0 gap-2 lg:flex-col">
                        <Button size="sm" onClick={() => approve.mutate(approval)} loading={approve.isPending}>
                          <Check size={13} /> Approve
                        </Button>
                        <Button size="sm" variant="secondary" onClick={() => setRejecting(approval)}>
                          <X size={13} /> Reject
                        </Button>
                      </div>
                    ) : null}
                  </div>
                </Card>
              );
            })}
          </div>
        )}

        <Card className="border-amber/15 bg-amber/5 p-4">
          <div className="flex items-start gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-amber/10 text-amber">
              <ShieldAlert size={15} />
            </div>
            <div>
              <p className="text-[12px] font-semibold text-ink">Approvals are bound to the exact action</p>
              <p className="mt-1 max-w-3xl text-[11.5px] leading-relaxed text-muted">
                An approval can be used once, only by the requesting agent, and only for the command or
                arguments shown here. A different command with the same approval id is rejected and
                audited. Keys with automatic approval never appear in this queue.
              </p>
            </div>
          </div>
        </Card>
      </div>

      <Modal
        open={Boolean(rejecting)}
        onOpenChange={(open) => !open && setRejecting(null)}
        title="Reject this action?"
        description="The agent will receive APPROVAL_REJECTED and must not retry the same action."
        footer={
          <>
            <Button variant="secondary" onClick={() => setRejecting(null)}>Cancel</Button>
            <Button
              variant="danger"
              loading={reject.isPending}
              onClick={() => rejecting && reject.mutate(rejecting)}
            >
              <X size={14} /> Reject action
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="rounded-xl border border-line bg-surface-muted p-3 text-[11.5px] text-ink-soft">
            <p className="font-semibold text-ink">{rejecting?.summary || rejecting?.action}</p>
            <p className="mt-1 font-mono text-[10.5px] text-muted">{rejecting?.action}</p>
          </div>
          <Textarea
            value={note}
            onChange={(event) => setNote(event.target.value)}
            rows={3}
            placeholder="Why is this rejected? The note is shown to the agent and stored in the audit trail."
          />
        </div>
      </Modal>
    </div>
  );
}
