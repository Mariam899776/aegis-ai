import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FileUp } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useUploadDocument } from "@/hooks/use-documents";

const DOCUMENT_TYPES = [
  "contract",
  "financial_report",
  "project_doc",
  "supplier_report",
  "incident_report",
  "safety_policy",
  "technical_manual",
  "compliance_doc",
  "procedure",
  "audit_report",
  "other",
];

export function UploadPage() {
  const navigate = useNavigate();
  const upload = useUploadDocument();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [documentType, setDocumentType] = useState("other");
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!file) return;
    setError(null);
    try {
      const result = await upload.mutateAsync({ file, documentType });
      navigate(`/documents/${result.document.id}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Upload failed.");
    }
  }

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Upload a document</h1>
        <p className="mt-1 text-sm text-ink-muted">
          PDF, DOCX, XLSX, CSV or TXT. The file's contents are checked, not just its name: a renamed
          file is refused, and so is anything over the size limit.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>File</CardTitle>
          <CardDescription>
            Scanned PDFs are processed with OCR. Text, page numbers and tables are extracted so a
            citation can point at the page it came from.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-4">
            <div
              role="button"
              tabIndex={0}
              onClick={() => inputRef.current?.click()}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") inputRef.current?.click();
              }}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                const dropped = event.dataTransfer.files?.[0];
                if (dropped) setFile(dropped);
              }}
              className={`grid place-items-center rounded-xl border border-dashed px-6 py-10 text-center transition-colors ${
                dragging ? "border-cyan-accent/70 bg-cyan-accent/5" : "border-line-strong bg-abyss-900/40"
              }`}
            >
              <FileUp className="size-6 text-cyan-accent" aria-hidden="true" />
              <p className="mt-2 text-sm text-ink">
                {file ? file.name : "Drop a file here, or click to choose one"}
              </p>
              <p className="mt-1 text-xs text-ink-faint">
                {file ? `${(file.size / 1024).toFixed(1)} KB` : "Up to 50 MB"}
              </p>
              <input
                ref={inputRef}
                type="file"
                accept=".pdf,.docx,.xlsx,.csv,.txt"
                className="hidden"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="document-type" className="text-xs font-medium text-ink-muted">
                Document type
              </label>
              <select
                id="document-type"
                value={documentType}
                onChange={(event) => setDocumentType(event.target.value)}
                className="h-9 w-full max-w-xs rounded-lg border border-line bg-abyss-900 px-3 text-sm text-ink"
              >
                {DOCUMENT_TYPES.map((value) => (
                  <option key={value} value={value}>
                    {value.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            </div>

            {error && (
              <p role="alert" className="rounded-lg border border-signal-risk/40 bg-signal-risk/10 px-3 py-2 text-xs text-signal-risk">
                {error}
              </p>
            )}

            <div className="flex items-center gap-3">
              <Button type="submit" disabled={!file || upload.isPending}>
                {upload.isPending ? "Uploading…" : "Upload and process"}
              </Button>
              {upload.isPending && <Badge tone="info">processing starts immediately</Badge>}
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
