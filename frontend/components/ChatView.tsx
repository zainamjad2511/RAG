"use client";

import { useState } from "react";
import { MainHeader } from "./MainHeader";
import { Composer } from "./Composer";
import { MessageBubble } from "./MessageBubble";
import { AssistantMessage } from "./AssistantMessage";
import type { MockConversation } from "@/lib/mockData";

interface ChatViewProps {
  conversation: MockConversation;
  onUploadClick: () => void;
  onSubmit: (query: string) => void;
}

export function ChatView({ conversation, onUploadClick, onSubmit }: ChatViewProps) {
  const [value, setValue] = useState("");

  return (
    <>
      <MainHeader title={conversation.title} subtitle="2 messages" onUploadClick={onUploadClick} />
      <div className="thread-wrap">
        <div className="thread">
          <MessageBubble content={conversation.question} />
          <AssistantMessage answer={conversation.answer} citations={conversation.citations} />
        </div>
      </div>
      <Composer
        value={value}
        onChange={setValue}
        onSubmit={() => {
          onSubmit(value);
          setValue("");
        }}
        isSending={false}
        hint="Aura uses RAG to answer from your documents. Verify details using the citations provided."
      />
    </>
  );
}
