import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Truck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet } from "@/lib/api";

interface Evidence {
  document_id: string | null;
  document_title: string;
  page: number | null;
  quote: string;
}

interface SupplierRow {
  name: string;
  documents: number;
  contracts: number;
  incidents: number;
  risks: number;
  highest_score: number;
}

interface Corpus {
  documents: number;
  suppliers: number;
  documents_without_supplier: number;
}

interface SupplierDocument {
  document_id: string;
  title: string;
  document_type: string;
  pages: number;
  ocr_pages: number;
}

interface Contract {
  document_id: string;
  document_title: string;
  subject: string | null;
  value: string | null;
  quote: string;
  page: number | null;
}

interface SupplierRisk {
  key: string;
  code: string;
  nature: string;
  category: string;
  title: string;
  band: string;
  score: number;
  evidence: Evidence[];
}

interface TimelineEntry {
  date: string;
  attribute: string;
  value: string;
  document_title: string;
  page: number | null;
}

interface SupplierProfile {
  name: string;
  documents: SupplierDocument[];
  contracts: Contract[];
  incidents: SupplierDocument[];
  risks: SupplierRisk[];
  timeline: TimelineEntry[];
}

const BAND_TONE: Record<string, "risk" | "warn" | "info" | "neutral"> = {
  critical: "risk",
  high: "risk",
  medium: "warn",
  low: "info",
};

/**
 * Supplier intelligence.
 *
 * Everything on this page is derived from the organization's documents on request and every
 * line carries the document and page it came from. Nothing is computed here: the counts, the
 * contracts, the risks and the timeline all come from `/profiles/suppliers`. A number this
 * page invented would be a number nobody could check, which is the one thing a profile page
 * like this must never do.
 *
 * The coverage line is deliberate. A supplier page that lists two suppliers and says nothing
 * else implies the corpus contains only those two, when in fact most documents name nobody.
 */
export function SuppliersPage() {
  const [rows, setRows] = useState<SupplierRow[]>([]);
  const [corpus, setCorpus] = useState<Corpus | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [profile, setProfile] = useState<SupplierProfile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ suppliers: SupplierRow[]; corpus: Corpus }>("/profiles/suppliers");
      setRows(data.suppliers);
      setCorpus(data.corpus);
      const first = data.suppliers[0];
      if (first !== undefined) {
        setSelected((current) => current ?? first.name);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "The supplier list could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (selected === null) {
      setProfile(null);
      return;
    }
    let cancelled = false;
    setProfile(null);
    apiGet<SupplierProfile>(`/profiles/suppliers/${encodeURIComponent(selected)}`)
      .then((data) => {
        if (!cancelled) setProfile(data);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "That profile could not be loaded.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selected]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Supplier intelligence</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
            What the documents say about each supplier: the contracts, the incidents, the risks
            the register found and the dates it read. Every line carries its document and page.
          </p>
        </div>
        <Button variant="outline" onClick={() => void load()} disabled={loading}>
          <RefreshCw className={loading ? "mr-2 h-4 w-4 animate-spin" : "mr-2 h-4 w-4"} />
          Refresh
        </Button>
      </div>

      {error !== null && (
        <Card>
          <CardContent className="pt-6 text-sm text-destructive">{error}</CardContent>
        </Card>
      )}

      {corpus !== null && (
        <p className="text-sm text-muted-foreground">
          {corpus.suppliers} supplier{corpus.suppliers === 1 ? "" : "s"} named across{" "}
          {corpus.documents} documents.{" "}
          {corpus.documents_without_supplier > 0
            ? `${corpus.documents_without_supplier} document${
                corpus.documents_without_supplier === 1 ? "" : "s"
              } name no supplier, so they appear in no profile here.`
            : "Every document names a supplier."}
        </p>
      )}

      {rows.length === 0 && !loading && error === null && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Truck className="h-4 w-4" /> No supplier named yet
            </CardTitle>
            <CardDescription>
              No document in this organization names a supplier, so there is nothing to profile.
              Upload a contract or a letter that names one.
            </CardDescription>
          </CardHeader>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        {rows.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Suppliers</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {rows.map((row) => (
                <button
                  key={row.name}
                  type="button"
                  onClick={() => setSelected(row.name)}
                  className={`w-full rounded-md border px-3 py-2 text-left text-sm transition ${
                    selected === row.name
                      ? "border-primary bg-primary/5"
                      : "border-border hover:bg-muted"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{row.name}</span>
                    <Badge tone={row.highest_score >= 12 ? "risk" : "neutral"}>
                      {row.risks} risk{row.risks === 1 ? "" : "s"}
                    </Badge>
                  </div>
                  <div className="mt-1 text-xs text-muted-foreground">
                    {row.documents} document{row.documents === 1 ? "" : "s"} · {row.contracts}{" "}
                    contract{row.contracts === 1 ? "" : "s"} · {row.incidents} incident
                    {row.incidents === 1 ? "" : "s"}
                  </div>
                </button>
              ))}
            </CardContent>
          </Card>
        )}

        {selected !== null && (
          <div className="space-y-6">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{selected}</CardTitle>
                <CardDescription>
                  {profile === null
                    ? "Loading the profile."
                    : `${profile.documents.length} documents, ${profile.contracts.length} contracts, ${profile.incidents.length} incidents, ${profile.risks.length} risks.`}
                </CardDescription>
              </CardHeader>
              {profile !== null && (
                <CardContent className="space-y-3">
                  {profile.risks.length === 0 ? (
                    <p className="text-sm text-muted-foreground">
                      The register found no risk for this supplier. That means no rule found
                      evidence, not that the supplier is safe.
                    </p>
                  ) : (
                    profile.risks.map((risk) => (
                      <div key={risk.key} className="rounded-md border p-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={BAND_TONE[risk.band] ?? "neutral"}>{risk.band}</Badge>
                          <span className="text-sm font-medium">{risk.title}</span>
                          <span className="ml-auto text-xs text-muted-foreground">
                            score {risk.score} · {risk.category}
                          </span>
                        </div>
                        {risk.evidence.map((quote, index) => (
                          <p
                            key={`${risk.key}-${index}`}
                            className="mt-2 border-l-2 pl-3 text-sm text-muted-foreground"
                          >
                            “{quote.quote}”
                            <span className="mt-1 block text-xs">
                              {quote.document_title}
                              {quote.page !== null ? ` · page ${quote.page}` : ""}
                            </span>
                          </p>
                        ))}
                      </div>
                    ))
                  )}
                </CardContent>
              )}
            </Card>

            {profile !== null && profile.contracts.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Contracts</CardTitle>
                  <CardDescription>Value and reference as the documents state them.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {profile.contracts.map((contract) => (
                    <div key={`${contract.document_id}-${contract.subject ?? ""}`} className="text-sm">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium">{contract.subject ?? contract.document_title}</span>
                        {contract.value !== null && <Badge tone="info">{contract.value}</Badge>}
                      </div>
                      <p className="mt-1 border-l-2 pl-3 text-muted-foreground">“{contract.quote}”</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {contract.document_title}
                        {contract.page !== null ? ` · page ${contract.page}` : ""}
                      </p>
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}

            {profile !== null && profile.documents.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Documents</CardTitle>
                  <CardDescription>
                    Pages, and how many of them were read by OCR rather than from the text layer.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-1 text-sm">
                  {profile.documents.map((document) => (
                    <div key={document.document_id} className="flex items-center justify-between gap-3">
                      <span>{document.title}</span>
                      <span className="text-xs text-muted-foreground">
                        {document.document_type} · {document.pages} page
                        {document.pages === 1 ? "" : "s"}
                        {document.ocr_pages > 0 ? ` · ${document.ocr_pages} by OCR` : ""}
                      </span>
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}

            {profile !== null && profile.timeline.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Timeline</CardTitle>
                  <CardDescription>The dates the extractor read, with their sources.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-1 text-sm">
                  {profile.timeline.map((entry, index) => (
                    <div key={`${entry.date}-${entry.attribute}-${index}`} className="flex flex-wrap items-baseline gap-2">
                      <span className="font-mono text-xs">{entry.date}</span>
                      <span className="text-muted-foreground">{entry.attribute.replace(/_/g, " ")}</span>
                      <span>{entry.value}</span>
                      <span className="ml-auto text-xs text-muted-foreground">
                        {entry.document_title}
                        {entry.page !== null ? ` · page ${entry.page}` : ""}
                      </span>
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
