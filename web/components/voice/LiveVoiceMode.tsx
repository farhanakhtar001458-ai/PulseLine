"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { normalizeAnswer, plainText, type ChatLanguage, type ChatReply } from "@/lib/chat";

type Phase = "idle" | "requesting" | "listening" | "thinking" | "speaking" | "paused" | "error";

type Turn = { id: string; role: "user" | "assistant"; text: string };

type Props = {
  open: boolean;
  onClose: () => void;
  language: ChatLanguage | "auto";
  conversationId: string | null;
  onConversationId: (id: string) => void;
  onExchange: (userText: string, reply: ChatReply) => void;
  voiceConfigured: boolean | null;
  onUseServer: () => void;
};

type RecognitionResultLike = {
  isFinal: boolean;
  0: { transcript: string };
};

type RecognitionEventLike = {
  resultIndex: number;
  results: { length: number; [index: number]: RecognitionResultLike };
};

type RecognitionErrorLike = { error?: string };

type RecognitionLike = {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  maxAlternatives: number;
  onresult: ((event: RecognitionEventLike) => void) | null;
  onerror: ((event: RecognitionErrorLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};

type RecognitionCtor = new () => RecognitionLike;

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: RecognitionCtor;
    webkitSpeechRecognition?: RecognitionCtor;
  };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

export function liveVoiceSupported() {
  return Boolean(recognitionCtor());
}

const SILENT_WAV =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";

const PHASE_LABEL: Record<Phase, string> = {
  idle: "Ready when you are",
  requesting: "Starting live captions…",
  listening: "Listening — speak naturally",
  thinking: "Checking PulseLine records…",
  speaking: "Speaking — tap the orb to interrupt",
  paused: "Tap the orb to continue",
  error: "Microphone or live captions unavailable",
};

function turnId() {
  return Math.random().toString(36).slice(2);
}

export default function LiveVoiceMode({
  open,
  onClose,
  language,
  conversationId,
  onConversationId,
  onExchange,
  voiceConfigured,
  onUseServer,
}: Props) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [interim, setInterim] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [sessionActive, setSessionActive] = useState(false);
  const [needsTap, setNeedsTap] = useState(false);

  const phaseRef = useRef<Phase>("idle");
  const aliveRef = useRef(false);
  const busyRef = useRef(false);
  const recognizingRef = useRef(false);
  const recognitionRef = useRef<RecognitionLike | null>(null);
  const restartTimerRef = useRef<number | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const playbackTokenRef = useRef(0);

  const conversationIdRef = useRef(conversationId);
  const languageRef = useRef<ChatLanguage | "auto">(language);
  const onConversationIdRef = useRef(onConversationId);
  const onExchangeRef = useRef(onExchange);
  const onCloseRef = useRef(onClose);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);

  function updatePhase(next: Phase) {
    phaseRef.current = next;
    setPhase(next);
  }

  useEffect(() => {
    conversationIdRef.current = conversationId;
  }, [conversationId]);
  useEffect(() => {
    languageRef.current = language;
  }, [language]);
  useEffect(() => {
    onConversationIdRef.current = onConversationId;
  }, [onConversationId]);
  useEffect(() => {
    onExchangeRef.current = onExchange;
  }, [onExchange]);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, interim, note]);

  function addTurn(role: Turn["role"], text: string) {
    setTurns((prev) => [...prev, { id: turnId(), role, text }]);
  }

  function clearRestart() {
    if (restartTimerRef.current !== null) {
      window.clearTimeout(restartTimerRef.current);
      restartTimerRef.current = null;
    }
  }

  function stopPlayback() {
    playbackTokenRef.current += 1;
    const audio = audioRef.current;
    if (audio) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    setNeedsTap(false);
  }

  function scheduleRestart(delay = 300) {
    clearRestart();
    restartTimerRef.current = window.setTimeout(() => {
      void beginRecognition();
    }, delay);
  }

  function stopRecognition() {
    const recognition = recognitionRef.current;
    recognizingRef.current = false;
    if (recognition) {
      try {
        recognition.stop();
      } catch {
        // already stopped
      }
    }
  }

  function abortRecognition() {
    const recognition = recognitionRef.current;
    recognizingRef.current = false;
    if (recognition) {
      try {
        recognition.abort();
      } catch {
        // already stopped
      }
    }
  }

  async function unlockAudio() {
    const audio = audioRef.current;
    if (!audio) return;
    try {
      audio.muted = true;
      audio.src = SILENT_WAV;
      await audio.play();
      audio.pause();
      audio.currentTime = 0;
      audio.muted = false;
    } catch {
      audio.muted = false;
    }
  }

  function stopSession(close: boolean) {
    aliveRef.current = false;
    busyRef.current = false;
    clearRestart();
    stopRecognition();
    abortRecognition();
    stopPlayback();
    recognitionRef.current = null;
    recognizingRef.current = false;
    setSessionActive(false);
    setInterim("");
    updatePhase("idle");
    if (close) onCloseRef.current();
  }

  function ensureRecognition() {
    if (recognitionRef.current) return recognitionRef.current;
    const Ctor = recognitionCtor();
    if (!Ctor) {
      setNote("This browser does not support live speech recognition. Switch to PulseLine voice.");
      updatePhase("error");
      return null;
    }
    const recognition = new Ctor();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    recognition.lang = languageRef.current === "hi" ? "hi-IN" : "en-IN";
    recognition.onresult = (event) => {
      let finalText = "";
      let interimText = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        if (result.isFinal) finalText += result[0]?.transcript || "";
        else interimText += result[0]?.transcript || "";
      }
      setInterim(interimText.trim());
      const clean = finalText.trim();
      if (clean) {
        setInterim("");
        void handleFinalTranscript(clean);
      }
    };
    recognition.onerror = (event) => {
      const code = event.error || "";
      if (code === "aborted" || code === "no-speech") return;
      if (code === "not-allowed" || code === "service-not-allowed") {
        aliveRef.current = false;
        setNote("Microphone permission was declined. Allow microphone access in the browser and try again.");
        updatePhase("error");
        return;
      }
      if (code === "network") {
        setNote("Live captions need an internet connection. You can switch to PulseLine voice or type instead.");
        return;
      }
      setNote("Live captioning stopped. Tap the orb to continue, or switch to PulseLine voice.");
    };
    recognition.onend = () => {
      recognizingRef.current = false;
      if (aliveRef.current && !busyRef.current && phaseRef.current === "listening") {
        scheduleRestart(260);
      }
    };
    recognitionRef.current = recognition;
    return recognition;
  }

  async function beginRecognition() {
    if (!aliveRef.current || busyRef.current) return;
    if (phaseRef.current === "speaking" || phaseRef.current === "thinking") return;
    const recognition = ensureRecognition();
    if (!recognition) return;
    if (recognizingRef.current) return;
    try {
      recognition.lang = languageRef.current === "hi" ? "hi-IN" : "en-IN";
      recognition.start();
      recognizingRef.current = true;
      updatePhase("listening");
    } catch {
      // Some browsers throw if start() is called twice. A later onend will restart.
      recognizingRef.current = false;
      if (phaseRef.current === "requesting") {
        setNote("Could not start live captions. Check microphone permission, or switch to PulseLine voice.");
        updatePhase("error");
      }
    }
  }

  async function startSession() {
    if (aliveRef.current) return;
    setNote(null);
    setTurns([]);
    setInterim("");
    setNeedsTap(false);
    updatePhase("requesting");
    await unlockAudio();
    aliveRef.current = true;
    setSessionActive(true);
    await beginRecognition();
  }

  async function handleFinalTranscript(text: string) {
    if (busyRef.current || !aliveRef.current) return;
    busyRef.current = true;
    clearRestart();
    stopRecognition();
    addTurn("user", text);
    updatePhase("thinking");
    try {
      const reply = await api<ChatReply>("/assistant/chat", {
        method: "POST",
        body: {
          message: text,
          language: languageRef.current === "auto" ? null : languageRef.current,
          conversation_id: conversationIdRef.current,
          voice_mode: true,
        },
      });
      conversationIdRef.current = reply.conversation_id;
      onConversationIdRef.current(reply.conversation_id);
      const answer = normalizeAnswer(reply.answer);
      addTurn("assistant", answer);
      onExchangeRef.current(text, reply);
      await speakAnswer(answer, reply.language);
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.status === 503
            ? "Voice answers are not configured on the server. Text chat still works."
            : err.message
          : "Could not reach the assistant. Check your connection and try again.";
      setNote(message);
      busyRef.current = false;
      updatePhase("listening");
      scheduleRestart(600);
    }
  }

  async function speakAnswer(answer: string, replyLanguage: ChatLanguage) {
    const text = plainText(answer).slice(0, 1200).trim();
    if (!text || voiceConfigured === false) {
      busyRef.current = false;
      updatePhase("listening");
      scheduleRestart(700);
      return;
    }
    const token = ++playbackTokenRef.current;
    updatePhase("speaking");
    setNeedsTap(false);
    try {
      const data = await api<{ audio_base64: string; mime_type: string }>("/voice/synthesize", {
        method: "POST",
        body: { text, language: replyLanguage },
      });
      if (token !== playbackTokenRef.current || !aliveRef.current) return;
      const audio = audioRef.current;
      if (!audio) {
        busyRef.current = false;
        updatePhase("listening");
        scheduleRestart(500);
        return;
      }
      audio.src = `data:${data.mime_type};base64,${data.audio_base64}`;
      audio.onended = () => {
        if (token !== playbackTokenRef.current || !aliveRef.current) return;
        busyRef.current = false;
        updatePhase("listening");
        scheduleRestart(400);
      };
      audio.onerror = () => {
        if (token !== playbackTokenRef.current || !aliveRef.current) return;
        busyRef.current = false;
        setNote("The answer is ready as text, but this browser could not play the spoken audio.");
        updatePhase("listening");
        scheduleRestart(600);
      };
      try {
        await audio.play();
      } catch {
        busyRef.current = false;
        setNeedsTap(true);
        setNote("Chrome blocked audio playback. Tap “Play answer” to hear it — you can keep talking after that.");
        updatePhase("paused");
      }
    } catch (err) {
      if (!aliveRef.current) return;
      setNote(
        err instanceof ApiError && err.status === 503
          ? "Sarvam text-to-speech is not configured. The answer is available as text."
          : "Spoken audio failed. The answer is still available as text."
      );
      busyRef.current = false;
      updatePhase("listening");
      scheduleRestart(700);
    }
  }

  async function playPausedAnswer() {
    const audio = audioRef.current;
    if (!audio?.src) return;
    try {
      await audio.play();
      setNeedsTap(false);
      setNote(null);
      updatePhase("speaking");
      audio.onended = () => {
        busyRef.current = false;
        updatePhase("listening");
        scheduleRestart(400);
      };
    } catch {
      setNote("Audio could not start. Check your phone's media volume and try again.");
    }
  }

  function interrupt() {
    if (!aliveRef.current) return;
    stopPlayback();
    busyRef.current = false;
    updatePhase("listening");
    scheduleRestart(120);
  }

  function onOrbClick() {
    if (!sessionActive) {
      void startSession();
      return;
    }
    if (phase === "speaking" || phase === "paused") {
      interrupt();
      return;
    }
    if (phase === "listening") {
      setNote("Live captions are listening. Pause for a moment and your words will be sent automatically.");
      return;
    }
    if (phase === "error") {
      setNote(null);
      updatePhase("idle");
      stopSession(false);
      void startSession();
    }
  }

  function endSession() {
    stopSession(true);
  }

  useEffect(() => {
    if (!open) {
      if (aliveRef.current) stopSession(false);
      setTurns([]);
      setInterim("");
      setNote(null);
      setNeedsTap(false);
      updatePhase("idle");
    }
    return () => {
      if (aliveRef.current) stopSession(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  if (!open) return null;

  const orbClass =
    phase === "speaking"
      ? "voice-orb voice-orb-speaking"
      : phase === "listening"
      ? "voice-orb voice-orb-listening"
      : phase === "thinking" || phase === "requesting"
      ? "voice-orb voice-orb-thinking"
      : "voice-orb";

  return (
    <div className="fixed inset-0 z-[70] flex flex-col overflow-hidden bg-[#070B1A] text-white">
      <div className="pointer-events-none absolute inset-0 aurora-mesh opacity-70" />
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_18%,rgba(129,140,248,0.20),transparent_38%),radial-gradient(circle_at_15%_85%,rgba(56,189,248,0.10),transparent_45%)]" />

      <header className="relative z-10 flex items-center justify-between px-4 pb-2 pt-[max(1rem,env(safe-area-inset-top))] sm:px-6">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/10">
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
              <path d="M3 12h3l2-5 3 10 2-5h8" />
            </svg>
          </span>
          <div>
            <p className="text-[13.5px] font-semibold leading-tight">PulseLine Live</p>
            <p className="text-[10.5px] text-white/55">Real-time captions · browser speech</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="hidden items-center gap-1.5 rounded-full border border-emerald-300/20 bg-emerald-300/10 px-2.5 py-1 text-[10.5px] font-semibold text-emerald-200 sm:inline-flex">
            <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-emerald-300" />
            Live
          </span>
          <button
            type="button"
            onClick={endSession}
            className="rounded-xl border border-white/15 px-3.5 py-2 text-[12px] font-semibold text-white/80 transition-colors hover:bg-white/10 focus-ring"
          >
            End
          </button>
        </div>
      </header>

      <div className="relative z-10 grid min-h-0 flex-1 grid-rows-[auto_minmax(0,1fr)] lg:grid-cols-[1.05fr_0.95fr] lg:grid-rows-1">
        <section className="flex flex-col items-center justify-center px-5 pb-3 pt-1 sm:pb-6">
          <div className="relative flex h-[212px] w-[212px] items-center justify-center sm:h-[264px] sm:w-[264px]">
            <button
              type="button"
              onClick={onOrbClick}
              className={`${orbClass} flex h-[176px] w-[176px] items-center justify-center rounded-full transition-transform duration-300 active:scale-[0.98] sm:h-[218px] sm:w-[218px]`}
              aria-label={sessionActive ? "Voice conversation controls" : "Start live voice conversation"}
            >
              <div className="flex h-12 items-end gap-1.5" aria-hidden="true">
                {[0, 1, 2, 3, 4].map((index) => (
                  <span
                    key={index}
                    className={`voice-bar w-1.5 rounded-full bg-white/85 ${
                      phase === "speaking" || phase === "listening" ? "" : "opacity-45"
                    }`}
                    style={{
                      height: `${18 + (index % 3) * 12}px`,
                      animationDelay: `${index * 0.12}s`,
                      animationPlayState:
                        phase === "speaking" || phase === "listening" ? "running" : "paused",
                    }}
                  />
                ))}
              </div>
            </button>
          </div>

          <p className="mt-5 min-h-6 text-center text-[15px] font-medium text-white/90" aria-live="polite">
            {PHASE_LABEL[phase]}
          </p>
          <p className="mt-1 max-w-[360px] text-center text-[11.5px] leading-relaxed text-white/50">
            {sessionActive
              ? "Speak naturally. The words appear while you talk and are sent as soon as you pause."
              : "One tap starts live captions. No record button and no upload wait for each turn."}
          </p>

          {interim && (
            <div className="mt-4 w-full max-w-[390px] rounded-xl border border-indigo-300/25 bg-indigo-300/10 px-3.5 py-2.5 text-center text-[12.5px] leading-relaxed text-indigo-100">
              <span className="mr-1.5 text-[9.5px] font-bold uppercase tracking-[0.12em] text-indigo-300">Live</span>
              {interim}
              <span className="ml-0.5 inline-block h-3 w-[2px] translate-y-0.5 animate-pulse-soft rounded bg-indigo-200" />
            </div>
          )}

          {note && (
            <div className="mt-3 w-full max-w-[390px] rounded-xl border border-amber-200/20 bg-amber-100/[0.08] px-3.5 py-2.5 text-center text-[11.5px] leading-relaxed text-amber-100/90">
              {note}
            </div>
          )}

          {!sessionActive ? (
            <button
              type="button"
              onClick={() => void startSession()}
              className="mt-5 inline-flex h-12 items-center justify-center rounded-2xl bg-white px-8 text-[14px] font-bold text-night shadow-[0_16px_40px_-18px_rgba(255,255,255,0.55)] transition-transform active:scale-[0.98]"
            >
              Start live conversation
            </button>
          ) : (
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              {needsTap && (
                <button
                  type="button"
                  onClick={() => void playPausedAnswer()}
                  className="inline-flex h-11 items-center gap-2 rounded-xl bg-white px-4 text-[12.5px] font-bold text-night"
                >
                  Play answer
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  stopSession(false);
                  onUseServer();
                }}
                className="inline-flex h-11 items-center gap-2 rounded-xl border border-white/15 bg-white/[0.06] px-4 text-[12.5px] font-semibold text-white/80 transition-colors hover:bg-white/10 focus-ring"
              >
                Use PulseLine voice
              </button>
              <button
                type="button"
                onClick={endSession}
                className="inline-flex h-11 items-center gap-2 rounded-xl bg-rose-500/90 px-4 text-[12.5px] font-semibold text-white transition-colors hover:bg-rose-500 focus-ring"
              >
                End
              </button>
            </div>
          )}

          {voiceConfigured === false && (
            <p className="mt-3 max-w-[340px] text-center text-[11px] text-amber-200/80">
              Server text-to-speech is not configured. Live captions still work and answers appear as text.
            </p>
          )}
        </section>

        <section className="mx-3 mb-3 flex min-h-0 flex-col rounded-2xl border border-white/10 bg-white/[0.045] backdrop-blur-sm sm:mx-5 sm:mb-5 lg:my-5 lg:ml-0">
          <div className="flex items-center justify-between border-b border-white/10 px-4 py-3">
            <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-white/45">Live transcript</p>
            <span className="text-[10px] text-white/35">{turns.length} turns</span>
          </div>
          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3.5 py-4 sm:px-4">
            {turns.length === 0 && !interim ? (
              <div className="flex h-full min-h-[120px] flex-col items-center justify-center px-6 text-center">
                <p className="text-[12px] leading-relaxed text-white/45">
                  Your words appear here while you speak. PulseLine then answers from its verified records
                  and the reply is spoken back to you.
                </p>
              </div>
            ) : (
              <>
                {turns.map((turn) => (
                  <div key={turn.id} className={`flex ${turn.role === "user" ? "justify-end" : "justify-start"}`}>
                    <div
                      className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 text-[12.5px] leading-relaxed ${
                        turn.role === "user"
                          ? "bg-gradient-to-br from-indigo-500 to-violet-500 text-white"
                          : "border border-white/10 bg-white/[0.06] text-white/85"
                      }`}
                    >
                      <p className="whitespace-pre-wrap">{turn.text}</p>
                    </div>
                  </div>
                ))}
                {interim && (
                  <div className="flex justify-end">
                    <div className="max-w-[88%] rounded-2xl border border-indigo-300/25 bg-indigo-300/10 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-indigo-100">
                      {interim}
                    </div>
                  </div>
                )}
              </>
            )}
            {(phase === "thinking" || phase === "requesting") && (
              <div className="flex justify-start">
                <div className="flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.05] px-3 py-1.5">
                  <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-indigo-200" />
                  <span className="text-[10.5px] text-white/55">
                    {phase === "requesting" ? "Starting microphone…" : "Checking PulseLine records…"}
                  </span>
                </div>
              </div>
            )}
            <div ref={transcriptEndRef} />
          </div>
          <div className="border-t border-white/10 px-4 py-2.5 text-[9.5px] leading-relaxed text-white/35">
            Live mode uses your browser&apos;s speech recognition service. Audio is not sent to PulseLine for
            transcription in this mode. Answers still come from PulseLine records, and speech playback uses
            Sarvam when configured.
          </div>
        </section>
      </div>

      <audio ref={audioRef} playsInline className="hidden" />
    </div>
  );
}
