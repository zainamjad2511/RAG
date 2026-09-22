import { useState } from "react";
import dynamic from "next/dynamic";
import type { Citation as BaseCitation } from "../lib/types";

// react-pdf/pdfjs-dist reference `window`/`document` at module-evaluation
// time (not just when rendered), which crashes Next's server-side
// prerender pass if this is a plain import - ssr: false keeps the module
// out of the server bundle entirely.
const PdfViewerModal = dynamic(() => import("./PdfViewerModal").then(m => m.PdfViewerModal), { ssr: false });

export interface Citation extends BaseCitation {
  n: number;
}

export function CitationChip({ n, doc, page, doc_id, bboxes }: Citation) {
  const [modalOpen, setModalOpen] = useState(false);

  if (!doc_id) {
    return (
      <span className="citation-chip legacy">
        <span className="num">{n}</span>
        {doc} · p.{page}
      </span>
    );
  }

  return (
    <>
      <button className="citation-chip interactive" onClick={() => setModalOpen(true)}>
        <span className="num">{n}</span>
        {doc} · p.{page}
      </button>
      {modalOpen && (
        <PdfViewerModal 
          docId={doc_id} 
          page={page} 
          bboxes={bboxes}
          onClose={() => setModalOpen(false)} 
        />
      )}
    </>
  );
}
