"use client";

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import Shell from "@/components/Shell";

export default function AppLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  // The assistant is a full-height conversational surface with its own history rail.
  const bare = pathname?.startsWith("/app/assistant") ?? false;
  return <Shell bare={bare}>{children}</Shell>;
}
