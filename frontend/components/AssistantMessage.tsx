import ReactMarkdown from "react-markdown";
import { CitationChip, type Citation } from "./CitationChip";
import { StatusLine } from "./StatusLine";

interface AssistantMessageProps {
  /** Shown instead of the answer while a status event is the latest thing we know. */
  status?: string;
  /** Accumulated answer text (markdown). Undefined until the first delta arrives. */
  answer?: string;
  /**
   * Undefined means "unknown" - e.g. history loaded from GET /sessions/{id},
   * which only persists role/content (see MessageOut in app/api/sessions.py),
   * never the resolved citations array. Only a *live* completed turn (the
   * /chat `done` event) has a real citations array, even when it's empty -
   * that's the only case the fallback note below should render for.
   */
  citations?: Citation[];
  /** True while more deltas are still expected - shows the blinking cursor. */
  streaming?: boolean;
  /** Opens a citation's source PDF in the side panel. */
  onOpenCitation?: (c: Citation) => void;
  /** `${doc}-${page}` key of the citation currently shown in the side panel, if any. */
  activeCitationKey?: string | null;
}

// Citations resolve from the graph's own retrieval, never guessed by the
// frontend - see _resolve_citations in app/graph/nodes/generator.py. An
// empty (but known) citations array on a finished answer means the graph
// declined to answer (the fallback path).
export function AssistantMessage({ status, answer, citations, streaming, onOpenCitation, activeCitationKey }: AssistantMessageProps) {
  const isFallback = answer !== undefined && !streaming && citations !== undefined && citations.length === 0;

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

      {citations && citations.length > 0 && (
        <div className="citations">
          {citations.map((c) => (
            <CitationChip
              key={`${c.doc}-${c.page}`}
              {...c}
              onOpen={onOpenCitation}
              isActive={activeCitationKey === `${c.doc}-${c.page}`}
            />
          ))}
        </div>
      )}
    </div>
  );
}
