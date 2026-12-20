import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet, apiPost } from "@/lib/api";

interface Evidence {
  document_id: string | null;
  document_title: string;
  page: number | null;
  quote: string;
}

interface Risk {
  id: string;
  category: string;
  /** "risk" is something that could hurt; "coverage" is a warning about a blind spot. */
  nature: string;
  code: string;
  subject: string | null;
  title: string;
  severity: number;
  likelihood: number;
  score: number;
  band: string;
  rationale: string;
  evidence: Evidence[];
  status: string;
  reviewed_at: string | null;
  review_note: string | null;
}

interface BuildResult {
  items: number;
  risks: number;
  coverage: number;
  created: number;
  updated: number;
  bands: Record<string, number>;
  documents: number;
  documents_without_facts: number;
  skipped: { code: string; reason: string }[];
}

const BAND_TONE: Record<string, "risk" | "warn" | "info" | "neutral"> = {
  critical: "risk",
  high: "risk",
  medium: "warn",
  low: "info",
};

/**
 * The risk register.
 *
 * Two things this page does that a dashboard usually does not: it shows the rules that
 * found nothing, and every score opens onto the sentences behind it. A register that
 * shows only its findings reads as "nothing else to see", which is the failure this
 * page is built to avoid.
 */
export function RisksPage() {
  const [risks, setRisks] = useState<Risk[]>([]);
  const [built, setBuilt] = useState<BuildResult | null>(null);
  const [selected, setSelected] = useState<Risk | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setRisks(await apiGet<Risk[]>("/risks"));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The register could not be read.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function build() {
    setBusy(true);
    setError(null);
    try {
      const result = await apiPost<BuildResult>("/risks/register", {});
      setBuilt(result);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The register could not be built.");
    } finally {
      setBusy(false);
    }
  }

  async function review(risk: Risk, action: string) {
    setBusy(true);
    setError(null);
    try {
      const updated = await apiPost<Risk>(`/risks/${risk.id}/review`, { action });
      setSelected(updated);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The review could not be recorded.");
    } finally {
      setBusy(false);
    }
  }

  // Coverage warnings are not risks: they are counted apart so a library the register
  // could not read does not look like a library with contract problems.
  const riskItems = risks.filter((risk) => risk.nature !== "coverage");
  const coverageItems = risks.filter((risk) => risk.nature === "coverage");

  const counts = riskItems.reduce<Record<string, number>>((acc, risk) => {
    acc[risk.band] = (acc[risk.band] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Risk register</h1>
          <p className="mt-1 text-sm text-ink-muted">
            Seven categories, one formula: score = severity × likelihood, both 1-4. Every entry
            names the sentence it came from, and a rule that found nothing says so rather than
            scoring zero. A document the register could not read is reported as a coverage
            warning, apart from the risks.
          </p>
        </div>
        <Button onClick={() => void build()} disabled={busy}>
          <RefreshCw className="mr-1 size-4" />
          Recompute
        </Button>
      </div>

      {error ? <p className="text-sm text-signal-risk">{error}</p> : null}

      <div className="grid gap-4 sm:grid-cols-4">
        {(["critical", "high", "medium", "low"] as const).map((band) => (
          <Card key={band}>
            <CardContent className="py-4">
              <div className="flex items-center justify-between">
                <Badge tone={BAND_TONE[band]}>{band}</Badge>
                <span className="text-2xl font-semibold">{counts[band] ?? 0}</span>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {built ? (
        <Card>
          <CardHeader>
            <CardTitle>Last rebuild</CardTitle>
            <CardDescription>
              {built.documents} documents · {built.risks} risks · {built.coverage} coverage
              warnings · {built.created} new · {built.updated} updated ·{" "}
              {built.documents_without_facts} produced no facts
            </CardDescription>
          </CardHeader>
          <CardContent>
            {built.skipped.length > 0 ? (
              <>
                <p className="text-xs uppercase tracking-wide text-ink-muted">
                  Rules that found nothing, and what could not be decided
                </p>
                <ul className="mt-2 space-y-1 text-xs text-ink-muted">
                  {built.skipped.map((entry) => (
                    <li key={entry.code}>
                      <span className="text-ink">{entry.code}</span>: {entry.reason}
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="text-sm text-ink-muted">
                Every rule found something to report, and nothing was left undecided.
              </p>
            )}
          </CardContent>
        </Card>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[1fr_26rem]">
        <Card>
          <CardHeader>
            <CardTitle>Risks</CardTitle>
            <CardDescription>{riskItems.length} in the register</CardDescription>
          </CardHeader>
          <CardContent>
            {riskItems.length === 0 ? (
              <p className="text-sm text-ink-muted">
                Nothing in the register yet. Upload documents, then recompute.
              </p>
            ) : (
              <ul className="space-y-2">
                {riskItems.map((risk) => (
                  <li key={risk.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(risk)}
                      className={`w-full rounded-md border px-3 py-2 text-left text-sm hover:border-cyan-accent/40 ${
                        selected?.id === risk.id ? "border-cyan-accent/60" : "border-line"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-3">
                        <span className="flex items-center gap-2">
                          <Badge tone={BAND_TONE[risk.band] ?? "neutral"}>{risk.band}</Badge>
                          <span className="text-xs text-ink-muted">{risk.category}</span>
                        </span>
                        <span className="text-xs text-ink-muted">
                          {risk.severity}×{risk.likelihood} = {risk.score}
                        </span>
                      </div>
                      <p className="mt-1 text-ink">{risk.title}</p>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        {selected ? (
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <ShieldAlert className="size-4" />
                {selected.title}
              </CardTitle>
              <CardDescription>
                {selected.band} · {selected.status} · {selected.category}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-ink-muted">{selected.rationale}</p>
              <div>
                <p className="text-xs uppercase tracking-wide text-ink-muted">Evidence</p>
                <ul className="mt-1 space-y-2">
                  {selected.evidence.map((item, index) => (
                    <li key={index} className="rounded border border-line px-2 py-1 text-xs">
                      <p className="text-ink">“{item.quote}”</p>
                      <p className="mt-1 text-ink-muted">
                        {item.document_title}
                        {item.page ? ` · page ${item.page}` : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="flex flex-wrap gap-2">
                {selected.status === "open" ? (
                  <Button variant="ghost" onClick={() => void review(selected, "start_review")}>
                    Start review
                  </Button>
                ) : null}
                <Button variant="ghost" onClick={() => void review(selected, "accept")}>
                  Accept
                </Button>
                <Button variant="ghost" onClick={() => void review(selected, "dismiss")}>
                  Dismiss
                </Button>
                <Button variant="ghost" onClick={() => void review(selected, "mitigate")}>
                  Mitigated
                </Button>
              </div>
              {selected.review_note ? (
                <p className="text-xs text-ink-muted">Note: {selected.review_note}</p>
              ) : null}
            </CardContent>
          </Card>
        ) : null}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Coverage</CardTitle>
          <CardDescription>
            {coverageItems.length} warning(s): documents that produced no facts the rules could
            read. Not contract risks, and not a clean sheet either.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {coverageItems.length === 0 ? (
            <p className="text-sm text-ink-muted">
              Every document produced at least one fact, so no blind spot is reported.
            </p>
          ) : (
            <ul className="space-y-2">
              {coverageItems.map((item) => (
                <li key={item.id} className="rounded-md border border-line px-3 py-2 text-sm">
                  <p className="text-ink">{item.title}</p>
                  <p className="mt-1 text-xs text-ink-muted">{item.rationale}</p>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
