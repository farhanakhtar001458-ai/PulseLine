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
  ...props
}: {
  children: React.ReactNode;
  className?: string;
  as?: "div" | "section" | "article" | "li";
} & Omit<React.HTMLAttributes<HTMLElement>, "children" | "className">) {
  const Component = Tag as React.ElementType;
  return (
    <Component
      className={cx(
        "rounded-2xl border border-line/85 bg-surface shadow-card",
        className
      )}
      {...props}
    >
      {children}
    </Component>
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
  size?: "sm" | "md" | "lg";
}) {
  const base =
    "inline-flex items-center justify-center gap-2 rounded-xl font-semibold tracking-[-0.01em] transition-all duration-150 focus-ring disabled:opacity-50 disabled:cursor-not-allowed active:scale-[0.985]";
  const variants = {
    primary:
      "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-[0_10px_24px_-14px_rgba(79,70,229,0.85)] hover:from-indigo-500 hover:to-violet-500 hover:shadow-[0_14px_30px_-14px_rgba(79,70,229,0.9)]",
    secondary:
      "border border-line bg-surface text-ink hover:border-accent/35 hover:bg-accent-soft/60",
    ghost: "text-muted hover:bg-canvas hover:text-ink",
    danger: "bg-alert text-white shadow-[0_10px_24px_-16px_rgba(225,29,72,0.8)] hover:brightness-105",
  } as const;
  const sizes = {
    sm: "h-10 px-4 text-[13px]",
    md: "h-12 px-5 text-[15px]",
    lg: "h-14 px-7 text-base",
  } as const;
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
  size = "md",
  className,
}: {
  href: string;
  children: React.ReactNode;
  variant?: "primary" | "secondary" | "ghost";
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const variants = {
    primary:
      "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-[0_10px_24px_-14px_rgba(79,70,229,0.8)] hover:from-indigo-500 hover:to-violet-500",
    secondary: "border border-line bg-surface text-ink hover:border-accent/35 hover:bg-accent-soft/60",
    ghost: "text-muted hover:bg-canvas hover:text-ink",
  } as const;
  const sizes = {
    sm: "h-10 px-4 text-[13px]",
    md: "h-12 px-5 text-[15px]",
    lg: "h-14 px-7 text-base",
  } as const;
  return (
    <Link
      href={href}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-xl font-semibold tracking-[-0.01em] transition-all duration-150 focus-ring active:scale-[0.985]",
        variants[variant],
        sizes[size],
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
  tone?: "neutral" | "accent" | "gold" | "alert" | "info" | "mint";
  dot?: boolean;
  title?: string;
}) {
  const tones = {
    neutral: "bg-canvas text-muted border-line",
    accent: "bg-accent-soft text-accent-deep border-accent/20",
    gold: "bg-gold-soft text-[#8a4b05] border-gold/25",
    alert: "bg-alert-soft text-alert border-alert/20",
    info: "bg-info-soft text-info border-info/20",
    mint: "bg-mint-soft text-mint border-mint/20",
  } as const;
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold tracking-[0.01em]",
        tones[tone]
      )}
    >
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current opacity-80" />}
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
    <div className="space-y-2">
      <label htmlFor={htmlFor} className="block text-[11px] font-semibold uppercase tracking-[0.11em] text-muted">
        {label}
      </label>
      {children}
      {hint && <p className="text-[12px] leading-relaxed text-muted">{hint}</p>}
    </div>
  );
}

const control =
  "h-12 w-full rounded-xl border border-line bg-surface px-4 text-[15px] text-ink placeholder:text-muted/60 focus-ring focus:border-accent/45";

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(control, props.className)} />;
}

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      {...props}
      className={cx(
        control,
        "appearance-none bg-[url('data:image/svg+xml;charset=utf-8,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2020%2020%22%20fill%3D%22none%22%20stroke%3D%22%235D6B85%22%20stroke-width%3D%221.8%22%3E%3Cpath%20d%3D%22m5%207%205%205%205-5%22%2F%3E%3C%2Fsvg%3E')] bg-[length:18px] bg-[right_0.85rem_center] bg-no-repeat pr-10",
        props.className
      )}
    >
      {props.children}
    </select>
  );
}

export function Textarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...props}
      className={cx(control, "h-auto min-h-[108px] resize-y py-3 leading-relaxed", props.className)}
    />
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("animate-pulse-soft rounded-xl bg-line/60", className)} />;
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
    <div className="rounded-2xl border border-dashed border-line bg-surface/70 p-8 text-center">
      <p className="font-display text-base font-semibold text-ink">{title}</p>
      <p className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-muted">{body}</p>
      {action && <div className="mt-5 flex justify-center">{action}</div>}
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
          <p className="mb-2 inline-flex items-center gap-2 rounded-full bg-accent-soft px-3 py-1 text-[10.5px] font-bold uppercase tracking-[0.16em] text-accent-deep">
            <span className="h-1.5 w-1.5 rounded-full bg-accent" />
            {eyebrow}
          </p>
        )}
        <h2 className="font-display text-[28px] font-bold leading-[1.1] tracking-[-0.03em] text-ink sm:text-[34px]">
          {title}
        </h2>
        {description && <p className="mt-2 max-w-2xl text-[14.5px] leading-relaxed text-muted">{description}</p>}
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
      <p className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-muted">{label}</p>
      <p
        className={cx(
          "tabular mt-1.5 text-[22px] font-bold tracking-[-0.03em]",
          tone === "accent" ? "text-accent" : "text-ink"
        )}
      >
        {value}
      </p>
      {sub && <p className="mt-1 text-[12px] leading-relaxed text-muted">{sub}</p>}
    </div>
  );
}

export function DataNote({ children, tone = "neutral" }: { children: React.ReactNode; tone?: "neutral" | "warn" }) {
  return (
    <p
      className={cx(
        "rounded-xl border px-3.5 py-2.5 text-[12px] leading-relaxed",
        tone === "warn" ? "border-gold/30 bg-gold-soft/70 text-[#6b3d06]" : "border-line bg-canvas text-muted"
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
    <div className="flex items-center gap-2.5">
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
      <span className="text-[12px] font-semibold text-ink">{label}</span>
    </div>
  );
}

export function ErrorNote({ message }: { message: string | null | undefined }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-xl border border-alert/25 bg-alert-soft px-3.5 py-2.5 text-[12px] leading-relaxed text-alert">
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
