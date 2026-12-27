"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { normalizeAnswer, plainText, type ChatLanguage, type ChatReply } from "@/lib/chat";
import { resetVoiceAudio, voiceAudio } from "./voiceAudio";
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

const PHASE_LABEL: Record<Phase, string> = {
  idle: "Ready when you are",
  requesting: "Connecting the microphone…",
  listening: "Listening — just speak",
  thinking: "Checking PulseLine records…",
  speaking: "Speaking — speak or tap to interrupt",
  paused: "Paused",
  error: "Microphone unavailable",
};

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

/** Keeps the answer's line structure (headings, bullets) but drops markdown, so a
    spoken turn still reads correctly inside a four-line caption strip. */
function callCaption(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^#{1,6}\s*/gm, "")
    .replace(/\*\*/g, "")
    .replace(/^\s*[-*]\s+/gm, "• ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function turnId() {
  return Math.random().toString(36).slice(2);
}

function formatDuration(totalSeconds: number) {
  const minutes = Math.floor(totalSeconds / 60)
    .toString()
    .padStart(2, "0");
  const seconds = Math.floor(totalSeconds % 60)
    .toString()
    .padStart(2, "0");
  return `${minutes}:${seconds}`;
}

function canonical(text: string) {
  return text.toLowerCase().replace(/[^a-z0-9\u0900-\u097f]+/g, " ").trim();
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
  const [typing, setTyping] = useState(false);
  const [sheet, setSheet] = useState<"settings" | "transcript" | null>(null);
  const [elapsed, setElapsed] = useState(0);

  const phaseRef = useRef<Phase>("idle");
  const aliveRef = useRef(false);
  const busyRef = useRef(false);
  const recognizingRef = useRef(false);
  const recognitionRef = useRef<RecognitionLike | null>(null);
  const restartTimerRef = useRef<number | null>(null);
  const playbackTokenRef = useRef(0);
  const mutedRef = useRef(false);
  /** Set while an answer is playing, so speech over the AI counts as barge-in. */
  const bargeRef = useRef<{ spoken: string; at: number } | null>(null);
  const orbRef = useRef<HTMLDivElement | null>(null);
  const meterStreamRef = useRef<MediaStream | null>(null);
  const meterCtxRef = useRef<AudioContext | null>(null);
  const meterRafRef = useRef<number | null>(null);
  const startedAtRef = useRef<number | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);
  const typedRef = useRef<HTMLInputElement | null>(null);

  const conversationIdRef = useRef(conversationId);
  const languageRef = useRef<ChatLanguage | "auto">(language);
  const onConversationIdRef = useRef(onConversationId);
  const onExchangeRef = useRef(onExchange);
  const onCloseRef = useRef(onClose);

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

  /* Call duration, MM:SS, only while the call is live. */
  useEffect(() => {
    if (!sessionActive || !startedAtRef.current) {
      setElapsed(0);
      return;
    }
    const id = window.setInterval(() => {
      const started = startedAtRef.current;
      if (!started) return;
      setElapsed(Math.floor((Date.now() - started) / 1000));
    }, 1000);
    return () => window.clearInterval(id);
  }, [sessionActive]);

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
    bargeRef.current = null;
    resetVoiceAudio();
    setNeedsTap(false);
  }

  function scheduleRestart(delay = 300) {
    clearRestart();
    if (mutedRef.current) return;
    const allowDuringPlayback = bargeRef.current !== null;
    restartTimerRef.current = window.setTimeout(() => {
      void beginRecognition(allowDuringPlayback);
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

  /** Microphone level → `--voice-level` on the orb. Decoration only: if the
      browser refuses this second mic stream the call carries on unchanged. */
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
        const level = Math.min(1, Math.sqrt(sum / data.length) * 3.2);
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
    const audio = voiceAudio();
    if (!audio) return;
    try {
      audio.muted = true;
      audio.src =
        "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAgD4AAAB9AAACABAAZGF0YQAAAAA=";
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
    stopMeter();
    recognitionRef.current = null;
    recognizingRef.current = false;
    startedAtRef.current = null;
    setSessionActive(false);
    setElapsed(0);
    setInterim("");
    updatePhase("idle");
    if (close) onCloseRef.current();
  }

  function isEcho(text: string) {
    const guard = bargeRef.current;
    if (!guard) return false;
    const clean = canonical(text);
    if (clean.length < 3) return true;
    const spoken = guard.spoken;
    return spoken.includes(clean) || clean.startsWith(spoken.slice(0, Math.min(24, spoken.length)));
  }

  function ensureRecognition() {
    if (recognitionRef.current) return recognitionRef.current;
    const Ctor = recognitionCtor();
    if (!Ctor) {
      setNote("This browser has no live speech recognition, so captions are off. Type in the chat instead.");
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

      /* Barge-in: speech over the AI stops playback immediately (never for the
         assistant's own audio coming back through the microphone). */
      const spoken = (finalText || interimText).trim();
      if (phaseRef.current === "speaking" && spoken) {
        const guard = bargeRef.current;
        const settled = guard ? Date.now() - guard.at > 400 : false;
        const words = canonical(spoken).split(" ").filter(Boolean).length;
        if (settled && words >= 2 && !isEcho(spoken)) {
          interrupt();
        } else if (isEcho(spoken)) {
          setInterim("");
          return;
        }
      }

      if (phaseRef.current === "speaking") {
        setInterim(interimText.trim());
        return;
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
        setNote("Microphone permission was declined. Allow it in the browser, then start the call again.");
        updatePhase("error");
        return;
      }
      if (code === "network") {
        setNote("Live captions need a connection. You can type instead or switch to PulseLine voice.");
        return;
      }
      setNote("Live captioning stopped. Tap the orb to continue, or type instead.");
    };
    recognition.onend = () => {
      recognizingRef.current = false;
      if (aliveRef.current && !busyRef.current && phaseRef.current === "listening") {
        scheduleRestart(240);
      } else if (aliveRef.current && bargeRef.current) {
        scheduleRestart(240);
      }
    };
    recognitionRef.current = recognition;
    return recognition;
  }

  async function beginRecognition(allowDuringPlayback = false) {
    if (!aliveRef.current) return;
    if (mutedRef.current) return;
    if (!allowDuringPlayback && (busyRef.current || phaseRef.current === "speaking" || phaseRef.current === "thinking")) {
      return;
    }
    const recognition = ensureRecognition();
    if (!recognition) return;
    if (recognizingRef.current) return;
    try {
      recognition.lang = languageRef.current === "hi" ? "hi-IN" : "en-IN";
      recognition.start();
      recognizingRef.current = true;
      if (!allowDuringPlayback) updatePhase("listening");
    } catch {
      recognizingRef.current = false;
      if (phaseRef.current === "requesting") {
        setNote("Could not start the microphone. Check the permission, or type instead.");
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
    startedAtRef.current = Date.now();
    setSessionActive(true);
    setElapsed(0);
    void startMeter();
    await beginRecognition();
  }

  async function handleFinalTranscript(text: string) {
    if (!aliveRef.current) return;
    await runTurn(text, true);
  }

  /** After an answer: listen again, or stay paused when muted/closed. */
  function resumeListening(delay: number) {
    busyRef.current = false;
    bargeRef.current = null;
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
            ? "Voice answers are unavailable on the server right now. The chat still works."
            : err.message
          : "Could not reach the assistant. Check the connection and try again.";
      setNote(message);
      resumeListening(600);
    }
  }

  async function speakAnswer(answer: string, replyLanguage: ChatLanguage) {
    const text = plainText(answer).slice(0, 1200).trim();
    if (!text || voiceConfigured === false) {
      resumeListening(500);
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
      const audio = voiceAudio();
      if (!audio) {
        resumeListening(500);
        return;
      }
      audio.src = `data:${data.mime_type};base64,${data.audio_base64}`;
      audio.onended = () => {
        if (token !== playbackTokenRef.current || !aliveRef.current) return;
        resumeListening(320);
      };
      audio.onerror = () => {
        if (token !== playbackTokenRef.current || !aliveRef.current) return;
        setNote("The answer is ready as text, but this browser could not play the audio.");
        resumeListening(500);
      };
      try {
        await audio.play();
        /* Listening continues during playback so a spoken interruption works. */
        bargeRef.current = { spoken: canonical(text), at: Date.now() };
        setInterim("");
        void beginRecognition(true);
      } catch {
        busyRef.current = false;
        setNeedsTap(true);
        setNote("This browser blocked autoplay. Tap “Play answer” to hear it.");
        updatePhase("paused");
      }
    } catch (err) {
      if (!aliveRef.current) return;
      setNote(
        err instanceof ApiError && err.status === 503
          ? "Spoken answers are not configured on the server (Sarvam key missing). The answer is on screen."
          : "Spoken audio failed. The answer is on screen."
      );
      resumeListening(500);
    }
  }

  async function playPausedAnswer() {
    const audio = voiceAudio();
    if (!audio) return;
    try {
      await audio.play();
      setNeedsTap(false);
      setNote(null);
      updatePhase("speaking");
      bargeRef.current = { spoken: "", at: Date.now() };
      void beginRecognition(true);
      audio.onended = () => resumeListening(320);
    } catch {
      setNote("Playback is still blocked. Use the chat to read the answer.");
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
    if (phase === "error") {
      setNote(null);
      updatePhase("idle");
      stopSession(false);
      void startSession();
      return;
    }
    if (phase === "listening") {
      setNote("Listening. Pause after your sentence and the answer follows automatically.");
      return;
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
      setNote("Microphone muted. The call stays open — unmute to keep talking.");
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
    await runTurn(text, false);
  }

  /* One tap on the composer's Live button opens the overlay and starts at once;
     audio was already unlocked inside that tap by `primeVoiceAudio`. */
  useEffect(() => {
    if (open && !aliveRef.current) {
      void startSession();
    }
    if (!open && aliveRef.current) {
      stopSession(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ block: "start" });
  }, [turns, sheet]);

  useEffect(() => {
    return () => {
      if (aliveRef.current) stopSession(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!open) return null;

  const active = sessionActive && !muted && phase !== "error";
  const lastAnswer = [...turns].reverse().find((turn) => turn.role === "assistant")?.text || "";
  const lastUser = [...turns].reverse().find((turn) => turn.role === "user")?.text || "";
  const answerCaption = lastAnswer ? callCaption(lastAnswer) : "";
  const speaking = phase === "speaking";
  const captionRole = speaking
    ? "PulseLine AI"
    : phase === "thinking"
    ? "PulseLine AI"
    : interim
    ? "You"
    : lastUser && !lastAnswer
    ? "You"
    : "PulseLine AI";
  const captionBody = speaking || (phase === "paused" && !interim)
    ? answerCaption
    : interim
    ? interim
    : phase === "thinking"
    ? "Working through your question against the price records…"
    : answerCaption;
  const engineLine =
    voiceConfigured === null
      ? "Speech engine status unknown"
      : voiceConfigured
      ? "Sarvam speech ready"
      : "Sarvam speech not configured — captions and text only";

  return (
    <div className={s.screen} role="dialog" aria-modal="true" aria-label="PulseLine live voice call">
      <div className={s.wash} aria-hidden="true" />

      <header className={s.top}>
        <button
          type="button"
          onClick={() => setSheet(sheet === "transcript" ? null : "transcript")}
          className={s.round}
          aria-label="Call transcript"
          aria-expanded={sheet === "transcript"}
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
            <path d="M4 7h16M4 12h16M4 17h10" />
          </svg>
        </button>

        <span className={s.chip}>
          <span className={s.dot} data-phase={phase} aria-hidden="true" />
          PulseLine Live
          {sessionActive && <span className={s.timer}>{formatDuration(elapsed)}</span>}
        </span>

        <button
          type="button"
          onClick={() => setSheet(sheet === "settings" ? null : "settings")}
          className={s.round}
          aria-label="Voice settings"
          aria-expanded={sheet === "settings"}
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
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
          aria-label={sessionActive ? "Stop speaking and keep listening" : "Start the live call"}
        >
          <span className={`${s.ripple} ${active ? s.rippleActive : ""}`} aria-hidden="true" />
          <span className={`${s.ripple2} ${active ? s.ripple2Active : ""}`} aria-hidden="true" />
          <div
            ref={orbRef}
            className={`${s.orb} ${active ? s.orbActive : ""} ${muted && sessionActive ? s.orbMuted : ""}`}
            aria-hidden="true"
          >
            <div
              className={`${s.eq} ${
                muted && sessionActive
                  ? s.eqMuted
                  : phase === "speaking"
                  ? s.eqSpeaking
                  : phase === "thinking" || phase === "requesting"
                  ? s.eqThinking
                  : phase === "listening"
                  ? s.eqListening
                  : s.eqIdle
              }`}
            >
              {[0, 1, 2, 3, 4].map((index) => (
                <span key={index} className={s.bar} style={{ height: `${14 + (index % 3) * 10}px` }} />
              ))}
            </div>
          </div>
        </button>

        <p className={s.phase} aria-live="polite">
          {muted && sessionActive ? "Microphone muted" : PHASE_LABEL[phase]}
        </p>

        <div className={s.captions} aria-live="polite">
          <span className={s.captionRole}>{captionRole}</span>
          {captionBody ? (
            <p className={s.captionText}>{captionBody}</p>
          ) : (
            <p className={s.captionPlaceholder}>
              Say what you need — a scan, a test, a cost question. The answer is spoken and written here.
            </p>
          )}
        </div>

        {note && (
          <p className={s.note} role="status">
            {note}
          </p>
        )}

        {needsTap && (
          <button type="button" onClick={() => void playPausedAnswer()} className={s.playAnswer}>
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M9 6l9 6-9 6z" />
            </svg>
            Play answer
          </button>
        )}

        {!sessionActive && phase !== "requesting" && (
          <button type="button" onClick={() => void startSession()} className={s.start}>
            Start live call
          </button>
        )}

        {typing && (
          <form
            className={s.captions}
            onSubmit={(event) => {
              event.preventDefault();
              void sendTyped();
            }}
          >
            <label htmlFor="live-typed" className="sr-only">
              Type a message to PulseLine
            </label>
            <input
              id="live-typed"
              ref={typedRef}
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
              placeholder="Type instead of speaking…"
              autoComplete="off"
              className="w-full bg-transparent text-[14px] text-ink outline-none placeholder:text-muted"
            />
          </form>
        )}
      </main>

      <footer className={s.dock}>
        <button
          type="button"
          onClick={toggleMute}
          className={`${s.dockBtn} ${muted ? s.dockBtnMuted : ""}`}
          aria-label={muted ? "Unmute microphone" : "Mute microphone"}
          aria-pressed={muted}
        >
          {muted ? (
            <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
              <path d="M9 5a3 3 0 0 1 6 0v6M9 10v1a3 3 0 0 0 4.6 2.6M5 11a7 7 0 0 0 10.6 6M12 18v3M4 4l16 16" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
              <rect x="9" y="3" width="6" height="11" rx="3" />
              <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
          )}
          {muted ? "Unmute" : "Mute"}
        </button>

        <button
          type="button"
          onClick={() => {
            setTyping((current) => !current);
            window.setTimeout(() => typedRef.current?.focus(), 60);
          }}
          className={s.dockSquare}
          aria-label="Type instead of speaking"
          aria-pressed={typing}
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
            <rect x="3" y="7" width="18" height="10" rx="2.5" />
            <path d="M7 11h.01M11 11h.01M15 11h.01M8 14h8" />
          </svg>
        </button>

        <button type="button" onClick={endSession} className={s.endBtn} aria-label="End call">
          <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            <path d="M4 14c5-4 11-4 16 0l-2.2 2.6-3.3-1.4v-2.6a12 12 0 0 0-5 0v2.6l-3.3 1.4z" />
          </svg>
          End call
        </button>
      </footer>

      {sheet && (
        <>
          <button type="button" className={s.sheetScrim} aria-label="Close panel" onClick={() => setSheet(null)} />
          <div className={s.sheet} role="dialog" aria-modal="true" aria-label="Voice call details">
            <div className={s.handle} aria-hidden="true" />

            {sheet === "transcript" && (
              <>
                <p className={s.sheetTitle}>Transcript</p>
                <div className="mt-1 max-h-[52vh] overflow-y-auto pr-1">
                  {turns.length === 0 ? (
                    <p className={`${s.sheetHint} mt-2`}>
                      Nothing yet. Every spoken turn is written here as well, so the call also works without sound.
                    </p>
                  ) : (
                    turns.map((turn, index) => (
                      <div
                        key={turn.id}
                        className={s.transcriptRow}
                        ref={index === turns.map((t) => t.role).lastIndexOf("user") ? transcriptEndRef : undefined}
                      >
                        <span className={s.transcriptRole}>{turn.role === "user" ? "You" : "PulseLine"}</span>
                        <span>{turn.text}</span>
                      </div>
                    ))
                  )}
                </div>
              </>
            )}

            {sheet === "settings" && (
              <>
                <p className={s.sheetTitle}>Voice call</p>
                <div className={s.sheetRow}>
                  <span>Speech engine</span>
                  <span className={s.sheetHint}>{engineLine}</span>
                </div>
                <div className={s.sheetRow}>
                  <span>Reply language</span>
                  <span className={s.sheetHint}>
                    {language === "auto"
                      ? "Auto (match my words)"
                      : language === "hi"
                      ? "हिंदी"
                      : language === "hinglish"
                      ? "Hinglish"
                      : "English"}
                  </span>
                </div>
                <div className={s.sheetRow}>
                  <span>Microphone</span>
                  <span className={s.sheetHint}>{muted ? "Muted" : sessionActive ? "Live" : "Idle"}</span>
                </div>
                <div className={s.sheetRow}>
                  <span>Call length</span>
                  <span className={s.sheetHint}>{formatDuration(elapsed)}</span>
                </div>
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
                <p className={`${s.sheetHint} mt-3`}>
                  Captions come from your browser&apos;s speech service in this mode, so audio is not uploaded to
                  PulseLine for transcription. Spoken answers use Sarvam when the server key is configured, and every
                  answer is also written on screen. Prices come from verified records; this is not diagnosis.
                </p>
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}
