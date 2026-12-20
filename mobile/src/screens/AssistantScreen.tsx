import React, { useRef, useState } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";
import { Audio } from "expo-av";
import { API_BASE, api, loadTokens, type ChatReply } from "../api";
import { Badge, Button, Card } from "../components";
import { theme } from "../theme";

type Message = { id: string; role: "user" | "assistant"; answer: string; reply?: ChatReply };

export default function AssistantScreen({ onBack }: { onBack: () => void }) {
  const [messages, setMessages] = useState<Message[]>([
    {
      id: "welcome",
      role: "assistant",
      answer:
        "Namaste. Ask about departments, tests or verified Bhopal prices. I cannot diagnose or prescribe. For chest pain, breathlessness or bleeding, call 108 or 112 now.",
    },
  ]);
  const [input, setInput] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState<Audio.Recording | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const scrollRef = useRef<ScrollView | null>(null);
  const autoStopRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const finishingRef = useRef(false);

  async function send(text?: string) {
    const content = (text ?? input).trim();
    if (!content || busy) return;
    if (!text) setInput("");
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", answer: content }]);
    setBusy(true);
    setNotice(null);
    try {
      const reply = await api.chat(content, undefined, conversationId);
      setConversationId(reply.conversation_id);
      setMessages((prev) => [...prev, { id: reply.message_id, role: "assistant", answer: reply.answer, reply }]);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Assistant unavailable");
    } finally {
      setBusy(false);
      setTimeout(() => scrollRef.current?.scrollToEnd({ animated: true }), 60);
    }
  }

  async function finishRecording(active: Audio.Recording) {
    if (finishingRef.current) return;
    finishingRef.current = true;
    if (autoStopRef.current) {
      clearTimeout(autoStopRef.current);
      autoStopRef.current = null;
    }
    setBusy(true);
    try {
      await active.stopAndUnloadAsync();
    } catch {
      // Already stopped by the 30-second timer.
    }
    setRecording(null);
    const uri = active.getURI();
    if (!uri) {
      finishingRef.current = false;
      setBusy(false);
      return;
    }
    try {
      const tokens = await loadTokens();
      const form = new FormData();
      form.append("file", { uri, name: "voice.m4a", type: "audio/m4a" } as unknown as Blob);
      const response = await fetch(`${API_BASE}/api/v1/voice/transcribe`, {
        method: "POST",
        headers: tokens ? { Authorization: `Bearer ${tokens.access_token}` } : undefined,
        body: form,
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        const detail = typeof data?.error?.message === "string" ? data.error.message : null;
        setNotice(
          response.status === 503
            ? "Sarvam voice is not configured on this server (SARVAM_API_KEY is missing). Please type your question."
            : detail || `Voice server error (${response.status}). Please type your question.`
        );
        return;
      }
      if (data?.transcript) await send(data.transcript);
      else setNotice("Nothing was recognised. Try again or type.");
    } catch {
      setNotice("Voice upload failed. Check your connection and type your question.");
    } finally {
      finishingRef.current = false;
      setBusy(false);
    }
  }

  async function toggleRecording() {
    if (recording) {
      await finishRecording(recording);
      return;
    }

    try {
      const permission = await Audio.requestPermissionsAsync();
      if (!permission.granted) {
        setNotice("Microphone permission is needed for voice input.");
        return;
      }
      await Audio.setAudioModeAsync({ allowsRecordingIOS: true, playsInSilentModeIOS: true });
      const { recording: active } = await Audio.Recording.createAsync(Audio.RecordingOptionsPresets.HIGH_QUALITY);
      setRecording(active);
      setNotice("Recording… tap Voice again to send (max 30 seconds).");
      // Sarvam's synchronous STT endpoint accepts at most 30 seconds per clip.
      autoStopRef.current = setTimeout(() => {
        setNotice("30-second limit reached — sending the clip.");
        void finishRecording(active);
      }, 30_000);
    } catch {
      setNotice("Could not start recording on this device.");
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <View style={{ paddingHorizontal: 20, paddingTop: 12 }}>
        <Text onPress={onBack} style={{ fontSize: 12, color: theme.color.muted }}>← Back</Text>
        <Text style={[theme.type.display, { marginTop: 6 }]}>Assistant</Text>
        <Text style={[theme.type.micro, { marginTop: 2, marginBottom: 10 }]}>
          HINDI · ENGLISH · HINGLISH · SOURCES ATTACHED
        </Text>
      </View>

      <ScrollView ref={scrollRef} contentContainerStyle={{ paddingHorizontal: 20, paddingBottom: 12 }}>
        {messages.map((message) => (
          <View
            key={message.id}
            style={{
              alignSelf: message.role === "user" ? "flex-end" : "flex-start",
              backgroundColor: message.role === "user" ? theme.color.ink : theme.color.surface,
              borderColor: theme.color.line,
              borderWidth: message.role === "user" ? 0 : 1,
              borderRadius: theme.radius.md,
              padding: 12,
              marginBottom: 10,
              maxWidth: "88%",
            }}
          >
            <Text style={{ fontSize: 13.5, lineHeight: 20, color: message.role === "user" ? "#FFFFFF" : theme.color.ink }}>
              {message.answer}
            </Text>
            {message.reply?.safety_flags?.length ? (
              <View style={{ flexDirection: "row", flexWrap: "wrap", marginTop: 8 }}>
                {message.reply.safety_flags.map((flag) => (
                  <View key={flag} style={{ marginRight: 6, marginBottom: 4 }}>
                    <Badge
                      label={flag.replaceAll("_", " ")}
                      tone={flag === "emergency_escalation" ? "alert" : "neutral"}
                    />
                  </View>
                ))}
              </View>
            ) : null}
            {message.reply?.sources?.length ? (
              <View style={{ marginTop: 8, borderTopWidth: 1, borderTopColor: theme.color.line, paddingTop: 6 }}>
                {message.reply.sources.slice(0, 4).map((source, index) => (
                  <Text key={index} style={{ fontSize: 10.5, color: theme.color.muted }} numberOfLines={1}>
                    · {source.title}
                  </Text>
                ))}
              </View>
            ) : null}
          </View>
        ))}
        {busy && <ActivityIndicator color={theme.color.accent} style={{ alignSelf: "flex-start" }} />}
      </ScrollView>

      <View style={{ padding: 16, borderTopWidth: 1, borderTopColor: theme.color.line, backgroundColor: theme.color.surface }}>
        {notice && <Text style={{ fontSize: 11, color: theme.color.gold, marginBottom: 8 }}>{notice}</Text>}
        <View style={{ flexDirection: "row", alignItems: "flex-end" }}>
          <TextInput
            value={input}
            onChangeText={setInput}
            placeholder="Ask in Hindi, English or Hinglish…"
            multiline
            style={{
              flex: 1,
              borderWidth: 1,
              borderColor: theme.color.line,
              borderRadius: theme.radius.sm,
              paddingHorizontal: 12,
              paddingVertical: 10,
              fontSize: 14,
              maxHeight: 96,
              color: theme.color.ink,
            }}
          />
          <View style={{ marginLeft: 8, width: 78 }}>
            <Button label={busy ? "…" : "Send"} onPress={() => send()} disabled={busy || !input.trim()} />
          </View>
        </View>
        <View style={{ flexDirection: "row", marginTop: 8, alignItems: "center" }}>
          <Button
            label={recording ? "Stop & send" : "Voice"}
            onPress={toggleRecording}
            variant="secondary"
            disabled={busy}
          />
          <Text style={{ fontSize: 10.5, color: theme.color.muted, marginLeft: 10, flex: 1 }}>
            {recording ? "Recording — tap to transcribe" : "Audio goes to your server, not to a third-party SDK key."}
          </Text>
        </View>
      </View>
    </KeyboardAvoidingView>
  );
}
