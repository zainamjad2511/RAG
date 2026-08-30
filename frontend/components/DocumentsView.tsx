import { MainHeader } from "./MainHeader";
import { MOCK_DOCUMENTS, type MockDocument } from "@/lib/mockData";

function DocIcon({ type }: { type: MockDocument["type"] }) {
  return (
    <div className={`doc-icon ${type}`}>
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
        <path
          d="M216,88v112a8,8,0,0,1-8,8H48a8,8,0,0,1-8-8V56a8,8,0,0,1,8-8h96Z"
          opacity="0.2"
          fill="currentColor"
        />
        <path
          d="M152,48v48h48"
          fill="none"
          stroke="currentColor"
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth="16"
        />
        <path
          d="M216,88v112a8,8,0,0,1-8,8H48a8,8,0,0,1-8-8V56a8,8,0,0,1,8-8h96l72,72Z"
          fill="none"
          stroke="currentColor"
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth="16"
        />
        {type === "csv" ? (
          <>
            <rect
              x="88"
              y="128"
              width="80"
              height="48"
              rx="8"
              fill="none"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="16"
            />
            <line
              x1="128"
              y1="128"
              x2="128"
              y2="176"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="16"
            />
            <line
              x1="88"
              y1="152"
              x2="168"
              y2="152"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="16"
            />
          </>
        ) : (
          <>
            <line
              x1="96"
              y1="136"
              x2="160"
              y2="136"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="16"
            />
            <line
              x1="96"
              y1="168"
              x2="160"
              y2="168"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="16"
            />
          </>
        )}
      </svg>
    </div>
  );
}

function StatusChip({ status }: { status: MockDocument["status"] }) {
  const label = status === "ready" ? "Ready" : status === "processing" ? "Processing" : "Failed";
  return (
    <span className={`status-chip ${status}`}>
      <span className="dot2" />
      {label}
    </span>
  );
}

export function DocumentsView({ onUploadClick }: { onUploadClick: () => void }) {
  return (
    <>
      <MainHeader
        title="Knowledge Base"
        subtitle={`${MOCK_DOCUMENTS.length} indexed documents · 8.2 MB total`}
        onUploadClick={onUploadClick}
      />
      <div className="docs-view">
        <div className="docs-wrap">
          <button className="dropzone" onClick={onUploadClick} type="button">
            <div className="dropzone-icon">
              <svg viewBox="0 0 24 24" fill="none">
                <path
                  d="M12 4V16M12 4L7 9M12 4L17 9"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
                <path
                  d="M4 17V18.5C4 19.33 4.67 20 5.5 20H18.5C19.33 20 20 19.33 20 18.5V17"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                />
              </svg>
            </div>
            <div>
              <div className="dropzone-text">
                <strong>Drag a PDF here</strong>, or click Upload above to index
              </div>
              <div className="dropzone-sub">PDF, TXT, CSV supported · max 50 MB per file</div>
            </div>
          </button>

          <table className="docs-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Status</th>
                <th>Size</th>
                <th>Uploaded</th>
              </tr>
            </thead>
            <tbody>
              {MOCK_DOCUMENTS.map((doc) => (
                <tr key={doc.name}>
                  <td>
                    <div className="doc-name-cell">
                      <DocIcon type={doc.type} />
                      <div>
                        <div className="doc-name">{doc.name}</div>
                        {doc.error && <div className="doc-error">{doc.error}</div>}
                      </div>
                    </div>
                  </td>
                  <td>
                    <StatusChip status={doc.status} />
                  </td>
                  <td className="mono col-meta">{doc.size}</td>
                  <td className="mono col-meta">{doc.uploaded}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
