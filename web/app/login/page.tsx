import type { Metadata } from "next";
import GlassAuth from "@/components/GlassAuth";

export const metadata: Metadata = {
  title: "Sign in — PulseLine",
  description: "Sign in to your PulseLine cost history, care plan and saved comparisons.",
};

export default function LoginPage() {
  return <GlassAuth initialMode="login" />;
}
