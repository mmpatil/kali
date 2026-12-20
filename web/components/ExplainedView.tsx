'use client';

import { useCallback, useEffect, useState } from 'react';
import { api, type Citation, type Explained, type Figure, type Prerequisite } from '@/lib/api';
import { CiteChip, Markdown } from './Markdown';

function FigureCard({
  figure,
  onShow,
  onExplain,
}: {
  figure: Figure;
  onShow: (f: Figure) => void;
  onExplain: (f: Figure) => void;
}) {
  return (
    <figure className="figure">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={api.imageUrl(figure.image)} alt={figure.caption} loading="lazy" />
      <figcaption>
        {figure.note && (
          <div className="fig-note">
            <strong>What to look at:</strong> {figure.note}
          </div>
        )}
        <div className="muted small">{figure.caption}</div>
        <div className="row">
          <button className="btn" onClick={() => onExplain(figure)}>Explain this {figure.kind} in depth</button>
          <button className="btn" onClick={() => onShow(figure)}>Show in paper (p.{figure.page})</button>
        </div>
      </figcaption>
    </figure>
  );
}

/**
 * The background the paper assumes, with a short primer for each concept.
 * Loads on its own so it never holds up the walkthrough below it.
 */
function BeforeYouRead({ paperId, onCite }: { paperId: string; onCite: (c: Citation) => void }) {
  const [concepts, setConcepts] = useState<Prerequisite[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback((refresh: boolean) => {
    setConcepts(null);
    setError(null);
    api.prerequisites(paperId, refresh).then((r) => setConcepts(r.concepts)).catch((e: Error) => setError(e.message));
  }, [paperId]);
  useEffect(() => load(false), [load]);

  return (
    <details className="card before" open>
      <summary>
        <span style={{ fontWeight: 600, fontSize: 17 }}>Before you read</span>
        <span className="muted"> · what this paper assumes you know</span>
      </summary>
      {error && (
        <p className="error" style={{ margin: '12px 0 0' }}>
          {error} <button className="btn" onClick={() => load(false)}>Try again</button>
        </p>
      )}
      {!error && !concepts && (
        <p className="muted" style={{ margin: '12px 0 0' }} aria-live="polite">Working out the background you need…</p>
      )}
      {concepts && (
        <>
          <ol className="concepts">
            {concepts.map((c, i) => (
              <li key={i}>
                <div style={{ fontWeight: 600, fontSize: 16 }}>{c.name}</div>
                <Markdown text={c.primer} />
                {c.why && (
                  <div className="muted" style={{ marginTop: 6 }}>
                    <strong>Why it matters here:</strong> {c.why}{' '}
                    {c.citation && <CiteChip citation={c.citation} onCite={onCite} />}
                  </div>
                )}
                {c.check && <div className="self-check"><strong>Check yourself:</strong> {c.check}</div>}
              </li>
            ))}
          </ol>
          <p className="muted small" style={{ margin: '12px 0 0' }}>
            These primers are general background from the AI, not taken from the paper. The chips show where the paper relies on each idea.
          </p>
        </>
      )}
    </details>
  );
}

/** A guided walkthrough of the paper, built around the paper's own figures. */
export function ExplainedView({
  paperId,
  onCite,
  onShowFigure,
  onExplainFigure,
}: {
  paperId: string;
  onCite: (c: Citation) => void;
  onShowFigure: (f: Figure) => void;
  onExplainFigure: (f: Figure) => void;
}) {
  const [data, setData] = useState<Explained | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback((refresh: boolean) => {
    setData(null);
    setError(null);
    api.explained(paperId, refresh).then(setData).catch((e: Error) => setError(e.message));
  }, [paperId]);
  useEffect(() => load(false), [load]);

  if (error) {
    return (
      <section className="explained">
        <BeforeYouRead paperId={paperId} onCite={onCite} />
        <div className="card empty">
          <p className="error">{error}</p>
          <button className="btn" onClick={() => load(false)}>Try again</button>
        </div>
      </section>
    );
  }
  if (!data) {
    return (
      <section className="explained">
        <BeforeYouRead paperId={paperId} onCite={onCite} />
        <p className="muted empty" aria-live="polite">
          Reading the paper and its figures. The first time takes up to a minute…
        </p>
      </section>
    );
  }

  return (
    <section className="explained">
      <BeforeYouRead paperId={paperId} onCite={onCite} />
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h2 style={{ fontSize: 20 }}>The paper, explained</h2>
        <button className="btn" onClick={() => load(true)}>Regenerate</button>
      </div>

      {data.tldr && <div className="tldr">{data.tldr}</div>}

      {data.key_points.length > 0 && (
        <div className="card">
          <h3 style={{ fontSize: 17, marginBottom: 10 }}>Key points</h3>
          <ul className="points">
            {data.key_points.map((p, i) => (
              <li key={i}>
                {p.text} {p.citation && <CiteChip citation={p.citation} onCite={onCite} />}
              </li>
            ))}
          </ul>
        </div>
      )}

      {data.sections.map((sec, i) => (
        <div className="card" key={i}>
          <div className="label" style={{ marginBottom: 4 }}>Part {i + 1} of {data.sections.length}</div>
          <h3 style={{ fontSize: 19, marginBottom: 8 }}>{sec.heading}</h3>
          <div className="section-body">
            <Markdown text={sec.text} citations={sec.citations} onCite={onCite} />
          </div>
          {sec.figures.map((f) => (
            <FigureCard key={f.id} figure={f} onShow={onShowFigure} onExplain={onExplainFigure} />
          ))}
        </div>
      ))}

      {data.other_figures.length > 0 && (
        <div className="card">
          <h3 style={{ fontSize: 17 }}>Other figures and tables in the paper</h3>
          <div className="fig-grid">
            {data.other_figures.map((f) => (
              <FigureCard key={f.id} figure={f} onShow={onShowFigure} onExplain={onExplainFigure} />
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
