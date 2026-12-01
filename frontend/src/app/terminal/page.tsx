"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  ChevronDown,
  Copy,
  Maximize2,
  Minimize2,
  Plus,
  RefreshCw,
  Server,
  TerminalSquare,
  Trash2,
  Wifi,
  WifiOff,
} from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/feedback";
import { TerminalSkeleton } from "@/components/ui/skeleton";
import { useConnections, useProfiles } from "@/lib/queries";
import { bootstrapSession } from "@/lib/api";
import { cn, relative } from "@/lib/utils";
import type { Connection } from "@/types";

const buffers = new Map<string, string[]>();
const MAX_BUFFER = 1800;

function pushBuffer(id: string, chunk: string) {
  const list = buffers.get(id) ?? [];
  list.push(chunk);
  if (list.length > MAX_BUFFER) list.splice(0, list.length - MAX_BUFFER);
  buffers.set(id, list);
}

type WsState = "connecting" | "open" | "closed" | "error";

export default function TerminalPage() {
  const connections = useConnections();
  const profiles = useProfiles();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [wsState, setWsState] = useState<WsState>("connecting");
  const [expanded, setExpanded] = useState(false);
  const [ready, setReady] = useState(false);
  const bootQuery = useRef(false);

  const connected = useMemo(
    () => (connections.data ?? []).filter((connection) => connection.state === "CONNECTED"),
    [connections.data],
  );
  const selected = connections.data?.find((connection) => connection.id === selectedId) ?? null;

  useEffect(() => {
    if (bootQuery.current) return;
    bootQuery.current = true;
    const requested = new URLSearchParams(window.location.search).get("connection");
    setSelectedId(requested);
  }, []);

  useEffect(() => {
    if (!selectedId && connected.length) setSelectedId(connected[0].id);
  }, [connected, selectedId]);

  return (
    <div className={cn("flex flex-col", expanded ? "fixed inset-0 z-[60] bg-canvas p-3" : "pb-6")}>
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-sky" />
            Interactive shell
          </>
        }
        title="Terminal"
        description="A live PTY over the selected SSH session. The web shell is separate from agent command execution."
        meta={
          selected ? (
            <>
              <Badge tone={wsState === "open" ? "mint" : wsState === "connecting" ? "amber" : "danger"} dot>
                {wsState === "open" ? "PTY connected" : wsState === "connecting" ? "opening PTY" : "disconnected"}
              </Badge>
              <Badge tone="teal">{selected.display_name}</Badge>
              <span className="font-mono text-[10px] text-muted">{selected.username}@{selected.hostname}</span>
            </>
          ) : (
            <Badge tone="muted">No session selected</Badge>
          )
        }
        actions={
          <>
            <div className="relative">
              <Button variant="secondary" onClick={() => setSwitcherOpen((open) => !open)}>
                <Server size={14} />
                <span className="max-w-[150px] truncate">{selected?.display_name ?? "Choose session"}</span>
                <ChevronDown size={13} className={cn("transition-transform", switcherOpen && "rotate-180")} />
              </Button>
              {switcherOpen ? (
                <>
                  <button className="fixed inset-0 z-40" aria-label="Close session list" onClick={() => setSwitcherOpen(false)} />
                  <div className="absolute right-0 top-full z-50 mt-1 w-[290px] overflow-hidden rounded-xl border border-line bg-surface p-1.5 shadow-lift">
                    <p className="px-3 pb-1 pt-2 text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">
                      Connected sessions
                    </p>
                    {connected.length === 0 ? (
                      <p className="px-3 py-4 text-[11px] text-muted">No connected sessions.</p>
                    ) : (
                      connected.map((connection) => (
                        <button
                          key={connection.id}
                          onClick={() => {
                            setSelectedId(connection.id);
                            setSwitcherOpen(false);
                          }}
                          className={cn(
                            "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-surface-muted",
                            connection.id === selectedId && "bg-coral-50",
                          )}
                        >
                          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-teal-50 text-[9px] font-bold text-teal">
                            {connection.display_name.slice(0, 2).toUpperCase()}
                          </span>
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[11.5px] font-semibold text-ink">{connection.display_name}</p>
                            <p className="truncate font-mono text-[9.5px] text-muted">{connection.username}@{connection.hostname}</p>
                          </div>
                          <Badge tone="teal">{connection.kind}</Badge>
                        </button>
                      ))
                    )}
                    <Link href="/sessions" className="mt-1 block rounded-lg px-3 py-2 text-center text-[10.5px] font-semibold text-coral hover:bg-coral-50">
                      Manage sessions
                    </Link>
                  </div>
                </>
              ) : null}
            </div>
            {selected ? (
              <Button
                variant="secondary"
                onClick={() => {
                  const socket = (window as unknown as { __smReconnect?: () => void }).__smReconnect;
                  socket?.();
                }}
              >
                <RefreshCw size={14} /> Reconnect
              </Button>
            ) : null}
            <Button variant="secondary" onClick={() => setExpanded((value) => !value)}>
              {expanded ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
            </Button>
          </>
        }
      />

      <div className={cn("flex-1 px-5 sm:px-7", expanded && "min-h-0 px-0")}>
        {connections.isLoading ? (
          <TerminalSkeleton />
        ) : !selected ? (
          <EmptyState
            icon={<TerminalSquare size={24} />}
            title="No connected session"
            description="Publish a server or open a workflow connection, then return here to use the interactive PTY."
            action={
              <Link href="/sessions">
                <Button><Plus size={14} /> Open a connection</Button>
              </Link>
            }
          />
        ) : selected.state !== "CONNECTED" ? (
          <EmptyState
            icon={<WifiOff size={24} />}
            title={`Session is ${selected.state.toLowerCase()}`}
            description="The PTY can only attach to a connected SSH transport. Reconnect from Sessions when the server is reachable."
            action={
              <Link href="/sessions">
                <Button variant="secondary">Open sessions</Button>
              </Link>
            }
          />
        ) : (
          <div className="overflow-hidden rounded-2xl border border-[#222B33] bg-[#0C1116] shadow-[0_24px_60px_rgba(16,23,32,0.18)]">
            <div className="flex items-center gap-2 border-b border-white/10 px-4 py-2.5">
              <div className="flex gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#FF6B6B]/70" />
                <span className="h-2.5 w-2.5 rounded-full bg-[#F2C94C]/70" />
                <span className="h-2.5 w-2.5 rounded-full bg-[#2FBF71]/70" />
              </div>
              <span className="ml-2 truncate font-mono text-[10.5px] text-white/40">
                {selected.username}@{selected.hostname}:{selected.port} · {selected.kind}
              </span>
              <div className="ml-auto flex items-center gap-1.5">
                <span className={cn("flex items-center gap-1 text-[9.5px] font-semibold", wsState === "open" ? "text-mint" : "text-amber")}>
                  {wsState === "open" ? <Wifi size={11} /> : <WifiOff size={11} />}
                  {wsState}
                </span>
                <TerminalActions
                  connectionId={selected.id}
                  onClear={() => (window as unknown as { __smClear?: () => void }).__smClear?.()}
                  onCopy={() => {
                    const text = (buffers.get(selected.id) ?? []).join("");
                    navigator.clipboard.writeText(text).then(() => toast.success("Terminal copied"));
                  }}
                />
              </div>
            </div>
            <TerminalView
              key={selected.id}
              connection={selected}
              onState={setWsState}
              onReady={() => setReady(true)}
            />
          </div>
        )}
      </div>
    </div>
  );
}

function TerminalActions({
  connectionId,
  onClear,
  onCopy,
}: {
  connectionId: string;
  onClear: () => void;
  onCopy: () => void;
}) {
  return (
    <div className="flex items-center gap-1">
      <button onClick={onCopy} className="flex h-7 w-7 items-center justify-center rounded-lg text-white/40 hover:bg-white/10 hover:text-white" title="Copy buffer">
        <Copy size={12} />
      </button>
      <button onClick={onClear} className="flex h-7 w-7 items-center justify-center rounded-lg text-white/40 hover:bg-white/10 hover:text-white" title="Clear terminal">
        <Trash2 size={12} />
      </button>
    </div>
  );
}

function TerminalView({
  connection,
  onState,
  onReady,
}: {
  connection: Connection;
  onState: (state: WsState) => void;
  onReady: () => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const termRef = useRef<import("@xterm/xterm").Terminal | null>(null);
  const fitRef = useRef<import("@xterm/addon-fit").FitAddon | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const inputRef = useRef<{ dispose: () => void } | null>(null);
  const keepAliveRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const resizeRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [mounted, setMounted] = useState(false);

  const connect = useCallback(async () => {
    if (!termRef.current) return;
    inputRef.current?.dispose();
    if (keepAliveRef.current) clearInterval(keepAliveRef.current);
    wsRef.current?.close();
    onState("connecting");
    const session = await bootstrapSession(true);
    const url = `${session.ws_url.replace("/ws/events", `/ws/terminal/${connection.id}`)}?token=${encodeURIComponent(session.token)}`;
    const socket = new WebSocket(url);
    socket.binaryType = "arraybuffer";
    wsRef.current = socket;
    socket.onopen = () => {
      onState("open");
      const term = termRef.current;
      if (term) {
        socket.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
        inputRef.current = term.onData((data) => {
          if (socket.readyState === WebSocket.OPEN) socket.send(data);
        });
      }
      keepAliveRef.current = setInterval(() => {
        if (socket.readyState === WebSocket.OPEN) socket.send("\x00");
      }, 20000);
    };
    socket.onmessage = (message) => {
      const term = termRef.current;
      if (!term) return;
      let text = "";
      if (message.data instanceof ArrayBuffer) {
        text = new TextDecoder().decode(new Uint8Array(message.data));
      } else {
        text = String(message.data);
      }
      text = text.replace(/\x00/g, "");
      if (!text) return;
      pushBuffer(connection.id, text);
      term.write(text);
    };
    socket.onclose = () => {
      onState("closed");
      inputRef.current?.dispose();
      if (keepAliveRef.current) clearInterval(keepAliveRef.current);
      termRef.current?.writeln("\r\n\x1b[33m[PTY closed]\x1b[0m");
    };
    socket.onerror = () => {
      onState("error");
      socket.close();
    };
  }, [connection.id, onState]);

  useEffect(() => {
    let disposed = false;
    async function init() {
      const { Terminal } = await import("@xterm/xterm");
      const { FitAddon } = await import("@xterm/addon-fit");
      await import("@xterm/xterm/css/xterm.css");
      if (disposed || !containerRef.current) return;
      const term = new Terminal({
        theme: {
          background: "#0C1116",
          foreground: "#DDE3E8",
          cursor: "#2FBF71",
          cursorAccent: "#0C1116",
          selectionBackground: "rgba(242,107,58,0.28)",
          black: "#0C1116",
          brightBlack: "#5B6770",
          red: "#FF6B6B",
          brightRed: "#FF8787",
          green: "#2FBF71",
          brightGreen: "#63E6A0",
          yellow: "#F2C94C",
          brightYellow: "#FFE27A",
          blue: "#5AA9E6",
          brightBlue: "#8CC8F5",
          magenta: "#B18CFF",
          brightMagenta: "#D0BAFF",
          cyan: "#58D6D0",
          brightCyan: "#8CF0EB",
          white: "#DDE3E8",
          brightWhite: "#FFFFFF",
        },
        fontFamily: "'Cascadia Code', 'Fira Code', 'JetBrains Mono', Consolas, monospace",
        fontSize: 13,
        lineHeight: 1.35,
        cursorBlink: true,
        cursorStyle: "bar",
        scrollback: 5000,
        allowProposedApi: true,
      });
      const fit = new FitAddon();
      term.loadAddon(fit);
      term.open(containerRef.current);
      fit.fit();
      termRef.current = term;
      fitRef.current = fit;
      const buffer = buffers.get(connection.id) ?? [];
      for (const chunk of buffer) term.write(chunk);
      (window as unknown as { __smClear?: () => void }).__smClear = () => {
        term.clear();
        buffers.delete(connection.id);
      };
      (window as unknown as { __smReconnect?: () => void }).__smReconnect = () => connect();
      setMounted(true);
      onReady();
      await connect();
    }
    init();
    const observer = new ResizeObserver(() => {
      if (resizeRef.current) clearTimeout(resizeRef.current);
      resizeRef.current = setTimeout(() => {
        fitRef.current?.fit();
        const term = termRef.current;
        const socket = wsRef.current;
        if (term && socket?.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
        }
      }, 120);
    });
    if (containerRef.current) observer.observe(containerRef.current);
    return () => {
      disposed = true;
      observer.disconnect();
      if (resizeRef.current) clearTimeout(resizeRef.current);
      if (keepAliveRef.current) clearInterval(keepAliveRef.current);
      inputRef.current?.dispose();
      wsRef.current?.close();
      termRef.current?.dispose();
      termRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connection.id]);

  return (
    <div className="relative">
      <div ref={containerRef} className={cn("h-[calc(100vh-320px)] min-h-[420px] w-full", !mounted && "opacity-0")} />
      {!mounted ? <div className="absolute inset-0 overflow-hidden"><TerminalSkeleton /></div> : null}
    </div>
  );
}
