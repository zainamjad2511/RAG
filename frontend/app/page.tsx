"use client";

import { useRef, useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { ChatView } from "@/components/ChatView";
import { EmptyState } from "@/components/EmptyState";
import { DocumentsView } from "@/components/DocumentsView";
import { useSessions } from "@/hooks/useSessions";
import { useDocuments } from "@/hooks/useDocuments";
import { getSessionMessages } from "@/lib/api";
import type { MessageOut } from "@/lib/types";

type View = "chat" | "empty" | "docs";

export default function Home() {
  const [view, setView] = useState<View>("empty");
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [activeMessages, setActiveMessages] = useState<MessageOut[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [messagesError, setMessagesError] = useState<string | null>(null);

  const { sessions } = useSessions();
  const { documents, listError, uploadError, upload } = useDocuments();

  const fileInputRef = useRef<HTMLInputElement>(null);

  const activeSession = sessions.find((s) => s.session_id === activeSessionId);

  function handleNewChat() {
    setActiveSessionId(null);
    setView("empty");
  }

  async function handleSelectSession(id: string) {
    setActiveSessionId(id);
    setView("chat");
    setMessagesLoading(true);
    setMessagesError(null);
    try {
      setActiveMessages(await getSessionMessages(id));
    } catch (e) {
      setMessagesError(e instanceof Error ? e.message : "Failed to load conversation");
    } finally {
      setMessagesLoading(false);
    }
  }

  function handleSelectDocuments() {
    setView("docs");
  }

  function handleUploadClick() {
    fileInputRef.current?.click();
  }

  async function handleFileSelected(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // allow re-selecting the same file later
    if (!file) return;
    setView("docs");
    await upload(file);
  }

  // Real submission wires up in Phase 4 (useChatStream) - this phase is
  // read-only data (sessions + documents), no /chat calls yet.
  function handleChatSubmit(query: string) {
    console.log("[Phase 4 TODO] send:", query);
  }

  return (
    <div className="app">
      <Sidebar
        activeView={view}
        activeSessionId={activeSessionId}
        sessions={sessions}
        documentCount={documents.length}
        onNewChat={handleNewChat}
        onSelectSession={handleSelectSession}
        onSelectDocuments={handleSelectDocuments}
      />
      <main className="main">
        {view === "chat" && (
          <ChatView
            title={activeSession?.title ?? "Conversation"}
            messages={activeMessages}
            isLoading={messagesLoading}
            loadError={messagesError}
            onUploadClick={handleSelectDocuments}
            onSubmit={handleChatSubmit}
          />
        )}
        {view === "empty" && <EmptyState onSubmit={handleChatSubmit} />}
        {view === "docs" && (
          <DocumentsView
            documents={documents}
            listError={listError}
            uploadError={uploadError}
            onUploadClick={handleUploadClick}
          />
        )}
      </main>
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf"
        className="visually-hidden"
        onChange={handleFileSelected}
      />
    </div>
  );
}
