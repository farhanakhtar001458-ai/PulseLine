"use client";

import Link from "next/link";
import React from "react";

/* ============================================================================
   PulseLine 2.0 — clinical primitives.
   Every export that existed before is still here with the same signature.
   ========================================================================== */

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
    <Component className={cx("rounded-2xl border border-line bg-surface", className)} {...props}>
      {children}
    </Component>
  );
}

const buttonBase =
  "inline-flex items-center justify-center gap-2 rounded-xl font-semibold tracking-[-0.01em] transition-colors duration-150 focus-ring disabled:opacity-50 disabled:cursor-not-allowed select-none";

const buttonVariants = {
  primary: "bg-accent text-white hover:bg-accent-deep active:bg-accent-deep shadow-[0_1px_2px_rgba(7,84,91,0.35)]",
  secondary: "border border-line bg-surface text-ink hover:border-accent/40 hover:bg-mint-soft/60",
  ghost: "text-muted hover:bg-canvas hover:text-ink",
  danger: "bg-alert text-white hover:bg-[#8f1b27]",
  quiet: "bg-accent-soft text-accent-deep hover:bg-[#d7efe9]",
} as const;

const buttonSizes = {
  sm: "h-9 px-3.5 text-[13px]",
  md: "h-11 px-4 text-[14px]",
  lg: "h-12 px-6 text-[15px]",
} as const;

export function Button({
  children,
  variant = "primary",
  size = "md",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: keyof typeof buttonVariants;
  size?: keyof typeof buttonSizes;
}) {
  return (
    <button className={cx(buttonBase, buttonVariants[variant], buttonSizes[size], className)} {...props}>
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
  variant?: "primary" | "secondary" | "ghost" | "quiet";
  size?: keyof typeof buttonSizes;
  className?: string;
}) {
  return (
    <Link href={href} className={cx(buttonBase, buttonVariants[variant], buttonSizes[size], className)}>
      {children}
    </Link>
  );
}

export function Badge({
  children,
  tone = "neutral",
  dot = false,
  title,
  className,
}: {
  children: React.ReactNode;
  tone?: "neutral" | "accent" | "gold" | "alert" | "info" | "mint" | "success" | "warning" | "danger";
  dot?: boolean;
  title?: string;
  className?: string;
}) {
  const tones = {
    neutral: "bg-canvas text-muted border-line",
    accent: "bg-accent-soft text-accent-deep border-accent/20",
    gold: "bg-gold-soft text-gold border-gold/25",
    warning: "bg-gold-soft text-gold border-gold/25",
    alert: "bg-alert-soft text-alert border-alert/20",
    danger: "bg-alert-soft text-alert border-alert/20",
    info: "bg-info-soft text-info border-info/20",
    mint: "bg-mint-soft text-mint border-mint/20",
    success: "bg-mint-soft text-mint border-mint/20",
  } as const;
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-[3px] text-[11px] font-semibold leading-[1.5] tracking-[0.01em]",
        tones[tone],
        className
      )}
    >
      {dot && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-current opacity-80" aria-hidden />}
      {children}
    </span>
  );
}

/* ------------------------------------------------------------- page scaffolding */

export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-3">
      <ol className="flex flex-wrap items-center gap-1.5 text-[12px] text-muted">
        {items.map((item, index) => (
          <li key={`${item.label}-${index}`} className="flex items-center gap-1.5">
            {index > 0 && <span aria-hidden className="text-line">/</span>}
            {item.href ? (
              <Link href={item.href} className="rounded hover:text-accent-deep focus-ring">
                {item.label}
              </Link>
            ) : (
              <span aria-current="page" className="font-medium text-ink">
                {item.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
  breadcrumbs,
  className,
}: {
  eyebrow?: React.ReactNode;
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  breadcrumbs?: { label: string; href?: string }[];
  className?: string;
}) {
  return (
    <header className={cx("mb-6", className)}>
      {breadcrumbs && (
        <div className="lg:hidden">
          <Breadcrumbs items={breadcrumbs} />
        </div>
      )}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0">
          {eyebrow && (
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">
              {eyebrow}
            </p>
          )}
          <h1 className="font-display text-[26px] font-semibold leading-[1.15] tracking-[-0.02em] text-ink sm:text-[32px]">
            {title}
          </h1>
          {description && (
            <p className="mt-2 max-w-2xl text-[14px] leading-relaxed text-muted">{description}</p>
          )}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
      </div>
    </header>
  );
}

export function Toolbar({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div
      className={cx(
        "flex flex-col gap-3 rounded-2xl border border-line bg-surface p-3.5 sm:flex-row sm:flex-wrap sm:items-end",
        className
      )}
    >
      {children}
    </div>
  );
}

/* ------------------------------------------------------------------ disclosure */

export function Notice({
  title,
  children,
  tone = "info",
  action,
  className,
}: {
  title?: React.ReactNode;
  children?: React.ReactNode;
  tone?: "info" | "success" | "warning" | "danger" | "neutral";
  action?: React.ReactNode;
  className?: string;
}) {
  const tones = {
    info: "border-info/25 bg-info-soft text-[#1c4f83]",
    success: "border-mint/25 bg-mint-soft text-[#0f5f42]",
    warning: "border-gold/30 bg-gold-soft text-[#7c4c07]",
    danger: "border-alert/25 bg-alert-soft text-[#8f1b27]",
    neutral: "border-line bg-canvas text-muted",
  } as const;
  return (
    <div className={cx("rounded-xl border px-3.5 py-3 text-[12.5px] leading-relaxed", tones[tone], className)}>
      {title && <p className="mb-0.5 text-[13px] font-semibold">{title}</p>}
      {children}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ form fields */

export function Field({
  label,
  hint,
  children,
  htmlFor,
  className,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
  htmlFor?: string;
  className?: string;
}) {
  return (
    <div className={cx("space-y-1.5", className)}>
      <label htmlFor={htmlFor} className="block text-[12px] font-semibold text-ink">
        {label}
      </label>
      {children}
      {hint && <p className="text-[12px] leading-relaxed text-muted">{hint}</p>}
    </div>
  );
}

const control =
  "h-11 w-full rounded-xl border border-line bg-surface px-3.5 text-[15px] text-ink placeholder:text-muted/70 transition-colors hover:border-[#cfdedb] focus-ring focus:border-accent/50 disabled:bg-canvas disabled:text-muted";

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(control, props.className)} />;
}

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      {...props}
      className={cx(
        control,
        "appearance-none bg-[url('data:image/svg+xml;charset=utf-8,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2020%2020%22%20fill%3D%22none%22%20stroke%3D%22%2362757B%22%20stroke-width%3D%221.8%22%20stroke-linecap%3D%22round%22%3E%3Cpath%20d%3D%22m5%207%205%205%205-5%22%2F%3E%3C%2Fsvg%3E')] bg-[length:18px] bg-[right_0.8rem_center] bg-no-repeat pr-9",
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
      className={cx(control, "h-auto min-h-[100px] resize-y py-2.5 leading-relaxed", props.className)}
    />
  );
}

/* ------------------------------------------------------------------ feedback UI */

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("animate-pulse-soft rounded-xl bg-line/70", className)} aria-hidden />;
}

export function EmptyState({
  title,
  body,
  action,
  icon,
}: {
  title: string;
  body: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-dashed border-line bg-surface px-6 py-10 text-center">
      {icon && <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-xl bg-mint-soft text-accent-deep">{icon}</div>}
      <p className="font-display text-[15px] font-semibold text-ink">{title}</p>
      <p className="mx-auto mt-1.5 max-w-md text-[13px] leading-relaxed text-muted">{body}</p>
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  );
}

export function ErrorNote({ message }: { message: string | null | undefined }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-xl border border-alert/25 bg-alert-soft px-3.5 py-2.5 text-[12.5px] leading-relaxed text-[#8f1b27]">
      {message}
    </p>
  );
}

/* ------------------------------------------------------------------ data display */

export function SectionHeading({
  eyebrow,
  title,
  description,
  action,
  level = 2,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  action?: React.ReactNode;
  level?: 2 | 3;
}) {
  const Tag = level === 2 ? "h2" : "h3";
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        {eyebrow && (
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">
            {eyebrow}
          </p>
        )}
        <Tag className="font-display text-[19px] font-semibold tracking-[-0.02em] text-ink sm:text-[21px]">
          {title}
        </Tag>
        {description && <p className="mt-1.5 max-w-2xl text-[13px] leading-relaxed text-muted">{description}</p>}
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
      <p className="text-[11px] font-medium uppercase tracking-[0.08em] text-muted">{label}</p>
      <p
        className={cx(
          "tabular mt-1 text-[22px] font-semibold tracking-[-0.02em]",
          tone === "accent" ? "text-accent-deep" : "text-ink"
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
        tone === "warn" ? "border-gold/30 bg-gold-soft text-[#7c4c07]" : "border-line bg-canvas text-muted"
      )}
    >
      {children}
    </p>
  );
}

/** Honest provenance chip — the anti-fabrication contract rendered as UI. */
export function Provenance({
  kind,
  label,
  className,
}: {
  kind: "verified_price" | "modelled_estimate" | "government_rate" | "no_price_data" | "insufficient";
  label?: string;
  className?: string;
}) {
  const map = {
    verified_price: { tone: "success" as const, text: "Published price" },
    government_rate: { tone: "info" as const, text: "Government rate" },
    modelled_estimate: { tone: "warning" as const, text: "Modelled estimate" },
    no_price_data: { tone: "neutral" as const, text: "No price on record" },
    insufficient: { tone: "neutral" as const, text: "Insufficient data" },
  };
  const entry = map[kind];
  return (
    <Badge tone={entry.tone} dot className={className}>
      {label ?? entry.text}
    </Badge>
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

/* ------------------------------------------------------------------ navigation */

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  label = "Sections",
}: {
  tabs: { id: T; label: string; hint?: string }[];
  value: T;
  onChange: (id: T) => void;
  label?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={label}
      className="flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-1"
    >
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          aria-selected={value === tab.id}
          onClick={() => onChange(tab.id)}
          className={cx(
            "min-h-[40px] shrink-0 rounded-lg px-3.5 py-2 text-[13px] font-medium transition-colors focus-ring",
            value === tab.id ? "bg-accent-soft text-accent-deep" : "text-muted hover:bg-canvas hover:text-ink"
          )}
        >
          {tab.label}
          {tab.hint && <span className="ml-1.5 text-[11px] opacity-70">{tab.hint}</span>}
        </button>
      ))}
    </div>
  );
}

export function Stepper({
  steps,
  current,
  onSelect,
}: {
  steps: string[];
  current: number;
  onSelect?: (index: number) => void;
}) {
  return (
    <ol className="scroll-soft flex gap-1.5 overflow-x-auto pb-1" aria-label="Progress">
      {steps.map((step, index) => {
        const done = index < current;
        const active = index === current;
        return (
          <li key={step} className="shrink-0">
            <button
              type="button"
              onClick={() => onSelect?.(index)}
              disabled={!onSelect || index > current}
              aria-current={active ? "step" : undefined}
              className={cx(
                "flex items-center gap-2 rounded-full border px-3 py-1.5 text-[12px] font-medium transition-colors focus-ring disabled:cursor-default",
                active && "border-accent/40 bg-accent-soft text-accent-deep",
                done && "border-mint/30 bg-mint-soft text-[#0f5f42]",
                !active && !done && "border-line bg-surface text-muted"
              )}
            >
              <span
                className={cx(
                  "flex h-5 w-5 items-center justify-center rounded-full text-[10.5px] font-bold",
                  active ? "bg-accent text-white" : done ? "bg-mint text-white" : "bg-canvas text-muted"
                )}
              >
                {done ? "✓" : index + 1}
              </span>
              {step}
            </button>
          </li>
        );
      })}
    </ol>
  );
}

/* ------------------------------------------------------------------ overlays */

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  wide,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  wide?: boolean;
}) {
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    const previous = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      previous?.focus?.();
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-ink/35 p-0 backdrop-blur-[2px] sm:items-center sm:p-6">
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        className={cx(
          "max-h-[92vh] w-full overflow-y-auto rounded-t-2xl border border-line bg-surface shadow-lift scroll-soft sm:rounded-2xl",
          wide ? "sm:max-w-3xl" : "sm:max-w-lg"
        )}
      >
        <div className="flex items-center justify-between gap-4 border-b border-line px-5 py-3.5">
          <h2 className="font-display text-[15px] font-semibold text-ink">{title}</h2>
          <button
            onClick={onClose}
            aria-label="Close"
            className="flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-canvas hover:text-ink focus-ring"
          >
            <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={1.8}>
              <path d="m5 5 10 10M15 5 5 15" strokeLinecap="round" />
            </svg>
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-line px-5 py-3.5">{footer}</div>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ formatting */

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
