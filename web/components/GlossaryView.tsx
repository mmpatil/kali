'use client';

import { useState } from 'react';
import type { Citation, GlossaryTerm } from '@/lib/api';
import { CiteChip, Markdown } from './Markdown';

export type GlossaryState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; terms: GlossaryTerm[] };

const KINDS = [
  { id: 'all', label: 'All' },
  { id: 'term', label: 'Terms' },
  { id: 'acronym', label: 'Acronyms' },
  { id: 'symbol', label: 'Symbols' },
] as const;

/** The paper's vocabulary in one searchable list. The same entries power hover definitions in Read. */
export function GlossaryView({
  state,
  onReload,
  onCite,
}: {
  state: GlossaryState | undefined;
  onReload: (refresh: boolean) => void;
  onCite: (c: Citation) => void;
}) {
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState<(typeof KINDS)[number]['id']>('all');

  if (!state || state.status === 'loading') {
    return <p className="muted empty" aria-live="polite">Collecting the paper's terms and symbols…</p>;
  }
  if (state.status === 'error') {
    return (
      <div className="card empty">
        <p className="error">{state.message}</p>
        <button className="btn" onClick={() => onReload(false)}>Try again</button>
      </div>
    );
  }

  const q = query.trim().toLowerCase();
  const shown = state.terms.filter((t) =>
    (kind === 'all' || t.kind === kind) &&
    (!q || t.term.toLowerCase().includes(q) || t.definition.toLowerCase().includes(q)));

  return (
    <section style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div>
          <h2 style={{ fontSize: 20 }}>Glossary</h2>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            What each term means in this paper. In the Read tab, the same words are underlined; hover one to see its meaning.
          </p>
        </div>
        <button className="btn" onClick={() => onReload(true)}>Regenerate</button>
      </div>

      <div className="row">
        <label htmlFor="term-search" className="small muted">Search</label>
        <input
          id="term-search"
          className="input"
          style={{ maxWidth: 320 }}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Find a term"
        />
        <div className="row" role="group" aria-label="Filter by kind">
          {KINDS.map((k) => (
            <button key={k.id} className="btn toggle" aria-pressed={kind === k.id} onClick={() => setKind(k.id)}>
              {k.label}
            </button>
          ))}
        </div>
      </div>

      {shown.length === 0 ? (
        <p className="muted">Nothing matches.</p>
      ) : (
        <div className="term-grid">
          {shown.map((t) => (
            <div className="card term-card" key={t.term}>
              <div className="label">{t.kind}</div>
              <div style={{ fontWeight: 600, fontSize: 16 }}>
                {t.kind === 'symbol' && t.latex ? <Markdown text={`$${t.latex}$`} /> : t.term}
              </div>
              <div>{t.definition}</div>
              {t.citation && (
                <div><CiteChip citation={t.citation} onCite={onCite} /></div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
