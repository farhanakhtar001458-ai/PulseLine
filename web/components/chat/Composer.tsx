"use client";

import { useEffect, useRef, type KeyboardEvent } from "react";
import { cx } from "@/components/ui";

type ComposerProps = {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  busy: boolean;
  recording: boolean;
  onToggleVoice: () => void;
  onOpenLiveVoice: () => void;
  voiceConfigured: boolean | null;
  onOpenReports: () => void;
  placeholder?: string;
};

export default function Composer({
  value,
  onChange,
  onSend,
  busy,
  recording,
  onToggleVoice,
  onOpenLiveVoice,
  voiceConfigured,
  onOpenReports,
  placeholder = "Message PulseLine…",
}: ComposerProps) {
  const ref = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    node.style.height = "0px";
    node.style.height = `${Math.min(node.scrollHeight, 200)}px`;
  }, [value]);

  const canSend = value.trim().length > 0 && !busy;

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (canSend) onSend();
    }
  }

  return (
    <div className="shrink-0 px-3 pb-[max(10px,env(safe-area-inset-bottom))] pt-2.5 md:px-6">
      <div className="mx-auto w-full max-w-[780px]">
        <div className="glass-panel rounded-[26px] p-1.5 transition-shadow focus-within:border-accent/35 focus-within:shadow-[0_20px_46px_-30px_rgba(8,127,140,0.55)] focus-within:ring-4 focus-within:ring-accent/10">
          <label htmlFor="chat-composer" className="sr-only">
            Message PulseLine
          </label>
          <textarea
            id="chat-composer"
            ref={ref}
            value={value}
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={handleKeyDown}
            rows={1}
            placeholder={placeholder}
            enterKeyHint="send"
            autoComplete="off"
            onFocus={() => {
              window.setTimeout(() => ref.current?.scrollIntoView({ block: "nearest" }), 250);
            }}
            aria-label="Message PulseLine"
            className="block max-h-[200px] min-h-[52px] w-full resize-none bg-transparent px-3.5 pb-1 pt-3 text-[16px] leading-6 text-ink outline-none placeholder:text-muted/70"
          />

          <div className="flex items-center justify-between gap-2 px-1.5 pb-1">
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={onOpenReports}
                aria-label="Read a medical report"
                title="Read a medical report"
                className="inline-flex h-10 w-10 items-center justify-center rounded-xl text-muted transition-colors hover:bg-canvas hover:text-ink focus-ring"
              >
                <svg viewBox="0 0 24 24" className="h-[19px] w-[19px]" fill="none" stroke="currentColor" strokeWidth="1.7">
                  <path d="M8.5 12.5 13 8a3 3 0 1 1 4.24 4.24l-6.36 6.36a5 5 0 0 1-7.07-7.07l6.36-6.36" strokeLinecap="round" />
                </svg>
              </button>

              <button
                type="button"
                onClick={onToggleVoice}
                aria-label={recording ? "Stop recording and transcribe" : "Ask by voice"}
                aria-pressed={recording}
                title={
                  voiceConfigured === false
                    ? "Sarvam voice is not configured on this server"
                    : "Ask by voice (Sarvam Saaras)"
                }
                className={cx(
                  "relative inline-flex h-10 items-center gap-2 rounded-xl px-2.5 text-[12px] font-semibold transition-colors focus-ring",
                  recording
                    ? "bg-alert-soft text-alert ring-1 ring-alert/20"
                    : "text-muted hover:bg-canvas hover:text-ink"
                )}
              >
                <svg viewBox="0 0 24 24" className="h-[19px] w-[19px]" fill="none" stroke="currentColor" strokeWidth="1.7">
                  <rect x="9" y="3" width="6" height="11" rx="3" />
                  <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7" strokeLinecap="round" />
                </svg>
                {recording ? (
                  <span className="flex items-center gap-1.5 pr-1">
                    <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-alert" />
                    Stop
                  </span>
                ) : (
                  <span className="hidden pr-1 sm:inline">Speak</span>
                )}
              </button>
            </div>

            <div className="flex items-center gap-2">
              <span className="hidden text-[10.5px] text-muted sm:inline">
                {busy ? "Searching PulseLine…" : "Enter to send"}
              </span>
              <button
                type="button"
                onClick={onOpenLiveVoice}
                aria-label="Start a live voice call"
                title="Live voice call — hands-free, answers spoken back"
                className="inline-flex h-11 items-center gap-2 rounded-xl border border-white/30 bg-[rgba(8,127,140,0.92)] px-3.5 text-[12.5px] font-semibold text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.34)] transition-colors hover:bg-accent-deep focus-ring"
              >
                <svg viewBox="0 0 24 24" className="h-[17px] w-[17px]" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round">
                  <path d="M4 11v2M8 7v10M12 4v16M16 8v8M20 11v2" />
                </svg>
                Live
              </button>
              <button
                type="button"
                onClick={onSend}
                disabled={!canSend}
                aria-label={busy ? "Generating answer" : "Send message"}
                className={cx(
                  "inline-flex h-11 w-11 items-center justify-center rounded-xl transition-all focus-ring",
                  canSend
                    ? "bg-accent text-white hover:bg-accent-deep active:scale-[0.97]"
                    : "bg-line/70 text-muted"
                )}
              >
                {busy ? (
                  <span className="h-4 w-4 animate-spin rounded-full border-[1.7px] border-white/40 border-t-white" />
                ) : (
                  <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M12 19V5m0 0-6 6m6-6 6 6" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </button>
            </div>
          </div>
        </div>

        <p className="mt-2 text-center text-[10.5px] leading-relaxed text-muted/90">
          Prices come from verified records, never from the model · Not diagnosis or prescriptions ·
          Emergency <span className="font-semibold text-ink">108</span> / <span className="font-semibold text-ink">112</span>
        </p>
      </div>
    </div>
  );
}
