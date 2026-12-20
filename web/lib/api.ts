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

export async function api<T>(path: string, options: Options = {}): Promise<T> {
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

  const response = await fetch(`/api/v1${path}`, {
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

  if (response.status === 204) return undefined as T;

  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    if (!response.ok) {
      throw new ApiError(response.status, {
        code: "unexpected_response",
        message: `The server returned an unexpected response (${response.status}).`,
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

export async function downloadFile(path: string, filename: string) {
  const tokens = getTokens();
  const response = await fetch(`/api/v1${path}`, {
    headers: tokens?.access_token ? { Authorization: `Bearer ${tokens.access_token}` } : {},
  });
  if (!response.ok) throw new ApiError(response.status, { code: "download_failed", message: "Download failed" });
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}
