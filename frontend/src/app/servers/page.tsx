"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowUpRight,
  Check,
  ChevronDown,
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
  ShieldCheck,
  Trash2,
  Upload,
  Wifi,
  WifiOff,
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
  useProfiles,
  usePublished,
} from "@/lib/queries";
import { apiDelete, apiPost, apiPut, apiUpload } from "@/lib/api";
import { cn, errorMessage, relative } from "@/lib/utils";
import type { ProfileInput, PublishedServer, ServerProfile } from "@/types";

const EMPTY: ProfileInput = {
  display_name: "",
  hostname: "",
  port: 22,
  username: "",
  auth_method: "ppk",
  ppk_file_path: "",
  password: "",
  sudo_password: "",
  passphrase: "",
  keepalive_transport_interval: 30,
  keepalive_app_interval: 60,
  connection_timeout: 30,
  max_reconnect_attempts: null,
  reconnect_base_delay: 5,
  notes: "",
  color: "teal",
  tags: [],
  server_class: "unclassified",
};

const colorChoices = [
  { value: "teal", className: "bg-teal" },
  { value: "coral", className: "bg-coral" },
  { value: "violet", className: "bg-violet" },
  { value: "mint", className: "bg-mint" },
  { value: "sky", className: "bg-sky" },
  { value: "amber", className: "bg-amber" },
];

export default function ServersPage() {
  const client = useQueryClient();
  const profiles = useProfiles();
  const published = usePublished();
  const connections = useConnections();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "published" | "offline">("all");
  const [editing, setEditing] = useState<ServerProfile | null>(null);
  const [creating, setCreating] = useState(false);
  const [publishing, setPublishing] = useState<ServerProfile | null>(null);
  const [deleting, setDeleting] = useState<ServerProfile | null>(null);
  const [form, setForm] = useState<ProfileInput>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const bootQuery = useRef(false);

  const publishedByProfile = useMemo(() => {
    const map = new Map<string, PublishedServer>();
    for (const server of published.data ?? []) map.set(server.profile_id, server);
    return map;
  }, [published.data]);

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
  }

  function openEdit(profile: ServerProfile) {
    setEditing(profile);
    setCreating(false);
    setError(null);
    setForm({
      display_name: profile.display_name,
      hostname: profile.hostname,
      port: profile.port,
      username: profile.username,
      auth_method: profile.auth_method,
      ppk_file_path: profile.ppk_file_path ?? "",
      password: "",
      sudo_password: "",
      passphrase: "",
      keepalive_transport_interval: profile.keepalive_transport_interval,
      keepalive_app_interval: profile.keepalive_app_interval,
      connection_timeout: profile.connection_timeout,
      max_reconnect_attempts: profile.max_reconnect_attempts,
      reconnect_base_delay: profile.reconnect_base_delay,
      notes: profile.notes ?? "",
      color: profile.color,
      tags: profile.tags,
      server_class: profile.server_class || "unclassified",
    });
  }

  function closeForm() {
    setCreating(false);
    setEditing(null);
    setError(null);
  }

  const save = useMutation({
    mutationFn: async () => {
      const payload: Record<string, unknown> = {
        display_name: form.display_name,
        hostname: form.hostname,
        port: Number(form.port),
        username: form.username,
        auth_method: form.auth_method,
        ppk_file_path: form.ppk_file_path || null,
        keepalive_transport_interval: Number(form.keepalive_transport_interval),
        keepalive_app_interval: Number(form.keepalive_app_interval),
        connection_timeout: Number(form.connection_timeout),
        max_reconnect_attempts:
          form.max_reconnect_attempts === null || form.max_reconnect_attempts === undefined
            ? null
            : Number(form.max_reconnect_attempts),
        reconnect_base_delay: Number(form.reconnect_base_delay),
        notes: form.notes || null,
        color: form.color,
        tags: form.tags,
        server_class: form.server_class || "unclassified",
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
    onError: (err) => setError(errorMessage(err)),
  });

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
                        <Badge tone="teal">{profile.auth_method === "ppk" ? "key auth" : "password"}</Badge>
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
            <Button onClick={() => save.mutate()} loading={save.isPending}>
              <Check size={14} />
              {creating ? "Create profile" : "Save changes"}
            </Button>
          </>
        }
      >
        <div className="space-y-5">
          {error ? (
            <div className="rounded-xl border border-danger/20 bg-danger/5 px-3 py-2 text-[12px] text-danger">{error}</div>
          ) : null}

          <section>
            <p className="mb-3 text-[10px] font-bold uppercase tracking-[0.16em] text-coral-600">Connection</p>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Display name" required className="sm:col-span-2">
                <Input
                  value={form.display_name}
                  onChange={(event) => setForm((current) => ({ ...current, display_name: event.target.value }))}
                  placeholder="Production web server"
                />
              </Field>
              <Field label="Hostname or IP" required>
                <Input
                  value={form.hostname}
                  onChange={(event) => setForm((current) => ({ ...current, hostname: event.target.value }))}
                  placeholder="192.168.1.10"
                />
              </Field>
              <Field label="Port" required>
                <Input
                  type="number"
                  value={form.port}
                  onChange={(event) => setForm((current) => ({ ...current, port: Number(event.target.value) }))}
                />
              </Field>
              <Field label="Username" required>
                <Input
                  value={form.username}
                  onChange={(event) => setForm((current) => ({ ...current, username: event.target.value }))}
                  placeholder="deploy"
                />
              </Field>
              <Field label="Color">
                <div className="flex h-[42px] items-center gap-2 rounded-xl border border-line bg-surface px-3">
                  {colorChoices.map((choice) => (
                    <button
                      key={choice.value}
                      onClick={() => setForm((current) => ({ ...current, color: choice.value }))}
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
                    setForm((current) => ({ ...current, auth_method: event.target.value as "ppk" | "password" }))
                  }
                >
                  <option value="ppk">Private key (PPK / OpenSSH)</option>
                  <option value="password">Password</option>
                </Select>
              </Field>
              <Field label="Key passphrase" hint={editing?.has_passphrase ? "stored" : "optional"}>
                <Input
                  type="password"
                  value={form.passphrase ?? ""}
                  onChange={(event) => setForm((current) => ({ ...current, passphrase: event.target.value }))}
                  placeholder={editing?.has_passphrase ? "•••••••• (leave blank to keep)" : "Optional"}
                />
              </Field>
              {form.auth_method === "ppk" ? (
                <Field label="Private key file" required className="sm:col-span-2">
                  <div className="flex gap-2">
                    <Input
                      value={form.ppk_file_path ?? ""}
                      onChange={(event) => setForm((current) => ({ ...current, ppk_file_path: event.target.value }))}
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
                      onChange={(event) => setForm((current) => ({ ...current, password: event.target.value }))}
                      placeholder={editing?.has_password ? "•••••••• (leave blank to keep)" : "SSH password"}
                    />
                  </Field>
                  <Field label="Sudo password" hint={editing?.has_sudo_password ? "stored" : "optional"}>
                    <Input
                      type="password"
                      value={form.sudo_password ?? ""}
                      onChange={(event) => setForm((current) => ({ ...current, sudo_password: event.target.value }))}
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
              <Field label="Transport keep-alive (s)">
                <Input
                  type="number"
                  value={form.keepalive_transport_interval}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, keepalive_transport_interval: Number(event.target.value) }))
                  }
                />
              </Field>
              <Field label="Application heartbeat (s)">
                <Input
                  type="number"
                  value={form.keepalive_app_interval}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, keepalive_app_interval: Number(event.target.value) }))
                  }
                />
              </Field>
              <Field label="Connection timeout (s)">
                <Input
                  type="number"
                  value={form.connection_timeout}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, connection_timeout: Number(event.target.value) }))
                  }
                />
              </Field>
              <Field label="Reconnect base delay (s)">
                <Input
                  type="number"
                  value={form.reconnect_base_delay}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, reconnect_base_delay: Number(event.target.value) }))
                  }
                />
              </Field>
              <Field label="Max reconnect attempts" hint="blank = unlimited">
                <Input
                  type="number"
                  value={form.max_reconnect_attempts ?? ""}
                  onChange={(event) =>
                    setForm((current) => ({
                      ...current,
                      max_reconnect_attempts: event.target.value === "" ? null : Number(event.target.value),
                    }))
                  }
                />
              </Field>
              <Field label="Tags" hint="comma separated">
                <Input
                  value={(form.tags ?? []).join(", ")}
                  onChange={(event) =>
                    setForm((current) => ({
                      ...current,
                      tags: event.target.value
                        .split(",")
                        .map((tag) => tag.trim())
                        .filter(Boolean),
                    }))
                  }
                  placeholder="production, web"
                />
              </Field>
              <Field label="Lease class" hint="prod, staging, lab">
                <Select
                  value={form.server_class ?? "unclassified"}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, server_class: event.target.value }))
                  }
                >
                  <option value="unclassified">Unclassified</option>
                  <option value="prod">Production</option>
                  <option value="staging">Staging</option>
                  <option value="lab">Lab</option>
                  <option value="dev">Development</option>
                </Select>
              </Field>
              <Field label="Notes" className="sm:col-span-2">
                <Textarea
                  value={form.notes ?? ""}
                  onChange={(event) => setForm((current) => ({ ...current, notes: event.target.value }))}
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
