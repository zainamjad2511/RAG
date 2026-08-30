export function StatusLine({ label }: { label: string }) {
  return (
    <div className="status-line">
      <span className="dot" />
      <span>{label}</span>
    </div>
  );
}
