import { motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, RefreshCw, Server, ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/ui/status-dot";
import { useReadiness, useSystemInfo } from "@/hooks/use-system";
import type { HealthStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

function statusLabel(status: HealthStatus): string {
  return status === "ok" ? "Operational" : status.charAt(0).toUpperCase() + status.slice(1);
}

function StatCard({
  label,
  value,
  hint,
  tone = "neutral",
}: {
  label: string;
  value: string;
  hint: string;
  tone?: "neutral" | "ok" | "warn";
}) {
  return (
    <Card className="p-5">
      <p className="text-[11px] uppercase tracking-[0.14em] text-ink-faint">{label}</p>
      <p
        className={cn(
          "mt-2 text-2xl font-semibold tracking-tight",
          tone === "ok" && "text-signal-ok",
          tone === "warn" && "text-signal-warn",
        )}
      >
        {value}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-ink-muted">{hint}</p>
    </Card>
  );
}

export function DashboardPage() {
  const info = useSystemInfo();
  const readiness = useReadiness();

  const checks = readiness.data ? Object.entries(readiness.data.checks) : [];
  const operational = checks.filter(([, check]) => check.status === "ok").length;
  const required = checks.filter(([, check]) => check.status !== "disabled").length;

  return (
    <div className="space-y-6">
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        className="flex flex-wrap items-end justify-between gap-3"
      >
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Platform status</h1>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-ink-muted">
            Everything on this page is read live from the API. Nothing is sampled or hardcoded.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => {
            void info.refetch();
            void readiness.refetch();
          }}
          disabled={info.isFetching || readiness.isFetching}
        >
          <RefreshCw className={cn((info.isFetching || readiness.isFetching) && "animate-spin")} />
          Refresh
        </Button>
      </motion.div>

      {info.isError && (
        <Card className="border-signal-risk/40 bg-signal-risk/5 p-4">
          <div className="flex items-start gap-2 text-sm">
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-signal-risk" aria-hidden="true" />
            <div>
              <p className="font-medium text-signal-risk">The API did not answer.</p>
              <p className="mt-1 text-xs leading-relaxed text-ink-muted">
                {info.error instanceof Error ? info.error.message : "Unknown error."} Start the
                backend with <code>make dev-api</code> or <code>docker compose up</code>, then
                refresh.
              </p>
            </div>
          </div>
        </Card>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {info.isLoading ? (
          Array.from({ length: 4 }).map((_, index) => (
            <Card key={index} className="space-y-3 p-5">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="h-7 w-20" />
              <Skeleton className="h-3 w-32" />
            </Card>
          ))
        ) : (
          <>
            <StatCard
              label="Deployment"
              value={info.data?.deployment_mode ?? "unknown"}
              hint={
                info.data?.deployment_mode === "demo"
                  ? "PostgreSQL + pgvector only; graph and reranking degrade."
                  : "Full stack: PostgreSQL, Qdrant, Neo4j, Redis, workers."
              }
              tone={info.data?.deployment_mode === "demo" ? "warn" : "neutral"}
            />
            <StatCard
              label="API version"
              value={info.data?.version ?? "—"}
              hint={`Environment: ${info.data?.environment ?? "unknown"}`}
            />
            <StatCard
              label="Dependencies"
              value={readiness.isLoading ? "…" : `${operational}/${required}`}
              hint="Required services reporting healthy right now."
              tone={
                readiness.data?.status === "ok"
                  ? "ok"
                  : readiness.data
                    ? "warn"
                    : "neutral"
              }
            />
            <StatCard
              label="Readiness"
              value={readiness.data?.status ?? "…"}
              hint="Probed every 30 seconds by the dashboard."
              tone={readiness.data?.status === "ok" ? "ok" : "warn"}
            />
          </>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Server className="size-4 text-cyan-accent" aria-hidden="true" />
              <CardTitle>Dependency health</CardTitle>
            </div>
            <CardDescription>
              Each dependency is probed independently. A backend this deployment does not use is
              reported as disabled, never as healthy.
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            {readiness.isLoading ? (
              <div className="space-y-2 p-5">
                {Array.from({ length: 4 }).map((_, index) => (
                  <Skeleton key={index} className="h-9 w-full" />
                ))}
              </div>
            ) : (
              <ul className="divide-y divide-line">
                {checks.map(([name, check]) => (
                  <li key={name} className="flex items-start gap-3 px-5 py-3">
                    <StatusDot status={check.status} className="mt-1.5" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <p className="text-sm font-medium capitalize">{name.replace(/_/g, " ")}</p>
                        <Badge
                          tone={
                            check.status === "ok"
                              ? "ok"
                              : check.status === "disabled"
                                ? "neutral"
                                : "warn"
                          }
                        >
                          {statusLabel(check.status)}
                        </Badge>
                      </div>
                      {check.detail && (
                        <p className="mt-0.5 text-xs leading-relaxed text-ink-faint">
                          {check.detail}
                        </p>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <ShieldCheck className="size-4 text-cyan-accent" aria-hidden="true" />
              <CardTitle>Capabilities in this deployment</CardTitle>
            </div>
            <CardDescription>
              Declared by <code>GET /api/v1/system/info</code>. The interface hides what is off.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {info.isLoading ? (
              <div className="grid grid-cols-2 gap-2">
                {Array.from({ length: 8 }).map((_, index) => (
                  <Skeleton key={index} className="h-8 w-full" />
                ))}
              </div>
            ) : (
              <ul className="grid gap-2 sm:grid-cols-2">
                {Object.entries(info.data?.features ?? {}).map(([feature, enabled]) => (
                  <li
                    key={feature}
                    className="flex items-center gap-2 rounded-lg border border-line bg-abyss-800/50 px-2.5 py-2"
                  >
                    {enabled ? (
                      <CheckCircle2 className="size-3.5 shrink-0 text-signal-ok" aria-hidden="true" />
                    ) : (
                      <AlertTriangle
                        className="size-3.5 shrink-0 text-ink-faint"
                        aria-hidden="true"
                      />
                    )}
                    <span
                      className={cn(
                        "truncate text-xs",
                        enabled ? "text-ink" : "text-ink-faint line-through",
                      )}
                    >
                      {feature.replace(/_/g, " ")}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-line pt-4 text-xs">
              {Object.entries(info.data?.backends ?? {}).map(([key, value]) => (
                <div key={key}>
                  <dt className="text-[10px] uppercase tracking-[0.12em] text-ink-faint">{key}</dt>
                  <dd className="mt-0.5 font-mono text-[11px] text-ink">{value}</dd>
                </div>
              ))}
              {Object.entries(info.data?.models ?? {}).map(([key, value]) => (
                <div key={key}>
                  <dt className="text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                    {key} model
                  </dt>
                  <dd className="mt-0.5 truncate font-mono text-[11px] text-ink">{value}</dd>
                </div>
              ))}
            </dl>
          </CardContent>
        </Card>
      </div>

      <Card className="border-line/70 bg-abyss-900/50">
        <CardContent className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-ink-muted">
          <span className="font-medium text-ink">Milestone 1 · architecture and project foundation</span>
          <span>Configuration, structured logs, error contract, health probes, migrations, containers, CI.</span>
          <span className="text-ink-faint">
            Next: Milestone 2, authentication and database infrastructure.
          </span>
        </CardContent>
      </Card>
    </div>
  );
}
