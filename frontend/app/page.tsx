"use client";

import { useRef, useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { ChatView } from "@/components/ChatView";
import { EmptyState } from "@/components/EmptyState";
import { DocumentsView } from "@/components/DocumentsView";
import { MOCK_CONVERSATIONS, MOCK_DOCUMENTS } from "@/lib/mockData";

type View = "chat" | "empty" | "docs";

export default function Home() {
  const [view, setView] = useState<View>("chat");
  const [activeConvId, setActiveConvId] = useState<string>(MOCK_CONVERSATIONS[0].id);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const activeConversation = MOCK_CONVERSATIONS.find((c) => c.id === activeConvId) ?? MOCK_CONVERSATIONS[0];

  function handleNewChat() {
    setView("empty");
  }

  function handleSelectConversation(id: string) {
    setActiveConvId(id);
    setView("chat");
  }

  function handleSelectDocuments() {
    setView("docs");
  }

  function handleUploadClick() {
    fileInputRef.current?.click();
  }

  // Phase 2 is the static shell - real submission wires up in Phase 4
  // (useChatStream) and real upload wires up in Phase 3 (lib/api.ts).
  function handleChatSubmit(query: string) {
    console.log("[Phase 4 TODO] send:", query);
  }

  return (
    <div className="app">
      <Sidebar
        activeView={view}
        activeConvId={activeConvId}
        documentCount={MOCK_DOCUMENTS.length}
        onNewChat={handleNewChat}
        onSelectConversation={handleSelectConversation}
        onSelectDocuments={handleSelectDocuments}
      />
      <main className="main">
        {view === "chat" && (
          <ChatView
            conversation={activeConversation}
            onUploadClick={handleSelectDocuments}
            onSubmit={handleChatSubmit}
          />
        )}
        {view === "empty" && <EmptyState onSubmit={handleChatSubmit} />}
        {view === "docs" && <DocumentsView onUploadClick={handleUploadClick} />}
      </main>
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf"
        className="visually-hidden"
        onChange={() => console.log("[Phase 3 TODO] upload wiring")}
      />
    </div>
  );
}
