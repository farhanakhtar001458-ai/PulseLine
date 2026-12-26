import Constants from "expo-constants";
import * as SecureStore from "expo-secure-store";

/**
 * The mobile client talks to the FastAPI backend. No provider API keys are ever
 * bundled here: Gemini, Sarvam, Maps and FCM credentials live on the server only.
 */
const configuredBase =
  (Constants.expoConfig?.extra as { apiBaseUrl?: string } | undefined)?.apiBaseUrl ||
  "http://10.0.2.2:8000";

export const API_BASE = configuredBase.replace(/\/$/, "");
const TOKEN_KEY = "pulseline_tokens";

export type Tokens = { access_token: string; refresh_token: string; expires_in: number };

export async function saveTokens(tokens: Tokens | null) {
  if (tokens) await SecureStore.setItemAsync(TOKEN_KEY, JSON.stringify(tokens));
  else await SecureStore.deleteItemAsync(TOKEN_KEY);
}

export async function loadTokens(): Promise<Tokens | null> {
  const raw = await SecureStore.getItemAsync(TOKEN_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Tokens;
  } catch {
    return null;
  }
}

export class MobileApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function refreshTokensOnce(): Promise<Tokens | null> {
  const existing = await loadTokens();
  if (!existing?.refresh_token) return null;
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: existing.refresh_token }),
    });
    if (!res.ok) {
      await saveTokens(null);
      return null;
    }
    const next = (await res.json()) as Tokens;
    await saveTokens(next);
    return next;
  } catch {
    return null;
  }
}

async function request<T>(
  path: string,
  options: { method?: string; body?: unknown; auth?: boolean; _retried?: boolean } = {}
): Promise<T> {
  const { method = "GET", body, auth = true, _retried = false } = options;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined && !(body instanceof FormData)) headers["Content-Type"] = "application/json";
  if (auth) {
    const tokens = await loadTokens();
    if (tokens) headers.Authorization = `Bearer ${tokens.access_token}`;
  }
  const response = await fetch(`${API_BASE}/api/v1${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  });
  if (response.status === 401 && auth && !_retried) {
    const refreshed = await refreshTokensOnce();
    if (refreshed) return request<T>(path, { ...options, _retried: true });
  }
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    throw new MobileApiError(
      response.status,
      "unexpected_response",
      response.status >= 500
        ? "PulseLine server is temporarily unavailable. Please try again."
        : `Unexpected response (${response.status}).`
    );
  }
  const data = await response.json();
  if (!response.ok) {
    const error = data?.error ?? { code: "request_failed", message: "Request failed" };
    throw new MobileApiError(response.status, error.code, error.message);
  }
  return data as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ user: User; tokens: Tokens }>("/auth/login", { method: "POST", body: { email, password }, auth: false }),
  register: (payload: { email: string; password: string; full_name: string; preferred_language?: string }) =>
    request<{ user: User; tokens: Tokens }>("/auth/register", {
      method: "POST",
      body: { ...payload, consent_terms: true },
      auth: false,
    }),
  me: () => request<User>("/auth/me"),
  catalog: () => request<Catalog>("/costs/catalog", { auth: false }),
  estimate: (payload: Record<string, unknown>) =>
    request<Estimate>("/costs/estimate", { method: "POST", body: payload, auth: false }),
  nearby: (locality: string) =>
    request<{ results: Provider[]; note: string }>(
      `/hospitals/nearby?locality=${encodeURIComponent(locality)}&radius_km=15`,
      { auth: false }
    ),
  emergency: () =>
    request<{
      facilities: Provider[];
      guidance: { numbers: { label: string; number: string; note: string }[]; steps: string[]; limits: string[] };
      availability_disclaimer: string;
    }>("/emergency/nearby?locality=Saket%20Nagar&radius_km=20", { auth: false }),
  chat: (message: string, language?: string, conversationId?: string | null) =>
    request<ChatReply>("/assistant/chat", {
      method: "POST",
      body: { message, language: language ?? null, conversation_id: conversationId ?? null },
    }),
  plans: () => request<{ plans: Plan[] }>("/plans"),
  createPlan: (title: string, budget: number | null) =>
    request<Plan>("/plans", { method: "POST", body: { title, budget } }),
  addPlanItem: (planId: string, item: Record<string, unknown>) =>
    request<Plan>(`/plans/${planId}/items`, { method: "POST", body: item }),
  expenses: () => request<{ expenses: Expense[]; totals: { actual: number; estimated: number } }>("/expenses"),
  addExpense: (payload: Record<string, unknown>) => request<Expense>("/expenses", { method: "POST", body: payload }),
  voiceStatus: () => request<{ configured: boolean; status: string }>("/voice/status", { auth: false }),
  synthesize: (text: string, language: string) =>
    request<{ audio_base64: string; mime_type: string }>("/voice/synthesize", { method: "POST", body: { text, language } }),
};

export type User = { id: string; email: string; full_name: string; role: string; preferred_language: string };
export type Service = { key: string; name: string; category: string; body_part: string; protocol: string; contrast: boolean };
export type Catalog = { categories: string[]; services: Service[]; locations: string[] };
export type ProviderPrice = {
  provider_name: string; price: number; source_url: string; source_type: string;
  verification_status: string; last_verified_at: string; locality: string | null;
};
export type Estimate = {
  status: string;
  service?: Service;
  estimate: { minimum: number; expected: number; maximum: number } | null;
  confidence?: string;
  confidence_level?: string;
  confidence_basis?: string[];
  providers: ProviderPrice[];
  available_provider_prices?: ProviderPrice[];
  comparability_warnings?: string[];
  disclaimer?: string;
  insufficient_data_reason?: string;
  message?: string;
};
export type Provider = {
  id: string; name: string; provider_type: string; locality: string | null; address: string | null;
  distance_km: number | null; listing_status: string; phone: string | null; directions_url: string;
};
export type ChatReply = {
  conversation_id: string; message_id: string; answer: string;
  sources: { title: string; source_url?: string | null }[];
  safety_flags: string[]; engine: string; language: string;
};
export type Plan = {
  id: string; title: string; budget: number | null;
  totals: { estimated: number; actual: number; remaining: number | null; progress_percent: number | null };
  items: { id: string; title: string; estimated_cost: number | null; actual_cost: number | null; status: string }[];
};
export type Expense = { id: string; label: string; amount: number; kind: string };
