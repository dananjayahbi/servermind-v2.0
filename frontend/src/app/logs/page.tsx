"use client";

import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  Filter,
  RefreshCw,
  Search,
  TerminalSquare,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/input";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useLogs } from "@/lib/queries";
import { useAppStore } from "@/lib/store";
import { apiText } from "@/lib/api";
import { cn, downloadText, errorMessage, formatDate, relative } from "@/lib/utils";
import type { LogEntry } from "@/types";

const CATEGORIES = ["", "CONNECTION", "COMMAND", "CONFIG", "IPC", "SYSTEM", "SECURITY", "LEASE", "ACCESS", "WORKFLOW"];
const LEVELS = ["", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"];

const levelStyles: Record<string, string> = {
  DEBUG: "bg-[#F1EEE7] text-muted border-line",
  INFO: "bg-teal/5 text-teal border-teal/15",
  WARNING: "bg-amber/10 text-[#9A6411] border-amber/25",
  ERROR: "bg-danger/10 text-danger border-danger/20",
  CRITICAL: "bg-danger text-white border-danger",
};

export default function LogsPage() {
  const [category, setCategory] = useState("");
  const [level, setLevel] = useState("");
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [offset, setOffset] = useState(0);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [live, setLive] = useState(true);
  const liveLogs = useAppStore((state) => state.logs);
  const clearLive = useAppStore((state) => state.clearLogs);
  const limit = 100;
  const logs = useLogs({ limit, offset, category, level, search: debounced });
  const topRef = useRef<HTMLTableRowElement>(null);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(search), 300);
    return () => clearTimeout(timer);
  }, [search]);

  const merged = useMemo(() => {
    const map = new Map<string, LogEntry>();
    for (const entry of logs.data?.items ?? []) map.set(entry.id, entry);
    if (live && offset === 0) {
      for (const entry of liveLogs) {
        if (category && entry.category !== category) continue;
        if (level && entry.level !== level) continue;
        if (debounced && !`${entry.message} ${entry.action}`.toLowerCase().includes(debounced.toLowerCase())) continue;
        map.set(entry.id, entry);
      }
    }
    return Array.from(map.values()).sort((a, b) => b.timestamp.localeCompare(a.timestamp)).slice(0, limit);
  }, [logs.data, liveLogs, live, offset, category, level, debounced]);

  async function exportLogs() {
    try {
      const params = new URLSearchParams({ limit: "5000" });
      if (category) params.set("category", category);
      if (level) params.set("level", level);
      if (debounced) params.set("search", debounced);
      const text = await apiText(`/api/v1/logs/export?${params}`);
      downloadText(`servermind-audit-${new Date().toISOString().slice(0, 10)}.log`, text);
      toast.success("Audit log exported");
    } catch (error) {
      toast.error("Export failed", { description: errorMessage(error) });
    }
  }

  const total = logs.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / limit));
  const page = Math.floor(offset / limit) + 1;
  const liveCount = liveLogs.length;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-teal" />
            Tamper-evident trail
          </>
        }
        title="Audit log"
        description="Every connection, command, lease, key, and workflow transition, with actor and correlation id."
        meta={
          <>
            <Badge tone="teal">{total.toLocaleString()} persisted</Badge>
            <Badge tone={live ? "mint" : "muted"} dot>{live ? `${liveCount} live buffered` : "live paused"}</Badge>
            <Badge tone="muted">UTC timestamps</Badge>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => setLive((value) => !value)}>
              <span className={cn("h-2 w-2 rounded-full", live ? "bg-mint" : "bg-muted-soft")} />
              {live ? "Pause live" : "Resume live"}
            </Button>
            <Button variant="secondary" onClick={() => logs.refetch()}>
              <RefreshCw size={14} className={logs.isFetching ? "animate-spin" : ""} />
              Refresh
            </Button>
            <Button onClick={exportLogs}><Download size={14} /> Export</Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[220px] flex-1 sm:max-w-sm">
            <Search size={14} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-soft" />
            <Input value={search} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} placeholder="Search messages and actions…" className="pl-9" />
          </div>
          <div className="flex items-center gap-1.5">
            <Filter size={13} className="text-muted-soft" />
            <Select value={category} onChange={(event) => { setCategory(event.target.value); setOffset(0); }} className="h-10 w-[150px] text-[11.5px]">
              {CATEGORIES.map((value) => <option key={value} value={value}>{value || "All categories"}</option>)}
            </Select>
            <Select value={level} onChange={(event) => { setLevel(event.target.value); setOffset(0); }} className="h-10 w-[130px] text-[11.5px]">
              {LEVELS.map((value) => <option key={value} value={value}>{value || "All levels"}</option>)}
            </Select>
          </div>
          {(category || level || debounced) ? (
            <Button variant="ghost" size="sm" onClick={() => { setCategory(""); setLevel(""); setSearch(""); setDebounced(""); setOffset(0); }}>
              <X size={12} /> Clear
            </Button>
          ) : null}
          <span className="ml-auto text-[10.5px] text-muted-soft">{merged.length} shown</span>
        </div>

        {logs.isError ? <InlineError title="Could not load audit log" message={String(logs.error)} /> : null}

        {logs.isLoading ? (
          <TableSkeleton rows={9} cols={5} />
        ) : merged.length === 0 ? (
          <EmptyState icon={<TerminalSquare size={22} />} title="No audit entries" description="Actions performed by you, agents, and the system will appear here." />
        ) : (
          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px]">
                <thead>
                  <tr className="border-b border-line bg-surface-muted/50 text-left text-[9.5px] font-bold uppercase tracking-[0.12em] text-muted-soft">
                    <th className="px-4 py-3">Time</th>
                    <th className="px-3 py-3">Level</th>
                    <th className="px-3 py-3">Category</th>
                    <th className="px-3 py-3">Actor</th>
                    <th className="px-3 py-3">Event</th>
                    <th className="px-3 py-3" />
                  </tr>
                </thead>
                <tbody>
                  {merged.map((entry) => {
                    const open = expanded === entry.id;
                    return (
                      <Fragment key={entry.id}>
                        <tr
                          className={cn("border-b border-line/70 text-[11.5px] transition-colors hover:bg-surface-muted/40", open && "bg-surface-muted/60")}
                        >
                          <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[10px] text-muted" title={formatDate(entry.timestamp)}>
                            {relative(entry.timestamp)}
                          </td>
                          <td className="px-3 py-2.5">
                            <span className={cn("inline-flex rounded-md border px-1.5 py-0.5 text-[9px] font-bold uppercase", levelStyles[entry.level] ?? levelStyles.INFO)}>{entry.level}</span>
                          </td>
                          <td className="px-3 py-2.5"><Badge tone="muted">{entry.category}</Badge></td>
                          <td className="px-3 py-2.5">
                            <span className="text-[10.5px] font-semibold text-ink-soft">{entry.actor_name ?? entry.actor_type}</span>
                            {entry.actor_name && entry.actor_name !== entry.actor_type ? (
                              <span className="ml-1 text-[9px] uppercase text-muted-soft">{entry.actor_type}</span>
                            ) : null}
                          </td>
                          <td className="max-w-0 px-3 py-2.5">
                            <p className="truncate font-medium text-ink">{entry.message}</p>
                            <p className="truncate font-mono text-[9px] text-muted-soft">{entry.action}</p>
                          </td>
                          <td className="px-3 py-2.5 text-right">
                            <button onClick={() => setExpanded(open ? null : entry.id)} className="text-muted-soft hover:text-ink" aria-label="Toggle details">
                              <ChevronDown size={14} className={cn("transition-transform", open && "rotate-180")} />
                            </button>
                          </td>
                        </tr>
                        {open ? (
                          <tr key={`${entry.id}-detail`} className="border-b border-line bg-[#FBFAF7]">
                            <td colSpan={6} className="px-5 py-4">
                              <div className="grid gap-3 text-[10.5px] sm:grid-cols-3">
                                <div><p className="text-muted-soft">Timestamp</p><p className="font-mono text-ink">{formatDate(entry.timestamp)}</p></div>
                                <div><p className="text-muted-soft">Correlation</p><p className="font-mono text-ink">{entry.correlation_id ?? "—"}</p></div>
                                <div><p className="text-muted-soft">Connection</p><p className="font-mono text-ink">{entry.connection_id ?? "—"}</p></div>
                                <div><p className="text-muted-soft">Server</p><p className="font-mono text-ink">{entry.published_server_id ?? "—"}</p></div>
                                <div><p className="text-muted-soft">Chain</p><p className="font-mono text-[9.5px] text-ink">#{entry.seq ?? "—"} {entry.entry_hash ? `${entry.entry_hash.slice(0, 12)}…` : ""}</p></div>
                                <div><p className="text-muted-soft">Agent</p><p className="font-mono text-ink">{entry.agent_id ?? "—"}</p></div>
                                <div><p className="text-muted-soft">Lease</p><p className="font-mono text-ink">{entry.lease_id ?? "—"}</p></div>
                                <div><p className="text-muted-soft">Server</p><p className="font-mono text-ink">{entry.published_server_id ?? "—"}</p></div>
                              </div>
                              {entry.payload ? (
                                <pre className="mt-3 max-h-52 overflow-auto rounded-xl bg-[#101720] p-3 font-mono text-[10px] leading-relaxed text-white/70">
                                  {JSON.stringify(entry.payload, null, 2)}
                                </pre>
                              ) : null}
                            </td>
                          </tr>
                        ) : null}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        )}

        <div className="flex items-center justify-between">
          <p className="text-[10.5px] text-muted">Page {page} of {pages}</p>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))}>
              <ChevronLeft size={13} /> Previous
            </Button>
            <Button size="sm" variant="secondary" disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)}>
              Next <ChevronRight size={13} />
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
