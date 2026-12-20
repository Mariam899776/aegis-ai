import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { FileSearch } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet } from "@/lib/api";
import type { ConversationDetail, ConversationSummary, Evidence } from "@/lib/types";

/**
 * The evidence behind the citations in your most recent conversation.
 *
 * Each citation opens the page it names, with the quoted passage highlighted, so a
 * reader can check the claim against the document instead of trusting the answer.
 */
export function EvidencePage() {
  const [selected, setSelected] = useState<string | null>(null);

  const conversations = useQuery({
    queryKey: ["chat", "conversations"],
    queryFn: ({ signal }) => apiGet<ConversationSummary[]>("/chat/conversations", signal),
  });
  const latest = conversations.data?.[0];
  const detail = useQuery({
    queryKey: ["chat", "conversation", latest?.id],
    queryFn: ({ signal }) => apiGet<ConversationDetail>(`/chat/conversations/${latest?.id}`, signal),
    enabled: Boolean(latest?.id),
  });
  const evidence = useQuery({
    queryKey: ["evidence", selected],
    queryFn: ({ signal }) => apiGet<Evidence>(`/evidence/${selected}`, signal),
    enabled: Boolean(selected),
  });

  const claims =
    detail.data?.messages.flatMap((message) =>
      message.claims.map((claim) => ({ claim, messageId: message.id })),
    ) ?? [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Evidence viewer</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Every citation from your latest conversation, with the page it points at. Rejected
          citations are listed too, with the reason, because a citation that failed the check is
          information rather than something to hide.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Citations</CardTitle>
          <CardDescription>
            {latest ? latest.title : "No conversation yet."}
            {claims.length > 0 ? ` · ${claims.length} citation(s)` : ""}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {claims.length === 0 ? (
            <p className="text-sm text-ink-muted">
              Ask a question in the chat first; its citations appear here.
            </p>
          ) : (
            claims.map(({ claim }) => (
              <button
                key={claim.id}
                type="button"
                onClick={() => setSelected(claim.id)}
                className="flex w-full items-start gap-2 rounded-md border border-line px-3 py-2 text-left text-[11px] text-ink-muted hover:border-cyan-accent/40 hover:text-ink"
              >
                <FileSearch className="mt-0.5 size-3.5 shrink-0 text-cyan-accent" aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-ink">page {claim.page}</span>
                    <Badge tone={claim.validated ? "ok" : "risk"}>
                      {claim.validated ? "validated" : claim.invalid_reason ?? "rejected"}
                    </Badge>
                    <span>{claim.section_path.join(" › ") || "no section"}</span>
                  </span>
                  <span className="mt-0.5 block truncate">{claim.quote}</span>
                </span>
              </button>
            ))
          )}
        </CardContent>
      </Card>

      {evidence.data ? (
        <Card>
          <CardHeader>
            <CardTitle>{evidence.data.document_title}</CardTitle>
            <CardDescription>
              Page {evidence.data.page} · {evidence.data.section_path.join(" › ") || "no section"}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {evidence.data.start < 0 ? (
              <p className="text-xs text-signal-warn">
                The quote is not on this page verbatim, so nothing can be highlighted.
              </p>
            ) : null}
            <p className="whitespace-pre-wrap text-xs leading-relaxed text-ink-muted">
              {evidence.data.page_text.slice(0, Math.max(0, evidence.data.start))}
              <mark className="rounded bg-cyan-accent/20 px-0.5 text-ink">
                {evidence.data.page_text.slice(evidence.data.start, evidence.data.end)}
              </mark>
              {evidence.data.page_text.slice(Math.max(0, evidence.data.end))}
            </p>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
