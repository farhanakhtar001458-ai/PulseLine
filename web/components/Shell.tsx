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
  directory: <path d="M4 5h16v14H4V5Zm0 4h16M8 5v14m0-9h4m-4 4h4" strokeLinecap="round" />,
  rates: <path d="M4 6h16M4 12h16M4 18h16M8 4v4m8 0v8m-8-2v4" strokeLinecap="round" />,
  publishedPrices: <path d="M3 6h18M5 10h14M7 14h10M9 18h6" strokeLinecap="round" />,
  compare: <path d="M4 6h7v12H4zM13 6h7v12h-7z" />,
  assistant: <path d="M4 5h16v11H9l-5 4V5Z" />,
  reports: <path d="M6 3h8l4 4v14H6V3Zm8 0v5h4M9 12h6M9 16h6" />,
  planner: <path d="M5 4h14v17H5V4Zm3 0V2m8 2V2M5 9h14M9 13h2m4 0h1M9 17h2m4 0h1" />,
  emergency: <path d="M12 3 2 21h20L12 3Zm0 6v6m0 3v.5" />,
  profile: <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 9a8 8 0 0 1 16 0" />,
  admin: <path d="M4 6h16M4 12h16M4 18h10" />,
  more: <path d="M5 12h.01M12 12h.01M19 12h.01" strokeWidth="2.6" strokeLinecap="round" />,
};

function NavIcon({ name, className }: { name: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"
         strokeLinecap="round" strokeLinejoin="round" className={cx("h-[19px] w-[19px]", className)}>
      {icons[name]}
    </svg>
  );
}

export function Brand({
  compact = false,
  tone = "ink",
}: {
  compact?: boolean;
  tone?: "ink" | "light";
}) {
  return (
    <Link href="/" className="group inline-flex items-center gap-2.5 rounded-xl focus-ring">
      <span className="relative flex h-10 w-10 items-center justify-center rounded-[13px] bg-gradient-to-br from-indigo-500 via-violet-500 to-fuchsia-500 text-white shadow-[0_8px_20px_-10px_rgba(79,70,229,0.9)]">
        <svg viewBox="0 0 24 24" className="h-[19px] w-[19px]" fill="none" stroke="currentColor" strokeWidth="2.2"
             strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 12h4l2-5 3 10 2-5h7" />
        </svg>
      </span>
      <span
        className={cx(
          "font-display text-[19px] font-bold tracking-[-0.035em]",
          tone === "light" ? "text-white" : "text-ink",
          compact && "hidden sm:block"
        )}
      >
        PulseLine
      </span>
    </Link>
  );
}

type NavKey =
  | "dashboard"
  | "estimator"
  | "finder"
  | "directory"
  | "medicalRates"
  | "publishedPrices"
  | "compare"
  | "assistant"
  | "reports"
  | "planner"
  | "emergency"
  | "profile";

type NavItem = { href: string; key: NavKey; icon: string };

const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Plan your care",
    items: [
      { href: "/app", key: "dashboard" as const, icon: "dashboard" },
      { href: "/app/estimator", key: "estimator" as const, icon: "estimator" },
      { href: "/app/finder", key: "finder" as const, icon: "finder" },
      { href: "/app/directory", key: "directory" as const, icon: "directory" },
    ],
  },
  {
    label: "Explore the data",
    items: [
      { href: "/app/rates", key: "medicalRates" as const, icon: "rates" },
      { href: "/app/provider-prices", key: "publishedPrices" as const, icon: "publishedPrices" },
      { href: "/app/compare", key: "compare" as const, icon: "compare" },
    ],
  },
  {
    label: "Understand",
    items: [
      { href: "/app/assistant", key: "assistant" as const, icon: "assistant" },
      { href: "/app/reports", key: "reports" as const, icon: "reports" },
      { href: "/app/planner", key: "planner" as const, icon: "planner" },
    ],
  },
  {
    label: "Help & account",
    items: [
      { href: "/app/emergency", key: "emergency" as const, icon: "emergency" },
      { href: "/app/profile", key: "profile" as const, icon: "profile" },
    ],
  },
];

const MOBILE_NAV: (NavItem & { label: string })[] = [
  { href: "/app", key: "dashboard" as const, icon: "dashboard", label: "Home" },
  { href: "/app/estimator", key: "estimator" as const, icon: "estimator", label: "Costs" },
  { href: "/app/assistant", key: "assistant" as const, icon: "assistant", label: "Assistant" },
  { href: "/app/reports", key: "reports" as const, icon: "reports", label: "Reports" },
];

export default function Shell({ children, bare = false }: { children: React.ReactNode; bare?: boolean }) {
  const { user, loading, logout } = useAuth();
  const { lang, setLang, t } = useLang();
  const pathname = usePathname();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  useEffect(() => setMenuOpen(false), [pathname]);

  const allItems = NAV_GROUPS.flatMap((group) => group.items);
  const activeItem = [...allItems]
    .sort((a, b) => b.href.length - a.href.length)
    .find((item) => (item.href === "/app" ? pathname === "/app" : pathname.startsWith(item.href)));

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
      {/* ---------------------------------------------------------- desktop rail */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[264px] flex-col overflow-hidden bg-night text-slate-300 lg:flex">
        <div className="pointer-events-none absolute inset-0 aurora-mesh opacity-95" />
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_0%,rgba(255,255,255,0.08),transparent_45%)]" />

        <div className="relative flex h-[76px] shrink-0 items-center px-5">
          <Brand tone="light" />
        </div>

        <div className="relative mx-4 mb-3 rounded-2xl border border-white/10 bg-white/[0.07] px-3.5 py-3 backdrop-blur">
          <div className="flex items-center justify-between">
            <p className="text-[10px] font-bold uppercase tracking-[0.15em] text-indigo-200/80">Launch city</p>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-400/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-200">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-300" />
              Live
            </span>
          </div>
          <div className="mt-1.5 flex items-center gap-2 text-[15px] font-semibold text-white">
            <svg viewBox="0 0 24 24" className="h-4 w-4 text-indigo-300" fill="none" stroke="currentColor" strokeWidth="1.8">
              <path d="M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11Z" />
              <circle cx="12" cy="10" r="2.3" />
            </svg>
            Bhopal, MP
          </div>
        </div>

        <nav className="relative flex-1 overflow-y-auto px-3 pb-4">
          {NAV_GROUPS.map((group) => (
            <div key={group.label} className="mb-4">
              <p className="px-3 pb-1.5 text-[9.5px] font-bold uppercase tracking-[0.16em] text-slate-500">{group.label}</p>
              <div className="space-y-1">
                {group.items.map((item) => {
                  const active = activeItem?.href === item.href;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      className={cx(
                        "group flex min-h-[44px] items-center gap-3 rounded-xl px-3 text-[13.5px] font-medium transition-all focus-ring",
                        active
                          ? "bg-white text-night shadow-[0_8px_20px_-14px_rgba(0,0,0,0.8)]"
                          : "text-slate-400 hover:bg-white/[0.08] hover:text-white"
                      )}
                    >
                      <span
                        className={cx(
                          "flex h-8 w-8 items-center justify-center rounded-lg transition-colors",
                          active ? "bg-accent-soft text-accent-deep" : "bg-white/[0.05] text-slate-400 group-hover:text-white"
                        )}
                      >
                        <NavIcon name={item.icon} />
                      </span>
                      <span className="truncate">{t(item.key)}</span>
                      {active && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-accent" />}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}

          {user.role === "admin" && (
            <Link
              href="/admin"
              className={cx(
                "flex min-h-[44px] items-center gap-3 rounded-xl px-3 text-[13.5px] font-medium transition-colors",
                pathname.startsWith("/admin")
                  ? "bg-white text-night"
                  : "text-slate-400 hover:bg-white/[0.08] hover:text-white"
              )}
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-white/[0.05]">
                <NavIcon name="admin" />
              </span>
              {t("admin")}
            </Link>
          )}
        </nav>

        <div className="relative border-t border-white/10 p-3.5">
          <div className="flex items-center gap-3 rounded-xl px-1 py-1">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-indigo-400 to-fuchsia-400 text-[13px] font-bold text-white">
              {(user.full_name || "P").slice(0, 1).toUpperCase()}
            </span>
            <div className="min-w-0">
              <p className="truncate text-[12.5px] font-semibold text-white">{user.full_name}</p>
              <p className="truncate text-[10.5px] text-slate-500">{user.email}</p>
            </div>
          </div>
          <div className="mt-2.5 flex items-center justify-between">
            <div className="flex rounded-lg border border-white/10 bg-white/[0.05] p-0.5">
              {(["en", "hi"] as const).map((code) => (
                <button
                  key={code}
                  onClick={() => setLang(code)}
                  className={cx(
                    "rounded-md px-2.5 py-1 text-[11px] font-semibold transition-colors",
                    lang === code ? "bg-white text-night" : "text-slate-400 hover:text-white"
                  )}
                  aria-pressed={lang === code}
                >
                  {code === "en" ? "EN" : "हिं"}
                </button>
              ))}
            </div>
            <button onClick={logout} className="text-[11.5px] font-medium text-slate-400 transition-colors hover:text-white">
              {t("signOut")}
            </button>
          </div>
        </div>
      </aside>

      {/* --------------------------------------------------------------- content */}
      <div className="lg:pl-[264px]">
        <header className="sticky top-0 z-30 border-b border-line/70 bg-canvas/80 backdrop-blur-xl">
          <div className="mx-auto flex h-[68px] w-full max-w-[1240px] items-center justify-between gap-3 px-4 md:px-8">
            <div className="flex min-w-0 items-center gap-3">
              <div className="lg:hidden">
                <Brand compact />
              </div>
              <div className="hidden min-w-0 lg:block">
                <p className="truncate font-display text-[15px] font-bold tracking-[-0.02em] text-ink">
                  {activeItem ? t(activeItem.key) : "PulseLine"}
                </p>
                <p className="text-[10.5px] text-muted">Bhopal · verified healthcare costs</p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <span className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1.5 text-[11px] font-medium text-muted xl:inline-flex">
                <span className="h-1.5 w-1.5 rounded-full bg-mint" />
                Every price carries a source
              </span>
              <Link
                href="/app/emergency"
                className="inline-flex h-10 items-center gap-1.5 rounded-xl border border-alert/20 bg-alert-soft px-3 text-[12px] font-semibold text-alert transition-colors hover:bg-alert/10"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-alert" />
                <span className="hidden sm:inline">Emergency · </span>108
              </Link>
              <button
                onClick={() => setMenuOpen((value) => !value)}
                className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-line bg-surface text-muted transition-colors hover:text-ink lg:hidden"
                aria-label="Open menu"
                aria-expanded={menuOpen}
              >
                <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <path d="M4 7h16M4 12h16M4 17h16" strokeLinecap="round" />
                </svg>
              </button>
            </div>
          </div>
        </header>

        {menuOpen && (
          <div className="border-b border-line bg-surface px-3 py-3 shadow-card lg:hidden">
            <div className="grid grid-cols-2 gap-2">
              {allItems.map((item) => {
                const active = activeItem?.href === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cx(
                      "flex min-h-[48px] items-center gap-2.5 rounded-xl border px-3 text-[13px] font-medium",
                      active
                        ? "border-accent/25 bg-accent-soft text-accent-deep"
                        : "border-line bg-canvas text-muted"
                    )}
                  >
                    <NavIcon name={item.icon} />
                    {t(item.key)}
                  </Link>
                );
              })}
              {user.role === "admin" && (
                <Link href="/admin" className="flex min-h-[48px] items-center gap-2.5 rounded-xl border border-line bg-canvas px-3 text-[13px] font-medium text-muted">
                  <NavIcon name="admin" /> {t("admin")}
                </Link>
              )}
            </div>
            <div className="mt-3 flex items-center justify-between border-t border-line pt-3">
              <div className="flex rounded-lg border border-line p-0.5">
                {(["en", "hi"] as const).map((code) => (
                  <button
                    key={code}
                    onClick={() => setLang(code)}
                    className={cx(
                      "rounded-md px-3 py-1.5 text-[11px] font-semibold",
                      lang === code ? "bg-night text-white" : "text-muted"
                    )}
                  >
                    {code === "en" ? "EN" : "हिं"}
                  </button>
                ))}
              </div>
              <button onClick={logout} className="text-[12px] font-medium text-muted">Sign out</button>
            </div>
          </div>
        )}

        <main className="mx-auto w-full max-w-[1240px] px-4 pb-28 pt-6 md:px-8 md:py-9 lg:pb-12">{children}</main>

        <footer className="mx-auto hidden w-full max-w-[1240px] px-4 pb-10 pt-2 md:px-8 lg:block">
          <p className="text-[11.5px] leading-relaxed text-muted">
            PulseLine gives navigation and cost information, not diagnosis or prescriptions. Prices are
            attributable public records and must be confirmed with the provider. Emergency: call{" "}
            <span className="font-semibold text-ink">108</span> or <span className="font-semibold text-ink">112</span>.
          </p>
        </footer>
      </div>

      {/* ---------------------------------------------------------- mobile tabs */}
      <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-line/80 bg-surface/95 pb-[max(6px,env(safe-area-inset-bottom))] pt-1.5 backdrop-blur-xl lg:hidden">
        <div className="mx-auto grid max-w-lg grid-cols-5">
          {MOBILE_NAV.map((item) => {
            const active = activeItem?.href === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cx(
                  "flex min-h-[54px] flex-col items-center justify-center gap-1 rounded-xl text-[10px] font-semibold transition-colors",
                  active ? "text-accent" : "text-muted"
                )}
              >
                <span className={cx("flex h-8 w-8 items-center justify-center rounded-xl", active && "bg-accent-soft")}>
                  <NavIcon name={item.icon} />
                </span>
                {item.label}
              </Link>
            );
          })}
          <button
            onClick={() => setMenuOpen((value) => !value)}
            className="flex min-h-[54px] flex-col items-center justify-center gap-1 rounded-xl text-[10px] font-semibold text-muted"
            aria-label="More navigation"
            aria-expanded={menuOpen}
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-xl">
              <NavIcon name="more" />
            </span>
            More
          </button>
        </div>
      </nav>
    </div>
  );
}
