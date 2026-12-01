"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { BookOpen, FileText, Search } from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { ListSkeleton } from "@/components/ui/skeleton";
import { Markdown } from "@/components/docs/Markdown";
import { useDocPage, useDocSearch, useDocsIndex } from "@/lib/queries";

export default function DocsPage() {
  const index = useDocsIndex();
  const [query, setQuery] = useState("");
  const [slug, setSlug] = useState<string | null>(null);
  const search = useDocSearch(query);
  const page = useDocPage(slug);

  const entries = useMemo(() => index.data ?? [], [index.data]);
  const filtered = useMemo(() => {
    if (!query.trim()) return entries;
    return entries.filter(
      (entry) =>
        entry.title.toLowerCase().includes(query.toLowerCase()) ||
        entry.summary.toLowerCase().includes(query.toLowerCase()),
    );
  }, [entries, query]);
  const initialised = useRef(false);

  useEffect(() => {
    if (initialised.current || !entries.length) return;
    initialised.current = true;
    const requested =
      typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("slug");
    if (requested && entries.some((entry) => entry.slug === requested)) {
      setSlug(requested);
      return;
    }
    const preferred = entries.find((entry) => entry.slug === "QUICKSTART");
    setSlug((preferred ?? entries[0]).slug);
  }, [entries]);

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Documentation"
        title="Docs"
        description="Search the local documentation set. Pages ship with the app and are also readable offline."
        meta={
          <>
            <Badge tone="teal">{entries.length} pages</Badge>
            <Badge tone="muted">{search.data?.length ?? 0} search hits</Badge>
          </>
        }
      />
      <div className="grid gap-4 px-5 sm:px-7 xl:grid-cols-[320px_1fr]">
        <div className="space-y-3">
          <div className="relative">
            <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-soft" />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search docs…"
              className="pl-9"
            />
          </div>
          <Card>
            <CardBody className="max-h-[620px] space-y-1 overflow-auto pt-4">
              {index.isLoading ? <ListSkeleton rows={6} /> : null}
              {filtered.map((entry) => (
                <button
                  key={entry.slug}
                  onClick={() => setSlug(entry.slug)}
                  className={`flex w-full items-start gap-2 rounded-xl border px-3 py-2 text-left transition ${
                    slug === entry.slug
                      ? "border-teal/40 bg-teal/5"
                      : "border-line hover:border-teal/30 hover:bg-surface-muted/40"
                  }`}
                >
                  <FileText size={14} className="mt-0.5 shrink-0 text-muted-soft" />
                  <span>
                    <span className="block text-[11.5px] font-semibold text-ink">{entry.title}</span>
                    <span className="block text-[9.5px] text-muted">{entry.summary}</span>
                  </span>
                </button>
              ))}
              {!filtered.length && !index.isLoading ? (
                <EmptyState compact icon={<BookOpen size={16} />} title="No matching pages" />
              ) : null}
            </CardBody>
          </Card>
          {query.trim() && search.data?.length ? (
            <Card>
              <CardHeader icon={<Search size={14} />} title="Search results" />
              <CardBody className="space-y-1.5 pt-3">
                {search.data.slice(0, 8).map((hit) => (
                  <button
                    key={hit.slug}
                    onClick={() => setSlug(hit.slug)}
                    className="block w-full rounded-lg border border-line px-2.5 py-1.5 text-left hover:bg-surface-muted/40"
                  >
                    <span className="block text-[10.5px] font-semibold text-ink">{hit.title}</span>
                    <span className="block text-[9.5px] text-muted">{hit.snippet}</span>
                  </button>
                ))}
              </CardBody>
            </Card>
          ) : null}
        </div>

        <Card>
          <CardHeader
            icon={<BookOpen size={16} />}
            title={page.data?.title ?? "Documentation"}
            subtitle={page.data ? `${page.data.slug} · local file` : "Select a page"}
          />
          <CardBody className="max-h-[760px] overflow-auto pt-4">
            {page.isLoading ? <ListSkeleton rows={8} /> : null}
            {page.data ? <Markdown content={page.data.content} /> : null}
            {!page.isLoading && !page.data ? (
              <EmptyState compact icon={<BookOpen size={16} />} title="Select a page" />
            ) : null}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
