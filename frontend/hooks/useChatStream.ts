import { useState, useRef, useCallback } from "react";
import type { Citation } from "../lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

// Shown in rotation before the backend's first real "status" event arrives -
// query_rewriter's own LLM call runs before anything is streamed back (see
// app/graph/build_graph.py), which can take a few seconds. Without this the
// bubble renders nothing at all for that whole stretch.
const PLACEHOLDER_PHRASES = [
  "Thinking...",
  "Reading your question...",
  "Still working on it...",
  "Almost there...",
];
const PLACEHOLDER_INTERVAL_MS = 2500;

export interface StreamMessage {
  status?: string;
  answer?: string;
  citations?: (Citation & { n: number })[];
  streaming?: boolean;
}

export function useChatStream() {
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [streamingMessage, setStreamingMessage] = useState<StreamMessage | null>(null);

  const abortControllerRef = useRef<AbortController | null>(null);
  const placeholderTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopPlaceholderRotation = () => {
    if (placeholderTimerRef.current !== null) {
      clearInterval(placeholderTimerRef.current);
      placeholderTimerRef.current = null;
    }
  };

  const ask = useCallback(async (
    query: string,
    sessionId?: string,
    onDone?: (newSessionId: string, citations: (Citation & { n: number })[]) => void
  ) => {
    setIsStreaming(true);
    setStreamError(null);
    setStreamingMessage({ streaming: true, status: PLACEHOLDER_PHRASES[0] });

    stopPlaceholderRotation();
    let placeholderIndex = 0;
    placeholderTimerRef.current = setInterval(() => {
      placeholderIndex = (placeholderIndex + 1) % PLACEHOLDER_PHRASES.length;
      setStreamingMessage(prev => ({ ...prev, status: PLACEHOLDER_PHRASES[placeholderIndex], streaming: true }));
    }, PLACEHOLDER_INTERVAL_MS);

    abortControllerRef.current = new AbortController();
    const { signal } = abortControllerRef.current;

    try {
      const res = await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, session_id: sessionId }),
        signal,
      });

      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail || `${res.status} ${res.statusText}`);
      }

      const reader = res.body?.getReader();
      if (!reader) throw new Error("No response body");
      
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        
        buffer += decoder.decode(value, { stream: true });
        
        let boundary = buffer.indexOf("\n\n");
        while (boundary !== -1) {
          const chunk = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          
          if (chunk.startsWith("event: ")) {
            const nlIndex = chunk.indexOf("\n");
            if (nlIndex !== -1) {
              const eventType = chunk.slice(7, nlIndex).trim();
              if (chunk.slice(nlIndex + 1).startsWith("data: ")) {
                const eventData = chunk.slice(nlIndex + 1 + 6).trim();
                
                if (eventType === "status") {
                stopPlaceholderRotation();
                const data = JSON.parse(eventData);
                setStreamingMessage(prev => ({ ...prev, status: data.label, streaming: true }));
              } else if (eventType === "delta") {
                stopPlaceholderRotation();
                const data = JSON.parse(eventData);
                setStreamingMessage(prev => ({
                  ...prev,
                  answer: (prev?.answer || "") + data.text,
                  streaming: true
                }));
              } else if (eventType === "done") {
                const data = JSON.parse(eventData);
                const citationsWithNum = data.citations.map((c: { doc_title?: string; source_filename?: string; page_no?: number, doc_id?: string }, i: number) => ({
                  n: i + 1,
                  doc: c.doc_title || c.source_filename,
                  page: c.page_no,
                  doc_id: c.doc_id,
                }));

                setStreamingMessage(prev => ({
                  ...prev,
                  answer: data.answer,
                  citations: citationsWithNum,
                  streaming: false
                }));
                // Passed alongside session_id rather than read back from
                // streamingMessage state in the caller - a callback fired
                // from inside this closure has no fresher view of state
                // than what setStreamingMessage just computed right above,
                // so handing it over directly avoids a stale-closure read.
                if (onDone) onDone(data.session_id, citationsWithNum);
              } else if (eventType === "error") {
                const data = JSON.parse(eventData);
                throw new Error(data.message);
              }
            }
          }
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
    } catch (err: unknown) {
      stopPlaceholderRotation();
      if (err instanceof Error && err.name === "AbortError") {
        setStreamingMessage(prev => ({ ...prev, streaming: false }));
      } else {
        setStreamError(err instanceof Error ? err.message : "Failed to fetch response");
        setStreamingMessage(null);
      }
    } finally {
      stopPlaceholderRotation();
      setIsStreaming(false);
      abortControllerRef.current = null;
    }
  }, []);

  const stop = useCallback(() => {
    abortControllerRef.current?.abort();
  }, []);

  // Clears the in-flight/just-finished turn. Needed in two places: right
  // after a completed turn's answer has been folded into the persisted
  // message list (getSessionMessages refetch) - otherwise it renders a
  // second time here, on top of its own now-persisted copy - and when
  // navigating away (new chat / switching sessions) mid-stream or with a
  // finished-but-uncleared turn still sitting in state, which would
  // otherwise bleed a phantom message into whatever session is opened next.
  const reset = useCallback(() => {
    setStreamingMessage(null);
    setStreamError(null);
  }, []);

  return { isStreaming, streamError, streamingMessage, ask, stop, reset };
}
