import * as React from "react";
import { cn, statusTone } from "@/lib/utils";

export function Badge({
  children,
  tone = "muted",
  dot = false,
  className,
}: {
  children: React.ReactNode;
  tone?: "mint" | "coral" | "amber" | "danger" | "muted" | "teal" | "violet" | "sky";
  dot?: boolean;
  className?: string;
}) {
  const toneClass = {
    mint: "bg-mint/10 text-[#177A46] border-mint/20",
    coral: "bg-coral/10 text-coral-700 border-coral/20",
    amber: "bg-amber/10 text-[#9A6411] border-amber/25",
    danger: "bg-danger/10 text-danger border-danger/20",
    muted: "bg-[#F1EEE7] text-muted border-line",
    teal: "bg-teal/5 text-teal border-teal/15",
    violet: "bg-violet/10 text-violet border-violet/20",
    sky: "bg-sky/10 text-sky border-sky/20",
  }[tone];
  const dotClass = {
    mint: "bg-mint",
    coral: "bg-coral",
    amber: "bg-amber",
    danger: "bg-danger",
    muted: "bg-muted-soft",
    teal: "bg-teal",
    violet: "bg-violet",
    sky: "bg-sky",
  }[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-[0.06em]",
        toneClass,
        className,
      )}
    >
      {dot ? <span className={cn("h-1.5 w-1.5 rounded-full", dotClass)} /> : null}
      {children}
    </span>
  );
}

export function StatusBadge({ status, className }: { status?: string | null; className?: string }) {
  if (!status) return <Badge tone="muted" className={className}>Unknown</Badge>;
  const normalized = status.toLowerCase().replaceAll("_", " ");
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-[0.06em]",
        statusTone(status),
        className,
      )}
    >
      <span
        className={cn(
          "h-1.5 w-1.5 rounded-full",
          ["CONNECTED", "AVAILABLE", "ACTIVE", "SUCCEEDED", "success", "APPROVED"].includes(status)
            ? "bg-mint"
            : ["FAULT", "FAILED", "REVOKED", "failed", "REJECTED"].includes(status)
              ? "bg-danger"
              : ["CONNECTING", "RECONNECTING", "PENDING", "RUNNING", "EXPIRED", "running"].includes(status)
                ? "bg-amber animate-pulse"
                : ["LEASED"].includes(status)
                  ? "bg-coral"
                  : "bg-muted-soft",
        )}
      />
      {normalized}
    </span>
  );
}
