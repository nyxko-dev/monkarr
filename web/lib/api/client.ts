/**
 * Low-level API client.
 *
 * - Relative `/api/...` paths only (same origin: no CORS, no proxy).
 * - The CSRF token lives in memory only (never in storage); it is sent as
 *   `X-CSRF-Token` on every POST/PUT/PATCH/DELETE.
 * - A 401 anywhere clears the token and triggers the registered handler (login redirect).
 * - Errors follow the envelope `{"error": {"code", "message", "details?"}}`.
 */
import type { SessionInfo, ValidationDetail } from "./types";

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
export const CSRF_HEADER = "X-CSRF-Token";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ValidationDetail[] | undefined;
  readonly retryAfterSeconds: number | undefined;
  /** `error.details.diagnostic` (object-shaped details, e.g. a failed delivery to the download client). */
  readonly diagnostic: string | undefined;

  constructor(
    status: number,
    code: string,
    message: string,
    options: { details?: ValidationDetail[]; retryAfterSeconds?: number; diagnostic?: string } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = options.details;
    this.retryAfterSeconds = options.retryAfterSeconds;
    this.diagnostic = options.diagnostic;
  }
}

let csrfToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

/** Register what happens on a 401 (the auth provider redirects to /login). */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export interface RequestOptions {
  /** JSON body. */
  json?: unknown;
  /** Raw body (e.g. FormData); the browser sets the multipart Content-Type itself. */
  body?: FormData;
  signal?: AbortSignal;
  /** Login only: a 401 is a wrong password, not an expired session. */
  skipUnauthorizedHandler?: boolean;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function parseRetryAfter(header: string | null): number | undefined {
  if (header === null || !/^\d{1,9}$/.test(header.trim())) return undefined;
  return Number.parseInt(header, 10);
}

async function toApiError(response: Response): Promise<ApiError> {
  const retryAfterSeconds = parseRetryAfter(response.headers.get("Retry-After"));
  let code = `http_${response.status}`;
  let message = response.statusText || "Request failed";
  let details: ValidationDetail[] | undefined;
  let diagnostic: string | undefined;
  try {
    const payload: unknown = await response.json();
    if (isRecord(payload) && isRecord(payload.error)) {
      const error = payload.error;
      if (typeof error.code === "string") code = error.code;
      if (typeof error.message === "string") message = error.message;
      if (Array.isArray(error.details)) details = error.details as ValidationDetail[];
      else if (isRecord(error.details) && typeof error.details.diagnostic === "string") {
        diagnostic = error.details.diagnostic;
      }
    }
  } catch {
    // Not JSON (reverse proxy error page...): keep the generic http_<status> code.
  }
  return new ApiError(response.status, code, message, { details, retryAfterSeconds, diagnostic });
}

async function send(method: string, path: string, options: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  } else if (options.body !== undefined) {
    body = options.body;
  }
  if (UNSAFE_METHODS.has(method) && csrfToken !== null) headers[CSRF_HEADER] = csrfToken;
  try {
    return await fetch(path, {
      method,
      headers,
      body,
      signal: options.signal ?? null,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "network_error", "Network error");
  }
}

export async function apiRequest<T>(
  method: string,
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  let response = await send(method, path, options);

  // The CSRF token can be stale (session rotated elsewhere): refresh it once, then retry.
  if (response.status === 403 && UNSAFE_METHODS.has(method) && !path.endsWith("/auth/login")) {
    const refreshed = await refreshCsrfToken();
    if (refreshed !== null && refreshed !== csrfToken) {
      csrfToken = refreshed;
      response = await send(method, path, options);
    }
  }

  if (response.status === 401 && !options.skipUnauthorizedHandler) {
    csrfToken = null;
    unauthorizedHandler?.();
  }
  if (!response.ok) throw await toApiError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

async function refreshCsrfToken(): Promise<string | null> {
  try {
    const response = await send("GET", "/api/auth/session", {});
    if (!response.ok) return null;
    const info = (await response.json()) as SessionInfo;
    return info.authenticated ? info.csrf_token : null;
  } catch {
    return null;
  }
}

export const api = {
  get: <T>(path: string, options?: RequestOptions) => apiRequest<T>("GET", path, options),
  post: <T>(path: string, options?: RequestOptions) => apiRequest<T>("POST", path, options),
  put: <T>(path: string, options?: RequestOptions) => apiRequest<T>("PUT", path, options),
  delete: <T>(path: string, options?: RequestOptions) => apiRequest<T>("DELETE", path, options),
};
