"use client";

import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  Bot,
  Brain,
  CheckCircle2,
  ClipboardList,
  GitBranch,
  Play,
  Save,
  Search,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  Workflow,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { KpiCard } from "@/components/charts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { ListSkeleton } from "@/components/ui/skeleton";
import {
  useAIDecisions,
  useAIOverview,
  useDeploymentReleases,
  useDeploymentTargets,
} from "@/lib/queries";
import { apiGet, apiPost, apiPut } from "@/lib/api";
import { errorMessage, relative } from "@/lib/utils";

const TABS = [
  { value: "overview", label: "Overview" },
  { value: "triage", label: "Triage & anomalies" },
  { value: "author", label: "Draft workflow" },
  { value: "risk", label: "Deploy risk" },
  { value: "memory", label: "Memory" },
  { value: "autonomy", label: "Autonomy" },
  { value: "decisions", label: "Decision traces" },
];

export default function IntelligencePage() {
  const [tab, setTab] = useState("overview");
  const [triage, setTriage] = useState<Record<string, unknown> | null>(null);
  const [anomalies, setAnomalies] = useState<Record<string, unknown> | null>(null);
  const [draft, setDraft] = useState<Record<string, unknown> | null>(null);
  const [risk, setRisk] = useState<Record<string, unknown> | null>(null);
  const [evals, setEvals] = useState<Record<string, unknown> | null>(null);
  const [regression, setRegression] = useState<Record<string, unknown> | null>(null);
  const [prompt, setPrompt] = useState("Check disk usage and run `df -h`");
  const [riskForm, setRiskForm] = useState({ release: "", target: "" });
  const [memory, setMemory] = useState({ server: "", key: "", value: "{}" });
  const [memoryEntries, setMemoryEntries] = useState<Record<string, unknown>[]>([]);
  const [autonomy, setAutonomy] = useState("suggest");
  const [policies, setPolicies] = useState("[]");
  const overview = useAIOverview();
  const decisions = useAIDecisions();
  const releases = useDeploymentReleases();
  const targets = useDeploymentTargets();
  const client = useQueryClient();

  useEffect(() => {
    if (!riskForm.release && releases.data?.length) setRiskForm((current) => ({ ...current, release: releases.data![0].release_id }));
    if (!riskForm.target && targets.data?.length) setRiskForm((current) => ({ ...current, target: targets.data![0].id }));
  }, [releases.data, targets.data, riskForm.release, riskForm.target]);

  useEffect(() => {
    apiGet<{ level: string; policies: unknown[] }>("/api/v1/ai/autonomy")
      .then((data) => {
        setAutonomy(data.level);
        setPolicies(JSON.stringify(data.policies ?? [], null, 2));
      })
      .catch(() => undefined);
  }, []);

  const refresh = () => {
    client.invalidateQueries({ queryKey: ["ai"] });
  };

  const action = useMutation({
    mutationFn: async ({ path, body, method = "POST" }: { path: string; body?: unknown; method?: string }) => {
      if (method === "PUT") return apiPut(path, body);
      return apiPost(path, body);
    },
    onSuccess: refresh,
    onError: (error) => toast.error("AI action failed", { description: errorMessage(error) }),
  });

  const run = async (kind: string) => {
    try {
      if (kind === "triage") setTriage(await apiGet("/api/v1/ai/triage?hours=24"));
      if (kind === "anomalies") setAnomalies(await apiGet("/api/v1/ai/anomalies?hours=24"));
      if (kind === "evals") setEvals(await apiGet("/api/v1/ai/evals/run"));
      if (kind === "regression") setRegression(await apiGet("/api/v1/ai/regression"));
      if (kind === "draft") {
        const result = await apiPost<Record<string, unknown>>("/api/v1/ai/workflows/draft", { prompt, save: false });
        setDraft(result);
        refresh();
      }
      if (kind === "risk") {
        setRisk(
          await apiGet(
            `/api/v1/ai/deploy-risk?release_id=${encodeURIComponent(riskForm.release)}&target_id=${encodeURIComponent(riskForm.target)}`,
          ),
        );
        refresh();
      }
    } catch (error) {
      toast.error("AI analysis failed", { description: errorMessage(error) });
    }
  };

  const loadMemory = async () => {
    try {
      const result = await apiGet<{ entries: Record<string, unknown>[] }>(
        `/api/v1/ai/memory/${encodeURIComponent(memory.server)}`,
      );
      setMemoryEntries(result.entries ?? []);
    } catch (error) {
      toast.error("Could not read memory", { description: errorMessage(error) });
    }
  };

  const saveMemory = async () => {
    try {
      await apiPut(`/api/v1/ai/memory/${encodeURIComponent(memory.server)}`, {
        key: memory.key,
        value: JSON.parse(memory.value || "{}"),
      });
      toast.success("Memory saved");
      void loadMemory();
    } catch (error) {
      toast.error("Could not save memory", { description: errorMessage(error) });
    }
  };

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Grounded assistance"
        title="Intelligence"
        description="Local, evidence-first assistance: explain commands, draft workflows, triage incidents, score deploy risk, synthesize runbooks, and keep decision traces."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => run("evals")}><CheckCircle2 size={14} /> Run evals</Button>
            <Button size="sm" onClick={() => setTab("triage")}><AlertTriangle size={14} /> Triage</Button>
          </div>
        }
        meta={
          <>
            <Badge tone={overview.data?.enabled ? "mint" : "muted"}>{overview.data?.enabled ? "enabled" : "disabled"}</Badge>
            <Badge tone="teal">autonomy · {overview.data?.autonomy ?? "suggest"}</Badge>
            <Badge tone="muted">{overview.data?.recent_decisions.length ?? 0} recent traces</Badge>
          </>
        }
      />

      <div className="space-y-5 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard icon={Brain} label="Autonomy" value={overview.data?.autonomy ?? "suggest"} sub="suggest → approve → execute" tone="violet" />
          <KpiCard icon={ClipboardList} label="Decision traces" value={decisions.data?.length ?? 0} sub="grounded evidence attached" tone="teal" />
          <KpiCard icon={ShieldCheck} label="Self-heal policies" value={overview.data?.self_heal_policies ?? 0} sub="policy-bound proposals" tone="coral" />
          <KpiCard icon={Activity} label="Eval score" value={String((evals?.score as number) ?? "—")} sub={evals ? `${evals.passed}/${evals.total} scenarios` : "run the suite"} tone="mint" />
        </div>

        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {tab === "overview" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Sparkles size={16} />} title="What this is" subtitle="No external model calls; every answer cites operational evidence." />
              <CardBody className="space-y-2 pt-4 text-[11.5px] leading-relaxed text-muted">
                <p><span className="font-semibold text-ink">Command explain</span> scores risk, lists side effects, and flags irreversible operations.</p>
                <p><span className="font-semibold text-ink">Draft workflow</span> turns a short request into a reviewable graph; saving is explicit.</p>
                <p><span className="font-semibold text-ink">Triage</span> reads audit warnings, failed deployments, and failed workflows.</p>
                <p><span className="font-semibold text-ink">Deploy risk</span> uses migrations, change size, dependency changes, and recent target failures.</p>
                <p><span className="font-semibold text-ink">Decision traces</span> preserve input, evidence, policy, output, and autonomy for review.</p>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<TerminalSquare size={16} />} title="Regression checks" action={<Button size="sm" variant="secondary" onClick={() => run("regression")}><Play size={13} /> Run</Button>} />
              <CardBody className="pt-4">
                {regression ? (
                  <div className="space-y-2 text-[11.5px] text-muted">
                    <p><span className="font-semibold text-ink">{String(regression.tool_count)}</span> tools · catalog {String(regression.catalog_version)}</p>
                    <Badge tone={regression.changed ? "amber" : "mint"}>{regression.changed ? "changed" : "stable"}</Badge>
                    <p className="break-all font-mono text-[10px]">{String(regression.message)}</p>
                  </div>
                ) : (
                  <p className="text-[11px] text-muted">Run the catalog hash baseline to detect prompt/tool contract drift.</p>
                )}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "triage" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<AlertTriangle size={16} />} title="Incident triage" subtitle="Audit, deployments, workflows, and metrics in one grounded summary." action={<Button size="sm" onClick={() => run("triage")}><Play size={13} /> Run</Button>} />
              <CardBody className="space-y-2 pt-4">
                {triage ? (
                  <>
                    <Badge tone={triage.severity === "high" ? "danger" : triage.severity === "medium" ? "amber" : "mint"}>{String(triage.severity)}</Badge>
                    <p className="text-[12px] font-semibold text-ink">{String(triage.summary)}</p>
                    <p className="text-[11px] text-muted">{String(triage.likely_cause)}</p>
                    <div className="space-y-1">
                      {(triage.next_steps as string[]).map((step) => <p key={step} className="text-[10.5px] text-muted">• {step}</p>)}
                    </div>
                  </>
                ) : <p className="text-[11px] text-muted">Run triage to inspect the current window.</p>}
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Activity size={16} />} title="Log anomalies" subtitle="Hourly z-score against the recent baseline." action={<Button size="sm" variant="secondary" onClick={() => run("anomalies")}><Play size={13} /> Run</Button>} />
              <CardBody className="space-y-1.5 pt-4">
                {anomalies ? (
                  <>
                    <p className="text-[11px] text-muted">{String(anomalies.summary)}</p>
                    {(anomalies.anomalies as Record<string, unknown>[]).map((item) => (
                      <div key={`${item.category}-${item.hour}`} className="rounded-lg border border-line px-2.5 py-2 text-[10.5px]">
                        <p className="font-semibold text-ink">{String(item.category)} · {String(item.summary)}</p>
                        <p className="text-muted">{String(item.count)} events · z {String(item.z_score)}</p>
                      </div>
                    ))}
                  </>
                ) : <p className="text-[11px] text-muted">Run anomaly detection.</p>}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "author" ? (
          <Card>
            <CardHeader icon={<Workflow size={16} />} title="Draft a workflow" subtitle="Describe the intent; the draft stays unpublished until you review it." />
            <CardBody className="space-y-3 pt-4">
              <Field label="Request"><Textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} rows={3} /></Field>
              <Button size="sm" onClick={() => run("draft")}><Sparkles size={14} /> Draft graph</Button>
              {draft ? (
                <div className="space-y-2">
                  <p className="text-[12px] font-semibold text-ink">{String((draft.draft as Record<string, unknown>)?.name)}</p>
                  <div className="space-y-1">
                    {((draft.draft as Record<string, unknown>)?.reasoning as string[] ?? []).map((line) => <p key={line} className="text-[10.5px] text-muted">• {line}</p>)}
                  </div>
                  <pre className="max-h-[320px] overflow-auto rounded-xl border border-line bg-ink p-3 font-mono text-[10px] text-white">{JSON.stringify(draft.draft, null, 2)}</pre>
                </div>
              ) : null}
            </CardBody>
          </Card>
        ) : null}

        {tab === "risk" ? (
          <Card>
            <CardHeader icon={<GitBranch size={16} />} title="Deploy risk" subtitle="Release, target, migrations, change size, and recent failures." />
            <CardBody className="space-y-3 pt-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Release">
                  <Select value={riskForm.release} onChange={(event) => setRiskForm({ ...riskForm, release: event.target.value })}>
                    <option value="">Select release</option>
                    {(releases.data ?? []).map((release) => <option key={release.id} value={release.release_id}>{release.release_id} · {release.app_name}</option>)}
                  </Select>
                </Field>
                <Field label="Target">
                  <Select value={riskForm.target} onChange={(event) => setRiskForm({ ...riskForm, target: event.target.value })}>
                    <option value="">Select target</option>
                    {(targets.data ?? []).map((target) => <option key={target.id} value={target.id}>{target.name}</option>)}
                  </Select>
                </Field>
              </div>
              <Button size="sm" onClick={() => run("risk")} disabled={!riskForm.release || !riskForm.target}><Play size={14} /> Score</Button>
              {risk ? (
                <div className="space-y-2">
                  <div className="flex items-center gap-2">
                    <Badge tone={risk.level === "high" ? "danger" : risk.level === "medium" ? "amber" : "mint"}>{String(risk.level)}</Badge>
                    <span className="text-[14px] font-bold text-ink">{String(risk.score)}/100</span>
                  </div>
                  {(risk.reasons as string[]).map((reason) => <p key={reason} className="text-[10.5px] text-muted">• {reason}</p>)}
                  <p className="text-[11px] font-semibold text-coral">{String(risk.recommendation)}</p>
                </div>
              ) : null}
            </CardBody>
          </Card>
        ) : null}

        {tab === "memory" ? (
          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader icon={<Bot size={16} />} title="Agent memory" subtitle="Per-server scratchpad for continuity across sessions." />
              <CardBody className="space-y-2 pt-4">
                <Field label="Published server id"><Input value={memory.server} onChange={(event) => setMemory({ ...memory, server: event.target.value })} /></Field>
                <div className="grid gap-2 sm:grid-cols-2">
                  <Field label="Key"><Input value={memory.key} onChange={(event) => setMemory({ ...memory, key: event.target.value })} /></Field>
                  <Field label="Value JSON"><Input value={memory.value} onChange={(event) => setMemory({ ...memory, value: event.target.value })} /></Field>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" onClick={loadMemory} disabled={!memory.server}><Search size={14} /> Load</Button>
                  <Button size="sm" onClick={saveMemory} disabled={!memory.server || !memory.key}><Save size={14} /> Save</Button>
                </div>
              </CardBody>
            </Card>
            <Card>
              <CardHeader icon={<Brain size={16} />} title="Entries" />
              <CardBody className="space-y-1.5 pt-4">
                {memoryEntries.length ? memoryEntries.map((entry) => (
                  <div key={String(entry.key)} className="rounded-lg border border-line px-2.5 py-2">
                    <p className="font-mono text-[10.5px] text-ink">{String(entry.key)}</p>
                    <p className="truncate font-mono text-[9.5px] text-muted">{JSON.stringify(entry.value)}</p>
                  </div>
                )) : <p className="text-[11px] text-muted">Load a server to inspect memory.</p>}
              </CardBody>
            </Card>
          </div>
        ) : null}

        {tab === "autonomy" ? (
          <Card>
            <CardHeader icon={<ShieldCheck size={16} />} title="Autonomy and self-healing" subtitle="Suggest, approve, execute, or self_heal. Actions stay policy-bound." />
            <CardBody className="space-y-3 pt-4">
              <Field label="Autonomy level">
                <Select value={autonomy} onChange={(event) => setAutonomy(event.target.value)}>
                  <option value="suggest">Suggest only</option>
                  <option value="approve">Require approval</option>
                  <option value="execute">Execute mapped actions</option>
                  <option value="self_heal">Self-heal mapped actions</option>
                </Select>
              </Field>
              <Field label="Self-heal policies" hint="JSON array">
                <Textarea value={policies} onChange={(event) => setPolicies(event.target.value)} rows={9} className="font-mono text-[10.5px]" />
              </Field>
              <Button
                size="sm"
                onClick={() => {
                  try {
                    action.mutate({ path: "/api/v1/ai/autonomy", method: "PUT", body: { level: autonomy, policies: JSON.parse(policies || "[]") } });
                    toast.success("Autonomy saved");
                  } catch (error) {
                    toast.error("Policies must be valid JSON", { description: errorMessage(error) });
                  }
                }}
              >
                <Save size={14} /> Save autonomy
              </Button>
            </CardBody>
          </Card>
        ) : null}

        {tab === "decisions" ? (
          <Card>
            <CardHeader icon={<ClipboardList size={16} />} title="Decision traces" subtitle="Input, evidence, output, policy, autonomy, and status." />
            <CardBody className="space-y-2 pt-4">
              {decisions.isLoading ? <ListSkeleton rows={6} /> : null}
              {(decisions.data ?? []).map((decision) => (
                <details key={decision.id} className="rounded-xl border border-line px-3 py-2">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-2">
                    <span className="text-[11.5px] font-semibold text-ink">{decision.kind}</span>
                    <span className="text-[10px] text-muted">{decision.status} · {decision.created_at ? relative(decision.created_at) : ""}</span>
                  </summary>
                  <div className="mt-2 grid gap-2 text-[10.5px] text-muted">
                    <p><span className="font-semibold text-ink">Evidence:</span> {decision.evidence.length} item(s)</p>
                    <pre className="max-h-[220px] overflow-auto rounded-lg bg-surface-muted/50 p-2 font-mono text-[9.5px]">{JSON.stringify(decision.output, null, 2)}</pre>
                  </div>
                </details>
              ))}
              {!decisions.data?.length && !decisions.isLoading ? <EmptyState compact icon={<ClipboardList size={17} />} title="No decisions yet" /> : null}
            </CardBody>
          </Card>
        ) : null}
      </div>
    </div>
  );
}
