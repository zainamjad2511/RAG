export function MessageBubble({ content }: { content: string }) {
  return (
    <div className="msg-user">
      <div className="bubble">{content}</div>
    </div>
  );
}
