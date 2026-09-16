import type { DocumentSummary, DocumentWarning, MessageOut, RequestDetail, RequestSummary, SessionSummary, UploadResponse } from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    // FastAPI's HTTPException body is {"detail": "..."} - surface that
    // over a generic status line when present (e.g. "Only PDF files are
    // supported.", the 413 size-limit message).
    const body = await res.json().catch(() => null);
    const detail = body && typeof body === "object" && "detail" in body ? String(body.detail) : null;
    throw new Error(detail ?? `${res.status} ${res.statusText}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export function listSessions(): Promise<SessionSummary[]> {
  return request<SessionSummary[]>("/sessions");
}

export function getSessionMessages(sessionId: string): Promise<MessageOut[]> {
  return request<MessageOut[]>(`/sessions/${sessionId}`);
}

export function deleteSession(sessionId: string): Promise<{ status: string }> {
  return request<{ status: string }>(`/sessions/${sessionId}`, { method: "DELETE" });
}

export function listDocuments(): Promise<DocumentSummary[]> {
  return request<DocumentSummary[]>("/documents");
}

export function deleteDocument(docId: string): Promise<{ status: string }> {
  return request<{ status: string }>(`/documents/${docId}`, { method: "DELETE" });
}

export function uploadDocument(file: File): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  // No Content-Type header set deliberately - the browser fills in the
  // multipart boundary itself; setting it manually breaks the boundary.
  return request<UploadResponse>("/documents", { method: "POST", body: form });
}

export function listRequests(limit = 50): Promise<RequestSummary[]> {
  return request<RequestSummary[]>(`/requests?limit=${limit}`);
}

export function getRequestDetail(requestId: string): Promise<RequestDetail> {
  return request<RequestDetail>(`/requests/${requestId}`);
}

export function getDocumentWarnings(docId: string): Promise<{ doc_id: string; warnings: DocumentWarning[] }> {
  return request<{ doc_id: string; warnings: DocumentWarning[] }>(`/documents/${docId}/warnings`);
}

export function documentFileUrl(docId: string, page?: number | null): string {
  const url = `${API_BASE}/documents/${docId}/file`;
  if (page != null && page !== -1) {
    return `${url}#page=${page}`;
  }
  return url;
}
