import { useState } from "react";
import { Plus, ShieldOff, UserMinus } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useCreateMember,
  useMembers,
  useRemoveMember,
  useRoles,
  useUpdateMember,
} from "@/hooks/use-tenancy";
import { useSession } from "@/lib/session";

export function UsersPage() {
  const { can, user } = useSession();
  const canWrite = can("users:write");
  const members = useMembers();
  const roles = useRoles();
  const createMember = useCreateMember();
  const updateMember = useUpdateMember();
  const removeMember = useRemoveMember();

  const [form, setForm] = useState({ email: "", full_name: "", password: "", role_id: "" });
  const [error, setError] = useState<string | null>(null);

  const roleList = roles.data ?? [];
  const defaultRole = roleList.find((role) => role.name === "viewer")?.id ?? roleList[0]?.id ?? "";

  async function onAdd(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await createMember.mutateAsync({ ...form, role_id: form.role_id || defaultRole });
      setForm({ email: "", full_name: "", password: "", role_id: "" });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not add the member.");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">User management</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Members of this organization. Each person has exactly one role, and permissions take effect
          on their next request.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Members</CardTitle>
          <CardDescription>
            {members.data ? `${members.data.meta.total} member(s)` : "Loading…"}
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {members.isLoading ? (
            <div className="space-y-2 p-5">
              {Array.from({ length: 3 }).map((_, index) => (
                <Skeleton key={index} className="h-10 w-full" />
              ))}
            </div>
          ) : members.isError ? (
            <p className="px-5 py-6 text-sm text-signal-risk">
              {members.error instanceof Error ? members.error.message : "Could not load members."}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-line text-[11px] uppercase tracking-[0.12em] text-ink-faint">
                    <th className="px-5 py-2.5 font-medium">Person</th>
                    <th className="px-5 py-2.5 font-medium">Role</th>
                    <th className="px-5 py-2.5 font-medium">Status</th>
                    <th className="px-5 py-2.5 font-medium">Last sign-in</th>
                    <th className="px-5 py-2.5" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {members.data?.items.map((member) => (
                    <tr key={member.id}>
                      <td className="px-5 py-3">
                        <p className="font-medium">{member.full_name}</p>
                        <p className="text-xs text-ink-faint">{member.email}</p>
                      </td>
                      <td className="px-5 py-3">
                        {canWrite ? (
                          <select
                            aria-label={`Role for ${member.email}`}
                            value={member.role.id}
                            disabled={updateMember.isPending}
                            onChange={(event) =>
                              updateMember.mutate({
                                membershipId: member.id,
                                role_id: event.target.value,
                              })
                            }
                            className="h-8 rounded-lg border border-line bg-abyss-900 px-2 text-xs text-ink"
                          >
                            {roleList.map((role) => (
                              <option key={role.id} value={role.id}>
                                {role.name}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <Badge tone="neutral">{member.role.name}</Badge>
                        )}
                      </td>
                      <td className="px-5 py-3">
                        <Badge tone={member.is_active ? "ok" : "warn"}>
                          {member.is_active ? "active" : "deactivated"}
                        </Badge>
                      </td>
                      <td className="px-5 py-3 text-xs text-ink-muted">
                        {member.last_login_at
                          ? new Date(member.last_login_at).toLocaleString()
                          : "never"}
                      </td>
                      <td className="px-5 py-3 text-right">
                        {canWrite && member.user_id !== user?.id && (
                          <div className="flex justify-end gap-1">
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={`${member.is_active ? "Deactivate" : "Reactivate"} ${member.email}`}
                              onClick={() =>
                                updateMember.mutate({
                                  membershipId: member.id,
                                  is_active: !member.is_active,
                                })
                              }
                            >
                              <ShieldOff />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={`Remove ${member.email}`}
                              onClick={() => removeMember.mutate(member.id)}
                            >
                              <UserMinus />
                            </Button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {canWrite && (
        <Card>
          <CardHeader>
            <CardTitle>Add a member</CardTitle>
            <CardDescription>
              There is no mailer yet, so you set the first password and pass it on. Email invitations
              arrive with the notifications milestone.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={onAdd} className="grid gap-3 sm:grid-cols-2">
              {(
                [
                  { name: "full_name", label: "Full name", type: "text" },
                  { name: "email", label: "Email", type: "email" },
                  { name: "password", label: "Initial password", type: "password" },
                ] as const
              ).map((field) => (
                <div key={field.name} className="space-y-1.5">
                  <label htmlFor={field.name} className="text-xs font-medium text-ink-muted">
                    {field.label}
                  </label>
                  <input
                    id={field.name}
                    type={field.type}
                    required
                    minLength={field.name === "password" ? 12 : 2}
                    value={form[field.name]}
                    onChange={(event) =>
                      setForm((current) => ({ ...current, [field.name]: event.target.value }))
                    }
                    className="h-9 w-full rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink focus:border-cyan-accent/60 focus:outline-none"
                  />
                </div>
              ))}
              <div className="space-y-1.5">
                <label htmlFor="role" className="text-xs font-medium text-ink-muted">
                  Role
                </label>
                <select
                  id="role"
                  value={form.role_id || defaultRole}
                  onChange={(event) => setForm((current) => ({ ...current, role_id: event.target.value }))}
                  className="h-9 w-full rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink"
                >
                  {roleList.map((role) => (
                    <option key={role.id} value={role.id}>
                      {role.name}
                    </option>
                  ))}
                </select>
              </div>

              {error && (
                <p role="alert" className="sm:col-span-2 rounded-lg border border-signal-risk/40 bg-signal-risk/10 px-3 py-2 text-xs text-signal-risk">
                  {error}
                </p>
              )}

              <div className="sm:col-span-2">
                <Button type="submit" disabled={createMember.isPending}>
                  <Plus />
                  {createMember.isPending ? "Adding…" : "Add member"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
