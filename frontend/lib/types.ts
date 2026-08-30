// Mirrors the backend's Pydantic response models exactly - see
// app/api/sessions.py and app/api/documents.py.

export interface SessionSummary {
  session_id: string;
  title: string;
  last_message_at: string;
  message_count: number;
}

export interface MessageOut {
  role: "user" | "assistant";
  content: string;
}

export type DocumentStatus = "processing" | "ready" | "failed";

export interface DocumentSummary {
  doc_id: string;
  filename: string;
  status: DocumentStatus;
  error: string | null;
}

export interface UploadResponse {
  doc_id: string;
  filename: string;
  status: DocumentStatus;
}
