"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Brand } from "@/components/Shell";
import { Button, ErrorNote, Notice, cx } from "@/components/ui";

type Mode = "login" | "signup";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const REMEMBER_KEY = "pulseline_auth_remember_email";

function passwordChecks(value: string) {
  const len = value.length >= 8;
  const letter = /[A-Za-z]/.test(value);
  const num = /\d/.test(value);
  const spec = /[^A-Za-z0-9]/.test(value);
  return { len, letter, num, spec, score: [len, letter, num, spec].filter(Boolean).length };
}

export default function GlassAuth({ initialMode = "login" }: { initialMode?: Mode }) {
  const router = useRouter();
  const { login, register, logout } = useAuth();

  const [mode, setMode] = useState<Mode>(initialMode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [remember, setRemember] = useState(false);
  const [language, setLanguage] = useState<"en" | "hi" | "hinglish">("en");
  const [aiConsent, setAiConsent] = useState(false);
  const [terms, setTerms] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  const [errors, setErrors] = useState<{ name?: string; email?: string; password?: string; confirm?: string }>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [session, setSession] = useState<{ name: string; email: string; time: string } | null>(null);

  const redirectTimer = useRef<number | null>(null);
  const initialModeRef = useRef<Mode>(initialMode);

  useEffect(() => {
    try {
      const savedEmail = localStorage.getItem(REMEMBER_KEY);
      if (savedEmail) {
        setEmail(savedEmail);
        setRemember(true);
      }
    } catch {
      /* storage unavailable */
    }
    return () => {
      if (redirectTimer.current) window.clearTimeout(redirectTimer.current);
    };
  }, []);

  useEffect(() => {
    if (initialModeRef.current === initialMode) return;
    initialModeRef.current = initialMode;
    setMode(initialMode);
  }, [initialMode]);

  const switchMode = useCallback((next: Mode) => {
    setMode(next);
    setErrors({});
    setGeneralError(null);
    setPassword("");
    setConfirm("");
    setShowPassword(false);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.pathname = next === "signup" ? "/register" : "/login";
      window.history.replaceState(window.history.state, "", url.toString());
    }
  }, []);

  const checks = passwordChecks(password);
  const strength = checks.score;
  const strengthLabel = strength <= 1 ? "Weak" : strength === 2 ? "Fair" : strength === 3 ? "Good" : "Strong";
  const strengthColor =
    strength <= 1 ? "bg-alert" : strength === 2 ? "bg-gold" : strength === 3 ? "bg-info" : "bg-mint";
  const strengthText =
    strength <= 1 ? "text-alert" : strength === 2 ? "text-gold" : strength === 3 ? "text-info" : "text-mint";

  const safeNext = (): string | null => {
    if (typeof window === "undefined") return null;
    const raw = new URLSearchParams(window.location.search).get("next");
    if (!raw || !raw.startsWith("/") || raw.startsWith("//")) return null;
    return raw;
  };

  const finish = (displayName: string, address: string, target: string) => {
    setSession({
      name: displayName,
      email: address,
      time: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
    });
    if (redirectTimer.current) window.clearTimeout(redirectTimer.current);
    redirectTimer.current = window.setTimeout(() => router.replace(target), 900);
  };

  const handleSignOutRetry = async () => {
    if (redirectTimer.current) {
      window.clearTimeout(redirectTimer.current);
      redirectTimer.current = null;
    }
    await logout();
    setSession(null);
    setPassword("");
    setConfirm("");
    switchMode("login");
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;

    const found: typeof errors = {};
    if (mode === "signup" && name.trim().length < 2) {
      found.name = "Please enter at least 2 characters for your name.";
    }
    if (!EMAIL_RE.test(email.trim())) {
      found.email = "Please enter a valid email address.";
    }
    if (mode === "signup") {
      if (password.length < 8) {
        found.password = "Password must be at least 8 characters.";
      } else if (new TextEncoder().encode(password).length > 72) {
        found.password = "Password must be at most 72 bytes.";
      } else if (!checks.letter || !checks.num) {
        found.password = "Include at least one letter and one number.";
      }
      if (password !== confirm) {
        found.confirm = "Passwords do not match.";
      }
    } else if (password.length < 1) {
      found.password = "Please enter your password.";
    }

    setErrors(found);
    setGeneralError(null);
    if (Object.keys(found).length > 0) return;

    if (mode === "signup" && !terms) {
      setGeneralError("Please accept the terms of use and privacy notice to create an account.");
      return;
    }

    setBusy(true);
    try {
      if (mode === "login") {
        try {
          if (remember) localStorage.setItem(REMEMBER_KEY, email.trim());
          else localStorage.removeItem(REMEMBER_KEY);
        } catch {
          /* ignore */
        }
        const user = await login(email.trim(), password);
        finish(
          user.full_name || email.split("@")[0] || "You",
          user.email,
          safeNext() ?? (user.role === "admin" ? "/admin" : "/app")
        );
      } else {
        const user = await register({
          full_name: name.trim(),
          email: email.trim(),
          password,
          preferred_language: language,
          consent_ai_processing: aiConsent,
          consent_terms: terms,
        });
        finish(user.full_name || name.trim(), user.email, safeNext() ?? "/app");
      }
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : mode === "login"
          ? "Could not sign in. Please check your details and retry."
          : "Could not create the account. Please check your details and retry.";
      setGeneralError(message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-[64px] w-full max-w-[1040px] items-center justify-between px-5">
          <Brand />
          <div className="flex items-center gap-3 text-[13px]">
            <Link href="/estimator" className="hidden font-medium text-muted hover:text-ink sm:inline focus-ring">
              Quick estimator
            </Link>
            <Link href="/app/emergency" className="font-semibold text-alert hover:underline focus-ring">
              Emergency 108
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto grid w-full max-w-[1040px] gap-8 px-5 py-8 md:grid-cols-[0.95fr_1.05fr] md:items-start md:py-14">
        {/* Left calm product context */}
        <section className="hidden space-y-5 pt-4 md:block" aria-label="About PulseLine">
          <span className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-[11px] font-semibold text-accent-deep">
            <span className="h-1.5 w-1.5 rounded-full bg-mint" aria-hidden />
            Evidence-first healthcare navigation
          </span>
          <h1 className="font-display text-[34px] font-semibold leading-[1.1] tracking-[-0.03em] text-ink">
            One account for your
            <span className="block text-accent">cost plans &amp; reports.</span>
          </h1>
          <p className="max-w-md text-[14.5px] leading-relaxed text-muted">
            You can estimate costs and search all 30,292+ facilities without signing in. An account saves
            your care plans, expenses, uploaded lab reports, assistant history and read-only family links.
          </p>
          <ul className="space-y-2.5 pt-2 text-[13px] text-ink/85">
            {[
              "Every price traces to a source URL or benchmark label.",
              "Optional AI and report OCR consent can be withdrawn any time.",
              "Read-only family sharing with per-data-class permissions.",
            ].map((item) => (
              <li key={item} className="flex items-start gap-2.5">
                <svg viewBox="0 0 16 16" className="mt-0.5 h-4 w-4 shrink-0 text-mint" fill="none" stroke="currentColor" strokeWidth={2} aria-hidden>
                  <path d="m3 8.5 3 3 7-7" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                {item}
              </li>
            ))}
          </ul>
          <div className="pt-2">
            <Link href="/estimator" className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-accent hover:text-accent-deep focus-ring">
              Continue without an account →
            </Link>
          </div>
        </section>

        {/* Right unified Clinical Intelligence auth card */}
        <section
          aria-label="PulseLine sign in and sign up"
          className="mx-auto w-full max-w-[460px] rounded-2xl border border-line bg-surface p-6 shadow-card sm:p-7"
        >
          {session ? (
            <div className="py-4 text-center">
              <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-mint-soft text-mint">
                <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d="m5 12 5 5L20 7" />
                </svg>
              </div>
              <h2 className="mt-4 font-display text-[22px] font-semibold text-ink">
                {mode === "signup" ? "Account created" : "Signed in"}
              </h2>
              <p className="mt-1 text-[13px] text-muted">Taking you to your workspace…</p>

              <dl className="mt-5 space-y-2 rounded-xl border border-line bg-canvas p-4 text-left text-[13px]">
                <div className="flex justify-between gap-2">
                  <dt className="text-muted">Name</dt>
                  <dd className="truncate font-medium text-ink">{session.name}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted">Email</dt>
                  <dd className="truncate font-medium text-ink">{session.email}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted">Signed in</dt>
                  <dd className="tabular font-medium text-ink">{session.time}</dd>
                </div>
              </dl>

              <Button type="button" variant="secondary" className="mt-5 w-full" onClick={() => void handleSignOutRetry()}>
                Sign out &amp; switch account
              </Button>
            </div>
          ) : (
            <>
              <div className="mb-5">
                <h2 className="font-display text-[24px] font-semibold tracking-[-0.025em] text-ink">
                  {mode === "login" ? "Sign in to PulseLine" : "Create your account"}
                </h2>
                <p className="mt-1 text-[13px] text-muted">
                  {mode === "login"
                    ? "Access your care plans, saved reports and family sharing."
                    : "Free forever — no payment details required."}
                </p>
              </div>

              <div role="tablist" aria-label="Authentication mode" className="mb-5 grid grid-cols-2 rounded-xl border border-line bg-canvas p-1">
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === "login"}
                  onClick={() => switchMode("login")}
                  className={cx(
                    "min-h-[40px] rounded-lg text-[13.5px] font-semibold transition-colors focus-ring",
                    mode === "login" ? "bg-surface text-ink shadow-card" : "text-muted hover:text-ink"
                  )}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === "signup"}
                  onClick={() => switchMode("signup")}
                  className={cx(
                    "min-h-[40px] rounded-lg text-[13.5px] font-semibold transition-colors focus-ring",
                    mode === "signup" ? "bg-surface text-ink shadow-card" : "text-muted hover:text-ink"
                  )}
                >
                  Sign Up
                </button>
              </div>

              <form onSubmit={submit} noValidate className="space-y-4">
                {mode === "signup" && (
                  <div>
                    <label htmlFor="auth-name" className="mb-1.5 block text-[13px] font-medium text-ink">
                      Full name
                    </label>
                    <input
                      id="auth-name"
                      type="text"
                      autoComplete="name"
                      value={name}
                      onChange={(e) => {
                        setName(e.target.value);
                        setErrors((prev) => ({ ...prev, name: undefined }));
                      }}
                      placeholder="Your full name"
                      className={cx(
                        "h-11 w-full rounded-xl border bg-surface px-3.5 text-[15px] text-ink placeholder:text-muted/70 focus-ring",
                        errors.name ? "border-alert" : "border-line hover:border-[#cfdedb]"
                      )}
                    />
                    {errors.name && <p className="mt-1 text-[12px] text-alert" role="alert">{errors.name}</p>}
                  </div>
                )}

                <div>
                  <label htmlFor="auth-email" className="mb-1.5 block text-[13px] font-medium text-ink">
                    Email address
                  </label>
                  <input
                    id="auth-email"
                    type="email"
                    autoComplete="email"
                    value={email}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      setErrors((prev) => ({ ...prev, email: undefined }));
                    }}
                    placeholder="you@example.com"
                    className={cx(
                      "h-11 w-full rounded-xl border bg-surface px-3.5 text-[15px] text-ink placeholder:text-muted/70 focus-ring",
                      errors.email ? "border-alert" : "border-line hover:border-[#cfdedb]"
                    )}
                  />
                  {errors.email && <p className="mt-1 text-[12px] text-alert" role="alert">{errors.email}</p>}
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <label htmlFor="auth-password" className="block text-[13px] font-medium text-ink">
                      Password
                    </label>
                    {mode === "login" && (
                      <Link
                        href="/forgot-password"
                        className="text-[12px] font-medium text-accent hover:text-accent-deep focus-ring"
                      >
                        Forgot password?
                      </Link>
                    )}
                  </div>
                  <div className="relative">
                    <input
                      id="auth-password"
                      type={showPassword ? "text" : "password"}
                      autoComplete={mode === "signup" ? "new-password" : "current-password"}
                      value={password}
                      onChange={(e) => {
                        setPassword(e.target.value);
                        setErrors((prev) => ({ ...prev, password: undefined }));
                      }}
                      placeholder={mode === "signup" ? "8+ chars with a letter & number" : "Enter your password"}
                      className={cx(
                        "h-11 w-full rounded-xl border bg-surface pl-3.5 pr-12 text-[15px] text-ink placeholder:text-muted/70 focus-ring",
                        errors.password ? "border-alert" : "border-line hover:border-[#cfdedb]"
                      )}
                    />
                    <button
                      type="button"
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      onClick={() => setShowPassword((prev) => !prev)}
                      className="absolute right-0 top-0 flex h-11 w-11 items-center justify-center rounded-r-xl text-muted hover:text-ink focus-ring"
                    >
                      {showPassword ? (
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                          <path d="M9.88 9.88a3 3 0 1 0 4.24 4.24" />
                          <path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c6.5 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68" />
                          <path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3.5 7 10 7a9.74 9.74 0 0 0 5.39-1.61" />
                          <line x1="2" y1="2" x2="22" y2="22" />
                        </svg>
                      ) : (
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                          <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z" />
                          <circle cx="12" cy="12" r="3" />
                        </svg>
                      )}
                    </button>
                  </div>
                  {errors.password && <p className="mt-1 text-[12px] text-alert" role="alert">{errors.password}</p>}
                </div>

                {mode === "signup" && (
                  <>
                    <div className="rounded-xl border border-line bg-canvas p-3">
                      <div className="flex items-center justify-between text-[11.5px]">
                        <span className="text-muted">Password strength</span>
                        <span className={cx("font-semibold", strengthText)}>{strengthLabel}</span>
                      </div>
                      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line">
                        <div className={cx("h-full transition-all", strengthColor)} style={{ width: `${strength * 25}%` }} />
                      </div>
                      <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                        {[
                          ["8+ chars", checks.len],
                          ["Letter", checks.letter],
                          ["Number", checks.num],
                          ["Symbol (optional)", checks.spec],
                        ].map(([label, ok]) => (
                          <span
                            key={String(label)}
                            className={cx(
                              "rounded-full border px-2 py-0.5 font-medium",
                              ok ? "border-mint/30 bg-mint-soft text-mint" : "border-line bg-surface text-muted"
                            )}
                          >
                            {label}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div>
                      <label htmlFor="auth-confirm" className="mb-1.5 block text-[13px] font-medium text-ink">
                        Confirm password
                      </label>
                      <input
                        id="auth-confirm"
                        type={showPassword ? "text" : "password"}
                        autoComplete="new-password"
                        value={confirm}
                        onChange={(e) => {
                          setConfirm(e.target.value);
                          setErrors((prev) => ({ ...prev, confirm: undefined }));
                        }}
                        placeholder="Re-enter your password"
                        className={cx(
                          "h-11 w-full rounded-xl border bg-surface px-3.5 text-[15px] text-ink placeholder:text-muted/70 focus-ring",
                          errors.confirm ? "border-alert" : "border-line hover:border-[#cfdedb]"
                        )}
                      />
                      {errors.confirm && <p className="mt-1 text-[12px] text-alert" role="alert">{errors.confirm}</p>}
                    </div>

                    <div>
                      <span className="mb-1.5 block text-[13px] font-medium text-ink">Preferred language</span>
                      <div className="grid grid-cols-3 gap-2" role="group" aria-label="Preferred language">
                        {([
                          { id: "en", label: "English" },
                          { id: "hi", label: "हिंदी" },
                          { id: "hinglish", label: "Hinglish" },
                        ] as const).map((item) => (
                          <button
                            key={item.id}
                            type="button"
                            aria-pressed={language === item.id}
                            onClick={() => setLanguage(item.id)}
                            className={cx(
                              "min-h-[40px] rounded-xl border text-[12.5px] font-semibold transition-colors focus-ring",
                              language === item.id
                                ? "border-accent bg-accent-soft text-accent-deep"
                                : "border-line bg-surface text-muted hover:text-ink"
                            )}
                          >
                            {item.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-2.5 pt-1 text-[12.5px] leading-snug text-muted">
                      <label className="flex items-start gap-2.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={terms}
                          onChange={(e) => setTerms(e.target.checked)}
                          className="mt-0.5 h-4 w-4 shrink-0 rounded border-line accent-[#087F8C]"
                        />
                        <span>
                          I understand PulseLine provides cost and navigation information, not medical advice, and I
                          accept the{" "}
                          <Link href="/terms" className="font-semibold text-accent underline hover:text-accent-deep">
                            Terms of Use
                          </Link>{" "}
                          and{" "}
                          <Link href="/privacy" className="font-semibold text-accent underline hover:text-accent-deep">
                            Privacy Notice
                          </Link>
                          .
                        </span>
                      </label>
                      <label className="flex items-start gap-2.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={aiConsent}
                          onChange={(e) => setAiConsent(e.target.checked)}
                          className="mt-0.5 h-4 w-4 shrink-0 rounded border-line accent-[#087F8C]"
                        />
                        <span>
                          Allow optional AI features (assistant, report summaries). You can withdraw this any time.
                        </span>
                      </label>
                    </div>
                  </>
                )}

                {mode === "login" && (
                  <label className="flex items-center gap-2 text-[13px] text-muted cursor-pointer">
                    <input
                      type="checkbox"
                      checked={remember}
                      onChange={(e) => setRemember(e.target.checked)}
                      className="h-4 w-4 rounded border-line accent-[#087F8C]"
                    />
                    Remember my email on this device
                  </label>
                )}

                <ErrorNote message={generalError} />

                <Button type="submit" disabled={busy} size="lg" className="w-full">
                  {busy
                    ? mode === "login"
                      ? "Signing in…"
                      : "Creating account…"
                    : mode === "login"
                    ? "Sign In"
                    : "Create Account"}
                </Button>
              </form>

              <div className="mt-5 border-t border-line pt-4">
                <Notice tone="info" title="No account required for cost checks">
                  <Link href="/estimator" className="font-semibold text-accent underline hover:text-accent-deep">
                    Open the quick estimator
                  </Link>{" "}
                  to check published prices and CGHS / PM-JAY estimates right away.
                </Notice>
              </div>
            </>
          )}
        </section>
      </main>
    </div>
  );
}
