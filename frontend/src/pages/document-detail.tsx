import { useParams, Link } from "react-router-dom";

import { DocumentStatusBadge, formatBytes } from "@/components/document-status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useDocument, useDocumentPages } from "@/hooks/use-documents";

export function DocumentDetailPage() {
  const { documentId } = useParams<{ documentId: string }>();
  const document = useDocument(documentId);
  const processed = document.data?.status === "indexed" || document.data?.status === "failed";
  const pages = useDocumentPages(documentId, processed);

  if (document.isLoading) {
    return <Skeleton className="h-64 w-full" />;
  }
  if (document.isError || !document.data) {
    return (
      <Card>
        <CardContent className="py-8 text-sm text-ink-muted">
          {document.error instanceof Error ? document.error.message : "Document not found."}{" "}
          <Link to="/documents" className="text-cyan-accent">
            Back to the library
          </Link>
        </CardContent>
      </Card>
    );
  }

  const detail = document.data;
  const pageMode = detail.extra?.page_mode as string | undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{detail.title ?? detail.filename}</h1>
          <p className="mt-1 text-sm text-ink-muted">{detail.filename}</p>
        </div>
        <div className="flex items-center gap-2">
          <DocumentStatusBadge status={detail.status} />
          <Badge tone="neutral">{formatBytes(detail.byte_size)}</Badge>
          {pageMode && (
            <Badge tone={pageMode === "exact" ? "ok" : "warn"}>
              {pageMode === "exact" ? "exact pages" : `${pageMode} pagination`}
            </Badge>
          )}
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle>Extraction</CardTitle>
            <CardDescription>
              {pageMode === "exact"
                ? "Page numbers come from the PDF itself."
                : "Page numbers are derived from the document's structure, not from a fixed layout."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <Row label="Type" value={detail.document_type.replace(/_/g, " ")} />
            <Row label="Pages" value={String(detail.page_count ?? "—")} />
            <Row label="Version" value={String(detail.version)} />
            <Row label="SHA-256" value={`${detail.sha256.slice(0, 16)}…`} mono />
            <Row
              label="Chunks"
              value={String(detail.job?.metrics?.chunks ?? "—")}
            />
            <Row
              label="OCR pages"
              value={String(detail.job?.metrics?.ocr_pages ?? 0)}
            />
            <Row
              label="Duration"
              value={
                typeof detail.job?.metrics?.duration_ms === "number"
                  ? `${detail.job.metrics.duration_ms} ms`
                  : "—"
              }
              plain
            />
            {detail.job?.error_detail && (
              <div className="mt-2 rounded-lg border border-signal-risk/30 bg-signal-risk/5 p-2">
                <p className="font-medium text-signal-risk">{detail.job.error_code}</p>
                <p className="mt-0.5 text-ink-muted">{detail.job.error_detail}</p>
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center gap-2">
              <CardTitle>Extracted text</CardTitle>
              <span className="text-xs text-ink-faint">
                {pages.data ? `${pages.data.length} page(s)` : ""}
              </span>
              <Button asChild variant="ghost" size="sm" className="ml-auto">
                <Link to="/processing">Processing monitor</Link>
              </Button>
            </div>
            <CardDescription>
              What a citation will quote, with the page it came from.
            </CardDescription>
          </CardHeader>
          <CardContent className="max-h-[32rem] space-y-3 overflow-y-auto">
            {pages.isLoading ? (
              <Skeleton className="h-40 w-full" />
            ) : pages.data?.length === 0 ? (
              <p className="text-sm text-ink-muted">No text extracted yet.</p>
            ) : (
              pages.data?.map((page) => (
                <div key={page.page_number} className="rounded-lg border border-line bg-abyss-900/50">
                  <div className="flex items-center gap-2 border-b border-line px-3 py-1.5">
                    <span className="text-[11px] font-medium text-ink-muted">
                      {page.label ?? `Page ${page.page_number}`}
                    </span>
                    {page.ocr_applied && <Badge tone="info">OCR</Badge>}
                    {page.is_scanned && !page.ocr_applied && <Badge tone="warn">scan</Badge>}
                    <span className="ml-auto text-[10px] text-ink-faint">
                      {page.char_count} chars
                    </span>
                  </div>
                  <pre className="whitespace-pre-wrap px-3 py-2 font-sans text-[12px] leading-relaxed text-ink">
                    {page.text || "—"}
                  </pre>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Row({
  label,
  value,
  mono,
  plain,
}: {
  label: string;
  value: string;
  mono?: boolean;
  /** Values that must not be title-cased, such as units. */
  plain?: boolean;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-line/60 pb-1.5">
      <span className="text-[10px] uppercase tracking-[0.12em] text-ink-faint">{label}</span>
      <span className={`text-right ${mono ? "font-mono text-[11px]" : ""} ${plain ? "" : "capitalize"}`}>
        {value}
      </span>
    </div>
  );
}
