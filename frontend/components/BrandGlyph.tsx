// Placeholder mark until a real logo asset is dropped into public/ - see
// docs/frontend-implementation-checklist.md Phase 5. A simple line-art "A"
// on the accent-filled badge (.brand-glyph / .empty-glyph in globals.css).
export function BrandGlyph() {
  return (
    <svg viewBox="0 0 24 24" fill="none">
      <path
        d="M6 19L12 6L18 19"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path d="M8.5 14H15.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
