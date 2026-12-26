"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/lib/auth";
import { useLang } from "@/lib/i18n";
import { cx } from "./ui";

/* =============================================================================
   PulseLine 2.0 shell — task-based navigation over the existing route set.
   Every URL from 1.x is preserved; only the grouping, surface and type change.
   ========================================================================== */

const icons: Record<string, React.ReactNode> = {
  home: <path d="M4 11 12 4l8 7v9H4v-9Zm5 9v-5h6v5" />,
  estimator: <path d="M5 3h14v18H5V3Zm3 5h8M8 12h3m3 0h2M8 16h3m3 0h2" strokeLinecap="round" />,
  finder: (
    <>
      <path d="M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11Z" />
      <circle cx="12" cy="10" r="2.4" />
    </>
  ),
  directory: <path d="M4 5h16v14H4V5Zm0 4h16M8 5v14m0-9h4m-4 4h4" strokeLinecap="round" />,
  specialities: <path d="M12 4v16M4 12h16" strokeLinecap="round" />,
  compare: <path d="M5 6h6v12H5zM13 6h6v12h-6zM8 3v3m8 3v3" strokeLinecap="round" />,
  rates: <path d="M4 6h16M4 12h16M4 18h16M8 4v4m8 0v8m-8-2v4" strokeLinecap="round" />,
  publishedPrices: <path d="M4 7h16M6 11h12M8 15h8M10 19h4" strokeLinecap="round" />,
  modelled: <path d="M4 18V8m5 10V5m5 13v-6m5 6V9" strokeLinecap="round" />,
  assistant: <path d="M4 5h16v11H9l-5 4V5Zm4 5h8m-8 3h5" strokeLinecap="round" />,
  reports: <path d="M6 3h8l4 4v14H6V3Zm8 0v5h4M9 12h6M9 16h6" />,
  planner: <path d="M5 4h14v17H5V4Zm3 0V2m8 2V2M5 9h14M9 13h2m4 0h1M9 17h2m4 0h1" />,
  emergency: <path d="M12 3 2 21h20L12 3Zm0 6v6m0 3v.5" />,
  profile: <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 9a8 8 0 0 1 16 0" />,
  family: (
    <>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="3.4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.4A4 4 0 0 1 16 10.6" strokeLinecap="round" />
    </>
  ),
  admin: <path d="M4 6h16M4 12h16M4 18h10" />,
  more: <path d="M5 12h.01M12 12h.01M19 12h.01" strokeWidth="2.6" strokeLinecap="round" />,
  search: (
    <>
      <circle cx="11" cy="11" r="6" />
      <path d="m16 16 4 4" strokeLinecap="round" />
    </>
  ),
  chevron: <path d="m7 10 5 5 5-5" strokeLinecap="round" />,
  logout: <path d="M15 12H4m4-4-4 4 4 4m5-11h5a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-5" strokeLinecap="round" />,
  settings: <path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm8-3a8 8 0 0 0-.1-1.2l2-1.5-2-3.4-2.3.9a8 8 0 0 0-2-1.2L15.2 3h-4l-.4 2.6a8 8 0 0 0-2 1.2L6.5 5.9l-2 3.4 2 1.5a8 8 0 0 0 0 2.4l-2 1.5 2 3.4 2.3-.9a8 8 0 0 0 2 1.2l.4 2.6h4l.4-2.6a8 8 0 0 0 2-1.2l2.3.9 2-3.4-2-1.5c.1-.4.1-.8.1-1.2Z" />,
  shield: <path d="M12 3 5 6v6c0 4.4 3 7.6 7 9 4-1.4 7-4.6 7-9V6l-7-3Zm-2.5 9 2 2 3.5-4" strokeLinecap="round" />,
};

function Icon({ name, className }: { name: string; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className={cx("h-[18px] w-[18px]", className)}
    >
      {icons[name]}
    </svg>
  );
}

export function Brand({ compact = false, tone = "ink" }: { compact?: boolean; tone?: "ink" | "light" }) {
  return (
    <Link href="/" className="group inline-flex items-center gap-2.5 rounded-xl focus-ring" aria-label="PulseLine home">
      <span className="flex h-11 w-11 items-center justify-center rounded-[10px] bg-accent text-white md:h-9 md:w-9">
        <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth={2.2}
             strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M3 12h4l2-5 3 10 2-5h7" />
        </svg>
      </span>
      <span
        className={cx(
          "font-display text-[18px] font-semibold tracking-[-0.03em]",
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
  | "dashboard" | "estimator" | "finder" | "directory" | "medicalRates" | "publishedPrices"
  | "compare" | "assistant" | "reports" | "planner" | "emergency" | "profile" | "family" | "admin"
  | "home" | "costIntelligence" | "myHealth" | "support" | "findCare" | "modelled" | "specialities"
  | "nearby" | "appointments" | "costs" | "assistantShort" | "findCareShort";

type NavItem = { href: string; key: NavKey; icon: string; hint?: string };

const NAV_GROUPS: { label: string; key: NavKey; items: NavItem[] }[] = [
  {
    label: "Home",
    key: "home",
    items: [{ href: "/app", key: "home", icon: "home" }],
  },
  {
    label: "Find care",
    key: "findCare",
    items: [
      { href: "/app/finder", key: "nearby", icon: "finder", hint: "Nearby" },
      { href: "/app/directory", key: "directory", icon: "directory" },
      { href: "/app/specialities", key: "specialities", icon: "specialities" },
      { href: "/app/compare", key: "compare", icon: "compare" },
    ],
  },
  {
    label: "Cost intelligence",
    key: "costIntelligence",
    items: [
      { href: "/app/estimator", key: "estimator", icon: "estimator" },
      { href: "/app/estimator?mode=modelled", key: "modelled", icon: "modelled" },
      { href: "/app/rates", key: "medicalRates", icon: "rates" },
      { href: "/app/provider-prices", key: "publishedPrices", icon: "publishedPrices" },
    ],
  },
  {
    label: "My health",
    key: "myHealth",
    items: [
      { href: "/app/assistant", key: "assistant", icon: "assistant" },
      { href: "/app/reports", key: "reports", icon: "reports" },
      { href: "/app/planner", key: "planner", icon: "planner" },
      { href: "/app/family", key: "family", icon: "family" },
    ],
  },
  {
    label: "Support",
    key: "support",
    items: [
      { href: "/app/emergency", key: "emergency", icon: "emergency" },
      { href: "/app/profile", key: "profile", icon: "profile" },
    ],
  },
];

// Short labels keep the five-slot bar readable at 320px.
const MOBILE_NAV: (NavItem & { short: NavKey })[] = [
  { href: "/app", key: "home", icon: "home", short: "home" },
  { href: "/app/finder", key: "findCare", icon: "finder", short: "findCareShort" },
  { href: "/app/estimator", key: "estimator", icon: "estimator", short: "costs" },
  { href: "/app/assistant", key: "assistant", icon: "assistant", short: "assistantShort" },
];

function isActive(pathname: string, search: string, href: string) {
  const [clean, queryString] = href.split("?");
  if (clean === "/app") return pathname === "/app";
  const pathMatch = pathname === clean || pathname.startsWith(`${clean}/`);
  if (!pathMatch) return false;
  if (queryString) {
    const targetParams = new URLSearchParams(queryString);
    const currentParams = new URLSearchParams(search);
    for (const [k, v] of Array.from(targetParams.entries())) {
      if (currentParams.get(k) !== v) return false;
    }
    return true;
  }
  return true;
}

export default function Shell({ children, bare = false }: { children: React.ReactNode; bare?: boolean }) {
  const { user, loading, logout } = useAuth();
  const { lang, setLang, t } = useLang();
  const pathname = usePathname();
  const router = useRouter();
  const [drawer, setDrawer] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [searchStr, setSearchStr] = useState("");
  const profileRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (typeof window !== "undefined") setSearchStr(window.location.search.replace(/^\?/, ""));
  }, [pathname]);

  useEffect(() => {
    if (!loading && !user) {
      const target = pathname && pathname.startsWith("/") ? `?next=${encodeURIComponent(pathname)}` : "";
      router.replace(`/login${target}`);
    }
  }, [loading, user, router, pathname]);

  useEffect(() => {
    setDrawer(false);
    setProfileOpen(false);
  }, [pathname]);

  useEffect(() => {
    function onClick(event: MouseEvent) {
      if (profileRef.current && !profileRef.current.contains(event.target as Node)) setProfileOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setDrawer(false);
        setProfileOpen(false);
      }
    }
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  const allItems = [...NAV_GROUPS.flatMap((group) => group.items), ...(user?.role === "admin"
    ? [{ href: "/admin", key: "admin" as NavKey, icon: "admin" }]
    : [])];
  const activeItem = [...allItems]
    .sort((a, b) => {
      const aHasQ = a.href.includes("?") ? 1 : 0;
      const bHasQ = b.href.includes("?") ? 1 : 0;
      if (bHasQ !== aHasQ) return bHasQ - aHasQ;
      return b.href.split("?")[0].length - a.href.split("?")[0].length;
    })
    .find((item) => isActive(pathname, searchStr, item.href));
  const activeGroup = NAV_GROUPS.find((group) =>
    group.items.some((item) => isActive(pathname, searchStr, item.href))
  );

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas">
        <div className="flex items-center gap-3 text-[13px] text-muted" role="status">
          <span className="h-2 w-2 animate-pulse-soft rounded-full bg-accent" />
          Loading your workspace…
        </div>
      </div>
    );
  }
  if (!user) return null;

  if (bare) {
    return <div className="h-[100dvh] overflow-hidden bg-canvas">{children}</div>;
  }

  const submitSearch = (event: React.FormEvent) => {
    event.preventDefault();
    const term = query.trim();
    router.push(term ? `/app/directory?q=${encodeURIComponent(term)}` : "/app/directory");
  };

  const navLink = (item: NavItem, onNavigate?: () => void) => {
    const active = activeItem?.href === item.href;
    return (
      <Link
        key={item.href}
        href={item.href}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        className={cx(
          "group flex min-h-[40px] items-center gap-2.5 rounded-lg px-2.5 text-[13.5px] font-medium transition-colors focus-ring",
          active ? "bg-accent-soft text-accent-deep" : "text-[#3f5459] hover:bg-canvas hover:text-ink"
        )}
      >
        <Icon name={item.icon} className={cx("h-[17px] w-[17px]", active ? "text-accent" : "text-muted group-hover:text-accent")} />
        <span className="truncate">{t(item.key)}</span>
        {item.hint && <span className="ml-auto text-[10.5px] font-normal text-muted">{item.hint}</span>}
        {active && !item.hint && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-accent" aria-hidden />}
      </Link>
    );
  };

  return (
    <div className="min-h-screen bg-canvas">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[90] focus:rounded-lg focus:bg-accent focus:px-4 focus:py-2 focus:text-[13px] focus:font-semibold focus:text-white"
      >
        {t("skipToContent")}
      </a>

      {/* ---------------------------------------------------------------- sidebar */}
      <aside
        aria-label="Primary"
        className="fixed inset-y-0 left-0 z-40 hidden w-[248px] flex-col border-r border-line bg-surface lg:flex"
      >
        <div className="flex h-[64px] shrink-0 items-center px-5">
          <Brand />
        </div>

        <div className="mx-3 mb-3 rounded-xl border border-line bg-canvas px-3 py-2.5">
          <div className="flex items-center justify-between">
            <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted">Coverage</p>
            <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-mint">
              <span className="h-1.5 w-1.5 rounded-full bg-mint" aria-hidden /> Live
            </span>
          </div>
          <p className="mt-1 flex items-center gap-1.5 text-[13px] font-semibold text-ink">
            <Icon name="finder" className="h-4 w-4 text-accent" /> India · 703 cities
          </p>
          <p className="mt-0.5 text-[10.5px] text-muted">Published: Bhopal &amp; Nagpur</p>
        </div>

        <nav className="flex-1 overflow-y-auto px-2.5 pb-4 scroll-soft">
          {NAV_GROUPS.map((group) => (
            <div key={group.label + group.items[0].href} className="mb-2.5">
              <p className="px-2.5 pb-1 pt-1 text-[10px] font-semibold uppercase tracking-[0.13em] text-[#8ba0a3]">
                {t(group.key)}
              </p>
              <div className="space-y-0.5">{group.items.map((item) => navLink(item))}</div>
            </div>
          ))}

          {user.role === "admin" && (
            <div className="mb-3 border-t border-line pt-3">
              <p className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-[0.13em] text-[#8ba0a3]">Admin</p>
              <Link
                href="/admin"
                aria-current={pathname.startsWith("/admin") ? "page" : undefined}
                className={cx(
                  "flex min-h-[40px] items-center gap-2.5 rounded-lg px-2.5 text-[13.5px] font-medium transition-colors focus-ring",
                  pathname.startsWith("/admin")
                    ? "bg-accent-soft text-accent-deep"
                    : "text-[#3f5459] hover:bg-canvas hover:text-ink"
                )}
              >
                <Icon name="admin" className="h-[17px] w-[17px] text-muted" />
                {t("admin")}
              </Link>
            </div>
          )}
        </nav>

        <div className="border-t border-line p-2.5">
          <Link
            href="/app/emergency"
            className="flex items-center gap-2.5 rounded-lg border border-alert/20 bg-alert-soft px-2.5 py-2 text-[12px] font-semibold text-alert focus-ring hover:bg-[#f9dfe2]"
          >
            <Icon name="emergency" className="h-4 w-4" />
            Emergency · 108 / 112
          </Link>
          <div className="mt-2.5 flex items-center justify-between rounded-lg px-1 py-1">
            <div className="flex items-center gap-2">
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent-soft text-[12px] font-bold text-accent-deep">
                {(user.full_name || "P").slice(0, 1).toUpperCase()}
              </span>
              <div className="min-w-0">
                <p className="truncate text-[12px] font-semibold text-ink">{user.full_name}</p>
                <p className="truncate text-[10.5px] text-muted">{user.role === "admin" ? "Administrator" : "Patient"}</p>
              </div>
            </div>
            <button
              onClick={logout}
              className="rounded-md p-1.5 text-muted transition-colors hover:bg-canvas hover:text-alert focus-ring"
              aria-label={t("signOut")}
              title={t("signOut")}
            >
              <Icon name="logout" className="h-[16px] w-[16px]" />
            </button>
          </div>
        </div>
      </aside>

      {/* ---------------------------------------------------------------- content */}
      <div className="lg:pl-[248px]">
        <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur">
          <div className="mx-auto flex h-[64px] w-full max-w-[1280px] items-center gap-3 px-4 md:px-7">
            <div className="lg:hidden">
              <Brand compact />
            </div>

            <div className="hidden min-w-0 items-center gap-1.5 text-[12px] text-muted lg:flex">
              <Link href="/app" className="rounded px-1 py-0.5 hover:text-accent-deep focus-ring">PulseLine</Link>
              {activeGroup && (
                <>
                  <span aria-hidden className="text-line">/</span>
                  <span className="px-1">{activeGroup.label}</span>
                </>
              )}
              {activeItem && activeItem.href !== "/app" && (
                <>
                  <span aria-hidden className="text-line">/</span>
                  <span className="truncate px-1 font-medium text-ink">{t(activeItem.key)}</span>
                </>
              )}
            </div>

            <form onSubmit={submitSearch} role="search" className="ml-auto hidden max-w-[320px] flex-1 md:block">
              <label htmlFor="shell-search" className="sr-only">{t("search")}</label>
              <div className="relative">
                <Icon name="search" className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
                <input
                  id="shell-search"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder={t("searchPlaceholder")}
                  className="h-9 w-full rounded-lg border border-line bg-canvas pl-8 pr-3 text-[13px] text-ink placeholder:text-muted/80 focus-ring focus:border-accent/50 focus:bg-surface"
                />
              </div>
            </form>

            <div className="ml-auto flex items-center gap-1.5 md:ml-0">
              <Link
                href="/app/emergency"
                className="inline-flex h-11 items-center gap-1.5 rounded-lg border border-alert/25 bg-alert-soft px-3 text-[11.5px] font-semibold text-alert focus-ring hover:bg-[#f9dfe2] md:h-9 md:px-2.5"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-alert" aria-hidden />
                <span className="hidden sm:inline">{t("emergencyCall")} </span>108
              </Link>

              <div className="relative" ref={profileRef}>
                <button
                  onClick={() => setProfileOpen((value) => !value)}
                  aria-expanded={profileOpen}
                  aria-haspopup="menu"
                  className="flex h-11 items-center gap-1.5 rounded-lg border border-line bg-surface pl-1 pr-2 text-[12.5px] font-medium text-ink focus-ring hover:border-accent/35 md:h-9"
                >
                  <span className="flex h-7 w-7 items-center justify-center rounded-full bg-accent-soft text-[11px] font-bold text-accent-deep">
                    {(user.full_name || "P").slice(0, 1).toUpperCase()}
                  </span>
                  <span className="hidden max-w-[110px] truncate sm:inline">{user.full_name.split(" ")[0]}</span>
                  <Icon name="chevron" className="h-3.5 w-3.5 text-muted" />
                </button>
                {profileOpen && (
                  <div
                    role="menu"
                    className="absolute right-0 top-[calc(100%+6px)] z-50 w-[248px] overflow-hidden rounded-xl border border-line bg-surface shadow-lift"
                  >
                    <div className="border-b border-line px-3.5 py-3">
                      <p className="truncate text-[13px] font-semibold text-ink">{user.full_name}</p>
                      <p className="truncate text-[11.5px] text-muted">{user.email}</p>
                    </div>
                    <div className="p-1.5">
                      <Link href="/app/profile" role="menuitem" className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] text-ink hover:bg-canvas focus-ring">
                        <Icon name="profile" className="h-4 w-4 text-muted" /> {t("profile")}
                      </Link>
                      <Link href="/app/planner?tab=appointments" role="menuitem" className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] text-ink hover:bg-canvas focus-ring">
                        <Icon name="planner" className="h-4 w-4 text-muted" /> {t("appointments")}
                      </Link>
                      <Link href="/app/profile#privacy" role="menuitem" className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] text-ink hover:bg-canvas focus-ring">
                        <Icon name="shield" className="h-4 w-4 text-muted" /> {t("account")}
                      </Link>
                      {user.role === "admin" && (
                        <Link href="/admin" role="menuitem" className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] text-ink hover:bg-canvas focus-ring">
                          <Icon name="admin" className="h-4 w-4 text-muted" /> {t("admin")}
                        </Link>
                      )}
                    </div>
                    <div className="flex items-center justify-between gap-2 border-t border-line px-3 py-2.5">
                      <div className="flex items-center gap-1" role="group" aria-label={t("langLabel")}>
                        {(["en", "hi"] as const).map((code) => (
                          <button
                            key={code}
                            onClick={() => setLang(code)}
                            aria-pressed={lang === code}
                            className={cx(
                              "rounded-md px-2 py-1 text-[11px] font-semibold focus-ring",
                              lang === code ? "bg-accent text-white" : "text-muted hover:bg-canvas"
                            )}
                          >
                            {code === "en" ? "EN" : "हिं"}
                          </button>
                        ))}
                      </div>
                      <button
                        onClick={logout}
                        role="menuitem"
                        className="flex items-center gap-1.5 rounded-md px-2 py-1 text-[11.5px] font-medium text-muted hover:text-alert focus-ring"
                      >
                        <Icon name="logout" className="h-3.5 w-3.5" /> {t("signOut")}
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <button
                onClick={() => setDrawer(true)}
                className="flex h-11 w-11 items-center justify-center rounded-lg border border-line bg-surface text-ink focus-ring lg:hidden"
                aria-label={t("menu")}
                aria-expanded={drawer}
              >
                <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden>
                  <path d="M4 7h16M4 12h16M4 17h16" strokeLinecap="round" />
                </svg>
              </button>
            </div>
          </div>
        </header>

        {/* mobile drawer */}
        {drawer && (
          <div className="fixed inset-0 z-50 lg:hidden">
            <div className="absolute inset-0 bg-ink/35 backdrop-blur-[2px]" onClick={() => setDrawer(false)} aria-hidden />
            <div
              role="dialog"
              aria-modal="true"
              aria-label={t("menu")}
              className="absolute inset-y-0 right-0 flex w-[86%] max-w-[340px] flex-col bg-surface shadow-lift"
            >
              <div className="flex h-[60px] items-center justify-between border-b border-line px-4">
                <Brand />
                <button
                  onClick={() => setDrawer(false)}
                  aria-label={t("close")}
                  className="flex h-11 w-11 items-center justify-center rounded-lg text-muted hover:bg-canvas focus-ring"
                >
                  <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden>
                    <path d="m5 5 10 10M15 5 5 15" strokeLinecap="round" />
                  </svg>
                </button>
              </div>
              <div className="flex-1 overflow-y-auto px-3 py-3 scroll-soft">
                <form onSubmit={submitSearch} role="search" className="mb-3">
                  <label htmlFor="drawer-search" className="sr-only">{t("search")}</label>
                  <div className="relative">
                    <Icon name="search" className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
                    <input
                      id="drawer-search"
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      placeholder={t("searchPlaceholder")}
                      className="h-10 w-full rounded-lg border border-line bg-canvas pl-8 pr-3 text-[13px] focus-ring"
                    />
                  </div>
                </form>
                {NAV_GROUPS.map((group) => (
                  <div key={`drawer-${group.label}-${group.items[0].href}`} className="mb-3">
                    <p className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-[0.13em] text-[#8ba0a3]">
                      {t(group.key)}
                    </p>
                    <div className="space-y-0.5">{group.items.map((item) => navLink(item, () => setDrawer(false)))}</div>
                  </div>
                ))}
                {user.role === "admin" && (
                  <Link
                    href="/admin"
                    onClick={() => setDrawer(false)}
                    className="mt-1 flex min-h-[40px] items-center gap-2.5 rounded-lg border border-line px-2.5 text-[13.5px] font-medium text-ink"
                  >
                    <Icon name="admin" className="h-[17px] w-[17px] text-muted" /> {t("admin")}
                  </Link>
                )}
              </div>
              <div className="border-t border-line px-4 py-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent-soft text-[12px] font-bold text-accent-deep">
                      {(user.full_name || "P").slice(0, 1).toUpperCase()}
                    </span>
                    <div>
                      <p className="text-[12.5px] font-semibold text-ink">{user.full_name}</p>
                      <p className="text-[10.5px] text-muted">
                        {user.role === "admin"
                          ? lang === "hi"
                            ? "एडमिनिस्ट्रेटर"
                            : "Administrator"
                          : lang === "hi"
                          ? "मरीज़"
                          : "Patient"}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-1" role="group" aria-label={t("langLabel")}>
                    {(["en", "hi"] as const).map((code) => (
                      <button
                        key={`drawer-lang-${code}`}
                        onClick={() => setLang(code)}
                        aria-pressed={lang === code}
                        className={cx("rounded-md px-2 py-1 text-[11px] font-semibold", lang === code ? "bg-accent text-white" : "text-muted")}
                      >
                        {code === "en" ? "EN" : "हिं"}
                      </button>
                    ))}
                  </div>
                </div>
                <button onClick={logout} className="mt-2.5 w-full rounded-lg border border-line py-2 text-[12.5px] font-medium text-muted hover:text-alert">
                  {t("signOut")}
                </button>
              </div>
            </div>
          </div>
        )}

        <main id="main" className="mx-auto w-full max-w-[1280px] px-4 pb-28 pt-6 md:px-7 md:py-8 lg:pb-12">
          {children}
        </main>

        <footer className="mx-auto hidden w-full max-w-[1280px] px-4 pb-10 md:px-7 lg:block">
          <div className="flex flex-wrap items-start justify-between gap-3 border-t border-line pt-4">
            <p className="max-w-2xl text-[11.5px] leading-relaxed text-muted">
              PulseLine provides navigation and cost information — not diagnosis or prescriptions. Prices are
              attributable public records and must be confirmed with the provider.
            </p>
            <p className="text-[11.5px] font-medium text-ink">
              Emergency: <span className="text-alert">108</span> · <span className="text-alert">112</span>
            </p>
          </div>
        </footer>
      </div>

      {/* ------------------------------------------------------------ mobile tabs */}
      <nav
        aria-label="Primary mobile"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface pb-[max(6px,env(safe-area-inset-bottom))] pt-1.5 lg:hidden"
      >
        <div className="mx-auto grid max-w-lg grid-cols-5">
          {MOBILE_NAV.map((item) => {
            const active = activeItem?.href === item.href;
            return (
              <Link
                key={`m-${item.href}`}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "flex min-h-[52px] flex-col items-center justify-center gap-1 text-[10px] font-medium",
                  active ? "text-accent-deep" : "text-muted"
                )}
              >
                <span className={cx("flex h-7 w-7 items-center justify-center rounded-lg", active && "bg-accent-soft text-accent")}>
                  <Icon name={item.icon} />
                </span>
                <span className="max-w-[76px] truncate">{t(item.short)}</span>
              </Link>
            );
          })}
          <button
            onClick={() => setDrawer(true)}
            className="flex min-h-[52px] flex-col items-center justify-center gap-1 text-[10px] font-medium text-muted"
            aria-label={t("menu")}
            aria-expanded={drawer}
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-lg">
              <Icon name="more" />
            </span>
            {t("menu")}
          </button>
        </div>
      </nav>
    </div>
  );
}
