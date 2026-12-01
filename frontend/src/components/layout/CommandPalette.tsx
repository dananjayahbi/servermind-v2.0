"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  ArrowRightLeft,
  BookOpen,
  Bot,
  Brain,
  Code2,
  Database,
  Filter,
  FolderOpen,
  Gauge,
  HeartPulse,
  Boxes,
  CircleHelp,
  Library,
  Plug,
  FileText,
  GitBranch,
  KeyRound,
  LayoutDashboard,
  Plus,
  RadioTower,
  Rocket,
  Search,
  Server,
  Settings,
  ShieldCheck,
  TerminalSquare,
  Users,
  Waypoints,
} from "lucide-react";
import { apiGet } from "@/lib/api";
import { useAppStore } from "@/lib/store";
import { Modal } from "@/components/ui/modal";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const actions = [
  { label: "Command center", href: "/command", icon: LayoutDashboard, keywords: "intent home start" },
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard, keywords: "home dashboard" },
  { label: "Servers", href: "/servers", icon: Server, keywords: "profiles ssh hosts" },
  { label: "Files", href: "/files", icon: FolderOpen, keywords: "remote browser editor diff" },
  { label: "Runbooks", href: "/runbooks", icon: BookOpen, keywords: "procedure runner typed inputs" },
  { label: "Compare", href: "/compare", icon: ArrowRightLeft, keywords: "side by side diff releases servers" },
  { label: "Saved views", href: "/views", icon: Filter, keywords: "filters lenses saved search" },
  { label: "Sessions", href: "/sessions", icon: RadioTower, keywords: "connections live" },
  { label: "Leases", href: "/leases", icon: ShieldCheck, keywords: "claims exclusive" },
  { label: "Access requests", href: "/access", icon: KeyRound, keywords: "approve pending" },
  { label: "Agents", href: "/agents", icon: Bot, keywords: "keys mcp clients" },
  { label: "Terminal", href: "/terminal", icon: TerminalSquare, keywords: "shell pty" },
  { label: "Workflows", href: "/workflows", icon: GitBranch, keywords: "automation pipeline" },
  { label: "Deployments", href: "/deployments", icon: Rocket, keywords: "release deploy rollback artifact" },
  { label: "Data & recovery", href: "/data", icon: Database, keywords: "backup restore retention workspace replica outbox" },
  { label: "Developers", href: "/developers", icon: Code2, keywords: "sdk plugin webhook github sandbox api" },
  { label: "Integrations", href: "/integrations", icon: Plug, keywords: "slack teams discord telegram jira linear s3 vault ansible terraform grafana cloudflare kafka nats" },
  { label: "Collaboration", href: "/collaboration", icon: Users, keywords: "comments handoff share on-call incident teams review postmortem" },
  { label: "Scale", href: "/scale", icon: Gauge, keywords: "workers jobs queue cache load test partitions throughput" },
  { label: "Reliability", href: "/reliability", icon: HeartPulse, keywords: "supervisor restart reconciliation circuit breaker chaos runbook restore drill error budget health" },
  { label: "Ecosystem", href: "/ecosystem", icon: Boxes, keywords: "templates gallery import v1 demo fleet registry walkthrough certification benchmark showcase" },
  { label: "Docs", href: "/docs", icon: Library, keywords: "documentation search markdown guide manual help" },
  { label: "Help & learning", href: "/help", icon: CircleHelp, keywords: "help tutorial learning path guide roadmap playbook onboarding learn start" },
  { label: "Intelligence", href: "/intelligence", icon: Brain, keywords: "ai triage risk draft explain memory autonomy decisions" },
  { label: "Analytics", href: "/analytics", icon: Activity, keywords: "metrics cpu memory" },
  { label: "Audit log", href: "/logs", icon: FileText, keywords: "events history" },
  { label: "MCP setup", href: "/connect", icon: Waypoints, keywords: "claude code opencode cursor" },
  { label: "Settings", href: "/settings", icon: Settings, keywords: "configuration" },
  { label: "Create server profile", href: "/servers?new=1", icon: Plus, keywords: "add server" },
  { label: "Create agent key", href: "/agents?new=1", icon: Plus, keywords: "new agent" },
  { label: "New workflow", href: "/workflows?new=1", icon: Plus, keywords: "create automation" },
];

export function CommandPalette() {
  const open = useAppStore((state) => state.commandOpen);
  const setOpen = useAppStore((state) => state.setCommandOpen);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [remote, setRemote] = useState<{ label: string; detail: string; href: string }[]>([]);
  const router = useRouter();

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return actions;
    return actions.filter((action) =>
      `${action.label} ${action.keywords}`.toLowerCase().includes(term),
    );
  }, [query]);

  useEffect(() => {
    const term = query.trim().toLowerCase();
    if (!open || term.length < 2) {
      setRemote([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const [servers, releases, executions] = await Promise.all([
          apiGet<{ alias: string; status: string; id: string }[]>("/api/v1/servers/published"),
          apiGet<{ release_id: string; app_name: string; status: string; id: string }[]>("/api/v1/deployments/releases?limit=50"),
          apiGet<{ id: string; workflow_name?: string; status: string; workflow_id: string }[]>("/api/v1/executions?limit=50"),
        ]);
        if (cancelled) return;
        const rows = [
          ...servers.map((item) => ({ label: item.alias, detail: `server · ${item.status}`, href: "/servers" })),
          ...releases.map((item) => ({ label: item.release_id, detail: `release · ${item.app_name} · ${item.status}`, href: `/deployments?release=${item.id}` })),
          ...executions.map((item) => ({ label: item.workflow_name || item.workflow_id, detail: `run · ${item.status}`, href: `/workflows/run?id=${item.workflow_id}` })),
        ];
        setRemote(rows.filter((row) => `${row.label} ${row.detail}`.toLowerCase().includes(term)).slice(0, 6));
      } catch {
        if (!cancelled) setRemote([]);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, query]);

  const entries = [...filtered, ...remote];

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen(!open);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, setOpen]);

  useEffect(() => {
    if (!open) {
      setQuery("");
      setActive(0);
    }
  }, [open]);

  function go(href: string) {
    setOpen(false);
    router.push(href);
  }

  return (
    <Modal
      open={open}
      onOpenChange={setOpen}
      title="Command palette"
      description="Jump to a page or start an action."
      size="md"
    >
      <div className="relative">
        <Search size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-soft" />
        <Input
          autoFocus
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setActive((value) => Math.min(value + 1, entries.length - 1));
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setActive((value) => Math.max(value - 1, 0));
            } else if (event.key === "Enter" && entries[active]) {
              go(entries[active].href);
            }
          }}
          placeholder="Search pages and actions…"
          className="pl-10"
        />
      </div>
      <div className="mt-3 max-h-[50vh] space-y-1 overflow-y-auto">
        {entries.length === 0 ? (
          <p className="py-8 text-center text-[12px] text-muted">No matches.</p>
        ) : (
          <>
            {filtered.map((action, index) => {
              const Icon = action.icon;
              return (
                <button
                  key={action.href + action.label}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => go(action.href)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-[12.5px] font-medium transition-colors",
                    index === active ? "bg-coral-50 text-coral-700" : "text-ink-soft hover:bg-surface-muted",
                  )}
                >
                  <Icon size={16} className={index === active ? "text-coral" : "text-muted"} />
                  <span className="flex-1">{action.label}</span>
                  <span className="text-[9.5px] uppercase tracking-wider text-muted-soft">open</span>
                </button>
              );
            })}
            {remote.length ? (
              <p className="px-3 pb-1 pt-2 text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">
                Matching objects
              </p>
            ) : null}
            {remote.map((item, index) => {
              const position = filtered.length + index;
              return (
                <button
                  key={`${item.detail}-${item.label}`}
                  onMouseEnter={() => setActive(position)}
                  onClick={() => go(item.href)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-[12px] transition-colors",
                    position === active ? "bg-coral-50 text-coral-700" : "text-ink-soft hover:bg-surface-muted",
                  )}
                >
                  <Search size={15} className={position === active ? "text-coral" : "text-muted"} />
                  <span className="min-w-0 flex-1 truncate">{item.label}</span>
                  <span className="text-[9.5px] text-muted-soft">{item.detail}</span>
                </button>
              );
            })}
          </>
        )}
      </div>
    </Modal>
  );
}
