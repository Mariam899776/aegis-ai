import { motion } from "framer-motion";
import { ArrowRight, Construction } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { AppRoute } from "@/lib/routes";

/**
 * Honest placeholder for a page whose milestone has not been implemented yet.
 * It states the milestone and what the page will do; it never renders sample
 * charts or controls that would imply the feature works.
 */
export function PlannedPage({ route }: { route: AppRoute }) {
  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="max-w-3xl">
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Construction className="size-4 text-cyan-accent" aria-hidden="true" />
            <CardTitle>{route.label}</CardTitle>
            <Badge tone="warn">Not built yet</Badge>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm leading-relaxed text-ink-muted">{route.description}</p>
          <div className="rounded-lg border border-line bg-abyss-800/60 px-3 py-2.5">
            <div className="flex items-center gap-2">
              <span className="text-xs text-ink-faint">Planned for</span>
              <Badge tone="accent" className="whitespace-nowrap">
                Milestone {route.milestone}
              </Badge>
              <ArrowRight className="size-3.5 text-ink-faint" aria-hidden="true" />
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-ink-muted">
              This page ships with the rest of that milestone, tested against the real API. Until
              then it deliberately shows no data.
            </p>
          </div>
          <p className="text-xs leading-relaxed text-ink-faint">
            The API this page will call is specified in <code>docs/API.md</code>. Milestone 1
            delivers the foundation only: configuration, logging, error contract, health checks,
            migrations, containers and CI.
          </p>
        </CardContent>
      </Card>
    </motion.div>
  );
}
