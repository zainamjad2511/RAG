"use client";

import { useState } from "react";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// Mirrors the `Source` model in app/api/chat.py. Every field is nullable
// there, so treat them as optional here rather than assuming they're set.
type Source = {
  source_filename: string | null;
  doc_title: string | null;
  page_no: number | null;
};

type ChatResponse = {
  answer: string;
  sources: Source[];
  session_id: string;
};

function describeSource(s: Source): string {
  const name = s.doc_title ?? s.source_filename ?? "Unknown source";
  // page_no is -1 when the chunker couldn't determine a page.
  return s.page_no != null && s.page_no > 0 ? `${name} · page ${s.page_no}` : name;
}

export default function Home() {
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ChatResponse | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim() || loading) return;

    setLoading(true);
    setError(null);
    setResult(null);

    try {
      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
      });
      if (!res.ok) throw new Error(`Request failed: ${res.status}`);
      const data: ChatResponse = await res.json();
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col items-center bg-zinc-50 px-4 py-12 font-sans dark:bg-black">
      <main className="flex w-full max-w-2xl flex-col gap-6">
        <h1 className="text-2xl font-semibold text-black dark:text-zinc-50">
          Agentic RAG — Document Q&A
        </h1>

        <form onSubmit={handleSubmit} className="flex gap-2">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask a question about your documents..."
            className="flex-1 rounded border border-zinc-300 bg-white px-4 py-2 text-black dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-50"
          />
          <button
            type="submit"
            disabled={loading}
            className="rounded bg-black px-4 py-2 text-white disabled:opacity-50 dark:bg-white dark:text-black"
          >
            {loading ? "Asking..." : "Ask"}
          </button>
        </form>

        {error && <p className="text-red-600 dark:text-red-400">{error}</p>}

        {result && (
          <div className="flex flex-col gap-4 rounded border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
            <p className="whitespace-pre-wrap text-black dark:text-zinc-50">
              {result.answer}
            </p>

            {result.sources.length > 0 && (
              <div className="flex flex-col gap-1 border-t border-zinc-200 pt-3 text-sm text-zinc-500 dark:border-zinc-800 dark:text-zinc-400">
                <span className="font-medium">Sources</span>
                {result.sources.map((s, i) => (
                  <span key={i}>{describeSource(s)}</span>
                ))}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
