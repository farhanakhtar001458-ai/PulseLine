"use client";

import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { normalizeAnswer, plainText, type ChatLanguage, type ChatReply } from "@/lib/chat";

type Phase =
  | "idle"
  | "requesting"
  | "listening"
  | "recording"
  | "processing"
  | "thinking"
  | "speaking"
  | "paused"
  | "muted"
  | "error";

type Turn = { id: string; role: "user" | "assistant"; text: string };

type Props = {
  open: boolean;
  onClose: () => void;
  language: ChatLanguage | "auto";
  conversationId: string | null;
  onConversationId: (id: string) => void;
  onExchange: (userText: string, reply: ChatReply) => void;
  voiceConfigured: boolean | null;
};

const PHASE_LABEL: Record<Phase, string> = {
  idle: "Ready when you are",
  requesting: "Allow microphone access…",
  listening: "Listening — just start speaking",
  recording: "I can hear you…",
  processing: "Writing down what you said…",
  thinking: "Checking PulseLine records…",
  speaking: "Speaking — you can interrupt me",
  paused: "Tap play to hear the answer",
  muted: "Microphone muted",
  error: "Connection problem",
};

function turnId() {
  return Math.random().toString(36).slice(2);
}

function pickMimeType() {
  if (typeof MediaRecorder === "undefined") return "";
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

// A tiny silent WAV. Playing it inside the Start tap unlocks HTMLAudioElement on iOS
// so the first spoken answer is not blocked by the autoplay policy.
const SILENT_WAV =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";

export default function VoiceMode({
  open,
  onClose,
  language,
  conversationId,
  onConversationId,
  onExchange,
  voiceConfigured,
}: Props) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [online, setOnline] = useState(true);
  const [needsTap, setNeedsTap] = useState(false);
  const [sessionActive, setSessionActive] = useState(false);
  const [micLevel, setMicLevel] = useState(0);

  const phaseRef = useRef<Phase>("idle");
  const sessionRef = useRef(false);
  const mutedRef = useRef(false);
  const processingRef = useRef(false);
  const discardRef = useRef(false);
  const openingRef = useRef(false);

  const streamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const timeDataRef = useRef<Uint8Array | null>(null);
  const rafRef = useRef<number | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const recordingStartedRef = useRef(0);
  const lastVoiceAtRef = useRef(0);
  const speechStartRef = useRef(0);
  const ignoreVadUntilRef = useRef(0);
  const levelAtRef = useRef(0);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const playbackTokenRef = useRef(0);
  const speakingActiveRef = useRef(false);
  const ttsAbortRef = useRef<AbortController | null>(null);

  const conversationIdRef = useRef<string | null>(conversationId);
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
    setOnline(typeof navigator === "undefined" ? true : navigator.onLine);
    const goOnline = () => {
      setOnline(true);
      if (sessionRef.current && (phaseRef.current === "error" || phaseRef.current === "listening")) {
        setNote("Connection restored. You can continue speaking.");
        updatePhase("listening");
      }
    };
    const goOffline = () => {
      setOnline(false);
      if (sessionRef.current) {
        setNote("Internet connection lost. Voice turns will resume when you are back online.");
        updatePhase("error");
      }
    };
    window.addEventListener("online", goOnline);
    window.addEventListener("offline", goOffline);
    return () => {
      window.removeEventListener("online", goOnline);
      window.removeEventListener("offline", goOffline);
    };
  }, []);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, note]);

  function addTurn(role: Turn["role"], text: string) {
    setTurns((prev) => [...prev, { id: turnId(), role, text }]);
  }

  function stopPlayback() {
    playbackTokenRef.current += 1;
    speakingActiveRef.current = false;
    ttsAbortRef.current?.abort();
    ttsAbortRef.current = null;
    const audio = audioRef.current;
    if (audio) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    setNeedsTap(false);
  }

  function stopMonitor() {
    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    rafRef.current = null;
  }

  function cleanupSession(close: boolean) {
    sessionRef.current = false;
    stopMonitor();
    stopPlayback();
    discardRef.current = true;
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      try {
        recorderRef.current.stop();
      } catch {
        // already stopped
      }
    }
    recorderRef.current = null;
    chunksRef.current = [];
    streamRef.current?.getTracks().forEach((track) => {
      track.enabled = false;
      track.stop();
    });
    streamRef.current = null;
    analyserRef.current = null;
    void audioContextRef.current?.close().catch(() => undefined);
    audioContextRef.current = null;
    speakingActiveRef.current = false;
    processingRef.current = false;
    mutedRef.current = false;
    openingRef.current = false;
    setSessionActive(false);
    setMicLevel(0);
    updatePhase("idle");
    if (close) onCloseRef.current();
  }

  useEffect(() => {
    if (!open) {
      if (sessionRef.current) cleanupSession(false);
      setTurns([]);
      setNote(null);
      setNeedsTap(false);
      updatePhase("idle");
    }
    return () => {
      if (sessionRef.current) cleanupSession(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  async function startRecording() {
    if (!sessionRef.current || mutedRef.current || processingRef.current || recorderRef.current) return;
    const stream = streamRef.current;
    if (!stream) return;
    const mimeType = pickMimeType();
    let recorder: MediaRecorder;
    try {
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    } catch {
      setNote("This browser cannot record audio. Please use Chrome on Android or desktop Chrome.");
      updatePhase("error");
      return;
    }
    chunksRef.current = [];
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunksRef.current.push(event.data);
    };
    recorder.onstop = () => {
      const duration = performance.now() - recordingStartedRef.current;
      const chunks = chunksRef.current;
      const blob = new Blob(chunks, { type: recorder.mimeType || mimeType || "audio/webm" });
      recorderRef.current = null;
      chunksRef.current = [];
      if (discardRef.current || duration < 450 || blob.size < 1200) {
        discardRef.current = false;
        processingRef.current = false;
        if (sessionRef.current) updatePhase(mutedRef.current ? "muted" : "listening");
        return;
      }
      void handleAudio(blob);
    };
    recorder.start(200);
    recorderRef.current = recorder;
    recordingStartedRef.current = performance.now();
    lastVoiceAtRef.current = performance.now();
    speechStartRef.current = 0;
    updatePhase("recording");
  }

  function finishRecording() {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === "inactive") return;
    processingRef.current = true;
    updatePhase("processing");
    try {
      recorder.stop();
    } catch {
      processingRef.current = false;
      updatePhase("listening");
    }
  }

  function errorMessage(err: unknown) {
    if (err instanceof ApiError) {
      if (err.status === 503) {
        return "Sarvam voice is not configured on the server (SARVAM_API_KEY missing). Text chat still works.";
      }
      return err.message;
    }
    if (err instanceof Error && err.name === "AbortError") return "";
    if (err instanceof TypeError) {
      return "Could not reach the voice server. Check your internet connection and try again.";
    }
    return err instanceof Error ? err.message : "Voice conversation failed.";
  }

  async function handleAudio(blob: Blob) {
    if (!sessionRef.current) return;
    setNote(null);
    updatePhase("thinking");
    const extension = blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm";
    const form = new FormData();
    form.append("file", blob, `voice.${extension}`);
    const selectedLanguage = languageRef.current;
    const query = selectedLanguage === "auto" ? "" : `?language=${encodeURIComponent(selectedLanguage)}`;
    try {
      const transcript = await api<{ transcript: string }>(`/voice/transcribe${query}`, {
        method: "POST",
        body: form,
      });
      const text = (transcript.transcript || "").trim();
      if (!text) {
        setNote("Sarvam ne kuch samjha nahi. Thoda paas se, saaf awaaz mein dobara bolein.");
        processingRef.current = false;
        updatePhase("listening");
        return;
      }
      addTurn("user", text);
      const reply = await api<ChatReply>("/assistant/chat", {
        method: "POST",
        body: {
          message: text,
          language: selectedLanguage === "auto" ? null : selectedLanguage,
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
      const message = errorMessage(err);
      if (!message) return;
      setNote(message);
      processingRef.current = false;
      if (sessionRef.current) {
        updatePhase(typeof navigator !== "undefined" && !navigator.onLine ? "error" : "listening");
      }
    }
  }

  async function speakAnswer(answer: string, replyLanguage: ChatLanguage) {
    const text = plainText(answer).slice(0, 1200).trim();
    if (!text) {
      processingRef.current = false;
      updatePhase("listening");
      return;
    }
    const token = ++playbackTokenRef.current;
    const controller = new AbortController();
    ttsAbortRef.current = controller;
    updatePhase("speaking");
    setNeedsTap(false);
    try {
      const data = await api<{ audio_base64: string; mime_type: string }>("/voice/synthesize", {
        method: "POST",
        body: { text, language: replyLanguage },
        signal: controller.signal,
      });
      if (token !== playbackTokenRef.current || !sessionRef.current) return;
      const audio = audioRef.current;
      if (!audio) {
        processingRef.current = false;
        updatePhase("listening");
        return;
      }
      audio.src = `data:${data.mime_type};base64,${data.audio_base64}`;
      audio.onended = () => {
        if (token !== playbackTokenRef.current) return;
        speakingActiveRef.current = false;
        processingRef.current = false;
        ignoreVadUntilRef.current = performance.now() + 450;
        updatePhase("listening");
      };
      audio.onerror = () => {
        if (token !== playbackTokenRef.current) return;
        speakingActiveRef.current = false;
        processingRef.current = false;
        setNote("Sarvam ka audio is browser mein play nahi ho paaya. Transcript upar available hai.");
        updatePhase("listening");
      };
      try {
        await audio.play();
        speakingActiveRef.current = true;
        ignoreVadUntilRef.current = performance.now() + 500;
      } catch {
        speakingActiveRef.current = false;
        setNeedsTap(true);
        setNote("Chrome ne autoplay roka. Neeche 'Play answer' dabayein — phir conversation continue rahegi.");
        updatePhase("paused");
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      const message = errorMessage(err);
      setNote(message || "Sarvam TTS failed. The answer is available as text.");
      processingRef.current = false;
      speakingActiveRef.current = false;
      if (sessionRef.current) updatePhase("listening");
    }
  }

  function interruptForUser() {
    if (!sessionRef.current) return;
    stopPlayback();
    processingRef.current = false;
    ignoreVadUntilRef.current = performance.now() + 180;
    setNote("Aap bol rahe hain — sun raha hoon.");
    void startRecording();
  }

  function monitor() {
    if (!sessionRef.current) return;
    const analyser = analyserRef.current;
    const data = timeDataRef.current;
    if (!analyser || !data) return;
    analyser.getByteTimeDomainData(data);
    let sum = 0;
    for (let i = 0; i < data.length; i += 1) {
      const value = (data[i] - 128) / 128;
      sum += value * value;
    }
    const rms = Math.sqrt(sum / data.length);
    const now = performance.now();
    const current = phaseRef.current;
    if (now - levelAtRef.current > 90) {
      levelAtRef.current = now;
      setMicLevel(Math.min(1, rms * 7));
    }

    if (current === "speaking" && speakingActiveRef.current && now > ignoreVadUntilRef.current) {
      // Allow a spoken interruption, but require a louder, sustained signal so speaker
      // echo from the AI voice does not cut itself off.
      if (rms > 0.11) {
        if (!speechStartRef.current) speechStartRef.current = now;
        if (now - speechStartRef.current > 320) {
          speechStartRef.current = 0;
          interruptForUser();
        }
      } else {
        speechStartRef.current = 0;
      }
    } else if (current === "listening" && !mutedRef.current && now > ignoreVadUntilRef.current) {
      if (rms > 0.035) {
        if (!speechStartRef.current) speechStartRef.current = now;
        if (now - speechStartRef.current > 90) {
          speechStartRef.current = 0;
          void startRecording();
        }
      } else {
        speechStartRef.current = 0;
      }
    } else if (current === "recording") {
      if (rms > 0.03) lastVoiceAtRef.current = now;
      const elapsed = now - recordingStartedRef.current;
      if (elapsed > 28_000) {
        finishRecording();
      } else if (elapsed > 550 && now - lastVoiceAtRef.current > 650) {
        finishRecording();
      }
    }
    rafRef.current = requestAnimationFrame(monitor);
  }

  async function startSession() {
    if (openingRef.current || sessionRef.current) return;
    if (voiceConfigured === false) {
      setNote("Sarvam voice server par configured nahi hai. Text chat use karein.");
      updatePhase("error");
      return;
    }
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setNote("This browser cannot access the microphone. Use HTTPS and a recent Chrome/Safari.");
      updatePhase("error");
      return;
    }
    openingRef.current = true;
    setNote(null);
    setTurns([]);
    setNeedsTap(false);
    updatePhase("requesting");
    try {
      const audio = audioRef.current;
      if (audio) {
        // Start this inside the click instead of awaiting it: iOS keeps the user
        // activation for getUserMedia only if we don't yield first.
        audio.muted = true;
        audio.src = SILENT_WAV;
        void audio
          .play()
          .then(() => {
            audio.pause();
            audio.currentTime = 0;
            audio.muted = false;
          })
          .catch(() => {
            audio.muted = false;
          });
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });
      const AudioContextCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioContextCtor) throw new Error("AudioContext is not available in this browser.");
      const context = new AudioContextCtor();
      if (context.state === "suspended") await context.resume();
      const source = context.createMediaStreamSource(stream);
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      analyser.smoothingTimeConstant = 0.35;
      source.connect(analyser);

      streamRef.current = stream;
      audioContextRef.current = context;
      analyserRef.current = analyser;
      timeDataRef.current = new Uint8Array(analyser.fftSize);
      mutedRef.current = false;
      sessionRef.current = true;
      setSessionActive(true);
      setOnline(navigator.onLine);
      ignoreVadUntilRef.current = performance.now() + 600;
      updatePhase("listening");
      stopMonitor();
      rafRef.current = requestAnimationFrame(monitor);
    } catch (err) {
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
      }
      const denied =
        err instanceof DOMException && (err.name === "NotAllowedError" || err.name === "SecurityError");
      setNote(
        denied
          ? "Microphone permission was declined. Allow microphone access in the browser and try again."
          : "Could not start the microphone. Check that another app is not using it."
      );
      updatePhase("error");
      openingRef.current = false;
    }
  }

  function toggleMute() {
    if (!sessionRef.current) return;
    if (mutedRef.current) {
      mutedRef.current = false;
      streamRef.current?.getAudioTracks().forEach((track) => (track.enabled = true));
      void audioContextRef.current?.resume().catch(() => undefined);
      ignoreVadUntilRef.current = performance.now() + 300;
      setNote(null);
      updatePhase("listening");
      return;
    }
    mutedRef.current = true;
    if (recorderRef.current) {
      discardRef.current = true;
      try {
        recorderRef.current.stop();
      } catch {
        // ignore
      }
    }
    streamRef.current?.getAudioTracks().forEach((track) => (track.enabled = false));
    updatePhase("muted");
    setNote("Microphone muted. AI playback will finish; unmute to speak again.");
  }

  function onOrbClick() {
    if (phase === "idle" || phase === "error") {
      void startSession();
      return;
    }
    if (phase === "muted") {
      toggleMute();
      return;
    }
    if (phase === "speaking" || phase === "paused") {
      stopPlayback();
      processingRef.current = false;
      ignoreVadUntilRef.current = performance.now() + 150;
      updatePhase("listening");
      return;
    }
    if (phase === "listening") {
      void startRecording();
      return;
    }
    if (phase === "recording") {
      finishRecording();
    }
  }

  async function playPausedAnswer() {
    const audio = audioRef.current;
    if (!audio?.src) return;
    try {
      await audio.play();
      speakingActiveRef.current = true;
      setNeedsTap(false);
      setNote(null);
      ignoreVadUntilRef.current = performance.now() + 500;
      updatePhase("speaking");
    } catch {
      setNote("Audio could not start. Check your phone's media volume and try again.");
    }
  }

  function endSession() {
    cleanupSession(true);
  }

  if (!open) return null;

  const orbClass =
    phase === "speaking"
      ? "voice-orb voice-orb-speaking"
      : phase === "listening" || phase === "recording"
      ? "voice-orb voice-orb-listening"
      : phase === "thinking" || phase === "processing"
      ? "voice-orb voice-orb-thinking"
      : phase === "muted"
      ? "voice-orb voice-orb-muted"
      : "voice-orb";

  const showStart = !sessionActive;

  return (
    <div className="fixed inset-0 z-[70] flex flex-col overflow-hidden bg-[#070B1A] text-white">
      <div className="pointer-events-none absolute inset-0 aurora-mesh opacity-70" />
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_18%,rgba(129,140,248,0.20),transparent_38%),radial-gradient(circle_at_15%_85%,rgba(56,189,248,0.10),transparent_45%)]" />

      <header className="relative z-10 flex items-center justify-between px-4 pb-2 pt-[max(1rem,env(safe-area-inset-top))] sm:px-6">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-white/10">
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
              <path d="M3 12h3l2-5 3 10 2-5h8" />
            </svg>
          </span>
          <div>
            <p className="text-[13.5px] font-medium leading-tight">PulseLine Voice</p>
            <p className="text-[10.5px] text-white/55">Hands-free voice · Sarvam</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="hidden items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.06] px-2.5 py-1 text-[10.5px] text-white/70 sm:inline-flex">
            <span className={`h-1.5 w-1.5 rounded-full ${online ? "bg-emerald-300" : "bg-amber-300"}`} />
            {online ? "Online" : "Offline"}
          </span>
          <button
            type="button"
            onClick={endSession}
            className="rounded-full border border-white/15 px-3.5 py-1.5 text-[12px] font-medium text-white/80 transition-colors hover:bg-white/10 focus-ring"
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
              aria-label={
                phase === "speaking"
                  ? "Interrupt and speak"
                  : phase === "listening"
                  ? "Speak now"
                  : phase === "muted"
                  ? "Unmute microphone"
                  : "Start or control voice conversation"
              }
            >
              {phase === "muted" ? (
                <svg viewBox="0 0 24 24" className="h-12 w-12 text-white/80" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
                  <path d="M9 9v3a3 3 0 0 0 5.1 2.1M15 12V6a3 3 0 0 0-5.8-1M5 5l14 14" />
                  <path d="M5.5 11a6.5 6.5 0 0 0 10.2 5.4M12 17.5V21M8.5 21h7" />
                </svg>
              ) : (
                <div className="flex h-12 items-end gap-1.5" aria-hidden="true">
                  {[0, 1, 2, 3, 4].map((index) => (
                    <span
                      key={index}
                      className={`voice-bar w-1.5 rounded-full bg-white/85 ${
                        phase === "speaking" || phase === "recording" || phase === "listening"
                          ? ""
                          : "opacity-45"
                      }`}
                      style={{
                        height: `${18 + (index % 3) * 12}px`,
                        animationDelay: `${index * 0.12}s`,
                        animationPlayState:
                          phase === "speaking" || phase === "listening" || phase === "recording"
                            ? "running"
                            : "paused",
                      }}
                    />
                  ))}
                </div>
              )}
            </button>
          </div>

          <p className="mt-5 min-h-6 text-center text-[15px] font-medium text-white/90" aria-live="polite">
            {PHASE_LABEL[phase]}
          </p>
          <p className="mt-1 max-w-[340px] text-center text-[11.5px] leading-relaxed text-white/50">
            {sessionActive
              ? "Bas bolna shuru karein. Aap AI ki awaaz ke beech mein bhi bol sakte hain."
              : "Start dabayein, microphone allow karein, phir bina button dobara dabaye baat karein."}
          </p>

          {sessionActive && (
            <div className="mt-3 flex h-6 items-end gap-1" aria-hidden>
              {[0, 1, 2, 3, 4, 5, 6, 7, 8].map((index) => (
                <span
                  key={index}
                  className="w-1.5 rounded-full bg-indigo-300/80 transition-all duration-100"
                  style={{
                    height: `${6 + Math.min(18, micLevel * 22) * (0.45 + (index % 4) * 0.18)}px`,
                    opacity: 0.35 + micLevel * 0.65,
                  }}
                />
              ))}
            </div>
          )}

          {note && (
            <div className="mt-4 w-full max-w-[390px] rounded-xl border border-amber-200/20 bg-amber-100/[0.08] px-3.5 py-2.5 text-center text-[11.5px] leading-relaxed text-amber-100/90">
              {note}
            </div>
          )}

          {showStart ? (
            <button
              type="button"
              onClick={() => void startSession()}
              disabled={voiceConfigured === false}
              className="mt-5 inline-flex h-12 items-center justify-center rounded-2xl bg-white px-8 text-[14px] font-bold text-night shadow-[0_16px_40px_-18px_rgba(255,255,255,0.55)] transition-transform active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Start conversation
            </button>
          ) : (
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              {(phase === "listening" || phase === "recording") && (
                <button
                  type="button"
                  onClick={onOrbClick}
                  className="inline-flex h-12 items-center gap-2 rounded-2xl bg-white px-6 text-[13.5px] font-bold text-night shadow-[0_14px_34px_-18px_rgba(255,255,255,0.55)] transition-transform active:scale-[0.98]"
                >
                  <span className="flex h-6 w-6 items-center justify-center rounded-full bg-indigo-600 text-white">
                    <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2">
                      <rect x="9" y="3" width="6" height="11" rx="3" />
                      <path d="M5.5 11a6.5 6.5 0 0 0 13 0" strokeLinecap="round" />
                    </svg>
                  </span>
                  {phase === "recording" ? "Send now" : "Tap to talk"}
                </button>
              )}
              <button
                type="button"
                onClick={toggleMute}
                className="inline-flex h-11 items-center gap-2 rounded-full border border-white/15 bg-white/[0.06] px-4 text-[12.5px] text-white/85 transition-colors hover:bg-white/10 focus-ring"
              >
                {phase === "muted" ? "Unmute" : "Mute"}
              </button>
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
                onClick={endSession}
                className="inline-flex h-11 items-center gap-2 rounded-xl border border-white/15 bg-white/[0.06] px-4 text-[12.5px] font-semibold text-white/80 transition-colors hover:bg-white/10 focus-ring"
              >
                Type instead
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
              Server par Sarvam key configured nahi hai. Text assistant phir bhi kaam karta hai.
            </p>
          )}
        </section>

        <section className="mx-3 mb-3 flex min-h-0 flex-col rounded-2xl border border-white/10 bg-white/[0.045] backdrop-blur-sm sm:mx-5 sm:mb-5 lg:my-5 lg:ml-0">
          <div className="flex items-center justify-between border-b border-white/10 px-4 py-3">
            <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-white/45">
              Live transcript
            </p>
            <span className="text-[10px] text-white/35">{turns.length} turns</span>
          </div>
          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3.5 py-4 sm:px-4">
            {turns.length === 0 ? (
              <div className="flex h-full min-h-[120px] flex-col items-center justify-center px-6 text-center">
                <p className="text-[12px] leading-relaxed text-white/45">
                  Aapki baat aur PulseLine ka jawab yahan dikhega. Boliye — PulseLine aapki awaaz
                  sunkar jawab dega. Har jawab verified records se aata hai.
                </p>
              </div>
            ) : (
              turns.map((turn) => (
                <div
                  key={turn.id}
                  className={`flex ${turn.role === "user" ? "justify-end" : "justify-start"}`}
                >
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
              ))
            )}
            {(phase === "processing" || phase === "thinking") && (
              <div className="flex justify-start">
                <div className="flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.05] px-3 py-1.5">
                  <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-emerald-200" />
                  <span className="text-[10.5px] text-white/55">
                    {phase === "processing" ? "Sarvam sun raha hai…" : "PulseLine soch raha hai…"}
                  </span>
                </div>
              </div>
            )}
            <div ref={transcriptEndRef} />
          </div>
          <div className="border-t border-white/10 px-4 py-2.5 text-[9.5px] leading-relaxed text-white/35">
            Continuous hands-free conversation · it starts when you speak and sends shortly after you
            pause. Answers are spoken with Sarvam. Tap “Type instead” if the microphone is unavailable.
          </div>
        </section>
      </div>

      <audio ref={audioRef} playsInline className="hidden" />
    </div>
  );
}
