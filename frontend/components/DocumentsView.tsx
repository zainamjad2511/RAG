"use client";

import React, { useState } from "react";
import { MainHeader } from "./MainHeader";
import type { DocumentSummary, DocumentStatus } from "@/lib/types";

type DocType = "pdf" | "csv";

function docType(filename: string): DocType {
  return filename.toLowerCase().endsWith(".csv") ? "csv" : "pdf";
}

function DocIcon({ type }: { type: DocType }) {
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

function StatusChip({ status }: { status: DocumentStatus }) {
  const label = status === "ready" ? "Ready" : status === "processing" ? "Processing" : "Failed";
  return (
    <span className={`status-chip ${status}`}>
      <span className="dot2" />
      {label}
    </span>
  );
}

interface Warning {
  warning_type: string;
  details: string;
  created_at: string;
}

interface DocumentsViewProps {
  documents: DocumentSummary[];
  listError: string | null;
  uploadError: string | null;
  onUploadClick: () => void;
  onDeleteDocument?: (id: string) => void;
}

export function DocumentsView({ documents, listError, uploadError, onUploadClick, onDeleteDocument }: DocumentsViewProps) {
  const [expandedDoc, setExpandedDoc] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<Warning[] | null>(null);
  const [warningsLoading, setWarningsLoading] = useState(false);

  const toggleDoc = async (doc_id: string) => {
    if (expandedDoc === doc_id) {
      setExpandedDoc(null);
      return;
    }
    setExpandedDoc(doc_id);
    setWarnings(null);
    setWarningsLoading(true);
    try {
      const res = await fetch(`/api/documents/${doc_id}/warnings`);
      const data = await res.json();
      setWarnings(data.warnings);
    } catch (e) {
      console.error(e);
      setWarnings([]);
    } finally {
      setWarningsLoading(false);
    }
  };

  return (
    <>
      <MainHeader
        title="Knowledge Base"
        subtitle={`${documents.length} indexed document${documents.length === 1 ? "" : "s"}`}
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
                <strong>Click to upload a PDF</strong> to index
              </div>
              <div className="dropzone-sub">PDF only</div>
            </div>
          </button>

          {uploadError && <div className="banner-error">{uploadError}</div>}
          {listError && <div className="banner-error">{listError}</div>}

          <table className="docs-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Status</th>
                <th style={{ width: 60 }}></th>
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <React.Fragment key={doc.doc_id}>
                <tr className={`request-row ${expandedDoc === doc.doc_id ? "expanded" : ""}`} onClick={() => toggleDoc(doc.doc_id)} style={{ cursor: "pointer" }}>
                  <td>
                    <div className="doc-name-cell">
                      <DocIcon type={docType(doc.filename)} />
                      <div>
                        <div className="doc-name">{doc.filename}</div>
                        {doc.error && <div className="doc-error">{doc.error}</div>}
                      </div>
                    </div>
                  </td>
                  <td>
                    <StatusChip status={doc.status} />
                  </td>
                  <td>
                    {onDeleteDocument && (
                      <button
                        className="icon-btn"
                        onClick={(e) => {
                          e.stopPropagation();
                          if (confirm("Delete this document?")) {
                            onDeleteDocument(doc.doc_id);
                          }
                        }}
                        title="Delete document"
                        style={{ padding: "8px" }}
                      >
                        <svg viewBox="0 0 24 24" fill="none" width="16" height="16" style={{color: "var(--text-dim)"}}>
                          <path d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z" fill="currentColor"/>
                        </svg>
                      </button>
                    )}
                  </td>
                </tr>
                {expandedDoc === doc.doc_id && (
                  <tr>
                    <td colSpan={3} style={{ padding: 0 }}>
                      <div className="event-list" style={{ padding: "16px", backgroundColor: "var(--bg-card)", borderBottom: "1px solid var(--border-color)" }}>
                        {warningsLoading && <div style={{ color: "var(--text-dim)", padding: "16px 0" }}>Loading warnings...</div>}
                        {!warningsLoading && warnings && warnings.length === 0 && (
                          <div style={{ color: "var(--text-dim)", padding: "16px 0" }}>No warnings for this document.</div>
                        )}
                        {!warningsLoading && warnings && warnings.map((w, i) => (
                          <div className="event-card" key={i}>
                            <div className="event-card-header">
                              <span className="node-name">{w.warning_type}</span>
                              <span className="elapsed">{w.created_at}</span>
                            </div>
                            <pre>{w.details}</pre>
                          </div>
                        ))}
                      </div>
                    </td>
                  </tr>
                )}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
