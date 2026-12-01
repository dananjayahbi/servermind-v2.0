"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { apiPost } from "@/lib/api";
import { useAppStore } from "@/lib/store";

const SHORTCUTS: Record<string, string> = {
  d: "/dashboard",
  c: "/command",
  s: "/servers",
  f: "/fleet",
  l: "/leases",
  a: "/agents",
  w: "/workflows",
  p: "/deployments",
  o: "/observability",
  g: "/logs",
  x: "/data",
  v: "/developers",
  i: "/integrations",
  t: "/terminal",
  r: "/runbooks",
  m: "/connect",
};

export function PreferenceEffects() {
  const router = useRouter();
  const density = useAppStore((state) => state.density);
  const motion = useAppStore((state) => state.motion);
  const palette = useAppStore((state) => state.palette);
  const locale = useAppStore((state) => state.locale);
  const hydrate = useAppStore((state) => state.hydratePreferences);
  const setShortcutsOpen = useAppStore((state) => state.setShortcutsOpen);
  const setHelpOpen = useAppStore((state) => state.setHelpOpen);
  const setCommandOpen = useAppStore((state) => state.setCommandOpen);

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  useEffect(() => {
    const root = document.documentElement;
    root.dataset.density = density;
    root.dataset.motion = motion;
    root.dataset.palette = palette;
    root.lang = locale;
    root.dir = locale === "ar" ? "rtl" : "ltr";
  }, [density, motion, palette, locale]);

  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    const timer = window.setTimeout(() => {
      navigator.serviceWorker.register("/sw.js").catch(() => undefined);
    }, 1500);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    const beat = () => {
      apiPost("/api/v1/collaboration/presence", {
        location: window.location.pathname,
        cursor: null,
      }).catch(() => undefined);
    };
    beat();
    const timer = window.setInterval(beat, 30_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    let prefix: string | null = null;
    let timer: number | undefined;
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
      if (typing || event.metaKey || event.ctrlKey || event.altKey) {
        if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
          event.preventDefault();
          setCommandOpen(true);
        }
        return;
      }
      if (event.key === "?") {
        event.preventDefault();
        setShortcutsOpen(true);
        return;
      }
      if (event.key === "/") {
        event.preventDefault();
        setCommandOpen(true);
        return;
      }
      if (event.key === "Escape") {
        setHelpOpen(false);
        setShortcutsOpen(false);
        return;
      }
      if (prefix === "g") {
        const destination = SHORTCUTS[event.key.toLowerCase()];
        prefix = null;
        if (destination) {
          event.preventDefault();
          router.push(destination);
        }
        return;
      }
      if (event.key.toLowerCase() === "g") {
        prefix = "g";
        window.clearTimeout(timer);
        timer = window.setTimeout(() => {
          prefix = null;
        }, 1400);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.clearTimeout(timer);
    };
  }, [router, setCommandOpen, setHelpOpen, setShortcutsOpen]);

  return null;
}
