"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowRightLeft, GitCompare, Server } from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";
import { useDeploymentReleases, useProfiles, usePublished } from "@/lib/queries";
import { cn } from "@/lib/utils";

const FIELDS = ["hostname", "port", "username", "environment", "server_class", "tags", "status", "alias"];

export default function ComparePage() {
  const profiles = useProfiles();
  const published = usePublished();
  const releases = useDeploymentReleases();
  const [mode, setMode] = useState<"servers" | "releases">("servers");
  const [left, setLeft] = useState("");
  const [right, setRight] = useState("");

  const serverRows = useMemo(() => {
    return (profiles.data ?? []).map((profile) => {
      const pub = (published.data ?? []).find((item) => item.profile_id === profile.id);
      return { ...profile, ...pub, id: profile.id, label: profile.display_name };
    });
  }, [profiles.data, published.data]);

  const releaseRows = useMemo(
    () => (releases.data ?? []).map((release) => ({ ...release, id: release.id, label: `${release.release_id} · ${release.app_name}` })),
    [releases.data],
  );

  const rows = mode === "servers" ? serverRows : releaseRows;
  useEffect(() => {
    if (rows.length && !left) setLeft(rows[0].id);
    if (rows.length > 1 && !right) setRight(rows[1].id);
  }, [rows, left, right]);

  const leftRow = rows.find((item) => item.id === left);
  const rightRow = rows.find((item) => item.id === right);
  const fields = mode === "servers" ? FIELDS : ["release_id", "app_name", "status", "commit_sha", "branch", "built_at", "file_count", "env_keys", "dependencies"];

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Diff"
        title="Compare"
        description="Put two servers or two releases side by side. Changed fields are highlighted; missing values stay visible."
        meta={
          <>
            <Badge tone="teal">{serverRows.length} servers</Badge>
            <Badge tone="coral">{releaseRows.length} releases</Badge>
          </>
        }
        actions={
          <div className="flex rounded-xl border border-line bg-surface p-1">
            {(["servers", "releases"] as const).map((value) => (
              <button
                key={value}
                onClick={() => {
                  setMode(value);
                  setLeft("");
                  setRight("");
                }}
                className={cn("rounded-lg px-3 py-1.5 text-[11px] font-semibold capitalize", mode === value ? "bg-surface-muted text-ink shadow-sm" : "text-muted")}
              >
                {value}
              </button>
            ))}
          </div>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="grid gap-3 sm:grid-cols-2">
          {([["Left", left, setLeft], ["Right", right, setRight]] as const).map(([label, value, setter]) => (
            <Card key={label}>
              <CardHeader icon={<Server size={16} />} title={label} subtitle={`Choose a ${mode === "servers" ? "server" : "release"}`} />
              <CardBody className="pt-4">
                <select
                  value={value}
                  onChange={(event) => setter(event.target.value)}
                  className="h-10 w-full rounded-xl border border-line bg-surface px-3 text-[12px] text-ink"
                >
                  <option value="">Select</option>
                  {rows.map((row) => (
                    <option key={row.id} value={row.id}>{row.label}</option>
                  ))}
                </select>
              </CardBody>
            </Card>
          ))}
        </div>

        <Card>
          <CardHeader icon={<GitCompare size={16} />} title="Field comparison" subtitle={leftRow && rightRow ? `${leftRow.label} vs ${rightRow.label}` : "Choose both sides"} />
          <CardBody className="pt-4">
            {!leftRow || !rightRow ? (
              <EmptyState compact icon={<ArrowRightLeft size={17} />} title="Two items required" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[11.5px]">
                  <thead className="text-[9px] uppercase tracking-[0.14em] text-muted-soft">
                    <tr>
                      <th className="pb-2">Field</th>
                      <th className="pb-2">Left</th>
                      <th className="pb-2">Right</th>
                    </tr>
                  </thead>
                  <tbody>
                    {fields.map((field) => {
                      const leftValue = format((leftRow as Record<string, unknown>)[field]);
                      const rightValue = format((rightRow as Record<string, unknown>)[field]);
                      const changed = leftValue !== rightValue;
                      return (
                        <tr key={field} className={cn("border-t border-line/70", changed && "bg-amber/5")}>
                          <td className="py-2 font-mono text-[10.5px] text-muted">{field}</td>
                          <td className={cn("py-2 font-mono text-[10.5px]", changed ? "text-amber" : "text-ink")}>{leftValue}</td>
                          <td className={cn("py-2 font-mono text-[10.5px]", changed ? "text-amber" : "text-ink")}>{rightValue}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function format(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.join(", ") || "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
