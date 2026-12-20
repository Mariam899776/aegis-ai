/**
 * Typed API client.
 *
 * The backend answers every failure with `{error: {code, message, details,
 * request_id}}`; this client turns that into one ApiError so callers never guess
 * a response shape. `requestId` is kept so a user-reported problem can be matched
 * to the server log line.
 *
 * Auth: the access token is attached from the session store. A 401 triggers one
 * refresh attempt and one retry; if that fails the session is cleared and the
 * caller sees the original 401.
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

interface SessionHooks {
  getAccessToken: () => string | null;
  refresh: () => Promise<boolean>;
  onSessionLost: () => void;
}

let hooks: SessionHooks | null = null;

export function configureSession(h: SessionHooks): void {
  hooks = h;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  /** Skip the Authorization header and the refresh retry (login, register). */
  anonymous?: boolean;
}

async function send(path: string, options: RequestOptions, token: string | null): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(`${API_BASE}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    signal: options.signal,
  });
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const token = options.anonymous ? null : (hooks?.getAccessToken() ?? null);
  let response = await send(path, options, token);

  if (response.status === 401 && !options.anonymous && hooks) {
    const refreshed = await hooks.refresh();
    if (refreshed) {
      response = await send(path, options, hooks.getAccessToken());
    } else {
      hooks.onSessionLost();
    }
  }

  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const apiGet = <T>(path: string, signal?: AbortSignal) => apiRequest<T>(path, { signal });
export const apiPost = <T>(path: string, body: unknown, anonymous = false) =>
  apiRequest<T>(path, { method: "POST", body, anonymous });
export const apiPatch = <T>(path: string, body: unknown) =>
  apiRequest<T>(path, { method: "PATCH", body });
export const apiPut = <T>(path: string, body: unknown) =>
  apiRequest<T>(path, { method: "PUT", body });
export const apiDelete = <T>(path: string) => apiRequest<T>(path, { method: "DELETE" });

/** The current access token, for callers that build their own request (SSE). */
export function accessToken(): string | null {
  return hooks?.getAccessToken() ?? null;
}

export { API_BASE };
