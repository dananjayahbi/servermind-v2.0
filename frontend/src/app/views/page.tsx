"use client";

import { useState } from "react";
import { Filter, Pin, Play, Plus, Save, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/input";
import { ListSkeleton } from "@/components/ui/skeleton";
import { useSavedSearches } from "@/lib/queries";
import { apiDelete, apiPost, apiPut } from "@/lib/api";
import { errorMessage, relative } from "@/lib/utils";

export default function ViewsPage() {
  const searches = useSavedSearches();
  const [form, setForm] = useState({ name: "", kind: "audit", query: "{}" });
  const [result, setResult] = useState<{ name: string; rows: unknown } | null>(null);

  const create = async () => {
    try {
      await apiPost("/api/v1/observability/saved-searches", {
        name: form.name,
        kind: form.kind,
        query: JSON.parse(form.query || "{}"),
        pinned: true,
      });
      setForm({ name: "", kind: "audit", query: "{}" });
      searches.refetch();
      toast.success("View saved");
    } catch (error) {
      toast.error("Could not save view", { description: errorMessage(error) });
    }
  };

  const run = async (id: string, name: string) => {
    try {
      const data = await apiPost<Record<string, unknown>>(`/api/v1/observability/saved-searches/${id}/run`, {});
      setResult({ name, rows: data });
    } catch (error) {
      toast.error("Could not run view", { description: errorMessage(error) });
    }
  };

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Operational lenses"
        title="Saved views"
        description="Store a filter set once and reopen it from anywhere. Views are server-side and survive a restart."
        meta={
          <>
            <Badge tone="teal">{searches.data?.length ?? 0} views</Badge>
            <Badge tone="muted">{searches.data?.filter((item) => item.pinned).length ?? 0} pinned</Badge>
          </>
        }
      />

      <div className="grid gap-4 px-5 sm:px-7 xl:grid-cols-[1.2fr_1fr]">
        <Card>
          <CardHeader icon={<Filter size={16} />} title="Saved views" subtitle="Click a view to run it; pin keeps it at the top." />
          <CardBody className="space-y-2 pt-4">
            {searches.isLoading ? <ListSkeleton rows={5} /> : null}
            {(searches.data ?? []).map((search) => (
              <div key={search.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="text-[12px] font-bold text-ink">{search.name}</p>
                    {search.pinned ? <Pin size={12} className="text-coral" /> : null}
                    <Badge tone="muted">{search.kind}</Badge>
                  </div>
                  <p className="mt-0.5 truncate font-mono text-[10px] text-muted">{JSON.stringify(search.query)}</p>
                  <p className="text-[9.5px] text-muted">last used {search.last_used_at ? relative(search.last_used_at) : "never"}</p>
                </div>
                <div className="flex gap-1">
                  <Button size="sm" variant="secondary" onClick={() => void run(search.id, search.name)}><Play size={13} /> Run</Button>
                  <Button size="sm" variant="ghost" onClick={() => apiPut(`/api/v1/observability/saved-searches/${search.id}`, { pinned: !search.pinned }).then(() => searches.refetch())}><Pin size={13} /></Button>
                  <Button size="sm" variant="ghost" onClick={() => apiDelete(`/api/v1/observability/saved-searches/${search.id}`).then(() => searches.refetch())}><Trash2 size={13} /></Button>
                </div>
              </div>
            ))}
            {!searches.data?.length && !searches.isLoading ? (
              <EmptyState compact icon={<Filter size={17} />} title="No saved views" description="Create a view from a filter set on the right." />
            ) : null}
          </CardBody>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader icon={<Plus size={16} />} title="New view" subtitle="Kind is audit, trace, or any saved search type." />
            <CardBody className="space-y-2 pt-4">
              <Field label="Name"><Input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field>
              <Field label="Kind"><Input value={form.kind} onChange={(event) => setForm({ ...form, kind: event.target.value })} /></Field>
              <Field label="Query JSON"><Textarea value={form.query} onChange={(event) => setForm({ ...form, query: event.target.value })} rows={5} className="font-mono text-[10.5px]" /></Field>
              <Button size="sm" onClick={() => void create()} disabled={!form.name}><Save size={14} /> Save view</Button>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<Play size={16} />} title={result ? result.name : "Result"} subtitle={result ? "Latest run" : "Run a view to inspect it."} />
            <CardBody className="pt-4">
              <pre className="max-h-[320px] overflow-auto rounded-xl border border-line bg-ink p-3 font-mono text-[10px] text-white">
                {result ? JSON.stringify(result.rows, null, 2) : "No result yet."}
              </pre>
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
