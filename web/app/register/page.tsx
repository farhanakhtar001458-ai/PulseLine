import type { Metadata } from "next";
import GlassAuth from "@/components/GlassAuth";

export const metadata: Metadata = {
  title: "Create your account — PulseLine",
  description: "Create a free PulseLine account for cost history, care plans and saved comparisons.",
};

export default function RegisterPage() {
  return <GlassAuth initialMode="signup" />;
}
