import type { Citation, RawCitation } from "./types";

export function mapRawCitations(raw: RawCitation[] | null | undefined): (Citation & { n: number })[] | undefined {
  if (!raw) return undefined;
  return raw.map((c, i) => ({
    n: i + 1,
    doc: c.doc_title || c.source_filename || "Unknown document",
    page: c.page_no || 1,
    doc_id: c.doc_id || "",
    bboxes: c.bboxes || null,
  }));
}
