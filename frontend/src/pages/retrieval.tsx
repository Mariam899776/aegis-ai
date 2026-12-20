import { useState } from "react";
import { Search } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useRetrievalConfig, useRetrievalSearch } from "@/hooks/use-retrieval";
import { ApiError } from "@/lib/api";

const REASONS: Record<string, string> = {
  no_documents_readable: "You have no documents you can read, so there is nothing to search.",
  no_indexed_content: "No document has finished indexing yet.",
  no_match: "The index returned nothing for this query.",
  below_threshold:
    "Nothing retrieved was similar enough to the question. The system abstains rather than answering from an unrelated passage.",
};

export function RetrievalPage() {
  const config = useRetrievalConfig();
  const search = useRetrievalSearch();
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);

  const result = search.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Retrieval</h1>
        <p className="mt-1 text-sm text-ink-muted">
          What the index is built from, and what a search actually returns. Every result carries the
          document, the page and the section it came from.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Index configuration</CardTitle>
          <CardDescription>These values decide how text is chunked and embedded.</CardDescription>
        </CardHeader>
        <CardContent>
          {config.isLoading ? (
            <p className="text-sm text-ink-muted">Loading…</p>
          ) : config.error ? (
            <p className="text-sm text-signal-risk">{(config.error as ApiError).message}</p>
          ) : config.data ? (
            <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm md:grid-cols-4">
              <div>
                <dt className="text-xs uppercase tracking-wide text-ink-muted">Strategy</dt>
                <dd className="mt-0.5 font-mono text-xs">{config.data.chunk_strategy}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-ink-muted">Chunk budget</dt>
                <dd className="mt-0.5">
                  {config.data.chunk_size_tokens} tokens · {config.data.chunk_overlap_tokens} overlap
                </dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-ink-muted">Embedding model</dt>
                <dd className="mt-0.5 font-mono text-xs">{config.data.embedding_model}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-ink-muted">Dimensions</dt>
                <dd className="mt-0.5">{config.data.embedding_dimensions ?? "unknown"}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-ink-muted">Vector store</dt>
                <dd className="mt-0.5">{config.data.vector_store}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-ink-muted">Default top k</dt>
                <dd className="mt-0.5">{config.data.top_k}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-ink-muted">Abstain below</dt>
                <dd className="mt-0.5">{config.data.min_score}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-ink-muted">Strategies</dt>
                <dd className="mt-0.5 font-mono text-[11px]">{config.data.strategies.join(", ")}</dd>
              </div>
            </dl>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Search the corpus</CardTitle>
          <CardDescription>
            Dense retrieval over the chunks you are allowed to read. A weak match is reported as
            unanswerable instead of being dressed up as a result.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            className="flex flex-wrap items-center gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              if (query.trim().length >= 2) search.mutate({ query, topK });
            }}
          >
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="What is the penalty for a late delivery?"
              className="h-9 min-w-0 flex-1 rounded-md border border-line-strong bg-abyss-800 px-3 text-sm outline-none focus:border-cyan-accent/60"
              aria-label="Search query"
            />
            <label className="flex items-center gap-2 text-xs text-ink-muted">
              top k
              <input
                type="number"
                min={1}
                max={50}
                value={topK}
                onChange={(event) => setTopK(Number(event.target.value))}
                className="h-9 w-16 rounded-md border border-line-strong bg-abyss-800 px-2 text-sm"
              />
            </label>
            <Button type="submit" disabled={search.isPending || query.trim().length < 2}>
              <Search />
              {search.isPending ? "Searching…" : "Search"}
            </Button>
          </form>

          {search.error ? (
            <p className="text-sm text-signal-risk">{(search.error as ApiError).message}</p>
          ) : null}

          {result ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                <Badge tone={result.answerable ? "ok" : "warn"}>
                  {result.answerable ? "evidence found" : "abstained"}
                </Badge>
                <span>
                  {result.chunks.length} result{result.chunks.length === 1 ? "" : "s"} from{" "}
                  {result.candidates} candidate{result.candidates === 1 ? "" : "s"} ·{" "}
                  {result.duration_ms} ms · {result.embedding_model}
                </span>
                {result.top_score !== null ? (
                  <span>· best cosine {result.top_score.toFixed(3)}</span>
                ) : null}
              </div>

              {!result.answerable ? (
                <p className="rounded-lg border border-signal-warn/30 bg-signal-warn/5 px-3 py-2 text-xs text-signal-warn">
                  {REASONS[result.reason ?? ""] ?? `Abstained (${result.reason ?? "unknown reason"}).`}
                </p>
              ) : null}

              <ul className="space-y-2">
                {result.chunks.map((chunk) => (
                  <li
                    key={chunk.chunk_id}
                    className="rounded-lg border border-line bg-abyss-800/40 px-4 py-3"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium">{chunk.document_title}</span>
                      <Badge tone="neutral">
                        {chunk.page_from === chunk.page_to
                          ? `page ${chunk.page_from}`
                          : `pages ${chunk.page_from}–${chunk.page_to}`}
                      </Badge>
                      <Badge tone="accent">cosine {chunk.score.toFixed(3)}</Badge>
                      <Badge tone="neutral">{chunk.strategy}</Badge>
                      {chunk.is_parent ? <Badge tone="info">parent</Badge> : null}
                    </div>
                    {chunk.section_path.length > 0 ? (
                      <p className="mt-1 text-[11px] text-ink-muted">
                        {chunk.section_path.join(" › ")}
                      </p>
                    ) : null}
                    <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-ink-muted">
                      {chunk.content.length > 600
                        ? `${chunk.content.slice(0, 600)}…`
                        : chunk.content}
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
