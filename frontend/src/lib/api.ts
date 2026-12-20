/**
 * Typed API client.
 *
 * The backend answers every failure with `{error: {code, message, details,
 * request_id}}`; this client turns that into a single ApiError so callers never
 * have to guess a response shape. `requestId` is kept so a user-reported problem
 * can be matched to the server log line.
 */

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").replace(/\/$/, "");

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: { field?: string | null; reason?: string | null }[];
  request_id?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ApiErrorBody["details"];
  readonly requestId?: string;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.details = body.details;
    this.requestId = body.request_id;
  }
}

async function parseError(response: Response): Promise<ApiError> {
  try {
    const payload = (await response.json()) as { error?: ApiErrorBody };
    if (payload.error) return new ApiError(response.status, payload.error);
  } catch {
    // fall through to the generic error below
  }
  return new ApiError(response.status, {
    code: "http_error",
    message: `Request failed with status ${response.status}.`,
  });
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as T;
}

export async function apiPost<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as T;
}

export { API_BASE };
