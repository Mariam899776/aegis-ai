import { useState } from "react";
import { Network, Search } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet } from "@/lib/api";

interface GraphEntity {
  id: string;
  kind: string;
  name: string;
  merged_into_id: string | null;
}

interface GraphEdge {
  id: string;
  predicate: string;
  subject: GraphEntity;
  object: GraphEntity;
  document_id: string;
  document_title: string;
  chunk_id: string;
  page: number;
  quote: string;
  confidence: number;
}

interface Traversal {
  root: GraphEntity;
  nodes: GraphEntity[];
  edges: GraphEdge[];
  depth_reached: number;
  truncated: boolean;
}

/**
 * The graph explorer.
 *
 * Every edge shows the sentence it was read from, the document and the page. The
 * panel is not decoration: an edge without visible evidence would be a claim the
 * reader has to take on trust, which is the thing this platform is built not to do.
 */
export function GraphPage() {
  const [query, setQuery] = useState("");
  const [entities, setEntities] = useState<GraphEntity[] | null>(null);
  const [traversal, setTraversal] = useState<Traversal | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search() {
    if (query.trim().length < 2) return;
    setBusy(true);
    setError(null);
    setTraversal(null);
    try {
      setEntities(await apiGet<GraphEntity[]>(`/graph/entities?q=${encodeURIComponent(query.trim())}`));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The search failed.");
    } finally {
      setBusy(false);
    }
  }

  async function open(entityId: string) {
    setBusy(true);
    setError(null);
    try {
      setTraversal(await apiGet<Traversal>(`/graph/entities/${entityId}?depth=2&node_cap=60`));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The traversal failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Knowledge graph</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Entities and the relationships between them, read from your documents. Every edge carries
          the sentence it came from; an edge that cannot show its evidence does not exist in this
          graph.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Find an entity</CardTitle>
          <CardDescription>
            Suppliers, equipment tags, incident and contract references, amounts.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            className="flex items-center gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              void search();
            }}
          >
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Al-Noor, FL-12, INC-2025-023…"
              aria-label="Entity search"
              className="h-10 min-w-0 flex-1 rounded-md border border-line-strong bg-abyss-800 px-3 text-sm outline-none focus:border-cyan-accent/60"
            />
            <Button type="submit" disabled={busy || query.trim().length < 2}>
              <Search />
              Search
            </Button>
          </form>

          {error ? <p className="text-sm text-signal-risk">{error}</p> : null}

          {entities !== null && entities.length === 0 ? (
            <p className="text-sm text-ink-muted">
              No entity matches. Upload documents first; the graph is built from them.
            </p>
          ) : null}

          {entities && entities.length > 0 ? (
            <ul className="flex flex-wrap gap-2">
              {entities.map((entity) => (
                <li key={entity.id}>
                  <button
                    type="button"
                    onClick={() => void open(entity.id)}
                    className="flex items-center gap-2 rounded-md border border-line px-3 py-1.5 text-xs hover:border-cyan-accent/40"
                  >
                    <Badge tone="neutral">{entity.kind}</Badge>
                    {entity.name}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </CardContent>
      </Card>

      {traversal ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle>{traversal.root.name}</CardTitle>
              <Badge tone="accent">{traversal.nodes.length} nodes</Badge>
              <Badge tone="neutral">depth {traversal.depth_reached}</Badge>
              {traversal.truncated ? <Badge tone="warn">truncated at the node cap</Badge> : null}
            </div>
            <CardDescription>
              Edges below carry the sentence they were read from, so a relationship can be checked
              rather than believed.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {traversal.edges.length === 0 ? (
              <p className="text-sm text-ink-muted">
                <Network className="mr-2 inline size-4" aria-hidden="true" />
                No relationships touch this entity yet.
              </p>
            ) : (
              traversal.edges.map((edge) => (
                <div key={edge.id} className="rounded-lg border border-line px-3 py-2">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-medium">{edge.subject.name}</span>
                    <Badge tone="info">{edge.predicate.replace(/_/g, " ")}</Badge>
                    <span className="font-medium">{edge.object.name}</span>
                    <Badge tone="neutral">
                      {edge.document_title} · page {edge.page}
                    </Badge>
                    <span className="text-ink-faint">confidence {edge.confidence.toFixed(2)}</span>
                  </div>
                  <p className="mt-1.5 text-[11px] leading-relaxed text-ink-muted">“{edge.quote}”</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
