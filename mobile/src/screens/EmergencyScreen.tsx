import React, { useEffect, useState } from "react";
import { Linking, ScrollView, Text, View } from "react-native";
import { api, type Provider } from "../api";
import { Badge, Button, Card, SectionTitle } from "../components";
import { theme } from "../theme";

type Guidance = { numbers: { label: string; number: string; note: string }[]; steps: string[]; limits: string[] };

const FALLBACK: Guidance = {
  numbers: [
    { label: "Ambulance", number: "108", note: "Free emergency ambulance, Madhya Pradesh" },
    { label: "Emergency", number: "112", note: "Police, fire and medical response" },
    { label: "Tele-MANAS", number: "14416", note: "Mental health support" },
  ],
  steps: ["Call 108 before travelling if the patient is unstable.", "Do not drive yourself if you feel faint."],
  limits: ["Live bed and ICU availability is not available in this release."],
};

export default function EmergencyScreen({ onBack }: { onBack: () => void }) {
  const [guidance, setGuidance] = useState<Guidance>(FALLBACK);
  const [facilities, setFacilities] = useState<Provider[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .emergency()
      .then((data) => {
        if (data.guidance?.numbers?.length) setGuidance(data.guidance);
        setFacilities(data.facilities.slice(0, 5));
      })
      .catch(() => setError("Could not load facilities. Call 108."));
  }, []);

  return (
    <ScrollView contentContainerStyle={{ padding: 20, paddingBottom: 40 }}>
      <Text onPress={onBack} style={{ fontSize: 12, color: theme.color.muted }}>← Back</Text>
      <Text style={[theme.type.display, { marginTop: 6 }]}>Emergency</Text>
      <Text style={[theme.type.small, { marginTop: 4, marginBottom: 14 }]}>
        Call first. PulseLine has no live bed, ICU or ambulance feed.
      </Text>

      {guidance.numbers.map((item) => (
        <Card key={item.number} style={{ backgroundColor: theme.color.alertSoft, borderColor: "#EBC5CB", marginBottom: 10 }}>
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <View style={{ flex: 1 }}>
              <Text style={{ fontSize: 10.5, letterSpacing: 1, color: theme.color.alert, fontWeight: "600" }}>
                {item.label.toUpperCase()}
              </Text>
              <Text style={theme.type.small}>{item.note}</Text>
            </View>
            <Text style={{ fontSize: 26, fontWeight: "700", color: theme.color.alert, marginRight: 10 }}>
              {item.number}
            </Text>
            <Button label="Call" onPress={() => Linking.openURL(`tel:${item.number}`)} variant="danger" />
          </View>
        </Card>
      ))}

      <Card style={{ marginTop: 6 }}>
        <SectionTitle>What to do</SectionTitle>
        {guidance.steps.map((step, index) => (
          <Text key={step} style={{ fontSize: 13, lineHeight: 20, color: theme.color.ink, marginBottom: 6 }}>
            {index + 1}. {step}
          </Text>
        ))}
      </Card>

      <View style={{ marginTop: 18 }}>
        <SectionTitle>Facilities on record nearby</SectionTitle>
        {error && <Text style={{ color: theme.color.alert, fontSize: 12 }}>{error}</Text>}
        {facilities.map((facility) => (
          <Card key={facility.id} style={{ marginBottom: 10 }}>
            <Text style={{ fontSize: 13.5, fontWeight: "600" }}>{facility.name}</Text>
            <Text style={[theme.type.small, { marginTop: 2 }]}>
              {facility.locality || "Bhopal"}
              {facility.distance_km !== null ? ` · ≈ ${facility.distance_km} km` : ""}
            </Text>
            <View style={{ flexDirection: "row", marginTop: 8, alignItems: "center" }}>
              <Badge label="Emergency entry unverified" tone="gold" />
              <Text
                onPress={() => Linking.openURL(facility.directions_url)}
                style={{ fontSize: 11.5, color: theme.color.accent, marginLeft: 10 }}
              >
                Directions ↗
              </Text>
              {facility.phone ? (
                <Text
                  onPress={() => Linking.openURL(`tel:${facility.phone}`)}
                  style={{ fontSize: 11.5, color: theme.color.accent, marginLeft: 12 }}
                >
                  Call
                </Text>
              ) : null}
            </View>
          </Card>
        ))}
      </View>

      {guidance.limits.map((limit) => (
        <Text key={limit} style={[theme.type.micro, { marginTop: 8 }]}>{limit}</Text>
      ))}
    </ScrollView>
  );
}
