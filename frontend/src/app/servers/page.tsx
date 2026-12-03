"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowUpRight,
  BookOpen,
  Boxes,
  Check,
  ChevronDown,
  Compass,
  Copy,
  Edit3,
  ExternalLink,
  EyeOff,
  KeyRound,
  MoreHorizontal,
  Plus,
  RadioTower,
  RefreshCw,
  Search,
  Server,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Upload,
  Wifi,
  WifiOff,
  Wrench,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Card, CardBody } from "@/components/ui/card";
import { EmptyState, InlineError } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dropdown, DropdownItem, DropdownLabel, DropdownSeparator } from "@/components/ui/dropdown";
import { CardGridSkeleton } from "@/components/ui/skeleton";
import { PublishDialog } from "@/components/servers/PublishDialog";
import {
  useConnections,
  useDesiredState,
  useFleetHealth,
  useLatestInventory,
  useProfiles,
  usePublished,
  useRunbooks,
} from "@/lib/queries";
import { apiDelete, apiPost, apiPut, apiUpload } from "@/lib/api";
import { cn, errorMessage, relative, validationIssues } from "@/lib/utils";
import type {
  DesiredState,
  DriftResult,
  PreflightResult,
  ProfileInput,
  PublishedServer,
  ServerProfile,
  ServerRunbook,
} from "@/types";

const EMPTY: ServerFormState = {
  display_name: "",
  hostname: "",
  port: "22",
  username: "",
  auth_method: "ppk",
  ppk_file_path: "",
  password: "",
  sudo_password: "",
  passphrase: "",
  keepalive_transport_interval: "30",
  keepalive_app_interval: "60",
  connection_timeout: "30",
  max_reconnect_attempts: "",
  reconnect_base_delay: "5",
  notes: "",
  color: "teal",
  tags: [],
  server_class: "unclassified",
  environment: "dev",
  bastion_profile_id: null,
  credential_expires_at: null,
  certificate_path: null,
  certificate_expires_at: null,
  agent_forwarding: "disabled",
};

const colorChoices = [
  { value: "teal", className: "bg-teal" },
  { value: "coral", className: "bg-coral" },
  { value: "violet", className: "bg-violet" },
  { value: "mint", className: "bg-mint" },
  { value: "sky", className: "bg-sky" },
  { value: "amber", className: "bg-amber" },
];

type NumericKey =
  | "port"
  | "keepalive_transport_interval"
  | "keepalive_app_interval"
  | "connection_timeout"
  | "reconnect_base_delay"
  | "max_reconnect_attempts";

/**
 * Numeric inputs stay as strings while editing so that clearing a field is
 * visible to the operator. Converting straight to Number() turned an empty box
 * into 0, which the API then rejected with a generic "Request validation
 * failed" message.
 */
type ServerFormState = Omit<ProfileInput, NumericKey> & Record<NumericKey, string>;

const NUMERIC_FIELDS: {
  key: NumericKey;
  label: string;
  min: number;
  max?: number;
  optional?: boolean;
  unit?: string;
}[] = [
  { key: "port", label: "Port", min: 1, max: 65535 },
  { key: "keepalive_transport_interval", label: "Transport keep-alive", min: 5, max: 3600, unit: "seconds" },
  { key: "keepalive_app_interval", label: "Application heartbeat", min: 5, max: 3600, unit: "seconds" },
  { key: "connection_timeout", label: "Connection timeout", min: 5, max: 120, unit: "seconds" },
  { key: "reconnect_base_delay", label: "Reconnect base delay", min: 1, max: 120, unit: "seconds" },
  { key: "max_reconnect_attempts", label: "Max reconnect attempts", min: 0, optional: true },
];

function validateProfile(form: ServerFormState): Record<string, string> {
  const errors: Record<string, string> = {};
  const name = form.display_name.trim();
  if (!name) errors.display_name = "Give the server a name so you can recognise it later.";
  else if (name.length > 80) errors.display_name = "Keep the name to 80 characters or fewer.";
  const hostname = form.hostname.trim();
  if (!hostname) errors.hostname = "Enter the hostname or IP address to connect to.";
  else if (hostname.length > 255) errors.hostname = "Hostnames are limited to 255 characters.";
  const username = form.username.trim();
  if (!username) errors.username = "Enter the SSH username to sign in as.";
  else if (username.length > 80) errors.username = "Keep the username to 80 characters or fewer.";
  if (form.auth_method !== "password" && !form.ppk_file_path?.trim()) {
    errors.ppk_file_path = "Choose or upload the private key file for key authentication.";
  }
  for (const field of NUMERIC_FIELDS) {
    const raw = String(form[field.key] ?? "").trim();
    if (!raw) {
      if (!field.optional) errors[field.key] = `${field.label} is required.`;
      continue;
    }
    if (!/^\d+$/.test(raw)) {
      errors[field.key] = `${field.label} must be a whole number${field.unit ? ` in ${field.unit}` : ""}.`;
      continue;
    }
    const value = Number(raw);
    if (value < field.min || (field.max !== undefined && value > field.max)) {
      const range = field.max !== undefined ? `between ${field.min} and ${field.max}` : `${field.min} or more`;
      errors[field.key] = `${field.label} must be ${range}${field.unit ? ` ${field.unit}` : ""}.`;
    }
  }
  return errors;
}

function numericValue(form: ServerFormState, key: NumericKey): number | null {
  const raw = String(form[key] ?? "").trim();
  return raw === "" ? null : Number(raw);
}

const FIELD_LABELS: Record<string, string> = {
  display_name: "Display name",
  hostname: "Hostname or IP",
  port: "Port",
  username: "Username",
  ppk_file_path: "Private key file",
  keepalive_transport_interval: "Transport keep-alive",
  keepalive_app_interval: "Application heartbeat",
  connection_timeout: "Connection timeout",
  reconnect_base_delay: "Reconnect base delay",
  max_reconnect_attempts: "Max reconnect attempts",
  password: "Password",
  sudo_password: "Sudo password",
  notes: "Notes",
  tags: "Tags",
  credential_expires_at: "Credential expiry",
};

export default function ServersPage() {
  const client = useQueryClient();
  const profiles = useProfiles();
  const published = usePublished();
  const connections = useConnections();
  const fleetHealth = useFleetHealth();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "published" | "offline">("all");
  const [editing, setEditing] = useState<ServerProfile | null>(null);
  const [creating, setCreating] = useState(false);
  const [publishing, setPublishing] = useState<ServerProfile | null>(null);
  const [deleting, setDeleting] = useState<ServerProfile | null>(null);
  const [fleetProfile, setFleetProfile] = useState<ServerProfile | null>(null);
  const [form, setForm] = useState<ServerFormState>(EMPTY);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [preflightResult, setPreflightResult] = useState<PreflightResult | null>(null);
  const [runbookForm, setRunbookForm] = useState({ title: "", kind: "note", content: "" });
  const [desiredForm, setDesiredForm] = useState('{\n  "packages": {},\n  "services": {},\n  "files": [],\n  "ports": []\n}');
  const [driftResult, setDriftResult] = useState<DriftResult | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const bootQuery = useRef(false);

  const publishedByProfile = useMemo(() => {
    const map = new Map<string, PublishedServer>();
    for (const server of published.data ?? []) map.set(server.profile_id, server);
    return map;
  }, [published.data]);

  const healthById = useMemo(() => {
    const map = new Map<string, NonNullable<typeof fleetHealth.data>["servers"][number]>();
    for (const server of fleetHealth.data?.servers ?? []) map.set(server.id, server);
    return map;
  }, [fleetHealth]);

  const runbooks = useRunbooks(fleetProfile?.id);
  const latestInventory = useLatestInventory(fleetProfile?.id);
  const desiredState = useDesiredState(fleetProfile?.id);

  useEffect(() => {
    if (bootQuery.current) return;
    bootQuery.current = true;
    const params = new URLSearchParams(window.location.search);
    if (params.get("new") === "1") openCreate();
    if (params.get("publish") === "1") {
      const id = params.get("profile");
      const profile = profiles.data?.find((item) => item.id === id) ?? profiles.data?.[0];
      if (profile) setPublishing(profile);
    }
  }, [profiles.data]);

  useEffect(() => {
    if (desiredState.data?.spec) {
      setDesiredForm(JSON.stringify(desiredState.data.spec, null, 2));
    }
  }, [desiredState.data]);

  const filtered = (profiles.data ?? []).filter((profile) => {
    const term = search.trim().toLowerCase();
    if (
      term &&
      !`${profile.display_name} ${profile.hostname} ${profile.username} ${profile.tags.join(" ")}`
        .toLowerCase()
        .includes(term)
    ) {
      return false;
    }
    if (filter === "published") return publishedByProfile.has(profile.id);
    if (filter === "offline") return !publishedByProfile.has(profile.id);
    return true;
  });

  function openCreate() {
    setEditing(null);
    setForm(EMPTY);
    setCreating(true);
    setError(null);
    setFieldErrors({});
  }

  function openEdit(profile: ServerProfile) {
    setEditing(profile);
    setCreating(false);
    setError(null);
    setFieldErrors({});
    setForm({
      display_name: profile.display_name,
      hostname: profile.hostname,
      port: String(profile.port),
      username: profile.username,
      auth_method: profile.auth_method,
      ppk_file_path: profile.ppk_file_path ?? "",
      password: "",
      sudo_password: "",
      passphrase: "",
      keepalive_transport_interval: String(profile.keepalive_transport_interval),
      keepalive_app_interval: String(profile.keepalive_app_interval),
      connection_timeout: String(profile.connection_timeout),
      max_reconnect_attempts:
        profile.max_reconnect_attempts === null || profile.max_reconnect_attempts === undefined
          ? ""
          : String(profile.max_reconnect_attempts),
      reconnect_base_delay: String(profile.reconnect_base_delay),
      notes: profile.notes ?? "",
      color: profile.color,
      tags: profile.tags,
      server_class: profile.server_class || "unclassified",
      environment: profile.environment || "dev",
      bastion_profile_id: profile.bastion_profile_id,
      credential_expires_at: profile.credential_expires_at,
      certificate_path: profile.certificate_path,
      certificate_expires_at: profile.certificate_expires_at,
      agent_forwarding: profile.agent_forwarding || "disabled",
    });
  }

  function closeForm() {
    setCreating(false);
    setEditing(null);
    setError(null);
    setFieldErrors({});
  }

  function patch<K extends keyof ServerFormState>(key: K, value: ServerFormState[K]) {
    setForm((current) => ({ ...current, [key]: value }));
    setFieldErrors((current) => {
      if (!current[key as string]) return current;
      const next = { ...current };
      delete next[key as string];
      return next;
    });
  }

  function focusFirstInvalid() {
    window.requestAnimationFrame(() =>
      window.requestAnimationFrame(() => {
        const invalid = document.querySelector<HTMLElement>('[role="dialog"] [aria-invalid="true"]');
        invalid?.scrollIntoView({ block: "center", behavior: "smooth" });
        invalid?.focus({ preventScroll: true });
      }),
    );
  }

  function openFleet(profile: ServerProfile) {
    setFleetProfile(profile);
    setPreflightResult(null);
    setDriftResult(null);
    setRunbookForm({ title: "", kind: "note", content: "" });
  }

  const save = useMutation({
    mutationFn: async () => {
      const payload: Record<string, unknown> = {
        display_name: form.display_name.trim(),
        hostname: form.hostname.trim(),
        port: numericValue(form, "port"),
        username: form.username.trim(),
        auth_method: form.auth_method,
        ppk_file_path: form.ppk_file_path?.trim() || null,
        keepalive_transport_interval: numericValue(form, "keepalive_transport_interval"),
        keepalive_app_interval: numericValue(form, "keepalive_app_interval"),
        connection_timeout: numericValue(form, "connection_timeout"),
        max_reconnect_attempts: numericValue(form, "max_reconnect_attempts"),
        reconnect_base_delay: numericValue(form, "reconnect_base_delay"),
        notes: form.notes || null,
        color: form.color,
        tags: form.tags,
        server_class: form.server_class || "unclassified",
        environment: form.environment || "dev",
        bastion_profile_id: form.bastion_profile_id || null,
        credential_expires_at: form.credential_expires_at || null,
        certificate_path: form.certificate_path || null,
        certificate_expires_at: form.certificate_expires_at || null,
        agent_forwarding: form.agent_forwarding || "disabled",
      };
      if (creating || form.password) payload.password = form.password || null;
      if (creating || form.sudo_password) payload.sudo_password = form.sudo_password || null;
      if (creating || form.passphrase) payload.passphrase = form.passphrase || null;
      if (creating) return apiPost<ServerProfile>("/api/v1/profiles", payload);
      return apiPut<ServerProfile>(`/api/v1/profiles/${editing!.id}`, payload);
    },
    onSuccess: (profile) => {
      toast.success(creating ? "Profile created" : "Profile updated", {
        description: `${profile.display_name} · ${profile.username}@${profile.hostname}`,
      });
      client.invalidateQueries({ queryKey: ["profiles"] });
      closeForm();
    },
    onError: (err) => {
      const issues = validationIssues(err);
      setError(errorMessage(err));
      if (issues.length) {
        setFieldErrors((current) => {
          const next = { ...current };
          for (const issue of issues) if (issue.field) next[issue.field] = issue.message;
          return next;
        });
        focusFirstInvalid();
      }
    },
  });

  function submitProfile() {
    const errors = validateProfile(form);
    if (Object.keys(errors).length) {
      setFieldErrors(errors);
      setError(null);
      focusFirstInvalid();
      return;
    }
    setFieldErrors({});
    setError(null);
    save.mutate();
  }

  const remove = useMutation({
    mutationFn: (profile: ServerProfile) => apiDelete(`/api/v1/profiles/${profile.id}`),
    onSuccess: () => {
      toast.success("Profile deleted");
      client.invalidateQueries({ queryKey: ["profiles"] });
      setDeleting(null);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const duplicate = useMutation({
    mutationFn: (profile: ServerProfile) => apiPost<ServerProfile>(`/api/v1/profiles/${profile.id}/duplicate`),
    onSuccess: (profile) => {
      toast.success("Profile duplicated", { description: profile.display_name });
      client.invalidateQueries({ queryKey: ["profiles"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const test = useMutation({
    mutationFn: (profile: ServerProfile) =>
      apiPost<{ ok: boolean; remote_version: string }>(`/api/v1/profiles/${profile.id}/test`),
    onSuccess: (result) => toast.success("Connection successful", { description: result.remote_version }),
    onError: (err) => toast.error("Connection test failed", { description: errorMessage(err) }),
  });

  const unpublish = useMutation({
    mutationFn: (serverId: string) => apiDelete(`/api/v1/servers/published/${serverId}`),
    onSuccess: () => {
      toast.success("Server unpublished");
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      client.invalidateQueries({ queryKey: ["connections"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const preflight = useMutation({
    mutationFn: (profile: ServerProfile) =>
      apiPost<PreflightResult>(`/api/v1/profiles/${profile.id}/preflight`),
    onSuccess: (result, profile) => {
      setFleetProfile(profile);
      setPreflightResult(result);
      setDriftResult(null);
      client.invalidateQueries({ queryKey: ["fleet"] });
    },
    onError: (err) => toast.error("Preflight failed", { description: errorMessage(err) }),
  });

  const maintenance = useMutation({
    mutationFn: ({ profile, enabled }: { profile: ServerProfile; enabled: boolean }) =>
      apiPost(`/api/v1/profiles/${profile.id}/maintenance`, {
        enabled,
        note: enabled ? "Maintenance enabled from the server card" : null,
      }),
    onSuccess: (_result, variables) => {
      toast.success(variables.enabled ? "Maintenance enabled" : "Maintenance cleared");
      client.invalidateQueries({ queryKey: ["profiles"] });
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["fleet"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const addRunbook = useMutation({
    mutationFn: () =>
      apiPost<ServerRunbook>(`/api/v1/profiles/${fleetProfile!.id}/runbooks`, runbookForm),
    onSuccess: () => {
      toast.success("Runbook added");
      setRunbookForm({ title: "", kind: "note", content: "" });
      client.invalidateQueries({ queryKey: ["fleet", "runbooks"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const removeRunbook = useMutation({
    mutationFn: (runbookId: string) => apiDelete(`/api/v1/fleet/runbooks/${runbookId}`),
    onSuccess: () => {
      toast.success("Runbook deleted");
      client.invalidateQueries({ queryKey: ["fleet", "runbooks"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const captureInventory = useMutation({
    mutationFn: () =>
      apiPost<{ kinds: Record<string, unknown[]> }>(`/api/v1/profiles/${fleetProfile!.id}/inventory`, {
        kinds: ["packages", "services"],
      }),
    onSuccess: () => {
      toast.success("Inventory captured");
      client.invalidateQueries({ queryKey: ["fleet", "inventory"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const saveDesired = useMutation({
    mutationFn: async () => {
      let spec: Record<string, unknown>;
      try {
        spec = JSON.parse(desiredForm);
      } catch {
        throw new Error("Desired state must be valid JSON");
      }
      return apiPut<DesiredState>(`/api/v1/profiles/${fleetProfile!.id}/desired-state`, { spec });
    },
    onSuccess: () => {
      toast.success("Desired state saved");
      client.invalidateQueries({ queryKey: ["fleet", "desired"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const checkDrift = useMutation({
    mutationFn: () => apiPost<DriftResult>(`/api/v1/profiles/${fleetProfile!.id}/drift/check`),
    onSuccess: (result) => {
      setDriftResult(result);
      toast.success(result.status === "IN_SYNC" ? "No drift" : `${result.drift.length} difference(s)`);
      client.invalidateQueries({ queryKey: ["fleet", "desired"] });
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  async function uploadKey(file: File) {
    setUploading(true);
    try {
      const data = new FormData();
      data.append("file", file);
      const result = await apiUpload<{ path: string; filename: string }>(
        "/api/v1/profiles/upload-key",
        data,
      );
      setForm((current) => ({ ...current, ppk_file_path: result.path }));
      toast.success("Key stored", { description: result.filename });
    } catch (err) {
      toast.error("Key upload failed", { description: errorMessage(err) });
    } finally {
      setUploading(false);
    }
  }

  const formOpen = creating || Boolean(editing);
  const publishedCount = published.data?.length ?? 0;

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow={
          <>
            <span className="h-1.5 w-1.5 rounded-full bg-coral" />
            SSH inventory
          </>
        }
        title="Servers"
        description="Saved profiles, credentials, connection policy, and publishing state."
        meta={
          <>
            <Badge tone="teal">{profiles.data?.length ?? 0} profiles</Badge>
            <Badge tone="coral">{publishedCount} published</Badge>
            <Badge tone="muted">
              {connections.data?.filter((connection) => connection.state === "CONNECTED").length ?? 0} connected
            </Badge>
          </>
        }
        actions={
          <>
            <Button variant="secondary" onClick={() => profiles.refetch()}>
              <RefreshCw size={14} className={profiles.isFetching ? "animate-spin" : ""} />
              Refresh
            </Button>
            <Button onClick={openCreate}>
              <Plus size={15} />
              New profile
            </Button>
          </>
        }
      />

      <div className="space-y-4 px-5 sm:px-7">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[230px] flex-1 sm:max-w-sm">
            <Search size={14} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-soft" />
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search profiles, hosts, tags…"
              className="pl-9"
            />
          </div>
          <div className="flex items-center gap-1 rounded-xl border border-line bg-surface p-1">
            {(["all", "published", "offline"] as const).map((value) => (
              <button
                key={value}
                onClick={() => setFilter(value)}
                className={cn(
                  "rounded-lg px-3 py-1.5 text-[11px] font-semibold capitalize transition-colors",
                  filter === value ? "bg-coral-50 text-coral-700" : "text-muted hover:text-ink",
                )}
              >
                {value}
              </button>
            ))}
          </div>
          <span className="ml-auto text-[10.5px] text-muted-soft">Showing {filtered.length}</span>
        </div>

        {profiles.isError ? (
          <InlineError title="Could not load profiles" message={String(profiles.error)} />
        ) : null}

        {profiles.isLoading ? (
          <CardGridSkeleton count={6} />
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={<Server size={22} />}
            title={profiles.data?.length ? "No matching profiles" : "No server profiles yet"}
            description={
              profiles.data?.length
                ? "Adjust your search or filter to find a profile."
                : "Add your first SSH target. Credentials are encrypted at rest and never returned by the API."
            }
            action={
              <Button onClick={openCreate}>
                <Plus size={14} /> Add profile
              </Button>
            }
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 2xl:grid-cols-3">
            {filtered.map((profile, index) => {
              const server = publishedByProfile.get(profile.id);
              const colorClass = colorChoices.find((choice) => choice.value === profile.color)?.className ?? "bg-teal";
              return (
                <div
                  key={profile.id}
                  className="card card-hover group relative overflow-hidden p-5"
                  style={{ animationDelay: `${index * 30}ms` }}
                >
                  <div className="flex items-start gap-3.5">
                    <div className={cn("flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl text-white shadow-sm", colorClass)}>
                      <Server size={19} />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <h3 className="truncate text-[13.5px] font-bold text-ink">{profile.display_name}</h3>
                        {server ? (
                          <StatusBadge status={server.status} />
                        ) : (
                          <Badge tone="muted">not published</Badge>
                        )}
                      </div>
                      <p className="mt-0.5 truncate font-mono text-[10.5px] text-muted">
                        {profile.username}@{profile.hostname}:{profile.port}
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        <Badge tone={profile.environment === "prod" ? "coral" : profile.environment === "staging" ? "amber" : profile.environment === "lab" ? "violet" : "teal"}>
                          {profile.environment || "dev"}
                        </Badge>
                        {profile.maintenance_mode ? <Badge tone="amber">maintenance</Badge> : null}
                        {healthById.get(profile.id) ? (
                          <Badge tone={healthById.get(profile.id)!.score >= 90 ? "mint" : healthById.get(profile.id)!.score >= 75 ? "teal" : healthById.get(profile.id)!.score >= 60 ? "amber" : "danger"}>
                            {healthById.get(profile.id)!.score} health
                          </Badge>
                        ) : null}
                        <Badge tone="teal">{profile.auth_method === "ppk" ? "key auth" : profile.auth_method === "certificate" ? "certificate" : "password"}</Badge>
                        {profile.tags.slice(0, 2).map((tag) => (
                          <Badge key={tag} tone="muted">{tag}</Badge>
                        ))}
                      </div>
                    </div>
                    <Dropdown
                      trigger={
                        <button className="flex h-8 w-8 items-center justify-center rounded-lg text-muted-soft transition-colors hover:bg-surface-muted hover:text-ink">
                          <MoreHorizontal size={16} />
                        </button>
                      }
                    >
                      <DropdownLabel>Profile</DropdownLabel>
                      <DropdownItem onSelect={() => openEdit(profile)}>
                        <Edit3 size={14} /> Edit profile
                      </DropdownItem>
                      <DropdownItem onSelect={() => test.mutate(profile)} disabled={test.isPending}>
                        <Wifi size={14} /> Test connection
                      </DropdownItem>
                      <DropdownItem onSelect={() => duplicate.mutate(profile)}>
                        <Copy size={14} /> Duplicate
                      </DropdownItem>
                      <DropdownSeparator />
                      <DropdownLabel>Exposure</DropdownLabel>
                      {server ? (
                        <DropdownItem danger onSelect={() => unpublish.mutate(server.id)}>
                          <EyeOff size={14} /> Unpublish
                        </DropdownItem>
                      ) : (
                        <DropdownItem onSelect={() => setPublishing(profile)}>
                          <RadioTower size={14} /> Publish to agents
                        </DropdownItem>
                      )}
                      <DropdownSeparator />
                      <DropdownLabel>Fleet</DropdownLabel>
                      <DropdownItem onSelect={() => openFleet(profile)}>
                        <BookOpen size={14} /> Runbooks & inventory
                      </DropdownItem>
                      <DropdownItem onSelect={() => preflight.mutate(profile)} disabled={preflight.isPending}>
                        <Compass size={14} /> Preflight checks
                      </DropdownItem>
                      <DropdownItem onSelect={() => maintenance.mutate({ profile, enabled: !profile.maintenance_mode })}>
                        <Wrench size={14} /> {profile.maintenance_mode ? "Clear maintenance" : "Enable maintenance"}
                      </DropdownItem>
                      <DropdownSeparator />
                      <DropdownItem danger onSelect={() => setDeleting(profile)}>
                        <Trash2 size={14} /> Delete profile
                      </DropdownItem>
                    </Dropdown>
                  </div>

                  <div className="mt-4 grid grid-cols-3 gap-2">
                    <div className="rounded-xl border border-line bg-surface-muted/60 px-2.5 py-2">
                      <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Keep-alive</p>
                      <p className="mt-0.5 text-[11px] font-bold text-ink tabular">{profile.keepalive_transport_interval}s</p>
                    </div>
                    <div className="rounded-xl border border-line bg-surface-muted/60 px-2.5 py-2">
                      <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Timeout</p>
                      <p className="mt-0.5 text-[11px] font-bold text-ink tabular">{profile.connection_timeout}s</p>
                    </div>
                    <div className="rounded-xl border border-line bg-surface-muted/60 px-2.5 py-2">
                      <p className="text-[8.5px] font-semibold uppercase tracking-wider text-muted-soft">Lease</p>
                      <p className="mt-0.5 truncate text-[11px] font-bold text-ink">
                        {server?.active_lease?.agent_name ?? "—"}
                      </p>
                    </div>
                  </div>

                  <div className="mt-3 flex items-center gap-2">
                    {server ? (
                      <>
                        <Button
                          size="sm"
                          variant="secondary"
                          className="flex-1"
                          onClick={() => setPublishing(null)}
                          disabled
                        >
                          <Check size={13} className="text-mint" /> Published
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => unpublish.mutate(server.id)}
                          loading={unpublish.isPending}
                        >
                          Unpublish
                        </Button>
                      </>
                    ) : (
                      <Button size="sm" className="flex-1" onClick={() => setPublishing(profile)}>
                        <RadioTower size={13} /> Publish to agents
                      </Button>
                    )}
                    <Button size="sm" variant="secondary" onClick={() => openEdit(profile)}>
                      <Edit3 size={13} /> Edit
                    </Button>
                  </div>
                  {server?.last_error ? (
                    <p className="mt-2 line-clamp-2 rounded-lg bg-danger/5 px-2 py-1.5 text-[10px] text-danger">
                      {server.last_error}
                    </p>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <Modal
        open={formOpen}
        onOpenChange={(open) => (open ? undefined : closeForm())}
        title={creating ? "New server profile" : `Edit ${editing?.display_name}`}
        description="Credentials are encrypted with the local secret key and never returned by the API."
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={closeForm} disabled={save.isPending}>
              Cancel
            </Button>
            <Button onClick={submitProfile} loading={save.isPending}>
              <Check size={14} />
              {creating ? "Create profile" : "Save changes"}
            </Button>
          </>
        }
      >
        <div className="space-y-5">
          {error || Object.keys(fieldErrors).length ? (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-danger/20 bg-danger/5 px-3 py-2.5 text-[12px] text-danger"
            >
              <ShieldAlert size={14} className="mt-0.5 shrink-0" />
              <div className="min-w-0">
                <p className="font-semibold">
                  {error ?? "Some details need attention before this profile can be saved."}
                </p>
                {Object.keys(fieldErrors).length ? (
                  <ul className="mt-1 space-y-0.5 text-[11.5px] font-medium">
                    {Object.entries(fieldErrors).map(([key, message]) => (
                      <li key={key}>
                        {FIELD_LABELS[key] ?? key}: {message}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            </div>
          ) : null}

          <section>
            <p className="mb-3 text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Connection</p>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Display name" required className="sm:col-span-2" error={fieldErrors.display_name}>
                <Input
                  value={form.display_name}
                  aria-invalid={Boolean(fieldErrors.display_name)}
                  onChange={(event) => patch("display_name", event.target.value)}
                  placeholder="Production web server"
                />
              </Field>
              <Field label="Hostname or IP" required error={fieldErrors.hostname}>
                <Input
                  value={form.hostname}
                  aria-invalid={Boolean(fieldErrors.hostname)}
                  onChange={(event) => patch("hostname", event.target.value)}
                  placeholder="192.168.1.10"
                />
              </Field>
              <Field label="Port" required error={fieldErrors.port}>
                <Input
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={65535}
                  value={form.port}
                  aria-invalid={Boolean(fieldErrors.port)}
                  onChange={(event) => patch("port", event.target.value)}
                />
              </Field>
              <Field label="Username" required error={fieldErrors.username}>
                <Input
                  value={form.username}
                  aria-invalid={Boolean(fieldErrors.username)}
                  onChange={(event) => patch("username", event.target.value)}
                  placeholder="deploy"
                />
              </Field>
              <Field label="Color">
                <div className="flex h-[42px] items-center gap-2 rounded-xl border border-line bg-surface px-3">
                  {colorChoices.map((choice) => (
                    <button
                      key={choice.value}
                      onClick={() => patch("color", choice.value)}
                      className={cn(
                        "h-5 w-5 rounded-full transition-transform",
                        choice.className,
                        form.color === choice.value ? "scale-110 ring-2 ring-ink/20 ring-offset-2" : "opacity-70 hover:opacity-100",
                      )}
                      aria-label={choice.value}
                    />
                  ))}
                </div>
              </Field>
            </div>
          </section>

          <section>
            <p className="mb-3 text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Authentication</p>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Method">
                <Select
                  value={form.auth_method}
                  onChange={(event) =>
                    patch("auth_method", event.target.value as "ppk" | "password" | "certificate")
                  }
                >
                  <option value="ppk">Private key (PPK / OpenSSH)</option>
                  <option value="password">Password</option>
                  <option value="certificate">SSH certificate</option>
                </Select>
              </Field>
              <Field label="Key passphrase" hint={editing?.has_passphrase ? "stored" : "optional"}>
                <Input
                  type="password"
                  value={form.passphrase ?? ""}
                  onChange={(event) => patch("passphrase", event.target.value)}
                  placeholder={editing?.has_passphrase ? "•••••••• (leave blank to keep)" : "Optional"}
                />
              </Field>
              {form.auth_method === "ppk" || form.auth_method === "certificate" ? (
                <Field label="Private key file" required className="sm:col-span-2" error={fieldErrors.ppk_file_path}>
                  <div className="flex gap-2">
                    <Input
                      value={form.ppk_file_path ?? ""}
                      aria-invalid={Boolean(fieldErrors.ppk_file_path)}
                      onChange={(event) => patch("ppk_file_path", event.target.value)}
                      placeholder="C:\Users\you\.ssh\server.ppk"
                      className="font-mono text-[11px]"
                    />
                    <input
                      ref={fileInput}
                      type="file"
                      className="hidden"
                      accept=".ppk,.pem,.key,*"
                      onChange={(event) => {
                        const file = event.target.files?.[0];
                        if (file) uploadKey(file);
                      }}
                    />
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => fileInput.current?.click()}
                      loading={uploading}
                    >
                      <Upload size={14} /> Upload
                    </Button>
                  </div>
                </Field>
              ) : (
                <>
                  <Field label="Password" hint={editing?.has_password ? "stored" : undefined}>
                    <Input
                      type="password"
                      value={form.password ?? ""}
                      onChange={(event) => patch("password", event.target.value)}
                      placeholder={editing?.has_password ? "•••••••• (leave blank to keep)" : "SSH password"}
                    />
                  </Field>
                  <Field label="Sudo password" hint={editing?.has_sudo_password ? "stored" : "optional"}>
                    <Input
                      type="password"
                      value={form.sudo_password ?? ""}
                      onChange={(event) => patch("sudo_password", event.target.value)}
                      placeholder={editing?.has_sudo_password ? "•••••••• (leave blank to keep)" : "For sudo commands"}
                    />
                  </Field>
                </>
              )}
            </div>
          </section>

          <section>
            <p className="mb-3 text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Advanced</p>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Transport keep-alive (s)" error={fieldErrors.keepalive_transport_interval}>
                <Input
                  type="number"
                  inputMode="numeric"
                  min={5}
                  max={3600}
                  value={form.keepalive_transport_interval}
                  aria-invalid={Boolean(fieldErrors.keepalive_transport_interval)}
                  onChange={(event) => patch("keepalive_transport_interval", event.target.value)}
                />
              </Field>
              <Field label="Application heartbeat (s)" error={fieldErrors.keepalive_app_interval}>
                <Input
                  type="number"
                  inputMode="numeric"
                  min={5}
                  max={3600}
                  value={form.keepalive_app_interval}
                  aria-invalid={Boolean(fieldErrors.keepalive_app_interval)}
                  onChange={(event) => patch("keepalive_app_interval", event.target.value)}
                />
              </Field>
              <Field label="Connection timeout (s)" error={fieldErrors.connection_timeout}>
                <Input
                  type="number"
                  inputMode="numeric"
                  min={5}
                  max={120}
                  value={form.connection_timeout}
                  aria-invalid={Boolean(fieldErrors.connection_timeout)}
                  onChange={(event) => patch("connection_timeout", event.target.value)}
                />
              </Field>
              <Field label="Reconnect base delay (s)" error={fieldErrors.reconnect_base_delay}>
                <Input
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={120}
                  value={form.reconnect_base_delay}
                  aria-invalid={Boolean(fieldErrors.reconnect_base_delay)}
                  onChange={(event) => patch("reconnect_base_delay", event.target.value)}
                />
              </Field>
              <Field
                label="Max reconnect attempts"
                hint="blank = unlimited"
                error={fieldErrors.max_reconnect_attempts}
              >
                <Input
                  type="number"
                  inputMode="numeric"
                  min={0}
                  value={form.max_reconnect_attempts}
                  aria-invalid={Boolean(fieldErrors.max_reconnect_attempts)}
                  onChange={(event) => patch("max_reconnect_attempts", event.target.value)}
                />
              </Field>
              <Field label="Tags" hint="comma separated">
                <Input
                  value={(form.tags ?? []).join(", ")}
                  onChange={(event) =>
                    patch(
                      "tags",
                      event.target.value
                        .split(",")
                        .map((tag) => tag.trim())
                        .filter(Boolean),
                    )
                  }
                  placeholder="production, web"
                />
              </Field>
              <Field label="Lease class" hint="prod, staging, lab">
                <Select
                  value={form.server_class ?? "unclassified"}
                  onChange={(event) => patch("server_class", event.target.value)}
                >
                  <option value="unclassified">Unclassified</option>
                  <option value="prod">Production</option>
                  <option value="staging">Staging</option>
                  <option value="lab">Lab</option>
                  <option value="dev">Development</option>
                </Select>
              </Field>
              <Field label="Environment" hint="policy guard label">
                <Select
                  value={form.environment ?? "dev"}
                  onChange={(event) => patch("environment", event.target.value)}
                >
                  <option value="dev">Development</option>
                  <option value="staging">Staging</option>
                  <option value="prod">Production</option>
                  <option value="lab">Lab</option>
                </Select>
              </Field>
              <Field label="Bastion / jump host">
                <Select
                  value={form.bastion_profile_id ?? ""}
                  onChange={(event) => patch("bastion_profile_id", event.target.value || null)}
                >
                  <option value="">Direct connection</option>
                  {(profiles.data ?? [])
                    .filter((item) => item.id !== editing?.id)
                    .map((item) => (
                      <option key={item.id} value={item.id}>{item.display_name}</option>
                    ))}
                </Select>
              </Field>
              <Field label="Credential expires" hint="rotation reminder">
                <Input
                  type="date"
                  value={(form.credential_expires_at ?? "").slice(0, 10)}
                  onChange={(event) => patch("credential_expires_at", event.target.value || null)}
                />
              </Field>
              <Field label="Agent forwarding">
                <Select
                  value={form.agent_forwarding ?? "disabled"}
                  onChange={(event) => patch("agent_forwarding", event.target.value)}
                >
                  <option value="disabled">Disabled</option>
                  <option value="enabled">Enabled</option>
                </Select>
              </Field>
              <Field label="Certificate path" hint="OpenSSH user certificate">
                <Input
                  value={form.certificate_path ?? ""}
                  onChange={(event) => patch("certificate_path", event.target.value || null)}
                />
              </Field>
              <Field label="Certificate expires">
                <Input
                  type="date"
                  value={(form.certificate_expires_at ?? "").slice(0, 10)}
                  onChange={(event) => patch("certificate_expires_at", event.target.value || null)}
                />
              </Field>
              <Field label="Notes" className="sm:col-span-2">
                <Textarea
                  value={form.notes ?? ""}
                  onChange={(event) => patch("notes", event.target.value)}
                  rows={2}
                  placeholder="Maintenance windows, ownership, safety notes…"
                />
              </Field>
            </div>
          </section>
        </div>
      </Modal>

      <PublishDialog
        open={Boolean(publishing)}
        onOpenChange={(open) => !open && setPublishing(null)}
        profiles={profiles.data ?? []}
        defaultProfileId={publishing?.id}
      />

      <Modal
        open={Boolean(fleetProfile)}
        onOpenChange={(open) => !open && setFleetProfile(null)}
        title={`Fleet tools · ${fleetProfile?.display_name ?? ""}`}
        description="Preflight, runbooks, inventory, desired state, and drift."
        size="xl"
        footer={
          <>
            <Button variant="secondary" onClick={() => setFleetProfile(null)}>Close</Button>
            <Button onClick={() => fleetProfile && preflight.mutate(fleetProfile)} loading={preflight.isPending}>
              <Compass size={14} /> Run preflight
            </Button>
          </>
        }
      >
        <div className="space-y-5">
          {preflightResult ? (
            <section>
              <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Preflight</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {preflightResult.checks.map((check) => (
                  <div key={check.id} className="flex items-start gap-2 rounded-xl border border-line bg-surface px-3 py-2">
                    <span className={cn("mt-0.5 h-2 w-2 rounded-full", check.status === "ok" ? "bg-mint" : check.status === "warn" ? "bg-amber" : "bg-danger")} />
                    <div className="min-w-0 flex-1">
                      <p className="text-[11px] font-semibold text-ink">{check.label}</p>
                      <p className="truncate text-[10px] text-muted">{check.detail}</p>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          <section>
            <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Runbooks</p>
            <div className="space-y-2">
              {(runbooks.data ?? []).map((runbook) => (
                <div key={runbook.id} className="rounded-xl border border-line bg-surface px-3 py-2.5">
                  <div className="flex items-center gap-2">
                    <p className="min-w-0 flex-1 text-[11.5px] font-semibold text-ink">{runbook.title}</p>
                    <Badge tone="muted">{runbook.kind}</Badge>
                    <Button size="sm" variant="ghost" onClick={() => removeRunbook.mutate(runbook.id)}><Trash2 size={12} /></Button>
                  </div>
                  <pre className="mt-1 max-h-28 overflow-auto whitespace-pre-wrap text-[10px] text-muted">{runbook.content}</pre>
                </div>
              ))}
              {!(runbooks.data ?? []).length ? <p className="rounded-xl border border-line bg-surface-muted px-3 py-3 text-[11px] text-muted">No runbooks attached yet.</p> : null}
            </div>
            <div className="mt-2 grid gap-2 sm:grid-cols-[1fr_140px]">
              <Input value={runbookForm.title} onChange={(event) => setRunbookForm((current) => ({ ...current, title: event.target.value }))} placeholder="Runbook title" />
              <Input value={runbookForm.kind} onChange={(event) => setRunbookForm((current) => ({ ...current, kind: event.target.value }))} placeholder="kind" />
            </div>
            <Textarea className="mt-2" rows={3} value={runbookForm.content} onChange={(event) => setRunbookForm((current) => ({ ...current, content: event.target.value }))} placeholder="Steps, commands, escalation notes…" />
            <Button size="sm" className="mt-2" onClick={() => addRunbook.mutate()} loading={addRunbook.isPending} disabled={!runbookForm.title.trim()}>
              <Plus size={13} /> Add runbook
            </Button>
          </section>

          <section>
            <div className="mb-2 flex items-center justify-between">
              <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Inventory</p>
              <Button size="sm" variant="secondary" onClick={() => captureInventory.mutate()} loading={captureInventory.isPending}>
                <Boxes size={13} /> Capture now
              </Button>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="rounded-xl border border-line bg-surface px-3 py-2.5">
                <p className="text-[10px] text-muted">Packages</p>
                <p className="text-lg font-black text-ink">{latestInventory.data?.packages?.count ?? 0}</p>
                <p className="text-[10px] text-muted-soft">{latestInventory.data?.packages?.captured_at ? relative(latestInventory.data.packages.captured_at) : "never captured"}</p>
              </div>
              <div className="rounded-xl border border-line bg-surface px-3 py-2.5">
                <p className="text-[10px] text-muted">Services</p>
                <p className="text-lg font-black text-ink">{latestInventory.data?.services?.count ?? 0}</p>
                <p className="text-[10px] text-muted-soft">{latestInventory.data?.services?.captured_at ? relative(latestInventory.data.services.captured_at) : "never captured"}</p>
              </div>
            </div>
          </section>

          <section>
            <div className="mb-2 flex items-center justify-between">
              <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Desired state</p>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" onClick={() => saveDesired.mutate()} loading={saveDesired.isPending}>Save</Button>
                <Button size="sm" onClick={() => checkDrift.mutate()} loading={checkDrift.isPending}>Check drift</Button>
              </div>
            </div>
            <Textarea className="font-mono text-[11px]" rows={8} value={desiredForm} onChange={(event) => setDesiredForm(event.target.value)} />
            {driftResult ? (
              <div className="mt-2 rounded-xl border border-line bg-surface px-3 py-2.5">
                <div className="flex items-center gap-2">
                  <Badge tone={driftResult.status === "IN_SYNC" ? "mint" : "danger"}>{driftResult.status}</Badge>
                  <span className="text-[10.5px] text-muted">{driftResult.drift.length} difference(s)</span>
                </div>
                <div className="mt-2 space-y-1">
                  {driftResult.drift.map((item, index) => (
                    <p key={`${item.kind}-${item.name}-${index}`} className="text-[10.5px] text-muted">
                      <span className="font-semibold text-ink">{item.kind}:{item.name}</span> {item.issue}
                      {item.expected ? ` · expected ${item.expected}` : ""}{item.actual ? ` · actual ${item.actual}` : ""}
                    </p>
                  ))}
                </div>
              </div>
            ) : null}
            {desiredState.data ? (
              <p className="mt-1 text-[10px] text-muted-soft">Last checked {desiredState.data.last_checked_at ? relative(desiredState.data.last_checked_at) : "never"} · status {desiredState.data.status}</p>
            ) : null}
          </section>
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={`Delete ${deleting?.display_name}?`}
        description="This removes the profile and its encrypted credentials. Published servers must be unpublished first."
        confirmLabel="Delete profile"
        danger
        loading={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting)}
      />
    </div>
  );
}
