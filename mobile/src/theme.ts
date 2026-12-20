export const theme = {
  color: {
    canvas: "#F6F5F1",
    surface: "#FFFFFF",
    ink: "#10181A",
    muted: "#5A686D",
    line: "#E4E1D8",
    accent: "#0B4F4A",
    accentSoft: "#E7EFEC",
    gold: "#A8862B",
    goldSoft: "#F5EEDC",
    alert: "#A63D25",
    alertSoft: "#FBEDE8",
  },
  radius: { sm: 8, md: 12, lg: 16, pill: 999 },
  space: (n: number) => n * 4,
  type: {
    display: { fontSize: 26, lineHeight: 32, fontWeight: "600" as const, color: "#10181A" },
    title: { fontSize: 18, lineHeight: 24, fontWeight: "600" as const, color: "#10181A" },
    body: { fontSize: 14, lineHeight: 21, color: "#10181A" },
    small: { fontSize: 12, lineHeight: 18, color: "#5A686D" },
    micro: { fontSize: 10.5, lineHeight: 15, color: "#5A686D", letterSpacing: 0.4 },
  },
  shadow: {
    card: {
      shadowColor: "#10181A",
      shadowOpacity: 0.06,
      shadowRadius: 12,
      shadowOffset: { width: 0, height: 6 },
      elevation: 2,
    },
  },
};

export const money = (value: number | null | undefined) =>
  value === null || value === undefined ? "—" : `₹${Math.round(value).toLocaleString("en-IN")}`;
