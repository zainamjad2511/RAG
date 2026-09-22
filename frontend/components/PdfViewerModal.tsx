import { useEffect, useRef, useState, useMemo } from "react";
import { documentFileUrl } from "../lib/api";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";

if (typeof window !== "undefined") {
  pdfjs.GlobalWorkerOptions.workerSrc = `//unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;
}

export interface PdfViewerModalProps {
  docId: string;
  page: number;
  bboxes?: [number, number, number, number][] | null;
  onClose: () => void;
}

export function PdfViewerModal({ docId, page, bboxes, onClose }: PdfViewerModalProps) {
  const overlayRef = useRef<HTMLDivElement>(null);
  const [pageDimensions, setPageDimensions] = useState<{ x0: number; y0: number; width: number; height: number } | null>(null);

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

  const fileUrl = useMemo(() => documentFileUrl(docId), [docId]);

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
        <div className="modal-body pdf-modal-body">
          <Document
            file={fileUrl}
            loading={<div className="pdf-unavailable">Loading document...</div>}
            error={
              <div className="pdf-unavailable">
                <svg viewBox="0 0 24 24" fill="none">
                  <path d="M12 9v4.5M12 16.5h.01" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
                  <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.8" />
                </svg>
                <span>The source PDF isn&apos;t available for this document.</span>
              </div>
            }
          >
            <Page
              pageNumber={page}
              renderTextLayer={false}
              renderAnnotationLayer={false}
              onLoadSuccess={(pageProxy) => {
                // pageProxy.view is the raw MediaBox [x0, y0, x1, y1], not
                // a [0, 0, width, height] tuple - most PDFs have x0=y0=0
                // but that's not guaranteed, so width/height are derived
                // rather than read positionally, and x0/y0 are kept to
                // offset Docling's bboxes (which share this same page
                // coordinate space) below.
                const [x0, y0, x1, y1] = pageProxy.view;
                setPageDimensions({ x0, y0, width: x1 - x0, height: y1 - y0 });
              }}
              loading={<div className="pdf-unavailable">Loading page...</div>}
              className="pdf-page-container"
            >
              {pageDimensions && bboxes && bboxes.map((bbox, i) => {
                const [l, t, r, b] = bbox;
                const { x0, y0, width: originalWidth, height: originalHeight } = pageDimensions;

                const left = ((l - x0) / originalWidth) * 100;
                const width = ((r - l) / originalWidth) * 100;
                const top = ((originalHeight - (t - y0)) / originalHeight) * 100;
                const height = ((t - b) / originalHeight) * 100;

                return (
                  <div
                    key={i}
                    className="highlight-overlay"
                    style={{
                      left: `${left}%`,
                      top: `${top}%`,
                      width: `${width}%`,
                      height: `${height}%`,
                    }}
                  />
                );
              })}
            </Page>
          </Document>
        </div>
      </div>
    </div>
  );
}
