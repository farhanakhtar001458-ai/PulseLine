"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { normalizeAnswer, plainText, type ChatLanguage, type ChatReply } from "@/lib/chat";
import s from "./VoiceCall.module.css";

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

/** The call caption keeps the answer's line structure (headings, bullets) but
    drops markdown syntax, so a spoken turn still reads correctly on a dark orb
    screen where there is no room for a full chat bubble. */
function callCaption(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^#{1,6}\s*/gm, "")
    .replace(/\*\*/g, "")
    .replace(/^\s*[-*]\s+/gm, "• ")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
    .slice(0, 700);
}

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
  const [muted, setMuted] = useState(false);
  const [typed, setTyped] = useState("");
  const [sheet, setSheet] = useState<"menu" | "settings" | "transcript" | null>(null);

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
  const mutedRef = useRef(false);
  const orbRef = useRef<HTMLSpanElement | null>(null);
  const meterStreamRef = useRef<MediaStream | null>(null);
  const meterCtxRef = useRef<AudioContext | null>(null);
  const meterRafRef = useRef<number | null>(null);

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
    if (mutedRef.current) return;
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

  /** RMS of the live microphone, fed to the orb as --voice-level. Pure decoration:
      if the browser refuses a second mic stream the call carries on unchanged. */
  async function startMeter() {
    if (meterStreamRef.current) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      meterStreamRef.current = stream;
      const Ctx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      meterCtxRef.current = ctx;
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let index = 0; index < data.length; index += 1) {
          const value = (data[index] - 128) / 128;
          sum += value * value;
        }
        const level = Math.min(1, Math.sqrt(sum / data.length) * 3.4);
        orbRef.current?.style.setProperty("--voice-level", level.toFixed(3));
        meterRafRef.current = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      meterStreamRef.current = null;
    }
  }

  function stopMeter() {
    if (meterRafRef.current !== null) cancelAnimationFrame(meterRafRef.current);
    meterRafRef.current = null;
    meterStreamRef.current?.getTracks().forEach((track) => track.stop());
    meterStreamRef.current = null;
    void meterCtxRef.current?.close().catch(() => undefined);
    meterCtxRef.current = null;
    orbRef.current?.style.setProperty("--voice-level", "0");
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
    stopMeter();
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
    if (!aliveRef.current || busyRef.current || mutedRef.current) return;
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
    void unlockAudio();
    aliveRef.current = true;
    setSessionActive(true);
    void startMeter();
    await beginRecognition();
  }

  async function handleFinalTranscript(text: string) {
    if (!aliveRef.current) return;
    await runTurn(text, true);
  }

  /** After an answer: go back to listening, or stay paused when muted/closed. */
  function resumeListening(delay: number) {
    busyRef.current = false;
    if (!aliveRef.current) {
      updatePhase("idle");
      return;
    }
    if (mutedRef.current) {
      updatePhase("paused");
      return;
    }
    updatePhase("listening");
    scheduleRestart(delay);
  }

  async function runTurn(text: string, fromVoice: boolean) {
    if (busyRef.current) return;
    busyRef.current = true;
    clearRestart();
    if (fromVoice) stopRecognition();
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
      resumeListening(600);
    }
  }

  async function speakAnswer(answer: string, replyLanguage: ChatLanguage) {
    const text = plainText(answer).slice(0, 1200).trim();
    if (!text || voiceConfigured === false) {
      resumeListening(700);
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
        resumeListening(500);
        return;
      }
      audio.src = `data:${data.mime_type};base64,${data.audio_base64}`;
      audio.onended = () => {
        if (token !== playbackTokenRef.current || !aliveRef.current) return;
        resumeListening(400);
      };
      audio.onerror = () => {
        if (token !== playbackTokenRef.current || !aliveRef.current) return;
        setNote("The answer is ready as text, but this browser could not play the spoken audio.");
        resumeListening(600);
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
      resumeListening(700);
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

  function toggleMute() {
    const next = !mutedRef.current;
    mutedRef.current = next;
    setMuted(next);
    orbRef.current?.style.setProperty("--voice-level", "0");
    if (next) {
      clearRestart();
      stopRecognition();
      abortRecognition();
      setInterim("");
      setNote("Call stays open — unmute to keep talking, or type below.");
      if (phaseRef.current !== "speaking") updatePhase("paused");
      return;
    }
    setNote(null);
    if (!aliveRef.current) {
      void startSession();
      return;
    }
    if (busyRef.current) return;
    updatePhase("listening");
    scheduleRestart(120);
  }

  async function sendTyped() {
    const text = typed.trim();
    if (!text) return;
    setTyped("");
    setSheet(null);
    await runTurn(text, false);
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

  const orbTone = muted && sessionActive
    ? "muted"
    : phase === "speaking"
    ? "speaking"
    : phase === "listening"
    ? "listening"
    : phase === "thinking" || phase === "requesting"
    ? "thinking"
    : "idle";
  const orbClass = [
    s.orb,
    orbTone === "muted" ? s.orbMuted : "",
    orbTone === "speaking" ? s.orbSpeaking : "",
    orbTone === "listening" ? s.orbListening : "",
    orbTone === "thinking" ? s.orbThinking : "",
    orbTone === "idle" ? s.orbIdle : "",
  ]
    .filter(Boolean)
    .join(" ");
  const lastAnswer = [...turns].reverse().find((turn) => turn.role === "assistant")?.text || "";
  const phaseLabel = muted && sessionActive ? "Microphone muted" : PHASE_LABEL[phase];
  const answerCaption = lastAnswer ? callCaption(lastAnswer) : "";
  const engineLine =
    voiceConfigured === null
      ? "Speech engine status unknown"
      : voiceConfigured
      ? "Sarvam speech ready"
      : "Sarvam speech not configured — captions and text only";

  return (
    <div className={s.screen} role="dialog" aria-modal="true" aria-label="PulseLine voice call">
      <div className={s.glow} aria-hidden="true" />

      <header className={s.top}>
        <button
          type="button"
          onClick={() => setSheet(sheet === "menu" ? null : "menu")}
          className={s.round}
          aria-label="Call options"
          aria-expanded={sheet === "menu"}
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
            <path d="M4 7h16M4 12h16M4 17h16" />
          </svg>
        </button>
        <span className={s.statusChip}>
          <span className={s.dot} data-phase={phase} aria-hidden="true" />
          PulseLine voice
          <span className={s.chipPhase} aria-hidden="true">
            {sessionActive ? (muted ? "· muted" : "· live") : ""}
          </span>
        </span>
        <button
          type="button"
          onClick={() => setSheet(sheet === "settings" ? null : "settings")}
          className={s.round}
          aria-label="Voice settings"
          aria-expanded={sheet === "settings"}
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
            <path d="M5 7h9M17 7h2M5 17h2m4 0h9" />
            <circle cx="15" cy="7" r="2.1" />
            <circle cx="8" cy="17" r="2.1" />
          </svg>
        </button>
      </header>

      <main className={s.stage}>
        <button
          type="button"
          onClick={onOrbClick}
          className={s.orbWrap}
          aria-label={sessionActive ? "Voice conversation controls" : "Start the voice call"}
        >
          <span className={s.halo} aria-hidden="true" />
          <span className={s.ring} aria-hidden="true" />
          <span className={s.ring} aria-hidden="true" />
          <span className={s.ring} aria-hidden="true" />
          <span ref={orbRef} className={orbClass} aria-hidden="true" />
        </button>

        <p className={s.phase} aria-live="polite">
          {phaseLabel}
        </p>

        {interim && !muted && <p className={s.interim}>{interim}</p>}

        {!interim && answerCaption && (
          <p className={s.answer} aria-live="polite">
            {answerCaption}
          </p>
        )}

        {note && (
          <p className={s.note} role="status">
            {note}
          </p>
        )}

        {needsTap && (
          <button type="button" onClick={() => void playPausedAnswer()} className={s.start}>
            Play answer
          </button>
        )}

        {!sessionActive && (
          <button type="button" onClick={() => void startSession()} className={s.start}>
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
              <rect x="9" y="3" width="6" height="11" rx="3" />
              <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
            Start call
          </button>
        )}
      </main>

      <footer className={s.dock}>
        <button
          type="button"
          onClick={() => setSheet(sheet === "transcript" ? null : "transcript")}
          className={`${s.dockBtn} ${sheet === "transcript" ? s.dockBtnActive : ""}`}
          aria-label="Transcript"
          aria-expanded={sheet === "transcript"}
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
            <path d="M12 5v14M5 12h14" />
          </svg>
        </button>

        <form
          className={s.pill}
          onSubmit={(event) => {
            event.preventDefault();
            void sendTyped();
          }}
        >
          <input
            className={s.pillInput}
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            placeholder="Ask PulseLine"
            aria-label="Type a message instead of speaking"
            enterKeyHint="send"
            autoComplete="off"
          />
          {typed.trim() !== "" && (
            <button type="submit" aria-label="Send typed message" className="grid h-8 w-8 place-items-center rounded-full bg-white text-[#0b1218]">
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 19V5M6 11l6-6 6 6" />
              </svg>
            </button>
          )}
        </form>

        <button
          type="button"
          onClick={toggleMute}
          className={`${s.dockBtn} ${muted ? s.dockBtnMuted : ""}`}
          aria-label={muted ? "Unmute microphone" : "Mute microphone"}
          aria-pressed={muted}
        >
          {muted ? (
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
              <path d="M9 5a3 3 0 0 1 6 0v6M9 10v1a3 3 0 0 0 4.6 2.6M5 11a7 7 0 0 0 10.6 6M12 18v3M4 4l16 16" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
              <rect x="9" y="3" width="6" height="11" rx="3" />
              <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
          )}
        </button>

        <button type="button" onClick={endSession} className={s.endBtn} aria-label="End voice call">
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </footer>

      {sheet && (
        <>
          <button type="button" className={s.sheetScrim} aria-label="Close panel" onClick={() => setSheet(null)} />
          <div className={s.sheet} role="dialog" aria-label="Voice call options" aria-modal="true">
            <div className={s.handle} aria-hidden="true" />

            {sheet === "transcript" && (
              <>
                <p className={s.sheetTitle}>Transcript</p>
                <div className="mt-2 max-h-[46vh] overflow-y-auto pr-1">
                  {turns.length === 0 ? (
                    <p className={s.sheetHint}>
                      Nothing yet. Start the call and speak, or type below — every answer is also written here so the
                      call works without sound.
                    </p>
                  ) : (
                    turns.map((turn) => (
                      <div key={turn.id} className={s.transcriptRow}>
                        <span className={turn.role === "user" ? s.transcriptUser : s.transcriptAssistant}>
                          {turn.role === "user" ? "You" : "PulseLine"}
                        </span>
                        <span className={turn.role === "user" ? s.transcriptUser : s.transcriptAssistant}>
                          {turn.text}
                        </span>
                      </div>
                    ))
                  )}
                  <div ref={transcriptEndRef} />
                </div>
              </>
            )}

            {sheet === "menu" && (
              <>
                <p className={s.sheetTitle}>Voice call</p>
                <p className={`${s.sheetHint} mt-2`}>
                  Hands-free turns: speak, pause, and PulseLine answers from its verified price records. Nothing is
                  invented, and the answer is always written on screen as well as spoken.
                </p>
                <button
                  type="button"
                  className={s.sheetRow}
                  onClick={() => {
                    setSheet(null);
                    stopSession(false);
                    onUseServer();
                  }}
                >
                  <span>Use PulseLine server voice</span>
                  <span className={s.sheetHint}>Sarvam speech-to-text</span>
                </button>
                <button
                  type="button"
                  className={s.sheetRow}
                  onClick={() => {
                    setSheet(null);
                    document.querySelector<HTMLInputElement>(`.${s.pillInput}`)?.focus();
                  }}
                >
                  <span>Type instead</span>
                  <span className={s.sheetHint}>No microphone needed</span>
                </button>
                <button type="button" className={s.sheetRow} onClick={() => { setSheet(null); endSession(); }}>
                  <span>End call</span>
                  <span className={s.sheetHint}>Audio stops immediately</span>
                </button>
              </>
            )}

            {sheet === "settings" && (
              <>
                <p className={s.sheetTitle}>Voice settings</p>
                <div className={s.sheetRow}>
                  <span>Speech engine</span>
                  <span className={s.sheetHint}>{engineLine}</span>
                </div>
                <div className={s.sheetRow}>
                  <span>Reply language</span>
                  <span className={s.sheetHint}>{language === "auto" ? "Auto (match my words)" : language === "hi" ? "हिंदी" : "English"}</span>
                </div>
                <div className={s.sheetRow}>
                  <span>Microphone</span>
                  <span className={s.sheetHint}>{muted ? "Muted" : sessionActive ? "Live" : "Idle"}</span>
                </div>
                <p className={`${s.sheetHint} mt-3`}>
                  Captions come from your browser&apos;s speech service in this mode; audio is not uploaded to PulseLine
                  for transcription. Spoken answers use Sarvam when the server key is configured, and the same answer is
                  always on screen.
                </p>
              </>
            )}
          </div>
        </>
      )}

      <audio ref={audioRef} playsInline className="hidden" />
    </div>
  );
}
