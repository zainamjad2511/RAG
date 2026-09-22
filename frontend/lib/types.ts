// Mirrors the backend's Pydantic response models exactly - see
// app/api/sessions.py and app/api/documents.py.

export interface SessionSummary {
  session_id: string;
  title: string;
  last_message_at: string;
  message_count: number;
}

export interface RawCitation {
  source_filename?: string;
  doc_title?: string;
  page_no?: number;
  doc_id?: string;
  bboxes?: [number, number, number, number][] | null;
}

export interface MessageOut {
  role: "user" | "assistant";
  content: string;
  citations?: RawCitation[] | null;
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

// Mirrors GET /documents/{doc_id}/warnings in app/api/documents.py.
export interface DocumentWarning {
  warning_type: string;
  details: string;
  created_at: string;
}

// Mirrors app/api/requests.py - the per-request trace view. request_id is
// nullable: rows logged before this feature shipped have no request_id
// (the DB migration is additive, not a backfill) and simply have no trace.
export interface RequestSummary {
  request_id: string | null;
  session_id: string;
  query: string;
  rewritten_query: string | null;
  used_rag: boolean;
  retry_count: number;
  chunks_retrieved: number;
  retrieval_ms: number;
  generation_ms: number;
  total_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  hit_fallback: boolean;
  created_at: string;
}

export interface NodeEvent {
  node: string;
  elapsed_ms: number;
  update: Record<string, unknown>;
  created_at: string;
}

export interface LlmCall {
  node: string;
  system_prompt: string | null;
  prompt: string;
  response: string;
  elapsed_ms: number;
  created_at: string;
}

export interface RequestDetail extends RequestSummary {
  events: NodeEvent[];
  llm_calls: LlmCall[];
}

export interface Citation {
  doc_id: string;
  doc: string;
  page: number;
  bboxes?: [number, number, number, number][] | null;
}

// A chat message as rendered in the thread - MessageOut (the wire format
// from GET /sessions/{id}) plus citations attached in-memory right after a
// live turn completes. GET /sessions/{id} never persists citations (only
// role/content), so this field is only ever populated for the turn that
// was just live-streamed in the current tab - re-fetching or switching
// sessions always comes back without it, which is expected, not a bug.
export interface DisplayMessage extends MessageOut {
  citations?: (Citation & { n: number })[];
}
