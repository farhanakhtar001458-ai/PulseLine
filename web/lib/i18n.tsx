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
    directory: "Hospital directory",
    medicalRates: "Medical reference rates",
    publishedPrices: "Provider price records",
    compare: "Compare",
    assistant: "AI assistant",
    reports: "Reports",
    planner: "Care plan",
    emergency: "Emergency",
    profile: "Profile",
    family: "Family sharing",
    admin: "Admin",
    signOut: "Sign out",
    city: "All India",
    tagline: "Healthcare navigation with prices you can trace",
    estimate: "Estimate a cost",
    find: "Find a centre",
    ask: "Ask the assistant",
    upload: "Read a report",
    langLabel: "Language",
    home: "Home",
    findCare: "Find care",
    costIntelligence: "Cost intelligence",
    myHealth: "My health",
    support: "Support",
    nearby: "Nearby facilities",
    specialities: "Specialities",
    comparison: "Compare providers",
    modelled: "Modelled estimates",
    appointments: "Appointments",
    search: "Search",
    searchPlaceholder: "Search a service, hospital or locality",
    menu: "Menu",
    close: "Close",
    account: "Account & privacy",
    help: "Help",
    skipToContent: "Skip to content",
    emergencyCall: "Emergency",
    costs: "Costs",
    assistantShort: "Assistant",
    findCareShort: "Find care",
  },
  hi: {
    dashboard: "डैशबोर्ड",
    estimator: "खर्च अनुमान",
    finder: "सुविधा खोजें",
    directory: "अस्पताल डायरेक्टरी",
    medicalRates: "मेडिकल संदर्भ दरें",
    publishedPrices: "अस्पतालों की प्रकाशित कीमतें",
    compare: "तुलना",
    assistant: "एआई सहायक",
    reports: "रिपोर्ट",
    planner: "देखभाल योजना",
    emergency: "आपातकाल",
    profile: "प्रोफ़ाइल",
    family: "परिवार शेयरिंग",
    admin: "एडमिन",
    signOut: "साइन आउट",
    city: "संपूर्ण भारत",
    tagline: "स्वास्थ्य मार्गदर्शन, कीमतों के स्रोत के साथ",
    estimate: "खर्च का अनुमान लगाएँ",
    find: "सेंटर खोजें",
    ask: "सहायक से पूछें",
    upload: "रिपोर्ट पढ़ें",
    langLabel: "भाषा",
    home: "होम",
    findCare: "सुविधा खोजें",
    costIntelligence: "खर्च की जानकारी",
    myHealth: "मेरा स्वास्थ्य",
    support: "सहायता",
    nearby: "आस-पास की सुविधाएँ",
    specialities: "विशेषज्ञताएँ",
    comparison: "अस्पतालों की तुलना",
    modelled: "अनुमानित खर्च",
    appointments: "अपॉइंटमेंट",
    search: "खोजें",
    searchPlaceholder: "सेवा, अस्पताल या इलाका खोजें",
    menu: "मेन्यू",
    close: "बंद करें",
    account: "अकाउंट और गोपनीयता",
    help: "सहायता",
    skipToContent: "मुख्य सामग्री पर जाएँ",
    emergencyCall: "आपातकाल",
    costs: "खर्च",
    assistantShort: "सहायक",
    findCareShort: "खोजें",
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
    if (stored === "hi" || stored === "en") {
      setLangState(stored);
      document.documentElement.lang = stored;
    }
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
