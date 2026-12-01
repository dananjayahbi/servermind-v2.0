"use client";

import { useAppStore } from "@/lib/store";
import { Modal } from "@/components/ui/modal";

const GROUPS = [
  {
    label: "Global",
    items: [
      ["⌘ / Ctrl + K", "Command palette"],
      ["/", "Focus search"],
      ["?", "This shortcut sheet"],
      ["g then d", "Overview"],
      ["g then c", "Command center"],
      ["g then s", "Servers"],
      ["g then l", "Leases"],
      ["g then w", "Workflows"],
      ["g then p", "Deployments"],
      ["g then o", "Observability"],
      ["g then x", "Data & recovery"],
      ["g then i", "Integrations"],
      ["g then t", "Terminal"],
    ],
  },
  {
    label: "Preferences",
    items: [
      ["Topbar grid", "Density"],
      ["Topbar motion", "Reduced motion"],
      ["Topbar palette", "Warm, cool, sage"],
      ["Topbar globe", "Language and RTL"],
    ],
  },
];

export function ShortcutsDialog() {
  const open = useAppStore((state) => state.shortcutsOpen);
  const setOpen = useAppStore((state) => state.setShortcutsOpen);
  return (
    <Modal
      open={open}
      onOpenChange={setOpen}
      title="Keyboard shortcuts"
      description="ServerMind is keyboard-first. Sequences wait up to 1.4 seconds."
      size="md"
    >
      <div className="space-y-5">
        {GROUPS.map((group) => (
          <div key={group.label}>
            <p className="mb-2 text-[9px] font-bold uppercase tracking-[0.16em] text-muted-soft">{group.label}</p>
            <div className="space-y-1.5">
              {group.items.map(([keys, label]) => (
                <div key={keys} className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="text-[11.5px] text-muted">{label}</span>
                  <kbd className="rounded-md border border-line bg-surface-muted px-2 py-0.5 font-mono text-[10px] text-ink">{keys}</kbd>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </Modal>
  );
}
