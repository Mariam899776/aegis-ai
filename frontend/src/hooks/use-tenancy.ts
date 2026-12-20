import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/api";
import type { AuditEntry, Member, Organization, Page, Role } from "@/lib/types";

export function useMembers() {
  return useQuery({
    queryKey: ["members"],
    queryFn: ({ signal }) => apiGet<Page<Member>>("/users?limit=100", signal),
  });
}

export function useRoles() {
  return useQuery({
    queryKey: ["roles"],
    queryFn: ({ signal }) => apiGet<Role[]>("/roles", signal),
  });
}

export function usePermissionCatalogue(enabled: boolean) {
  return useQuery({
    queryKey: ["permissions"],
    queryFn: ({ signal }) => apiGet<{ permissions: string[] }>("/roles/permissions", signal),
    enabled,
  });
}

export function useOrganization() {
  return useQuery({
    queryKey: ["organization"],
    queryFn: ({ signal }) => apiGet<Organization>("/organizations/current", signal),
  });
}

export function useAuditLogs(action?: string) {
  const query = action ? `?limit=50&action=${encodeURIComponent(action)}` : "?limit=50";
  return useQuery({
    queryKey: ["audit", action ?? "all"],
    queryFn: ({ signal }) => apiGet<Page<AuditEntry>>(`/audit/logs${query}`, signal),
  });
}

export function useCreateMember() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { email: string; full_name: string; password: string; role_id: string }) =>
      apiPost<Member>("/users", payload),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["members"] }),
  });
}

export function useUpdateMember() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      membershipId,
      ...payload
    }: {
      membershipId: string;
      role_id?: string;
      is_active?: boolean;
      full_name?: string;
    }) => apiPatch<Member>(`/users/${membershipId}`, payload),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["members"] }),
  });
}

export function useRemoveMember() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (membershipId: string) => apiDelete<void>(`/users/${membershipId}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["members"] }),
  });
}

export function useCreateRole() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { name: string; description?: string; permissions: string[] }) =>
      apiPost<Role>("/roles", payload),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["roles"] }),
  });
}

export function useUpdateRole() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      roleId,
      ...payload
    }: {
      roleId: string;
      name?: string;
      description?: string;
      permissions?: string[];
    }) => apiPatch<Role>(`/roles/${roleId}`, payload),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["roles"] }),
  });
}

export function useDeleteRole() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (roleId: string) => apiDelete<void>(`/roles/${roleId}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["roles"] }),
  });
}

export function useUpdateOrganization() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { name?: string }) => apiPatch<Organization>("/organizations/current", payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["organization"] });
      queryClient.invalidateQueries({ queryKey: ["system", "info"] });
    },
  });
}
