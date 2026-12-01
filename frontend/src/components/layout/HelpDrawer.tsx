"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion } from "framer-motion";
import { BookOpen, ExternalLink, X, ArrowRight } from "lucide-react";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";

const HELP: Record<string, { title: string; body: string; links: { label: string; href: string }[] }> = {
  dashboard: {
    title: "Overview",
    body: "The overview summarizes lease pressure, agent activity, connection state, and recent audit events. Use export when you need a durable snapshot.",
    links: [{ label: "Analytics", href: "/analytics" }, { label: "Audit log", href: "/logs" }],
  },
  command: {
    title: "Command center",
    body: "Start from intent: claim a server, run a workflow, deploy, inspect data, or connect an agent. Widgets are yours; toggle them in Preferences.",
    links: [{ label: "Leases", href: "/leases" }, { label: "Deployments", href: "/deployments" }],
  },
  servers: {
    title: "Servers",
    body: "Profiles are private connection definitions. Publishing exposes a profile to agents through a lease boundary; agents can request access but never publish.",
    links: [{ label: "Access requests", href: "/access" }, { label: "Fleet", href: "/fleet" }],
  },
  leases: {
    title: "Leases",
    body: "Exclusive leases allow one writer per server. Shared read leases allow observers. Queues use priority and fair share; break-glass is justified and audited.",
    links: [{ label: "Scheduling settings", href: "/settings" }, { label: "Analytics", href: "/analytics" }],
  },
  deployments: {
    title: "Deployments",
    body: "Build locally, transfer a signed artifact, switch the current symlink atomically, reload the service, and gate on health. Rollback is one click for retained releases.",
    links: [{ label: "Data & recovery", href: "/data" }, { label: "Workflows", href: "/workflows" }],
  },
  data: {
    title: "Data & recovery",
    body: "Backups are verified before restore. WAL archives reconstruct a point in time. Retention archives rows before deletion. Workspaces are isolated data directories and activate on restart.",
    links: [{ label: "Settings", href: "/settings" }, { label: "API", href: "/developers" }],
  },
  developers: {
    title: "Developers",
    body: "Use the SDKs or CLI, register local plugins, add custom workflow nodes and scoped MCP tools, and inspect signed webhook deliveries.",
    links: [{ label: "Developer guide", href: "/docs/DEVELOPER_PLATFORM.md" }, { label: "MCP setup", href: "/connect" }],
  },
  integrations: {
    title: "Integrations",
    body: "Provider secrets are workflow secret names, never inline values. Test before enabling automation, and use the activity list to inspect failures.",
    links: [{ label: "Integration guide", href: "/docs/INTEGRATIONS.md" }, { label: "Developers", href: "/developers" }],
  },
  observability: {
    title: "Observability",
    body: "Traces are built from operational work, not a second telemetry store. Correlate a request id, inspect waterfalls, and verify the audit chain.",
    links: [{ label: "Analytics", href: "/analytics" }, { label: "Audit log", href: "/logs" }],
  },
  settings: {
    title: "Settings",
    body: "Settings are validated server-side. Lease quotas treat blank/zero as unlimited; safe hours stay disabled until a window is configured.",
    links: [{ label: "Leases", href: "/leases" }, { label: "Density and motion", href: "#" }],
  },
};

export function HelpDrawer() {
  const pathname = usePathname();
  const open = useAppStore((state) => state.helpOpen);
  const setOpen = useAppStore((state) => state.setHelpOpen);
  const segment = pathname.split("/").filter(Boolean)[0] ?? "dashboard";
  const content = HELP[segment] ?? {
    title: "ServerMind",
    body: "Local-first SSH control plane. Every action is operator-scoped, leased, and audited.",
    links: [{ label: "README", href: "/README.md" }],
  };

  return (
    <AnimatePresence>
      {open ? (
        <div className="fixed inset-0 z-[70]">
          <button className="absolute inset-0 bg-ink/20 backdrop-blur-[2px]" aria-label="Close help" onClick={() => setOpen(false)} />
          <motion.aside
            initial={{ x: 40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 40, opacity: 0 }}
            transition={{ duration: 0.2, ease: "easeOut" }}
            className="absolute inset-y-0 right-0 flex w-full max-w-[390px] flex-col border-l border-line bg-surface shadow-lift"
            aria-label="Contextual help"
          >
            <div className="flex items-start justify-between border-b border-line px-5 py-4">
              <div>
                <p className="text-[9px] font-bold uppercase tracking-[0.16em] text-coral-600">Contextual help</p>
                <h2 className="mt-1 text-[17px] font-bold text-ink">{content.title}</h2>
              </div>
              <Button size="iconSm" variant="ghost" onClick={() => setOpen(false)} aria-label="Close help">
                <X size={15} />
              </Button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5">
              <p className="text-[12px] leading-relaxed text-muted">{content.body}</p>
              <div className="space-y-1.5">
                <p className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">Related</p>
                {content.links.map((link) => (
                  <Link
                    key={link.href}
                    href={link.href}
                    onClick={() => setOpen(false)}
                    className="flex items-center justify-between rounded-xl border border-line px-3 py-2 text-[11.5px] font-semibold text-ink-soft hover:bg-surface-muted"
                  >
                    {link.label}
                    <ExternalLink size={13} className="text-muted-soft" />
                  </Link>
                ))}
              </div>
              <Link
                href="/help"
                onClick={() => setOpen(false)}
                className="flex items-center gap-2 rounded-xl border border-coral/20 bg-coral-50 px-3 py-2.5 text-[11.5px] font-semibold text-coral-700 transition-colors hover:bg-coral-100"
              >
                <BookOpen size={14} />
                Open the full learning path
                <ArrowRight size={13} className="ml-auto" />
              </Link>
              <div className="rounded-xl bg-surface-muted/60 p-3 text-[10.5px] leading-relaxed text-muted">
                <BookOpen size={14} className="mb-1 text-coral" />
                Press <kbd className="rounded border border-line bg-surface px-1">?</kbd> for shortcuts. Press <kbd className="rounded border border-line bg-surface px-1">g</kbd> then a letter to navigate.
              </div>
            </div>
          </motion.aside>
        </div>
      ) : null}
    </AnimatePresence>
  );
}
