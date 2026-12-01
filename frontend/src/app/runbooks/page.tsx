"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { BookOpen, Play, SquareTerminal } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/input";
import { ListSkeleton } from "@/components/ui/skeleton";
import { useConnections, useProfiles, useRunbooks } from "@/lib/queries";
import { apiPost } from "@/lib/api";
import { errorMessage } from "@/lib/utils";

function placeholders(content: string): string[] {
  return Array.from(new Set(Array.from(content.matchAll(/\{\{([a-zA-Z0-9_.-]+)\}\}/g)).map((match) => match[1])));
}

export default function RunbooksPage() {
  const profiles = useProfiles();
  const connections = useConnections();
  const [profileId, setProfileId] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState<string | null>(null);
  const [output, setOutput] = useState<string>("");

  useEffect(() => {
    if (!profileId && profiles.data?.length) setProfileId(profiles.data[0].id);
  }, [profiles.data, profileId]);

  const runbooks = useRunbooks(profileId || undefined);
  const runbook = useMemo(
    () => (runbooks.data ?? []).find((item) => item.id === selected) ?? null,
    [runbooks.data, selected],
  );
  const placeholdersList = useMemo(() => (runbook ? placeholders(runbook.content) : []), [runbook]);
  const connection = useMemo(
    () => (connections.data ?? []).find((item) => item.profile_id === profileId && item.state === "CONNECTED") ?? null,
    [connections.data, profileId],
  );

  const run = async () => {
    if (!runbook) return;
    if (!connection) {
      toast.error("No connected session for this profile", { description: "Open a session first." });
      return;
    }
    let command = runbook.content;
    for (const key of placeholdersList) command = command.split(`{{${key}}}`).join(values[key] ?? "");
    if (!command.trim()) {
      toast.error("Runbook is empty");
      return;
    }
    try {
      const result = await apiPost<{ stdout?: string; stderr?: string; exit_code?: number }>(
        `/api/v1/connections/${connection.id}/exec`,
        { command, timeout_sec: 300 },
      );
      setOutput(`${result.stdout ?? ""}${result.stderr ? `\n${result.stderr}` : ""}\n[exit ${result.exit_code ?? 0}]`);
      toast.success("Runbook finished");
    } catch (err) {
      toast.error("Runbook failed", { description: errorMessage(err) });
    }
  };

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Procedures"
        title="Runbooks"
        description="Turn a procedure into a button. Typed placeholders become inputs; execution stays on the selected session and is audited."
        meta={
          <>
            <Badge tone="teal">{runbooks.data?.length ?? 0} runbooks</Badge>
            <Badge tone={connection ? "mint" : "amber"}>{connection ? "session ready" : "no session"}</Badge>
          </>
        }
        actions={
          <Button size="sm" variant="secondary" onClick={() => void run()} disabled={!runbook || !connection}>
            <Play size={14} /> Run
          </Button>
        }
      />

      <div className="grid gap-4 px-5 sm:px-7 xl:grid-cols-[320px_1fr]">
        <Card>
          <CardHeader icon={<BookOpen size={16} />} title="Library" subtitle="Runbooks attached to the selected profile." />
          <CardBody className="space-y-3 pt-4">
            <select
              value={profileId}
              onChange={(event) => {
                setProfileId(event.target.value);
                setSelected(null);
              }}
              className="h-10 w-full rounded-xl border border-line bg-surface px-3 text-[12px] text-ink"
            >
              {(profiles.data ?? []).map((profile) => (
                <option key={profile.id} value={profile.id}>{profile.display_name}</option>
              ))}
            </select>
            {runbooks.isLoading ? <ListSkeleton rows={4} /> : null}
            <div className="space-y-1.5">
              {(runbooks.data ?? []).map((item) => (
                <button
                  key={item.id}
                  onClick={() => {
                    setSelected(item.id);
                    setValues({});
                    setOutput("");
                  }}
                  className={`w-full rounded-xl border px-3 py-2 text-left transition-colors ${selected === item.id ? "border-coral/30 bg-coral-50" : "border-line hover:bg-surface-muted"}`}
                >
                  <p className="text-[11.5px] font-semibold text-ink">{item.title}</p>
                  <p className="text-[9.5px] text-muted">{item.kind} · {item.tags.join(", ") || "no tags"}</p>
                </button>
              ))}
              {!runbooks.data?.length && !runbooks.isLoading ? (
                <EmptyState compact icon={<BookOpen size={16} />} title="No runbooks" description="Add runbooks from Fleet → Profile." />
              ) : null}
            </div>
          </CardBody>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader
              icon={<SquareTerminal size={16} />}
              title={runbook?.title ?? "Select a runbook"}
              subtitle={runbook ? `${runbook.kind} · ${placeholdersList.length} inputs` : "Typed inputs appear here."}
              action={
                connection ? (
                  <Badge tone="mint">{connection.display_name}</Badge>
                ) : (
                  <Link href="/servers" className="text-[10.5px] font-semibold text-coral">Connect a session</Link>
                )
              }
            />
            <CardBody className="space-y-3 pt-4">
              {runbook ? (
                <>
                  <pre className="max-h-[280px] overflow-auto rounded-xl border border-line bg-surface-muted/40 p-3 font-mono text-[10.5px] leading-relaxed text-ink">
                    {runbook.content}
                  </pre>
                  {placeholdersList.length ? (
                    <div className="grid gap-2 sm:grid-cols-2">
                      {placeholdersList.map((key) => (
                        <Field key={key} label={key}>
                          <Input value={values[key] ?? ""} onChange={(event) => setValues({ ...values, [key]: event.target.value })} />
                        </Field>
                      ))}
                    </div>
                  ) : null}
                  <Textarea value={output} readOnly rows={10} placeholder="Run output appears here." className="font-mono text-[10.5px]" />
                </>
              ) : (
                <EmptyState compact icon={<BookOpen size={17} />} title="Choose a runbook" description="The runner substitutes typed inputs and executes on the connected session." />
              )}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
