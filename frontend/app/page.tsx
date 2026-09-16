"use client";

import { useRef, useState, useEffect } from "react";
import { Sidebar } from "@/components/Sidebar";
import { ChatView } from "@/components/ChatView";
import { EmptyState } from "@/components/EmptyState";
import { DocumentsView } from "@/components/DocumentsView";
import { RequestsView } from "@/components/RequestsView";
import { useSessions } from "@/hooks/useSessions";
import { useDocuments } from "@/hooks/useDocuments";
import { useChatStream } from "@/hooks/useChatStream";
import { getSessionMessages } from "@/lib/api";
import type { DisplayMessage } from "@/lib/types";

type View = "chat" | "empty" | "docs" | "requests";

export default function Home() {
  const [view, setView] = useState<View>("empty");
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [activeMessages, setActiveMessages] = useState<DisplayMessage[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [messagesError, setMessagesError] = useState<string | null>(null);

  const { sessions, refresh: refreshSessions, remove: removeSession } = useSessions();
  const { documents, listError, uploadError, upload, remove: removeDocument } = useDocuments();
  const { isStreaming, streamError, streamingMessage, ask, stop, reset: resetStream } = useChatStream();

  const fileInputRef = useRef<HTMLInputElement>(null);

  // Restore last session on mount - reading localStorage and fetching its
  // history is the textbook effect use case (synchronizing with an
  // external system), same as useSessions/useDocuments's fetch-on-mount.
  useEffect(() => {
    const saved = localStorage.getItem("aura_last_session");
    if (saved) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setActiveSessionId(saved);
      setView("chat");
      setMessagesLoading(true);
      getSessionMessages(saved)
        .then(msgs => setActiveMessages(msgs))
        .catch(e => setMessagesError(e instanceof Error ? e.message : "Failed to load"))
        .finally(() => setMessagesLoading(false));
    }
  }, []);

  // Sync session to localStorage
  useEffect(() => {
    if (activeSessionId) {
      localStorage.setItem("aura_last_session", activeSessionId);
    } else {
      localStorage.removeItem("aura_last_session");
    }
  }, [activeSessionId]);

  const activeSession = sessions.find((s) => s.session_id === activeSessionId);

  function handleNewChat() {
    if (isStreaming) stop();
    resetStream();
    setActiveSessionId(null);
    setView("empty");
  }

  async function handleSelectSession(id: string) {
    if (isStreaming) stop(); // Interrupt any active stream before switching
    resetStream(); // otherwise a just-finished (or aborted) turn from the previous session bleeds into this one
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

  function handleDeleteSession(id: string) {
    removeSession(id);
    if (activeSessionId === id) {
      handleNewChat();
    }
  }

  function handleSelectDocuments() {
    setView("docs");
  }

  function handleSelectRequests() {
    setView("requests");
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

  function handleDeleteDocument(id: string) {
    removeDocument(id);
  }

  function handleChatSubmit(query: string) {
    if (view === "empty") {
      setView("chat");
      setActiveMessages([]);
    }
    
    // Instantly append user's query to active messages so it renders
    setActiveMessages(prev => [...prev, { role: "user", content: query }]);

    ask(query, activeSessionId || undefined, (newSessionId, citations) => {
      refreshSessions();
      if (!activeSessionId) {
        setActiveSessionId(newSessionId);
      }

      // On completely done, we fetch the latest message history to lock it in
      // or we could just append the assistant's message. Fetching is safer
      // for exact parity with the backend representation.
      getSessionMessages(newSessionId)
        .then(msgs => {
          // GET /sessions/{id} never persists citations (role/content
          // only) - re-fetching for parity would otherwise silently wipe
          // out the citations this same turn just streamed in seconds
          // ago. Re-attach them to the last (just-finished) message here,
          // since this is the one place that still has them in memory.
          const withCitations: DisplayMessage[] = msgs.map((m, i) =>
            i === msgs.length - 1 && m.role === "assistant" ? { ...m, citations } : m
          );
          setActiveMessages(withCitations);
          // The just-finished turn is now the persisted copy above - clear
          // the streaming one so it doesn't render a second time underneath it.
          resetStream();
        })
        .catch(console.error);
    });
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
        onDeleteSession={handleDeleteSession}
        onSelectDocuments={handleSelectDocuments}
        onSelectRequests={handleSelectRequests}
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
            isStreaming={isStreaming}
            streamMessage={streamingMessage}
            streamError={streamError}
            onStop={stop}
          />
        )}
        {view === "empty" && <EmptyState onSubmit={handleChatSubmit} />}
        {view === "docs" && (
          <DocumentsView
            documents={documents}
            listError={listError}
            uploadError={uploadError}
            onUploadClick={handleUploadClick}
            onDeleteDocument={handleDeleteDocument}
          />
        )}
        {view === "requests" && <RequestsView />}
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
