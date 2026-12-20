"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, Button, Card, DataNote, ErrorNote, SectionHeading, Textarea, cx } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { ChatReply } from "@/lib/types";

type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: ChatReply["sources"];
  safety_flags?: string[];
  engine?: string;
};

const QUICK_PROMPTS = [
  "MRI brain plain ka kharcha kitna hai Bhopal mein?",
  "How should I prepare for a CT scan with contrast?",
  "Which specialist should I see for knee pain?",
  "मुझे थायरॉइड की जाँच के बारे में बताइए",
  "What is HbA1c?",
];

const FLAG_LABELS: Record<string, string> = {
  emergency_escalation: "Emergency escalated",
  refused_diagnosis_or_prescription: "Diagnosis/prescription refused",
  pricing_from_verified_records: "Answer from price records",
  llm_not_configured: "Grounded fallback (no LLM key)",
  llm_unavailable_fallback: "LLM unavailable — grounded fallback",
  llm_grounded_answer: "LLM grounded in sources",
  no_verified_context: "No verified context",
  out_of_scope: "Outside healthcare scope",
};

export default function AssistantPage() {
  const [messages, setMessages] = useState<Message[]>([
    {
      id: "welcome",
      role: "assistant",
      content:
        "Namaste. I can help you understand which department to consult, what a test involves, and what it costs in Bhopal from our verified price records. I cannot diagnose you or prescribe medicines.\n\nआप हिंदी, English या Hinglish में पूछ सकते हैं।",
      engine: "system",
    },
  ]);
  const [input, setInput] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [language, setLanguage] = useState<"auto" | "en" | "hi" | "hinglish">("auto");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [voiceStatus, setVoiceStatus] = useState<{ configured: boolean; status: string } | null>(null);
  const [recording, setRecording] = useState(false);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [speaking, setSpeaking] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    api<{ configured: boolean; status: string }>("/voice/status", { auth: false })
      .then(setVoiceStatus)
      .catch(() => setVoiceStatus(null));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, busy]);

  async function send(text?: string) {
    const content = (text ?? input).trim();
    if (!content || busy) return;
    setInput("");
    setError(null);
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", content }]);
    setBusy(true);
    try {
      const reply = await api<ChatReply>("/assistant/chat", {
        method: "POST",
        body: {
          message: content,
          language: language === "auto" ? null : language,
          conversation_id: conversationId,
        },
      });
      setConversationId(reply.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          id: reply.message_id,
          role: "assistant",
          content: reply.answer,
          sources: reply.sources,
          safety_flags: reply.safety_flags,
          engine: reply.engine,
        },
      ]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The assistant is unavailable right now.");
    } finally {
      setBusy(false);
    }
  }

  async function recordAndTranscribe() {
    setVoiceNote(null);
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setVoiceNote("This browser does not support microphone capture. Type your question instead.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (event) => event.data.size && chunksRef.current.push(event.data);
      recorder.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop());
        setRecording(false);
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        const form = new FormData();
        form.append("file", blob, "voice.webm");
        try {
          const result = await api<{ transcript: string }>("/voice/transcribe", { method: "POST", body: form });
          if (result.transcript) {
            setInput(result.transcript);
            await send(result.transcript);
          } else {
            setVoiceNote("Nothing was recognised. Please try again or type your question.");
          }
        } catch (err) {
          if (err instanceof ApiError && err.status === 503) {
            setVoiceNote(
              "Server-side Sarvam voice is not configured on this deployment. Use browser dictation below, or type your question."
            );
          } else {
            setVoiceNote("Voice transcription failed. Please type your question.");
          }
        }
      };
      recorder.start();
      recorderRef.current = recorder;
      setRecording(true);
    } catch {
      setVoiceNote("Microphone permission was declined. You can still type your question.");
      setRecording(false);
    }
  }

  function startBrowserDictation() {
    const Recognition =
      (window as unknown as { SpeechRecognition?: new () => any; webkitSpeechRecognition?: new () => any })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => any }).webkitSpeechRecognition;
    if (!Recognition) {
      setVoiceNote("This browser has no built-in speech recognition. Type your question instead.");
      return;
    }
    const recognition = new Recognition();
    recognition.lang = language === "hi" ? "hi-IN" : "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event: any) => {
      const transcript = event.results?.[0]?.[0]?.transcript;
      if (transcript) {
        setInput(transcript);
        void send(transcript);
      }
    };
    recognition.onerror = () => setVoiceNote("Browser dictation could not complete. Please type instead.");
    recognition.start();
    setVoiceNote("Listening with browser dictation…");
  }

  function speak(text: string) {
    if (!window.speechSynthesis) {
      setVoiceNote("Speech playback is not supported by this browser.");
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text.slice(0, 1200));
    utterance.lang = language === "hi" ? "hi-IN" : "en-IN";
    utterance.onstart = () => setSpeaking(true);
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utterance);
  }

  return (
    <div className="space-y-5">
      <SectionHeading
        eyebrow="AI assistant"
        title="Ask about care, tests and costs"
        description="Answers come from curated documents and the verified pricing engine. Emergencies are escalated to 108/112 before any model is called."
        action={
          <div className="flex items-center gap-2">
            <select
              value={language}
              onChange={(event) => setLanguage(event.target.value as typeof language)}
              className="h-9 rounded-lg border border-line bg-surface px-2.5 text-[12px] text-ink focus-ring"
              aria-label="Reply language"
            >
              <option value="auto">Auto language</option>
              <option value="en">English</option>
              <option value="hi">हिंदी</option>
              <option value="hinglish">Hinglish</option>
            </select>
            <Badge tone={voiceStatus?.configured ? "accent" : "gold"}>
              {voiceStatus?.configured ? "Sarvam voice" : "Browser voice"}
            </Badge>
          </div>
        }
      />

      <div className="grid gap-5 lg:grid-cols-[1.6fr_1fr]">
        <Card className="flex min-h-[560px] flex-col overflow-hidden">
          <div className="flex-1 space-y-4 overflow-y-auto p-5">
            {messages.map((message) => (
              <div key={message.id} className={cx("flex", message.role === "user" ? "justify-end" : "justify-start")}>
                <div
                  className={cx(
                    "max-w-[86%] rounded-xl px-3.5 py-2.5 text-[13px] leading-relaxed",
                    message.role === "user"
                      ? "bg-ink text-white"
                      : "border border-line bg-canvas/70 text-ink"
                  )}
                >
                  <p className="whitespace-pre-wrap">{message.content}</p>

                  {message.safety_flags && message.safety_flags.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {message.safety_flags.map((flag) => (
                        <Badge
                          key={flag}
                          tone={flag === "emergency_escalation" ? "alert" : "neutral"}
                        >
                          {FLAG_LABELS[flag] || flag.replaceAll("_", " ")}
                        </Badge>
                      ))}
                    </div>
                  )}

                  {message.sources && message.sources.length > 0 && (
                    <div className="mt-2 border-t border-line/70 pt-2">
                      <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-muted">Sources</p>
                      <ul className="mt-1 space-y-0.5">
                        {message.sources.map((source, index) => (
                          <li key={`${source.title}-${index}`} className="text-[11px] text-muted">
                            {source.source_url ? (
                              <a href={source.source_url} target="_blank" rel="noreferrer"
                                 className="text-accent hover:underline">
                                {source.title}
                              </a>
                            ) : (
                              source.title
                            )}
                            {source.verification_status ? ` · ${source.verification_status.replaceAll("_", " ")}` : ""}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {message.role === "assistant" && message.engine && message.engine !== "system" && (
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <span className="text-[10px] uppercase tracking-[0.08em] text-muted">{message.engine}</span>
                      <button onClick={() => speak(message.content)}
                              className="text-[11px] text-accent hover:underline">
                        {speaking ? "Playing…" : "Play aloud"}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}
            {busy && (
              <div className="flex items-center gap-2 text-[12px] text-muted">
                <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-accent" />
                Checking verified sources…
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <div className="border-t border-line p-3">
            <div className="mb-2 flex flex-wrap gap-1.5">
              {QUICK_PROMPTS.map((prompt) => (
                <button key={prompt} onClick={() => send(prompt)} disabled={busy}
                        className="rounded-full border border-line px-2.5 py-1 text-[11px] text-muted transition-colors hover:border-accent/30 hover:text-ink disabled:opacity-50">
                  {prompt}
                </button>
              ))}
            </div>
            <div className="flex items-end gap-2">
              <Textarea
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void send();
                  }
                }}
                placeholder="Type in Hindi, English or Hinglish…"
                className="min-h-[44px] flex-1"
                aria-label="Your question"
              />
              <div className="flex flex-col gap-1">
                <Button onClick={() => send()} disabled={busy || !input.trim()} className="h-9">
                  Send
                </Button>
                <button
                  onClick={recordAndTranscribe}
                  className={cx(
                    "inline-flex h-8 items-center justify-center gap-1 rounded-lg border px-2 text-[11px]",
                    recording ? "border-alert/40 bg-alert-soft text-alert" : "border-line text-muted hover:text-ink"
                  )}
                  type="button"
                  aria-pressed={recording}
                >
                  <span className={cx("h-1.5 w-1.5 rounded-full", recording ? "animate-pulse-soft bg-alert" : "bg-accent")} />
                  {recording ? "Stop" : "Voice"}
                </button>
              </div>
            </div>
            <div className="mt-2 flex items-center justify-between">
              <button onClick={startBrowserDictation} className="text-[11px] text-accent hover:underline">
                Use browser dictation
              </button>
              {speaking && (
                <button onClick={() => { window.speechSynthesis?.cancel(); setSpeaking(false); }}
                        className="text-[11px] text-muted hover:text-ink">
                  Stop audio
                </button>
              )}
            </div>
            <ErrorNote message={error} />
            {voiceNote && <p className="mt-2 text-[11px] leading-relaxed text-muted">{voiceNote}</p>}
          </div>
        </Card>

        <div className="space-y-4">
          <Card className="border-alert/25 bg-alert-soft/40 p-4">
            <p className="text-[12px] font-semibold text-alert">Emergency first</p>
            <p className="mt-1.5 text-[12px] leading-relaxed text-[#5c2a1c]">
              Chest pain, breathlessness, unconsciousness, heavy bleeding or stroke signs: call 108 or 112 and
              go to the nearest emergency department. The assistant stops and escalates for these messages.
            </p>
          </Card>

          <Card className="p-4">
            <p className="text-[12px] font-semibold text-ink">Guardrails in force</p>
            <ul className="mt-2 space-y-1.5 text-[11.5px] leading-relaxed text-muted">
              <li>No diagnosis, no prescriptions, no dosages.</li>
              <li>Prices only from the pricing engine, never generated by a model.</li>
              <li>Source references attached to every knowledge answer.</li>
              <li>Honest refusal when nothing verified matches.</li>
            </ul>
          </Card>

          <Card className="p-4">
            <p className="text-[12px] font-semibold text-ink">Voice modes</p>
            <p className="mt-1.5 text-[11.5px] leading-relaxed text-muted">
              {voiceStatus?.configured
                ? "Sarvam Saaras transcription is active. Recordings are sent to your own server, which calls Sarvam — the API key never reaches the browser."
                : "Sarvam keys are not configured, so the server returns an explicit 503 and this page falls back to browser dictation and speech synthesis. Text input always works."}
            </p>
          </Card>

          <DataNote>
            Replies are navigation guidance only. For a medical decision, consult a qualified clinician.
          </DataNote>
        </div>
      </div>
    </div>
  );
}
