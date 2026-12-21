/**
 * PulseLine 2.0 — "Clinical Intelligence" tokens for Expo.
 * Same values as web/tailwind.config.ts so the two surfaces read as one product.
 */
export const theme = {
  color: {
    canvas: "#F6F9F8",
    surface: "#FFFFFF",
    ink: "#172B32",
    muted: "#62757B",
    line: "#E2EBE9",
    accent: "#087F8C",
    accentDeep: "#07545B",
    accentSoft: "#E5F5F1",
    mint: "#16845B",
    mintSoft: "#E7F5EF",
    gold: "#A9680A",
    goldSoft: "#FBF2E3",
    alert: "#B42332",
    alertSoft: "#FBEAEC",
    info: "#2563A6",
    infoSoft: "#EAF1F9",
  },
  radius: { sm: 8, md: 12, lg: 16, pill: 999 },
  space: (n: number) => n * 4,
  type: {
    display: { fontSize: 26, lineHeight: 32, fontWeight: "600" as const, color: "#172B32" },
    title: { fontSize: 18, lineHeight: 24, fontWeight: "600" as const, color: "#172B32" },
    body: { fontSize: 14, lineHeight: 21, color: "#172B32" },
    small: { fontSize: 12, lineHeight: 18, color: "#62757B" },
    micro: { fontSize: 10.5, lineHeight: 15, color: "#62757B", letterSpacing: 0.4 },
  },
  shadow: {
    card: {
      shadowColor: "#172B32",
      shadowOpacity: 0.06,
      shadowRadius: 12,
      shadowOffset: { width: 0, height: 6 },
      elevation: 2,
    },
  },
};

export const money = (value: number | null | undefined) =>
  value === null || value === undefined ? "—" : `₹${Math.round(value).toLocaleString("en-IN")}`;
