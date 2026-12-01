"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "framer-motion";
import {
  Activity,
  BadgeCheck,
  Bot,
  Brain,
  ChevronLeft,
  ArrowRightLeft,
  BookOpen,
  Boxes,
  CircleHelp,
  Code2,
  Command,
  Database,
  FileText,
  Filter,
  FolderOpen,
  Gauge,
  GitBranch,
  HeartPulse,
  KeyRound,
  Layers,
  LayoutDashboard,
  Plug,
  RadioTower,
  Radar,
  Repeat,
  Rocket,
  Server,
  Settings,
  ShieldAlert,
  ShieldCheck,
  TerminalSquare,
  Users,
  Waypoints,
} from "lucide-react";
import { useAppStore } from "@/lib/store";
import { translate, type Locale } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { useAnalytics, useAccessRequests, useApprovals } from "@/lib/queries";
import { Badge } from "@/components/ui/badge";
import { Tooltip } from "@/components/ui/controls";

const groups = [
  {
    label: "Control",
    items: [
      { href: "/command", label: "Command center", icon: Command },
      { href: "/dashboard", label: "Overview", icon: LayoutDashboard },
      { href: "/servers", label: "Servers", icon: Server },
      { href: "/files", label: "Files", icon: FolderOpen },
      { href: "/runbooks", label: "Runbooks", icon: BookOpen },
      { href: "/compare", label: "Compare", icon: ArrowRightLeft },
      { href: "/views", label: "Saved views", icon: Filter },
      { href: "/fleet", label: "Fleet", icon: Layers },
      { href: "/sessions", label: "Sessions", icon: RadioTower },
      { href: "/leases", label: "Leases", icon: ShieldCheck },
      { href: "/access", label: "Access", icon: KeyRound, badge: "access" },
      { href: "/approvals", label: "Approvals", icon: ShieldAlert, badge: "approvals" },
      { href: "/agents", label: "Agents", icon: Bot },
    ],
  },
  {
    label: "Operate",
    items: [
      { href: "/terminal", label: "Terminal", icon: TerminalSquare },
      { href: "/workflows", label: "Workflows", icon: GitBranch },
      { href: "/deployments", label: "Deployments", icon: Rocket },
      { href: "/workflows/automation", label: "Automation", icon: Repeat },
      { href: "/intelligence", label: "Intelligence", icon: Brain },
      { href: "/analytics", label: "Analytics", icon: Activity },
      { href: "/observability", label: "Observability", icon: Radar },
      { href: "/logs", label: "Audit log", icon: FileText },
    ],
  },
  {
    label: "System",
    items: [
      { href: "/connect", label: "MCP setup", icon: Waypoints },
      { href: "/data", label: "Data", icon: Database },
      { href: "/developers", label: "Developers", icon: Code2 },
      { href: "/integrations", label: "Integrations", icon: Plug },
      { href: "/collaboration", label: "Collaboration", icon: Users },
      { href: "/scale", label: "Scale", icon: Gauge },
      { href: "/reliability", label: "Reliability", icon: HeartPulse },
      { href: "/ecosystem", label: "Ecosystem", icon: Boxes },
      { href: "/docs", label: "Docs", icon: BookOpen },
      { href: "/help", label: "Help", icon: CircleHelp },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

const LABEL_KEYS: Record<string, string> = {
  Overview: "overview",
  "Command center": "command",
  Servers: "servers",
  Fleet: "fleet",
  Sessions: "sessions",
  Leases: "leases",
  Access: "access",
  Approvals: "approvals",
  Agents: "agents",
  Terminal: "terminal",
  Workflows: "workflows",
  Deployments: "deployments",
  Automation: "automation",
  Analytics: "analytics",
  Observability: "observability",
  Intelligence: "intelligence",
  "Audit log": "audit",
  "MCP setup": "mcp",
  Data: "data",
  Developers: "developers",
  Integrations: "integrations",
  Collaboration: "collaboration",
  Scale: "scale",
  Reliability: "reliability",
  Ecosystem: "ecosystem",
  Docs: "docs",
  Help: "help",
  Settings: "settings",
};

export function Sidebar({ mobile = false }: { mobile?: boolean }) {
  const pathname = usePathname();
  const collapsed = useAppStore((state) => state.sidebarCollapsed);
  const toggle = useAppStore((state) => state.toggleSidebar);
  const setMobileNavOpen = useAppStore((state) => state.setMobileNavOpen);
  const locale = useAppStore((state) => state.locale) as Locale;
  const analytics = useAnalytics();
  const access = useAccessRequests("PENDING");
  const approvals = useApprovals("PENDING");
  const isCompact = collapsed && !mobile;
  const pending = access.data?.length ?? 0;
  const pendingApprovals = approvals.data?.length ?? 0;

  return (
    <aside
      className={cn(
        "relative z-10 flex h-full flex-col border-r border-line bg-surface/95 backdrop-blur-xl transition-[width] duration-300",
        isCompact ? "w-[78px]" : "w-[254px]",
      )}
    >
      <div className={cn("flex items-center gap-3 px-5 pb-4 pt-5", isCompact && "justify-center px-0")}>
        <div className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-[14px] bg-coral text-white shadow-[0_8px_20px_rgba(242,107,58,0.28)]">
          <Waypoints size={20} strokeWidth={2.4} />
          <span className="absolute -right-1 -top-1 h-3 w-3 rounded-full border-2 border-surface bg-mint" />
        </div>
        {!isCompact ? (
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-display text-[16px] font-extrabold tracking-tight text-ink">ServerMind</span>
              <span className="rounded-md bg-teal/5 px-1.5 py-0.5 text-[9px] font-bold text-teal">v2</span>
            </div>
            <p className="truncate text-[10px] font-medium tracking-wide text-muted">SSH control plane</p>
          </div>
        ) : null}
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-3 no-scrollbar">
        {groups.map((group) => (
          <div key={group.label}>
            {!isCompact ? (
              <p className="mb-1.5 px-3 text-[9px] font-bold uppercase tracking-[0.2em] text-muted-soft">
                {translate(locale, group.label.toLowerCase(), group.label)}
              </p>
            ) : (
              <div className="mx-auto mb-2 h-px w-6 bg-line" />
            )}
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const active =
                  pathname === item.href ||
                  (item.href !== "/dashboard" && pathname.startsWith(item.href + "/")) ||
                  (item.href === "/workflows" && pathname.startsWith("/workflows"));
                const Icon = item.icon;
                const link = (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => mobile && setMobileNavOpen(false)}
                    className={cn(
                      "group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-[12.5px] font-semibold transition-colors",
                      active ? "text-coral-700" : "text-muted hover:bg-[#F7F4EE] hover:text-ink",
                      isCompact && "justify-center px-0",
                    )}
                  >
                    {active ? (
                      <motion.span
                        layoutId="nav-active-bg"
                        className="absolute inset-0 rounded-xl nav-active"
                        transition={{ type: "spring", stiffness: 380, damping: 34 }}
                      />
                    ) : null}
                    <Icon
                      size={17}
                      strokeWidth={active ? 2.4 : 1.9}
                      className={cn("relative z-10 shrink-0", active ? "text-coral" : "text-muted group-hover:text-ink")}
                    />
                    {!isCompact ? (
                      <span className="relative z-10 flex-1">
                        {translate(locale, LABEL_KEYS[item.label] ?? item.label.toLowerCase(), item.label)}
                      </span>
                    ) : null}
                    {!isCompact && item.badge === "access" && pending > 0 ? (
                      <span className="relative z-10 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-coral px-1 text-[9.5px] font-bold text-white">
                        {pending > 9 ? "9+" : pending}
                      </span>
                    ) : null}
                    {!isCompact && item.badge === "approvals" && pendingApprovals > 0 ? (
                      <span className="relative z-10 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-amber px-1 text-[9.5px] font-bold text-white">
                        {pendingApprovals > 9 ? "9+" : pendingApprovals}
                      </span>
                    ) : null}
                    {!isCompact && item.href === "/sessions" && (analytics.data?.runtime.connections.CONNECTED ?? 0) > 0 ? (
                      <span className="relative z-10 flex items-center gap-1 text-[9.5px] font-semibold text-mint">
                        <span className="h-1.5 w-1.5 rounded-full bg-mint" />
                        {analytics.data?.runtime.connections.CONNECTED}
                      </span>
                    ) : null}
                  </Link>
                );
                return isCompact ? (
                  <Tooltip key={item.href} content={item.label} side="right">
                    {link}
                  </Tooltip>
                ) : (
                  link
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className={cn("border-t border-line p-3", isCompact && "px-2")}>
        {!isCompact ? (
          <div className="mb-2 rounded-xl border border-line bg-surface-muted p-3">
            <div className="flex items-center gap-2">
              <span className="relative flex h-2 w-2">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-mint opacity-50" />
                <span className="relative inline-flex h-2 w-2 rounded-full bg-mint" />
              </span>
              <span className="text-[10.5px] font-semibold text-ink">Rotational leasing on</span>
              <Badge tone="teal" className="ml-auto">local</Badge>
            </div>
            <p className="mt-1.5 text-[10px] leading-relaxed text-muted">
              {analytics.data?.kpis.published_available ?? 0} available ·{" "}
              {analytics.data?.kpis.active_leases ?? 0} leased
            </p>
          </div>
        ) : null}
        <button
          onClick={toggle}
          className={cn(
            "flex w-full items-center gap-2 rounded-xl px-3 py-2 text-[11px] font-semibold text-muted transition-colors hover:bg-surface-muted hover:text-ink",
            isCompact && "justify-center px-0",
          )}
          aria-label={isCompact ? "Expand sidebar" : "Collapse sidebar"}
        >
          {isCompact ? (
            <ChevronLeft size={15} className="rotate-180" />
          ) : (
            <>
              <ChevronLeft size={15} />
              <span>Collapse rail</span>
              <Command size={12} className="ml-auto opacity-40" />
            </>
          )}
        </button>
        {!isCompact ? (
          <div className="mt-1 flex items-center justify-between px-3 text-[9px] font-medium text-muted-soft">
            <span className="inline-flex items-center gap-1">
              <BadgeCheck size={10} /> v{analytics.data?.health.version ?? "2.0.0"}
            </span>
            <span>loopback only</span>
          </div>
        ) : null}
      </div>
    </aside>
  );
}
