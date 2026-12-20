import { useQuery } from "@tanstack/react-query";

import { apiGet, API_BASE } from "@/lib/api";
import type { ReadinessResponse, SystemInfo } from "@/lib/types";

export function useSystemInfo() {
  return useQuery({
    queryKey: ["system", "info"],
    queryFn: ({ signal }) => apiGet<SystemInfo>("/system/info", signal),
    staleTime: 60_000,
    retry: 1,
  });
}

export function useReadiness() {
  return useQuery({
    queryKey: ["system", "readiness"],
    queryFn: async ({ signal }) => {
      // 503 is a valid readiness answer, not a transport failure: read the body
      // so the page can show which dependency is down and why. Only a network
      // failure or an unexpected status falls back to a single api check.
      const response = await fetch(`${API_BASE}/health/ready`, {
        headers: { Accept: "application/json" },
        signal,
      });
      if (response.status === 200 || response.status === 503) {
        return (await response.json()) as ReadinessResponse;
      }
      return {
        status: "unavailable" as const,
        checks: {
          api: {
            status: "unavailable" as const,
            detail: `Readiness probe returned HTTP ${response.status}.`,
          },
        },
      };
    },
    staleTime: 15_000,
    refetchInterval: 30_000,
  });
}
