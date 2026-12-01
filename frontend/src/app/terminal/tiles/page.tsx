"use client";

import { useEffect, useMemo, useState } from "react";
import { LayoutGrid, Plus, RefreshCw, Save, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useConnections } from "@/lib/queries";
import { cn } from "@/lib/utils";

interface Layout {
  name: string;
  columns: 1 | 2;
  panes: string[];
}

const KEY = "servermind.terminal.layouts";
const DEFAULT_LAYOUTS: Layout[] = [
  { name: "Focus", columns: 1, panes: ["", "", "", ""] },
  { name: "Quad", columns: 2, panes: ["", "", "", ""] },
  { name: "Side by side", columns: 2, panes: ["", "", "", ""] },
];

function loadLayouts(): Layout[] {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Layout[]) : DEFAULT_LAYOUTS;
  } catch {
    return DEFAULT_LAYOUTS;
  }
}

export default function TiledTerminalPage() {
  const connections = useConnections();
  const connected = (connections.data ?? []).filter((item) => item.state === "CONNECTED");
  const [layouts, setLayouts] = useState<Layout[]>(DEFAULT_LAYOUTS);
  const [active, setActive] = useState(0);
  const [name, setName] = useState("");

  useEffect(() => setLayouts(loadLayouts()), []);
  const layout: Layout = layouts[active] ?? layouts[0] ?? DEFAULT_LAYOUTS[0];
  const paneCount = layout.columns === 2 ? 4 : 2;

  const persist = (items: Layout[]) => {
    setLayouts(items);
    localStorage.setItem(KEY, JSON.stringify(items));
  };

  const update = (next: Layout) => {
    persist(layouts.map((item, index) => (index === active ? next : item)));
  };

  useEffect(() => {
    if (!layout.panes.every((pane) => !pane) || !connected.length) return;
    const next = [...layout.panes];
    connected.forEach((connection, index) => {
      if (index < 4) next[index] = connection.id;
    });
    persist(layouts.map((item, index) => (index === active ? { ...item, panes: next } : item)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected.length]);

  const saveLayout = () => {
    if (!name.trim()) {
      toast.error("Name the layout first");
      return;
    }
    persist([...layouts, { ...layout, name: name.trim() }]);
    setName("");
    toast.success("Layout saved");
  };

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Parallel work"
        title="Tiled terminal"
        description="Run several sessions at once. Each tile is a full PTY; layouts are saved locally."
        meta={
          <>
            <Badge tone="mint">{connected.length} connected</Badge>
            <Badge tone="muted">{layouts.length} layouts</Badge>
          </>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Input value={name} onChange={(event) => setName(event.target.value)} placeholder="Layout name" className="w-36" />
            <Button size="sm" variant="secondary" onClick={saveLayout}><Save size={14} /> Save</Button>
            <Button size="sm" variant="ghost" onClick={() => update({ ...layout, columns: layout.columns === 2 ? 1 : 2 })}>
              <LayoutGrid size={14} /> {layout.columns === 2 ? "Single" : "Grid"}
            </Button>
          </div>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="flex flex-wrap gap-2">
          {layouts.map((item, index) => (
            <div key={`${item.name}-${index}`} className={cn("flex items-center gap-1 rounded-xl border px-2 py-1", index === active ? "border-coral/30 bg-coral-50" : "border-line bg-surface")}>
              <button onClick={() => setActive(index)} className="px-1 text-[11px] font-semibold text-ink">{item.name}</button>
              {index >= DEFAULT_LAYOUTS.length ? (
                <button
                  onClick={() => {
                    const next = layouts.filter((_, position) => position !== index);
                    persist(next.length ? next : DEFAULT_LAYOUTS);
                    setActive(0);
                  }}
                  className="text-muted-soft hover:text-danger"
                  aria-label={`Delete ${item.name}`}
                >
                  <Trash2 size={12} />
                </button>
              ) : null}
            </div>
          ))}
          <Button size="sm" variant="ghost" onClick={() => persist([...layouts, { name: `Layout ${layouts.length + 1}`, columns: 2, panes: ["", "", "", ""] }])}>
            <Plus size={13} /> New
          </Button>
        </div>

        <div className={cn("grid gap-3", layout.columns === 2 ? "grid-cols-1 lg:grid-cols-2" : "grid-cols-1")}>
          {Array.from({ length: paneCount }).map((_, index) => {
            const connectionId = layout.panes[index] || "";
            return (
              <Card key={index} className="overflow-hidden">
                <div className="flex items-center gap-2 border-b border-line px-3 py-2">
                  <span className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">Pane {index + 1}</span>
                  <select
                    value={connectionId}
                    onChange={(event) => {
                      const panes = [...layout.panes];
                      panes[index] = event.target.value;
                      update({ ...layout, panes });
                    }}
                    className="ml-auto h-8 max-w-[260px] rounded-lg border border-line bg-surface px-2 text-[10.5px] text-ink"
                  >
                    <option value="">Choose session</option>
                    {connected.map((connection) => (
                      <option key={connection.id} value={connection.id}>{connection.display_name}</option>
                    ))}
                  </select>
                  <Button size="iconSm" variant="ghost" onClick={() => setActive(active)} aria-label="Refresh pane"><RefreshCw size={12} /></Button>
                </div>
                {connectionId ? (
                  <iframe
                    key={`${connectionId}-${index}`}
                    title={`Terminal pane ${index + 1}`}
                    src={`/terminal/?connection=${connectionId}&tile=1`}
                    className="h-[360px] w-full border-0 bg-surface"
                  />
                ) : (
                  <div className="flex h-[360px] items-center justify-center text-[11px] text-muted">Choose a connected session for this pane.</div>
                )}
              </Card>
            );
          })}
        </div>
      </div>
    </div>
  );
}
