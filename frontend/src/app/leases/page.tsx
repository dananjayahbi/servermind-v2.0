"use client";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  Clock3,
  KeyRound,
  LockKeyhole,
  RefreshCw,
  ShieldCheck,
  ShieldOff,
  Timer,
  UserRound,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardBody } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { TableSkeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useLeases } from "@/lib/queries";
import { apiDelete } from "@/lib/api";
import { cn, errorMessage, formatDate, relative } from "@/lib/utils";
import type { Lease } from "@/types";

function remaining(expiresAt: string): number {
  return Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000));
}

function Countdown({ expiresAt }: { expiresAt: string }) {
  const [seconds, setSeconds] = useState(() => remaining(expiresAt));
  useEffect(() => {
    const interval = setInterval(() => setSeconds(remaining(expiresAt)), 1000);
    return () => clearInterval(interval);
  }, [expiresAt]);
  const minutes = Math.floor(seconds / 60);
  const clock = `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  const tone = seconds === 0 ? "text-danger" : seconds < 120 ? "text-amber" : "text-ink";
  return <span className={cn("font-mono text-[13px] font-bold tabular", tone)}>{clock}</span>;
}

export default function LeasesPage() {
  const client = useQueryClient();
  const [status, setStatus] = useState("ACTIVE");
  const leases = useLeases({ status: status === "ALL" ? undefined : status });
  const [revoking, setRevoking] = useState<Lease | null>(null);

  const revoke = useMutation({
    mutationFn: (lease: Lease) => apiDelete(`/api/v1/leases/${lease.id}`),
    onSuccess: () => {
      toast.success("Lease revoked", { description: "The server is available again." });
      client.invalidateQueries({ queryKey: ["leases"] });
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      setRevoking(null);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const rows = leases.data ?? [];
  const active = rows.filter((lease) => lease.status === "ACTIVE");
  const expiring = active.filter((lease) => remaining(lease.expires_at) < 180);
  const uniqueAgents = new Set(active.map((lease) => lease.agent_id)).size;
  const uniqueServers = new Set(active.map((lease) => lease.published_server_id)).size;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-coral" />
            Exclusive access
          </>
        }
        title="Leases"
        description="One agent, one server, one lease. Expiry is enforced continuously."
        meta={
          <>
            <Badge tone="coral" dot>{active.length} active</Badge>
            <Badge tone="amber">{expiring.length} expiring soon</Badge>
            <Badge tone="teal">{uniqueAgents} agents · {uniqueServers} servers</Badge>
          </>
        }
        actions={
          <Button variant="secondary" onClick={() => leases.refetch()}>
            <RefreshCw size={14} className={leases.isFetching ? "animate-spin" : ""} />
            Refresh
          </Button>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            { label: "Active leases", value: active.length, icon: LockKeyhole, tone: "bg-coral-50 text-coral" },
            { label: "Leased servers", value: uniqueServers, icon: ShieldCheck, tone: "bg-teal-50 text-teal" },
            { label: "Participating agents", value: uniqueAgents, icon: UserRound, tone: "bg-mint/10 text-[#177A46]" },
            { label: "Expiring < 3 min", value: expiring.length, icon: Timer, tone: "bg-amber/10 text-[#9A6411]" },
          ].map((item) => (
            <Card key={item.label} className="flex items-center gap-3 p-4">
              <div className={cn("flex h-10 w-10 items-center justify-center rounded-xl", item.tone)}>
                <item.icon size={16} />
              </div>
              <div>
                <p className="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-muted">{item.label}</p>
                <p className="font-display text-xl font-bold text-ink tabular">{item.value}</p>
              </div>
            </Card>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1 rounded-xl border border-line bg-surface p-1">
          {["ACTIVE", "RELEASED", "EXPIRED", "REVOKED", "ALL"].map((value) => (
            <button
              key={value}
              onClick={() => setStatus(value)}
              className={cn(
                "rounded-lg px-3 py-1.5 text-[10.5px] font-semibold uppercase tracking-wide transition-colors",
                status === value ? "bg-coral-50 text-coral-700" : "text-muted hover:text-ink",
              )}
            >
              {value === "ALL" ? "all history" : value.toLowerCase()}
            </button>
          ))}
          <span className="ml-auto pr-2 text-[10.5px] text-muted-soft">{rows.length} records</span>
        </div>

        {leases.isError ? <InlineError title="Could not load leases" message={String(leases.error)} /> : null}

        {leases.isLoading ? (
          <TableSkeleton rows={6} cols={6} />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck size={22} />}
            title={status === "ACTIVE" ? "No active leases" : "No lease records"}
            description="When an agent claims a published server, the exclusive lease appears here with its TTL."
          />
        ) : (
          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px]">
                <thead>
                  <tr className="border-b border-line bg-surface-muted/50 text-left text-[9.5px] font-bold uppercase tracking-[0.12em] text-muted-soft">
                    <th className="px-4 py-3">Server</th>
                    <th className="px-4 py-3">Agent</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Issued</th>
                    <th className="px-4 py-3">Expires</th>
                    <th className="px-4 py-3">TTL</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((lease) => {
                    const active = lease.status === "ACTIVE";
                    const secs = remaining(lease.expires_at);
                    return (
                      <tr key={lease.id} className="border-b border-line/70 text-[12px] last:border-0 hover:bg-surface-muted/40">
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2.5">
                            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-50 text-teal">
                              <LockKeyhole size={14} />
                            </div>
                            <div>
                              <p className="font-semibold text-ink">{lease.server_alias ?? "deleted server"}</p>
                              <p className="font-mono text-[9.5px] text-muted-soft">
                                {lease.username && lease.hostname ? `${lease.username}@${lease.hostname}` : lease.published_server_id.slice(0, 8)}
                              </p>
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-coral-50 text-[9px] font-bold text-coral">
                              {lease.agent_name?.slice(0, 2).toUpperCase() ?? "AI"}
                            </span>
                            <span className="font-medium text-ink-soft">{lease.agent_name ?? "unknown"}</span>
                          </div>
                        </td>
                        <td className="px-4 py-3"><StatusBadge status={lease.status} /></td>
                        <td className="px-4 py-3 text-[10.5px] text-muted">{relative(lease.issued_at)}</td>
                        <td className="px-4 py-3 text-[10.5px] text-muted">{formatDate(lease.expires_at)}</td>
                        <td className="px-4 py-3">
                          {active ? <Countdown expiresAt={lease.expires_at} /> : <span className="text-[10.5px] text-muted-soft">{lease.release_reason ?? "—"}</span>}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {active ? (
                            <Button size="sm" variant="outlineDanger" onClick={() => setRevoking(lease)}>
                              <ShieldOff size={13} /> Revoke
                            </Button>
                          ) : (
                            <span className="text-[10px] text-muted-soft">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        )}

        <Card className="border-coral/15 bg-coral-50/40 p-4">
          <div className="flex items-start gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-coral-50 text-coral">
              <AlertTriangle size={15} />
            </div>
            <div>
              <p className="text-[12px] font-semibold text-ink">How leasing works</p>
              <p className="mt-1 max-w-3xl text-[11.5px] leading-relaxed text-muted">
                A claim is transactional. If two agents race, one succeeds and the other receives
                <span className="mx-1 rounded bg-surface px-1.5 py-0.5 font-mono text-[10px] text-coral-700">SERVER_BUSY</span>.
                Every successful command slides the expiry forward. Revoking here takes effect immediately.
              </p>
            </div>
          </div>
        </Card>
      </div>

      <ConfirmDialog
        open={Boolean(revoking)}
        onOpenChange={(open) => !open && setRevoking(null)}
        title={`Revoke lease on ${revoking?.server_alias}?`}
        description="The agent loses access immediately. Any in-flight command may still finish on the remote host."
        confirmLabel="Revoke lease"
        danger
        loading={revoke.isPending}
        onConfirm={() => revoking && revoke.mutate(revoking)}
      />
    </div>
  );
}
