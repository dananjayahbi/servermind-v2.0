"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Bell,
  ChevronDown,
  Command,
  Menu,
  Search,
  Sparkles,
  Users,
} from "lucide-react";
import { useAppStore } from "@/lib/store";
import { cn, relative } from "@/lib/utils";
import type { StreamStatus } from "@/lib/events";
import { useAccessRequests, useHealth } from "@/lib/queries";
import { Badge } from "@/components/ui/badge";
import { Dropdown, DropdownItem, DropdownLabel, DropdownSeparator } from "@/components/ui/dropdown";

const titles: Record<string, string> = {
  dashboard: "Overview",
  servers: "Servers",
  sessions: "Sessions",
  leases: "Leases",
  access: "Access requests",
  agents: "Agents",
  terminal: "Terminal",
  workflows: "Workflows",
  analytics: "Analytics",
  logs: "Audit log",
  connect: "MCP setup",
  settings: "Settings",
};

export function Topbar({ streamStatus }: { streamStatus: StreamStatus }) {
  const pathname = usePathname();
  const router = useRouter();
  const setCommandOpen = useAppStore((state) => state.setCommandOpen);
  const setMobileNavOpen = useAppStore((state) => state.setMobileNavOpen);
  const lastEventAt = useAppStore((state) => state.lastEventAt);
  const health = useHealth();
  const access = useAccessRequests("PENDING");
  const segment = pathname.split("/").filter(Boolean)[0] ?? "dashboard";
  const title = titles[segment] ?? "Control room";

  const liveLabel =
    streamStatus === "open" ? "Live" : streamStatus === "connecting" ? "Syncing" : "Offline";
  const liveTone = streamStatus === "open" ? "bg-mint" : streamStatus === "connecting" ? "bg-amber" : "bg-muted-soft";

  return (
    <header className="sticky top-0 z-30 flex h-[64px] shrink-0 items-center gap-3 border-b border-line bg-canvas/85 px-4 backdrop-blur-xl sm:px-6">
      <button
        onClick={() => setMobileNavOpen(true)}
        className="flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-surface text-muted shadow-sm lg:hidden"
        aria-label="Open navigation"
      >
        <Menu size={17} />
      </button>

      <div className="min-w-0">
        <div className="flex items-center gap-1.5 text-[10px] font-medium text-muted-soft">
          <Link href="/dashboard" className="hover:text-coral">ServerMind</Link>
          <span>/</span>
          <span className="text-muted">{title}</span>
        </div>
        <h1 className="truncate font-display text-[15px] font-bold text-ink">{title}</h1>
      </div>

      <button
        onClick={() => setCommandOpen(true)}
        className="ml-auto hidden h-9 w-[250px] items-center gap-2 rounded-xl border border-line bg-surface px-3 text-left text-[11.5px] text-muted-soft shadow-sm transition-colors hover:border-line-strong sm:flex xl:w-[320px]"
      >
        <Search size={14} />
        <span className="flex-1">Search actions…</span>
        <kbd className="flex items-center gap-0.5 rounded-md border border-line bg-surface-muted px-1.5 py-0.5 text-[9px] font-semibold text-muted">
          <Command size={9} /> K
        </kbd>
      </button>

      <button
        onClick={() => setCommandOpen(true)}
        className="flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-surface text-muted shadow-sm sm:hidden"
        aria-label="Search"
      >
        <Search size={16} />
      </button>

      <div className="hidden items-center gap-2 rounded-full border border-line bg-surface px-3 py-1.5 shadow-sm md:flex">
        <span className={cn("h-1.5 w-1.5 rounded-full", liveTone)} />
        <span className="text-[10.5px] font-semibold text-ink">{liveLabel}</span>
        <span className="text-[10px] text-muted-soft">
          {lastEventAt ? relative(new Date(lastEventAt).toISOString()) : "events"}
        </span>
      </div>

      <div className="hidden items-center gap-1.5 rounded-full bg-teal/5 px-2.5 py-1.5 text-[10px] font-semibold text-teal xl:flex">
        <Sparkles size={11} />
        Local operator
      </div>

      <Dropdown
        trigger={
          <button
            className="relative flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-surface text-muted shadow-sm transition-colors hover:text-ink"
            aria-label="Notifications"
          >
            <Bell size={16} />
            {(access.data?.length ?? 0) > 0 ? (
              <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-coral px-1 text-[8.5px] font-bold text-white">
                {access.data?.length}
              </span>
            ) : null}
          </button>
        }
      >
        <DropdownLabel>Notifications</DropdownLabel>
        <DropdownItem onSelect={() => router.push("/access")}>
          <Users size={14} className="text-coral" />
          {access.data?.length ?? 0} pending access request(s)
        </DropdownItem>
        <DropdownItem onSelect={() => router.push("/sessions")}>
          <span className={cn("h-2 w-2 rounded-full", (health.data?.connections.CONNECTED ?? 0) > 0 ? "bg-mint" : "bg-muted-soft")} />
          {health.data?.connections.CONNECTED ?? 0} live connection(s)
        </DropdownItem>
        <DropdownSeparator />
        <DropdownItem onSelect={() => setCommandOpen(true)}>
          <Command size={14} />
          Open command palette
        </DropdownItem>
      </Dropdown>

      <Dropdown
        trigger={
          <button className="flex items-center gap-2 rounded-xl border border-line bg-surface py-1 pl-1 pr-2.5 shadow-sm transition-colors hover:border-line-strong">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-teal text-[10px] font-bold text-white">
              OP
            </span>
            <span className="hidden text-left sm:block">
              <span className="block text-[10.5px] font-bold leading-tight text-ink">Operator</span>
              <span className="block text-[9px] leading-tight text-muted">owner · local</span>
            </span>
            <ChevronDown size={12} className="text-muted-soft" />
          </button>
        }
      >
        <DropdownLabel>Session</DropdownLabel>
        <DropdownItem onSelect={() => router.push("/settings")}>
          <Badge tone="teal">Local</Badge>
          Data directory
        </DropdownItem>
        <DropdownItem onSelect={() => router.push("/connect")}>
          <Badge tone="coral">MCP</Badge>
          Client setup
        </DropdownItem>
        <DropdownSeparator />
        <DropdownItem disabled>
          <span className="text-[10px] text-muted">ServerMind {health.data?.version ?? "2.0.0"}</span>
        </DropdownItem>
      </Dropdown>
    </header>
  );
}
