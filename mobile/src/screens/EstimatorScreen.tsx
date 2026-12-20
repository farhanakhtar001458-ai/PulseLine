import React, { useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Linking, Pressable, ScrollView, Text, View } from "react-native";
import { api, type Catalog, type Estimate, type Service } from "../api";
import { Badge, Card, Chip, SectionTitle } from "../components";
import { money, theme } from "../theme";

export default function EstimatorScreen({ onBack }: { onBack: () => void }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [category, setCategory] = useState<string | null>(null);
  const [service, setService] = useState<Service | null>(null);
  const [result, setResult] = useState<Estimate | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .catalog()
      .then((data) => {
        setCatalog(data);
        setCategory(data.categories[0] ?? null);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load the catalogue"));
  }, []);

  const services = useMemo(
    () => (catalog && category ? catalog.services.filter((item) => item.category === category) : []),
    [catalog, category]
  );

  async function estimate(target: Service) {
    setService(target);
    setBusy(true);
    setError(null);
    try {
      const data = await api.estimate({ service_key: target.key, city: "Bhopal" });
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Estimate failed");
      setResult(null);
    } finally {
      setBusy(false);
    }
  }

  const insufficient = result && result.status !== "ok";
  const providers = result?.available_provider_prices ?? result?.providers ?? [];

  return (
    <ScrollView contentContainerStyle={{ padding: 20, paddingBottom: 40 }}>
      <Text onPress={onBack} style={{ fontSize: 12, color: theme.color.muted }}>← Back</Text>
      <Text style={[theme.type.display, { marginTop: 8 }]}>What will it cost?</Text>
      <Text style={[theme.type.small, { marginTop: 4, marginBottom: 16 }]}>
        Ranges come from published prices we could attribute to a source. Sparse data returns “insufficient”
        rather than a guess.
      </Text>

      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: 10 }}>
        {(catalog?.categories ?? []).map((name) => (
          <Chip key={name} label={name} active={category === name} onPress={() => setCategory(name)} />
        ))}
      </ScrollView>

      <Card style={{ padding: 0 }}>
        {services.slice(0, 12).map((item, index) => (
          <Pressable
            key={item.key}
            onPress={() => estimate(item)}
            style={{
              padding: 14,
              borderTopWidth: index === 0 ? 0 : 1,
              borderTopColor: theme.color.line,
              backgroundColor: service?.key === item.key ? theme.color.accentSoft : theme.color.surface,
            }}
          >
            <Text style={{ fontSize: 13.5, fontWeight: "500" }}>{item.name}</Text>
            <Text style={{ fontSize: 11, color: theme.color.muted, marginTop: 2 }}>
              {item.body_part} · {item.protocol}
              {item.contrast ? " · contrast" : ""}
            </Text>
          </Pressable>
        ))}
        {services.length === 0 && (
          <Text style={[theme.type.small, { padding: 14 }]}>No services in this category yet.</Text>
        )}
      </Card>

      {busy && <ActivityIndicator style={{ marginTop: 20 }} color={theme.color.accent} />}
      {error && <Text style={{ color: theme.color.alert, fontSize: 12, marginTop: 12 }}>{error}</Text>}

      {result && service && !busy && (
        <View style={{ marginTop: 18 }}>
          {insufficient || !result.estimate ? (
            <Card style={{ backgroundColor: theme.color.goldSoft, borderColor: "#E3D3A8" }}>
              <Text style={{ fontSize: 14, fontWeight: "600", color: "#6b5312" }}>Insufficient verified data</Text>
              <Text style={{ fontSize: 12, color: "#6b5312", marginTop: 4, lineHeight: 18 }}>
                {result.message || result.insufficient_data_reason || "No attributable price was found for this service."}
              </Text>
            </Card>
          ) : (
            <Card>
              <Text style={theme.type.micro}>{service.name.toUpperCase()}</Text>
              <Text style={{ fontSize: 28, fontWeight: "700", marginTop: 4 }}>
                {money(result.estimate.minimum)} – {money(result.estimate.maximum)}
              </Text>
              <Text style={[theme.type.small, { marginTop: 2 }]}>
                Expected {money(result.estimate.expected)} · confidence {result.confidence || result.confidence_level}
              </Text>
              {(result.confidence_basis ?? []).slice(0, 3).map((basis) => (
                <Text key={basis} style={[theme.type.small, { marginTop: 4 }]}>· {basis}</Text>
              ))}
              {(result.comparability_warnings ?? []).map((warning) => (
                <Text key={warning} style={{ fontSize: 11, color: theme.color.gold, marginTop: 6 }}>{warning}</Text>
              ))}
            </Card>
          )}

          {providers.length > 0 && (
            <View style={{ marginTop: 18 }}>
              <SectionTitle>Provider prices used</SectionTitle>
              <Card style={{ padding: 0 }}>
                {providers.map((row, index) => (
                  <View
                    key={`${row.provider_name}-${index}`}
                    style={{
                      padding: 14,
                      borderTopWidth: index === 0 ? 0 : 1,
                      borderTopColor: theme.color.line,
                    }}
                  >
                    <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                      <Text style={{ fontSize: 13, fontWeight: "500", flex: 1 }} numberOfLines={1}>
                        {row.provider_name}
                      </Text>
                      <Text style={{ fontSize: 13, fontWeight: "600" }}>{money(row.price)}</Text>
                    </View>
                    <View style={{ flexDirection: "row", alignItems: "center", marginTop: 4 }}>
                      <Badge
                        label={row.source_type.replaceAll("_", " ")}
                        tone={row.source_type === "official_website" ? "accent" : "gold"}
                      />
                      <Text
                        onPress={() => Linking.openURL(row.source_url)}
                        style={{ fontSize: 10.5, color: theme.color.accent, marginLeft: 8 }}
                        numberOfLines={1}
                      >
                        source ↗
                      </Text>
                    </View>
                  </View>
                ))}
              </Card>
            </View>
          )}

          <Text style={[theme.type.micro, { marginTop: 14 }]}>
            {result.disclaimer || "Published prices can change. Confirm at the provider before booking."}
          </Text>
        </View>
      )}
    </ScrollView>
  );
}
