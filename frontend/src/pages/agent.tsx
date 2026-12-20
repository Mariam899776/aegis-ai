import { useCallback, useEffect, useState } from "react";
import { Check, Play, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet, apiPost } from "@/lib/api";

interface Step {
  node: string;
  decision: string;
  duration_ms: number;
  detail: Record<string, unknown>;
}

interface Run {
  id: string;
  question: string;
  status: string;
  intent: string | null;
  retries: number;
  latency_ms: number | null;
  abstention_reason: string | null;
  answer_text: string | null;
  claims: { text: string; quote: string; valid: boolean; page: number }[];
  plan: { query: string; why: string }[];
  risk: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

interface RunDetail extends Run {
  trace: Step[];
  error: string | null;
}

const STATUS_TONE: Record<string, "neutral" | "ok" | "warn" | "risk"> = {
  answered: "ok",
  abstained: "warn",
  awaiting_approval: "warn",
  running: "neutral",
  failed: "risk",
};

/**
 * The run inspector.
 *
 * A run is shown as the decisions it made, in order, with the time each took. The
 * point is not a pretty timeline: it is that a reader can see why the run answered,
 * why it abstained, how many times it retried, and where a human was asked - without
 * reading a log.
 */
export function AgentPage() {
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState<RunDetail | null>(null);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setRuns(await apiGet<Run[]>("/agent/runs?limit=50"));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The runs could not be loaded.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function open(id: string) {
    setBusy(true);
    setError(null);
    try {
      setSelected(await apiGet<RunDetail>(`/agent/runs/${id}`));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The run could not be read.");
    } finally {
      setBusy(false);
    }
  }

  async function start() {
    if (question.trim().length < 3) return;
    setBusy(true);
    setError(null);
    try {
      const created = await apiPost<RunDetail>("/agent/runs", { question: question.trim() });
      setSelected(created);
      setQuestion("");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The run could not be started.");
    } finally {
      setBusy(false);
    }
  }

  async function decide(approved: boolean) {
    if (!selected) return;
    setBusy(true);
    setError(null);
    try {
      const resumed = await apiPost<RunDetail>(`/agent/runs/${selected.id}/resume`, { approved });
      setSelected(resumed);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The decision could not be recorded.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Agent runs</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Every run as the decisions it made: what it understood, what it retrieved, whether the
          evidence was good enough, how many times it rewrote the query, and why it answered or
          refused. A run that could not support an answer says so instead of guessing.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Ask a question</CardTitle>
          <CardDescription>
            The run stops for your approval when a question about an amount rests on a single
            document.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form
            className="flex items-center gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              void start();
            }}
          >
            <input
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="What is the penalty for late delivery?"
              aria-label="Agent question"
              className="h-10 min-w-0 flex-1 rounded-md border border-line-strong bg-abyss-800 px-3 text-sm outline-none focus:border-cyan-accent/60"
            />
            <Button type="submit" disabled={busy || question.trim().length < 3}>
              <Play className="mr-1 size-4" />
              Run
            </Button>
          </form>
          {error ? <p className="mt-3 text-sm text-signal-risk">{error}</p> : null}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
        <Card>
          <CardHeader>
            <CardTitle>Runs</CardTitle>
            <CardDescription>{runs.length} stored</CardDescription>
          </CardHeader>
          <CardContent>
            {runs.length === 0 ? (
              <p className="text-sm text-ink-muted">No runs yet.</p>
            ) : (
              <ul className="space-y-2">
                {runs.map((run) => (
                  <li key={run.id}>
                    <button
                      type="button"
                      onClick={() => void open(run.id)}
                      className={`w-full rounded-md border px-3 py-2 text-left text-xs hover:border-cyan-accent/40 ${
                        selected?.id === run.id ? "border-cyan-accent/60" : "border-line"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <Badge tone={STATUS_TONE[run.status] ?? "neutral"}>{run.status}</Badge>
                        <span className="text-ink-muted">
                          {run.latency_ms ? `${Math.round(run.latency_ms)} ms` : "—"}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-ink">{run.question}</p>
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
              <CardTitle>{selected.question}</CardTitle>
              <CardDescription>
                {selected.status} · intent {selected.intent ?? "general"} · retries{" "}
                {selected.retries} · {selected.trace.length} steps
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {selected.status === "awaiting_approval" ? (
                <div className="rounded-md border border-signal-warn/40 bg-signal-warn/10 p-3">
                  <p className="text-sm">
                    This run stopped for approval: {String(selected.risk.reason ?? "")}
                  </p>
                  <div className="mt-2 flex gap-2">
                    <Button onClick={() => void decide(true)} disabled={busy}>
                      <Check className="mr-1 size-4" />
                      Approve
                    </Button>
                    <Button variant="ghost" onClick={() => void decide(false)} disabled={busy}>
                      <X className="mr-1 size-4" />
                      Deny
                    </Button>
                  </div>
                </div>
              ) : null}

              {selected.answer_text ? (
                <div>
                  <h3 className="text-sm font-medium">Answer</h3>
                  <p className="mt-1 text-sm text-ink">{selected.answer_text}</p>
                  <ul className="mt-2 space-y-1">
                    {selected.claims
                      .filter((claim) => claim.valid)
                      .map((claim, index) => (
                        <li key={index} className="text-xs text-ink-muted">
                          page {claim.page}: “{claim.quote}”
                        </li>
                      ))}
                  </ul>
                </div>
              ) : (
                <p className="text-sm text-ink-muted">
                  {selected.abstention_reason
                    ? `Not answered: ${selected.abstention_reason}.`
                    : "No answer recorded."}
                </p>
              )}

              <div>
                <h3 className="text-sm font-medium">Trace</h3>
                <ol className="mt-2 space-y-1">
                  {selected.trace.map((step, index) => (
                    <li
                      key={`${step.node}-${index}`}
                      className="flex items-start justify-between gap-3 rounded border border-line px-3 py-2 text-xs"
                    >
                      <div>
                        <span className="font-medium text-ink">{step.node}</span>
                        <span className="ml-2 text-ink-muted">{step.decision}</span>
                      </div>
                      <span className="shrink-0 text-ink-muted">
                        {step.duration_ms < 1 ? "<1 ms" : `${Math.round(step.duration_ms)} ms`}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>

              {selected.plan.length > 0 ? (
                <div>
                  <h3 className="text-sm font-medium">Plan</h3>
                  <ul className="mt-1 space-y-1 text-xs text-ink-muted">
                    {selected.plan.map((step, index) => (
                      <li key={index}>
                        “{step.query}” — {step.why}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardContent>
              <p className="py-8 text-center text-sm text-ink-muted">
                Pick a run to see its trace, or ask a question above.
              </p>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}
