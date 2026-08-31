"use client";

import { useCallback, useEffect, useState } from "react";
import { listDocuments, uploadDocument } from "@/lib/api";
import type { DocumentSummary } from "@/lib/types";

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [listError, setListError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setDocuments(await listDocuments());
      setListError(null);
    } catch (e) {
      setListError(e instanceof Error ? e.message : "Failed to load documents");
    }
  }, []);

  useEffect(() => {
    // Fetching on mount is the textbook effect use case (synchronizing
    // with an external system - the API) - no non-effect alternative.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh();
  }, [refresh]);

  // Poll while anything is still being ingested - the backend has no
  // push channel for upload status, only the plain GET /documents ledger
  // merge (app/api/documents.py).
  useEffect(() => {
    const hasProcessing = documents.some((d) => d.status === "processing");
    if (!hasProcessing) return;
    const id = setInterval(refresh, 3000);
    return () => clearInterval(id);
  }, [documents, refresh]);

  async function upload(file: File) {
    setUploadError(null);
    try {
      await uploadDocument(file);
      await refresh();
    } catch (e) {
      setUploadError(e instanceof Error ? e.message : "Upload failed");
    }
  }

  const remove = useCallback(async (docId: string) => {
    setListError(null);
    try {
      await import("@/lib/api").then(m => m.deleteDocument(docId));
      await refresh();
    } catch (e) {
      setListError(e instanceof Error ? e.message : "Failed to delete document");
    }
  }, [refresh]);

  return { documents, listError, uploadError, refresh, upload, remove };
}
