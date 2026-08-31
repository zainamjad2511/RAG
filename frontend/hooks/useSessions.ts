"use client";

import { useCallback, useEffect, useState } from "react";
import { listSessions } from "@/lib/api";
import type { SessionSummary } from "@/lib/types";

export function useSessions() {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setSessions(await listSessions());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load conversations");
    }
  }, []);

  useEffect(() => {
    // Fetching on mount is the textbook effect use case (synchronizing
    // with an external system - the API) - no non-effect alternative
    // exists for an async fetch the way there did for ThemeToggle's
    // DOM-read case.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh();
  }, [refresh]);

  const remove = useCallback(async (sessionId: string) => {
    try {
      // Opt to do it optimistically, or await and refresh
      await import("@/lib/api").then(m => m.deleteSession(sessionId));
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete conversation");
    }
  }, [refresh]);

  return { sessions, error, refresh, remove };
}
