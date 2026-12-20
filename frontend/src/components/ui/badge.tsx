import { cva, type VariantProps } from "class-variance-authority";
import type { HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-5",
  {
    variants: {
      tone: {
        neutral: "border-line-strong bg-abyss-800 text-ink-muted",
        ok: "border-signal-ok/30 bg-signal-ok/10 text-signal-ok",
        warn: "border-signal-warn/30 bg-signal-warn/10 text-signal-warn",
        risk: "border-signal-risk/30 bg-signal-risk/10 text-signal-risk",
        info: "border-signal-info/30 bg-signal-info/10 text-signal-info",
        accent: "border-cyan-accent/30 bg-cyan-accent/10 text-cyan-accent",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
