import { useEffect, useRef, useState } from "react";
import { documentFileUrl, API_BASE } from "../lib/api";

export interface PdfViewerModalProps {
  docId: string;
  page: number;
  onClose: () => void;
}

type LoadState = "checking" | "ready" | "unavailable";

export function PdfViewerModal({ docId, page, onClose }: PdfViewerModalProps) {
  const overlayRef = useRef<HTMLDivElement>(null);
  const [loadState, setLoadState] = useState<LoadState>("checking");

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  useEffect(() => {
    // The chip only knows a citation has a doc_id, not whether that
    // document's PDF actually got persisted (e.g. it predates the raw
    // document store, or the save step failed at ingestion time) - an
    // <iframe> alone can't distinguish a real PDF from the backend's 404
    // JSON body, it would just render that JSON as text. One real check
    // up front avoids that.
    let cancelled = false;
    // GET, not HEAD - this endpoint 405s on HEAD (no auto-support for it
    // on a route that dynamically returns a redirect or a stream, unlike
    // a plain FileResponse). Cancelling the body the instant the status
    // is known avoids pulling the whole PDF over the wire twice (once
    // here, once for the iframe's own request) just to check it exists.
    fetch(`${API_BASE}/documents/${docId}/file`, { method: "GET" })
      .then(res => {
        res.body?.cancel();
        if (!cancelled) setLoadState(res.ok ? "ready" : "unavailable");
      })
      .catch(() => {
        if (!cancelled) setLoadState("unavailable");
      });
    return () => { cancelled = true; };
  }, [docId]);

  const handleBackdropClick = (e: React.MouseEvent) => {
    if (e.target === overlayRef.current) {
      onClose();
    }
  };

  return (
    <div className="modal-overlay" ref={overlayRef} onClick={handleBackdropClick}>
      <div className="modal-panel">
        <div className="modal-header">
          <div className="modal-title">Source Document</div>
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <line x1="18" y1="6" x2="6" y2="18"></line>
              <line x1="6" y1="6" x2="18" y2="18"></line>
            </svg>
          </button>
        </div>
        <div className="modal-body">
          {loadState === "checking" && (
            <div className="pdf-unavailable">Loading document...</div>
          )}
          {loadState === "unavailable" && (
            <div className="pdf-unavailable">
              <svg viewBox="0 0 24 24" fill="none">
                <path d="M12 9v4.5M12 16.5h.01" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
                <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.8" />
              </svg>
              <span>The source PDF isn&apos;t available for this document.</span>
            </div>
          )}
          {loadState === "ready" && (
            <iframe
              src={documentFileUrl(docId, page)}
              className="pdf-iframe"
              title="PDF Viewer"
            />
          )}
        </div>
      </div>
    </div>
  );
}
