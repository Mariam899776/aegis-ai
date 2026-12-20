import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useCreateRole,
  useDeleteRole,
  usePermissionCatalogue,
  useRoles,
  useUpdateRole,
} from "@/hooks/use-tenancy";
import { useSession } from "@/lib/session";

export function RolesPage() {
  const canWrite = useSession((state) => state.can("roles:write"));
  const roles = useRoles();
  const catalogue = usePermissionCatalogue(canWrite);
  const createRole = useCreateRole();
  const updateRole = useUpdateRole();
  const deleteRole = useDeleteRole();

  const [newRole, setNewRole] = useState({ name: "", description: "", permissions: [] as string[] });
  const [error, setError] = useState<string | null>(null);

  async function onCreate(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await createRole.mutateAsync(newRole);
      setNewRole({ name: "", description: "", permissions: [] });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not create the role.");
    }
  }

  function togglePermission(roleId: string, current: string[], permission: string) {
    const next = current.includes(permission)
      ? current.filter((value) => value !== permission)
      : [...current, permission];
    updateRole.mutate({ roleId, permissions: next });
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Role management</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Roles belong to this organization. A permission change applies to every member holding the
          role on their next request.
        </p>
      </div>

      {roles.isLoading ? (
        <div className="grid gap-4 md:grid-cols-2">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-40 w-full" />
          ))}
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {roles.data?.map((role) => (
            <Card key={role.id}>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <CardTitle className="capitalize">{role.name}</CardTitle>
                  {role.is_system && <Badge tone="info">system</Badge>}
                  {canWrite && !role.is_system && (
                    <Button
                      variant="ghost"
                      size="icon"
                      className="ml-auto"
                      aria-label={`Delete role ${role.name}`}
                      onClick={() => deleteRole.mutate(role.id)}
                    >
                      <Trash2 />
                    </Button>
                  )}
                </div>
                <CardDescription>{role.description ?? "No description."}</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="flex flex-wrap gap-1.5">
                  {role.permissions.map((permission) => (
                    <Badge key={permission} tone={permission === "*" ? "accent" : "neutral"}>
                      {permission}
                    </Badge>
                  ))}
                </div>

                {canWrite && role.name !== "owner" && (
                  <details className="mt-3">
                    <summary className="cursor-pointer text-xs text-cyan-accent">
                      Edit permissions
                    </summary>
                    <div className="mt-2 grid max-h-56 grid-cols-1 gap-1 overflow-y-auto rounded-lg border border-line bg-abyss-900/60 p-2 sm:grid-cols-2">
                      {catalogue.data?.permissions.map((permission) => (
                        <label
                          key={permission}
                          className="flex items-center gap-2 rounded px-1.5 py-1 text-[11px] text-ink-muted hover:bg-abyss-800"
                        >
                          <input
                            type="checkbox"
                            checked={role.permissions.includes(permission)}
                            onChange={() => togglePermission(role.id, role.permissions, permission)}
                            className="size-3 accent-cyan-accent"
                          />
                          {permission}
                        </label>
                      ))}
                    </div>
                  </details>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {canWrite && (
        <Card>
          <CardHeader>
            <CardTitle>Create a role</CardTitle>
            <CardDescription>Permissions can be changed afterwards.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={onCreate} className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label htmlFor="role-name" className="text-xs font-medium text-ink-muted">
                    Name
                  </label>
                  <input
                    id="role-name"
                    required
                    minLength={2}
                    value={newRole.name}
                    onChange={(event) => setNewRole((current) => ({ ...current, name: event.target.value }))}
                    className="h-9 w-full rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink focus:border-cyan-accent/60 focus:outline-none"
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="role-description" className="text-xs font-medium text-ink-muted">
                    Description
                  </label>
                  <input
                    id="role-description"
                    value={newRole.description}
                    onChange={(event) =>
                      setNewRole((current) => ({ ...current, description: event.target.value }))
                    }
                    className="h-9 w-full rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink focus:border-cyan-accent/60 focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid gap-1 rounded-lg border border-line bg-abyss-900/60 p-2 sm:grid-cols-3">
                {catalogue.data?.permissions.map((permission) => (
                  <label
                    key={permission}
                    className="flex items-center gap-2 rounded px-1.5 py-1 text-[11px] text-ink-muted hover:bg-abyss-800"
                  >
                    <input
                      type="checkbox"
                      checked={newRole.permissions.includes(permission)}
                      onChange={() =>
                        setNewRole((current) => ({
                          ...current,
                          permissions: current.permissions.includes(permission)
                            ? current.permissions.filter((value) => value !== permission)
                            : [...current.permissions, permission],
                        }))
                      }
                      className="size-3 accent-cyan-accent"
                    />
                    {permission}
                  </label>
                ))}
              </div>

              {error && (
                <p role="alert" className="rounded-lg border border-signal-risk/40 bg-signal-risk/10 px-3 py-2 text-xs text-signal-risk">
                  {error}
                </p>
              )}

              <Button type="submit" disabled={createRole.isPending}>
                <Plus />
                {createRole.isPending ? "Creating…" : "Create role"}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
