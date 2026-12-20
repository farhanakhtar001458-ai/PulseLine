import React from "react";
import { Pressable, StyleSheet, Text, View, type ViewStyle } from "react-native";
import { theme } from "./theme";

export function Card({ children, style }: { children: React.ReactNode; style?: ViewStyle }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function Button({
  label,
  onPress,
  variant = "primary",
  disabled,
}: {
  label: string;
  onPress: () => void;
  variant?: "primary" | "secondary" | "danger";
  disabled?: boolean;
}) {
  const background =
    variant === "primary" ? theme.color.accent : variant === "danger" ? theme.color.alert : theme.color.surface;
  const color = variant === "secondary" ? theme.color.ink : "#FFFFFF";
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        styles.button,
        {
          backgroundColor: background,
          borderColor: variant === "secondary" ? theme.color.line : background,
          borderWidth: 1,
          opacity: disabled ? 0.5 : pressed ? 0.85 : 1,
        },
      ]}
    >
      <Text style={{ color, fontWeight: "600", fontSize: 13.5 }}>{label}</Text>
    </Pressable>
  );
}

export function Chip({ label, active, onPress }: { label: string; active?: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      style={[
        styles.chip,
        active
          ? { backgroundColor: theme.color.accentSoft, borderColor: theme.color.accent }
          : { backgroundColor: theme.color.surface, borderColor: theme.color.line },
      ]}
    >
      <Text style={{ fontSize: 11.5, color: active ? theme.color.accent : theme.color.muted }}>{label}</Text>
    </Pressable>
  );
}

export function SectionTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <View style={styles.sectionRow}>
      <Text style={theme.type.title}>{children}</Text>
      {action}
    </View>
  );
}

export function Badge({ label, tone = "neutral" }: { label: string; tone?: "neutral" | "accent" | "gold" | "alert" }) {
  const map = {
    neutral: { bg: theme.color.canvas, fg: theme.color.muted },
    accent: { bg: theme.color.accentSoft, fg: theme.color.accent },
    gold: { bg: theme.color.goldSoft, fg: "#6b5312" },
    alert: { bg: theme.color.alertSoft, fg: theme.color.alert },
  } as const;
  const colors = map[tone];
  return (
    <View style={{ borderRadius: theme.radius.pill, paddingHorizontal: 8, paddingVertical: 3, backgroundColor: colors.bg }}>
      <Text style={{ fontSize: 10.5, color: colors.fg }}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: theme.color.surface,
    borderRadius: theme.radius.md,
    borderWidth: 1,
    borderColor: theme.color.line,
    padding: 16,
    ...theme.shadow.card,
  },
  button: {
    borderRadius: theme.radius.sm,
    paddingVertical: 11,
    paddingHorizontal: 16,
    alignItems: "center",
    justifyContent: "center",
  },
  chip: {
    borderRadius: theme.radius.pill,
    borderWidth: 1,
    paddingHorizontal: 10,
    paddingVertical: 5,
    marginRight: 6,
    marginBottom: 6,
  },
  sectionRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 10 },
});
