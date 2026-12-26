"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { memo, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useAuth } from "@/lib/auth";
import { api, ApiError } from "@/lib/api";
import { cx } from "@/components/ui";
import ChatMarkdown from "@/components/chat/Markdown";
import type { ChatFacilityCard } from "@/lib/types";
import Composer from "@/components/chat/Composer";
import VoiceExperience from "@/components/voice/VoiceExperience";
import { primeVoiceAudio } from "@/components/voice/voiceAudio";
import {
  StreamUnsupportedError,
  assistantStatus,
  deleteConversation,
  getConversation,
  isRawContentBlock,
  listConversations,
  normalizeAnswer,
  streamChat,
  type AssistantStatus,
  type ChatLanguage,
  type ChatReply,
  type ChatSource,
  type ConversationSummary,
} from "@/lib/chat";

function voiceErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    if (err.status === 503) {
      return "Sarvam voice is not configured on this server (SARVAM_API_KEY is missing).";
    }
    if (err.status === 502) {
      return err.message;
    }
    if (err.status === 413) {
      return "That recording is too large (max 8 MB). Try a shorter clip.";
    }
    if (err.status === 429) {
      return "Too many voice requests. Wait a moment and try again.";
    }
    return err.message || fallback;
  }
  return "Could not reach the voice server. Check your connection and try again.";
}

type UiMessage = {
  key: string;
  id?: string;
  role: "user" | "assistant";
  content: string;
  sources?: ChatSource[];
  cards?: ChatFacilityCard[];
  safety_flags?: string[];
  engine?: string;
  language?: ChatLanguage;
  created_at?: string | null;
  streaming?: boolean;
  error?: string | null;
};

type LanguageChoice = "auto" | ChatLanguage;

const PROMPTS: { title: string; hint: string; action: "send" | "reports"; value: string; icon: ReactNode }[] = [
  {
    title: "Find nearby hospitals",
    hint: "Hospitals and diagnostic centres around you",
    action: "send",
    value: "Which hospitals and diagnostic centres near Saket Nagar, Bhopal can do an MRI?",
    icon: (
      <svg viewBox="0 0 24 24" className="h-[17px] w-[17px]" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11Z" />
        <circle cx="12" cy="10" r="2.4" />
      </svg>
    ),
  },
  {
    title: "Estimate medical treatment costs",
    hint: "Published prices, with the source attached",
    action: "send",
    value: "What does an MRI brain plain cost in Bhopal?",
    icon: (
      <svg viewBox="0 0 24 24" className="h-[17px] w-[17px]" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="M6 3h12v18H6zM9 7h6M9 11h6M9 15h3" strokeLinecap="round" />
      </svg>
    ),
  },
  {
    title: "Understand my medical report",
    hint: "Read a lab report, with values and ranges",
    action: "reports",
    value: "",
    icon: (
      <svg viewBox="0 0 24 24" className="h-[17px] w-[17px]" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h4" strokeLinecap="round" />
      </svg>
    ),
  },
  {
    title: "Ask a general health question",
    hint: "Tests, preparation and which department to see",
    action: "send",
    value: "What is HbA1c and why is it tested?",
    icon: (
      <svg viewBox="0 0 24 24" className="h-[17px] w-[17px]" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="M12 3a6 6 0 0 1 3.6 10.8c-.7.5-1.1 1.3-1.1 2.2H9.5c0-.9-.4-1.7-1.1-2.2A6 6 0 0 1 12 3Z" />
        <path d="M10 19h4M10.5 21.5h3" strokeLinecap="round" />
      </svg>
    ),
  },
];

const LANGUAGE_LABELS: Record<LanguageChoice, string> = {
  auto: "Auto",
  en: "English",
  hi: "हिंदी",
  hinglish: "Hinglish",
};

function key() {
  return Math.random().toString(36).slice(2);
}

function timeLabel(value?: string | null) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
}

function relativeTime(value?: string | null) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const diff = Date.now() - date.getTime();
  const minute = 60_000;
  if (diff < minute) return "just now";
  if (diff < 60 * minute) return `${Math.floor(diff / minute)}m ago`;
  if (diff < 24 * 60 * minute) return `${Math.floor(diff / (60 * minute))}h ago`;
  if (diff < 7 * 24 * 60 * minute) return `${Math.floor(diff / (24 * 60 * minute))}d ago`;
  return date.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
}

function plainText(markdown: string) {
  return markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[#>*_~|-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export default function AssistantPage() {
  const router = useRouter();
  const { user } = useAuth();

  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversationTitle, setConversationTitle] = useState("New chat");
  const [history, setHistory] = useState<ConversationSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const [language, setLanguage] = useState<LanguageChoice>("auto");
  const [voiceConfigured, setVoiceConfigured] = useState<boolean | null>(null);
  const [recording, setRecording] = useState(false);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [speakingKey, setSpeakingKey] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [voiceModeOpen, setVoiceModeOpen] = useState(false);
  const [viewportHeight, setViewportHeight] = useState<number | null>(null);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const nearBottomRef = useRef(true);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const autoStopRef = useRef<number | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const refreshHistory = useCallback(async () => {
    try {
      const data = await listConversations();
      setHistory(data.conversations);
      setHistoryError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setHistory([]);
      } else {
        setHistoryError(err instanceof ApiError ? err.message : "Could not load chat history");
      }
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    assistantStatus().then(setStatus).catch(() => setStatus(null));
    api<{ configured: boolean; status: string }>("/voice/status", { auth: false })
      .then((data) => setVoiceConfigured(data.configured))
      .catch(() => setVoiceConfigured(null));
    refreshHistory();
  }, [refreshHistory]);

  useEffect(() => {
    // iOS Safari does not resize the layout viewport for the keyboard; track the visual one.
    const visual = window.visualViewport;
    if (!visual) return;
    const update = () => setViewportHeight(visual.height);
    update();
    visual.addEventListener("resize", update);
    return () => visual.removeEventListener("resize", update);
  }, []);

  useEffect(() => {
    if (!drawerOpen) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setDrawerOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  useEffect(() => {
    if (!audioRef.current) return;
    return () => {
      audioRef.current?.pause();
    };
  }, []);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "auto") => {
    const node = scrollRef.current;
    if (!node) return;
    node.scrollTo({ top: node.scrollHeight, behavior });
    nearBottomRef.current = true;
  }, []);

  const handleScroll = useCallback(() => {
    const node = scrollRef.current;
    if (!node) return;
    nearBottomRef.current = node.scrollHeight - node.scrollTop - node.clientHeight < 140;
  }, []);

  function startNewChat() {
    if (busy) return;
    setMessages([]);
    setConversationId(null);
    setConversationTitle("New chat");
    setInput("");
    setVoiceNote(null);
    setDrawerOpen(false);
    nearBottomRef.current = true;
  }

  async function openConversation(id: string) {
    if (busy) return;
    setDrawerOpen(false);
    try {
      const detail = await getConversation(id);
      setHistoryError(null);
      setDeletingId(null);
      setConversationId(detail.conversation_id);
      setConversationTitle(detail.title);
      setMessages(
        detail.messages.map((message) => ({
          key: `loaded-${message.id}`,
          id: message.id,
          role: message.role,
          content: normalizeAnswer(message.content),
          sources: message.sources,
          cards: message.cards,
          safety_flags: message.safety_flags,
          engine: message.engine,
          language: (detail.language as ChatLanguage) || "en",
          created_at: message.created_at,
        }))
      );
      requestAnimationFrame(() => scrollToBottom("auto"));
    } catch (err) {
      setHistoryError(err instanceof ApiError ? err.message : "Could not open that conversation");
    }
  }

  async function removeConversation(id: string) {
    try {
      await deleteConversation(id);
      setDeletingId(null);
      if (id === conversationId) startNewChat();
      await refreshHistory();
    } catch (err) {
      setHistoryError(err instanceof ApiError ? err.message : "Could not delete that conversation");
    }
  }

  function addVoiceExchange(userText: string, reply: ChatReply) {
    setConversationId(reply.conversation_id);
    if (conversationTitle === "New chat") setConversationTitle(userText.slice(0, 60));
    setMessages((prev) => [
      ...prev,
      {
        key: `u-${key()}`,
        role: "user",
        content: userText,
        created_at: new Date().toISOString(),
      },
      {
        key: `a-${key()}`,
        id: reply.message_id,
        role: "assistant",
        content: normalizeAnswer(reply.answer),
        sources: reply.sources,
        cards: reply.cards,
        safety_flags: reply.safety_flags,
        engine: reply.engine,
        language: reply.language,
        created_at: new Date().toISOString(),
      },
    ]);
    requestAnimationFrame(() => scrollToBottom("smooth"));
  }

  function patchMessage(messageKey: string, patch: Partial<UiMessage>) {
    setMessages((prev) => prev.map((message) => (message.key === messageKey ? { ...message, ...patch } : message)));
  }

  function appendDelta(messageKey: string, text: string) {
    setMessages((prev) =>
      prev.map((message) =>
        message.key === messageKey ? { ...message, content: message.content + text } : message
      )
    );
    if (nearBottomRef.current) scrollToBottom("auto");
  }

  async function send(rawText?: string, options: { regenerate?: boolean; replaceKey?: string } = {}) {
    const content = (rawText ?? input).trim();
    if (!content || busy) return;

    const regenerate = Boolean(options.regenerate);
    const replaceKey = options.replaceKey;

    if (!regenerate) {
      if (!rawText) setInput("");
      const userKey = `u-${key()}`;
      setMessages((prev) => [
        ...prev,
        { key: userKey, role: "user", content, created_at: new Date().toISOString() },
      ]);
    }

    const assistantKey = replaceKey || `a-${key()}`;
    if (replaceKey) {
      patchMessage(replaceKey, { content: "", streaming: true, error: null, sources: [], safety_flags: [] });
    } else {
      setMessages((prev) => [
        ...prev,
        { key: assistantKey, role: "assistant", content: "", streaming: true, created_at: new Date().toISOString() },
      ]);
    }

    setBusy(true);
    setVoiceNote(null);
    nearBottomRef.current = true;
    requestAnimationFrame(() => scrollToBottom("auto"));

    const payload = {
      message: content,
      language: language === "auto" ? null : (language as ChatLanguage),
      conversation_id: conversationId,
      regenerate: regenerate && Boolean(conversationId),
    };

    const applyReply = (reply: ChatReply) => {
      setConversationId(reply.conversation_id);
      if (conversationTitle === "New chat") setConversationTitle(content.slice(0, 60));
      patchMessage(assistantKey, {
        id: reply.message_id,
        content: normalizeAnswer(reply.answer),
        sources: reply.sources,
        cards: reply.cards,
        safety_flags: reply.safety_flags,
        engine: reply.engine,
        language: reply.language,
        streaming: false,
        error: null,
      });
    };

    try {
      await streamChat(payload, {
        onMeta: (meta) => {
          setConversationId(meta.conversation_id);
          patchMessage(assistantKey, { id: meta.message_id, engine: meta.engine, language: meta.language });
        },
        onDelta: (text) => appendDelta(assistantKey, text),
        onDone: (done) => {
          patchMessage(assistantKey, {
            id: done.message_id,
            content: normalizeAnswer(done.answer),
            sources: done.sources,
            cards: done.cards,
            safety_flags: done.safety_flags,
            engine: done.engine,
            language: done.language,
            streaming: false,
            error: null,
          });
        },
      });
      if (conversationTitle === "New chat") setConversationTitle(content.slice(0, 60));
    } catch (err) {
      if (err instanceof StreamUnsupportedError) {
        try {
          const reply = await api<ChatReply>("/assistant/chat", { method: "POST", body: payload });
          applyReply(reply);
        } catch (fallbackError) {
          patchMessage(assistantKey, {
            streaming: false,
            error:
              fallbackError instanceof ApiError
                ? fallbackError.message
                : "The assistant is unavailable right now.",
          });
        }
      } else {
        patchMessage(assistantKey, {
          streaming: false,
          error: err instanceof ApiError ? err.message : "Could not reach the assistant. Check your connection.",
        });
      }
    } finally {
      setBusy(false);
      if (nearBottomRef.current) scrollToBottom("smooth");
      refreshHistory();
    }
  }

  function regenerate(messageKey: string) {
    const index = messages.findIndex((message) => message.key === messageKey);
    if (index < 0) return;
    let userText = "";
    for (let i = index - 1; i >= 0; i -= 1) {
      if (messages[i].role === "user") {
        userText = messages[i].content;
        break;
      }
    }
    if (!userText) return;
    void send(userText, { regenerate: true, replaceKey: messageKey });
  }

  function retry(messageKey: string) {
    regenerate(messageKey);
  }

  async function copyMessage(message: UiMessage) {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopiedKey(message.key);
      setTimeout(() => setCopiedKey(null), 1500);
    } catch {
      setVoiceNote("Clipboard access was blocked by the browser.");
    }
  }

  async function speak(message: UiMessage) {
    if (speakingKey === message.key) {
      audioRef.current?.pause();
      setSpeakingKey(null);
      return;
    }
    audioRef.current?.pause();

    const text = plainText(message.content).slice(0, 1400);
    const speechLanguage = message.language === "hi" ? "hi" : "en";

    if (voiceConfigured === false) {
      setVoiceNote("Sarvam text-to-speech is not configured on this server. Text chat is still available.");
      return;
    }
    try {
      const data = await api<{ audio_base64: string; mime_type: string }>("/voice/synthesize", {
        method: "POST",
        body: { text, language: speechLanguage },
      });
      const audio = new Audio(`data:${data.mime_type};base64,${data.audio_base64}`);
      audioRef.current = audio;
      setSpeakingKey(message.key);
      setVoiceNote(null);
      audio.onended = () => setSpeakingKey(null);
      audio.onerror = () => {
        setSpeakingKey(null);
        setVoiceNote("Sarvam audio could not be played in this browser.");
      };
      await audio.play();
    } catch (err) {
      setSpeakingKey(null);
      setVoiceNote(voiceErrorMessage(err, "Sarvam playback failed."));
    }
  }

  async function toggleVoice() {
    if (recording) {
      if (autoStopRef.current) clearTimeout(autoStopRef.current);
      autoStopRef.current = null;
      recorderRef.current?.stop();
      setRecording(false);
      return;
    }
    setVoiceNote(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setVoiceNote("This browser cannot capture audio. Please type your question.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunksRef.current.push(event.data);
      };
      recorder.onstop = async () => {
        if (autoStopRef.current) clearTimeout(autoStopRef.current);
        autoStopRef.current = null;
        stream.getTracks().forEach((track) => track.stop());
        setRecording(false);
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        const extension = blob.type.includes("mp4")
          ? "m4a"
          : blob.type.includes("ogg")
          ? "ogg"
          : "webm";
        const form = new FormData();
        form.append("file", blob, `voice.${extension}`);
        const sttUrl =
          language && language !== "auto"
            ? `/voice/transcribe?language=${encodeURIComponent(language)}`
            : "/voice/transcribe";
        try {
          const result = await api<{ transcript: string }>(sttUrl, { method: "POST", body: form });
          if (result.transcript) {
            setVoiceNote(null);
            setInput(result.transcript);
            await send(result.transcript);
            setInput("");
          } else {
            setVoiceNote("Nothing was recognised. Please try again or type.");
          }
        } catch (err) {
          setVoiceNote(`${voiceErrorMessage(err, "Voice transcription failed.")} Please type your question.`);
        }
      };
      recorder.start();
      recorderRef.current = recorder;
      setRecording(true);
      if (autoStopRef.current) clearTimeout(autoStopRef.current);
      // Sarvam's synchronous STT accepts at most 30 seconds per request.
      autoStopRef.current = window.setTimeout(() => {
        setVoiceNote("Recording stopped at the 30-second Sarvam limit.");
        if (recorder.state === "recording") recorder.stop();
      }, 30_000);
    } catch {
      setVoiceNote("Microphone permission was declined. You can still type.");
      setRecording(false);
    }
  }

  const lastAssistantKey = [...messages].reverse().find((message) => message.role === "assistant")?.key;
  const activeTitle = conversationTitle === "New chat" ? "New chat" : conversationTitle;
  const statusLabel = status?.llm?.configured
    ? "AI + verified records"
    : "Verified records";

  return (
    <div
      className="flex h-[100dvh] overflow-hidden bg-canvas text-ink"
      style={viewportHeight ? { height: `${viewportHeight}px` } : undefined}
    >
      {/* Desktop history rail */}
      <aside className="hidden w-[280px] shrink-0 flex-col overflow-hidden border-r border-line bg-surface md:flex">
        <SidebarContent
          history={history}
          loading={historyLoading}
          error={historyError}
          activeId={conversationId}
          deletingId={deletingId}
          busy={busy}
          onNewChat={startNewChat}
          onOpen={openConversation}
          onAskDelete={setDeletingId}
          onDelete={removeConversation}
          onRetry={refreshHistory}
          userName={user?.full_name}
          userEmail={user?.email}
        />
      </aside>

      {/* Mobile drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 md:hidden" role="dialog" aria-modal="true" aria-label="Chat history">
          <button
            type="button"
            aria-label="Close chat history"
            onClick={() => setDrawerOpen(false)}
            className="absolute inset-0 bg-ink/25"
          />
          <div className="absolute inset-y-0 left-0 flex w-[86%] max-w-[320px] flex-col border-r border-line bg-surface shadow-lift">
            <button
              type="button"
              onClick={() => setDrawerOpen(false)}
              aria-label="Close chat history"
              className="absolute right-2 top-2 z-10 inline-flex h-11 w-11 items-center justify-center rounded-lg text-muted hover:bg-canvas hover:text-ink"
            >
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8">
                <path d="M6 6l12 12M18 6 6 18" strokeLinecap="round" />
              </svg>
            </button>
            <SidebarContent
              history={history}
              loading={historyLoading}
              error={historyError}
              activeId={conversationId}
              deletingId={deletingId}
              busy={busy}
              onNewChat={startNewChat}
              onOpen={openConversation}
              onAskDelete={setDeletingId}
              onDelete={removeConversation}
              onRetry={refreshHistory}
              userName={user?.full_name}
              userEmail={user?.email}
            />
          </div>
        </div>
      )}

      <div className="clinical-wash flex min-w-0 flex-1 flex-col">
        <header className="glass-bar sticky top-0 z-20 flex h-16 shrink-0 items-center gap-2 border-b px-3 md:px-5">
          <Link
            href="/app"
            aria-label="Back to PulseLine home"
            className="inline-flex h-11 w-11 items-center justify-center rounded-lg text-muted hover:bg-canvas hover:text-ink focus-ring md:hidden"
          >
            <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden>
              <path d="M4 11 12 4l8 7v9H4v-9Zm5 9v-5h6v5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </Link>
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            aria-label="Open chat history"
            className="inline-flex h-11 w-11 items-center justify-center rounded-lg text-muted transition-colors hover:bg-surface hover:text-ink focus-ring md:hidden"
          >
            <svg viewBox="0 0 24 24" className="h-[19px] w-[19px]" fill="none" stroke="currentColor" strokeWidth="1.7">
              <path d="M4 7h16M4 12h16M4 17h16" strokeLinecap="round" />
            </svg>
          </button>

          <div className="flex min-w-0 flex-1 items-center gap-2.5">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-accent text-white md:hidden">
              <PulseIcon className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <p className="truncate text-[14px] font-semibold leading-tight tracking-[-0.02em] text-ink">
                <span className="md:hidden">PulseLine</span>
                <span className="hidden md:inline">{activeTitle}</span>
              </p>
              <p className="truncate text-[10.5px] text-muted md:hidden">{activeTitle}</p>
              <p className="hidden text-[11px] text-muted md:block">Answers grounded in PulseLine records · Bhopal · never a diagnosis</p>
            </div>
          </div>

          <div className="ml-auto flex shrink-0 items-center gap-1.5">
            <span
              className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1.5 text-[10.5px] font-semibold text-muted sm:inline-flex"
              title={
                status?.llm?.configured
                  ? `AI (${status.llm.model || "configured"}) + PulseLine verified sources`
                  : "No LLM key on this server: answers are grounded in verified records and labelled as a fallback"
              }
            >
              <span
                className={cx(
                  "h-1.5 w-1.5 rounded-full",
                  status?.llm?.configured ? "bg-accent" : "bg-gold"
                )}
              />
              {statusLabel}
            </span>

            <button
              type="button"
              onClick={() => {
                primeVoiceAudio();
                setVoiceModeOpen(true);
              }}
              disabled={busy}
              aria-label="Open full-screen voice conversation"
              title="Voice mode — live captions and spoken answers"
              className="inline-flex h-10 items-center gap-2 rounded-xl border border-accent/20 bg-accent-soft px-3 text-[12px] font-semibold text-accent-deep transition-colors hover:bg-[#d7efe9] focus-ring"
            >
              <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
                <path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1" />
                <circle cx="12" cy="12" r="3.2" />
              </svg>
              <span className="hidden sm:inline">Voice</span>
            </button>

            <label className="sr-only" htmlFor="chat-language">
              Reply language
            </label>
            <select
              id="chat-language"
              value={language}
              onChange={(event) => setLanguage(event.target.value as LanguageChoice)}
              className="h-10 max-w-[108px] rounded-xl border border-line bg-surface px-2.5 text-[16px] font-medium text-muted outline-none focus-ring md:text-[12px]"
            >
              {(Object.keys(LANGUAGE_LABELS) as LanguageChoice[]).map((code) => (
                <option key={code} value={code}>
                  {LANGUAGE_LABELS[code]}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={startNewChat}
              disabled={busy}
              aria-label="Start a new chat"
              className="inline-flex h-10 items-center gap-1.5 rounded-xl border border-line bg-surface px-3 text-[12px] font-semibold text-ink transition-colors hover:bg-canvas disabled:opacity-50 md:hidden"
            >
              <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8">
                <path d="M12 5v14M5 12h14" strokeLinecap="round" />
              </svg>
              New
            </button>
          </div>
        </header>

        <main
          ref={scrollRef}
          onScroll={handleScroll}
          className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
          role="log"
          aria-busy={busy}
          aria-label="Conversation"
        >
          {messages.length === 0 ? (
            <Welcome
              onPrompt={(prompt) => {
                if (prompt.action === "reports") router.push("/app/reports");
                else void send(prompt.value);
              }}
            />
          ) : (
            <div className="mx-auto w-full max-w-[820px] space-y-6 px-4 py-6 md:px-6">
              {messages.map((message) =>
                message.role === "user" ? (
                  <UserMessage key={message.key} message={message} />
                ) : (
                  <AssistantMessage
                    key={message.key}
                    message={message}
                    isLast={message.key === lastAssistantKey}
                    busy={busy}
                    speaking={speakingKey === message.key}
                    copied={copiedKey === message.key}
                    onCopy={() => copyMessage(message)}
                    onSpeak={() => speak(message)}
                    onRegenerate={() => regenerate(message.key)}
                    onRetry={() => retry(message.key)}
                  />
                )
              )}
              <div className="h-2" />
            </div>
          )}
        </main>

        {voiceNote && (
          <p className="border-t border-line/50 bg-canvas px-4 pt-2 text-center text-[11px] leading-relaxed text-muted">
            {voiceNote}
          </p>
        )}

        <Composer
          value={input}
          onChange={setInput}
          onSend={() => void send()}
          busy={busy}
          recording={recording}
          onToggleVoice={() => void toggleVoice()}
          onOpenLiveVoice={() => {
            // Unlock the shared <audio> element inside this tap, before the overlay mounts.
            void primeVoiceAudio();
            setVoiceModeOpen(true);
          }}
          voiceConfigured={voiceConfigured}
          onOpenReports={() => router.push("/app/reports")}
          placeholder={messages.length === 0 ? "Ask anything about care, costs or reports…" : "Message PulseLine…"}
        />
      </div>

      {voiceModeOpen && (
        <VoiceExperience
          open={voiceModeOpen}
          onClose={() => {
            setVoiceModeOpen(false);
            void refreshHistory();
          }}
          language={language}
          conversationId={conversationId}
          onConversationId={setConversationId}
          onExchange={addVoiceExchange}
          voiceConfigured={voiceConfigured}
        />
      )}
    </div>
  );
}

function PulseIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 12h4l2-5 3 10 2-5h7" />
    </svg>
  );
}

function SidebarContent({
  history,
  loading,
  error,
  activeId,
  deletingId,
  busy,
  onNewChat,
  onOpen,
  onAskDelete,
  onDelete,
  onRetry,
  userName,
  userEmail,
}: {
  history: ConversationSummary[];
  loading: boolean;
  error: string | null;
  activeId: string | null;
  deletingId: string | null;
  busy: boolean;
  onNewChat: () => void;
  onOpen: (id: string) => void;
  onAskDelete: (id: string | null) => void;
  onDelete: (id: string) => void;
  onRetry: () => void;
  userName?: string;
  userEmail?: string;
}) {
  return (
    <div className="flex h-full min-h-0 flex-col bg-surface">
      <div className="flex h-16 shrink-0 items-center px-4">
        <Link href="/app" className="inline-flex items-center gap-2.5 rounded-lg focus-ring">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-white">
            <PulseIcon className="h-4 w-4" />
          </span>
          <span>
            <span className="block font-display text-[16px] font-semibold leading-tight tracking-[-0.02em] text-ink">
              PulseLine
            </span>
            <span className="block text-[10px] font-medium uppercase tracking-[0.12em] text-muted">Assistant</span>
          </span>
        </Link>
      </div>

      <div className="px-3">
        <button
          type="button"
          onClick={onNewChat}
          disabled={busy}
          className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-lg bg-accent text-[13px] font-semibold text-white transition-colors hover:bg-accent-deep disabled:opacity-50 focus-ring"
        >
          <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={2} aria-hidden>
            <path d="M12 5v14M5 12h14" strokeLinecap="round" />
          </svg>
          New chat
        </button>
      </div>

      <div className="mt-4 flex-1 overflow-y-auto px-2 pb-4 scroll-soft">
        <div className="mb-1.5 flex items-center justify-between px-2">
          <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[#8ba0a3]">Recent chats</p>
          {history.length > 0 && <span className="text-[10px] text-muted">{history.length}</span>}
        </div>

        {error && (
          <div className="mx-1 mb-2 rounded-lg border border-alert/25 bg-alert-soft px-2.5 py-2">
            <p className="text-[11px] leading-snug text-[#8f1b27]">{error}</p>
            <button type="button" onClick={onRetry} className="mt-1 text-[11px] font-semibold text-alert underline underline-offset-2">
              Retry
            </button>
          </div>
        )}

        {loading ? (
          <div className="space-y-1 px-1 pt-1">
            {[0, 1, 2].map((row) => (
              <div key={row} className="h-12 animate-pulse-soft rounded-lg bg-line/60" />
            ))}
          </div>
        ) : history.length === 0 ? (
          <div className="mx-1 rounded-lg border border-dashed border-line px-3 py-4">
            <p className="text-[11.5px] leading-relaxed text-muted">
              No conversations yet. Ask about a test, a hospital or a report to start one.
            </p>
          </div>
        ) : (
          <ul className="space-y-0.5">
            {history.map((conversation) => {
              const active = conversation.id === activeId;
              return (
                <li key={conversation.id} className="group relative">
                  {deletingId === conversation.id ? (
                    <div className="rounded-lg border border-alert/25 bg-alert-soft px-2.5 py-2">
                      <p className="text-[11.5px] leading-snug text-[#8f1b27]">Delete this chat?</p>
                      <div className="mt-2 flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => onDelete(conversation.id)}
                          className="rounded-md bg-alert px-2.5 py-1 text-[10.5px] font-semibold text-white"
                        >
                          Delete
                        </button>
                        <button
                          type="button"
                          onClick={() => onAskDelete(null)}
                          className="rounded-md border border-line bg-surface px-2.5 py-1 text-[10.5px] text-muted"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => onOpen(conversation.id)}
                        disabled={busy}
                        aria-current={active ? "true" : undefined}
                        className={cx(
                          "w-full rounded-lg px-2.5 py-2 pr-8 text-left transition-colors focus-ring",
                          active ? "bg-accent-soft" : "hover:bg-canvas"
                        )}
                      >
                        <p className={cx("truncate text-[12.5px] font-medium leading-snug", active ? "text-accent-deep" : "text-ink")}>
                          {conversation.title || "Untitled chat"}
                        </p>
                        <p className="mt-0.5 truncate text-[10.5px] text-muted">
                          {relativeTime(conversation.updated_at)}
                          {conversation.message_count ? ` · ${conversation.message_count} messages` : ""}
                        </p>
                      </button>
                      <button
                        type="button"
                        onClick={() => onAskDelete(conversation.id)}
                        aria-label={`Delete conversation ${conversation.title}`}
                        className="absolute right-1 top-1 inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted opacity-100 transition-opacity hover:bg-alert-soft hover:text-alert focus-visible:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                      >
                        <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth={1.7} aria-hidden>
                          <path d="M4 7h16M9 7V5h6v2M6 7l1 13h10l1-13M10 11v6M14 11v6" strokeLinecap="round" />
                        </svg>
                      </button>
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div className="border-t border-line p-3">
        <Link
          href="/app"
          className="mb-2 flex min-h-[36px] items-center gap-2 rounded-lg px-2 text-[12px] font-medium text-muted transition-colors hover:bg-canvas hover:text-ink focus-ring"
        >
          <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={1.7} aria-hidden>
            <path d="M4 12h16M4 12l6-6M4 12l6 6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          Back to app
        </Link>
        <Link href="/app/profile" className="flex items-center gap-2.5 rounded-lg px-2 py-1.5 hover:bg-canvas focus-ring">
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent-soft text-[11px] font-bold text-accent-deep">
            {(userName || "P").slice(0, 1).toUpperCase()}
          </span>
          <div className="min-w-0">
            <p className="truncate text-[11.5px] font-semibold text-ink">{userName || "Signed in"}</p>
            <p className="truncate text-[10px] text-muted">{userEmail}</p>
          </div>
        </Link>
      </div>
    </div>
  );
}

function Welcome({ onPrompt }: { onPrompt: (prompt: (typeof PROMPTS)[number]) => void }) {
  return (
    <div className="mx-auto flex min-h-full w-full max-w-[820px] flex-col justify-center px-4 py-8 sm:px-6">
      <div className="glass-panel rounded-3xl p-5 sm:p-7">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-mint/30 bg-mint-soft px-2.5 py-1 text-[10.5px] font-semibold text-[#0f5f42]">
          <span className="h-1.5 w-1.5 rounded-full bg-mint" aria-hidden />
          Grounded in PulseLine records
        </span>
        <h1 className="mt-3.5 max-w-[560px] font-display text-[25px] font-semibold leading-[1.18] tracking-[-0.025em] text-ink sm:text-[31px]">
          Ask about care, costs or a medical report.
        </h1>
        <p className="mt-2 max-w-[540px] text-[13.5px] leading-relaxed text-muted">
          Prices come from the verified pricing engine; facilities and directions come from the national
          directory. When there is no evidence, the assistant says so instead of guessing — and it never
          diagnoses you.
        </p>
        <div className="mt-4 flex flex-wrap gap-1.5">
          {["Hindi · English · Hinglish", "Every price has a source", "No diagnosis or prescription"].map((item) => (
            <span key={item} className="rounded-full border border-line bg-canvas px-2.5 py-1 text-[10.5px] font-medium text-muted">
              {item}
            </span>
          ))}
        </div>
      </div>

      <div className="mt-4 grid w-full gap-2.5 sm:grid-cols-2">
        {PROMPTS.map((prompt) => (
          <button
            key={prompt.title}
            type="button"
            onClick={() => onPrompt(prompt)}
            className="glass-tile group flex min-h-[76px] items-start gap-3 rounded-2xl px-3.5 py-3 text-left transition-all hover:border-accent/40 hover:shadow-[0_18px_36px_-28px_rgba(8,127,140,0.7)] focus-ring"
          >
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-mint-soft text-accent-deep">
              {prompt.icon}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-[13px] font-semibold leading-snug text-ink">{prompt.title}</span>
              <span className="mt-0.5 block text-[11.5px] leading-relaxed text-muted">{prompt.hint}</span>
            </span>
            <span aria-hidden className="mt-2 text-[13px] text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-accent">
              →
            </span>
          </button>
        ))}
      </div>

      <p className="mt-5 text-center text-[11px] leading-relaxed text-muted">
        हिंदी, English और Hinglish में पूछ सकते हैं · Answers are labelled when evidence is thin
      </p>
    </div>
  );
}

function pricedCount(cards: ChatFacilityCard[]) {
  return cards.filter((card) => card.price_nature !== "no_price_data" && card.amount_text).length;
}

const UserMessage = memo(function UserMessage({ message }: { message: UiMessage }) {
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="max-w-[86%] rounded-2xl rounded-br-md bg-accent px-4 py-2.5">
        <p className="whitespace-pre-wrap break-words text-[14.5px] leading-[1.6] text-white">{message.content}</p>
      </div>
      {message.created_at && (
        <span className="pr-1 text-[10px] text-muted/80">{timeLabel(message.created_at)}</span>
      )}
    </div>
  );
});

const AssistantMessage = memo(function AssistantMessage({
  message,
  isLast,
  busy,
  speaking,
  copied,
  onCopy,
  onSpeak,
  onRegenerate,
  onRetry,
}: {
  message: UiMessage;
  isLast: boolean;
  busy: boolean;
  speaking: boolean;
  copied: boolean;
  onCopy: () => void;
  onSpeak: () => void;
  onRegenerate: () => void;
  onRetry: () => void;
}) {
  const emergency = message.safety_flags?.includes("emergency_escalation");
  const refused = message.safety_flags?.includes("refused_diagnosis_or_prescription");
  // A lagging backend may still stream a serialised block; keep the typing state until the
  // final (normalised) answer arrives instead of showing the dict.
  const showTyping = message.streaming && (!message.content || isRawContentBlock(message.content));

  return (
    <div className="group flex gap-3">
      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent-deep">
        <PulseIcon className="h-4 w-4" />
      </div>

      <div className="min-w-0 flex-1">
        {emergency && (
          <span className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-alert/25 bg-alert-soft px-2.5 py-0.5 text-[10.5px] font-medium text-alert">
            <span className="h-1.5 w-1.5 rounded-full bg-alert" />
            Emergency guidance
          </span>
        )}
        {refused && !emergency && (
          <span className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-gold/30 bg-gold-soft px-2.5 py-0.5 text-[10.5px] font-medium text-[#8a4b05]">
            No diagnosis or prescription
          </span>
        )}

        {!message.streaming && message.content && message.engine && (
          <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-canvas px-2.5 py-1 text-[9.5px] font-bold uppercase tracking-[0.1em] text-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-mint" />
              {message.engine.includes("pricing") || message.engine.includes("cost")
                ? "From PulseLine price records"
                : message.engine.includes("grounded")
                ? "From PulseLine knowledge base"
                : "Grounded in PulseLine data"}
            </span>
          </div>
        )}

        {showTyping ? (
          <div className="flex h-7 items-center gap-1.5" aria-label="PulseLine is typing">
            {[0, 1, 2].map((dot) => (
              <span
                key={dot}
                className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-muted"
                style={{ animationDelay: `${dot * 160}ms` }}
              />
            ))}
          </div>
        ) : (
          <div className={cx(message.streaming && "cursor-default")}>
            <ChatMarkdown content={message.content} />
            {message.streaming && !showTyping && (
              <span className="ml-0.5 inline-block h-4 w-[2px] translate-y-0.5 animate-pulse-soft rounded bg-accent" />
            )}
          </div>
        )}

        {!message.streaming && message.cards && message.cards.length > 0 && (
          <div className="mt-3">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-0.5">
              <span className="inline-flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.12em] text-muted">
                <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 text-accent" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <path d="M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11Z" />
                  <circle cx="12" cy="10" r="2.4" />
                </svg>
                Facilities, prices &amp; directions
              </span>
              <span className="text-[10.5px] text-muted">
                {message.cards.length} listed
                {pricedCount(message.cards) > 0 && ` · ${pricedCount(message.cards)} with a published price`}
              </span>
            </div>

            <ul className="grid gap-2 sm:grid-cols-2">
              {message.cards.map((card, index) => {
                const lowest = Boolean(card.is_lowest);
                return (
                  <li
                    key={`${card.name}-${index}`}
                    className={cx(
                      "glass-tile relative flex min-w-0 flex-col gap-1.5 rounded-2xl px-3 py-2.5",
                      lowest && "glass-tile-lowest"
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-[12.5px] font-semibold text-ink">{card.name}</p>
                        <p className="mt-0.5 truncate text-[10.5px] text-muted">
                          {[card.locality, card.city, card.state].filter(Boolean).join(", ") ||
                            "Location not published"}
                        </p>
                      </div>
                      <span
                        className={cx(
                          "shrink-0 rounded-full border px-1.5 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.08em]",
                          card.price_nature === "verified_price"
                            ? "border-mint/30 bg-mint-soft text-[#0d6b4f]"
                            : card.price_nature === "modelled_estimate"
                            ? "border-gold/30 bg-gold-soft text-[#8a4b05]"
                            : "border-line bg-white/70 text-muted"
                        )}
                      >
                        {card.price_nature === "verified_price"
                          ? "published"
                          : card.price_nature === "modelled_estimate"
                          ? "modelled"
                          : "no price"}
                      </span>
                    </div>

                    <div className="flex items-baseline gap-1.5">
                      <span className="tabular text-[17px] font-semibold leading-none tracking-[-0.01em] text-ink">
                        {card.amount_text || "Price not published"}
                      </span>
                      {lowest && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-accent px-1.5 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.08em] text-white">
                          <span className="h-1 w-1 rounded-full bg-white" />
                          lowest
                        </span>
                      )}
                    </div>

                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
                      {card.phone && (
                        <a
                          href={`tel:${card.phone.replace(/\s/g, "")}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-line/80 bg-white/70 px-2 py-1 text-[10.5px] font-medium text-ink/80 transition-colors hover:border-accent/30 hover:text-accent"
                        >
                          <svg viewBox="0 0 24 24" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="1.9">
                            <path d="M5 4h3.4l1.6 4-2 1.4a11 11 0 0 0 5.6 5.6l1.4-2 4 1.6V19a1.6 1.6 0 0 1-1.8 1.6A15.4 15.4 0 0 1 3.4 5.8 1.6 1.6 0 0 1 5 4Z" strokeLinejoin="round" />
                          </svg>
                          {card.phone}
                        </a>
                      )}
                      {card.directions_url && (
                        <a
                          href={card.directions_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded-lg bg-accent/95 px-2.5 py-1 text-[10.5px] font-semibold text-white transition-colors hover:bg-accent-deep"
                        >
                          Directions
                          <svg viewBox="0 0 24 24" className="h-2.5 w-2.5" fill="none" stroke="currentColor" strokeWidth="2.4">
                            <path d="M7 17 17 7M9 7h8v8" strokeLinecap="round" strokeLinejoin="round" />
                          </svg>
                        </a>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {message.error && (
          <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-alert/20 bg-alert-soft/70 px-3.5 py-2.5 text-[12px] text-alert">
            <span>{message.error}</span>
            <button
              type="button"
              onClick={onRetry}
              disabled={busy}
              className="inline-flex items-center gap-1 rounded-md border border-alert/25 bg-surface px-2 py-0.5 text-[11px] font-medium text-alert disabled:opacity-50"
            >
              <svg viewBox="0 0 24 24" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M4 4v6h6M20 20v-6h-6" strokeLinecap="round" strokeLinejoin="round" />
                <path d="M20 9a8 8 0 0 0-14-4M4 15a8 8 0 0 0 14 4" strokeLinecap="round" />
              </svg>
              Retry
            </button>
          </div>
        )}

        {message.sources && message.sources.length > 0 && (
          <details className="glass-panel mt-3 rounded-2xl px-3 py-2.5 text-[11.5px] open:pb-3">
            <summary className="cursor-pointer list-none select-none marker:hidden">
              <span className="inline-flex flex-wrap items-center gap-1.5 text-muted hover:text-ink">
                <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.7">
                  <path d="M4 5h7v14H4zM13 5h7v14h-7z" />
                </svg>
                <span className="font-semibold text-ink/80">
                  {message.sources.length} source{message.sources.length > 1 ? "s" : ""}
                </span>
                {message.engine?.includes("pricing") || message.engine?.includes("cost") ? (
                  <span>· the price above comes from these records</span>
                ) : (
                  <span>· PulseLine records</span>
                )}
              </span>
            </summary>
            <ul className="mt-2 space-y-1.5 border-t border-line/70 pt-2">
              {message.sources.map((source, index) => (
                <li
                  key={`${source.title}-${index}`}
                  className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-white/70 bg-white/55 px-2 py-1.5"
                >
                  {source.source_url ? (
                    <a
                      href={source.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="min-w-0 flex-1 truncate font-medium text-accent underline decoration-accent/25 underline-offset-2 hover:decoration-accent"
                    >
                      {source.title}
                    </a>
                  ) : (
                    <span className="min-w-0 flex-1 truncate font-medium text-ink">{source.title}</span>
                  )}
                  {source.verification_status && (
                    <span
                      className={cx(
                        "shrink-0 rounded-full border px-1.5 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.08em]",
                        source.verification_status === "verified_price" ||
                          source.verification_status === "government_reference_rate"
                          ? "border-mint/30 bg-mint-soft text-[#0d6b4f]"
                          : "border-line bg-canvas text-muted"
                      )}
                    >
                      {source.verification_status.replaceAll("_", " ")}
                    </span>
                  )}
                  {typeof source.score === "number" && (
                    <span className="shrink-0 text-[10px] text-muted">
                      {Math.round(source.score * 100)}% match
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </details>
        )}

        {!message.streaming && message.content && (
          <div className="mt-2 flex flex-wrap items-center gap-0.5 text-[11px] text-muted">
            <ActionButton label={copied ? "Copied" : "Copy"} onClick={onCopy} active={copied}>
              <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.7">
                <rect x="9" y="9" width="11" height="11" rx="2" />
                <path d="M5 15V5a2 2 0 0 1 2-2h8" strokeLinecap="round" />
              </svg>
            </ActionButton>

            <ActionButton label={speaking ? "Stop" : "Listen"} onClick={onSpeak} active={speaking}>
              <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.7">
                <path d="M4 9v6h4l5 4V5L8 9H4Z" />
                <path d="M16 8.5a5 5 0 0 1 0 7" strokeLinecap="round" />
              </svg>
            </ActionButton>

            {isLast && (
              <ActionButton label="Regenerate" onClick={onRegenerate} disabled={busy}>
                <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.7">
                  <path d="M4 4v6h6M20 20v-6h-6" strokeLinecap="round" strokeLinejoin="round" />
                  <path d="M20 9a8 8 0 0 0-14-4M4 15a8 8 0 0 0 14 4" strokeLinecap="round" />
                </svg>
              </ActionButton>
            )}

            {message.created_at && (
              <span className="ml-auto pl-2 text-[10px] text-muted/80">{timeLabel(message.created_at)}</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
});

function ActionButton({
  label,
  onClick,
  active,
  disabled,
  children,
}: {
  label: string;
  onClick: () => void;
  active?: boolean;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      className={cx(
        "inline-flex items-center gap-1 rounded-md px-1.5 py-1 transition-colors focus-ring disabled:opacity-40",
        active ? "text-accent" : "hover:bg-surface hover:text-ink"
      )}
    >
      {children}
      <span className="hidden sm:inline">{label}</span>
    </button>
  );
}
