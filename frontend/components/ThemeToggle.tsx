"use client";

import { useLayoutEffect, useState } from "react";

const STORAGE_KEY = "aura-theme";

function systemPrefersDark() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function readCurrentIsDark() {
  const explicit = document.documentElement.getAttribute("data-theme");
  if (explicit) return explicit === "dark";
  return systemPrefersDark();
}

export function ThemeToggle() {
  // Starts null so the very first client render matches the server's
  // (server has no DOM/localStorage to read) - no hydration mismatch.
  const [isDark, setIsDark] = useState<boolean | null>(null);

  useLayoutEffect(() => {
    // Syncing from an external system (the data-theme attribute layout.tsx's
    // pre-paint script already set, plus localStorage) on mount is the
    // documented exception to this rule. useLayoutEffect (not useEffect) so
    // this resolves before the browser paints - no visible icon flash.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setIsDark(readCurrentIsDark());
  }, []);

  function toggle() {
    const next = readCurrentIsDark() ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // localStorage unavailable (private browsing, etc.) - theme still
      // applies for this page load, just won't persist across reloads.
    }
    setIsDark(next === "dark");
  }

  return (
    <button className="icon-btn" onClick={toggle} title="Toggle theme" aria-label="Toggle color theme">
      {isDark ? (
        <svg viewBox="0 0 24 24" fill="none">
          <path
            d="M20 14.5A8.5 8.5 0 1 1 9.5 4a6.8 6.8 0 0 0 10.5 10.5Z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
        </svg>
      ) : (
        <svg viewBox="0 0 24 24" fill="none">
          <path
            d="M12 3.5V2M12 22V20.5M4.9 4.9L3.9 3.9M20.1 20.1L19.1 19.1M3.5 12H2M22 12H20.5M4.9 19.1L3.9 20.1M20.1 3.9L19.1 4.9"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
          <circle cx="12" cy="12" r="4.5" stroke="currentColor" strokeWidth="1.8" />
        </svg>
      )}
    </button>
  );
}
