"use client";

/**
 * One shared <audio> element for live voice.
 *
 * iOS and Android only allow audio playback that was started inside a user
 * gesture, so the composer's Live button primes this element synchronously in
 * its click handler (`primeVoiceAudio`) before the overlay mounts. The overlay
 * then plays its answers through the very same element, which is already
 * unlocked. Keeping a single element also means the two voice transports
 * (browser captions and the server VAD loop) can never overlap in playback.
 */

const SILENT_WAV =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAgD4AAAB9AAACABAAZGF0YQAAAAA=";

let element: HTMLAudioElement | null = null;
let primed = false;

export function voiceAudio(): HTMLAudioElement | null {
  if (typeof window === "undefined") return null;
  if (!element) {
    element = document.createElement("audio");
    element.setAttribute("playsinline", "");
    element.preload = "auto";
    element.style.display = "none";
    document.body.appendChild(element);
  }
  return element;
}

export function isVoiceAudioPrimed() {
  return primed;
}

/** Must be called synchronously from a user gesture (pointerup/click). */
export async function primeVoiceAudio(): Promise<boolean> {
  const audio = voiceAudio();
  if (!audio) return false;
  try {
    audio.muted = true;
    audio.src = SILENT_WAV;
    await audio.play();
    audio.pause();
    audio.currentTime = 0;
    audio.muted = false;
    primed = true;
    return true;
  } catch {
    audio.muted = false;
    primed = false;
    return false;
  }
}

/** Detach the current source without touching the element's unlocked state. */
export function resetVoiceAudio() {
  const audio = voiceAudio();
  if (!audio) return;
  audio.onended = null;
  audio.onerror = null;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
}
