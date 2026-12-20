'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/AnnotationLayer.css';
import 'react-pdf/dist/Page/TextLayer.css';
import type { Citation, GlossaryTerm } from '@/lib/api';

// Copied into public/ by scripts/copy-pdf-worker.mjs on npm install.
pdfjs.GlobalWorkerOptions.workerSrc = '/pdf.worker.min.mjs';

export type Tool = 'text' | 'clip';
type Selection = { text: string; page: number; x: number; y: number };
type Box = { page: number; x: number; y: number; w: number; h: number };
type Tip = { entry: GlossaryTerm; x: number; y: number };

const escapeHtml = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const escapeRegex = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/**
 * Builds one regex that finds every glossary term in the PDF's text.
 * Acronyms match exactly as written; other terms also match in lower case and
 * with a capital first letter. Matches must stand alone, not sit inside a longer word.
 */
function buildMatcher(terms: GlossaryTerm[]) {
  const lookup = new Map<string, GlossaryTerm>();
  for (const t of terms) {
    const forms = t.kind === 'acronym'
      ? [t.term]
      : [t.term, t.term.toLowerCase(), t.term.charAt(0).toUpperCase() + t.term.slice(1)];
    for (const form of forms) if (!lookup.has(form)) lookup.set(form, t);
  }
  if (!lookup.size) return null;
  const forms = [...lookup.keys()].sort((a, b) => b.length - a.length).map(escapeRegex);
  return { lookup, regex: new RegExp(`(?<![A-Za-z0-9])(?:${forms.join('|')})(?![A-Za-z0-9])`, 'g') };
}

export default function Reader({
  paperId,
  pdfUrl,
  tool,
  jump,
  terms,
  onExplain,
  onAsk,
  onClip,
}: {
  paperId: string;
  pdfUrl: string;
  tool: Tool;
  jump: (Citation & { nonce: number }) | null;
  terms: GlossaryTerm[];
  onExplain: (text: string, page: number) => void;
  onAsk: (text: string) => void;
  onClip: (dataUrl: string, page: number) => void;
}) {
  const outer = useRef<HTMLDivElement>(null);
  const pageRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const [width, setWidth] = useState(760);
  const [numPages, setNumPages] = useState(0);
  const [origWidth, setOrigWidth] = useState<Record<number, number>>({});
  const [selection, setSelection] = useState<Selection | null>(null);
  const [box, setBox] = useState<Box | null>(null);
  const drag = useRef<{ page: number; x: number; y: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [tip, setTip] = useState<Tip | null>(null);

  // Underline glossary terms in the PDF's text layer so they can be hovered.
  const matcher = useMemo(() => buildMatcher(terms), [terms]);
  const renderText = useCallback(({ str }: { str: string }) => {
    if (!matcher) return escapeHtml(str);
    let out = '';
    let last = 0;
    for (const m of str.matchAll(matcher.regex)) {
      out += escapeHtml(str.slice(last, m.index));
      out += `<mark class="term" data-term="${escapeHtml(m[0])}">${escapeHtml(m[0])}</mark>`;
      last = m.index + m[0].length;
    }
    return out + escapeHtml(str.slice(last));
  }, [matcher]);

  const showTip = useCallback((target: EventTarget) => {
    const mark = target instanceof Element ? target.closest('mark[data-term]') : null;
    const entry = mark && matcher?.lookup.get(mark.getAttribute('data-term') ?? '');
    if (!mark || !entry || !outer.current) return;
    const rect = mark.getBoundingClientRect();
    const base = outer.current.getBoundingClientRect();
    setTip({
      entry,
      x: Math.max(0, Math.min(rect.left - base.left, base.width - 340)),
      y: rect.bottom - base.top + 6,
    });
  }, [matcher]);

  // Fit pages to the column.
  useEffect(() => {
    const el = outer.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setWidth(Math.max(320, Math.min(860, el.clientWidth))));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (tool === 'text') setBox(null);
    else setSelection(null);
  }, [tool]);

  // Scroll to a cited passage.
  useEffect(() => {
    if (!jump || jump.paper_id !== paperId || !numPages) return;
    pageRefs.current[jump.page]?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [jump, paperId, numPages]);

  const onMouseUp = useCallback(() => {
    if (tool !== 'text') return;
    const sel = window.getSelection();
    const text = sel?.toString().trim() ?? '';
    if (!sel || text.length < 2 || !outer.current) {
      setSelection(null);
      return;
    }
    const anchor = sel.anchorNode instanceof Element ? sel.anchorNode : sel.anchorNode?.parentElement;
    const pageEl = anchor?.closest('[data-page]');
    if (!pageEl) return;
    const rect = sel.getRangeAt(0).getBoundingClientRect();
    const base = outer.current.getBoundingClientRect();
    setSelection({
      text,
      page: Number(pageEl.getAttribute('data-page')),
      x: Math.max(0, Math.min(rect.left - base.left, base.width - 260)),
      y: rect.bottom - base.top + 6,
    });
  }, [tool]);

  function point(e: React.PointerEvent<HTMLDivElement>) {
    const r = e.currentTarget.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  function clipImage(b: Box): string | null {
    const canvas = pageRefs.current[b.page]?.querySelector('canvas');
    if (!canvas) return null;
    const ratio = canvas.width / canvas.clientWidth;
    const out = document.createElement('canvas');
    out.width = Math.round(b.w * ratio);
    out.height = Math.round(b.h * ratio);
    out.getContext('2d')?.drawImage(canvas, b.x * ratio, b.y * ratio, out.width, out.height, 0, 0, out.width, out.height);
    return out.toDataURL('image/png');
  }

  return (
    <div
      className="reader"
      ref={outer}
      onMouseUp={onMouseUp}
      onMouseOver={(e) => showTip(e.target)}
      onClick={(e) => showTip(e.target)}
      onMouseOut={(e) => { if (e.target instanceof Element && e.target.closest('mark[data-term]')) setTip(null); }}
    >
      <Document
        file={pdfUrl}
        onLoadSuccess={(doc) => setNumPages(doc.numPages)}
        loading={<p className="muted empty">Opening the paper…</p>}
        error={<p className="error empty">This PDF could not be displayed.</p>}
      >
        {Array.from({ length: numPages }, (_, i) => i + 1).map((n) => {
          const scale = origWidth[n] ? width / origWidth[n] : 0;
          const mark = jump && jump.paper_id === paperId && jump.page === n && scale ? jump.bbox : null;
          return (
            <div
              key={n}
              className="page-wrap"
              data-page={n}
              ref={(el) => { pageRefs.current[n] = el; }}
            >
              <Page
                pageNumber={n}
                width={width}
                customTextRenderer={matcher ? renderText : undefined}
                onLoadSuccess={(page) => setOrigWidth((w) => ({ ...w, [n]: page.originalWidth }))}
              />
              {mark && (
                <div
                  className="jump-mark"
                  style={{
                    left: mark[0] * scale - 4,
                    top: mark[1] * scale - 4,
                    width: (mark[2] - mark[0]) * scale + 8,
                    height: (mark[3] - mark[1]) * scale + 8,
                  }}
                />
              )}
              {tool === 'clip' && (
                <div
                  className="clip-layer"
                  aria-label={`Drag to clip a region of page ${n}`}
                  onPointerDown={(e) => {
                    const p = point(e);
                    drag.current = { page: n, ...p };
                    setDragging(true);
                    e.currentTarget.setPointerCapture(e.pointerId);
                    setBox({ page: n, x: p.x, y: p.y, w: 0, h: 0 });
                  }}
                  onPointerMove={(e) => {
                    const start = drag.current;
                    if (!start || start.page !== n) return;
                    const p = point(e);
                    setBox({
                      page: n,
                      x: Math.min(start.x, p.x),
                      y: Math.min(start.y, p.y),
                      w: Math.abs(p.x - start.x),
                      h: Math.abs(p.y - start.y),
                    });
                  }}
                  onPointerUp={() => {
                    drag.current = null;
                    setDragging(false);
                    setBox((b) => (b && b.w > 12 && b.h > 12 ? b : null));
                  }}
                >
                  {box && box.page === n && (
                    <div className="clip-box" style={{ left: box.x, top: box.y, width: box.w, height: box.h }} />
                  )}
                </div>
              )}
              {box && box.page === n && !dragging && (
                <div className="float-bar" style={{ left: Math.max(0, box.x), top: box.y + box.h + 8 }}>
                  <button
                    className="btn dark"
                    onClick={() => {
                      const image = clipImage(box);
                      if (image) onClip(image, n);
                      setBox(null);
                    }}
                  >
                    Explain this region
                  </button>
                  <button className="btn" onClick={() => setBox(null)}>Cancel</button>
                </div>
              )}
            </div>
          );
        })}
      </Document>

      {tip && !selection && (
        <div className="term-tip" role="tooltip" style={{ left: tip.x, top: tip.y }}>
          <div className="label">{tip.entry.kind}</div>
          <strong>{tip.entry.term}</strong>
          <div>{tip.entry.definition}</div>
        </div>
      )}

      {selection && (
        <div className="float-bar" style={{ left: selection.x, top: selection.y }} onMouseUp={(e) => e.stopPropagation()}>
          <button
            className="btn dark"
            onClick={() => { onExplain(selection.text, selection.page); setSelection(null); }}
          >
            Explain this
          </button>
          <button className="btn" onClick={() => { onAsk(selection.text); setSelection(null); }}>
            Ask about it
          </button>
        </div>
      )}
    </div>
  );
}
