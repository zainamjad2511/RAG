"use client";

import { useState, useRef, useEffect } from "react";
import { MainHeader } from "./MainHeader";
import { Composer } from "./Composer";
import { MessageBubble } from "./MessageBubble";
import { AssistantMessage } from "./AssistantMessage";
import { StatusLine } from "./StatusLine";
import type { Citation } from "./CitationChip";
import type { DisplayMessage } from "@/lib/types";
import type { StreamMessage } from "@/hooks/useChatStream";

interface ChatViewProps {
  title: string;
  messages: DisplayMessage[];
  isLoading: boolean;
  loadError: string | null;
  onUploadClick: () => void;
  onSubmit: (query: string) => void;
  isStreaming?: boolean;
  streamMessage?: StreamMessage | null;
  streamError?: string | null;
  onStop?: () => void;
  onOpenCitation?: (c: Citation) => void;
  activeCitationKey?: string | null;
}

export function ChatView({ title, messages, isLoading, loadError, onUploadClick, onSubmit, isStreaming, streamMessage, streamError, onStop, onOpenCitation, activeCitationKey }: ChatViewProps) {
  const [value, setValue] = useState("");
  const threadRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom when messages or stream changes
  useEffect(() => {
    if (threadRef.current) {
      threadRef.current.scrollTop = threadRef.current.scrollHeight;
    }
  }, [messages, streamMessage]);

  return (
    <>
      <MainHeader
        title={title}
        subtitle={`${messages.length} message${messages.length === 1 ? "" : "s"}`}
        onUploadClick={onUploadClick}
      />
      <div className="thread-wrap">
        <div className="thread" ref={threadRef}>
          {isLoading && <StatusLine label="Loading conversation..." />}
          {loadError && <div className="banner-error">{loadError}</div>}
          {!isLoading &&
            !loadError &&
            messages.map((m, i) =>
              m.role === "user" ? (
                <MessageBubble key={i} content={m.content} />
              ) : (
                <AssistantMessage
                  key={i}
                  answer={m.content}
                  citations={m.citations}
                  onOpenCitation={onOpenCitation}
                  activeCitationKey={activeCitationKey}
                />
              )
            )}
          {streamMessage && (
             <AssistantMessage
               status={streamMessage.status}
               answer={streamMessage.answer}
               citations={streamMessage.citations}
               streaming={streamMessage.streaming}
               onOpenCitation={onOpenCitation}
               activeCitationKey={activeCitationKey}
             />
          )}
          {streamError && <div className="banner-error">{streamError}</div>}
        </div>
      </div>
      <Composer
        value={value}
        onChange={setValue}
        onSubmit={() => {
          onSubmit(value);
          setValue("");
        }}
        isSending={isStreaming ?? false}
        onStop={onStop}
        hint="Aura uses RAG to answer from your documents. Verify details using the citations provided."
      />
    </>
  );
}
