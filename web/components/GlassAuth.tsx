"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import styles from "./GlassAuth.module.css";

type Mode = "login" | "signup";
type Accent = "ocean" | "aurora" | "emerald";
type Theme = "light" | "dark";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const THEME_KEY = "pulseline_auth_theme";
const ACCENT_KEY = "pulseline_auth_accent";
const REMEMBER_KEY = "pulseline_auth_remember_email";

const ACCENTS: { id: Accent; label: string; className: string }[] = [
  { id: "ocean", label: "Ocean Blue theme", className: styles.swatchOcean },
  { id: "aurora", label: "Aurora Violet theme", className: styles.swatchAurora },
  { id: "emerald", label: "Emerald Glow theme", className: styles.swatchEmerald },
];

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
  const [accent, setAccent] = useState<Accent>("ocean");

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
  const canvasRef = useRef<HTMLCanvasElement>(null);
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
      const savedAccent = localStorage.getItem(ACCENT_KEY);
      if (savedAccent === "ocean" || savedAccent === "aurora" || savedAccent === "emerald") {
        setAccent(savedAccent);
      }
      const savedEmail = localStorage.getItem(REMEMBER_KEY);
      if (savedEmail) {
        setEmail(savedEmail);
        setRemember(true);
      }
    } catch {
      /* storage can be blocked; defaults are fine */
    }
  }, []);

  useEffect(() => {
    if (initialMode !== mode) setMode(initialMode);
  }, [initialMode, mode]);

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
      if (next === "signup") url.pathname = "/register";
      else url.pathname = "/login";
      window.history.replaceState({}, "", url.toString());
    },
    []
  );

  /* Ambient particle canvas. */
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let width = 0;
    let height = 0;
    let frame = 0;
    const particles: { x: number; y: number; r: number; vx: number; vy: number; a: number }[] = [];

    const resize = () => {
      width = canvas.width = window.innerWidth;
      height = canvas.height = window.innerHeight;
    };
    resize();

    const count = Math.min(28, Math.floor((window.innerWidth * window.innerHeight) / 42000) + 12);
    for (let i = 0; i < count; i += 1) {
      particles.push({
        x: Math.random() * width,
        y: Math.random() * height,
        r: Math.random() * 2.2 + 0.8,
        vx: (Math.random() - 0.5) * 0.32,
        vy: (Math.random() - 0.5) * 0.32,
        a: Math.random() * 0.35 + 0.12,
      });
    }

    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const paint = () => {
      ctx.clearRect(0, 0, width, height);
      const light = theme === "light";
      for (const p of particles) {
        p.x += p.vx;
        p.y += p.vy;
        if (p.x < -10) p.x = width + 10;
        if (p.x > width + 10) p.x = -10;
        if (p.y < -10) p.y = height + 10;
        if (p.y > height + 10) p.y = -10;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = light
          ? `rgba(148,163,184,${(p.a * 0.28).toFixed(3)})`
          : `rgba(226,232,240,${p.a.toFixed(3)})`;
        ctx.fill();
      }
      frame = window.requestAnimationFrame(paint);
    };

    if (!reduce) paint();
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("resize", resize);
      window.cancelAnimationFrame(frame);
    };
  }, [theme]);

  /* Cursor spotlight + subtle 3D tilt. */
  useEffect(() => {
    const card = cardRef.current;
    const wrapper = wrapperRef.current;
    if (!card || !wrapper) return;

    let raf = 0;
    const onMove = (event: PointerEvent) => {
      const rect = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${event.clientX - rect.left}px`);
      card.style.setProperty("--my", `${event.clientY - rect.top}px`);

      if (event.pointerType !== "mouse" || window.innerWidth < 700) return;
      const cx0 = window.innerWidth / 2;
      const cy0 = window.innerHeight / 2;
      const rx = ((event.clientY - cy0) / cy0) * -4.5;
      const ry = ((event.clientX - cx0) / cx0) * 5.5;
      if (raf) window.cancelAnimationFrame(raf);
      raf = window.requestAnimationFrame(() => {
        wrapper.style.transform = `rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg)`;
      });
    };

    const onLeave = () => {
      wrapper.style.transform = "rotateX(0deg) rotateY(0deg)";
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerleave", onLeave);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerleave", onLeave);
      window.cancelAnimationFrame(raf);
    };
  }, []);

  const checks = passwordChecks(password);
  const strength = checks.score;
  const strengthLabel = strength <= 1 ? "Weak" : strength === 2 ? "Fair" : strength === 3 ? "Good" : "Strong";
  const strengthColor = strength <= 1 ? "#f43f5e" : strength === 2 ? "#f59e0b" : strength === 3 ? "#38bdf8" : "#10b981";

  const toggleTheme = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {
      /* ignore */
    }
  };

  const pickAccent = (next: Accent) => {
    setAccent(next);
    try {
      localStorage.setItem(ACCENT_KEY, next);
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
        finish(user.full_name || email.split("@")[0] || "You", user.email, user.role === "admin" ? "/admin" : "/app");
      } else {
        const user = await register({
          full_name: name.trim(),
          email: email.trim(),
          password,
          preferred_language: language,
          consent_ai_processing: aiConsent,
        });
        finish(user.full_name || name.trim(), user.email, "/app");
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

  const useDemo = async (kind: "patient" | "admin") => {
    if (busy) return;
    const creds =
      kind === "admin"
        ? { email: "admin@pulseline.in", password: "Admin@12345" }
        : { email: "patient@pulseline.in", password: "Patient@12345" };
    setEmail(creds.email);
    setPassword(creds.password);
    setGeneralError(null);
    setBusy(true);
    try {
      const user = await login(creds.email, creds.password);
      finish(user.full_name || creds.email, user.email, user.role === "admin" ? "/admin" : "/app");
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Demo account unavailable on this deployment.";
      setGeneralError(message);
      showToast(message);
    } finally {
      setBusy(false);
    }
  };

  const signedIn = session !== null;

  return (
    <div ref={rootRef} className={styles.root} data-theme={theme} data-accent={accent}>
      <div className={styles.ambient} aria-hidden="true">
        <div className={cx(styles.orb, styles.orb1)} />
        <div className={cx(styles.orb, styles.orb2)} />
        <div className={cx(styles.orb, styles.orb3)} />
        <div className={styles.grid} />
      </div>
      <canvas ref={canvasRef} className={styles.canvas} aria-hidden="true" />

      <header className={styles.topBar}>
        <div className={styles.brandMini}>
          <span className={styles.brandDot} />
          <span>PulseLine</span>
        </div>
        <div className={styles.controlsGroup}>
          {ACCENTS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={cx(styles.swatchBtn, item.className, accent === item.id && styles.active)}
              onClick={() => pickAccent(item.id)}
              title={item.label}
              aria-label={item.label}
              aria-pressed={accent === item.id}
            />
          ))}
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
                <h1 className={styles.cardTitle}>{mode === "login" ? "Welcome back" : "Create your account"}</h1>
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

                <div className={cx(styles.strengthBox, mode !== "signup" && styles.hidden)}>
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
                        showToast("Password reset is not enabled on this deployment. Use a demo account or ask an admin.")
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

              <div className={styles.socialSection}>
                <div className={styles.divider}>
                  <span>or continue with</span>
                </div>
                <div className={styles.socialGrid}>
                  <button
                    type="button"
                    className={styles.socialBtn}
                    onClick={() => showToast("Google sign-in is not configured on this deployment.")}
                  >
                    <svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true">
                      <path fill="#EA4335" d="M12 5c1.6 0 3 .6 4.1 1.6l3-3C17.2 1.8 14.8 1 12 1 7.4 1 3.5 3.6 1.6 7.4l3.5 2.7C6 7.2 8.7 5 12 5z" />
                      <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5c-.3 1.5-1.1 2.7-2.4 3.6l3.7 2.9c2.2-2 3.7-5 3.7-8.7z" />
                      <path fill="#FBBC05" d="M5.1 14.9c-.2-.8-.4-1.8-.4-2.9s.2-2.1.4-2.9L1.6 6.4C.6 8.4 0 10.6 0 12s.6 3.6 1.6 5.6l3.5-2.7z" />
                      <path fill="#34A853" d="M12 23c3.2 0 5.9-1.1 7.8-2.9l-3.7-2.9c-1.1.7-2.4 1.2-4.1 1.2-3.3 0-6-2.2-6.9-5.1L1.6 16C3.5 19.8 7.4 23 12 23z" />
                    </svg>
                    <span>Google</span>
                  </button>
                  <button
                    type="button"
                    className={styles.socialBtn}
                    onClick={() => showToast("GitHub sign-in is not configured on this deployment.")}
                  >
                    <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                      <path d="M12 2C6.48 2 2 6.58 2 12.23c0 4.52 2.87 8.35 6.84 9.7.5.1.68-.22.68-.49 0-.24-.01-.88-.01-1.72-2.78.62-3.37-1.37-3.37-1.37-.45-1.18-1.11-1.49-1.11-1.49-.91-.64.07-.62.07-.62 1 .07 1.53 1.05 1.53 1.05.9 1.56 2.35 1.11 2.92.85.09-.66.35-1.11.63-1.37-2.22-.26-4.56-1.13-4.56-5.04 0-1.11.39-2.02 1.03-2.73-.1-.26-.45-1.3.1-2.7 0 0 .84-.27 2.75 1.04A9.4 9.4 0 0 1 12 6.9c.85 0 1.71.12 2.51.35 1.91-1.31 2.75-1.04 2.75-1.04.55 1.4.2 2.44.1 2.7.64.71 1.03 1.62 1.03 2.73 0 3.92-2.34 4.78-4.57 5.03.36.32.68.94.68 1.9 0 1.37-.01 2.47-.01 2.81 0 .27.18.6.69.49A10.24 10.24 0 0 0 22 12.23C22 6.58 17.52 2 12 2Z" />
                    </svg>
                    <span>GitHub</span>
                  </button>
                </div>
              </div>

              {mode === "login" && (
                <div className={styles.demoRow}>
                  <span>Demo accounts:</span>
                  <button type="button" className={styles.linkBtn} onClick={() => void useDemo("patient")} disabled={busy}>
                    Patient
                  </button>
                  <span aria-hidden="true">·</span>
                  <button type="button" className={styles.linkBtn} onClick={() => void useDemo("admin")} disabled={busy}>
                    Admin
                  </button>
                </div>
              )}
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
        Move your cursor for the glossy reflection · Switch accent or theme above
      </p>

      <div className={cx(styles.toast, toast && styles.toastShow)} role="status" aria-live="polite">
        {toast}
      </div>
    </div>
  );
}
