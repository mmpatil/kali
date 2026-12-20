'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AskPanel, type Entry } from '@/components/AskPanel';
import { Brand } from '@/components/Brand';
import { CompareView } from '@/components/CompareView';
import { ExplainedView } from '@/components/ExplainedView';
import { FlowView } from '@/components/FlowView';
import { GlossaryView, type GlossaryState } from '@/components/GlossaryView';
import { MindmapView } from '@/components/MindmapView';
import type { Tool } from '@/components/Reader';
import { api, type ChatTurn, type Citation, type Cited, type Figure, type Paper } from '@/lib/api';

// pdf.js needs the browser, so the reader is never rendered on the server.
const Reader = dynamic(() => import('@/components/Reader'), {
  ssr: false,
  loading: () => <p className="muted empty">Opening the paper…</p>,
});

type View = 'explained' | 'read' | 'flow' | 'glossary' | 'map' | 'compare';
const NO_TERMS: never[] = [];
const TABS: { id: View; label: string }[] = [
  { id: 'explained', label: 'Explained' },
  { id: 'read', label: 'Read' },
  { id: 'flow', label: 'Flowchart' },
  { id: 'glossary', label: 'Glossary' },
  { id: 'map', label: 'Mindmap' },
  { id: 'compare', label: 'Compare' },
];

export default function Workspace() {
  const [papers, setPapers] = useState<Paper[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [view, setView] = useState<View>('explained');
  const [tool, setTool] = useState<Tool>('text');
  const [jump, setJump] = useState<(Citation & { nonce: number }) | null>(null);
  const [thread, setThread] = useState<Entry[]>([]);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [glossaries, setGlossaries] = useState<Record<string, GlossaryState>>({});
  const nextId = useRef(1);

  useEffect(() => {
    api.papers()
      .then((list) => { setPapers(list); setActiveId((id) => id ?? list[0]?.id ?? null); })
      .catch((e: Error) => { setPapers([]); setLoadError(e.message); });
  }, []);

  useEffect(() => {
    setSuggestions([]);
    if (!activeId) return;
    let current = true;
    api.questions(activeId)
      .then((r) => { if (current) setSuggestions(r.questions); })
      .catch(() => { /* suggestions are optional */ });
    return () => { current = false; };
  }, [activeId]);

  const loadGlossary = useCallback((paperId: string, refresh: boolean) => {
    setGlossaries((g) => ({ ...g, [paperId]: { status: 'loading' } }));
    api.glossary(paperId, refresh)
      .then((r) => setGlossaries((g) => ({ ...g, [paperId]: { status: 'ready', terms: r.terms } })))
      .catch((e: Error) => setGlossaries((g) => ({ ...g, [paperId]: { status: 'error', message: e.message } })));
  }, []);

  // The glossary powers hover definitions in Read, so fetch it the first time either tab opens.
  useEffect(() => {
    if (activeId && (view === 'read' || view === 'glossary') && !glossaries[activeId]) {
      loadGlossary(activeId, false);
    }
  }, [activeId, view, glossaries, loadGlossary]);

  const onCite = useCallback((c: Citation) => {
    setActiveId(c.paper_id);
    setView('read');
    setJump({ ...c, nonce: Date.now() });
  }, []);

  const onShowFigure = useCallback((f: Figure) => {
    onCite({ id: -1, paper_id: f.paper_id, paper_title: '', page: f.page, section: '', snippet: f.caption, bbox: f.bbox });
  }, [onCite]);

  /** Add a pending entry, then fill it in when the request settles. */
  const run = useCallback((entry: Omit<Entry, 'id' | 'text' | 'citations'>, request: Promise<Cited>) => {
    const id = nextId.current++;
    setThread((t) => [...t, { ...entry, id, text: '', citations: [], pending: true }]);
    setBusy(true);
    request
      .then((r) => setThread((t) => t.map((e) => (e.id === id ? { ...e, ...r, pending: false } : e))))
      .catch((err: Error) =>
        setThread((t) => t.map((e) => (e.id === id ? { ...e, text: err.message, pending: false, failed: true } : e))))
      .finally(() => setBusy(false));
  }, []);

  const ask = useCallback((question: string) => {
    if (!papers?.length) return;
    const history: ChatTurn[] = thread
      .filter((e) => !e.pending && !e.failed && e.kind !== 'explain')
      .map((e) => ({ role: e.kind as 'user' | 'assistant', text: e.text }));
    setThread((t) => [...t, { id: nextId.current++, kind: 'user', text: question, citations: [] }]);
    run({ kind: 'assistant' }, api.chat(papers.map((p) => p.id), question, history));
  }, [papers, thread, run]);

  if (papers === null) return <p className="muted empty">Loading your workspace…</p>;

  const active = papers.find((p) => p.id === activeId) ?? null;
  const glossary = active ? glossaries[active.id] : undefined;
  const terms = glossary?.status === 'ready' ? glossary.terms : NO_TERMS;
  const ids = papers.map((p) => p.id);

  return (
    <>
      <header className="topbar">
        <Brand />
        <Link href="/" className="btn">Add papers</Link>
      </header>

      {!active ? (
        <div className="empty">
          {loadError ? <p className="error">{loadError}</p> : <p className="muted">Your workspace is empty.</p>}
          <Link href="/" className="btn primary">Add your first paper</Link>
        </div>
      ) : (
        <div className="workspace">
          <nav className="sidebar" aria-label="Papers in this workspace">
            <div className="label" style={{ marginBottom: 2 }}>Papers in this workspace</div>
            {papers.map((p) => (
              <button
                key={p.id}
                className="paper-btn"
                aria-pressed={p.id === activeId}
                onClick={() => { setActiveId(p.id); setJump(null); }}
              >
                <div style={{ fontWeight: 600 }}>{p.title}</div>
                <div className="muted small">{[p.authors, p.year].filter(Boolean).join(' · ') || p.source}</div>
              </button>
            ))}
            <p className="muted small" style={{ margin: '8px 0 0' }}>
              Papers here are linked automatically. Shared ideas appear in the Mindmap.
            </p>
          </nav>

          <main className="main">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div className="tabs" role="group" aria-label="View">
                {TABS.map((t) => (
                  <button key={t.id} className="tab" aria-pressed={view === t.id} onClick={() => setView(t.id)}>
                    {t.label}
                  </button>
                ))}
              </div>
              {view === 'read' && (
                <div className="row" role="group" aria-label="Selection tool">
                  <button className="btn toggle" aria-pressed={tool === 'text'} onClick={() => setTool('text')}>
                    Select text
                  </button>
                  <button className="btn toggle" aria-pressed={tool === 'clip'} onClick={() => setTool('clip')}>
                    Clip region
                  </button>
                </div>
              )}
            </div>

            {view === 'read' && (
              <>
                {tool === 'text' && terms.length > 0 && (
                  <p className="muted small" style={{ margin: 0 }}>
                    Underlined words have definitions. Hover one to see what it means in this paper.
                  </p>
                )}
                {tool === 'clip' && (
                  <p className="muted small" style={{ margin: 0 }}>
                    Drag a box around a figure, diagram, table or equation.
                  </p>
                )}
                <Reader
                  key={active.id}
                  paperId={active.id}
                  pdfUrl={api.pdfUrl(active)}
                  tool={tool}
                  jump={jump}
                  terms={terms}
                  onExplain={(text, page) =>
                    run(
                      { kind: 'explain', title: `Selected on page ${page}`, quote: text.length > 220 ? `${text.slice(0, 220)}…` : text },
                      api.explain(active.id, text, page),
                    )}
                  onAsk={(text) => setDraft(`About "${text.length > 160 ? `${text.slice(0, 160)}…` : text}": `)}
                  onClip={(image, page) =>
                    run({ kind: 'explain', title: `Clipped from page ${page}`, image }, api.clip(active.id, page, image))}
                />
              </>
            )}
            {view === 'explained' && (
              <ExplainedView
                key={active.id}
                paperId={active.id}
                onCite={onCite}
                onShowFigure={onShowFigure}
                onExplainFigure={(f) =>
                  run(
                    { kind: 'explain', title: `${f.label}, page ${f.page}`, image: api.imageUrl(f.image) },
                    api.explainFigure(active.id, f.id),
                  )}
              />
            )}
            {view === 'flow' && <FlowView key={active.id} paperId={active.id} onCite={onCite} />}
            {view === 'glossary' && (
              <GlossaryView
                key={active.id}
                state={glossary}
                onReload={(refresh) => loadGlossary(active.id, refresh)}
                onCite={onCite}
              />
            )}
            {view === 'map' && <MindmapView paperIds={ids} onCite={onCite} />}
            {view === 'compare' && <CompareView paperIds={ids} onCite={onCite} />}
          </main>

          <AskPanel
            thread={thread}
            suggestions={suggestions}
            draft={draft}
            setDraft={setDraft}
            busy={busy}
            onAsk={ask}
            onCite={onCite}
          />
        </div>
      )}
    </>
  );
}
