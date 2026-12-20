import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useOrganization, useUpdateOrganization } from "@/hooks/use-tenancy";
import { useSession } from "@/lib/session";

export function OrganizationPage() {
  const canWrite = useSession((state) => state.can("organization:write"));
  const organization = useOrganization();
  const update = useUpdateOrganization();
  const [name, setName] = useState("");

  useEffect(() => {
    if (organization.data) setName(organization.data.name);
  }, [organization.data]);

  const dirty = organization.data ? name.trim() !== organization.data.name : false;

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Organization</h1>
        <p className="mt-1 text-sm text-ink-muted">
          The tenant this session belongs to. Every document, role and audit entry is scoped to it.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Profile</CardTitle>
          <CardDescription>
            {canWrite ? "Owners and administrators can rename the organization." : "Read only."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {organization.isLoading ? (
            <Skeleton className="h-24 w-full" />
          ) : organization.isError ? (
            <p className="text-sm text-signal-risk">
              {organization.error instanceof Error
                ? organization.error.message
                : "Could not load the organization."}
            </p>
          ) : (
            <>
              <div className="space-y-1.5">
                <label htmlFor="org-name" className="text-xs font-medium text-ink-muted">
                  Name
                </label>
                <div className="flex gap-2">
                  <input
                    id="org-name"
                    value={name}
                    disabled={!canWrite}
                    onChange={(event) => setName(event.target.value)}
                    className="h-9 w-full max-w-md rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink focus:border-cyan-accent/60 focus:outline-none disabled:opacity-60"
                  />
                  <Button
                    disabled={!dirty || update.isPending}
                    onClick={() => update.mutate({ name })}
                  >
                    {update.isPending ? "Saving…" : "Save"}
                  </Button>
                </div>
              </div>

              <dl className="grid gap-3 border-t border-line pt-4 text-xs sm:grid-cols-2">
                <div>
                  <dt className="text-[10px] uppercase tracking-[0.12em] text-ink-faint">Slug</dt>
                  <dd className="mt-0.5 font-mono text-[11px]">{organization.data?.slug}</dd>
                </div>
                <div>
                  <dt className="text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                    Organization id
                  </dt>
                  <dd className="mt-0.5 font-mono text-[11px]">{organization.data?.id}</dd>
                </div>
                <div>
                  <dt className="text-[10px] uppercase tracking-[0.12em] text-ink-faint">Created</dt>
                  <dd className="mt-0.5">
                    {organization.data
                      ? new Date(organization.data.created_at).toLocaleString()
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] uppercase tracking-[0.12em] text-ink-faint">Your role</dt>
                  <dd className="mt-0.5">
                    <Badge tone="accent">{useSession.getState().role ?? "—"}</Badge>
                  </dd>
                </div>
              </dl>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
