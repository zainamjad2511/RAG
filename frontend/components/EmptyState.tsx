"use client";

import { useState } from "react";
import { BrandGlyph } from "./BrandGlyph";
import { Composer } from "./Composer";

export function EmptyState({ onSubmit }: { onSubmit: (query: string) => void }) {
  const [value, setValue] = useState("");

  return (
    <>
      <div className="empty-state">
        <div className="empty-glyph">
          <BrandGlyph />
        </div>
        <div className="empty-heading">How can Aura assist you?</div>
        <div className="empty-sub">Query your enterprise knowledge base securely.</div>
      </div>
      <Composer
        value={value}
        onChange={setValue}
        onSubmit={() => {
          onSubmit(value);
          setValue("");
        }}
        isSending={false}
        hint="Aura uses RAG to answer from your documents. Verify details using the citations provided."
      />
    </>
  );
}
