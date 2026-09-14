import { useEffect, useRef } from "react";
import { documentFileUrl } from "../lib/api";

export interface PdfViewerModalProps {
  docId: string;
  page: number;
  onClose: () => void;
}

export function PdfViewerModal({ docId, page, onClose }: PdfViewerModalProps) {
  const overlayRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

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
          <iframe
            src={documentFileUrl(docId, page)}
            className="pdf-iframe"
            title="PDF Viewer"
          />
        </div>
      </div>
    </div>
  );
}
