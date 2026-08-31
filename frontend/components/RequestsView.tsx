"use client";

import { useCallback, useEffect, useState } from "react";
import { GraphDiagram } from "./GraphDiagram";
import { MainHeader } from "./MainHeader";
import { StatusLine } from "./StatusLine";
import { getRequestDetail, listRequests } from "@/lib/api";
import type { LlmCall, NodeEvent, RequestDetail, RequestSummary } from "@/lib/types";

type TimelineItem =
  | { kind: "node"; data: NodeEvent }
  | { kind: "llm"; data: LlmCall };

// Interleaves node_events and llm_calls into one chronological list - how
// the request actually flowed, not two separate sections. Both carry
// millisecond-precision created_at (sqlite_store.py's _now()); an LLM call
// is always logged strictly before the node_event of the node it ran
// inside (the node's own logging happens after it returns), so on a tie
// the LLM call sorts first.
function buildTimeline(detail: RequestDetail): TimelineItem[] {
  const items: TimelineItem[] = [
    ...detail.events.map((data) => ({ kind: "node" as const, data })),
    ...detail.llm_calls.map((data) => ({ kind: "llm" as const, data })),
  ];
  items.sort((a, b) => {
    const cmp = a.data.created_at.localeCompare(b.data.created_at);
    if (cmp !== 0) return cmp;
    if (a.kind === b.kind) return 0;
    return a.kind === "llm" ? -1 : 1;
  });
  return items;
}

function RagChip({ usedRag, hitFallback }: { usedRag: boolean; hitFallback: boolean }) {
  const label = hitFallback ? "Fallback" : usedRag ? "RAG" : "Conversational";
  const cls = hitFallback ? "fallback" : usedRag ? "on" : "";
  return (
    <span className={`rag-chip ${cls}`}>
      <span className="dot2" />
      {label}
    </span>
  );
}

function RequestsTable({
  requests,
  onSelect,
}: {
  requests: RequestSummary[];
  onSelect: (requestId: string) => void;
}) {
  return (
    <table className="docs-table">
      <thead>
        <tr>
          <th>Query</th>
          <th>Type</th>
          <th>Retries</th>
          <th>Chunks</th>
          <th>Total</th>
          <th>When</th>
        </tr>
      </thead>
      <tbody>
        {requests.map((r, i) => {
          const clickable = r.request_id !== null;
          return (
            <tr
              key={r.request_id ?? i}
              className={`request-row${clickable ? "" : " legacy"}`}
              onClick={clickable ? () => onSelect(r.request_id as string) : undefined}
            >
              <td className="request-query">{r.query}</td>
              <td>
                <RagChip usedRag={r.used_rag} hitFallback={r.hit_fallback} />
              </td>
              <td className="mono col-meta">{r.retry_count}</td>
              <td className="mono col-meta">{r.chunks_retrieved}</td>
              <td className="mono col-meta">{Math.round(r.total_ms)}ms</td>
              <td className="mono col-meta">{r.created_at}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function RequestTrace({ detail, onBack }: { detail: RequestDetail; onBack: () => void }) {
  return (
    <>
      <button className="trace-back-btn" onClick={onBack} type="button">
        <svg viewBox="0 0 24 24" fill="none">
          <path d="M15 19L8 12L15 5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        Back to requests
      </button>

      <GraphDiagram events={detail.events} />

      <div className="trace-summary">
        <div className="trace-summary-item trace-summary-query">
          <div className="label">Query</div>
          <div className="value">{detail.query}</div>
        </div>
        <div className="trace-summary-item">
          <div className="label">Type</div>
          <div className="value">
            <RagChip usedRag={detail.used_rag} hitFallback={detail.hit_fallback} />
          </div>
        </div>
        <div className="trace-summary-item">
          <div className="label">Retries</div>
          <div className="value mono">{detail.retry_count}</div>
        </div>
        <div className="trace-summary-item">
          <div className="label">Chunks retrieved</div>
          <div className="value mono">{detail.chunks_retrieved}</div>
        </div>
        <div className="trace-summary-item">
          <div className="label">Total time</div>
          <div className="value mono">{Math.round(detail.total_ms)}ms</div>
        </div>
        <div className="trace-summary-item">
          <div className="label">Tokens (prompt / completion)</div>
          <div className="value mono">{detail.prompt_tokens} / {detail.completion_tokens}</div>
        </div>
      </div>

      <div className="event-list">
        {buildTimeline(detail).map((item, i) =>
          item.kind === "node" ? (
            <div className="event-card" key={i}>
              <div className="event-card-header">
                <span className="node-name">{item.data.node}</span>
                <span className="elapsed">{Math.round(item.data.elapsed_ms)}ms</span>
              </div>
              <pre>{JSON.stringify(item.data.update, null, 2)}</pre>
            </div>
          ) : (
            <div className="event-card llm-call-card" key={i}>
              <div className="event-card-header">
                <span className="node-name">{item.data.node} <span className="llm-tag">LLM call</span></span>
                <span className="elapsed">{Math.round(item.data.elapsed_ms)}ms</span>
              </div>
              {item.data.system_prompt && (
                <div className="llm-call-block">
                  <div className="llm-call-label">System</div>
                  <pre>{item.data.system_prompt}</pre>
                </div>
              )}
              <div className="llm-call-block">
                <div className="llm-call-label">Prompt (input)</div>
                <pre>{item.data.prompt}</pre>
              </div>
              <div className="llm-call-block">
                <div className="llm-call-label">Response (output)</div>
                <pre>{item.data.response}</pre>
              </div>
            </div>
          )
        )}
      </div>
    </>
  );
}

export function RequestsView() {
  const [requests, setRequests] = useState<RequestSummary[]>([]);
  const [listError, setListError] = useState<string | null>(null);
  const [selected, setSelected] = useState<RequestDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setRequests(await listRequests());
      setListError(null);
    } catch (e) {
      setListError(e instanceof Error ? e.message : "Failed to load requests");
    }
  }, []);

  useEffect(() => {
    // Fetching on mount is the textbook effect use case (synchronizing
    // with an external system - the API), same as useSessions/useDocuments.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh();
  }, [refresh]);

  async function handleSelect(requestId: string) {
    setDetailLoading(true);
    setDetailError(null);
    try {
      setSelected(await getRequestDetail(requestId));
    } catch (e) {
      setDetailError(e instanceof Error ? e.message : "Failed to load trace");
    } finally {
      setDetailLoading(false);
    }
  }

  return (
    <>
      <MainHeader
        title={selected ? "Request trace" : "Logs"}
        subtitle={selected ? selected.request_id ?? "" : `${requests.length} recent requests`}
      />
      <div className="docs-view">
        <div className="docs-wrap">
          {detailLoading && <StatusLine label="Loading trace..." />}
          {detailError && <div className="banner-error">{detailError}</div>}
          {listError && !selected && <div className="banner-error">{listError}</div>}
          {!detailLoading && !detailError && selected && (
            <RequestTrace detail={selected} onBack={() => setSelected(null)} />
          )}
          {!selected && !detailLoading && !listError && (
            <RequestsTable requests={requests} onSelect={handleSelect} />
          )}
        </div>
      </div>
    </>
  );
}
