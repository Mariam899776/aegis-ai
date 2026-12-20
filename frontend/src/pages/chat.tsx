import { useEffect, useRef, useState } from "react";
import { FileSearch, MessagesSquare, Send } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useRetrievalConfig } from "@/hooks/use-retrieval";
import { apiPost } from "@/lib/api";

interface AgentClaim {
  text?: string;
  quote?: string;
  page?: number;
  page_to?: number;
  section_path?: string[];
  valid?: boolean;
  reason?: string | null;
}

interface AgentStep {
  node: string;
  decision: string;
  duration_ms: number;
}

interface AgentRun {
  id: string;
  status: "answered" | "abstained" | "awaiting_approval" | "failed" | string;
  intent: string | null;
  retries: number;
  latency_ms: number | null;
  abstention_reason: string | null;
  answer_text: string | null;
  claims: AgentClaim[];
  risk: { flags?: string[]; level?: string; reason?: string; requires_approval?: boolean };
  trace: AgentStep[];
  error: string | null;
}

interface Turn {
  runId: string | null;
  question: string;
  answer: string;
  status: "running" | "answered" | "abstained" | "awaiting_approval" | "failed" | "error";
  reason: string | null;
  claims: AgentClaim[];
  metrics: Record<string, unknown>;
  rejected: number;
}

const REASONS: Record<string, string> = {
  no_documents_readable: "No document you can read is indexed yet.",
  no_indexed_content: "Nothing has been indexed yet.",
  no_match: "Nothing in the corpus matched the question.",
  below_threshold: "The closest passages were not close enough to the question.",
  insufficient_support: "No passage in the corpus addresses this question.",
  unsupported_claims: "Related passages were found, but none supported a citable claim.",
};

export function ChatPage() {
  const config = useRetrievalConfig();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns]);

  function applyRun(run: AgentRun) {
    setTurns((previous) =>
      previous.map((item, index) =>
        index === previous.length - 1
          ? {
              ...item,
              runId: run.id,
              answer: run.answer_text ?? "",
              status: run.status as Turn["status"],
              reason: run.abstention_reason,
              claims: run.claims.filter((claim) => claim.valid !== false),
              rejected: run.claims.filter((claim) => claim.valid === false).length,
              metrics: {
                intent: run.intent,
                latency_ms: run.latency_ms,
                retries: run.retries,
                steps: run.trace.map((step) => step.node),
                risk: run.risk,
                error: run.error,
              },
            }
          : item,
      ),
    );
  }

  async function ask() {
    const text = question.trim();
    if (text.length < 3 || busy) return;
    setBusy(true);
    setError(null);
    setQuestion("");
    setTurns((previous) => [
      ...previous,
      {
        runId: null,
        question: text,
        answer: "",
        status: "running",
        reason: null,
        claims: [],
        metrics: {},
        rejected: 0,
      },
    ]);

    try {
      // The agent, not the Milestone 5 chat path: understand, plan, retrieve, fuse, verify,
      // assess risk, gate, generate, check quality. The page shows the run it produced.
      const run = await apiPost<AgentRun>("/agent/runs", { question: text });
      applyRun(run);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The answer could not be completed.");
      setTurns((previous) =>
        previous.map((item, index) =>
          index === previous.length - 1 ? { ...item, status: "error" } : item,
        ),
      );
    } finally {
      setBusy(false);
    }
  }

  async function decide(approved: boolean) {
    const runId = turns[turns.length - 1]?.runId;
    if (!runId || busy) return;
    setBusy(true);
    try {
      applyRun(await apiPost<AgentRun>(`/agent/runs/${runId}/resume`, { approved }));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The decision could not be recorded.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">AI intelligence chat</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Every question runs the agent: understand, plan the queries, retrieve, fuse, verify each
          citation against the page, assess risk, gate, generate, then check quality. Claims that
          fail verification are withheld and counted. When the evidence does not support an
          answer, the run abstains and says why, and when it needs your approval it stops and asks.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Ask the corpus</CardTitle>
          <CardDescription>
            {config.data
              ? `agent run · ${config.data.chunk_strategy} · ${config.data.embedding_model} · abstains below cosine ${config.data.min_score}`
              : "Loading index configuration…"}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            className="flex items-center gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              void ask();
            }}
          >
            <input
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="What is the penalty for a late delivery?"
              aria-label="Question"
              className="h-10 min-w-0 flex-1 rounded-md border border-line-strong bg-abyss-800 px-3 text-sm outline-none focus:border-cyan-accent/60"
            />
            <Button type="submit" disabled={busy || question.trim().length < 3}>
              <Send />
              {busy ? "Answering…" : "Ask"}
            </Button>
          </form>

          {error ? <p className="text-sm text-signal-risk">{error}</p> : null}

          {turns.length === 0 ? (
            <p className="rounded-lg border border-line bg-abyss-800/40 px-4 py-6 text-sm text-ink-muted">
              <MessagesSquare className="mr-2 inline size-4" aria-hidden="true" />
              Ask a question about the documents in the library. Answers cite page numbers you can
              open.
            </p>
          ) : (
            <ul className="space-y-4">
              {turns.map((turn, index) => (
                <li key={`${turn.question}-${index}`} className="space-y-2">
                  <p className="text-sm font-medium">{turn.question}</p>
                  {turn.status === "running" ? (
                    <p className="text-xs text-ink-muted">
                      Running the agent: retrieve, fuse, verify, assess risk, generate, check.
                    </p>
                  ) : turn.status === "awaiting_approval" ? (
                    <div className="rounded-lg border border-signal-warn/30 bg-signal-warn/5 px-3 py-2 text-xs text-signal-warn">
                      <p>
                        Paused for your approval:{" "}
                        {String((turn.metrics.risk as { reason?: string })?.reason ?? "the run asked to stop")}
                      </p>
                      <div className="mt-2 flex gap-2">
                        <Button variant="ghost" disabled={busy} onClick={() => void decide(true)}>
                          Approve and continue
                        </Button>
                        <Button variant="ghost" disabled={busy} onClick={() => void decide(false)}>
                          Stop the run
                        </Button>
                      </div>
                    </div>
                  ) : turn.status === "abstained" ? (
                    <p className="rounded-lg border border-signal-warn/30 bg-signal-warn/5 px-3 py-2 text-xs text-signal-warn">
                      Abstained: {REASONS[turn.reason ?? ""] ?? turn.reason ?? "no evidence"}
                    </p>
                  ) : turn.status === "error" || turn.status === "failed" ? (
                    <p className="text-xs text-signal-risk">
                      The run failed
                      {turn.metrics.error ? `: ${String(turn.metrics.error)}` : ". See the message above."}
                    </p>
                  ) : (
                    <p className="rounded-lg border border-line bg-abyss-800/40 px-3 py-2 text-sm leading-relaxed">
                      {turn.answer}
                    </p>
                  )}

                  {turn.claims.length > 0 ? (
                    <div className="space-y-1.5">
                      {turn.claims.map((claim, claimIndex) => (
                        <div
                          key={`${turn.question}-claim-${claimIndex}`}
                          className="flex w-full items-start gap-2 rounded-md border border-line px-3 py-2 text-[11px] text-ink-muted"
                        >
                          <FileSearch className="mt-0.5 size-3.5 shrink-0 text-cyan-accent" aria-hidden="true" />
                          <span className="min-w-0">
                            <span className="block font-medium text-ink">
                              page {claim.page}
                              {claim.page_to !== undefined && claim.page_to !== claim.page
                                ? `–${claim.page_to}`
                                : ""}{" "}
                              · {(claim.section_path ?? []).join(" › ") || "no section"}
                            </span>
                            <span className="mt-0.5 block">{claim.quote ?? claim.text}</span>
                          </span>
                        </div>
                      ))}
                      {turn.rejected > 0 ? (
                        <p className="text-[11px] text-signal-warn">
                          {turn.rejected} proposed citation{turn.rejected === 1 ? "" : "s"} failed
                          validation and {turn.rejected === 1 ? "was" : "were"} withheld.
                        </p>
                      ) : null}
                    </div>
                  ) : null}

                  {turn.status !== "running" && Array.isArray(turn.metrics.steps) ? (
                    <p className="text-[11px] text-ink-faint">
                      agent · {String(turn.metrics.intent ?? "unknown intent")} ·{" "}
                      {(turn.metrics.steps as string[]).length} steps ·{" "}
                      {String(turn.metrics.retries ?? 0)} rewrite
                      {turn.metrics.retries === 1 ? "" : "s"} ·{" "}
                      {typeof turn.metrics.latency_ms === "number"
                        ? `${Math.round(turn.metrics.latency_ms)} ms`
                        : "no latency"}{" "}
                      · risk {(turn.metrics.risk as { level?: string })?.level ?? "n/a"}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          <div ref={bottom} />
        </CardContent>
      </Card>

    </div>
  );
}
