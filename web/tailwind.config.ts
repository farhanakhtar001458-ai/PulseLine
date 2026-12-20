import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#F6F5F1",
        surface: "#FFFFFF",
        ink: "#10181A",
        muted: "#5A686D",
        line: "#E4E1D8",
        accent: { DEFAULT: "#0B4F4A", soft: "#E7EFEC", deep: "#073733" },
        gold: { DEFAULT: "#A8862B", soft: "#F5EEDC" },
        alert: { DEFAULT: "#A63D25", soft: "#FBEDE8" },
        info: { DEFAULT: "#2E5A7A", soft: "#EAF1F6" },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "-apple-system", "Segoe UI", "Roboto",
               "Noto Sans Devanagari", "sans-serif"],
        display: ["var(--font-display)", "Iowan Old Style", "Palatino Linotype", "Georgia", "serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(16,24,26,0.04), 0 8px 24px -16px rgba(16,24,26,0.18)",
        lift: "0 2px 4px rgba(16,24,26,0.05), 0 16px 40px -24px rgba(16,24,26,0.28)",
      },
      borderRadius: { xl: "14px", "2xl": "20px" },
      keyframes: {
        "fade-up": { "0%": { opacity: "0", transform: "translateY(6px)" }, "100%": { opacity: "1", transform: "none" } },
        pulse_soft: { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.45" } },
      },
      animation: {
        "fade-up": "fade-up 320ms cubic-bezier(0.22,1,0.36,1) both",
        "pulse-soft": "pulse_soft 1.6s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

export default config;
