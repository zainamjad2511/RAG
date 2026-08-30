import ReactMarkdown from "react-markdown";
import { CitationChip, type Citation } from "./CitationChip";
import { StatusLine } from "./StatusLine";

interface AssistantMessageProps {
  /** Shown instead of the answer while a status event is the latest thing we know. */
  status?: string;
  /** Accumulated answer text (markdown). Undefined until the first delta arrives. */
  answer?: string;
  citations: Citation[];
  /** True while more deltas are still expected - shows the blinking cursor. */
  streaming?: boolean;
}

// Citations resolve from the graph's own retrieval, never guessed by the
// frontend - see _resolve_citations in app/graph/nodes/generator.py. An
// empty citations array on a finished answer means the graph declined to
// answer (the fallback path), so that's the signal used here rather than a
// separate flag - matches AssistantMessage's job of rendering exactly what
// /chat's `done` event contains, no client-side guessing.
export function AssistantMessage({ status, answer, citations, streaming }: AssistantMessageProps) {
  const isFallback = answer !== undefined && !streaming && citations.length === 0;

  return (
    <div className="msg-assistant">
      {status && !answer && <StatusLine label={status} />}

      {answer && !isFallback && (
        <div className="answer-text">
          <ReactMarkdown>{answer}</ReactMarkdown>
          {streaming && <span className="cursor" />}
        </div>
      )}

      {answer && isFallback && (
        <div className="fallback-note">
          <svg viewBox="0 0 24 24" fill="none">
            <path d="M12 9v4.5M12 16.5h.01" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.8" />
          </svg>
          <span>{answer}</span>
        </div>
      )}

      {citations.length > 0 && (
        <div className="citations">
          {citations.map((c) => (
            <CitationChip key={`${c.doc}-${c.page}`} {...c} />
          ))}
        </div>
      )}
    </div>
  );
}
