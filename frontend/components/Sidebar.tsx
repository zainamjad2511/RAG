import { BrandGlyph } from "./BrandGlyph";
import { ThemeToggle } from "./ThemeToggle";
import { recencyGroup, type RecencyGroup } from "@/lib/dateGroups";
import type { SessionSummary } from "@/lib/types";

interface SidebarProps {
  activeView: "chat" | "empty" | "docs" | "requests";
  activeSessionId: string | null;
  sessions: SessionSummary[];
  documentCount: number;
  onNewChat: () => void;
  onSelectSession: (id: string) => void;
  onDeleteSession?: (id: string) => void;
  onSelectDocuments: () => void;
  onSelectRequests: () => void;
}

const GROUP_ORDER: RecencyGroup[] = ["Today", "Previous 7 days", "Older"];

export function Sidebar({
  activeView,
  activeSessionId,
  sessions,
  documentCount,
  onNewChat,
  onSelectSession,
  onDeleteSession,
  onSelectDocuments,
  onSelectRequests,
}: SidebarProps) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">
          <div className="brand-glyph">
            <BrandGlyph />
          </div>
          <span className="brand-name">Aura</span>
        </div>
        <ThemeToggle />
      </div>

      <button className="new-chat-btn" onClick={onNewChat}>
        <svg viewBox="0 0 24 24" fill="none">
          <path d="M12 5V19M5 12H19" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
        New chat
      </button>

      <button
        className={`nav-row${activeView === "docs" ? " active" : ""}`}
        onClick={onSelectDocuments}
      >
        <svg viewBox="0 0 24 24" fill="none">
          <path
            d="M3 7.5C3 6.67 3.67 6 4.5 6H9L11 8.5H19.5C20.33 8.5 21 9.17 21 10V17.5C21 18.33 20.33 19 19.5 19H4.5C3.67 19 3 18.33 3 17.5V7.5Z"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinejoin="round"
          />
        </svg>
        Documents
        <span className="count">{documentCount}</span>
      </button>

      <button
        className={`nav-row${activeView === "requests" ? " active" : ""}`}
        onClick={onSelectRequests}
      >
        <svg viewBox="0 0 24 24" fill="none">
          <path
            d="M3 12h4l2.5-7 4 14 2.5-7H21"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        Logs
      </button>

      <div className="sidebar-divider" />

      <div className="conv-list">
        {sessions.length === 0 && <div className="section-label">No conversations yet</div>}
        {GROUP_ORDER.map((group) => {
          const items = sessions.filter((s) => recencyGroup(s.last_message_at) === group);
          if (items.length === 0) return null;
          return (
            <div key={group}>
              <div className="section-label" style={group !== "Today" ? { marginTop: 16 } : undefined}>
                {group}
              </div>
              {items.map((s) => (
                <div key={s.session_id} style={{ display: "flex", alignItems: "center" }}>
                  <button
                    className={`conv-item${activeView === "chat" && activeSessionId === s.session_id ? " active" : ""}`}
                    onClick={() => onSelectSession(s.session_id)}
                    style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                  >
                    {s.title}
                  </button>
                  {onDeleteSession && (
                    <button
                      className="icon-btn"
                      onClick={(e) => {
                        e.stopPropagation();
                        if (confirm("Delete this conversation?")) {
                          onDeleteSession(s.session_id);
                        }
                      }}
                      title="Delete conversation"
                      style={{ padding: "0 8px", color: "var(--text-dim)" }}
                    >
                      <svg viewBox="0 0 24 24" fill="none" width="16" height="16">
                        <path d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z" fill="currentColor"/>
                      </svg>
                    </button>
                  )}
                </div>
              ))}
            </div>
          );
        })}
      </div>

      <div className="sidebar-footer">
        <div className="avatar">RA</div>
        <div className="account-info">
          <div className="account-name">rapidsai23@gmail.com</div>
          <div className="account-plan">ENTERPRISE PLAN</div>
        </div>
        <button className="icon-btn" title="Settings" aria-label="Settings">
          <svg viewBox="0 0 24 24" fill="none">
            <circle cx="12" cy="12" r="2.7" stroke="currentColor" strokeWidth="1.8" />
            <path
              d="M19.4 13.5a7.6 7.6 0 0 0 0-3l1.7-1.3-1.5-2.6-2 .6a7.6 7.6 0 0 0-2.6-1.5l-.4-2.1H10l-.4 2.1a7.6 7.6 0 0 0-2.6 1.5l-2-.6-1.5 2.6L5.2 10.5a7.6 7.6 0 0 0 0 3L3.5 14.8l1.5 2.6 2-.6a7.6 7.6 0 0 0 2.6 1.5l.4 2.1h4.6l.4-2.1a7.6 7.6 0 0 0 2.6-1.5l2 .6 1.5-2.6-1.7-1.3Z"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinejoin="round"
            />
          </svg>
        </button>
      </div>
    </aside>
  );
}
