export type ApiErrorShape = { code: string; message: string; details?: Record<string, unknown> };

export class ApiError extends Error {
  code: string;
  details: Record<string, unknown>;
  status: number;

  constructor(status: number, shape: ApiErrorShape) {
    super(shape.message);
    this.status = status;
    this.code = shape.code;
    this.details = shape.details || {};
  }
}

const TOKEN_KEY = "pulseline.tokens";

export type Tokens = { access_token: string; refresh_token: string; expires_in: number };

export function getTokens(): Tokens | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(TOKEN_KEY);
    return raw ? (JSON.parse(raw) as Tokens) : null;
  } catch {
    return null;
  }
}

export function setTokens(tokens: Tokens | null) {
  if (typeof window === "undefined") return;
  if (tokens) window.localStorage.setItem(TOKEN_KEY, JSON.stringify(tokens));
  else window.localStorage.removeItem(TOKEN_KEY);
}

type Options = Omit<RequestInit, "body"> & { body?: unknown; auth?: boolean };

const RETRYABLE_STATUS = new Set([502, 503, 504]);
const RETRYABLE_METHODS = new Set(["GET", "HEAD"]);

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * Render's free instance can be asleep when the reports page opens. Vercel's rewrite then
 * returns a 502 HTML page, which used to become the cryptic "unexpected response" message.
 * Only idempotent requests are retried; an upload must never be duplicated automatically.
 */
async function fetchWithRetry(input: RequestInfo | URL, init: RequestInit): Promise<Response> {
  const method = (init.method || "GET").toUpperCase();
  const attempts = RETRYABLE_METHODS.has(method) ? 3 : 1;
  let lastError: unknown = null;

  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const controller = new AbortController();
    const timeout = method === "GET" ? setTimeout(() => controller.abort(), 15_000) : null;
    try {
      const response = await fetch(input, { ...init, signal: init.signal ?? controller.signal });
      if (!RETRYABLE_STATUS.has(response.status) || attempt === attempts - 1) return response;
      if (typeof navigator !== "undefined" && navigator.onLine === false) return response;
    } catch (error) {
      lastError = error;
      if (attempt === attempts - 1) throw error;
    } finally {
      if (timeout) clearTimeout(timeout);
    }
    await sleep(attempt === 0 ? 1200 : 3000);
  }
  throw lastError instanceof Error ? lastError : new Error("The backend did not respond");
}

function friendlyUnexpectedMessage(status: number): string {
  if (status === 502 || status === 503 || status === 504) {
    return "PulseLine's backend is starting up or temporarily unavailable. Please retry in a few seconds.";
  }
  if (status === 413) return "That file is too large for the server. Please use a file under 10 MB.";
  return `The server returned an unexpected response (${status}).`;
}

let refreshInFlight: Promise<Tokens | null> | null = null;

async function refreshTokensOnce(): Promise<Tokens | null> {
  if (refreshInFlight) return refreshInFlight;
  const existing = getTokens();
  if (!existing?.refresh_token) return null;
  refreshInFlight = (async () => {
    try {
      const response = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: existing.refresh_token }),
        cache: "no-store",
      });
      if (!response.ok) {
        setTokens(null);
        return null;
      }
      const next = (await response.json()) as Tokens;
      setTokens(next);
      return next;
    } catch {
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

export async function api<T>(path: string, options: Options = {}, _retried = false): Promise<T> {
  const { body, auth = true, headers, ...rest } = options;
  const finalHeaders: Record<string, string> = {
    Accept: "application/json",
    ...(headers as Record<string, string>),
  };
  if (body !== undefined && !(body instanceof FormData)) {
    finalHeaders["Content-Type"] = "application/json";
  }
  if (auth) {
    const tokens = getTokens();
    if (tokens?.access_token) finalHeaders.Authorization = `Bearer ${tokens.access_token}`;
  }

  let response: Response;
  try {
    response = await fetchWithRetry(`/api/v1${path}`, {
      ...rest,
      headers: finalHeaders,
      body:
        body === undefined
          ? undefined
          : body instanceof FormData
          ? body
          : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, {
      code: "network_error",
      message: "Could not reach PulseLine. Check your connection and retry.",
    });
  }

  if (response.status === 401 && auth && !_retried && !path.startsWith("/auth/")) {
    const refreshed = await refreshTokensOnce();
    if (refreshed) return api<T>(path, options, true);
  }

  if (response.status === 204) return undefined as T;

  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    if (!response.ok) {
      throw new ApiError(response.status, {
        code: RETRYABLE_STATUS.has(response.status) ? "backend_unavailable" : "unexpected_response",
        message: friendlyUnexpectedMessage(response.status),
      });
    }
    return (await response.blob()) as unknown as T;
  }

  const data = await response.json();
  if (!response.ok) {
    const shape: ApiErrorShape =
      data?.error ??
      { code: "request_failed", message: data?.detail ? String(data.detail) : "Request failed" };
    throw new ApiError(response.status, shape);
  }
  return data as T;
}

export async function downloadFile(path: string, filename: string, _retried = false): Promise<void> {
  const tokens = getTokens();
  const response = await fetch(`/api/v1${path}`, {
    headers: tokens?.access_token ? { Authorization: `Bearer ${tokens.access_token}` } : {},
  });
  if (response.status === 401 && !_retried) {
    const refreshed = await refreshTokensOnce();
    if (refreshed) return downloadFile(path, filename, true);
  }
  if (!response.ok) {
    let message = `Download failed (${response.status}).`;
    try {
      const data = await response.json();
      if (data?.error?.message) message = String(data.error.message);
    } catch {
      /* non-JSON body */
    }
    throw new ApiError(response.status, { code: "download_failed", message });
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
