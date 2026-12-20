import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuditLogs } from "@/hooks/use-tenancy";

const ACTIONS = [
  "",
  "auth.login",
  "auth.logout",
  "auth.register",
  "auth.password_change",
  "auth.refresh_reuse",
  "user.create",
  "user.update",
  "user.remove",
  "role.create",
  "role.update",
  "role.delete",
  "organization.update",
  "document.permissions_replace",
];

export function AuditPage() {
  const [action, setAction] = useState("");
  const logs = useAuditLogs(action || undefined);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Audit logs</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Append-only record of authentication and administrative actions in this organization. There
          is no endpoint that edits or deletes an entry.
        </p>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-3">
            <CardTitle>Recent entries</CardTitle>
            <select
              aria-label="Filter by action"
              value={action}
              onChange={(event) => setAction(event.target.value)}
              className="ml-auto h-8 rounded-lg border border-line bg-abyss-900 px-2 text-xs text-ink"
            >
              {ACTIONS.map((value) => (
                <option key={value || "all"} value={value}>
                  {value || "all actions"}
                </option>
              ))}
            </select>
          </div>
          <CardDescription>
            {logs.data ? `${logs.data.meta.total} matching entries` : "Loading…"}
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {logs.isLoading ? (
            <div className="space-y-2 p-5">
              {Array.from({ length: 5 }).map((_, index) => (
                <Skeleton key={index} className="h-9 w-full" />
              ))}
            </div>
          ) : logs.isError ? (
            <p className="px-5 py-6 text-sm text-signal-risk">
              {logs.error instanceof Error ? logs.error.message : "Could not load the audit log."}
            </p>
          ) : logs.data?.items.length === 0 ? (
            <p className="px-5 py-6 text-sm text-ink-muted">No entries match that filter.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-line text-[11px] uppercase tracking-[0.12em] text-ink-faint">
                    <th className="px-5 py-2.5 font-medium">When</th>
                    <th className="px-5 py-2.5 font-medium">Action</th>
                    <th className="px-5 py-2.5 font-medium">Outcome</th>
                    <th className="px-5 py-2.5 font-medium">Resource</th>
                    <th className="px-5 py-2.5 font-medium">Request</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {logs.data?.items.map((entry) => (
                    <tr key={entry.id}>
                      <td className="whitespace-nowrap px-5 py-2.5 text-xs text-ink-muted">
                        {new Date(entry.created_at).toLocaleString()}
                      </td>
                      <td className="px-5 py-2.5 font-mono text-[11px]">{entry.action}</td>
                      <td className="px-5 py-2.5">
                        <Badge
                          tone={
                            entry.outcome === "success"
                              ? "ok"
                              : entry.outcome === "denied"
                                ? "warn"
                                : "risk"
                          }
                        >
                          {entry.outcome}
                        </Badge>
                      </td>
                      <td className="px-5 py-2.5 text-xs text-ink-muted">
                        {entry.resource_type ?? "—"}
                      </td>
                      <td className="px-5 py-2.5 font-mono text-[10px] text-ink-faint">
                        {entry.request_id ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
