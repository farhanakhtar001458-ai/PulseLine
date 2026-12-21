"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cx } from "./ui";

const MODES = [
  { href: "/app/finder", label: "Nearby facilities", note: "Bhopal localities" },
  { href: "/app/directory", label: "National directory", note: "All India listings" },
  { href: "/app/specialities", label: "Specialities", note: "What each centre treats" },
  { href: "/app/compare", label: "Compare providers", note: "Side-by-side evidence" },
] as const;

/** Shared mode switch for the four Find Care surfaces — URLs stay distinct. */
export function FindCareTabs() {
  const pathname = usePathname();
  return (
    <nav aria-label="Find care views" className="mb-5 flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-1">
      {MODES.map((mode) => {
        const active = pathname === mode.href;
        return (
          <Link
            key={mode.href}
            href={mode.href}
            aria-current={active ? "page" : undefined}
            className={cx(
              "flex min-h-[44px] shrink-0 flex-col justify-center rounded-lg px-3 py-1.5 transition-colors focus-ring",
              active ? "bg-accent-soft text-accent-deep" : "text-muted hover:bg-canvas hover:text-ink"
            )}
          >
            <span className="text-[12.5px] font-semibold leading-tight">{mode.label}</span>
            <span className="text-[10.5px] leading-tight opacity-75">{mode.note}</span>
          </Link>
        );
      })}
    </nav>
  );
}
