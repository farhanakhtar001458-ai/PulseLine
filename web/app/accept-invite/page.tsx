"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Button, DataNote, ErrorNote, Field, Input, Skeleton } from "@/components/ui";
import { ApiError, setTokens } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { acceptInvite, passwordProblem } from "@/lib/family";

type Phase = "form" | "signing-in-required" | "done";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function IconUsers({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round"
         strokeLinejoin="round" className={className} aria-hidden>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13A4 4 0 0 1 16 11" />
    </svg>
  );
}

const card =
  "rounded-[20px] border border-line bg-surface p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.9),0_1px_2px_rgba(23,43,50,0.05)] sm:p-6";

function AcceptInviteInner() {
  const params = useSearchParams();
  const router = useRouter();
  const { user, loading: authLoading, refresh } = useAuth();

  const token = params.get("token") || "";
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{ fullName?: string; password?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState<Phase>("form");
  const [acceptedAs, setAcceptedAs] = useState<string | null>(null);

  const inviteLoginHref = useMemo(
    () => (token ? `/login?next=${encodeURIComponent(`/accept-invite?token=${token}`)}` : "/login"),
    [token]
  );

  const finish = useCallback(
    async (message: string) => {
      setAcceptedAs(message);
      setPhase("done");
      window.setTimeout(() => {
        router.push("/app");
        router.refresh();
      }, 900);
    },
    [router]
  );

  /** One-click accept for someone who is already signed in with the invited address. */
  const acceptAsSignedIn = useCallback(async () => {
    setError(null);
    setBusy(true);
    try {
      const result = await acceptInvite({ token });
      await finish(`You now have read-only access to ${result.owner.full_name}'s reports, plans and appointments.`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setPhase("signing-in-required");
        setError(err.message);
      } else {
        setError(err instanceof ApiError ? err.message : "Could not accept this invitation.");
      }
    } finally {
      setBusy(false);
    }
  }, [finish, token]);

  useEffect(() => {
    if (authLoading || !token || !user || !EMAIL_RE.test(user.email)) return;
    // A signed-in visitor sees the one-click path; the form below stays available as a fallback.
    setFullName((current) => current || user.full_name || "");
  }, [authLoading, token, user]);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);

    if (user) {
      await acceptAsSignedIn();
      return;
    }

    const problems: { fullName?: string; password?: string } = {};
    if (fullName.trim().length < 2) problems.fullName = "Enter your full name (at least 2 characters).";
    const pwProblem = passwordProblem(password);
    if (pwProblem) problems.password = pwProblem;
    setFieldErrors(problems);
    if (Object.keys(problems).length) return;

    setBusy(true);
    try {
      const result = await acceptInvite({ token, full_name: fullName.trim(), password });
      if (result.tokens) {
        // Same storage the login page uses, then refresh the auth context so the session is live.
        setTokens(result.tokens);
        await refresh();
      }
      await finish(`You now have read-only access to ${result.owner.full_name}'s reports, plans and appointments.`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && /Log in first/i.test(err.message)) {
        setPhase("signing-in-required");
        setError(err.message);
      } else {
        setError(err instanceof ApiError ? err.message : "Could not accept this invitation.");
      }
    } finally {
      setBusy(false);
    }
  }

  if (!token) {
    return (
      <main className="mx-auto w-full max-w-lg px-4 py-10 sm:py-14">
        <div className={card}>
          <Badge tone="alert">Invalid link</Badge>
          <h1 className="mt-3 font-display text-[22px] font-semibold tracking-[-0.02em] text-ink">
            This invitation link is incomplete
          </h1>
          <p className="mt-2 text-[13.5px] leading-relaxed text-muted">
            The link is missing its token, usually because it was copied only partially. Ask your
            relative to send it again from their profile — each link works a single time.
          </p>
          <div className="mt-5 flex flex-wrap gap-2">
            <Link
              href="/login"
              className="inline-flex h-11 items-center rounded-xl bg-accent px-4 text-[14px] font-semibold text-white focus-ring"
            >
              Go to sign in
            </Link>
            <Link
              href="/"
              className="inline-flex h-11 items-center rounded-xl border border-line bg-surface px-4 text-[14px] font-semibold text-ink focus-ring"
            >
              Back to PulseLine
            </Link>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto w-full max-w-lg px-4 py-10 sm:py-14">
      <div className="mb-5 flex items-center justify-between gap-3">
        <span className="inline-flex items-center gap-2 font-display text-[15px] font-semibold tracking-[-0.01em] text-ink">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent-deep">
            <IconUsers className="h-4 w-4" />
          </span>
          PulseLine
        </span>
        <Badge tone="accent" dot>
          Family invite
        </Badge>
      </div>

      <div className={card}>
        <h1 className="font-display text-[23px] font-semibold leading-[1.2] tracking-[-0.02em] text-ink">
          Join your family on PulseLine
        </h1>
        <p className="mt-2 text-[13.5px] leading-relaxed text-muted">
          You will get your own PulseLine account — your own reports, plans and appointments stay
          yours. Accepting this invite only lets you <strong className="font-semibold text-ink">view</strong>{" "}
          what your relative chose to share.
        </p>

        <ErrorNote message={error} />

        {authLoading ? (
          <div className="mt-5 space-y-3">
            <Skeleton className="h-11 w-full" />
            <Skeleton className="h-11 w-full" />
            <Skeleton className="h-11 w-40" />
          </div>
        ) : phase === "done" ? (
          <div className="mt-5 rounded-xl border border-mint/30 bg-mint-soft px-3.5 py-3 text-[12.5px] leading-relaxed text-[#0f5f42]">
            {acceptedAs || "Invitation accepted."} Taking you to your dashboard…
          </div>
        ) : user ? (
          <div className="mt-5 space-y-3">
            <div className="rounded-xl border border-line bg-canvas px-3.5 py-3">
              <p className="text-[12px] font-semibold text-ink">Signed in as {user.email}</p>
              <p className="mt-0.5 text-[11.5px] leading-relaxed text-muted">
                If this invitation was sent to this address, accept it with one click — no password
                re-entry needed.
              </p>
            </div>
            <Button className="h-11 w-full" disabled={busy} onClick={() => void acceptAsSignedIn()}>
              {busy ? "Accepting…" : "Accept invitation"}
            </Button>
            <p className="text-center text-[12px] leading-relaxed text-muted">
              Not your address?{" "}
              <Link href={inviteLoginHref} className="font-semibold text-accent-deep underline underline-offset-2">
                Sign in with the invited account
              </Link>
              .
            </p>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="mt-5 space-y-4" noValidate>
            <Field
              label="Full name"
              htmlFor="invite-name"
              hint={fieldErrors.fullName ? undefined : "This is how your relative will recognise you."}
            >
              <Input
                id="invite-name"
                required
                minLength={2}
                maxLength={120}
                autoComplete="name"
                placeholder="Your full name"
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                aria-invalid={Boolean(fieldErrors.fullName)}
                aria-describedby={fieldErrors.fullName ? "invite-name-error" : undefined}
                disabled={busy}
              />
            </Field>
            {fieldErrors.fullName && (
              <p id="invite-name-error" role="alert" className="-mt-2 text-[12px] text-alert">
                {fieldErrors.fullName}
              </p>
            )}

            <Field label="Password" htmlFor="invite-password">
              <div className="relative">
                <Input
                  id="invite-password"
                  required
                  minLength={8}
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  placeholder="At least 8 characters, one letter and one number"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={fieldErrors.password ? "invite-password-error" : undefined}
                  disabled={busy}
                  className="pr-16"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((value) => !value)}
                  className="absolute right-1 top-1 h-9 rounded-lg px-2.5 text-[12px] font-semibold text-accent-deep focus-ring"
                  aria-pressed={showPassword}
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
            </Field>
            {fieldErrors.password && (
              <p id="invite-password-error" role="alert" className="-mt-2 text-[12px] text-alert">
                {fieldErrors.password}
              </p>
            )}

            <Button type="submit" className="h-11 w-full" disabled={busy}>
              {busy ? "Creating your account…" : "Create account and join"}
            </Button>

            <p className="text-center text-[12px] leading-relaxed text-muted">
              Already have an account?{" "}
              <Link href={inviteLoginHref} className="font-semibold text-accent-deep underline underline-offset-2">
                Log in first, then reopen this invite link
              </Link>
              .
            </p>
          </form>
        )}

        {phase === "signing-in-required" && (
          <div className="mt-4">
            <Link
              href={inviteLoginHref}
              className="inline-flex h-11 w-full items-center justify-center rounded-xl bg-accent px-4 text-[14px] font-semibold text-white focus-ring"
            >
              Sign in, then accept
            </Link>
          </div>
        )}

        <div className="mt-5">
          <DataNote>
            This link is single-use and expires after 7 days. PulseLine stores only a digest of the
            token, so it cannot be shown or replayed later.
          </DataNote>
        </div>
      </div>
    </main>
  );
}

export default function AcceptInvitePage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto w-full max-w-lg px-4 py-10 sm:py-14">
          <div className={card}>
            <Skeleton className="h-5 w-40" />
            <div className="mt-4 space-y-3">
              <Skeleton className="h-11 w-full" />
              <Skeleton className="h-11 w-full" />
              <Skeleton className="h-11 w-40" />
            </div>
          </div>
        </main>
      }
    >
      <AcceptInviteInner />
    </Suspense>
  );
}
