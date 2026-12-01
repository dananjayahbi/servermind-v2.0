"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  Bot,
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
  Waypoints,
} from "lucide-react";
import { useAppStore } from "@/lib/store";
import { Modal } from "@/components/ui/modal";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const actions = [
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard, keywords: "home dashboard" },
  { label: "Servers", href: "/servers", icon: Server, keywords: "profiles ssh hosts" },
  { label: "Sessions", href: "/sessions", icon: RadioTower, keywords: "connections live" },
  { label: "Leases", href: "/leases", icon: ShieldCheck, keywords: "claims exclusive" },
  { label: "Access requests", href: "/access", icon: KeyRound, keywords: "approve pending" },
  { label: "Agents", href: "/agents", icon: Bot, keywords: "keys mcp clients" },
  { label: "Terminal", href: "/terminal", icon: TerminalSquare, keywords: "shell pty" },
  { label: "Workflows", href: "/workflows", icon: GitBranch, keywords: "automation pipeline" },
  { label: "Deployments", href: "/deployments", icon: Rocket, keywords: "release deploy rollback artifact" },
  { label: "Analytics", href: "/analytics", icon: Activity, keywords: "metrics cpu memory" },
  { label: "Audit log", href: "/logs", icon: FileText, keywords: "events history" },
  { label: "MCP setup", href: "/mcp", icon: Waypoints, keywords: "claude code opencode cursor" },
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
  const router = useRouter();

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return actions;
    return actions.filter((action) =>
      `${action.label} ${action.keywords}`.toLowerCase().includes(term),
    );
  }, [query]);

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
              setActive((value) => Math.min(value + 1, filtered.length - 1));
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setActive((value) => Math.max(value - 1, 0));
            } else if (event.key === "Enter" && filtered[active]) {
              go(filtered[active].href);
            }
          }}
          placeholder="Search pages and actions…"
          className="pl-10"
        />
      </div>
      <div className="mt-3 max-h-[50vh] space-y-1 overflow-y-auto">
        {filtered.length === 0 ? (
          <p className="py-8 text-center text-[12px] text-muted">No matches.</p>
        ) : (
          filtered.map((action, index) => {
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
          })
        )}
      </div>
    </Modal>
  );
}
