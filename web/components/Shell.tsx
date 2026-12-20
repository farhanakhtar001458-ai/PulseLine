"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { useLang } from "@/lib/i18n";
import { cx } from "./ui";

const icons: Record<string, React.ReactNode> = {
  dashboard: <path d="M4 13h6V4H4v9Zm0 7h6v-5H4v5Zm10 0h6V11h-6v9Zm0-16v5h6V4h-6Z" />,
  estimator: <path d="M4 19V9m5 10V5m5 14v-7m5 7V8" strokeWidth="1.8" strokeLinecap="round" />,
  finder: <path d="M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11Zm0-8.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z" />,
  directory: <path d="M4 5h16v14H4V5Zm0 4h16M8 5v14m0-9h4m-4 4h4" strokeLinecap="round" />,\n  rates: <path d="M4 6h16M4 12h16M4 18h16M8 4v4m8 0v8m-8-2v4" strokeLinecap="round" />,\n  publishedPrices: <path d="M3 6h18M5 10h14M7 14h10M9 18h6" strokeLinecap="round" />,
  compare: <path d="M4 6h7v12H4zM13 6h7v12h-7z" />,
  assistant: <path d="M4 5h16v11H9l-5 4V5Z" />,
  reports: <path d="M6 3h8l4 4v14H6V3Zm8 0v5h4M9 12h6M9 16h6" />,
  planner: <path d="M5 4h14v17H5V4Zm3 0V2m8 2V2M5 9h14M9 13h2m4 0h1M9 17h2m4 0h1" />,
  emergency: <path d="M12 3 2 21h20L12 3Zm0 6v6m0 3v.5" />,
  profile: <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 9a8 8 0 0 1 16 0" />,
  admin: <path d="M4 6h16M4 12h16M4 18h10" />,
};

function NavIcon({ name }: { name: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" className="h-[18px] w-[18px]">
      {icons[name]}
    </svg>
  );
}

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link href="/" className="group inline-flex items-center gap-2.5 focus-ring rounded-md">
      <span className="relative flex h-8 w-8 items-center justify-center rounded-[9px] bg-accent text-white">
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2"
             strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 12h4l2-5 3 10 2-5h7" />
        </svg>
      </span>
      <span className={cx("font-display text-[19px] tracking-[-0.01em] text-ink", compact && "hidden sm:block")}>
        PulseLine
      </span>
    </Link>
  );
}

export default function Shell({ children, bare = false }: { children: React.ReactNode; bare?: boolean }) {
  const { user, loading, logout } = useAuth();
  const { lang, setLang, t } = useLang();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  useEffect(() => setOpen(false), [pathname]);

  const nav = [
    { href: "/app", key: "dashboard" as const, icon: "dashboard" },
    { href: "/app/estimator", key: "estimator" as const, icon: "estimator" },
    { href: "/app/finder", key: "finder" as const, icon: "finder" },
    { href: "/app/directory", key: "directory" as const, icon: "directory" },\n    { href: "/app/rates", key: "medicalRates" as const, icon: "rates" },\n    { href: "/app/provider-prices", key: "publishedPrices" as const, icon: "publishedPrices" },
    { href: "/app/compare", key: "compare" as const, icon: "compare" },
    { href: "/app/assistant", key: "assistant" as const, icon: "assistant" },
    { href: "/app/reports", key: "reports" as const, icon: "reports" },
    { href: "/app/planner", key: "planner" as const, icon: "planner" },
    { href: "/app/emergency", key: "emergency" as const, icon: "emergency" },
    { href: "/app/profile", key: "profile" as const, icon: "profile" },
  ];

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas">
        <div className="flex items-center gap-3 text-sm text-muted">
          <span className="h-2 w-2 animate-pulse-soft rounded-full bg-accent" />
          Loading your workspace…
        </div>
      </div>
    );
  }
  if (!user) return null;

  if (bare) {
    // Full-height surfaces (the chat) manage their own chrome and scrolling.
    return <div className="h-[100dvh] overflow-hidden bg-canvas">{children}</div>;
  }

  return (
    <div className="min-h-screen bg-canvas">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[248px] flex-col border-r border-line bg-surface/80 backdrop-blur lg:flex">
        <div className="flex h-16 items-center px-5">
          <Brand />
        </div>

        <div className="mx-4 mb-4 rounded-lg border border-line bg-canvas/70 px-3 py-2.5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted">Launch city</p>
          <div className="mt-0.5 flex items-center justify-between">
            <p className="text-sm font-medium text-ink">{t("city")}, MP</p>
            <span className="h-1.5 w-1.5 rounded-full bg-accent" />
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 pb-4">
          {nav.map((item) => {
            const active = item.href === "/app" ? pathname === "/app" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cx(
                  "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13.5px] transition-colors focus-ring",
                  active ? "bg-accent-soft text-accent-deep font-medium" : "text-muted hover:bg-canvas hover:text-ink"
                )}
              >
                <NavIcon name={item.icon} />
                {t(item.key)}
              </Link>
            );
          })}
          {user.role === "admin" && (
            <Link
              href="/admin"
              className={cx(
                "mt-2 flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13.5px] transition-colors",
                pathname.startsWith("/admin")
                  ? "bg-ink text-white"
                  : "text-muted hover:bg-canvas hover:text-ink"
              )}
            >
              <NavIcon name="admin" />
              {t("admin")}
            </Link>
          )}
        </nav>

        <div className="border-t border-line p-3">
          <div className="rounded-lg px-2 py-2">
            <p className="truncate text-[13px] font-medium text-ink">{user.full_name}</p>
            <p className="truncate text-[11.5px] text-muted">{user.email}</p>
          </div>
          <div className="mt-1 flex items-center justify-between">
            <div className="flex rounded-md border border-line p-0.5">
              {(["en", "hi"] as const).map((code) => (
                <button
                  key={code}
                  onClick={() => setLang(code)}
                  className={cx(
                    "rounded px-2 py-1 text-[11px] font-medium transition-colors",
                    lang === code ? "bg-ink text-white" : "text-muted hover:text-ink"
                  )}
                  aria-pressed={lang === code}
                >
                  {code === "en" ? "EN" : "हिं"}
                </button>
              ))}
            </div>
            <button onClick={logout} className="text-[12px] text-muted underline-offset-2 hover:text-ink hover:underline">
              {t("signOut")}
            </button>
          </div>
        </div>
      </aside>

      <div className="lg:pl-[248px]">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-line bg-canvas/85 px-4 backdrop-blur md:px-8">
          <div className="flex items-center gap-3 lg:hidden">
            <Brand compact />
          </div>
          <div className="hidden items-center gap-2 lg:flex">
            <span className="rounded-full border border-line bg-surface px-2.5 py-1 text-[11.5px] text-muted">
              Dataset · bhopal-2026-12-20
            </span>
            <span className="rounded-full border border-accent/20 bg-accent-soft px-2.5 py-1 text-[11.5px] font-medium text-accent-deep">
              Every price has a source
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/app/emergency"
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-alert/25 bg-alert-soft px-2.5 text-[12px] font-medium text-alert"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-alert" />
              Emergency · 108
            </Link>
            <button
              onClick={() => setOpen((value) => !value)}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line bg-surface text-muted lg:hidden"
              aria-label="Open menu"
            >
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8">
                <path d="M4 7h16M4 12h16M4 17h16" strokeLinecap="round" />
              </svg>
            </button>
          </div>
        </header>

        {open && (
          <div className="border-b border-line bg-surface px-3 py-2 lg:hidden">
            <div className="grid grid-cols-2 gap-1">
              {nav.map((item) => (
                <Link key={item.href} href={item.href}
                      className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] text-muted hover:bg-canvas">
                  <NavIcon name={item.icon} />
                  {t(item.key)}
                </Link>
              ))}
              {user.role === "admin" && (
                <Link href="/admin" className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] text-muted hover:bg-canvas">
                  <NavIcon name="admin" /> {t("admin")}
                </Link>
              )}
            </div>
          </div>
        )}

        <main className="mx-auto w-full max-w-[1180px] px-4 py-7 md:px-8 md:py-9">{children}</main>

        <footer className="mx-auto w-full max-w-[1180px] px-4 pb-10 pt-2 md:px-8">
          <p className="text-[11.5px] leading-relaxed text-muted">
            PulseLine gives navigation and cost information, not diagnosis or prescriptions. Prices are
            attributable public records and must be confirmed with the provider. Emergency: call{" "}
            <span className="font-medium text-ink">108</span> or <span className="font-medium text-ink">112</span>.
          </p>
        </footer>
      </div>
    </div>
  );
}
