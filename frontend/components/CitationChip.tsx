import { useState } from "react";
import type { Citation as BaseCitation } from "../lib/types";
import { PdfViewerModal } from "./PdfViewerModal";

export interface Citation extends BaseCitation {
  n: number;
}

export function CitationChip({ n, doc, page, doc_id }: Citation) {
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
          onClose={() => setModalOpen(false)} 
        />
      )}
    </>
  );
}
