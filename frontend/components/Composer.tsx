"use client";

import { useRef } from "react";

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  isSending: boolean;
  onStop?: () => void;
  hint: string;
}

// Shared by ChatView and EmptyState - the prototype duplicated this whole
// block (textarea + send/stop button) across both views; here it's one
// controlled component instead.
export function Composer({ value, onChange, onSubmit, isSending, onStop, hint }: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  function autosize() {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 200) + "px";
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (value.trim() && !isSending) onSubmit();
    }
  }

  function handleSendClick() {
    if (isSending) {
      onStop?.();
      return;
    }
    if (value.trim()) onSubmit();
  }

  return (
    <div className="composer-wrap">
      <div className="composer">
        <textarea
          ref={textareaRef}
          rows={1}
          placeholder="Ask Aura about any document in your workspace..."
          value={value}
          onChange={(e) => {
            onChange(e.target.value);
            autosize();
          }}
          onKeyDown={handleKeyDown}
        />
        <button
          className={`send-btn${isSending ? " stop" : ""}`}
          onClick={handleSendClick}
          disabled={!isSending && !value.trim()}
          aria-label={isSending ? "Stop" : "Send"}
        >
          {isSending ? (
            <svg viewBox="0 0 24 24" fill="none">
              <rect x="7" y="7" width="10" height="10" rx="1.5" fill="currentColor" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" fill="none">
              <path
                d="M12 19V5M12 5L6 11M12 5L18 11"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          )}
        </button>
      </div>
      <div className="composer-hint">{hint}</div>
    </div>
  );
}
