import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { api, type Plan, type User } from "../api";
import { Badge, Card, SectionTitle } from "../components";
import { money, theme } from "../theme";

export default function HomeScreen({
  user,
  navigate,
  onSignOut,
}: {
  user: User;
  navigate: (route: "estimator" | "assistant" | "planner" | "emergency") => void;
  onSignOut: () => void;
}) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [mri, setMri] = useState<{ min: number; expected: number; max: number; confidence: string } | null>(null);

  useEffect(() => {
    api.plans().then((data) => setPlan(data.plans[0] ?? null)).catch(() => setPlan(null));
    api
      .estimate({ service_key: "mri_brain_plain", city: "Bhopal" })
      .then((data) =>
        data.estimate
          ? setMri({
              min: data.estimate.minimum,
              expected: data.estimate.expected,
              max: data.estimate.maximum,
              confidence: data.confidence || data.confidence_level || "—",
            })
          : setMri(null)
      )
      .catch(() => setMri(null));
  }, []);

  return (
    <ScrollView contentContainerStyle={{ padding: 20, paddingBottom: 40 }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start" }}>
        <View style={{ flex: 1 }}>
          <Text style={theme.type.micro}>NAMASTE</Text>
          <Text style={[theme.type.display, { marginTop: 4 }]} numberOfLines={1}>
            {user.full_name.split(" ")[0]}
          </Text>
        </View>
        <Text onPress={onSignOut} style={{ fontSize: 12, color: theme.color.muted }}>Sign out</Text>
      </View>

      <Pressable onPress={() => navigate("emergency")} style={{ marginTop: 18 }}>
        <Card style={{ borderColor: "#EBC5CB", backgroundColor: theme.color.alertSoft }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <View>
              <Text style={{ fontSize: 12.5, fontWeight: "600", color: theme.color.alert }}>Emergency?</Text>
              <Text style={{ fontSize: 12, color: "#7C1A25", marginTop: 2 }}>Call 108 · nearest facility</Text>
            </View>
            <Text style={{ fontSize: 22, fontWeight: "700", color: theme.color.alert }}>108</Text>
          </View>
        </Card>
      </Pressable>

      <View style={{ marginTop: 22 }}>
        <SectionTitle action={<Text onPress={() => navigate("estimator")} style={{ fontSize: 12, color: theme.color.accent }}>Open →</Text>}>
          MRI Brain (plain) in Bhopal
        </SectionTitle>
        <Card>
          {mri ? (
            <>
              <Text style={{ fontSize: 26, fontWeight: "700", color: theme.color.ink }}>
                {money(mri.min)} – {money(mri.max)}
              </Text>
              <Text style={[theme.type.small, { marginTop: 2 }]}>
                Expected {money(mri.expected)} · confidence {mri.confidence}
              </Text>
              <View style={{ marginTop: 8 }}>
                <Badge label="From verified published prices" tone="accent" />
              </View>
            </>
          ) : (
            <Text style={theme.type.small}>Pricing data is unavailable right now.</Text>
          )}
        </Card>
      </View>

      {plan && (
        <View style={{ marginTop: 22 }}>
          <SectionTitle action={<Text onPress={() => navigate("planner")} style={{ fontSize: 12, color: theme.color.accent }}>Open →</Text>}>
            {plan.title}
          </SectionTitle>
          <Card>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
              <View>
                <Text style={theme.type.micro}>ESTIMATED</Text>
                <Text style={{ fontSize: 18, fontWeight: "600" }}>{money(plan.totals.estimated)}</Text>
              </View>
              <View>
                <Text style={theme.type.micro}>PAID</Text>
                <Text style={{ fontSize: 18, fontWeight: "600", color: theme.color.accent }}>
                  {money(plan.totals.actual)}
                </Text>
              </View>
              <View>
                <Text style={theme.type.micro}>REMAINING</Text>
                <Text style={{ fontSize: 18, fontWeight: "600" }}>{money(plan.totals.remaining)}</Text>
              </View>
            </View>
            <Text style={[theme.type.small, { marginTop: 10 }]}>
              {plan.items.filter((item) => item.status === "completed").length} of {plan.items.length} items done
            </Text>
          </Card>
        </View>
      )}

      <View style={{ marginTop: 22 }}>
        <SectionTitle>Navigate</SectionTitle>
        <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {(
            [
              ["Cost estimator", "estimator"],
              ["AI assistant", "assistant"],
              ["Care planner", "planner"],
              ["Emergency", "emergency"],
            ] as const
          ).map(([label, route]) => (
            <Pressable key={route} onPress={() => navigate(route)} style={{ width: "48%", marginRight: "2%", marginBottom: 10 }}>
              <Card style={{ paddingVertical: 18 }}>
                <Text style={{ fontSize: 13.5, fontWeight: "600" }}>{label}</Text>
                <Text style={{ fontSize: 11, color: theme.color.muted, marginTop: 2 }}>Open</Text>
              </Card>
            </Pressable>
          ))}
        </View>
      </View>

      <Text style={[theme.type.micro, { marginTop: 14 }]}>
        Guidance only. Prices are published figures, not a quote from the hospital.
      </Text>
    </ScrollView>
  );
}
