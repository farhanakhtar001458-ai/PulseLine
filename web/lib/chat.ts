import { api, ApiError, getTokens } from "./api";
import type { ChatFacilityCard } from "./types";

export type ChatSource = {
  title: string;
  slug?: string;
  source_url?: string | null;
  source_note?: string | null;
  retriever?: string;
  score?: number;
  /** Price evidence: the amount this record supports, when the source is a price record. */
  amount?: number | null;
  verification_status?: string;
  last_verified_at?: string | null;
};

export type ChatLanguage = "en" | "hi" | "hinglish";

export type ChatReply = {
  conversation_id: string;
  message_id: string;
  answer: string;
  sources: ChatSource[];
  safety_flags: string[];
  engine: string;
  language: ChatLanguage;
  disclaimer: string;
  cards?: ChatFacilityCard[];
};

export type ConversationSummary = {
  id: string;
  title: string;
  language: string;
  message_count: number;
  preview: string;
  created_at: string | null;
  updated_at: string | null;
};

export type ConversationMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources: ChatSource[];
  cards?: ChatFacilityCard[];
  safety_flags: string[];
  engine: string;
  created_at: string | null;
};

export type ConversationDetail = {
  conversation_id: string;
  title: string;
  language: string;
  messages: ConversationMessage[];
};

export type AssistantStatus = {
  llm: { configured: boolean; status: string; model?: string; framework?: string };
  retrieval: string;
  guardrails: string[];
};

function extractBlockText(value: unknown): string | null {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) {
    const parts = value
      .map(extractBlockText)
      .filter((part): part is string => Boolean(part && part.trim()));
    return parts.length ? parts.join("\n\n") : null;
  }
  if (value && typeof value === "object") {
    const block = value as Record<string, unknown>;
    if (block.thought || block.type === "thinking" || block.type === "thought") return null;
    if (typeof block.text === "string") return block.text;
    if (block.content !== undefined) return extractBlockText(block.content);
  }
  return null;
}

function unescapePython(value: string) {
  return value
    .replace(/\\n/g, "\n")
    .replace(/\\r/g, "\r")
    .replace(/\\t/g, "\t")
    .replace(/\\'/g, "'")
    .replace(/\\"/g, '"')
    .replace(/\\\\/g, "\\");
}

/** True while a legacy backend is streaming a serialised content block instead of text. */
export function isRawContentBlock(content: string) {
  return (
    /^\s*\{\s*['"]type['"]\s*:/.test(content) ||
    /^\s*\[\s*\{\s*['"]type['"]\s*:/.test(content)
  );
}

/** Strip markdown/formatting for speech synthesis and compact voice bubbles. */
export function plainText(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[#>*_~|-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Defensive display normaliser.
 *
 * The backend now flattens Gemini 3 content blocks, but deployments can lag behind the web
 * client. If an answer (live or from history) arrives as `{'type': 'text', 'text': '…',
 * 'extras': {'signature': '…'}}` or as the JSON equivalent, show only the text.
 */
export function normalizeAnswer(content: string): string {
  const trimmed = content?.trim() ?? "";
  if (!trimmed.startsWith("{") && !trimmed.startsWith("[")) return content;
  const text = trimmed;

  try {
    const extracted = extractBlockText(JSON.parse(text));
    if (extracted && extracted.trim()) return extracted.trim();
  } catch {
    /* Python repr below */
  }

  const leading = /^\{['"]type['"]\s*:\s*['"]text['"]\s*,\s*['"]text['"]\s*:\s*(['"])([\s\S]*?)\1\s*,\s*['"]extras['"]\s*:/.exec(text);
  if (leading) return unescapePython(leading[2]).trim();

  const generic = /['"]text['"]\s*:\s*(['"])([\s\S]*?)\1\s*,\s*['"]extras['"]\s*:/.exec(text);
  if (generic) return unescapePython(generic[2]).trim();

  return content;
}

export async function listConversations() {
  return api<{ conversations: ConversationSummary[]; count: number }>("/assistant/conversations");
}

export async function getConversation(id: string) {
  return api<ConversationDetail>(`/assistant/conversations/${id}`);
}

export async function deleteConversation(id: string) {
  return api<void>(`/assistant/conversations/${id}`, { method: "DELETE" });
}

export async function assistantStatus() {
  return api<AssistantStatus>("/assistant/status", { auth: false });
}

export type StreamHandlers = {
  onMeta?: (data: { conversation_id: string; message_id: string; engine: string; language: ChatLanguage }) => void;
  onDelta?: (text: string) => void;
  onDone?: (data: ChatReply & { stream?: string }) => void;
};

export class StreamUnsupportedError extends Error {}

/**
 * POST /assistant/chat/stream and parse server-sent events.
 *
 * The backend runs the same guarded pipeline as /chat (pricing engine, emergency rules,
 * retrieval, Gemini when configured) and then delivers the produced answer as deltas.
 * If a deployment does not expose the streaming route we throw StreamUnsupportedError so
 * the caller can fall back to the original non-streaming contract.
 */
export async function streamChat(
  payload: { message: string; language: ChatLanguage | null; conversation_id: string | null; regenerate?: boolean },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const tokens = getTokens();
  const response = await fetch("/api/v1/assistant/chat/stream", {
    method: "POST",
    headers: {
      Accept: "text/event-stream",
      "Content-Type": "application/json",
      ...(tokens?.access_token ? { Authorization: `Bearer ${tokens.access_token}` } : {}),
    },
    body: JSON.stringify(payload),
    cache: "no-store",
    signal,
  });

  if (response.status === 404 || response.status === 405 || response.status === 501) {
    throw new StreamUnsupportedError("Streaming endpoint unavailable");
  }
  if (!response.ok || !response.body) {
    let message = `The assistant could not answer (${response.status}).`;
    try {
      const data = await response.json();
      if (data?.error?.message) message = data.error.message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, { code: "chat_failed", message });
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const raw = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf("\n\n");

      const eventMatch = /^event:\s*(.+)$/m.exec(raw);
      const dataText = raw
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      if (!eventMatch || !dataText) continue;

      let data: unknown;
      try {
        data = JSON.parse(dataText);
      } catch {
        continue;
      }
      if (eventMatch[1] === "meta") handlers.onMeta?.(data as Parameters<NonNullable<StreamHandlers["onMeta"]>>[0]);
      else if (eventMatch[1] === "delta") {
        const delta = data as { text?: string };
        if (delta.text) handlers.onDelta?.(delta.text);
      } else if (eventMatch[1] === "done") handlers.onDone?.(data as ChatReply);
    }
  }
}
