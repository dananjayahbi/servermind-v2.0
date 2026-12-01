"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, FileText, Folder, RefreshCw, Save, Search, SplitSquareHorizontal } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/input";
import { ListSkeleton } from "@/components/ui/skeleton";
import { useConnections } from "@/lib/queries";
import { apiGet, apiPost, apiPut } from "@/lib/api";
import { cn, errorMessage } from "@/lib/utils";

interface Entry {
  name: string;
  path: string;
  size: number;
  mtime: string;
  mode: string;
  is_dir: boolean;
  is_file: boolean;
}

interface Listing {
  path: string;
  entries: Entry[];
  count: number;
  total: number;
}

export default function FilesPage() {
  const connections = useConnections();
  const connected = (connections.data ?? []).filter((item) => item.state === "CONNECTED");
  const [connectionId, setConnectionId] = useState("");
  const [path, setPath] = useState(".");
  const [listing, setListing] = useState<Listing | null>(null);
  const [selected, setSelected] = useState<Entry | null>(null);
  const [content, setContent] = useState("");
  const [original, setOriginal] = useState("");
  const [diff, setDiff] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!connectionId && connected.length) setConnectionId(connected[0].id);
  }, [connected, connectionId]);

  const load = async (target = path) => {
    if (!connectionId) return;
    setLoading(true);
    setError(null);
    try {
      const result = await apiGet<Listing>(
        `/api/v1/files/${connectionId}/list?path=${encodeURIComponent(target)}&limit=500`,
      );
      setListing(result);
      setPath(result.path);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (connectionId) void load(".");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connectionId]);

  const open = async (entry: Entry) => {
    if (entry.is_dir) {
      void load(entry.path);
      return;
    }
    setError(null);
    try {
      const result = await apiGet<{ content: string; encoding: string; binary: boolean; truncated: boolean }>(
        `/api/v1/files/${connectionId}/read?path=${encodeURIComponent(entry.path)}&max_bytes=1000000`,
      );
      setSelected(entry);
      setContent(result.content);
      setOriginal(result.content);
      setDiff(null);
      if (result.binary) toast.warning("Binary file: editing is disabled");
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const preview = async () => {
    if (!selected) return;
    try {
      const result = await apiPost<{ diff: string; changed: boolean; lines_added: number; lines_removed: number }>(
        `/api/v1/files/${connectionId}/diff`,
        { path: selected.path, content },
      );
      setDiff(result.diff || "No changes.");
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const save = async () => {
    if (!selected) return;
    try {
      await apiPut(`/api/v1/files/${connectionId}/write`, { path: selected.path, content });
      setOriginal(content);
      setDiff(null);
      toast.success(`Saved ${selected.name}`);
    } catch (err) {
      toast.error("Could not save file", { description: errorMessage(err) });
    }
  };

  const parent = path.split("/").filter(Boolean).slice(0, -1).join("/") || "/";

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Remote workspace"
        title="Files"
        description="Browse, inspect, edit, and diff a remote file without leaving the console. Writes are audited."
        meta={
          <>
            <Badge tone={connected.length ? "mint" : "amber"}>{connected.length} connected</Badge>
            <Badge tone="muted"><SplitSquareHorizontal size={11} /> master-detail</Badge>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Session">
            <select
              value={connectionId}
              onChange={(event) => setConnectionId(event.target.value)}
              className="h-10 rounded-xl border border-line bg-surface px-3 text-[12px] text-ink"
            >
              <option value="">Choose a connected session</option>
              {connected.map((connection) => (
                <option key={connection.id} value={connection.id}>{connection.display_name}</option>
              ))}
            </select>
          </Field>
          <Field label="Path" className="min-w-[240px] flex-1">
            <Input value={path} onChange={(event) => setPath(event.target.value)} className="font-mono text-[11px]" />
          </Field>
          <Button variant="secondary" onClick={() => void load(path)}><Search size={14} /> Open</Button>
          <Button variant="ghost" onClick={() => void load(parent)}><ArrowLeft size={14} /> Up</Button>
          <Button variant="ghost" onClick={() => void load(path)}><RefreshCw size={14} /></Button>
        </div>

        {error ? <InlineError message={error} /> : null}

        <div className="grid gap-4 xl:grid-cols-[340px_1fr]">
          <Card className="min-h-[520px]">
            <CardHeader icon={<Folder size={16} />} title="Directory" subtitle={listing ? `${listing.count} of ${listing.total} entries` : "No listing"} />
            <CardBody className="pt-4">
              {loading ? (
                <ListSkeleton rows={10} />
              ) : !listing?.entries.length ? (
                <EmptyState compact icon={<Folder size={17} />} title="Directory is empty" />
              ) : (
                <div className="max-h-[460px] space-y-0.5 overflow-y-auto pr-1">
                  {listing.entries.map((entry) => (
                    <button
                      key={entry.path}
                      onClick={() => void open(entry)}
                      className={cn(
                        "flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left transition-colors hover:bg-surface-muted",
                        selected?.path === entry.path && "bg-coral-50",
                      )}
                    >
                      {entry.is_dir ? <Folder size={14} className="text-amber" /> : <FileText size={14} className="text-muted-soft" />}
                      <span className="min-w-0 flex-1 truncate text-[11px] text-ink">{entry.name}</span>
                      <span className="text-[9px] text-muted-soft">{entry.is_dir ? "" : `${Math.ceil(entry.size / 1024)} KB`}</span>
                    </button>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>

          <Card className="min-h-[520px]">
            <CardHeader
              icon={<FileText size={16} />}
              title={selected?.path ?? "Select a file"}
              subtitle={selected ? `${selected.mode} · ${selected.size} bytes` : "Read, edit, diff, and save"}
              action={
                selected ? (
                  <div className="flex gap-1.5">
                    <Button size="sm" variant="secondary" onClick={() => void preview()}>Diff</Button>
                    <Button size="sm" onClick={() => void save()} disabled={content === original}><Save size={13} /> Save</Button>
                  </div>
                ) : null
              }
            />
            <CardBody className="space-y-3 pt-4">
              {!selected ? (
                <EmptyState compact icon={<FileText size={17} />} title="No file selected" description="Choose a file from the directory. The editor shows a unified diff before saving." />
              ) : (
                <>
                  <Textarea
                    value={content}
                    onChange={(event) => setContent(event.target.value)}
                    rows={18}
                    className="font-mono text-[10.5px] leading-relaxed"
                    spellCheck={false}
                  />
                  {diff ? (
                    <pre className="max-h-[260px] overflow-auto rounded-xl border border-line bg-ink p-3 font-mono text-[10px] leading-relaxed text-white">
                      {diff}
                    </pre>
                  ) : null}
                  <p className="text-[10px] text-muted">
                    {content === original ? "No local changes." : "Unsaved changes. Preview the diff before saving."}
                  </p>
                </>
              )}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
