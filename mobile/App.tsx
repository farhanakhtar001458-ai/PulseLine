import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, SafeAreaView, StatusBar, View } from "react-native";
import { api, loadTokens, saveTokens, type User } from "./src/api";
import { theme } from "./src/theme";
import LoginScreen from "./src/screens/LoginScreen";
import HomeScreen from "./src/screens/HomeScreen";
import EstimatorScreen from "./src/screens/EstimatorScreen";
import AssistantScreen from "./src/screens/AssistantScreen";
import PlannerScreen from "./src/screens/PlannerScreen";
import EmergencyScreen from "./src/screens/EmergencyScreen";

export type Route = "home" | "estimator" | "assistant" | "planner" | "emergency";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [booting, setBooting] = useState(true);
  const [route, setRoute] = useState<Route>("home");

  useEffect(() => {
    (async () => {
      const tokens = await loadTokens();
      if (tokens) {
        try {
          setUser(await api.me());
        } catch {
          await saveTokens(null);
        }
      }
      setBooting(false);
    })();
  }, []);

  const signOut = useCallback(async () => {
    await saveTokens(null);
    setUser(null);
    setRoute("home");
  }, []);

  if (booting) {
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: theme.color.canvas, justifyContent: "center" }}>
        <StatusBar barStyle="dark-content" />
        <ActivityIndicator color={theme.color.accent} />
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: theme.color.canvas }}>
      <StatusBar barStyle="dark-content" />
      {!user ? (
        <LoginScreen onAuthenticated={setUser} />
      ) : (
        <View style={{ flex: 1 }}>
          {route === "home" && (
            <HomeScreen user={user} navigate={setRoute} onSignOut={signOut} />
          )}
          {route === "estimator" && <EstimatorScreen onBack={() => setRoute("home")} />}
          {route === "assistant" && <AssistantScreen onBack={() => setRoute("home")} />}
          {route === "planner" && <PlannerScreen onBack={() => setRoute("home")} />}
          {route === "emergency" && <EmergencyScreen onBack={() => setRoute("home")} />}
        </View>
      )}
    </SafeAreaView>
  );
}
