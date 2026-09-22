import type { Citation as BaseCitation } from "../lib/types";

export interface Citation extends BaseCitation {
  n: number;
}

export interface CitationChipProps extends Citation {
  onOpen?: (citation: Citation) => void;
  isActive?: boolean;
}

export function CitationChip({ n, doc, page, doc_id, bboxes, onOpen, isActive }: CitationChipProps) {
  if (!doc_id) {
    return (
      <span className="citation-chip legacy">
        <span className="num">{n}</span>
        <span className="doc-name">{doc} · p.{page}</span>
      </span>
    );
  }

  return (
    <button
      className={`citation-chip interactive${isActive ? " active" : ""}`}
      onClick={() => onOpen?.({ n, doc, page, doc_id, bboxes })}
      title={`${doc} · p.${page}`}
    >
      <span className="num">{n}</span>
      <svg className="doc-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <path d="M14 2v6h6" />
      </svg>
      <span className="doc-name">{doc} · p.{page}</span>
    </button>
  );
}
