import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Aurora theme — cool porcelain canvas, indigo/violet action colour and a
        // deep midnight navigation rail. Deliberately different from the old
        // cream + teal + serif identity.
        canvas: "#F3F5FB",
        surface: "#FFFFFF",
        ink: "#0B1220",
        muted: "#5D6B85",
        line: "#E2E8F4",
        accent: { DEFAULT: "#4F46E5", soft: "#EEF2FF", deep: "#3730A3" },
        gold: { DEFAULT: "#D97706", soft: "#FFF7E6" },
        alert: { DEFAULT: "#E11D48", soft: "#FFF1F4" },
        info: { DEFAULT: "#0284C7", soft: "#EFF9FF" },
        mint: { DEFAULT: "#0D9488", soft: "#ECFDF9" },
        night: { DEFAULT: "#0B1020", soft: "#141B31" },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "Avenir Next", "Segoe UI", "system-ui", "-apple-system",
               "Roboto", "Noto Sans Devanagari", "sans-serif"],
        display: ["var(--font-display)", "Avenir Next", "Segoe UI", "system-ui",
                  "Noto Sans Devanagari", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(15,23,42,0.03), 0 14px 34px -26px rgba(30,41,99,0.34)",
        lift: "0 2px 4px rgba(15,23,42,0.04), 0 24px 54px -30px rgba(30,41,99,0.42)",
        glow: "0 18px 45px -20px rgba(79,70,229,0.55)",
      },
      borderRadius: { xl: "14px", "2xl": "22px", "3xl": "30px" },
      keyframes: {
        "fade-up": { "0%": { opacity: "0", transform: "translateY(8px)" }, "100%": { opacity: "1", transform: "none" } },
        pulse_soft: { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.45" } },
        float_slow: { "0%,100%": { transform: "translate3d(0,0,0)" }, "50%": { transform: "translate3d(0,-8px,0)" } },
      },
      animation: {
        "fade-up": "fade-up 380ms cubic-bezier(0.22,1,0.36,1) both",
        "pulse-soft": "pulse_soft 1.6s ease-in-out infinite",
        "float-slow": "float_slow 7s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

export default config;
