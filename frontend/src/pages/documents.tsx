import { Link } from "react-router-dom";
import { FileUp, Trash2 } from "lucide-react";
import { useState } from "react";

import { DocumentStatusBadge, formatBytes } from "@/components/document-status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useDeleteDocument, useDocuments } from "@/hooks/use-documents";
import { useSession } from "@/lib/session";

const STATUSES = ["", "indexed", "failed", "queued", "parsing"];

export function DocumentsPage() {
  const canManage = useSession((state) => state.can("documents:manage"));
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const documents = useDocuments({ status: status || undefined, q: query || undefined });
  const remove = useDeleteDocument();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Document management</h1>
          <p className="mt-1 text-sm text-ink-muted">
            Everything the organization has ingested. Status is live: the list refreshes while a
            document is processing.
          </p>
        </div>
        <Button asChild>
          <Link to="/documents/upload">
            <FileUp />
            Upload
          </Link>
        </Button>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle>Library</CardTitle>
            <span className="text-xs text-ink-faint">
              {documents.data ? `${documents.data.meta.total} document(s)` : "Loading…"}
            </span>
            <div className="ml-auto flex gap-2">
              <input
                aria-label="Search documents"
                placeholder="Search filename…"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                className="h-8 w-44 rounded-lg border border-line bg-abyss-900 px-2.5 text-xs text-ink placeholder:text-ink-faint focus:border-cyan-accent/60 focus:outline-none"
              />
              <select
                aria-label="Filter by status"
                value={status}
                onChange={(event) => setStatus(event.target.value)}
                className="h-8 rounded-lg border border-line bg-abyss-900 px-2 text-xs text-ink"
              >
                {STATUSES.map((value) => (
                  <option key={value || "all"} value={value}>
                    {value || "all statuses"}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <CardDescription>
            Duplicate uploads are rejected by SHA-256, so the same file cannot enter the library
            twice.
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {documents.isLoading ? (
            <div className="space-y-2 p-5">
              {Array.from({ length: 4 }).map((_, index) => (
                <Skeleton key={index} className="h-10 w-full" />
              ))}
            </div>
          ) : documents.isError ? (
            <p className="px-5 py-6 text-sm text-signal-risk">
              {documents.error instanceof Error ? documents.error.message : "Could not load documents."}
            </p>
          ) : documents.data?.items.length === 0 ? (
            <div className="px-5 py-10 text-center">
              <p className="text-sm text-ink-muted">No documents yet.</p>
              <Button asChild variant="secondary" className="mt-3">
                <Link to="/documents/upload">Upload the first one</Link>
              </Button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-line text-[11px] uppercase tracking-[0.12em] text-ink-faint">
                    <th className="px-5 py-2.5 font-medium">Document</th>
                    <th className="px-5 py-2.5 font-medium">Type</th>
                    <th className="px-5 py-2.5 font-medium">Status</th>
                    <th className="px-5 py-2.5 font-medium">Pages</th>
                    <th className="px-5 py-2.5 font-medium">Size</th>
                    <th className="px-5 py-2.5" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {documents.data?.items.map((document) => (
                    <tr key={document.id} className="hover:bg-abyss-800/40">
                      <td className="px-5 py-3">
                        <Link to={`/documents/${document.id}`} className="font-medium hover:text-cyan-accent">
                          {document.title ?? document.filename}
                        </Link>
                        <p className="text-xs text-ink-faint">{document.filename}</p>
                      </td>
                      <td className="px-5 py-3 text-xs capitalize text-ink-muted">
                        {document.document_type.replace(/_/g, " ")}
                      </td>
                      <td className="px-5 py-3">
                        <DocumentStatusBadge status={document.status} />
                      </td>
                      <td className="px-5 py-3 text-xs text-ink-muted">{document.page_count ?? "—"}</td>
                      <td className="px-5 py-3 text-xs text-ink-muted">
                        {formatBytes(document.byte_size)}
                      </td>
                      <td className="px-5 py-3 text-right">
                        {canManage && (
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={`Delete ${document.filename}`}
                            onClick={() => remove.mutate(document.id)}
                          >
                            <Trash2 />
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
