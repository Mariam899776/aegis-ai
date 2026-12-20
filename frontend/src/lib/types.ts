/** Shapes returned by /api/v1. Kept in one place so pages import, not redeclare. */

export type HealthStatus = "ok" | "degraded" | "unavailable" | "disabled";

export interface HealthCheck {
  status: HealthStatus;
  detail?: string | null;
}

export interface ReadinessResponse {
  status: "ok" | "unavailable";
  checks: Record<string, HealthCheck>;
  request_id?: string | null;
}

export interface SystemInfo {
  name: string;
  version: string;
  environment: string;
  deployment_mode: "full" | "demo";
  features: Record<string, boolean>;
  backends: Record<string, string>;
  models: Record<string, string>;
  api_prefix: string;
  docs_url?: string | null;
}

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  last_login_at: string | null;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
}

export interface Organization extends OrganizationSummary {
  settings: Record<string, unknown>;
  created_at: string;
}

export interface Role {
  id: string;
  name: string;
  description: string | null;
  permissions: string[];
  is_system: boolean;
}

export interface Member {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserSummary;
  organization: OrganizationSummary;
  role: string;
  permissions: string[];
}

export interface MeResponse {
  user: UserSummary;
  organization: OrganizationSummary;
  role: string;
  permissions: string[];
  memberships: { organization: OrganizationSummary; role: string; permissions: string[] }[];
}

export interface AuditEntry {
  id: string;
  action: string;
  outcome: string;
  actor_user_id: string | null;
  resource_type: string | null;
  resource_id: string | null;
  ip_address: string | null;
  request_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface PageMeta {
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface Page<T> {
  items: T[];
  meta: PageMeta;
}

export interface DocumentSummary {
  id: string;
  filename: string;
  title: string | null;
  content_type: string;
  byte_size: number;
  sha256: string;
  document_type: string;
  status: string;
  page_count: number | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface IngestionJob {
  id: string;
  document_id: string;
  status: string;
  stage: string;
  attempt: number;
  error_code: string | null;
  error_detail: string | null;
  metrics: Record<string, number | string | number[]>;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface DocumentDetail extends DocumentSummary {
  extra: Record<string, unknown>;
  job: IngestionJob | null;
}

export interface DocumentPageText {
  page_number: number;
  label: string | null;
  text: string;
  char_count: number;
  is_scanned: boolean;
  ocr_applied: boolean;
}

export interface RetrievalConfig {
  chunk_strategy: string;
  chunk_size_tokens: number;
  chunk_overlap_tokens: number;
  chars_per_token: number;
  embedding_model: string;
  embedding_revision: string | null;
  embedding_dimensions: number | null;
  vector_store: string;
  top_k: number;
  min_score: number;
  strategies: string[];
}

export interface RetrievalChunk {
  chunk_id: string;
  document_id: string;
  document_title: string;
  page_from: number;
  page_to: number;
  score: number;
  content: string;
  section_path: string[];
  strategy: string;
  is_parent: boolean;
}

export interface RetrievalResult {
  query: string;
  answerable: boolean;
  reason: string | null;
  top_score: number | null;
  chunks: RetrievalChunk[];
  strategy: string;
  embedding_model: string;
  duration_ms: number;
  candidates: number;
}

export interface ChatClaim {
  id: string;
  ordinal: number;
  text: string;
  quote: string;
  document_id: string;
  chunk_id: string;
  page: number;
  page_to: number;
  section_path: string[];
  score: number;
  validated: boolean;
  invalid_reason: string | null;
}

export interface ChatMessage {
  id: string;
  role: string;
  content: string;
  status: string;
  abstention_reason: string | null;
  retrieval: Record<string, unknown>;
  created_at: string;
  claims: ChatClaim[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  message_count: number;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ChatMessage[];
}

export interface Evidence {
  claim_id: string;
  document_id: string;
  document_title: string;
  page: number;
  page_to: number;
  section_path: string[];
  quote: string;
  start: number;
  end: number;
  page_text: string;
  chunk_text: string;
  validated: boolean;
  invalid_reason: string | null;
}

export interface StreamClaim {
  claim_id: string;
  text: string;
  quote: string;
  document_id: string;
  chunk_id: string;
  page: number;
  page_to: number;
  section_path: string[];
}

export interface StreamDone {
  message_id: string;
  status: string;
  abstention_reason: string | null;
  answer: string;
  citations: number;
  rejected: number;
}
