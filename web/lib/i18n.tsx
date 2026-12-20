"use client";

import { createContext, useContext, useEffect, useMemo, useState } from "react";

export type Lang = "en" | "hi";

/**
 * Deliberately narrow bilingual layer: navigation, primary actions and the assistant
 * default language. Body copy in data-bearing screens stays English until reviewed
 * Hindi content exists for each price/provenance field. We do not machine-translate
 * medical or pricing text at runtime.
 */
const strings = {
  en: {
    dashboard: "Dashboard",
    estimator: "Cost estimator",
    finder: "Find care",
    directory: "Hospital directory",\n    medicalRates: "Medical reference rates",\n    publishedPrices: "Provider price records",
    compare: "Compare",
    assistant: "AI assistant",
    reports: "Reports",
    planner: "Care plan",
    emergency: "Emergency",
    profile: "Profile",
    admin: "Admin",
    signOut: "Sign out",
    city: "Bhopal",
    tagline: "Healthcare navigation with prices you can trace",
    estimate: "Estimate a cost",
    find: "Find a centre",
    ask: "Ask the assistant",
    upload: "Read a report",
    langLabel: "Language",
  },
  hi: {
    dashboard: "डैशबोर्ड",
    estimator: "खर्च अनुमान",
    finder: "सुविधा खोजें",
    directory: "अस्पताल डायरेक्टरी",\n    medicalRates: "मेडिकल संदर्भ दरें",\n    publishedPrices: "अस्पतालों की प्रकाशित कीमतें",
    compare: "तुलना",
    assistant: "एआई सहायक",
    reports: "रिपोर्ट",
    planner: "देखभाल योजना",
    emergency: "आपातकाल",
    profile: "प्रोफ़ाइल",
    admin: "एडमिन",
    signOut: "साइन आउट",
    city: "भोपाल",
    tagline: "स्वास्थ्य मार्गदर्शन, कीमतों के स्रोत के साथ",
    estimate: "खर्च का अनुमान लगाएँ",
    find: "सेंटर खोजें",
    ask: "सहायक से पूछें",
    upload: "रिपोर्ट पढ़ें",
    langLabel: "भाषा",
  },
} as const;

type Key = keyof typeof strings["en"];

const LangContext = createContext<{ lang: Lang; setLang: (lang: Lang) => void; t: (key: Key) => string } | null>(
  null
);

export function LangProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>("en");

  useEffect(() => {
    const stored = window.localStorage.getItem("pulseline.lang") as Lang | null;
    if (stored === "hi" || stored === "en") setLangState(stored);
  }, []);

  const setLang = (next: Lang) => {
    setLangState(next);
    window.localStorage.setItem("pulseline.lang", next);
    document.documentElement.lang = next;
  };

  const value = useMemo(
    () => ({ lang, setLang, t: (key: Key) => strings[lang][key] }),
    [lang]
  );
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

export function useLang() {
  const context = useContext(LangContext);
  if (!context) throw new Error("useLang must be used inside LangProvider");
  return context;
}
