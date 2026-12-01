"use client";

import { useState } from "react";
import type { ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  BadgeCheck,
  Boxes,
  Check,
  ChevronRight,
  Compass,
  FileUp,
  GitBranch,
  HeartPulse,
  KeyRound,
  Layers,
  Network,
  Plus,
  RefreshCw,
  RotateCcw,
  ScanLine,
  ServerCog,
  ShieldAlert,
  ShieldCheck,
  ShieldQuestion,
  SquareStack,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Tabs } from "@/components/ui/controls";
import { CardGridSkeleton, ListSkeleton, TableSkeleton } from "@/components/ui/skeleton";
import {
  useFleetAddresses,
  useFleetAlerts,
  useFleetBlueprints,
  useFleetCertificates,
  useFleetDecommissions,
  useFleetDiscovery,
  useFleetGroups,
  useFleetHealth,
  useFleetHostKeys,
  useFleetImports,
  useFleetOverview,
  useFleetRecordings,
  useFleetTopology,
  useProfiles,
} from "@/lib/queries";
import { apiDelete, apiGet, apiPost, apiPut } from "@/lib/api";
import { cn, errorMessage, relative } from "@/lib/utils";
import type {
  AddressChange,
  DecommissionJob,
  DiscoveryJob,
  FleetHealthServer,
  FleetImport,
  FleetOverview,
  FleetTopology,
  HostKeyRecord,
  MetricAlert,
  PreflightResult,
  ServerGroup,
  ServerProfile,
} from "@/types";

const TABS = [
  { value: "overview", label: "Overview" },
  { value: "groups", label: "Groups" },
  { value: "imports", label: "Imports" },
  { value: "discovery", label: "Discovery" },
  { value: "blueprints", label: "Blueprints" },
  { value: "topology", label: "Topology" },
  { value: "trust", label: "Trust" },
  { value: "lifecycle", label: "Lifecycle" },
];

function envTone(environment?: string | null) {
  if (environment === "prod") return "coral" as const;
  if (environment === "staging") return "amber" as const;
  if (environment === "lab") return "violet" as const;
  return "teal" as const;
}

function healthTone(score: number) {
  if (score >= 90) return "mint" as const;
  if (score >= 75) return "teal" as const;
  if (score >= 60) return "amber" as const;
  return "danger" as const;
}

export default function FleetPage() {
  const client = useQueryClient();
  const [tab, setTab] = useState("overview");
  const overview = useFleetOverview();
  const health = useFleetHealth();
  const groups = useFleetGroups();
  const imports = useFleetImports();
  const discovery = useFleetDiscovery();
  const blueprints = useFleetBlueprints();
  const topology = useFleetTopology();
  const alerts = useFleetAlerts("open");
  const certificates = useFleetCertificates();
  const recordings = useFleetRecordings();
  const decommissions = useFleetDecommissions();
  const hostKeys = useFleetHostKeys();
  const addresses = useFleetAddresses();
  const profiles = useProfiles();

  const [groupOpen, setGroupOpen] = useState(false);
  const [editingGroup, setEditingGroup] = useState<ServerGroup | null>(null);
  const [groupForm, setGroupForm] = useState({ name: "", description: "", color: "teal", member_ids: [] as string[] });

  const [importOpen, setImportOpen] = useState(false);
  const [importForm, setImportForm] = useState({ source: "ssh_config", content: "", filename: "" });
  const [preview, setPreview] = useState<FleetImport | null>(null);

  const [discoveryOpen, setDiscoveryOpen] = useState(false);
  const [discoveryForm, setDiscoveryForm] = useState({ cidr: "192.168.1.0/28", ports: "22", note: "" });

  const [blueprintOpen, setBlueprintOpen] = useState(false);
  const [blueprintForm, setBlueprintForm] = useState({ name: "", description: "", spec: '{\n  "packages": [],\n  "services": [],\n  "directories": [],\n  "files": [],\n  "commands": []\n}' });

  const [edgeOpen, setEdgeOpen] = useState(false);
  const [edgeForm, setEdgeForm] = useState({ source_profile_id: "", target_profile_id: "", kind: "depends_on", label: "" });

  const [bulkAction, setBulkAction] = useState("maintenance_on");
  const [selectedProfiles, setSelectedProfiles] = useState<string[]>([]);
  const [deletingGroup, setDeletingGroup] = useState<ServerGroup | null>(null);
  const [preflight, setPreflight] = useState<{ profile: ServerProfile; result: PreflightResult } | null>(null);
  const [blastRadius, setBlastRadius] = useState<{ profile: { display_name: string }; affected: { display_name: string; depth: number }[]; affected_count: number } | null>(null);

  const servers = profiles.data ?? [];

  const refresh = () => {
    client.invalidateQueries({ queryKey: ["fleet"] });
    client.invalidateQueries({ queryKey: ["profiles"] });
    client.invalidateQueries({ queryKey: ["published"] });
    client.invalidateQueries({ queryKey: ["analytics"] });
  };

  const saveGroup = useMutation({
    mutationFn: () =>
      editingGroup
        ? apiPut<ServerGroup>(`/api/v1/fleet/groups/${editingGroup.id}`, groupForm)
        : apiPost<ServerGroup>("/api/v1/fleet/groups", groupForm),
    onSuccess: () => {
      toast.success(editingGroup ? "Group updated" : "Group created");
      setGroupOpen(false);
      setEditingGroup(null);
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const removeGroup = useMutation({
    mutationFn: (group: ServerGroup) => apiDelete(`/api/v1/fleet/groups/${group.id}`),
    onSuccess: () => {
      toast.success("Group deleted");
      setDeletingGroup(null);
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const runBulk = useMutation({
    mutationFn: () =>
      apiPost<{ batch_id: string; ok: number; total: number }>("/api/v1/fleet/bulk", {
        profile_ids: selectedProfiles,
        action: bulkAction,
        params: {
          note: "Fleet bulk maintenance",
          environment: "dev",
          tags: ["fleet"],
        },
      }),
    onSuccess: (result) => {
      toast.success(`Bulk ${bulkAction}`, { description: `${result.ok}/${result.total} succeeded` });
      setSelectedProfiles([]);
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const previewImport = useMutation({
    mutationFn: () => apiPost<FleetImport>("/api/v1/fleet/imports/preview", importForm),
    onSuccess: (result) => {
      setPreview(result);
      refresh();
    },
    onError: (error) => toast.error("Could not parse import", { description: errorMessage(error) }),
  });

  const commitImport = useMutation({
    mutationFn: (importId: string) =>
      apiPost<{ created: unknown[]; skipped: unknown[]; errors: unknown[] }>(
        `/api/v1/fleet/imports/${importId}/commit`,
        { include_duplicates: false, create_groups: true },
      ),
    onSuccess: (result) => {
      toast.success("Import committed", {
        description: `${result.created.length} created, ${result.skipped.length} skipped`,
      });
      setImportOpen(false);
      setPreview(null);
      setImportForm({ source: "ssh_config", content: "", filename: "" });
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createDiscovery = useMutation({
    mutationFn: () =>
      apiPost<DiscoveryJob>("/api/v1/fleet/discovery", {
        cidr: discoveryForm.cidr,
        ports: discoveryForm.ports.split(",").map((item) => Number(item.trim())).filter(Boolean),
        note: discoveryForm.note || null,
      }),
    onSuccess: () => {
      toast.success("Discovery requested", { description: "Approve it before running the scan." });
      setDiscoveryOpen(false);
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const discoveryAction = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "approve" | "run" | "promote" }) =>
      apiPost(`/api/v1/fleet/discovery/${id}/${action}`, action === "promote" ? {} : undefined),
    onSuccess: (_result, variables) => {
      toast.success(`Discovery ${variables.action}`);
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createBlueprint = useMutation({
    mutationFn: () => {
      let spec: Record<string, unknown>;
      try {
        spec = JSON.parse(blueprintForm.spec);
      } catch {
        throw new Error("Blueprint spec must be valid JSON");
      }
      return apiPost("/api/v1/fleet/blueprints", {
        name: blueprintForm.name,
        description: blueprintForm.description || null,
        spec,
      });
    },
    onSuccess: () => {
      toast.success("Blueprint created");
      setBlueprintOpen(false);
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const applyBlueprint = useMutation({
    mutationFn: ({ profileId, blueprintId, dryRun }: { profileId: string; blueprintId: string; dryRun: boolean }) =>
      apiPost<{ ok: boolean; steps: { description: string; status: string }[] }>(
        `/api/v1/profiles/${profileId}/blueprints/apply`,
        { blueprint_id: blueprintId, dry_run: dryRun, approved: true },
      ),
    onSuccess: (result, variables) => {
      toast.success(variables.dryRun ? "Blueprint plan ready" : "Blueprint applied", {
        description: `${result.steps.length} step(s)`,
      });
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const createEdge = useMutation({
    mutationFn: () => apiPost("/api/v1/fleet/topology/edges", edgeForm),
    onSuccess: () => {
      toast.success("Topology edge added");
      setEdgeOpen(false);
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const removeEdge = useMutation({
    mutationFn: (edgeId: string) => apiDelete(`/api/v1/fleet/topology/edges/${edgeId}`),
    onSuccess: () => {
      toast.success("Edge removed");
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const blast = useMutation({
    mutationFn: (profileId: string) =>
      apiGet<{ profile: { display_name: string }; affected: { display_name: string; depth: number }[]; affected_count: number }>(
        `/api/v1/fleet/topology/${profileId}/blast-radius`,
      ),
    onSuccess: (result) => setBlastRadius(result),
    onError: (error) => toast.error(errorMessage(error)),
  });

  const issueCertificate = useMutation({
    mutationFn: ({ profileId, ttl }: { profileId: string; ttl: number }) =>
      apiPost(`/api/v1/profiles/${profileId}/certificate`, { ttl_sec: ttl }),
    onSuccess: () => {
      toast.success("Certificate issued");
      refresh();
    },
    onError: (error) => toast.error("Certificate issuance failed", { description: errorMessage(error) }),
  });

  const acknowledgeAlert = useMutation({
    mutationFn: (alertId: string) => apiPost(`/api/v1/fleet/alerts/${alertId}/acknowledge`),
    onSuccess: () => {
      toast.success("Alert acknowledged");
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const hostKeyDecision = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: "approve" | "reject" }) =>
      apiPost(`/api/v1/fleet/host-keys/${id}/${decision}`),
    onSuccess: (_result, variables) => {
      toast.success(`Host key ${variables.decision}d`);
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const acknowledgeAddress = useMutation({
    mutationFn: (profileId: string) => apiPost(`/api/v1/profiles/${profileId}/address/acknowledge`),
    onSuccess: () => {
      toast.success("Address change acknowledged");
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const advanceDecommission = useMutation({
    mutationFn: (job: DecommissionJob) => apiPost(`/api/v1/fleet/decommissions/${job.id}/advance`),
    onSuccess: () => {
      toast.success("Decommission advanced");
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const cancelDecommission = useMutation({
    mutationFn: (job: DecommissionJob) => apiPost(`/api/v1/fleet/decommissions/${job.id}/cancel`),
    onSuccess: () => {
      toast.success("Decommission cancelled");
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const runPreflight = useMutation({
    mutationFn: (profile: ServerProfile) =>
      apiPost<PreflightResult>(`/api/v1/profiles/${profile.id}/preflight`),
    onSuccess: (result, profile) => {
      setPreflight({ profile, result });
      refresh();
    },
    onError: (error) => toast.error("Preflight failed", { description: errorMessage(error) }),
  });

  const toggleMaintenance = useMutation({
    mutationFn: ({ profile, enabled }: { profile: ServerProfile; enabled: boolean }) =>
      apiPost(`/api/v1/profiles/${profile.id}/maintenance`, {
        enabled,
        note: enabled ? "Maintenance from fleet console" : null,
      }),
    onSuccess: (_result, variables) => {
      toast.success(variables.enabled ? "Maintenance enabled" : "Maintenance cleared");
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const snapshotMetrics = useMutation({
    mutationFn: () => apiPost<{ sampled: number; failed: number; alerts: number }>("/api/v1/fleet/metrics/snapshot"),
    onSuccess: (result) => {
      toast.success("Metrics sampled", { description: `${result.sampled} ok, ${result.failed} failed, ${result.alerts} alert(s)` });
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const checkAddresses = useMutation({
    mutationFn: () => apiPost<{ checked: number; changed: number; failed: number }>("/api/v1/fleet/addresses/check"),
    onSuccess: (result) => {
      toast.success("Address check complete", { description: `${result.changed} changed of ${result.checked}` });
      refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const openGroup = (group?: ServerGroup) => {
    setEditingGroup(group ?? null);
    setGroupForm(
      group
        ? { name: group.name, description: group.description ?? "", color: group.color, member_ids: group.member_ids }
        : { name: "", description: "", color: "teal", member_ids: [] },
    );
    setGroupOpen(true);
  };

  const healthServers = health.data?.servers ?? [];
  const overviewData = overview.data;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-violet" />
            Fleet operations
          </>
        }
        title="Fleet"
        description="Inventory onboarding, discovery, groups, topology, trust, drift, and lifecycle in one place."
        meta={
          <>
            <Badge tone="teal">{overviewData?.servers ?? 0} servers</Badge>
            <Badge tone={healthTone(overviewData?.average_score ?? 0)}>
              health {overviewData?.average_score ?? 0}
            </Badge>
            <Badge tone={overviewData?.open_alerts ? "amber" : "muted"} dot>
              {overviewData?.open_alerts ?? 0} open alerts
            </Badge>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => refresh()}>
              <RefreshCw size={14} /> Refresh
            </Button>
            <Button variant="secondary" onClick={() => snapshotMetrics.mutate()} loading={snapshotMetrics.isPending}>
              <Activity size={14} /> Sample metrics
            </Button>
            <Button onClick={() => setImportOpen(true)}>
              <FileUp size={14} /> Import servers
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <Tabs tabs={TABS} value={tab} onValueChange={setTab} />

        {tab === "overview" ? (
          <OverviewTab
            loading={overview.isLoading}
            overview={overviewData}
            servers={healthServers}
            alerts={alerts.data ?? []}
            onAcknowledge={(id) => acknowledgeAlert.mutate(id)}
            onPreflight={(profile) => runPreflight.mutate(profile)}
            onMaintenance={(profile, enabled) => toggleMaintenance.mutate({ profile, enabled })}
            onCheckAddresses={() => checkAddresses.mutate()}
          />
        ) : null}

        {tab === "groups" ? (
          <GroupsTab
            loading={groups.isLoading}
            groups={groups.data ?? []}
            profiles={servers}
            selected={selectedProfiles}
            bulkAction={bulkAction}
            onBulkAction={setBulkAction}
            onToggleProfile={(id) =>
              setSelectedProfiles((current) =>
                current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
              )
            }
            onRunBulk={() => selectedProfiles.length && runBulk.mutate()}
            bulkPending={runBulk.isPending}
            onCreate={() => openGroup()}
            onEdit={openGroup}
            onDelete={setDeletingGroup}
          />
        ) : null}

        {tab === "imports" ? (
          <ImportsTab
            loading={imports.isLoading}
            imports={imports.data ?? []}
            preview={preview}
            onCommit={(id) => commitImport.mutate(id)}
            committing={commitImport.isPending}
            onOpen={() => setImportOpen(true)}
          />
        ) : null}

        {tab === "discovery" ? (
          <DiscoveryTab
            loading={discovery.isLoading}
            jobs={discovery.data ?? []}
            onOpen={() => setDiscoveryOpen(true)}
            onAction={(id, action) => discoveryAction.mutate({ id, action })}
            pending={discoveryAction.isPending}
          />
        ) : null}

        {tab === "blueprints" ? (
          <BlueprintsTab
            loading={blueprints.isLoading}
            blueprints={blueprints.data ?? []}
            profiles={servers}
            onOpen={() => setBlueprintOpen(true)}
            onApply={(profileId, blueprintId, dryRun) =>
              applyBlueprint.mutate({ profileId, blueprintId, dryRun })
            }
            pending={applyBlueprint.isPending}
          />
        ) : null}

        {tab === "topology" ? (
          <TopologyTab
            loading={topology.isLoading}
            topology={topology.data}
            blastRadius={blastRadius}
            onBlastRadius={(profileId) => blast.mutate(profileId)}
            onOpen={() => setEdgeOpen(true)}
            onRemove={(edgeId) => removeEdge.mutate(edgeId)}
          />
        ) : null}

        {tab === "trust" ? (
          <TrustTab
            hostKeys={hostKeys.data ?? []}
            addresses={addresses.data ?? []}
            certificates={certificates.data ?? []}
            recordings={recordings.data ?? []}
            profiles={servers}
            onHostKey={(id, decision) => hostKeyDecision.mutate({ id, decision })}
            onAddress={(profileId) => acknowledgeAddress.mutate(profileId)}
            onCheckAddresses={() => checkAddresses.mutate()}
            onIssueCertificate={(profileId, ttl) => issueCertificate.mutate({ profileId, ttl })}
            onRefresh={() => refresh()}
          />
        ) : null}

        {tab === "lifecycle" ? (
          <LifecycleTab
            decommissions={decommissions.data ?? []}
            profiles={servers}
            onAdvance={(job) => advanceDecommission.mutate(job)}
            onCancel={(job) => cancelDecommission.mutate(job)}
            pending={advanceDecommission.isPending || cancelDecommission.isPending}
          />
        ) : null}
      </div>

      <Modal
        open={groupOpen}
        onOpenChange={(open) => !open && setGroupOpen(false)}
        title={editingGroup ? `Edit ${editingGroup.name}` : "New server group"}
        description="Groups drive bulk operations and topology views."
        footer={
          <>
            <Button variant="secondary" onClick={() => setGroupOpen(false)}>Cancel</Button>
            <Button onClick={() => saveGroup.mutate()} loading={saveGroup.isPending}>
              <Check size={14} /> Save group
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Name" required>
            <Input value={groupForm.name} onChange={(event) => setGroupForm((current) => ({ ...current, name: event.target.value }))} />
          </Field>
          <Field label="Description">
            <Textarea rows={2} value={groupForm.description} onChange={(event) => setGroupForm((current) => ({ ...current, description: event.target.value }))} />
          </Field>
          <Field label="Members">
            <div className="grid max-h-64 gap-1.5 overflow-y-auto rounded-xl border border-line bg-surface p-2 sm:grid-cols-2">
              {servers.map((profile) => (
                <label key={profile.id} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-[11.5px] hover:bg-surface-muted">
                  <input
                    type="checkbox"
                    checked={groupForm.member_ids.includes(profile.id)}
                    onChange={(event) =>
                      setGroupForm((current) => ({
                        ...current,
                        member_ids: event.target.checked
                          ? [...current.member_ids, profile.id]
                          : current.member_ids.filter((id) => id !== profile.id),
                      }))
                    }
                  />
                  <span className="truncate">{profile.display_name}</span>
                  <Badge tone={envTone(profile.environment)}>{profile.environment}</Badge>
                </label>
              ))}
            </div>
          </Field>
        </div>
      </Modal>

      <Modal
        open={importOpen}
        onOpenChange={(open) => !open && setImportOpen(false)}
        title="Import servers"
        description="Parse first, review duplicates, then commit. Nothing is created until you commit."
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={() => setImportOpen(false)}>Cancel</Button>
            <Button onClick={() => previewImport.mutate()} loading={previewImport.isPending}>
              <Compass size={14} /> Preview
            </Button>
            {preview ? (
              <Button onClick={() => commitImport.mutate(preview.id)} loading={commitImport.isPending}>
                <Check size={14} /> Commit {preview.summary.valid ?? 0}
              </Button>
            ) : null}
          </>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Source">
              <Select value={importForm.source} onChange={(event) => setImportForm((current) => ({ ...current, source: event.target.value }))}>
                <option value="ssh_config">SSH config</option>
                <option value="ansible">Ansible inventory</option>
                <option value="csv">CSV</option>
              </Select>
            </Field>
            <Field label="Filename" hint="optional">
              <Input value={importForm.filename} onChange={(event) => setImportForm((current) => ({ ...current, filename: event.target.value }))} />
            </Field>
          </div>
          <Field label="Content" hint="Paste the file contents">
            <Textarea
              rows={12}
              className="font-mono text-[11px]"
              value={importForm.content}
              onChange={(event) => setImportForm((current) => ({ ...current, content: event.target.value }))}
              placeholder={"Host web1\n    HostName 10.0.0.10\n    User deploy\n    IdentityFile ~/.ssh/web1"}
            />
          </Field>
          {preview ? <ImportPreviewTable preview={preview} /> : null}
        </div>
      </Modal>

      <Modal
        open={discoveryOpen}
        onOpenChange={(open) => !open && setDiscoveryOpen(false)}
        title="Request network discovery"
        description="Discovery is limited to private networks and requires explicit approval before it runs."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDiscoveryOpen(false)}>Cancel</Button>
            <Button onClick={() => createDiscovery.mutate()} loading={createDiscovery.isPending}>
              <ScanLine size={14} /> Create request
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="CIDR" required>
            <Input value={discoveryForm.cidr} onChange={(event) => setDiscoveryForm((current) => ({ ...current, cidr: event.target.value }))} />
          </Field>
          <Field label="Ports" hint="comma separated">
            <Input value={discoveryForm.ports} onChange={(event) => setDiscoveryForm((current) => ({ ...current, ports: event.target.value }))} />
          </Field>
          <Field label="Note">
            <Textarea rows={2} value={discoveryForm.note} onChange={(event) => setDiscoveryForm((current) => ({ ...current, note: event.target.value }))} />
          </Field>
        </div>
      </Modal>

      <Modal
        open={blueprintOpen}
        onOpenChange={(open) => !open && setBlueprintOpen(false)}
        title="New blueprint"
        description="A repeatable baseline of packages, services, files, and commands."
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={() => setBlueprintOpen(false)}>Cancel</Button>
            <Button onClick={() => createBlueprint.mutate()} loading={createBlueprint.isPending}>
              <Check size={14} /> Create blueprint
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Name" required>
            <Input value={blueprintForm.name} onChange={(event) => setBlueprintForm((current) => ({ ...current, name: event.target.value }))} />
          </Field>
          <Field label="Description">
            <Input value={blueprintForm.description} onChange={(event) => setBlueprintForm((current) => ({ ...current, description: event.target.value }))} />
          </Field>
          <Field label="Spec (JSON)">
            <Textarea
              rows={12}
              className="font-mono text-[11px]"
              value={blueprintForm.spec}
              onChange={(event) => setBlueprintForm((current) => ({ ...current, spec: event.target.value }))}
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={edgeOpen}
        onOpenChange={(open) => !open && setEdgeOpen(false)}
        title="Add topology edge"
        description="Edges describe dependencies and blast radius."
        footer={
          <>
            <Button variant="secondary" onClick={() => setEdgeOpen(false)}>Cancel</Button>
            <Button onClick={() => createEdge.mutate()} loading={createEdge.isPending}>
              <Check size={14} /> Add edge
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Source" required>
            <Select value={edgeForm.source_profile_id} onChange={(event) => setEdgeForm((current) => ({ ...current, source_profile_id: event.target.value }))}>
              <option value="">Select source</option>
              {servers.map((profile) => <option key={profile.id} value={profile.id}>{profile.display_name}</option>)}
            </Select>
          </Field>
          <Field label="Target" required>
            <Select value={edgeForm.target_profile_id} onChange={(event) => setEdgeForm((current) => ({ ...current, target_profile_id: event.target.value }))}>
              <option value="">Select target</option>
              {servers.map((profile) => <option key={profile.id} value={profile.id}>{profile.display_name}</option>)}
            </Select>
          </Field>
          <Field label="Kind">
            <Select value={edgeForm.kind} onChange={(event) => setEdgeForm((current) => ({ ...current, kind: event.target.value }))}>
              <option value="depends_on">depends_on</option>
              <option value="routes_through">routes_through</option>
              <option value="replicates_to">replicates_to</option>
              <option value="balances">balances</option>
            </Select>
          </Field>
          <Field label="Label">
            <Input value={edgeForm.label} onChange={(event) => setEdgeForm((current) => ({ ...current, label: event.target.value }))} />
          </Field>
        </div>
      </Modal>

      <Modal
        open={Boolean(preflight)}
        onOpenChange={(open) => !open && setPreflight(null)}
        title={`Preflight · ${preflight?.profile.display_name ?? ""}`}
        description="DNS, TCP, authentication, sudo, disk, clock, host key, and bastion checks."
        size="lg"
      >
        <div className="space-y-3">
          {preflight?.result.jump_path.length ? (
            <p className="rounded-xl border border-line bg-surface-muted px-3 py-2 text-[11px] text-muted">
              Bastion chain: {preflight.result.jump_path.join(" → ")}
            </p>
          ) : null}
          {(preflight?.result.checks ?? []).map((check) => (
            <div key={check.id} className="flex items-start gap-3 rounded-xl border border-line bg-surface px-3.5 py-3">
              <span
                className={cn(
                  "mt-0.5 h-2 w-2 rounded-full",
                  check.status === "ok" ? "bg-mint" : check.status === "warn" ? "bg-amber" : "bg-danger",
                )}
              />
              <div className="min-w-0 flex-1">
                <p className="text-[12px] font-semibold text-ink">{check.label}</p>
                <p className="text-[11px] text-muted">{check.detail}</p>
              </div>
              <Badge tone={check.status === "ok" ? "mint" : check.status === "warn" ? "amber" : "danger"}>
                {check.status}
              </Badge>
            </div>
          ))}
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(deletingGroup)}
        onOpenChange={(open) => !open && setDeletingGroup(null)}
        title={`Delete ${deletingGroup?.name}?`}
        description="The group is removed; server profiles are not deleted."
        confirmLabel="Delete group"
        danger
        loading={removeGroup.isPending}
        onConfirm={() => deletingGroup && removeGroup.mutate(deletingGroup)}
      />
    </div>
  );
}

function OverviewTab({
  loading,
  overview,
  servers,
  alerts,
  onAcknowledge,
  onPreflight,
  onMaintenance,
  onCheckAddresses,
}: {
  loading: boolean;
  overview?: FleetOverview;
  servers: FleetHealthServer[];
  alerts: MetricAlert[];
  onAcknowledge: (id: string) => void;
  onPreflight: (profile: ServerProfile) => void;
  onMaintenance: (profile: ServerProfile, enabled: boolean) => void;
  onCheckAddresses: () => void;
}) {
  if (loading || !overview) return <CardGridSkeleton count={4} />;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Average health" value={overview.average_score} icon={<HeartPulse size={16} />} tone={healthTone(overview.average_score)} />
        <Kpi label="Maintenance" value={overview.maintenance.length} icon={<Wrench size={16} />} tone="amber" />
        <Kpi label="Drift" value={overview.drift} icon={<GitBranch size={16} />} tone={overview.drift ? "danger" : "mint"} />
        <Kpi label="Trust reviews" value={overview.host_key_changes + overview.address_changes} icon={<ShieldQuestion size={16} />} tone={overview.host_key_changes + overview.address_changes ? "amber" : "mint"} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
        <Card>
          <CardHeader icon={<HeartPulse size={15} />} title="Server health" subtitle="Scores combine connectivity, capacity, credentials, trust, and drift." />
          <CardBody className="space-y-2 pt-4">
            {servers.length === 0 ? (
              <EmptyState icon={<ServerCog size={20} />} title="No servers yet" description="Add a profile or import an inventory to begin." />
            ) : (
              servers.map((server) => (
                <div key={server.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface px-3.5 py-3">
                  <div className={cn("flex h-9 w-9 items-center justify-center rounded-xl text-[11px] font-black", server.score >= 90 ? "bg-mint/15 text-mint" : server.score >= 75 ? "bg-teal/10 text-teal" : server.score >= 60 ? "bg-amber/10 text-amber" : "bg-danger/10 text-danger")}>
                    {server.score}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <p className="truncate text-[12.5px] font-bold text-ink">{server.display_name}</p>
                      <Badge tone={envTone(server.environment)}>{server.environment}</Badge>
                      {server.maintenance ? <Badge tone="amber">maintenance</Badge> : null}
                    </div>
                    <p className="truncate font-mono text-[10px] text-muted">{server.hostname}</p>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {server.badges.slice(0, 5).map((badge) => (
                      <Badge key={`${server.id}-${badge.key}`} tone={badge.tone as "mint"}>{badge.label}</Badge>
                    ))}
                  </div>
                  <div className="flex items-center gap-1">
                    <Button size="sm" variant="ghost" onClick={() => onPreflight(server as unknown as ServerProfile)}>
                      <Compass size={13} /> Preflight
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => onMaintenance(server as unknown as ServerProfile, !server.maintenance)}>
                      <Wrench size={13} /> {server.maintenance ? "Clear" : "Maintain"}
                    </Button>
                  </div>
                </div>
              ))
            )}
          </CardBody>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader icon={<AlertTriangle size={15} />} title="Open alerts" subtitle="Threshold rules evaluated on metric snapshots" />
            <CardBody className="space-y-2 pt-4">
              {alerts.length === 0 ? (
                <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No open alerts.</p>
              ) : (
                alerts.slice(0, 6).map((alert) => (
                  <div key={alert.id} className="rounded-xl border border-line bg-surface px-3 py-2.5">
                    <div className="flex items-start gap-2">
                      <Badge tone={alert.severity === "critical" ? "danger" : "amber"}>{alert.severity}</Badge>
                      <p className="min-w-0 flex-1 text-[11.5px] text-ink">{alert.message}</p>
                    </div>
                    <div className="mt-2 flex items-center justify-between">
                      <span className="text-[10px] text-muted">{relative(alert.created_at)}</span>
                      <Button size="sm" variant="ghost" onClick={() => onAcknowledge(alert.id)}>Acknowledge</Button>
                    </div>
                  </div>
                ))
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader icon={<KeyRound size={15} />} title="Expiring credentials" subtitle="Rotate before a lockout" action={<Button size="sm" variant="ghost" onClick={onCheckAddresses}><RotateCcw size={12} /> Addresses</Button>} />
            <CardBody className="space-y-2 pt-4">
              {overview.expiring_credentials.length === 0 ? (
                <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No credentials expiring soon.</p>
              ) : (
                overview.expiring_credentials.slice(0, 6).map((item) => (
                  <div key={item.id} className="flex items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[11.5px] font-semibold text-ink">{item.display_name}</p>
                      <p className="text-[10px] text-muted">{item.detail}</p>
                    </div>
                    <Badge tone={item.status === "expired" ? "danger" : "amber"}>{item.status}</Badge>
                  </div>
                ))
              )}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Kpi({ label, value, icon, tone }: { label: string; value: number; icon: ReactNode; tone: "mint" | "teal" | "amber" | "danger" | "coral" }) {
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-[9.5px] font-bold uppercase tracking-[0.16em] text-muted-soft">{label}</p>
          <p className="mt-1.5 text-2xl font-black text-ink">{value}</p>
        </div>
        <div className={cn("flex h-9 w-9 items-center justify-center rounded-xl", tone === "mint" ? "bg-mint/10 text-mint" : tone === "amber" ? "bg-amber/10 text-amber" : tone === "danger" ? "bg-danger/10 text-danger" : tone === "coral" ? "bg-coral-50 text-coral" : "bg-teal/10 text-teal")}>
          {icon}
        </div>
      </div>
    </Card>
  );
}

function GroupsTab({
  loading,
  groups,
  profiles,
  selected,
  bulkAction,
  onBulkAction,
  onToggleProfile,
  onRunBulk,
  bulkPending,
  onCreate,
  onEdit,
  onDelete,
}: {
  loading: boolean;
  groups: ServerGroup[];
  profiles: ServerProfile[];
  selected: string[];
  bulkAction: string;
  onBulkAction: (value: string) => void;
  onToggleProfile: (id: string) => void;
  onRunBulk: () => void;
  bulkPending: boolean;
  onCreate: () => void;
  onEdit: (group: ServerGroup) => void;
  onDelete: (group: ServerGroup) => void;
}) {
  if (loading) return <CardGridSkeleton count={4} />;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader icon={<SquareStack size={15} />} title="Bulk operations" subtitle="Actions are audited as one batch and reported per server." action={<Button size="sm" onClick={onCreate}><Plus size={13} /> New group</Button>} />
        <CardBody className="space-y-3 pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <Select value={bulkAction} onChange={(event) => onBulkAction(event.target.value)} className="max-w-[220px]">
              <option value="maintenance_on">Enable maintenance</option>
              <option value="maintenance_off">Clear maintenance</option>
              <option value="tag_add">Add tag</option>
              <option value="tag_remove">Remove tag</option>
              <option value="snapshot">Capture inventory</option>
              <option value="drift_check">Check drift</option>
              <option value="address_check">Check addresses</option>
              <option value="decommission">Start decommission</option>
            </Select>
            <Button onClick={onRunBulk} disabled={!selected.length} loading={bulkPending}>
              <Check size={13} /> Run on {selected.length || 0}
            </Button>
            <span className="text-[10.5px] text-muted-soft">{profiles.length} profiles</span>
          </div>
          <div className="grid max-h-56 gap-1.5 overflow-y-auto rounded-xl border border-line bg-surface p-2 sm:grid-cols-2 lg:grid-cols-3">
            {profiles.map((profile) => (
              <label key={profile.id} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-[11.5px] hover:bg-surface-muted">
                <input type="checkbox" checked={selected.includes(profile.id)} onChange={() => onToggleProfile(profile.id)} />
                <span className="min-w-0 flex-1 truncate">{profile.display_name}</span>
                <Badge tone={envTone(profile.environment)}>{profile.environment}</Badge>
              </label>
            ))}
          </div>
        </CardBody>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {groups.map((group) => (
          <Card key={group.id} className="p-5">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet/10 text-violet"><Layers size={16} /></div>
                <div>
                  <p className="text-[13px] font-bold text-ink">{group.name}</p>
                  <p className="text-[10px] text-muted">{group.member_count} members</p>
                </div>
              </div>
              <div className="flex gap-1">
                <Button size="sm" variant="ghost" onClick={() => onEdit(group)}>Edit</Button>
                <Button size="sm" variant="ghost" onClick={() => onDelete(group)}><Trash2 size={12} /></Button>
              </div>
            </div>
            {group.description ? <p className="mt-2 text-[11px] text-muted">{group.description}</p> : null}
            <div className="mt-3 flex flex-wrap gap-1">
              {group.members.slice(0, 8).map((member) => (
                <Badge key={member.id} tone={envTone(member.environment)}>{member.display_name}</Badge>
              ))}
              {group.member_count > 8 ? <Badge tone="muted">+{group.member_count - 8}</Badge> : null}
            </div>
          </Card>
        ))}
        {groups.length === 0 ? (
          <div className="sm:col-span-2 xl:col-span-3">
            <EmptyState icon={<Layers size={22} />} title="No groups yet" description="Create a group to run reviewable bulk operations across related servers." action={<Button onClick={onCreate}><Plus size={14} /> New group</Button>} />
          </div>
        ) : null}
      </div>
    </div>
  );
}

function ImportsTab({
  loading,
  imports,
  preview,
  onCommit,
  committing,
  onOpen,
}: {
  loading: boolean;
  imports: FleetImport[];
  preview: FleetImport | null;
  onCommit: (id: string) => void;
  committing: boolean;
  onOpen: () => void;
}) {
  if (loading) return <TableSkeleton rows={5} cols={5} />;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader icon={<FileUp size={15} />} title="Onboarding imports" subtitle="SSH config, Ansible inventory, and CSV" action={<Button size="sm" onClick={onOpen}><Plus size={13} /> New import</Button>} />
        <CardBody className="pt-4">
          {imports.length === 0 ? (
            <EmptyState icon={<FileUp size={20} />} title="No imports yet" description="Parse an inventory, review duplicates, then commit it." action={<Button onClick={onOpen}><FileUp size={14} /> Import servers</Button>} />
          ) : (
            <div className="space-y-2">
              {imports.map((item) => (
                <div key={item.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface px-3.5 py-3">
                  <Badge tone="violet">{item.source}</Badge>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[12px] font-semibold text-ink">{item.filename || item.id.slice(0, 8)}</p>
                    <p className="text-[10px] text-muted">
                      {item.summary.total ?? 0} rows · {item.summary.duplicates ?? 0} duplicates · {item.summary.created ?? 0} created
                    </p>
                  </div>
                  <Badge tone={item.status === "COMMITTED" ? "mint" : "muted"}>{item.status}</Badge>
                  <span className="text-[10px] text-muted-soft">{relative(item.created_at)}</span>
                  {item.status !== "COMMITTED" ? (
                    <Button size="sm" variant="secondary" onClick={() => onCommit(item.id)} loading={committing}>
                      Commit
                    </Button>
                  ) : null}
                </div>
              ))}
            </div>
          )}
          {preview ? <div className="mt-4"><ImportPreviewTable preview={preview} /></div> : null}
        </CardBody>
      </Card>
    </div>
  );
}

function ImportPreviewTable({ preview }: { preview: FleetImport }) {
  return (
    <div className="overflow-hidden rounded-xl border border-line">
      <div className="flex flex-wrap items-center gap-2 bg-surface-muted px-3 py-2 text-[10.5px] text-muted">
        <Badge tone="teal">{preview.summary.valid ?? 0} valid</Badge>
        <Badge tone="amber">{preview.summary.duplicates ?? 0} duplicates</Badge>
        <Badge tone="danger">{preview.summary.invalid ?? 0} invalid</Badge>
        <span className="ml-auto">{preview.filename || preview.source}</span>
      </div>
      <div className="max-h-72 overflow-auto">
        <table className="w-full text-left text-[11px]">
          <thead className="sticky top-0 bg-surface text-[9.5px] uppercase tracking-wider text-muted-soft">
            <tr>
              <th className="px-3 py-2">Name</th>
              <th className="px-3 py-2">Host</th>
              <th className="px-3 py-2">User</th>
              <th className="px-3 py-2">Env</th>
              <th className="px-3 py-2">Flags</th>
            </tr>
          </thead>
          <tbody>
            {preview.entries.map((entry, index) => (
              <tr key={`${entry.hostname}-${index}`} className="border-t border-line/70">
                <td className="px-3 py-1.5 font-medium text-ink">{entry.display_name}</td>
                <td className="px-3 py-1.5 font-mono text-[10px] text-muted">{entry.hostname}:{entry.port}</td>
                <td className="px-3 py-1.5 text-muted">{entry.username}</td>
                <td className="px-3 py-1.5"><Badge tone={envTone(entry.environment)}>{entry.environment}</Badge></td>
                <td className="px-3 py-1.5">
                  {entry.duplicate ? <Badge tone="amber">duplicate</Badge> : null}
                  {entry.name_conflict ? <Badge tone="violet">name</Badge> : null}
                  {!entry.valid ? <Badge tone="danger">invalid</Badge> : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function DiscoveryTab({
  loading,
  jobs,
  onOpen,
  onAction,
  pending,
}: {
  loading: boolean;
  jobs: DiscoveryJob[];
  onOpen: () => void;
  onAction: (id: string, action: "approve" | "run" | "promote") => void;
  pending: boolean;
}) {
  if (loading) return <TableSkeleton rows={4} cols={4} />;
  return (
    <Card>
      <CardHeader icon={<ScanLine size={15} />} title="Network discovery" subtitle="Approve first, then scan private ranges. Findings are never auto-trusted." action={<Button size="sm" onClick={onOpen}><Plus size={13} /> New request</Button>} />
      <CardBody className="space-y-2 pt-4">
        {jobs.length === 0 ? (
          <EmptyState icon={<ScanLine size={20} />} title="No discovery jobs" description="Request a scan of a small private CIDR range." action={<Button onClick={onOpen}><ScanLine size={14} /> Request discovery</Button>} />
        ) : (
          jobs.map((job) => (
            <div key={job.id} className="rounded-xl border border-line bg-surface px-3.5 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="violet">{job.cidr}</Badge>
                <Badge tone={job.status === "COMPLETED" ? "mint" : job.status === "FAILED" ? "danger" : "amber"}>{job.status}</Badge>
                <span className="text-[10px] text-muted">ports {job.ports.join(", ")}</span>
                <span className="ml-auto text-[10px] text-muted-soft">{relative(job.created_at)}</span>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {job.status === "PENDING_APPROVAL" ? <Button size="sm" variant="secondary" onClick={() => onAction(job.id, "approve")} loading={pending}><ShieldCheck size={13} /> Approve</Button> : null}
                {job.status === "APPROVED" ? <Button size="sm" onClick={() => onAction(job.id, "run")} loading={pending}><ScanLine size={13} /> Run scan</Button> : null}
                {job.status === "COMPLETED" && job.found.length ? <Button size="sm" variant="secondary" onClick={() => onAction(job.id, "promote")} loading={pending}><Plus size={13} /> Promote all</Button> : null}
                <span className="text-[10.5px] text-muted">{job.found.length} host(s) found</span>
              </div>
              {job.found.length ? (
                <div className="mt-2 flex flex-wrap gap-1">
                  {job.found.slice(0, 12).map((host) => (
                    <Badge key={host.address} tone="muted">{host.reverse_dns || host.address}</Badge>
                  ))}
                </div>
              ) : null}
              {job.error ? <p className="mt-2 text-[10.5px] text-danger">{job.error}</p> : null}
            </div>
          ))
        )}
      </CardBody>
    </Card>
  );
}

function BlueprintsTab({
  loading,
  blueprints,
  profiles,
  onOpen,
  onApply,
  pending,
}: {
  loading: boolean;
  blueprints: { id: string; name: string; description: string | null; spec: Record<string, unknown>; version: number; last_applied_at: string | null }[];
  profiles: ServerProfile[];
  onOpen: () => void;
  onApply: (profileId: string, blueprintId: string, dryRun: boolean) => void;
  pending: boolean;
}) {
  const [selectedBlueprint, setSelectedBlueprint] = useState("");
  const [selectedProfile, setSelectedProfile] = useState("");
  if (loading) return <CardGridSkeleton count={3} />;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader icon={<Boxes size={15} />} title="Apply a blueprint" subtitle="Plan first; applying writes packages, files, and services." action={<Button size="sm" onClick={onOpen}><Plus size={13} /> New blueprint</Button>} />
        <CardBody className="flex flex-wrap items-end gap-3 pt-4">
          <Field label="Blueprint" className="min-w-[220px] flex-1">
            <Select value={selectedBlueprint} onChange={(event) => setSelectedBlueprint(event.target.value)}>
              <option value="">Select blueprint</option>
              {blueprints.map((blueprint) => <option key={blueprint.id} value={blueprint.id}>{blueprint.name}</option>)}
            </Select>
          </Field>
          <Field label="Target" className="min-w-[220px] flex-1">
            <Select value={selectedProfile} onChange={(event) => setSelectedProfile(event.target.value)}>
              <option value="">Select server</option>
              {profiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.display_name}</option>)}
            </Select>
          </Field>
          <Button variant="secondary" disabled={!selectedBlueprint || !selectedProfile} onClick={() => onApply(selectedProfile, selectedBlueprint, true)} loading={pending}>
            <Compass size={14} /> Plan
          </Button>
          <Button disabled={!selectedBlueprint || !selectedProfile} onClick={() => onApply(selectedProfile, selectedBlueprint, false)} loading={pending}>
            <Wrench size={14} /> Apply
          </Button>
        </CardBody>
      </Card>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {blueprints.map((blueprint) => (
          <Card key={blueprint.id} className="p-5">
            <div className="flex items-start justify-between">
              <div>
                <p className="text-[13px] font-bold text-ink">{blueprint.name}</p>
                <p className="text-[10px] text-muted">v{blueprint.version} · {blueprint.last_applied_at ? `applied ${relative(blueprint.last_applied_at)}` : "never applied"}</p>
              </div>
              <Badge tone="violet">{Object.keys(blueprint.spec).length} keys</Badge>
            </div>
            {blueprint.description ? <p className="mt-2 text-[11px] text-muted">{blueprint.description}</p> : null}
            <div className="mt-3 flex flex-wrap gap-1">
              {Object.entries(blueprint.spec).slice(0, 5).map(([key, value]) => (
                <Badge key={key} tone="muted">{key}: {Array.isArray(value) ? value.length : 1}</Badge>
              ))}
            </div>
          </Card>
        ))}
        {blueprints.length === 0 ? (
          <div className="sm:col-span-2 xl:col-span-3">
            <EmptyState icon={<Boxes size={22} />} title="No blueprints" description="Capture a known-good baseline once, then apply it to new hosts." action={<Button onClick={onOpen}><Plus size={14} /> New blueprint</Button>} />
          </div>
        ) : null}
      </div>
    </div>
  );
}

function TopologyTab({
  loading,
  topology,
  blastRadius,
  onBlastRadius,
  onOpen,
  onRemove,
}: {
  loading: boolean;
  topology?: FleetTopology;
  blastRadius: { profile: { display_name: string }; affected: { display_name: string; depth: number }[]; affected_count: number } | null;
  onBlastRadius: (profileId: string) => void;
  onOpen: () => void;
  onRemove: (edgeId: string) => void;
}) {
  const [node, setNode] = useState("");
  if (loading || !topology) return <TableSkeleton rows={6} cols={4} />;
  const names = new Map(topology.nodes.map((item) => [item.id, item.display_name]));
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader icon={<Network size={15} />} title="Blast radius" subtitle="What depends on this server, directly or through the chain?" />
        <CardBody className="flex flex-wrap items-end gap-3 pt-4">
          <Field label="Server" className="min-w-[240px] flex-1">
            <Select value={node} onChange={(event) => setNode(event.target.value)}>
              <option value="">Select server</option>
              {topology.nodes.map((item) => <option key={item.id} value={item.id}>{item.display_name}</option>)}
            </Select>
          </Field>
          <Button disabled={!node} onClick={() => onBlastRadius(node)}>
            <Network size={14} /> Calculate
          </Button>
          {blastRadius ? (
            <div className="w-full rounded-xl border border-line bg-surface-muted/50 px-3 py-2.5">
              <p className="text-[11px] text-ink">
                <span className="font-bold">{blastRadius.profile.display_name}</span> affects{" "}
                <span className="font-bold">{blastRadius.affected_count}</span> server(s).
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1">
                {blastRadius.affected.map((item) => (
                  <Badge key={`${item.display_name}-${item.depth}`} tone="amber">{item.display_name} · depth {item.depth}</Badge>
                ))}
              </div>
            </div>
          ) : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader icon={<Network size={15} />} title="Fleet topology" subtitle="Dependencies and bastion edges reveal blast radius." action={<Button size="sm" onClick={onOpen}><Plus size={13} /> Add edge</Button>} />
        <CardBody className="space-y-2 pt-4">
          {topology.edges.length === 0 ? (
            <EmptyState icon={<Network size={20} />} title="No edges" description="Add dependencies so an operator can see what a change would affect." action={<Button onClick={onOpen}><Plus size={14} /> Add edge</Button>} />
          ) : (
            topology.edges.map((edge) => (
              <div key={edge.id} className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2.5">
                <span className="text-[12px] font-semibold text-ink">{names.get(edge.source_profile_id) ?? edge.source_profile_id}</span>
                <ChevronRight size={13} className="text-muted-soft" />
                <span className="text-[12px] font-semibold text-ink">{names.get(edge.target_profile_id) ?? edge.target_profile_id}</span>
                <Badge tone="violet">{edge.kind}</Badge>
                {edge.label ? <span className="text-[10.5px] text-muted">{edge.label}</span> : null}
                {!edge.id.startsWith("bastion:") ? (
                  <Button size="sm" variant="ghost" className="ml-auto" onClick={() => onRemove(edge.id)}><Trash2 size={12} /></Button>
                ) : <Badge tone="muted" className="ml-auto">auto</Badge>}
              </div>
            ))
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function TrustTab({
  hostKeys,
  addresses,
  certificates,
  recordings,
  profiles,
  onHostKey,
  onAddress,
  onCheckAddresses,
  onIssueCertificate,
  onRefresh,
}: {
  hostKeys: HostKeyRecord[];
  addresses: AddressChange[];
  certificates: { id: string; name: string; status: string; valid_before: string | null; days_left: number | null; principals: string[] }[];
  recordings: { id: string; actor_name: string | null; entry_count: number; started_at: string; jump_path: string[] }[];
  profiles: ServerProfile[];
  onHostKey: (id: string, decision: "approve" | "reject") => void;
  onAddress: (profileId: string) => void;
  onCheckAddresses: () => void;
  onIssueCertificate: (profileId: string, ttl: number) => void;
  onRefresh: () => void;
}) {
  const [certProfile, setCertProfile] = useState("");
  const [certTtl, setCertTtl] = useState(3600);
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card>
        <CardHeader icon={<ShieldQuestion size={15} />} title="Host key trust" subtitle="Changed keys stop the connection until reviewed." action={<Button size="sm" variant="ghost" onClick={onRefresh}><RefreshCw size={12} /></Button>} />
        <CardBody className="space-y-2 pt-4">
          {hostKeys.length === 0 ? <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No host key records.</p> : hostKeys.map((key) => (
            <div key={key.id} className="rounded-xl border border-line bg-surface px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <p className="min-w-0 flex-1 truncate font-mono text-[11px] text-ink">{key.hostname}:{key.port}</p>
                <Badge tone={key.status === "trusted" ? "mint" : key.status === "changed" ? "danger" : "muted"}>{key.status}</Badge>
              </div>
              <p className="mt-1 truncate text-[10px] text-muted">{key.fingerprint ?? "no fingerprint"}</p>
              {key.status === "changed" ? (
                <div className="mt-2 flex gap-2">
                  <Button size="sm" onClick={() => onHostKey(key.id, "approve")}><Check size={12} /> Approve</Button>
                  <Button size="sm" variant="ghost" onClick={() => onHostKey(key.id, "reject")}><X size={12} /> Reject</Button>
                </div>
              ) : null}
            </div>
          ))}
        </CardBody>
      </Card>

      <Card>
        <CardHeader icon={<Compass size={15} />} title="Address drift" subtitle="Dynamic hosts that resolve to a new address" action={<Button size="sm" variant="ghost" onClick={onCheckAddresses}><RotateCcw size={12} /> Check</Button>} />
        <CardBody className="space-y-2 pt-4">
          {addresses.length === 0 ? <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No address changes.</p> : addresses.map((item) => (
            <div key={item.profile_id} className="rounded-xl border border-line bg-surface px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <p className="min-w-0 flex-1 truncate text-[11.5px] font-semibold text-ink">{item.profile_name}</p>
                <Badge tone="amber">changed</Badge>
              </div>
              <p className="mt-1 text-[10px] text-muted">{item.previous_addresses.join(", ")} → {item.addresses.join(", ")}</p>
              <Button size="sm" variant="ghost" className="mt-1" onClick={() => onAddress(item.profile_id)}>Acknowledge</Button>
            </div>
          ))}
        </CardBody>
      </Card>

      <Card>
        <CardHeader icon={<KeyRound size={15} />} title="SSH certificates" subtitle="Short-lived certificates and their expiry" />
        <CardBody className="space-y-2 pt-4">
          <div className="flex flex-wrap items-end gap-2 rounded-xl border border-line bg-surface-muted/50 px-3 py-2.5">
            <Select value={certProfile} onChange={(event) => setCertProfile(event.target.value)} className="min-w-[160px] flex-1">
              <option value="">Issue for server…</option>
              {profiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.display_name}</option>)}
            </Select>
            <Input type="number" value={certTtl} onChange={(event) => setCertTtl(Number(event.target.value))} className="w-28" />
            <Button size="sm" disabled={!certProfile} onClick={() => onIssueCertificate(certProfile, certTtl)}>
              <KeyRound size={12} /> Issue
            </Button>
          </div>
          {certificates.length === 0 ? <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No certificates. Configure a CA to issue them.</p> : certificates.map((cert) => (
            <div key={cert.id} className="flex items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="truncate text-[11.5px] font-semibold text-ink">{cert.name}</p>
                <p className="text-[10px] text-muted">{cert.principals.join(", ") || "no principals"} · {cert.valid_before ? relative(cert.valid_before) : "no expiry"}</p>
              </div>
              <Badge tone={cert.status === "ACTIVE" ? "mint" : "muted"}>{cert.status}</Badge>
            </div>
          ))}
        </CardBody>
      </Card>

      <Card>
        <CardHeader icon={<Activity size={15} />} title="Session recordings" subtitle="Command transcripts, including jump paths" />
        <CardBody className="space-y-2 pt-4">
          {recordings.length === 0 ? <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No recordings yet.</p> : recordings.map((recording) => (
            <div key={recording.id} className="flex items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="truncate text-[11.5px] font-semibold text-ink">{recording.actor_name || "unknown actor"}</p>
                <p className="text-[10px] text-muted">{recording.entry_count} command(s) · {relative(recording.started_at)}{recording.jump_path.length ? ` · via ${recording.jump_path.join(" → ")}` : ""}</p>
              </div>
              <Badge tone="muted">{recording.entry_count}</Badge>
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}

function LifecycleTab({
  decommissions,
  profiles,
  onAdvance,
  onCancel,
  pending,
}: {
  decommissions: DecommissionJob[];
  profiles: ServerProfile[];
  onAdvance: (job: DecommissionJob) => void;
  onCancel: (job: DecommissionJob) => void;
  pending: boolean;
}) {
  const [profileId, setProfileId] = useState("");
  const [reason, setReason] = useState("");
  const start = useMutation({
    mutationFn: () =>
      apiPost("/api/v1/profiles/" + profileId + "/decommission", { reason: reason || null }),
    onSuccess: () => {
      toast.success("Decommission started");
      setProfileId("");
      setReason("");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader icon={<Trash2 size={15} />} title="Start decommission" subtitle="Drain, archive, revoke, then delete. Each stage is explicit." />
        <CardBody className="flex flex-wrap items-end gap-3 pt-4">
          <Field label="Server" className="min-w-[220px] flex-1">
            <Select value={profileId} onChange={(event) => setProfileId(event.target.value)}>
              <option value="">Select server</option>
              {profiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.display_name}</option>)}
            </Select>
          </Field>
          <Field label="Reason" className="min-w-[260px] flex-[2]">
            <Input value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Hardware refresh, migration, end of life…" />
          </Field>
          <Button disabled={!profileId} onClick={() => start.mutate()} loading={start.isPending}>
            <Trash2 size={14} /> Start
          </Button>
        </CardBody>
      </Card>

      <Card>
        <CardHeader icon={<BadgeCheck size={15} />} title="Decommission jobs" subtitle="DRAINING → ARCHIVED → REVOKED → DELETED" />
        <CardBody className="space-y-2 pt-4">
          {decommissions.length === 0 ? <p className="rounded-xl border border-line bg-surface-muted px-3 py-4 text-center text-[11px] text-muted">No decommission jobs.</p> : decommissions.map((job) => (
            <div key={job.id} className="rounded-xl border border-line bg-surface px-3.5 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <p className="min-w-0 flex-1 truncate text-[12px] font-bold text-ink">{job.profile_name}</p>
                <Badge tone={job.status === "DELETED" ? "muted" : job.status === "CANCELLED" ? "danger" : "amber"}>{job.status}</Badge>
                {job.archive_path ? <Badge tone="muted">archived</Badge> : null}
              </div>
              {job.reason ? <p className="mt-1 text-[10.5px] text-muted">{job.reason}</p> : null}
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {["DRAINING", "ARCHIVED", "REVOKED"].includes(job.status) ? (
                  <>
                    <Button size="sm" onClick={() => onAdvance(job)} loading={pending}>
                      <ChevronRight size={12} /> {job.status === "DRAINING" ? "Archive" : job.status === "ARCHIVED" ? "Revoke" : "Delete"}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => onCancel(job)} loading={pending}>Cancel</Button>
                  </>
                ) : null}
                <span className="text-[10px] text-muted-soft">{relative(job.created_at)}</span>
              </div>
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}
