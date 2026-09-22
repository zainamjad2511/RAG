import { useEffect, useRef, useState, useMemo } from "react";
import { documentFileUrl } from "../lib/api";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";

if (typeof window !== "undefined") {
  pdfjs.GlobalWorkerOptions.workerSrc = `//unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;
}

// Must match --dur-slow in globals.css - the panel's open/close CSS
// transition duration. Kept as a constant here (rather than read from the
// CSSOM at runtime) since it's purely a decorative timing value; nothing
// breaks if it drifts slightly out of sync, it just means the "wait for
// the close animation, then unmount" timeout is a beat early or late.
const PANEL_TRANSITION_MS = 450;

const MIN_PANEL_WIDTH = 380;
const MAX_PANEL_WIDTH = 1100;

export interface PdfSidePanelProps {
  docId: string;
  docTitle: string;
  page: number;
  bboxes?: [number, number, number, number][] | null;
  width: number;
  onWidthChange: (width: number) => void;
  onClose: () => void;
}

export function PdfSidePanel({ docId, docTitle, page, bboxes, width, onWidthChange, onClose }: PdfSidePanelProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  const targetPageRef = useRef<HTMLDivElement>(null);
  const [numPages, setNumPages] = useState<number | null>(null);
  // Only the cited page needs its dimensions (to place the bbox
  // highlights) - the rest of the document is just scrollable context.
  const [targetPageDimensions, setTargetPageDimensions] = useState<{ x0: number; y0: number; width: number; height: number } | null>(null);
  const hasScrolledToTarget = useRef(false);
  const [isResizing, setIsResizing] = useState(false);

  // Drag-to-resize: the handle sits on the panel's left edge, so moving
  // the mouse left (clientX decreasing) should grow the panel, not
  // shrink it - hence startX - currentX rather than the other way round.
  // Width lives in page.tsx (not local state) so it survives the
  // remount that happens every time a different citation is opened.
  const handleResizeStart = (e: React.MouseEvent) => {
    e.preventDefault();
    setIsResizing(true);
    const startX = e.clientX;
    const startWidth = width;

    const handleMouseMove = (moveEvent: MouseEvent) => {
      const delta = startX - moveEvent.clientX;
      const next = Math.min(MAX_PANEL_WIDTH, Math.max(MIN_PANEL_WIDTH, startWidth + delta));
      onWidthChange(next);
    };
    const handleMouseUp = () => {
      setIsResizing(false);
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
    };
    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
  };

  // Starts closed (flex-basis: 0) and flips to .open one frame after
  // mount, so the CSS transition on flex-basis actually has a "from"
  // state to animate away from - setting the class in the same render
  // as the mount would give the browser nothing to transition between.
  const [isOpen, setIsOpen] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => setIsOpen(true));
    return () => cancelAnimationFrame(id);
  }, []);

  // Reverses the open transition before actually asking the parent to
  // unmount, so closing animates symmetrically with opening instead of
  // the panel just vanishing.
  const handleClose = () => {
    setIsOpen(false);
    setTimeout(onClose, PANEL_TRANSITION_MS);
  };

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setIsOpen(false);
        setTimeout(onClose, PANEL_TRANSITION_MS);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  // Scroll the cited page into view once, right after it's rendered -
  // not on every re-render, and not before the page (and its layout) is
  // actually there to scroll to.
  useEffect(() => {
    if (targetPageDimensions && !hasScrolledToTarget.current && targetPageRef.current) {
      targetPageRef.current.scrollIntoView({ block: "start" });
      hasScrolledToTarget.current = true;
    }
  }, [targetPageDimensions]);

  const fileUrl = useMemo(() => documentFileUrl(docId), [docId]);

  return (
    <div
      className={`pdf-side-panel${isOpen ? " open" : ""}${isResizing ? " resizing" : ""}`}
      style={{ "--panel-w": `${width}px` } as React.CSSProperties}
      ref={panelRef}
    >
      <div
        className={`pdf-panel-resize-handle${isResizing ? " active" : ""}`}
        onMouseDown={handleResizeStart}
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize panel"
      />
      <div className="pdf-panel-header">
        <div className="pdf-panel-title">{docTitle}</div>
        <button className="icon-btn" onClick={handleClose} aria-label="Close">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <line x1="18" y1="6" x2="6" y2="18"></line>
            <line x1="6" y1="6" x2="18" y2="18"></line>
          </svg>
        </button>
      </div>
      <div className="pdf-panel-body">
        <Document
          key={docId}
          file={fileUrl}
          onLoadSuccess={(pdf) => setNumPages(pdf.numPages)}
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
          {numPages && Array.from({ length: numPages }, (_, i) => i + 1).map((pageNum) => {
            const isTargetPage = pageNum === page;
            return (
              <div key={pageNum} ref={isTargetPage ? targetPageRef : undefined} className="pdf-page-container">
                <Page
                  pageNumber={pageNum}
                  renderTextLayer={false}
                  renderAnnotationLayer={false}
                  onLoadSuccess={
                    isTargetPage
                      ? (pageProxy) => {
                          // pageProxy.view is the raw MediaBox [x0, y0, x1, y1],
                          // not a [0, 0, width, height] tuple - most PDFs have
                          // x0=y0=0 but that's not guaranteed, so width/height
                          // are derived rather than read positionally, and
                          // x0/y0 are kept to offset Docling's bboxes (which
                          // share this same page coordinate space) below.
                          const [x0, y0, x1, y1] = pageProxy.view;
                          setTargetPageDimensions({ x0, y0, width: x1 - x0, height: y1 - y0 });
                        }
                      : undefined
                  }
                  loading={<div className="pdf-unavailable">Loading page...</div>}
                />
                {isTargetPage && targetPageDimensions && bboxes && bboxes.map((bbox, i) => {
                  const [l, t, r, b] = bbox;
                  const { x0, y0, width: originalWidth, height: originalHeight } = targetPageDimensions;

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
              </div>
            );
          })}
        </Document>
      </div>
    </div>
  );
}
