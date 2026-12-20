"use client";

import Link from "next/link";
import React from "react";

/* ------------------------------------------------------------------ primitives */

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

export function Card({
  children,
  className,
  as: Tag = "div",
}: {
  children: React.ReactNode;
  className?: string;
  as?: "div" | "section" | "article" | "li";
}) {
  return (
    <Tag
      className={cx(
        "rounded-xl border border-line bg-surface shadow-card",
        className
      )}
    >
      {children}
    </Tag>
  );
}

export function Button({
  children,
  variant = "primary",
  size = "md",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
}) {
  const base =
    "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-all duration-150 focus-ring disabled:opacity-50 disabled:cursor-not-allowed";
  const variants = {
    primary:
      "bg-accent text-white hover:bg-accent-deep shadow-[0_1px_0_rgba(255,255,255,0.12)_inset]",
    secondary:
      "border border-line bg-surface text-ink hover:border-ink/25 hover:bg-canvas",
    ghost: "text-muted hover:text-ink hover:bg-canvas",
    danger: "bg-alert text-white hover:brightness-95",
  } as const;
  const sizes = { sm: "h-8 px-3 text-[13px]", md: "h-10 px-4 text-sm" } as const;
  return (
    <button className={cx(base, variants[variant], sizes[size], className)} {...props}>
      {children}
    </button>
  );
}

export function LinkButton({
  href,
  children,
  variant = "primary",
  className,
}: {
  href: string;
  children: React.ReactNode;
  variant?: "primary" | "secondary" | "ghost";
  className?: string;
}) {
  const variants = {
    primary: "bg-accent text-white hover:bg-accent-deep",
    secondary: "border border-line bg-surface text-ink hover:bg-canvas",
    ghost: "text-muted hover:text-ink",
  } as const;
  return (
    <Link
      href={href}
      className={cx(
        "inline-flex h-10 items-center justify-center gap-2 rounded-lg px-4 text-sm font-medium transition-colors focus-ring",
        variants[variant],
        className
      )}
    >
      {children}
    </Link>
  );
}

export function Badge({
  children,
  tone = "neutral",
  dot = false,
  title,
}: {
  children: React.ReactNode;
  tone?: "neutral" | "accent" | "gold" | "alert" | "info";
  dot?: boolean;
  title?: string;
}) {
  const tones = {
    neutral: "bg-canvas text-muted border-line",
    accent: "bg-accent-soft text-accent-deep border-accent/20",
    gold: "bg-gold-soft text-[#6b5312] border-gold/25",
    alert: "bg-alert-soft text-alert border-alert/20",
    info: "bg-info-soft text-info border-info/20",
  } as const;
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium tracking-[0.02em]",
        tones[tone]
      )}
    >
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current opacity-70" />}
      {children}
    </span>
  );
}

export function Field({
  label,
  hint,
  children,
  htmlFor,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
  htmlFor?: string;
}) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={htmlFor} className="block text-[12px] font-medium uppercase tracking-[0.08em] text-muted">
        {label}
      </label>
      {children}
      {hint && <p className="text-[12px] leading-relaxed text-muted">{hint}</p>}
    </div>
  );
}

const control =
  "h-10 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink placeholder:text-muted/60 focus-ring focus:border-accent/40";

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(control, props.className)} />;
}

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select {...props} className={cx(control, "appearance-none bg-[right_0.6rem_center] pr-8", props.className)}>
      {props.children}
    </select>
  );
}

export function Textarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...props}
      className={cx(control, "h-auto min-h-[96px] resize-y py-2.5 leading-relaxed", props.className)}
    />
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("animate-pulse-soft rounded-md bg-line/60", className)} />;
}

export function EmptyState({
  title,
  body,
  action,
}: {
  title: string;
  body: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-dashed border-line bg-surface/60 p-8 text-center">
      <p className="text-sm font-medium text-ink">{title}</p>
      <p className="mx-auto mt-1 max-w-md text-sm leading-relaxed text-muted">{body}</p>
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  );
}

export function SectionHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        {eyebrow && (
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">
            {eyebrow}
          </p>
        )}
        <h2 className="font-display text-2xl leading-tight tracking-[-0.01em] text-ink">{title}</h2>
        {description && <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function Stat({
  label,
  value,
  sub,
  tone = "default",
}: {
  label: string;
  value: React.ReactNode;
  sub?: string;
  tone?: "default" | "accent";
}) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <p className="text-[11px] font-medium uppercase tracking-[0.1em] text-muted">{label}</p>
      <p className={cx("tabular mt-1.5 text-2xl font-semibold tracking-[-0.02em]",
        tone === "accent" ? "text-accent" : "text-ink")}>{value}</p>
      {sub && <p className="mt-1 text-[12px] leading-relaxed text-muted">{sub}</p>}
    </div>
  );
}

export function DataNote({ children, tone = "neutral" }: { children: React.ReactNode; tone?: "neutral" | "warn" }) {
  return (
    <p
      className={cx(
        "rounded-lg border px-3 py-2 text-[12px] leading-relaxed",
        tone === "warn" ? "border-gold/30 bg-gold-soft/60 text-[#5f4a10]" : "border-line bg-canvas text-muted"
      )}
    >
      {children}
    </p>
  );
}

export function ConfidenceMeter({ level, label }: { level?: string; label?: string }) {
  const steps = ["insufficient", "low", "medium", "high"];
  const index = Math.max(0, steps.indexOf(level || "insufficient"));
  return (
    <div className="flex items-center gap-2">
      <div className="flex gap-1" aria-hidden>
        {steps.map((step, i) => (
          <span
            key={step}
            className={cx(
              "h-1.5 w-6 rounded-full",
              i <= index && index > 0
                ? level === "high"
                  ? "bg-accent"
                  : level === "medium"
                  ? "bg-gold"
                  : "bg-alert/70"
                : "bg-line"
            )}
          />
        ))}
      </div>
      <span className="text-[12px] font-medium text-ink">{label}</span>
    </div>
  );
}

export function ErrorNote({ message }: { message: string | null | undefined }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-lg border border-alert/25 bg-alert-soft px-3 py-2 text-[12px] leading-relaxed text-alert">
      {message}
    </p>
  );
}

export function money(value: number | null | undefined) {
  if (value === null || value === undefined) return "—";
  return `₹${Math.round(value).toLocaleString("en-IN")}`;
}

export function dateShort(value: string | null | undefined) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) return value;
  return parsed.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}
