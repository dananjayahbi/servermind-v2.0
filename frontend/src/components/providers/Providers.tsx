"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { eventStream, type StreamStatus } from "@/lib/events";
import { useAppStore } from "@/lib/store";
import { AppShell } from "@/components/layout/AppShell";
import { bootstrapSession } from "@/lib/api";
import type { LiveEvent } from "@/types";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 8000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

const invalidationMap: Record<string, string[][]> = {
  "connection.state": [["connections"], ["published"], ["analytics"], ["health"]],
  "published.changed": [["published"], ["connections"], ["analytics"], ["leases"]],
  "lease.changed": [["leases"], ["published"], ["analytics"], ["agents"]],
  "lease.queue": [["leases"], ["published"], ["analytics"]],
  "lease.reservation": [["leases"], ["published"], ["analytics"]],
  "lease.bundle": [["leases"], ["published"], ["analytics"]],
  "server.pool": [["leases"], ["published"], ["analytics"]],
  "access.changed": [["access"], ["analytics"]],
  "agent.changed": [["agents"], ["analytics"]],
  "command.changed": [["analytics"], ["logs"], ["logs-counts"]],
  "workflow.changed": [["workflows"], ["executions"], ["analytics"]],
  "config.changed": [["settings"], ["analytics"]],
  "approval.changed": [["approvals"], ["agents"], ["analytics"]],
  "context.changed": [["agents"]],
  "federation.changed": [["agents"], ["analytics"]],
  "system.hello": [["health"], ["analytics"], ["connections"]],
};

function LiveProvider({ children }: { children: React.ReactNode }) {
  const client = useQueryClient();
  const pushLog = useAppStore((state) => state.pushLog);
  const markEvent = useAppStore((state) => state.markEvent);
  const [status, setStatus] = useState<StreamStatus>("closed");

  useEffect(() => {
    let active = true;
    bootstrapSession().catch(() => undefined);
    const offStatus = eventStream.onStatus((next) => {
      if (active) setStatus(next);
    });
    const offEvent = eventStream.onEvent((event: LiveEvent) => {
      markEvent();
      if (event.type === "log.entry") {
        pushLog(event.payload as never);
        client.invalidateQueries({ queryKey: ["logs-counts"] });
        return;
      }
      if (event.type === "upload.progress" || event.type === "ping") return;
      const keys = invalidationMap[event.type];
      if (keys) {
        for (const key of keys) client.invalidateQueries({ queryKey: key });
      }
    });
    eventStream.connect();
    return () => {
      active = false;
      offStatus();
      offEvent();
    };
  }, [client, markEvent, pushLog]);

  return (
    <LiveStatusContext.Provider value={status}>
      <AppShell streamStatus={status}>{children}</AppShell>
    </LiveStatusContext.Provider>
  );
}

const LiveStatusContext = createContext<StreamStatus>("closed");
export function useLiveStatus() {
  return useContext(LiveStatusContext);
}

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <LiveProvider>{children}</LiveProvider>
    </QueryClientProvider>
  );
}
