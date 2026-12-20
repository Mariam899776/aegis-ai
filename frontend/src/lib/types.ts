/** Shapes returned by /api/v1. Kept in one place so pages import, not redeclare. */

export type HealthStatus = "ok" | "degraded" | "unavailable" | "disabled";

export interface HealthCheck {
  status: HealthStatus;
  detail?: string | null;
}

export interface ReadinessResponse {
  status: "ok" | "unavailable";
  checks: Record<string, HealthCheck>;
  request_id?: string | null;
}

export interface SystemInfo {
  name: string;
  version: string;
  environment: string;
  deployment_mode: "full" | "demo";
  features: Record<string, boolean>;
  backends: Record<string, string>;
  models: Record<string, string>;
  api_prefix: string;
  docs_url?: string | null;
}
