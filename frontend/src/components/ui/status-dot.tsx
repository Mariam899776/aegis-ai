import { cn } from "@/lib/utils";
import type { HealthStatus } from "@/lib/types";

const tone: Record<HealthStatus, string> = {
  ok: "bg-signal-ok shadow-[0_0_0_3px_color-mix(in_oklab,var(--color-signal-ok)_18%,transparent)]",
  degraded:
    "bg-signal-warn shadow-[0_0_0_3px_color-mix(in_oklab,var(--color-signal-warn)_18%,transparent)]",
  unavailable:
    "bg-signal-risk shadow-[0_0_0_3px_color-mix(in_oklab,var(--color-signal-risk)_18%,transparent)]",
  disabled: "bg-ink-faint",
};

export function StatusDot({ status, className }: { status: HealthStatus; className?: string }) {
  return <span className={cn("inline-block size-2 rounded-full", tone[status], className)} />;
}
