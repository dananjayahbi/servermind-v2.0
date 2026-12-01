"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  KeyRound,
  RadioTower,
  ServerCog,
  ShieldCheck,
  Sparkles,
  Terminal,
  Waypoints,
  Wifi,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input } from "@/components/ui/input";
import { Tabs } from "@/components/ui/controls";
import { CopyButton } from "@/components/ui/copy-button";
import { Skeleton } from "@/components/ui/skeleton";
import { useHealth, useMcpInfo } from "@/lib/queries";
import { cn } from "@/lib/utils";

export default function McpPage() {
  const mcp = useMcpInfo();
  const health = useHealth();
  const [apiKey, setApiKey] = useState("");
  const [clientId, setClientId] = useState("opencode");

  const selected = mcp.data?.clients.find((client) => client.id === clientId) ?? mcp.data?.clients[0];
  const rendered = useMemo(() => {
    if (!selected) return { snippet: "", command: "" };
    const key = apiKey.trim() || "smk_REPLACE_WITH_YOUR_AGENT_KEY";
    return {
      snippet: selected.snippet.replaceAll("smk_REPLACE_WITH_YOUR_AGENT_KEY", key),
      command: (selected.command ?? "").replaceAll("smk_REPLACE_WITH_YOUR_AGENT_KEY", key),
    };
  }, [selected, apiKey]);

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-coral" />
            Universal gateway
          </>
        }
        title="Connect an agent"
        description="One MCP endpoint for OpenCode, Claude Code, Cursor, VS Code, Claude Desktop, and any Streamable HTTP client."
        meta={
          <>
            <Badge tone="mint" dot>{mcp.data?.enabled ? "MCP online" : "MCP disabled"}</Badge>
            <Badge tone="teal">stateless HTTP</Badge>
            <Badge tone="muted">{mcp.data?.tools.length ?? 0} tools</Badge>
          </>
        }
        actions={
          <>
            <Link href="/agents"><Button variant="secondary"><KeyRound size={14} /> Manage keys</Button></Link>
            <CopyButton value={mcp.data?.url ?? ""} label="Copy endpoint" variant="secondary" size="md" />
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        {mcp.isError ? <InlineError title="Could not load MCP information" message={String(mcp.error)} /> : null}

        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader
              icon={<Waypoints size={15} />}
              title="Gateway"
              subtitle="Streamable HTTP, stateless, authenticated per request"
              action={<Badge tone={health.data?.mcp_enabled ? "mint" : "danger"} dot>{health.data?.mcp_enabled ? "listening" : "off"}</Badge>}
            />
            <CardBody className="space-y-4 pt-4">
              <div className="rounded-xl border border-line bg-surface-muted/60 p-3">
                <p className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">Endpoint</p>
                <code className="mt-1 block break-all font-mono text-[12px] text-ink">{mcp.data?.url ?? "…"}</code>
              </div>
              <div className="grid gap-2 sm:grid-cols-3">
                {[
                  { label: "Transport", value: mcp.data?.transport ?? "streamable-http", icon: RadioTower },
                  { label: "Session model", value: "stateless", icon: Wifi },
                  { label: "Auth", value: "agent bearer key", icon: ShieldCheck },
                ].map((item) => (
                  <div key={item.label} className="rounded-xl border border-line p-3">
                    <item.icon size={14} className="text-coral" />
                    <p className="mt-2 text-[9px] font-semibold uppercase tracking-wider text-muted-soft">{item.label}</p>
                    <p className="mt-0.5 text-[11.5px] font-bold text-ink">{item.value}</p>
                  </div>
                ))}
              </div>
              <div>
                <p className="mb-2 text-[9px] font-bold uppercase tracking-[0.14em] text-muted-soft">Tool catalogue</p>
                <div className="flex flex-wrap gap-1.5">
                  {mcp.isLoading ? (
                    Array.from({ length: 8 }).map((_, index) => <Skeleton key={index} className="h-6 w-24 rounded-full" />)
                  ) : (
                    mcp.data?.tools.map((tool) => <Badge key={tool} tone="teal">{tool}</Badge>)
                  )}
                </div>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<KeyRound size={15} />} title="Render with a key" subtitle="Paste a key to preview snippets" />
            <CardBody className="space-y-3 pt-4">
              <Field label="Agent API key" hint="stored only in this tab">
                <Input
                  type="password"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  placeholder="smk_…"
                  className="font-mono text-[11px]"
                />
              </Field>
              <div className="rounded-xl bg-amber/10 p-3 text-[10.5px] leading-relaxed text-[#7A4F0D]">
                <AlertTriangle size={12} className="mr-1 inline" />
                Use a key scoped to this client. Never share a key between agents; leases are isolated by agent id.
              </div>
              <Link href="/agents">
                <Button variant="soft" size="sm" className="w-full"><Sparkles size={13} /> Create a new agent key</Button>
              </Link>
            </CardBody>
          </Card>
        </div>

        <Card>
          <CardHeader
            icon={<ServerCog size={15} />}
            title="Client setup"
            subtitle="Copy the exact configuration for your client"
            action={<Badge tone="muted">{mcp.data?.clients.length ?? 0} clients</Badge>}
          />
          <CardBody className="pt-4">
            <Tabs
              value={clientId}
              onValueChange={setClientId}
              tabs={(mcp.data?.clients ?? []).map((client) => ({ value: client.id, label: client.name }))}
              className="mb-4"
            />
            {selected ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={selected.transport === "stdio" ? "teal" : "coral"}>{selected.transport}</Badge>
                  {selected.file ? <Badge tone="muted">{selected.file}</Badge> : null}
                  <span className="text-[11px] text-muted">{selected.description}</span>
                  <div className="ml-auto">
                    <CopyButton value={selected.snippet} label="Copy config" />
                  </div>
                </div>
                {rendered.command ? (
                  <div className="rounded-xl border border-line bg-[#101720] p-4">
                    <div className="mb-2 flex items-center gap-2">
                      <Terminal size={12} className="text-mint" />
                      <span className="text-[9px] font-bold uppercase tracking-[0.16em] text-white/40">Command</span>
                      <div className="ml-auto"><CopyButton value={rendered.command} label="Copy" variant="ghost" size="sm" /></div>
                    </div>
                    <code className="block break-all font-mono text-[11px] leading-relaxed text-[#8BE2B1]">{rendered.command}</code>
                  </div>
                ) : null}
                <div className="overflow-hidden rounded-xl border border-line bg-[#101720]">
                  <div className="flex items-center gap-2 border-b border-white/10 px-4 py-2.5">
                    <div className="flex gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-[#FF6B6B]/60" />
                      <span className="h-2.5 w-2.5 rounded-full bg-[#F2C94C]/60" />
                      <span className="h-2.5 w-2.5 rounded-full bg-[#2FBF71]/60" />
                    </div>
                    <span className="ml-2 font-mono text-[9.5px] text-white/30">{selected.file ?? "config"}</span>
                    <div className="ml-auto"><CopyButton value={rendered.snippet} label="Copy" variant="ghost" size="sm" /></div>
                  </div>
                  <pre className="max-h-[420px] overflow-auto p-4 font-mono text-[10.5px] leading-relaxed text-white/70">{rendered.snippet}</pre>
                </div>
              </div>
            ) : (
              <EmptyState compact icon={<Waypoints size={18} />} title="No client templates" description="The MCP gateway did not return any client snippets." />
            )}
          </CardBody>
        </Card>

        <div className="grid gap-4 md:grid-cols-3">
          {[
            {
              title: "1 · Create a key",
              body: "Create a named agent key for each client. The key is hashed at rest and can be revoked instantly.",
              icon: KeyRound,
              href: "/agents",
              cta: "Open agents",
            },
            {
              title: "2 · Add the endpoint",
              body: "Use Streamable HTTP when the client supports it. Otherwise use the stdio bridge command with the same key.",
              icon: RadioTower,
              href: "#",
              cta: "Endpoint above",
            },
            {
              title: "3 · Claim a server",
              body: "The agent lists published servers, claims one with an exclusive lease, and uses the lease id for every call.",
              icon: ShieldCheck,
              href: "/leases",
              cta: "View leases",
            },
          ].map((step) => (
            <Card key={step.title} className="p-5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-coral-50 text-coral">
                <step.icon size={16} />
              </div>
              <p className="mt-3 text-[12.5px] font-bold text-ink">{step.title}</p>
              <p className="mt-1 text-[11px] leading-relaxed text-muted">{step.body}</p>
              {step.href !== "#" ? (
                <Link href={step.href} className="mt-3 inline-flex items-center gap-1 text-[10.5px] font-semibold text-coral hover:underline">
                  {step.cta} <ExternalLink size={10} />
                </Link>
              ) : (
                <span className="mt-3 inline-block text-[10.5px] font-semibold text-muted-soft">{step.cta}</span>
              )}
            </Card>
          ))}
        </div>
      </div>
    </div>
  );
}
