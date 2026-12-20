import { Link } from "react-router-dom";
import { RotateCw } from "lucide-react";

import { DocumentStatusBadge } from "@/components/document-status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useJobs, useRetryJob } from "@/hooks/use-documents";

const STAGES = ["queued", "validating", "parsing", "ocr", "chunking", "indexing", "done"];

function StageTrail({ stage, status }: { stage: string; status: string }) {
  const index = STAGES.indexOf(stage);
  return (
    <div className="flex items-center gap-1" aria-label={`Stage ${stage}`}>
      {STAGES.slice(0, -1).map((value, position) => (
        <span
          key={value}
          title={value}
          className={`h-1.5 w-6 rounded-full ${
            status === "failed" && position === index
              ? "bg-signal-risk"
              : position <= index
                ? "bg-cyan-accent/70"
                : "bg-abyss-700"
          }`}
        />
      ))}
      <span className="ml-1.5 text-[11px] capitalize text-ink-muted">{stage}</span>
    </div>
  );
}

export function ProcessingPage() {
  const jobs = useJobs();
  const retry = useRetryJob();

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Processing monitor</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Every upload becomes a job. The stage, the attempt and any error are recorded, so a
          failure is visible here rather than leaving a document stuck in "processing".
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Jobs</CardTitle>
          <CardDescription>
            {jobs.data ? `${jobs.data.meta.total} job(s)` : "Loading…"} · refreshes every 3 seconds
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {jobs.isLoading ? (
            <div className="space-y-2 p-5">
              {Array.from({ length: 4 }).map((_, index) => (
                <Skeleton key={index} className="h-12 w-full" />
              ))}
            </div>
          ) : jobs.data?.items.length === 0 ? (
            <p className="px-5 py-8 text-sm text-ink-muted">
              No jobs yet. <Link to="/documents/upload" className="text-cyan-accent">Upload a document</Link>.
            </p>
          ) : (
            <ul className="divide-y divide-line">
              {jobs.data?.items.map((job) => (
                <li key={job.id} className="flex flex-wrap items-center gap-4 px-5 py-3">
                  <div className="min-w-0 flex-1">
                    <Link
                      to={`/documents/${job.document_id}`}
                      className="font-mono text-[11px] text-ink hover:text-cyan-accent"
                    >
                      {job.document_id.slice(0, 8)}…
                    </Link>
                    <div className="mt-1">
                      <StageTrail stage={job.stage} status={job.status} />
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <DocumentStatusBadge status={job.status} />
                    <Badge tone="neutral">attempt {job.attempt}</Badge>
                    {typeof job.metrics?.pages === "number" && (
                      <Badge tone="neutral">
                        {job.metrics.pages} page{job.metrics.pages === 1 ? "" : "s"}
                      </Badge>
                    )}
                    {typeof job.metrics?.chunks === "number" && (
                      <Badge tone="neutral">
                        {job.metrics.chunks} chunk{job.metrics.chunks === 1 ? "" : "s"}
                      </Badge>
                    )}
                    {typeof job.metrics?.vectors === "number" && (
                      <Badge tone="accent">
                        {job.metrics.vectors} vector{job.metrics.vectors === 1 ? "" : "s"}
                      </Badge>
                    )}
                    {typeof job.metrics?.embedding_ms === "number" && job.metrics.embedding_ms > 0 && (
                      <Badge tone="neutral">{job.metrics.embedding_ms} ms embed</Badge>
                    )}
                  </div>

                  {job.status === "failed" && (
                    <div className="flex w-full items-start gap-3 rounded-lg border border-signal-risk/30 bg-signal-risk/5 px-3 py-2">
                      <div className="min-w-0 flex-1">
                        <p className="text-xs font-medium text-signal-risk">{job.error_code}</p>
                        <p className="mt-0.5 text-xs text-ink-muted">{job.error_detail}</p>
                      </div>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => retry.mutate(job.id)}
                        disabled={retry.isPending}
                      >
                        <RotateCw />
                        Retry
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
