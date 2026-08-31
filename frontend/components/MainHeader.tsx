interface MainHeaderProps {
  title: string;
  subtitle: string;
  /** Omit to render the header with no action button (e.g. RequestsView, which has nothing to upload). */
  onUploadClick?: () => void;
}

// Shared by ChatView, DocumentsView, and RequestsView - the prototype
// duplicated this bar identically across views' markup, so here it's one
// component instead.
export function MainHeader({ title, subtitle, onUploadClick }: MainHeaderProps) {
  return (
    <div className="main-header">
      <div>
        <div className="conv-title">{title}</div>
        <div className="conv-subtitle">{subtitle}</div>
      </div>
      {onUploadClick && (
        <button className="upload-btn" onClick={onUploadClick}>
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
          Upload Data
        </button>
      )}
    </div>
  );
}
