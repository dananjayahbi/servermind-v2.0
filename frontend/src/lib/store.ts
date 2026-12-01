"use client";

import { create } from "zustand";
import type { LogEntry } from "@/types";

interface AppStore {
  sidebarCollapsed: boolean;
  toggleSidebar: () => void;
  mobileNavOpen: boolean;
  setMobileNavOpen: (open: boolean) => void;
  commandOpen: boolean;
  setCommandOpen: (open: boolean) => void;
  logs: LogEntry[];
  pushLog: (entry: LogEntry) => void;
  clearLogs: () => void;
  selectedConnectionId: string | null;
  setSelectedConnectionId: (id: string | null) => void;
  lastEventAt: number | null;
  markEvent: () => void;
}

export const useAppStore = create<AppStore>((set) => ({
  sidebarCollapsed: false,
  toggleSidebar: () => set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),
  mobileNavOpen: false,
  setMobileNavOpen: (open) => set({ mobileNavOpen: open }),
  commandOpen: false,
  setCommandOpen: (open) => set({ commandOpen: open }),
  logs: [],
  pushLog: (entry) =>
    set((state) => ({ logs: [entry, ...state.logs].slice(0, 800) })),
  clearLogs: () => set({ logs: [] }),
  selectedConnectionId: null,
  setSelectedConnectionId: (id) => set({ selectedConnectionId: id }),
  lastEventAt: null,
  markEvent: () => set({ lastEventAt: Date.now() }),
}));
