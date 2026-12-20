"use client";

import { useEffect, useState } from "react";
import type { ChatLanguage, ChatReply } from "@/lib/chat";
import LiveVoiceMode, { liveVoiceSupported } from "./LiveVoiceMode";
import VoiceMode from "./VoiceMode";

type Props = {
  open: boolean;
  onClose: () => void;
  language: ChatLanguage | "auto";
  conversationId: string | null;
  onConversationId: (id: string) => void;
  onExchange: (userText: string, reply: ChatReply) => void;
  voiceConfigured: boolean | null;
};

/**
 * Prefer real-time browser captions where the browser exposes SpeechRecognition.
 * Chrome/Android and recent Safari get immediate partial transcripts; other browsers
 * fall back to the server-side Sarvam hands-free turn loop.
 */
export default function VoiceExperience(props: Props) {
  const [supported, setSupported] = useState<boolean | null>(null);
  const [forceServer, setForceServer] = useState(false);

  useEffect(() => {
    setSupported(liveVoiceSupported());
  }, []);

  if (supported === null) return null;

  if (supported && !forceServer) {
    return (
      <LiveVoiceMode
        open={props.open}
        onClose={props.onClose}
        language={props.language}
        conversationId={props.conversationId}
        onConversationId={props.onConversationId}
        onExchange={props.onExchange}
        voiceConfigured={props.voiceConfigured}
        onUseServer={() => setForceServer(true)}
      />
    );
  }

  return (
    <VoiceMode
      open={props.open}
      onClose={props.onClose}
      language={props.language}
      conversationId={props.conversationId}
      onConversationId={props.onConversationId}
      onExchange={props.onExchange}
      voiceConfigured={props.voiceConfigured}
    />
  );
}
