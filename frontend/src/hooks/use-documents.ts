import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiDelete, apiGet, apiPost } from "@/lib/api";
import type { DocumentDetail, DocumentPageText, DocumentSummary, IngestionJob, Page } from "@/lib/types";

export function useDocuments(filters: { status?: string; q?: string } = {}) {
  const params = new URLSearchParams({ limit: "100" });
  if (filters.status) params.set("status", filters.status);
  if (filters.q) params.set("q", filters.q);
  return useQuery({
    queryKey: ["documents", filters],
    queryFn: ({ signal }) => apiGet<Page<DocumentSummary>>(`/documents?${params}`, signal),
    refetchInterval: 4000,
  });
}

export function useDocument(documentId: string | undefined) {
  return useQuery({
    queryKey: ["document", documentId],
    queryFn: ({ signal }) => apiGet<DocumentDetail>(`/documents/${documentId}`, signal),
    enabled: Boolean(documentId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "indexed" || status === "failed" ? false : 2000;
    },
  });
}

export function useDocumentPages(documentId: string | undefined, processed = true) {
  // A page exists only after parsing, so the query must keep trying until the
  // document is indexed. Without this the detail page showed "no text" for a
  // document that had just finished processing.
  return useQuery({
    queryKey: ["document", documentId, "pages"],
    queryFn: ({ signal }) => apiGet<DocumentPageText[]>(`/documents/${documentId}/pages`, signal),
    enabled: Boolean(documentId),
    refetchInterval: processed ? false : 1500,
  });
}

export function useJobs(status?: string) {
  const params = new URLSearchParams({ limit: "50" });
  if (status) params.set("status", status);
  return useQuery({
    queryKey: ["jobs", status ?? "all"],
    queryFn: ({ signal }) => apiGet<Page<IngestionJob>>(`/ingestion/jobs?${params}`, signal),
    refetchInterval: 3000,
  });
}

export function useRetryJob() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => apiPost<IngestionJob>(`/ingestion/jobs/${jobId}/retry`, {}),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}

export function useDeleteDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (documentId: string) => apiDelete<void>(`/documents/${documentId}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["documents"] }),
  });
}

export function useUploadDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: { file: File; documentType: string }) => {
      const form = new FormData();
      form.append("file", input.file);
      form.append("document_type", input.documentType);
      // Uploads are multipart, so the JSON client is bypassed here while the
      // bearer token and error envelope handling stay the same.
      const { API_BASE } = await import("@/lib/api");
      const { useSession } = await import("@/lib/session");
      const token = useSession.getState().accessToken;
      const response = await fetch(`${API_BASE}/documents`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: form,
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        throw new Error(payload?.error?.message ?? `Upload failed with status ${response.status}.`);
      }
      return (await response.json()) as { document: DocumentSummary; job: IngestionJob };
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["documents"] });
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}
