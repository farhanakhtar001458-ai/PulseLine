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
    <div className="shrink-0 border-t border-line/70 bg-canvas px-3 pb-[max(10px,env(safe-area-inset-bottom))] pt-3 md:px-6">
      <div className="mx-auto w-full max-w-[780px]">
        <div className="rounded-[22px] border border-line bg-surface shadow-[0_1px_2px_rgba(16,24,26,0.04)] transition-colors focus-within:border-ink/20">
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
            className="block max-h-[200px] min-h-[54px] w-full resize-none bg-transparent px-4 pb-1 pt-4 text-[16px] leading-6 text-ink outline-none placeholder:text-muted/70"
          />

          <div className="flex items-center justify-between gap-2 px-2.5 pb-2.5">
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={onOpenReports}
                aria-label="Read a medical report"
                title="Read a medical report"
                className="inline-flex h-9 w-9 items-center justify-center rounded-full text-muted transition-colors hover:bg-canvas hover:text-ink focus-ring"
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
                    ? "Sarvam voice is not configured on this server — recording still uses the same endpoint"
                    : "Ask by voice (Sarvam Saaras)"
                }
                className={cx(
                  "relative inline-flex h-10 items-center gap-2 rounded-full px-2.5 text-[12px] transition-colors focus-ring",
                  recording
                    ? "bg-alert-soft text-alert"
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
                ) : null}
              </button>
            </div>

            <div className="flex items-center gap-2">
              <span className="hidden text-[10.5px] text-muted sm:inline">
                {busy ? "Generating…" : "Enter to send"}
              </span>
              <button
                type="button"
                onClick={onSend}
                disabled={!canSend}
                aria-label={busy ? "Generating answer" : "Send message"}
                className={cx(
                  "inline-flex h-10 w-10 items-center justify-center rounded-full transition-all focus-ring",
                  canSend ? "bg-ink text-white hover:bg-ink/90 active:scale-[0.97]" : "bg-line/70 text-muted"
                )}
              >
                {busy ? (
                  <span className="h-4 w-4 animate-spin rounded-full border-[1.7px] border-white/40 border-t-white" />
                ) : (
                  <svg viewBox="0 0 24 24" className="h-[17px] w-[17px]" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M12 19V5m0 0-6 6m6-6 6 6" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </button>
            </div>
          </div>
        </div>

        <p className="mt-2 text-center text-[10.5px] leading-relaxed text-muted">
          PulseLine gives navigation and cost information, not diagnosis or prescriptions. In an emergency call{" "}
          <span className="font-medium text-ink">108</span> or <span className="font-medium text-ink">112</span>.
        </p>
      </div>
    </div>
  );
}
