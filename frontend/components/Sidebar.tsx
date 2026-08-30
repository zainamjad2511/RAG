import { BrandGlyph } from "./BrandGlyph";
import { ThemeToggle } from "./ThemeToggle";
import { MOCK_CONVERSATIONS } from "@/lib/mockData";

interface SidebarProps {
  activeView: "chat" | "empty" | "docs";
  activeConvId: string | null;
  documentCount: number;
  onNewChat: () => void;
  onSelectConversation: (id: string) => void;
  onSelectDocuments: () => void;
}

export function Sidebar({
  activeView,
  activeConvId,
  documentCount,
  onNewChat,
  onSelectConversation,
  onSelectDocuments,
}: SidebarProps) {
  const groups = ["Today", "Previous 7 days"] as const;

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

      <div className="sidebar-divider" />

      <div className="conv-list">
        {groups.map((group) => {
          const items = MOCK_CONVERSATIONS.filter((c) => c.group === group);
          if (items.length === 0) return null;
          return (
            <div key={group}>
              <div className="section-label" style={group === "Previous 7 days" ? { marginTop: 16 } : undefined}>
                {group}
              </div>
              {items.map((c) => (
                <button
                  key={c.id}
                  className={`conv-item${activeView === "chat" && activeConvId === c.id ? " active" : ""}`}
                  onClick={() => onSelectConversation(c.id)}
                >
                  {c.title}
                </button>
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
