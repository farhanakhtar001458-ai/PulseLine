import React, { useState } from "react";
import { ScrollView, Text, TextInput, View } from "react-native";
import { api, saveTokens, type User } from "../api";
import { Button, Card } from "../components";
import { theme } from "../theme";

export default function LoginScreen({ onAuthenticated }: { onAuthenticated: (user: User) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [language, setLanguage] = useState<"en" | "hi">("en");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      const result =
        mode === "login"
          ? await api.login(email.trim().toLowerCase(), password)
          : await api.register({
              email: email.trim().toLowerCase(),
              password,
              full_name: fullName.trim(),
              preferred_language: language,
            });
      await saveTokens(result.tokens);
      onAuthenticated(result.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in");
    } finally {
      setBusy(false);
    }
  }

  return (
    <ScrollView contentContainerStyle={{ padding: 24, paddingTop: 64 }} keyboardShouldPersistTaps="handled">
      <Text style={{ fontSize: 11, letterSpacing: 1.4, color: theme.color.accent, fontWeight: "600" }}>
        PULSELINE · BHOPAL
      </Text>
      <Text style={[theme.type.display, { marginTop: 10 }]}>Care that tells you what it costs.</Text>
      <Text style={[theme.type.small, { marginTop: 6, marginBottom: 22 }]}>
        Verified prices, navigation and care planning — never a guess dressed up as a hospital rate.
      </Text>

      <Card>
        <View style={{ flexDirection: "row", marginBottom: 14 }}>
          {(["login", "register"] as const).map((value) => (
            <Text
              key={value}
              onPress={() => setMode(value)}
              style={{
                marginRight: 18,
                fontSize: 13,
                fontWeight: "600",
                color: mode === value ? theme.color.ink : theme.color.muted,
              }}
            >
              {value === "login" ? "Sign in" : "Create account"}
            </Text>
          ))}
        </View>

        {mode === "register" && (
          <View style={{ marginBottom: 10 }}>
            <Text style={theme.type.micro}>FULL NAME</Text>
            <TextInput
              value={fullName}
              onChangeText={setFullName}
              placeholder="Your name"
              style={inputStyle}
              autoCapitalize="words"
            />
          </View>
        )}

        <Text style={theme.type.micro}>EMAIL</Text>
        <TextInput
          value={email}
          onChangeText={setEmail}
          placeholder="you@example.com"
          keyboardType="email-address"
          autoCapitalize="none"
          style={inputStyle}
        />
        <Text style={[theme.type.micro, { marginTop: 10 }]}>PASSWORD</Text>
        <TextInput
          value={password}
          onChangeText={setPassword}
          placeholder="At least 10 characters"
          secureTextEntry
          style={inputStyle}
        />

        {error && <Text style={{ color: theme.color.alert, fontSize: 12, marginTop: 10 }}>{error}</Text>}

        <View style={{ marginTop: 16 }}>
          <Button
            label={busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
            onPress={submit}
            disabled={busy || !email.includes("@") || password.length < 8 || (mode === "register" && !fullName)}
          />
        </View>

        {mode === "login" && (
          <Text
            style={[theme.type.small, { marginTop: 12 }]}
            onPress={() => {
              setEmail("patient@pulseline.in");
              setPassword("Patient@12345");
            }}
          >
            Use the demo patient account →
          </Text>
        )}
      </Card>

      <Text style={[theme.type.micro, { marginTop: 20, textAlign: "center" }]}>
        Nothing here is a diagnosis. Emergencies: call 108 or 112.
      </Text>
    </ScrollView>
  );
}

const inputStyle = {
  borderWidth: 1,
  borderColor: theme.color.line,
  borderRadius: theme.radius.sm,
  paddingHorizontal: 12,
  paddingVertical: 10,
  fontSize: 14,
  color: theme.color.ink,
  backgroundColor: theme.color.surface,
  marginTop: 4,
};
