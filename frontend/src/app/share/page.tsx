"use client";

import { useEffect, useState } from "react";
import { LockKeyhole, Link2 } from "lucide-react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { InlineError } from "@/components/ui/feedback";
import { apiGet } from "@/lib/api";
import { errorMessage } from "@/lib/utils";

interface SharedScope {
  scope_type: string;
  scope_id: string;
  permissions: string[];
  expires_at: string;
  uses: number;
}

export default function SharePage() {
  const [token, setToken] = useState("");
  const [shared, setShared] = useState<SharedScope | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const value = new URLSearchParams(window.location.search).get("token") || "";
    setToken(value);
    if (!value) {
      setError("This share link has no token.");
      return;
    }
    apiGet<SharedScope>(`/api/v1/collaboration/shares/resolve/${encodeURIComponent(value)}`)
      .then(setShared)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  return (
    <div className="pb-10">
      <PageHeader
        eyebrow="Scoped share"
        title="Shared view"
        description="A read-only link created by the operator. It expires and can be revoked at any time."
        meta={shared ? <Badge tone="mint">{shared.scope_type}</Badge> : <Badge tone="muted">unresolved</Badge>}
      />
      <div className="px-5 sm:px-7">
        {error ? <InlineError message={error} /> : null}
        {shared ? (
          <Card>
            <CardHeader icon={<Link2 size={16} />} title={`${shared.scope_type} · ${shared.scope_id}`} subtitle={`Expires ${shared.expires_at} · ${shared.uses} use(s)`} />
            <CardBody className="space-y-3 pt-4">
              <div className="rounded-xl border border-line bg-surface-muted/40 p-3 text-[11.5px] text-muted">
                <p className="font-semibold text-ink">Permissions</p>
                <p>{shared.permissions.join(", ") || "read"}</p>
              </div>
              <p className="flex items-start gap-2 text-[10.5px] text-muted">
                <LockKeyhole size={14} className="mt-0.5 shrink-0 text-coral" />
                This view is intentionally read-only. Ask the operator for a full session or run view if you need actions.
              </p>
              <div className="text-[10px] text-muted-soft">Token prefix {token.slice(0, 8)} · do not forward this link.</div>
            </CardBody>
          </Card>
        ) : null}
      </div>
    </div>
  );
}
