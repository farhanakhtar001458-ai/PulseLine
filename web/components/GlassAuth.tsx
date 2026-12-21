"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import styles from "./GlassAuth.module.css";

type Mode = "login" | "signup";
type Theme = "light" | "dark";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const THEME_KEY = "pulseline_auth_theme";
const REMEMBER_KEY = "pulseline_auth_remember_email";

/** Password hygiene score: 0–4 with the same four rules the meter shows. */
function passwordChecks(value: string) {
  const len = value.length >= 8;
  const upper = /[A-Z]/.test(value);
  const num = /\d/.test(value);
  const spec = /[^A-Za-z0-9]/.test(value);
  return { len, upper, num, spec, score: [len, upper, num, spec].filter(Boolean).length };
}

function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

export default function GlassAuth({ initialMode = "login" }: { initialMode?: Mode }) {
  const router = useRouter();
  const { login, register } = useAuth();

  const [mode, setMode] = useState<Mode>(initialMode);
  const [theme, setTheme] = useState<Theme>("light");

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
  const [shaking, setShaking] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [session, setSession] = useState<{ name: string; email: string; time: string } | null>(null);

  const rootRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const toastTimer = useRef<number | null>(null);

  const showToast = useCallback((message: string) => {
    setToast(message);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 2800);
  }, []);

  /* Restore saved preferences + remembered email. */
  useEffect(() => {
    try {
      const savedTheme = localStorage.getItem(THEME_KEY);
      if (savedTheme === "light" || savedTheme === "dark") setTheme(savedTheme);
      const savedEmail = localStorage.getItem(REMEMBER_KEY);
      if (savedEmail) {
        setEmail(savedEmail);
        setRemember(true);
      }
    } catch {
      /* storage can be blocked; defaults are fine */
    }
  }, []);

  /**
   * Adopt the prop only when it actually *changes* (a real navigation from /login to /register).
   *
   * The previous version compared the prop to the current mode on every render and forced the
   * page back: clicking the Sign Up tab set mode=signup, the effect immediately saw
   * "login" !== "signup" and reset it, so the tabs were dead on both /login and /register.
   */
  const initialModeRef = useRef<Mode>(initialMode);
  useEffect(() => {
    if (initialModeRef.current === initialMode) return;
    initialModeRef.current = initialMode;
    setMode(initialMode);
  }, [initialMode]);

  /* Keep the URL honest when the user flips the tab. */
  const switchMode = useCallback(
    (next: Mode) => {
      setMode(next);
      setErrors({});
      setGeneralError(null);
      setPassword("");
      setConfirm("");
      setShowPassword(false);
      const url = new URL(window.location.href);
      url.pathname = next === "signup" ? "/register" : "/login";
      // Keep Next's own history entry: replacing it with {} breaks the router's back/forward
      // bookkeeping, and only the URL should change here — the form values must survive.
      window.history.replaceState(window.history.state, "", url.toString());
    },
    []
  );

  const checks = passwordChecks(password);
  const strength = checks.score;
  const strengthLabel = strength <= 1 ? "Weak" : strength === 2 ? "Fair" : strength === 3 ? "Good" : "Strong";
  const strengthColor = strength <= 1 ? "#b42332" : strength === 2 ? "#a9680a" : strength === 3 ? "#2563a6" : "#16845b";

  const toggleTheme = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {
      /* ignore */
    }
  };

  const shake = () => {
    setShaking(false);
    window.requestAnimationFrame(() => setShaking(true));
    window.setTimeout(() => setShaking(false), 450);
  };

  const ripple = (event: React.MouseEvent<HTMLButtonElement>) => {
    const button = event.currentTarget;
    const rect = button.getBoundingClientRect();
    const diameter = Math.max(rect.width, rect.height);
    const circle = document.createElement("span");
    circle.className = styles.ripple;
    circle.style.width = `${diameter}px`;
    circle.style.height = `${diameter}px`;
    circle.style.left = `${event.clientX - rect.left - diameter / 2}px`;
    circle.style.top = `${event.clientY - rect.top - diameter / 2}px`;
    button.querySelector(`.${styles.ripple}`)?.remove();
    button.appendChild(circle);
    window.setTimeout(() => circle.remove(), 650);
  };

  /**
   * Optional post-login destination, e.g. a family invitation link that asked the visitor to sign in
   * first. Only same-origin relative paths are honoured, so `?next=` can never become an open redirect.
   */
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
      time: new Date().toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" }),
    });
    window.setTimeout(() => router.replace(target), 1100);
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
    if (password.length < (mode === "signup" ? 8 : 6)) {
      found.password =
        mode === "signup"
          ? "Password must be at least 8 characters."
          : "Password must be at least 6 characters.";
    }
    if (mode === "signup" && password !== confirm) {
      found.confirm = "Passwords do not match.";
    }

    setErrors(found);
    setGeneralError(null);
    if (Object.keys(found).length > 0) {
      shake();
      return;
    }
    if (mode === "signup" && !terms) {
      setGeneralError("Please accept the terms and privacy notice to create an account.");
      showToast("Terms acceptance is required.");
      shake();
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
        finish(user.full_name || email.split("@")[0] || "You", user.email,
               safeNext() ?? (user.role === "admin" ? "/admin" : "/app"));
      } else {
        const user = await register({
          full_name: name.trim(),
          email: email.trim(),
          password,
          preferred_language: language,
          consent_ai_processing: aiConsent,
        });
        finish(user.full_name || name.trim(), user.email, safeNext() ?? "/app");
      }
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : mode === "login"
          ? "Could not sign in. Please check your details and retry."
          : "Could not create the account. Please check the details and retry.";
      setGeneralError(message);
      showToast(message);
      shake();
    } finally {
      setBusy(false);
    }
  };

  const signedIn = session !== null;

  return (
    <div ref={rootRef} className={styles.root} data-theme={theme}>

      <header className={styles.topBar}>
        <div className={styles.brandMini}>
          <span className={styles.brandDot} />
          <span>PulseLine</span>
        </div>
        <div className={styles.controlsGroup}>
          <button
            type="button"
            className={styles.themeToggle}
            onClick={toggleTheme}
            title="Toggle light or dark mode"
            aria-label="Toggle light or dark mode"
          >
            {theme === "light" ? (
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
              </svg>
            ) : (
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="4" />
                <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
              </svg>
            )}
          </button>
        </div>
      </header>

      <main ref={wrapperRef} className={styles.cardWrapper}>
        <section
          ref={cardRef}
          className={cx(styles.card, shaking && styles.shake)}
          aria-label="PulseLine sign in and sign up"
        >
          <div className={styles.cardContent}>
            <div className={cx(signedIn && styles.formHidden)}>
              <div className={styles.cardHeader}>
                <div className={styles.logoBadge} aria-hidden="true">
                  <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M3 12h3.5l2.5-6 3.5 12 2.5-6H21" />
                  </svg>
                </div>
                <h1 className={styles.cardTitle}>{mode === "login" ? "Sign in to PulseLine" : "Create your account"}</h1>
                <p className={styles.cardSubtitle}>
                  {mode === "login"
                    ? "Sign in for your cost history, care plan and saved comparisons"
                    : "Free, no payment details — you can estimate costs without an account too"}
                </p>
              </div>

              <div className={styles.tabBar} data-active={mode} role="tablist">
                <div className={styles.tabIndicator} aria-hidden="true" />
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === "login"}
                  className={cx(styles.tabBtn, mode === "login" && styles.tabBtnActive)}
                  onClick={() => switchMode("login")}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === "signup"}
                  className={cx(styles.tabBtn, mode === "signup" && styles.tabBtnActive)}
                  onClick={() => switchMode("signup")}
                >
                  Sign Up
                </button>
              </div>

              <form className={styles.formStack} onSubmit={submit} noValidate>
                <div className={cx(styles.fieldGroup, mode !== "signup" && styles.hidden)}>
                  <div className={styles.inputWrap}>
                    <span className={styles.inputIcon}>
                      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <circle cx="12" cy="8" r="4" />
                        <path d="M4 20c0-4 3.6-7 8-7s8 3 8 7" />
                      </svg>
                    </span>
                    <input
                      id="auth-name"
                      type="text"
                      className={cx(styles.glassInput, errors.name && styles.glassInputError)}
                      placeholder=" "
                      autoComplete="name"
                      value={name}
                      onChange={(event) => {
                        setName(event.target.value);
                        setErrors((prev) => ({ ...prev, name: undefined }));
                      }}
                    />
                    <label htmlFor="auth-name" className={styles.floatingLabel}>Full Name</label>
                  </div>
                  <span className={cx(styles.fieldError, errors.name && styles.fieldErrorVisible)}>{errors.name}</span>
                </div>

                <div className={styles.fieldGroup}>
                  <div className={styles.inputWrap}>
                    <span className={styles.inputIcon}>
                      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <rect x="3" y="5" width="18" height="14" rx="2" />
                        <path d="m3 7 9 6 9-6" />
                      </svg>
                    </span>
                    <input
                      id="auth-email"
                      type="email"
                      className={cx(styles.glassInput, errors.email && styles.glassInputError)}
                      placeholder=" "
                      autoComplete="email"
                      value={email}
                      onChange={(event) => {
                        setEmail(event.target.value);
                        setErrors((prev) => ({ ...prev, email: undefined }));
                      }}
                    />
                    <label htmlFor="auth-email" className={styles.floatingLabel}>Email Address</label>
                  </div>
                  <span className={cx(styles.fieldError, errors.email && styles.fieldErrorVisible)}>{errors.email}</span>
                </div>

                <div className={styles.fieldGroup}>
                  <div className={styles.inputWrap}>
                    <span className={styles.inputIcon}>
                      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <rect x="4" y="11" width="16" height="10" rx="2" />
                        <path d="M8 11V7a4 4 0 0 1 8 0v4" />
                      </svg>
                    </span>
                    <input
                      id="auth-password"
                      type={showPassword ? "text" : "password"}
                      className={cx(styles.glassInput, errors.password && styles.glassInputError)}
                      placeholder=" "
                      autoComplete={mode === "signup" ? "new-password" : "current-password"}
                      value={password}
                      onChange={(event) => {
                        setPassword(event.target.value);
                        setErrors((prev) => ({ ...prev, password: undefined }));
                      }}
                    />
                    <label htmlFor="auth-password" className={styles.floatingLabel}>Password</label>
                    <button
                      type="button"
                      className={styles.eyeBtn}
                      aria-label="Show or hide password"
                      onClick={() => setShowPassword((prev) => !prev)}
                    >
                      {showPassword ? (
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M9.88 9.88a3 3 0 1 0 4.24 4.24" />
                          <path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c6.5 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68" />
                          <path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3.5 7 10 7a9.74 9.74 0 0 0 5.39-1.61" />
                          <line x1="2" y1="2" x2="22" y2="22" />
                        </svg>
                      ) : (
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z" />
                          <circle cx="12" cy="12" r="3" />
                        </svg>
                      )}
                    </button>
                  </div>
                  <span className={cx(styles.fieldError, errors.password && styles.fieldErrorVisible)}>{errors.password}</span>
                </div>

                {mode === "signup" && (
                <div className={styles.strengthBox}>
                  <div className={styles.strengthHeader}>
                    <span>Password Strength</span>
                    <strong style={{ color: strengthColor }}>{strengthLabel}</strong>
                  </div>
                  <div className={styles.strengthTrack}>
                    <div
                      className={styles.strengthFill}
                      style={{ width: `${strength * 25}%`, background: strengthColor }}
                    />
                  </div>
                  <div className={styles.strengthChips}>
                    <span className={cx(styles.chip, checks.len && styles.chipMet)}>8+ chars</span>
                    <span className={cx(styles.chip, checks.upper && styles.chipMet)}>Uppercase</span>
                    <span className={cx(styles.chip, checks.num && styles.chipMet)}>Number</span>
                    <span className={cx(styles.chip, checks.spec && styles.chipMet)}>Symbol</span>
                  </div>
                </div>
              )}

                <div className={cx(styles.fieldGroup, mode !== "signup" && styles.hidden)}>
                  <div className={styles.inputWrap}>
                    <span className={styles.inputIcon}>
                      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" />
                        <path d="m9 12 2 2 4-4" />
                      </svg>
                    </span>
                    <input
                      id="auth-confirm"
                      type={showPassword ? "text" : "password"}
                      className={cx(styles.glassInput, errors.confirm && styles.glassInputError)}
                      placeholder=" "
                      autoComplete="new-password"
                      value={confirm}
                      onChange={(event) => {
                        setConfirm(event.target.value);
                        setErrors((prev) => ({ ...prev, confirm: undefined }));
                      }}
                    />
                    <label htmlFor="auth-confirm" className={styles.floatingLabel}>Confirm Password</label>
                  </div>
                  <span className={cx(styles.fieldError, errors.confirm && styles.fieldErrorVisible)}>{errors.confirm}</span>
                </div>

                {mode === "login" ? (
                  <div className={styles.optionsRow}>
                    <label className={styles.rememberLabel}>
                      <input type="checkbox" checked={remember} onChange={(event) => setRemember(event.target.checked)} />
                      <span>Remember me</span>
                    </label>
                    <button
                      type="button"
                      className={styles.linkBtn}
                      onClick={() =>
                        showToast("Password reset is not enabled on this deployment. Ask an admin to reset your password.")
                      }
                    >
                      Forgot password?
                    </button>
                  </div>
                ) : (
                  <div className={styles.formStack} style={{ gap: 10 }}>
                    <div className={styles.languageRow}>
                      <span className={styles.languageLabel}>Preferred language</span>
                      <div className={styles.languageChips} role="group" aria-label="Preferred language">
                        {([
                          { id: "en", label: "English" },
                          { id: "hi", label: "हिंदी" },
                          { id: "hinglish", label: "Hinglish" },
                        ] as const).map((item) => (
                          <button
                            key={item.id}
                            type="button"
                            className={cx(styles.languageChip, language === item.id && styles.languageChipActive)}
                            aria-pressed={language === item.id}
                            onClick={() => setLanguage(item.id)}
                          >
                            {item.label}
                          </button>
                        ))}
                      </div>
                    </div>
                    <label className={styles.consentLabel}>
                      <input type="checkbox" checked={terms} onChange={(event) => setTerms(event.target.checked)} />
                      <span>
                        I understand PulseLine gives cost and navigation information, not medical advice, and I
                        accept the terms of use and privacy notice.
                      </span>
                    </label>
                    <label className={styles.consentLabel}>
                      <input type="checkbox" checked={aiConsent} onChange={(event) => setAiConsent(event.target.checked)} />
                      <span>Allow optional AI features (assistant, report summaries). You can withdraw this any time.</span>
                    </label>
                  </div>
                )}

                {generalError && (
                  <div className={styles.generalError} role="alert">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ flex: "0 0 16px", marginTop: 2 }}>
                      <circle cx="12" cy="12" r="9" />
                      <path d="M12 8v4M12 16h.01" />
                    </svg>
                    <span>{generalError}</span>
                  </div>
                )}

                <button
                  type="submit"
                  className={cx(styles.submitBtn, busy && styles.loading)}
                  disabled={busy}
                  onClick={ripple}
                >
                  <span className={styles.spinner} aria-hidden="true" />
                  <span>{busy ? (mode === "login" ? "Signing in…" : "Creating account…") : mode === "login" ? "Sign In" : "Create Account"}</span>
                  <svg className={styles.btnArrow} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M5 12h14" />
                    <path d="m13 6 6 6-6 6" />
                  </svg>
                </button>
              </form>

            </div>

            <div className={cx(styles.successView, signedIn && styles.successActive)}>
              <div className={styles.successRing}>
                <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d="m5 12 5 5L20 7" />
                </svg>
              </div>
              <h2 className={styles.cardTitle}>{mode === "signup" ? "Account created" : "Signed in"}</h2>
              <p className={styles.cardSubtitle}>Taking you to your dashboard…</p>
              <div className={styles.profilePill}>
                <div className={styles.profileRow}>
                  <span>Name</span>
                  <span>{session?.name}</span>
                </div>
                <div className={styles.profileRow}>
                  <span>Email</span>
                  <span>{session?.email}</span>
                </div>
                <div className={styles.profileRow}>
                  <span>Session</span>
                  <span>{session?.time}</span>
                </div>
              </div>
              <button
                type="button"
                className={styles.submitBtn}
                onClick={() => {
                  setSession(null);
                  setPassword("");
                  setConfirm("");
                  switchMode("login");
                  showToast("Signed out of this preview.");
                }}
              >
                <span>Sign Out &amp; Try Again</span>
              </button>
            </div>
          </div>
        </section>
      </main>

      <p className={styles.footerHint}>
        Prices come from verified provider records · Nothing here is diagnosis or medical advice
      </p>

      <div className={cx(styles.toast, toast && styles.toastShow)} role="status" aria-live="polite">
        {toast}
      </div>
    </div>
  );
}
