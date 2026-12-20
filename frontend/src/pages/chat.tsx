import { useEffect, useRef, useState } from "react";
import { FileSearch, MessagesSquare, Send } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useRetrievalConfig } from "@/hooks/use-retrieval";
import { apiGet, apiPost } from "@/lib/api";
import { postStream, type StreamEvent } from "@/lib/stream";
import type {
  ConversationSummary,
  Evidence,
  StreamClaim,
  StreamDone,
} from "@/lib/types";

interface Turn {
  question: string;
  answer: string;
  status: "streaming" | "answered" | "abstained" | "error";
  reason: string | null;
  claims: StreamClaim[];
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
  const [conversation, setConversation] = useState<ConversationSummary | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const bottom = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns]);

  async function ensureConversation(): Promise<string> {
    if (conversation) return conversation.id;
    const created = await apiPost<ConversationSummary>("/chat/conversations", {
      title: "Questions",
    });
    setConversation(created);
    return created.id;
  }

  async function ask() {
    const text = question.trim();
    if (text.length < 3 || busy) return;
    setBusy(true);
    setError(null);
    setQuestion("");
    const turn: Turn = {
      question: text,
      answer: "",
      status: "streaming",
      reason: null,
      claims: [],
      metrics: {},
      rejected: 0,
    };
    setTurns((previous) => [...previous, turn]);

    try {
      const id = await ensureConversation();
      await postStream(`/chat/conversations/${id}/messages`, { question: text }, (event: StreamEvent) => {
        if (event.type === "retrieval") {
          setTurns((previous) =>
            previous.map((item, index) =>
              index === previous.length - 1 ? { ...item, metrics: event } : item,
            ),
          );
        }
        if (event.type === "claim") {
          const claim = event as unknown as StreamClaim;
          setTurns((previous) =>
            previous.map((item, index) =>
              index === previous.length - 1
                ? { ...item, claims: [...item.claims, claim] }
                : item,
            ),
          );
        }
        if (event.type === "done") {
          const done = event as unknown as StreamDone;
          setTurns((previous) =>
            previous.map((item, index) =>
              index === previous.length - 1
                ? {
                    ...item,
                    answer: done.answer,
                    status: done.status === "answered" ? "answered" : "abstained",
                    reason: done.abstention_reason,
                    rejected: done.rejected,
                  }
                : item,
            ),
          );
        }
      });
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

  async function openEvidence(claimId: string) {
    setEvidence(null);
    try {
      setEvidence(await apiGet<Evidence>(`/evidence/${claimId}`));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The evidence could not be loaded.");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">AI intelligence chat</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Answers are assembled from sentences that already exist in your documents. Every claim
          carries the passage it came from, and the page number is checked against the document
          before the claim is shown. When nothing supports an answer, it says so.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Ask the corpus</CardTitle>
          <CardDescription>
            {config.data
              ? `${config.data.chunk_strategy} · ${config.data.embedding_model} · abstains below cosine ${config.data.min_score}`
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
                  {turn.status === "streaming" ? (
                    <p className="text-xs text-ink-muted">Retrieving and checking citations…</p>
                  ) : turn.status === "abstained" ? (
                    <p className="rounded-lg border border-signal-warn/30 bg-signal-warn/5 px-3 py-2 text-xs text-signal-warn">
                      Abstained: {REASONS[turn.reason ?? ""] ?? turn.reason ?? "no evidence"}
                    </p>
                  ) : turn.status === "error" ? (
                    <p className="text-xs text-signal-risk">The answer failed. See the message above.</p>
                  ) : (
                    <p className="rounded-lg border border-line bg-abyss-800/40 px-3 py-2 text-sm leading-relaxed">
                      {turn.answer}
                    </p>
                  )}

                  {turn.claims.length > 0 ? (
                    <div className="space-y-1.5">
                      {turn.claims.map((claim) => (
                        <button
                          key={claim.claim_id}
                          type="button"
                          onClick={() => void openEvidence(claim.claim_id)}
                          className="flex w-full items-start gap-2 rounded-md border border-line px-3 py-2 text-left text-[11px] text-ink-muted hover:border-cyan-accent/40 hover:text-ink"
                        >
                          <FileSearch className="mt-0.5 size-3.5 shrink-0 text-cyan-accent" aria-hidden="true" />
                          <span className="min-w-0">
                            <span className="block font-medium text-ink">
                              page {claim.page}
                              {claim.page_to !== claim.page ? `–${claim.page_to}` : ""} ·{" "}
                              {claim.section_path.join(" › ") || "no section"}
                            </span>
                            <span className="mt-0.5 block truncate">{claim.quote}</span>
                          </span>
                        </button>
                      ))}
                      {turn.rejected > 0 ? (
                        <p className="text-[11px] text-signal-warn">
                          {turn.rejected} proposed citation{turn.rejected === 1 ? "" : "s"} failed
                          validation and {turn.rejected === 1 ? "was" : "were"} withheld.
                        </p>
                      ) : null}
                    </div>
                  ) : null}

                  {turn.status !== "streaming" && turn.metrics && "candidates" in turn.metrics ? (
                    <p className="text-[11px] text-ink-faint">
                      {String(turn.metrics.candidates)} candidate passage
                      {turn.metrics.candidates === 1 ? "" : "s"} · best cosine{" "}
                      {typeof turn.metrics.top_score === "number"
                        ? turn.metrics.top_score.toFixed(3)
                        : "n/a"}{" "}
                      · {String(turn.metrics.duration_ms ?? "?")} ms retrieval
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          <div ref={bottom} />
        </CardContent>
      </Card>

      {evidence ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle>{evidence.document_title}</CardTitle>
              <Badge tone="neutral">
                {evidence.page === evidence.page_to
                  ? `page ${evidence.page}`
                  : `pages ${evidence.page}–${evidence.page_to}`}
              </Badge>
              <Badge tone={evidence.validated ? "ok" : "risk"}>
                {evidence.validated ? "validated" : `rejected: ${evidence.invalid_reason}`}
              </Badge>
            </div>
            <CardDescription>
              The passage in its page. Everything outside the quote is there so you can see it in
              context rather than on its own.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {evidence.start < 0 ? (
              <p className="text-xs text-signal-warn">
                The quote was not found verbatim on this page, so there is nothing to highlight.
              </p>
            ) : null}
            <p className="whitespace-pre-wrap text-xs leading-relaxed text-ink-muted">
              {evidence.page_text.slice(0, Math.max(0, evidence.start))}
              <mark className="rounded bg-cyan-accent/20 px-0.5 text-ink">
                {evidence.page_text.slice(evidence.start, evidence.end)}
              </mark>
              {evidence.page_text.slice(Math.max(0, evidence.end))}
            </p>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
