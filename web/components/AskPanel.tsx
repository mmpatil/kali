'use client';

import { useEffect, useRef, useState } from 'react';
import type { Citation } from '@/lib/api';
import { Markdown } from './Markdown';

export type Entry = {
  id: number;
  kind: 'user' | 'assistant' | 'explain';
  title?: string;
  quote?: string;
  image?: string;
  text: string;
  citations: Citation[];
  pending?: boolean;
  failed?: boolean;
};

export function AskPanel({
  thread,
  suggestions,
  draft,
  setDraft,
  busy,
  onAsk,
  onCite,
}: {
  thread: Entry[];
  suggestions: string[];
  draft: string;
  setDraft: (v: string) => void;
  busy: boolean;
  onAsk: (question: string) => void;
  onCite: (c: Citation) => void;
}) {
  const end = useRef<HTMLDivElement>(null);
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  useEffect(() => {
    if (mounted && thread.length) end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [thread, mounted]);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const q = draft.trim();
    if (!q || busy) return;
    setDraft('');
    onAsk(q);
  }

  return (
    <aside className="ask" aria-label="Ask about these papers">
      <h2 style={{ fontSize: 17 }}>Ask</h2>

      <div className="thread" aria-live="polite">
        {thread.length === 0 && (
          <p className="muted">
            Select text in the paper to get an explanation, or ask a question below.
            Every answer links to the passage it came from.
          </p>
        )}
        {thread.map((entry) =>
          entry.kind === 'user' ? (
            <div key={entry.id} className="bubble">{entry.text}</div>
          ) : entry.kind === 'explain' ? (
            <div key={entry.id} className="explain-card">
              <div className="label">{entry.title}</div>
              {entry.quote && <div className="quote">{entry.quote}</div>}
              {entry.image && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={entry.image} alt="The clipped region" style={{ maxWidth: '100%', margin: '6px 0', border: '1px solid var(--mark)' }} />
              )}
              {entry.pending ? (
                <p className="muted" style={{ margin: '6px 0 0' }}>Working on it…</p>
              ) : (
                <div className={entry.failed ? 'error' : undefined} style={{ marginTop: 6 }}>
                  <Markdown text={entry.text} citations={entry.citations} onCite={onCite} />
                </div>
              )}
            </div>
          ) : (
            <div key={entry.id} className={entry.failed ? 'error' : undefined}>
              {entry.pending ? (
                <p className="muted" style={{ margin: 0 }}>Reading the papers…</p>
              ) : (
                <Markdown text={entry.text} citations={entry.citations} onCite={onCite} />
              )}
            </div>
          ),
        )}
        <div ref={end} />
      </div>

      {suggestions.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div className="label">Suggested for this paper</div>
          {suggestions.map((q) => (
            <button key={q} className="suggestion" disabled={busy} onClick={() => onAsk(q)}>
              {q}
            </button>
          ))}
        </div>
      )}

      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <label htmlFor="ask" style={{ fontWeight: 600 }}>Ask about these papers</label>
        <div className="row" style={{ flexWrap: 'nowrap' }}>
          <input
            id="ask"
            className="input"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="e.g. How do the two losses differ?"
          />
          <button className="btn primary" disabled={busy || !draft.trim()}>Ask</button>
        </div>
      </form>
    </aside>
  );
}
