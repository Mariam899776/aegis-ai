import { Badge } from "@/components/ui/badge";

const TONES: Record<string, "ok" | "warn" | "risk" | "info" | "neutral"> = {
  indexed: "ok",
  succeeded: "ok",
  uploaded: "info",
  queued: "info",
  running: "info",
  validating: "info",
  parsing: "info",
  chunking: "info",
  embedding: "info",
  failed: "risk",
  quarantined: "warn",
};

export function DocumentStatusBadge({ status }: { status: string }) {
  return <Badge tone={TONES[status] ?? "neutral"}>{status}</Badge>;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
