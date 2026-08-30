export interface Citation {
  n: number;
  doc: string;
  page: number;
}

export function CitationChip({ n, doc, page }: Citation) {
  return (
    <span className="citation-chip">
      <span className="num">{n}</span>
      {doc} · p.{page}
    </span>
  );
}
