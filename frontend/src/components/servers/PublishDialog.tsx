"use client";

import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { RadioTower, Sparkles } from "lucide-react";
import { Modal } from "@/components/ui/modal";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/controls";
import { apiPost } from "@/lib/api";
import type { PublishedServer, ServerProfile } from "@/types";
import { errorMessage } from "@/lib/utils";

export function PublishDialog({
  open,
  onOpenChange,
  profiles,
  defaultProfileId,
  onPublished,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  profiles: ServerProfile[];
  defaultProfileId?: string;
  onPublished?: (server: PublishedServer) => void;
}) {
  const client = useQueryClient();
  const [profileId, setProfileId] = useState(defaultProfileId ?? "");
  const [alias, setAlias] = useState("");
  const [description, setDescription] = useState("");
  const [autoStart, setAutoStart] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setProfileId(defaultProfileId ?? profiles[0]?.id ?? "");
      setAlias("");
      setDescription("");
      setAutoStart(true);
      setError(null);
    }
  }, [open, defaultProfileId, profiles]);

  const mutation = useMutation({
    mutationFn: () =>
      apiPost<PublishedServer>("/api/v1/servers/published", {
        profile_id: profileId,
        alias: alias.trim() || null,
        description: description.trim() || null,
        auto_start: autoStart,
      }),
    onSuccess: (server) => {
      toast.success(`Published ${server.alias}`, {
        description: "Agents can now see and claim this server.",
      });
      client.invalidateQueries({ queryKey: ["published"] });
      client.invalidateQueries({ queryKey: ["analytics"] });
      client.invalidateQueries({ queryKey: ["connections"] });
      onPublished?.(server);
      onOpenChange(false);
    },
    onError: (err) => setError(errorMessage(err)),
  });

  const selected = profiles.find((profile) => profile.id === profileId);

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title="Publish a server"
      description="Publishing opens a live SSH connection and makes it visible to agents. You stay in control."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button
            onClick={() => mutation.mutate()}
            loading={mutation.isPending}
            disabled={!profileId}
          >
            <RadioTower size={15} />
            Publish server
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="flex items-start gap-3 rounded-2xl border border-coral/15 bg-coral-50/70 p-4">
          <Sparkles size={16} className="mt-0.5 text-coral" />
          <p className="text-[11.5px] leading-relaxed text-coral-700">
            Agents can see published servers and claim an exclusive lease. They can never publish a
            profile on their own.
          </p>
        </div>
        {error ? (
          <div className="rounded-xl border border-danger/20 bg-danger/5 px-3 py-2 text-[12px] text-danger">
            {error}
          </div>
        ) : null}
        <Field label="Server profile" required>
          <Select value={profileId} onChange={(event) => setProfileId(event.target.value)}>
            <option value="">Select a profile…</option>
            {profiles.map((profile) => (
              <option key={profile.id} value={profile.id}>
                {profile.display_name} — {profile.username}@{profile.hostname}
              </option>
            ))}
          </Select>
        </Field>
        {selected ? (
          <div className="grid grid-cols-3 gap-2 rounded-xl border border-line bg-surface-muted p-3 text-[11px]">
            <div>
              <p className="text-muted-soft">Host</p>
              <p className="truncate font-semibold text-ink">{selected.hostname}</p>
            </div>
            <div>
              <p className="text-muted-soft">User</p>
              <p className="truncate font-semibold text-ink">{selected.username}</p>
            </div>
            <div>
              <p className="text-muted-soft">Auth</p>
              <p className="font-semibold uppercase text-ink">{selected.auth_method}</p>
            </div>
          </div>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Alias" hint="Agent-facing name">
            <Input
              value={alias}
              onChange={(event) => setAlias(event.target.value)}
              placeholder="production-web"
              maxLength={80}
            />
          </Field>
          <div className="flex flex-col justify-end">
            <div className="flex items-center justify-between rounded-xl border border-line bg-surface-muted px-3.5 py-2.5">
              <div>
                <p className="text-[11.5px] font-semibold text-ink">Auto-start</p>
                <p className="text-[9.5px] text-muted">Reconnect after restarts</p>
              </div>
              <Switch checked={autoStart} onCheckedChange={setAutoStart} />
            </div>
          </div>
        </div>
        <Field label="Description" hint="optional">
          <Textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="What this server is for and any safety notes."
            rows={3}
          />
        </Field>
      </div>
    </Modal>
  );
}
