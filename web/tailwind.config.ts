import type { Config } from "tailwindcss";

/**
 * PulseLine 2.0 — "Clinical Intelligence" design tokens.
 *
 * The palette keeps every existing semantic class name (canvas / surface / ink / muted /
 * line / accent / gold / alert / info / mint / night) so routes and components compiled
 * against the old theme keep working — only the values changed. Teal replaces indigo.
 */
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#F6F9F8",
        surface: "#FFFFFF",
        ink: "#172B32",
        muted: "#62757B",
        line: "#E2EBE9",
        // Primary action = clinical teal.
        accent: { DEFAULT: "#087F8C", soft: "#E5F5F1", deep: "#07545B" },
        // Warning / caution (was "gold").
        gold: { DEFAULT: "#A9680A", soft: "#FBF2E3" },
        // Error.
        alert: { DEFAULT: "#B42332", soft: "#FBEAEC" },
        // Information.
        info: { DEFAULT: "#2563A6", soft: "#EAF1F9" },
        // Success.
        mint: { DEFAULT: "#16845B", soft: "#E7F5EF" },
        // Deep teal surface (nav marks, emergency strip). No navy.
        night: { DEFAULT: "#07545B", soft: "#0B6B74" },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "Inter", "Segoe UI", "system-ui", "-apple-system", "Roboto",
               "Noto Sans Devanagari", "sans-serif"],
        display: ["var(--font-display)", "Inter", "Segoe UI", "system-ui",
                  "Noto Sans Devanagari", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(23,43,50,0.04), 0 10px 26px -22px rgba(23,43,50,0.28)",
        lift: "0 2px 4px rgba(23,43,50,0.05), 0 20px 44px -30px rgba(23,43,50,0.32)",
        glow: "0 12px 30px -18px rgba(8,127,140,0.55)",
      },
      borderRadius: { xl: "12px", "2xl": "16px", "3xl": "24px" },
      keyframes: {
        "fade-up": { "0%": { opacity: "0", transform: "translateY(8px)" }, "100%": { opacity: "1", transform: "none" } },
        pulse_soft: { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.45" } },
        float_slow: { "0%,100%": { transform: "translate3d(0,0,0)" }, "50%": { transform: "translate3d(0,-8px,0)" } },
      },
      animation: {
        "fade-up": "fade-up 320ms cubic-bezier(0.22,1,0.36,1) both",
        "pulse-soft": "pulse_soft 1.6s ease-in-out infinite",
        "float-slow": "float_slow 7s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

export default config;
