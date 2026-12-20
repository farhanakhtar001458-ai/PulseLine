"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Brand } from "@/components/Shell";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await login(email.trim(), password);
      router.replace(user.role === "admin" ? "/admin" : "/app");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not sign in. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function useDemo(kind: "patient" | "admin") {
    const credentials =
      kind === "admin"
        ? { email: "admin@pulseline.in", password: "Admin@12345" }
        : { email: "patient@pulseline.in", password: "Patient@12345" };
    setEmail(credentials.email);
    setPassword(credentials.password);
    setBusy(true);
    setError(null);
    try {
      const user = await login(credentials.email, credentials.password);
      router.replace(user.role === "admin" ? "/admin" : "/app");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Demo account unavailable");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_0.9fr]">
      <div className="flex flex-col px-6 py-8 md:px-14">
        <Brand />
        <div className="flex flex-1 items-center">
          <div className="w-full max-w-[380px] animate-fade-up">
            <h1 className="font-display text-3xl tracking-[-0.01em] text-ink">Welcome back</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Sign in to your cost history, care plan and saved comparisons.
            </p>
            <form onSubmit={submit} className="mt-7 space-y-4">
              <Field label="Email" htmlFor="email">
                <Input id="email" type="email" autoComplete="email" required value={email}
                       onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com" />
              </Field>
              <Field label="Password" htmlFor="password">
                <Input id="password" type="password" autoComplete="current-password" required value={password}
                       onChange={(event) => setPassword(event.target.value)} placeholder="••••••••" />
              </Field>
              <ErrorNote message={error} />
              <Button type="submit" className="w-full" disabled={busy}>
                {busy ? "Signing in…" : "Sign in"}
              </Button>
            </form>

            <div className="mt-6 rounded-xl border border-dashed border-line bg-surface/70 p-3.5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-muted">
                Development dataset accounts
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => useDemo("patient")} disabled={busy} type="button">
                  Patient demo
                </Button>
                <Button size="sm" variant="secondary" onClick={() => useDemo("admin")} disabled={busy} type="button">
                  Admin demo
                </Button>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-muted">
                Seeded for local evaluation only. Production deployments must rotate or remove these
                accounts (see docs/DEPLOYMENT.md).
              </p>
            </div>

            <p className="mt-6 text-sm text-muted">
              New here?{" "}
              <Link href="/register" className="font-medium text-accent underline-offset-2 hover:underline">
                Create an account
              </Link>
            </p>
          </div>
        </div>
      </div>

      <aside className="relative hidden flex-col justify-between overflow-hidden bg-night px-12 py-10 text-white lg:flex">
        <div className="pointer-events-none absolute inset-0 aurora-mesh opacity-90" />
        <p className="relative text-[11px] font-bold uppercase tracking-[0.16em] text-indigo-200">
          Why PulseLine exists
        </p>
        <div className="relative">
          <p className="font-display text-[30px] font-bold leading-[1.2] tracking-[-0.035em]">
            “A scan should not be a financial surprise.”
          </p>
          <p className="mt-5 max-w-sm text-sm leading-relaxed text-white/75">
            Every figure on this platform carries a provider, a protocol, a source URL and a verification
            date. If the evidence is thin, PulseLine says so instead of filling the gap with a guess.
          </p>
        </div>
        <div className="relative grid grid-cols-2 gap-6 border-t border-white/15 pt-6 text-[12px] text-white/70">
          <div>
            <p className="text-white">Launch city</p>
            <p>Bhopal, MP</p>
          </div>
          <div>
            <p className="text-white">Emergency</p>
            <p>108 / 112</p>
          </div>
        </div>
      </aside>
    </div>
  );
}
