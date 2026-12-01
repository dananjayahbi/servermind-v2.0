"use client";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  BadgeCheck,
  BookOpen,
  Boxes,
  Download,
  ExternalLink,
  FileJson,
  FlaskConical,
  ListChecks,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Square,
  Trash2,
  Upload,
  Video,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { ListSkeleton } from "@/components/ui/skeleton";
import {
  useBenchmarks,
  useCertification,
  useDemoStatus,
  useEcosystemRegistry,
  useEcosystemTemplates,
  useProfiles,
  useWalkthroughs,
} from "@/lib/queries";
import { apiDelete, apiPost } from "@/lib/api";
import { errorMessage } from "@/lib/utils";
import type { V1ImportPreview } from "@/types";

const TABS = [
  { value: "templates", label: "Templates" },
  { value: "import", label: "v1 import" },
  { value: "demo", label: "Demo fleet" },
  { value: "registry", label: "Registry" },
  { value: "walkthroughs", label: "Walkthroughs" },
  { value: "certification", label: "Certification" },
  { value: "benchmarks", label: "Benchmarks" },
];

const KINDS = ["all", "workflow", "deploy", "runbook", "example"];

const STORAGE_KEY = "servermind.certification";

export default function EcosystemPage() {
  const [tab, setTab] = useState("templates");
  const [kind, setKind] = useState("all");
  const [templateName, setTemplateName] = useState("");
  const [profileId, setProfileId] = useState("");
  const [importText, setImportText] = useState("");
  const [preview, setPreview] = useState<V1ImportPreview | null>(null);
  const [publish, setPublish] = useState(false);
  const [hosts, setHosts] = useState(3);
  const [registryDraft, setRegistryDraft] = useState({
    id: "",
    name: "",
    kind: "template",
    version: "1.0.0",
    description: "",
    source_url: "",
    sha256: "",
    template: "",
  });
  const [done, setDone] = useState<Record<string, boolean>>({});
  const templates = useEcosystemTemplates(kind === "all" ? undefined : kind);
  const profiles = useProfiles();
  const demo = useDemoStatus();
  const registry = useEcosystemRegistry();
  const walkthroughs = useWalkthroughs();
  const certification = useCertification();
  const benchmarks = useBenchmarks();
  const client = useQueryClient();

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) setDone(JSON.parse(raw) as Record<string, boolean>);
    } catch {
      // ignore malformed local state
    }
  }, []);

  const toggleDone = (key: string) => {
    setDone((current) => {
      const next = { ...current, [key]: !current[key] };
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        // storage may be unavailable
      }
      return next;
    });
  };

  const action = useMutation({
    mutationFn: async ({ path, body, method }: { path: string; body?: unknown; method?: string }) =>
      method === "DELETE" ? apiDelete(path) : apiPost(path, body),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["ecosystem"] });
      toast.success("Ecosystem action completed");
    },
    onError: (error) => toast.error("Ecosystem action failed", { description: errorMessage(error) }),
  });

  const completed = useMemo(() => Object.values(done).filter(Boolean).length, [done]);
  const total = certification.data?.total ?? 0;
  const demoRunning = demo.data?.running ?? false;
  const result = benchmarks.data;

  const doPreview = async () => {
    try {
      const payload = JSON.parse(importText);
      const response = await apiPost<V1ImportPreview>("/api/v1/ecosystem/import/v1/preview", payload);
      setPreview(response);
      toast.success("Import preview ready");
    } catch (error) {
      toast.error("Preview failed", { description: errorMessage(error) });
    }
  };

  const doImport = async () => {
    try {
      const payload = JSON.parse(importText);
      await apiPost("/api/v1/ecosystem/import/v1", { config: payload, publish });
      toast.success("Import complete");
      setPreview(null);
      client.invalidateQueries({ queryKey: ["profiles"] });
      client.invalidateQueries({ queryKey: ["ecosystem"] });
    } catch (error) {
      toast.error("Import failed", { description: errorMessage(error) });
    }
  };

  const addRegistry = async () => {
    try {
      const body: Record<string, unknown> = {
        id: registryDraft.id || undefined,
        name: registryDraft.name,
        kind: registryDraft.kind,
        version: registryDraft.version,
        description: registryDraft.description,
        source_url: registryDraft.source_url,
        sha256: registryDraft.sha256,
      };
      if (registryDraft.kind === "template") {
        body.template = registryDraft.template ? JSON.parse(registryDraft.template) : null;
      }
      await apiPost("/api/v1/ecosystem/registry", body);
      toast.success("Registry entry added");
      setRegistryDraft({ id: "", name: "", kind: "template", version: "1.0.0", description: "", source_url: "", sha256: "", template: "" });
      client.invalidateQueries({ queryKey: ["ecosystem", "registry"] });
    } catch (error) {
      toast.error("Could not add entry", { description: errorMessage(error) });
    }
  };

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Ecosystem"
        title="Adoption"
        description="Start from something that works: templates, a guided v1.0 import, a loopback demo fleet, docs, walkthroughs, a community registry, and certification."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => client.invalidateQueries({ queryKey: ["ecosystem"] })}><RefreshCw size={14} /> Refresh</Button>
            {demoRunning ? (
              <Button size="sm" variant="secondary" onClick={() => action.mutate({ path: "/api/v1/ecosystem/demo/stop" })}><Square size={14} /> Stop demo</Button>
            ) : (
              <Button size="sm" onClick={() => action.mutate({ path: "/api/v1/ecosystem/demo/start", body: { hosts } })}><Play size={14} /> Start demo</Button>
            )}
          </div>
        }
        meta={
          <>
            <Badge tone={demoRunning ? "mint" : "muted"}>{demoRunning ? "demo running" : "demo stopped"}</Badge>
            <Badge tone="teal">{certification.data?.total ?? 0} checks</Badge>
            <Badge tone="amber">{String(result?.environment?.platform ?? "local")}</Badge>
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard icon={Boxes} label="Templates" value={templates.data?.length ?? 0} sub="workflows, recipes, runbooks, examples" tone="teal" />
          <KpiCard icon={FlaskConical} label="Demo hosts" value={demo.data?.hosts?.length ?? 0} sub={demoRunning ? "loopback only" : "not running"} tone={demoRunning ? "mint" : "coral"} />
          <KpiCard icon={Download} label="Registry" value={registry.data?.length ?? 0} sub="templates and plugins" tone="amber" />
          <KpiCard icon={ShieldCheck} label="Certification" value={`${completed}/${total || 0}`} sub="saved in this browser" tone="violet" />
        </div>

        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {tab === "templates" ? (
          <div className="space-y-3">
            <div className="flex flex-wrap gap-1.5">
              {KINDS.map((item) => (
                <Button key={item} size="sm" variant={kind === item ? "primary" : "secondary"} onClick={() => setKind(item)}>
                  {item}
                </Button>
              ))}
            </div>
            <div className="grid gap-3 xl:grid-cols-2">
              {(templates.data ?? []).map((template) => (
                <Card key={template.id}>
                  <CardBody className="space-y-2 pt-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="text-[12px] font-bold text-ink">{template.title}</p>
                        <p className="text-[9.5px] text-muted-soft">{template.id} · {template.difficulty}</p>
                      </div>
                      <Badge tone="teal">{template.kind}</Badge>
                    </div>
                    <p className="text-[11px] leading-relaxed text-muted">{template.summary}</p>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {template.tags.slice(0, 5).map((tag) => (
                        <span key={tag} className="rounded-full bg-surface-muted px-2 py-0.5 text-[9px] text-muted">{tag}</span>
                      ))}
                    </div>
                    {template.installable && template.kind === "workflow" ? (
                      <div className="flex items-end gap-2 pt-1">
                        <Field label="Name">
                          <Input value={templateName} onChange={(event) => setTemplateName(event.target.value)} placeholder={template.title} />
                        </Field>
                        <Button size="sm" onClick={() => action.mutate({ path: `/api/v1/ecosystem/templates/${encodeURIComponent(template.id)}/install`, body: { name: templateName || template.title } })}>
                          <Plus size={13} /> Install
                        </Button>
                      </div>
                    ) : null}
                    {template.installable && template.kind === "runbook" ? (
                      <div className="flex items-end gap-2 pt-1">
                        <Field label="Server">
                          <Select value={profileId} onChange={(event) => setProfileId(event.target.value)}>
                            <option value="">Select a profile…</option>
                            {(profiles.data ?? []).map((profile) => (
                              <option key={profile.id} value={profile.id}>{profile.display_name}</option>
                            ))}
                          </Select>
                        </Field>
                        <Button size="sm" disabled={!profileId} onClick={() => action.mutate({ path: `/api/v1/ecosystem/templates/${encodeURIComponent(template.id)}/install`, body: { profile_id: profileId } })}>
                          <Plus size={13} /> Install
                        </Button>
                      </div>
                    ) : null}
                    {!template.installable && template.route ? (
                      <a href={template.route} className="inline-flex items-center gap-1 pt-1 text-[10.5px] font-semibold text-teal">
                        Open {template.route} <ExternalLink size={11} />
                      </a>
                    ) : null}
                  </CardBody>
                </Card>
              ))}
              {!templates.data?.length && !templates.isLoading ? (
                <EmptyState compact icon={<Boxes size={16} />} title="No templates match" />
              ) : null}
            </div>
          </div>
        ) : null}

        {tab === "import" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Upload size={16} />} title="Paste a v1.0 config" subtitle="Validation never displays passwords; import is explicit." action={<Button size="sm" variant="secondary" onClick={doPreview}><ListChecks size={13} /> Preview</Button>} />
              <CardBody className="space-y-2 pt-4">
                <textarea
                  value={importText}
                  onChange={(event) => setImportText(event.target.value)}
                  spellCheck={false}
                  placeholder='{"schema_version": 1, "app_settings": {}, "server_profiles": [...]}'
                  className="h-[360px] w-full rounded-xl border border-line bg-surface p-3 font-mono text-[10.5px] text-ink outline-none focus:border-teal/50"
                />
                <label className="flex items-center gap-2 text-[11px] text-muted">
                  <input type="checkbox" checked={publish} onChange={(event) => setPublish(event.target.checked)} />
                  Publish imported profiles immediately (optional)
                </label>
                <div className="flex gap-2">
                  <Button size="sm" disabled={!preview?.ok} onClick={doImport}><Upload size={13} /> Import {preview ? `(${preview.counts.valid})` : ""}</Button>
                  <Button size="sm" variant="secondary" onClick={() => { setPreview(null); setImportText(""); }}>Clear</Button>
                </div>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<FileJson size={16} />} title="Preview" subtitle={preview ? `${preview.counts.valid} ready · ${preview.counts.invalid} invalid` : "Preview a config first"} />
              <CardBody className="max-h-[520px] space-y-2 overflow-auto pt-4">
                {!preview ? <EmptyState compact icon={<FileJson size={16} />} title="No preview yet" /> : null}
                {preview ? (
                  <>
                    {preview.profiles.map((profile, index) => (
                      <div key={`${profile.display_name}-${index}`} className="rounded-xl border border-line px-3 py-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-[11.5px] font-semibold text-ink">{profile.display_name || "(missing name)"}</p>
                          <Badge tone={profile.status === "ready" ? "mint" : "danger"}>{profile.status}</Badge>
                        </div>
                        <p className="text-[9.5px] text-muted">{profile.username}@{profile.hostname}:{profile.port} · {profile.auth_method}</p>
                        {profile.warnings.map((warning) => (
                          <p key={warning} className="text-[9.5px] text-amber">warning: {warning}</p>
                        ))}
                        {profile.errors.map((error) => (
                          <p key={error} className="text-[9.5px] text-danger">error: {error}</p>
                        ))}
                      </div>
                    ))}
                    {preview.warnings.length ? (
                      <div className="rounded-xl border border-amber/30 bg-amber/5 px-3 py-2 text-[10px] text-muted">
                        {preview.warnings.slice(0, 8).map((warning) => <p key={warning}>{warning}</p>)}
                      </div>
                    ) : null}
                  </>
                ) : null}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "demo" ? (
          <div className="grid gap-4 xl:grid-cols-[360px_1fr]">
            <Card>
              <CardHeader icon={<FlaskConical size={16} />} title="Demo fleet" subtitle="Loopback mock SSH hosts with exec and SFTP." />
              <CardBody className="space-y-2 pt-4">
                <Field label="Hosts (1–5)">
                  <Input type="number" min={1} max={5} value={hosts} onChange={(event) => setHosts(Number(event.target.value))} />
                </Field>
                <div className="flex gap-2">
                  <Button size="sm" disabled={demoRunning} onClick={() => action.mutate({ path: "/api/v1/ecosystem/demo/start", body: { hosts } })}><Play size={13} /> Start</Button>
                  <Button size="sm" variant="secondary" disabled={!demoRunning} onClick={() => action.mutate({ path: "/api/v1/ecosystem/demo/stop" })}><Square size={13} /> Stop</Button>
                </div>
                <p className="text-[10px] text-muted">{demo.data?.note ?? "Demo hosts bind 127.0.0.1 only."}</p>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Activity size={16} />} title="Hosts" subtitle={demoRunning ? "Running on loopback" : "Stopped"} />
              <CardBody className="space-y-2 pt-4">
                {(demo.data?.hosts ?? []).map((host, index) => (
                  <div key={index} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3 py-2">
                    <div>
                      <p className="text-[11.5px] font-semibold text-ink">{String(host.username)}@{String(host.host)}:{String(host.port)}</p>
                      <p className="text-[9.5px] text-muted">{String(host.root)}</p>
                    </div>
                    <Badge tone={host.running ? "mint" : "muted"}>{host.running ? "running" : "stopped"}</Badge>
                  </div>
                ))}
                {!demoRunning ? <EmptyState compact icon={<FlaskConical size={16} />} title="Demo fleet is stopped" /> : null}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "registry" ? (
          <div className="grid gap-4 xl:grid-cols-[380px_1fr]">
            <Card>
              <CardHeader icon={<Plus size={16} />} title="Add entry" subtitle="Plugins require a sha256 checksum and explicit enablement." />
              <CardBody className="space-y-2 pt-4">
                <Field label="Name"><Input value={registryDraft.name} onChange={(event) => setRegistryDraft({ ...registryDraft, name: event.target.value })} /></Field>
                <div className="grid grid-cols-2 gap-2">
                  <Field label="Kind">
                    <Select value={registryDraft.kind} onChange={(event) => setRegistryDraft({ ...registryDraft, kind: event.target.value })}>
                      <option value="template">template</option>
                      <option value="plugin">plugin</option>
                    </Select>
                  </Field>
                  <Field label="Version"><Input value={registryDraft.version} onChange={(event) => setRegistryDraft({ ...registryDraft, version: event.target.value })} /></Field>
                </div>
                <Field label="Description"><Input value={registryDraft.description} onChange={(event) => setRegistryDraft({ ...registryDraft, description: event.target.value })} /></Field>
                <Field label="Source URL"><Input value={registryDraft.source_url} onChange={(event) => setRegistryDraft({ ...registryDraft, source_url: event.target.value })} placeholder="https://…" /></Field>
                <Field label="SHA-256"><Input value={registryDraft.sha256} onChange={(event) => setRegistryDraft({ ...registryDraft, sha256: event.target.value })} placeholder="64 hex characters (plugins)" /></Field>
                {registryDraft.kind === "template" ? (
                  <Field label="Template JSON">
                    <textarea
                      value={registryDraft.template}
                      onChange={(event) => setRegistryDraft({ ...registryDraft, template: event.target.value })}
                      className="h-[120px] w-full rounded-xl border border-line bg-surface p-2 font-mono text-[10px] text-ink outline-none focus:border-teal/50"
                      placeholder='{"name": "...", "nodes": [...], "edges": [...]}'
                    />
                  </Field>
                ) : null}
                <Button size="sm" onClick={addRegistry}><Plus size={13} /> Add</Button>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Download size={16} />} title="Registry" subtitle="Bundled entries plus local additions." />
              <CardBody className="space-y-2 pt-4">
                {registry.isLoading ? <ListSkeleton rows={4} /> : null}
                {(registry.data ?? []).map((entry) => (
                  <div key={entry.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3 py-2">
                    <div>
                      <p className="text-[11.5px] font-semibold text-ink">{entry.name} <span className="text-muted-soft">v{entry.version}</span></p>
                      <p className="text-[9.5px] text-muted">{entry.description || entry.id} · {entry.author}</p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Badge tone={entry.kind === "plugin" ? "amber" : "teal"}>{entry.kind}</Badge>
                      {entry.bundled ? <Badge tone="muted">bundled</Badge> : null}
                      <Button size="sm" variant="secondary" disabled={!entry.installable} onClick={() => action.mutate({ path: `/api/v1/ecosystem/registry/${encodeURIComponent(entry.id)}/install`, body: {} })}>Install</Button>
                      {!entry.bundled ? (
                        <Button size="sm" variant="ghost" onClick={() => action.mutate({ path: `/api/v1/ecosystem/registry/${encodeURIComponent(entry.id)}`, method: "DELETE" })}><Trash2 size={13} /></Button>
                      ) : null}
                    </div>
                  </div>
                ))}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "walkthroughs" ? (
          <div className="grid gap-3 xl:grid-cols-2">
            {(walkthroughs.data ?? []).map((walkthrough) => (
              <Card key={walkthrough.id}>
                <CardHeader icon={<Video size={16} />} title={walkthrough.title} subtitle={`${Math.round(walkthrough.duration_sec / 60)} min · ${walkthrough.route}`} />
                <CardBody className="space-y-2 pt-4">
                  <p className="text-[11px] text-muted">{walkthrough.summary}</p>
                  <ol className="list-decimal space-y-1 pl-5 text-[10.5px] text-muted">
                    {walkthrough.steps.map((step) => <li key={step}>{step}</li>)}
                  </ol>
                  {walkthrough.video_url ? (
                    <video controls className="w-full rounded-xl border border-line" src={walkthrough.video_url} />
                  ) : (
                    <p className="text-[9.5px] text-muted-soft">No video file bundled; follow the steps in the console.</p>
                  )}
                  <a href={walkthrough.route} className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-teal">Open walkthrough route <ExternalLink size={11} /></a>
                </CardBody>
              </Card>
            ))}
          </div>
        ) : null}

        {tab === "certification" ? (
          <div className="space-y-4">
            <Card>
              <CardBody className="pt-4 text-[11px] text-muted">
                {certification.data?.note ?? "Progress is stored in this browser."} Completed {completed} of {total}.
              </CardBody>
            </Card>
            <div className="grid gap-4 xl:grid-cols-2">
              {(certification.data?.sections ?? []).map((section) => (
                <Card key={section.id}>
                  <CardHeader icon={<BadgeCheck size={16} />} title={section.title} subtitle={`${section.items.length} checks`} />
                  <CardBody className="space-y-1.5 pt-4">
                    {section.items.map((item) => {
                      const key = `${section.id}:${item}`;
                      return (
                        <label key={key} className="flex cursor-pointer items-start gap-2 rounded-lg px-1 py-1 hover:bg-surface-muted/40">
                          <input type="checkbox" checked={Boolean(done[key])} onChange={() => toggleDone(key)} className="mt-0.5" />
                          <span className={`text-[11px] ${done[key] ? "text-muted-soft line-through" : "text-muted"}`}>{item}</span>
                        </label>
                      );
                    })}
                  </CardBody>
                </Card>
              ))}
            </div>
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" onClick={() => { setDone({}); window.localStorage.removeItem(STORAGE_KEY); }}><RefreshCw size={13} /> Reset progress</Button>
              <a href="/docs/CERTIFICATION"><Button size="sm" variant="ghost"><BookOpen size={13} /> Printed checklist</Button></a>
            </div>
          </div>
        ) : null}

        {tab === "benchmarks" ? (
          <Card>
            <CardHeader icon={<Activity size={16} />} title="Latest benchmark" subtitle={result?.available ? `Generated ${result.generated_at}` : "Run benchmarks/run_benchmarks.py"} />
            <CardBody className="space-y-3 pt-4">
              {!result?.available ? (
                <EmptyState compact icon={<Activity size={16} />} title="No benchmark result yet" />
              ) : (
                <>
                  <div className="grid gap-2 text-[10.5px] text-muted sm:grid-cols-3">
                    {Object.entries(result.environment ?? {}).map(([key, value]) => (
                      <div key={key} className="rounded-lg border border-line px-3 py-2">
                        <p className="text-[9px] font-bold uppercase tracking-[0.12em] text-muted-soft">{key}</p>
                        <p className="mt-0.5 font-semibold text-ink">{String(value)}</p>
                      </div>
                    ))}
                  </div>
                  <div className="overflow-x-auto rounded-xl border border-line">
                    <table className="w-full border-collapse text-[10.5px]">
                      <thead className="bg-surface-muted/50 text-left text-ink">
                        <tr>
                          <th className="px-3 py-2">Workload</th>
                          <th className="px-3 py-2">Iterations</th>
                          <th className="px-3 py-2">p50</th>
                          <th className="px-3 py-2">p95</th>
                          <th className="px-3 py-2">Rate/s</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(result.workloads ?? {}).map(([name, item]) => (
                          <tr key={name} className="border-t border-line text-muted">
                            <td className="px-3 py-1.5 font-semibold text-ink">{name}</td>
                            <td className="px-3 py-1.5">{item.iterations ?? item.events ?? "—"}</td>
                            <td className="px-3 py-1.5">{item.p50_ms ?? "—"} ms</td>
                            <td className="px-3 py-1.5">{item.p95_ms ?? "—"} ms</td>
                            <td className="px-3 py-1.5">{item.throughput_per_sec ?? "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="text-[9.5px] text-muted-soft">Local reference numbers, not a hosted claim. See docs/BENCHMARKS.md for caveats.</p>
                </>
              )}
            </CardBody>
          </Card>
        ) : null}
      </div>
    </div>
  );
}
