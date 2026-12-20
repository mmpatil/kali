'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Brand } from '@/components/Brand';
import { api, type Health, type Paper } from '@/lib/api';

export default function Library() {
  const [papers, setPapers] = useState<Paper[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [arxiv, setArxiv] = useState('');
  const [over, setOver] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const refresh = useCallback(() => {
    api.papers().then(setPapers).catch((e: Error) => { setPapers([]); setError(e.message); });
  }, []);
  useEffect(refresh, [refresh]);
  useEffect(() => { api.health().then(setHealth).catch(() => { /* the paper list reports the error */ }); }, []);

  async function addFiles(files: FileList | File[]) {
    setError(null);
    for (const file of Array.from(files)) {
      setBusy(`Reading ${file.name}…`);
      try {
        await (health?.hosted_files ? api.uploadHosted(file) : api.upload(file));
      } catch (e) {
        setError(`${file.name}: ${(e as Error).message}`);
      }
    }
    setBusy(null);
    refresh();
  }

  async function addArxiv(e: React.FormEvent) {
    e.preventDefault();
    if (!arxiv.trim()) return;
    setError(null);
    setBusy('Fetching from arXiv…');
    try {
      await api.addArxiv(arxiv.trim());
      setArxiv('');
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(null);
    refresh();
  }

  async function remove(paper: Paper) {
    if (!window.confirm(`Remove "${paper.title}" from your library?`)) return;
    try {
      await api.remove(paper.id);
    } catch (e) {
      setError((e as Error).message);
    }
    refresh();
  }

  return (
    <>
      <header className="topbar">
        <Brand />
      </header>
      <main className="library">
        <div>
          <h1 style={{ fontSize: 32, lineHeight: 1.2 }}>Your papers</h1>
          <p className="muted" style={{ margin: '6px 0 0', fontSize: 16 }}>
            Drop in papers. Each one gets a flow diagram, and all of them are linked in one mindmap.
          </p>
        </div>

        <div
          className={`dropzone${over ? ' over' : ''}`}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); addFiles(e.dataTransfer.files); }}
        >
          <svg aria-hidden="true" width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#4A5361" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 16V4M7 9l5-5 5 5M4 20h16" />
          </svg>
          <div style={{ fontSize: 16, fontWeight: 600 }}>Drag PDFs here</div>
          <input
            ref={fileInput}
            type="file"
            accept="application/pdf"
            multiple
            hidden
            onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ''; }}
          />
          <button className="btn" disabled={!!busy} onClick={() => fileInput.current?.click()}>
            Choose files
          </button>
          <form className="row" onSubmit={addArxiv} style={{ width: '100%', maxWidth: 520 }}>
            <label htmlFor="arxiv" className="small muted">or arXiv link</label>
            <input
              id="arxiv"
              className="input"
              value={arxiv}
              onChange={(e) => setArxiv(e.target.value)}
              placeholder="https://arxiv.org/abs/2006.11239"
            />
            <button className="btn" disabled={!!busy || !arxiv.trim()}>Add</button>
          </form>
          <div aria-live="polite">
            {busy && <span className="muted">{busy}</span>}
            {error && <span className="error">{error}</span>}
          </div>
        </div>

        {health?.public && (
          <p className="notice">
            This is a public demo. Papers you add are stored on the server, so please don&apos;t upload
            anything confidential. Your library is tied to this browser, holds up to {health.max_papers} papers
            of {health.max_pdf_mb} MB each, and AI requests are limited per day.
          </p>
        )}

        {papers === null && <p className="muted">Loading your library…</p>}
        {papers?.length === 0 && !error && (
          <p className="muted">No papers yet. Add your first one above.</p>
        )}
        {!!papers?.length && (
          <>
            <div className="paper-grid">
              {papers.map((p) => (
                <div key={p.id} className="card paper-card">
                  <div style={{ fontWeight: 600, fontSize: 16 }}>{p.title}</div>
                  <div className="muted">
                    {[p.authors, p.year].filter(Boolean).join(' · ') || p.source}
                  </div>
                  <div className="row" style={{ marginTop: 'auto' }}>
                    <span className="tag">{p.n_pages} pages</span>
                    {p.has_flow && <span className="tag ready">Flow diagram ready</span>}
                    <button className="btn" style={{ marginLeft: 'auto' }} onClick={() => remove(p)}>
                      Remove
                    </button>
                  </div>
                </div>
              ))}
            </div>
            <div className="row" style={{ gap: 16 }}>
              <Link href="/workspace" className="btn primary" style={{ minHeight: 48, padding: '0 22px', fontSize: 16 }}>
                Open workspace
              </Link>
              <span className="muted">New papers are linked to the ones already here.</span>
            </div>
          </>
        )}
      </main>
    </>
  );
}
