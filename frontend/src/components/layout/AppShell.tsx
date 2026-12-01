"use client";

import { usePathname } from "next/navigation";
import { AnimatePresence, motion } from "framer-motion";
import { Sidebar } from "@/components/layout/Sidebar";
import { Topbar } from "@/components/layout/Topbar";
import { CommandPalette } from "@/components/layout/CommandPalette";
import type { StreamStatus } from "@/lib/events";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";

export function AppShell({
  children,
  streamStatus,
}: {
  children: React.ReactNode;
  streamStatus: StreamStatus;
}) {
  const pathname = usePathname();
  const sidebarCollapsed = useAppStore((state) => state.sidebarCollapsed);
  const mobileNavOpen = useAppStore((state) => state.mobileNavOpen);

  return (
    <div className="flex h-screen overflow-hidden bg-canvas">
      <div className="hidden lg:block">
        <Sidebar />
      </div>

      {mobileNavOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            className="absolute inset-0 bg-ink/25 backdrop-blur-sm"
            aria-label="Close navigation"
            onClick={() => useAppStore.getState().setMobileNavOpen(false)}
          />
          <div className="absolute inset-y-0 left-0 animate-in slide-in-from-left duration-300">
            <Sidebar mobile />
          </div>
        </div>
      ) : null}

      <div
        className={cn(
          "flex min-w-0 flex-1 flex-col transition-[padding] duration-300",
          sidebarCollapsed ? "lg:pl-0" : "lg:pl-0",
        )}
      >
        <Topbar streamStatus={streamStatus} />
        <main className="page-bg relative flex-1 overflow-y-auto scrollbar-thin">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={pathname}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.22, ease: "easeOut" }}
              className="min-h-full"
            >
              {children}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
      <CommandPalette />
    </div>
  );
}
