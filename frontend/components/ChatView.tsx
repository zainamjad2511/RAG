"use client";

import { useState } from "react";
import { MainHeader } from "./MainHeader";
import { Composer } from "./Composer";
import { MessageBubble } from "./MessageBubble";
import { AssistantMessage } from "./AssistantMessage";
import { StatusLine } from "./StatusLine";
import type { MessageOut } from "@/lib/types";

interface ChatViewProps {
  title: string;
  messages: MessageOut[];
  isLoading: boolean;
  loadError: string | null;
  onUploadClick: () => void;
  onSubmit: (query: string) => void;
}

export function ChatView({ title, messages, isLoading, loadError, onUploadClick, onSubmit }: ChatViewProps) {
  const [value, setValue] = useState("");

  return (
    <>
      <MainHeader
        title={title}
        subtitle={`${messages.length} message${messages.length === 1 ? "" : "s"}`}
        onUploadClick={onUploadClick}
      />
      <div className="thread-wrap">
        <div className="thread">
          {isLoading && <StatusLine label="Loading conversation..." />}
          {loadError && <div className="banner-error">{loadError}</div>}
          {!isLoading &&
            !loadError &&
            messages.map((m, i) =>
              m.role === "user" ? (
                <MessageBubble key={i} content={m.content} />
              ) : (
                // No persisted citations for history - see AssistantMessage's
                // citations prop doc. Rendered as plain answer text, no
                // fallback-note guessing, no citation chips.
                <AssistantMessage key={i} answer={m.content} />
              )
            )}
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
