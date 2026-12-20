import { useMutation, useQuery } from "@tanstack/react-query";

import { apiGet, apiPost } from "@/lib/api";
import type { RetrievalConfig, RetrievalResult } from "@/lib/types";

export function useRetrievalConfig() {
  return useQuery({
    queryKey: ["retrieval", "config"],
    queryFn: ({ signal }) => apiGet<RetrievalConfig>("/retrieval/config", signal),
  });
}

export interface SearchInput {
  query: string;
  topK: number;
  minScore?: number;
}

export function useRetrievalSearch() {
  return useMutation({
    mutationFn: (input: SearchInput) =>
      apiPost<RetrievalResult>("/retrieval/search", {
        query: input.query,
        top_k: input.topK,
        ...(input.minScore === undefined ? {} : { min_score: input.minScore }),
      }),
  });
}
