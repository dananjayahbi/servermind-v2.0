"use client";

import { create } from "zustand";
import type { LogEntry } from "@/types";

export type Density = "comfortable" | "compact";
export type Motion = "full" | "reduced";
export type Palette = "warm" | "cool" | "sage";
export type Locale = "en" | "es" | "ar";

export const DEFAULT_WIDGETS = ["kpis", "heatmap", "leases", "deployments", "topology", "activity"];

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
  density: Density;
  motion: Motion;
  palette: Palette;
  locale: Locale;
  widgets: string[];
  onboardingDone: boolean;
  helpOpen: boolean;
  shortcutsOpen: boolean;
  notificationsOpen: boolean;
  acknowledged: string[];
  setDensity: (value: Density) => void;
  setMotion: (value: Motion) => void;
  setPalette: (value: Palette) => void;
  setLocale: (value: Locale) => void;
  setWidgets: (value: string[]) => void;
  completeOnboarding: () => void;
  setHelpOpen: (open: boolean) => void;
  setShortcutsOpen: (open: boolean) => void;
  setNotificationsOpen: (open: boolean) => void;
  acknowledge: (id: string) => void;
  acknowledgeAll: (ids: string[]) => void;
  hydratePreferences: () => void;
}

function save(key: string, value: unknown) {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(`servermind.${key}`, JSON.stringify(value));
  } catch {
    // ignore
  }
}

function load<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(`servermind.${key}`);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export const useAppStore = create<AppStore>((set, get) => ({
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
  density: "comfortable",
  motion: "full",
  palette: "warm",
  locale: "en",
  widgets: DEFAULT_WIDGETS,
  onboardingDone: false,
  helpOpen: false,
  shortcutsOpen: false,
  notificationsOpen: false,
  acknowledged: [],
  setDensity: (value) => {
    save("density", value);
    set({ density: value });
  },
  setMotion: (value) => {
    save("motion", value);
    set({ motion: value });
  },
  setPalette: (value) => {
    save("palette", value);
    set({ palette: value });
  },
  setLocale: (value) => {
    save("locale", value);
    set({ locale: value });
  },
  setWidgets: (value) => {
    save("widgets", value);
    set({ widgets: value });
  },
  completeOnboarding: () => {
    save("onboardingDone", true);
    set({ onboardingDone: true });
  },
  setHelpOpen: (open) => set({ helpOpen: open }),
  setShortcutsOpen: (open) => set({ shortcutsOpen: open }),
  setNotificationsOpen: (open) => set({ notificationsOpen: open }),
  acknowledge: (id) => {
    const next = Array.from(new Set([...get().acknowledged, id]));
    save("acknowledged", next);
    set({ acknowledged: next });
  },
  acknowledgeAll: (ids) => {
    const next = Array.from(new Set([...get().acknowledged, ...ids]));
    save("acknowledged", next);
    set({ acknowledged: next });
  },
  hydratePreferences: () => {
    set({
      density: load<Density>("density", "comfortable"),
      motion: load<Motion>("motion", "full"),
      palette: load<Palette>("palette", "warm"),
      locale: load<Locale>("locale", "en"),
      widgets: load<string[]>("widgets", DEFAULT_WIDGETS),
      onboardingDone: load<boolean>("onboardingDone", false),
      acknowledged: load<string[]>("acknowledged", []),
    });
  },
}));
