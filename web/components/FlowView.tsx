'use client';

import { Background, Controls, MarkerType, Position, ReactFlow, type Edge, type Node } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, type Citation, type Flow, type SubSteps } from '@/lib/api';
import { CiteChip, Markdown } from './Markdown';

const COL = 270;
const ROW = 140;
const STEP_MS = 1800;
const KIND_LABEL = { input: 'Input', step: 'Step', decision: 'Decision', output: 'Result' } as const;

/**
 * Layered top-down layout. Edges that point back to an earlier node (loops)
 * are found first and ignored when assigning layers, so a training loop does
 * not stretch the chart.
 */
function arrange(flow: Flow) {
  const ids = flow.nodes.map((n) => n.id);
  const out = new Map<string, string[]>(ids.map((id) => [id, []]));
  flow.edges.forEach((e) => out.get(e.from)?.push(e.to));

  const back = new Set<string>();
  const state = new Map<string, 'open' | 'done'>();
  const visit = (id: string) => {
    state.set(id, 'open');
    for (const to of out.get(id) ?? []) {
      if (state.get(to) === 'open') back.add(`${id}>${to}`);
      else if (!state.has(to)) visit(to);
    }
    state.set(id, 'done');
  };
  ids.forEach((id) => { if (!state.has(id)) visit(id); });

  const layer = new Map<string, number>(ids.map((id) => [id, 0]));
  for (let pass = 0; pass < ids.length; pass++) {
    let changed = false;
    for (const e of flow.edges) {
      if (back.has(`${e.from}>${e.to}`)) continue;
      const want = (layer.get(e.from) ?? 0) + 1;
      if (want > (layer.get(e.to) ?? 0)) { layer.set(e.to, want); changed = true; }
    }
    if (!changed) break;
  }

  const rows = new Map<number, string[]>();
  ids.forEach((id) => {
    const l = layer.get(id) ?? 0;
    rows.set(l, [...(rows.get(l) ?? []), id]);
  });
  const position = new Map<string, { x: number; y: number }>();
  rows.forEach((row, l) => row.forEach((id, i) => {
    position.set(id, { x: (i - (row.length - 1) / 2) * COL, y: l * ROW });
  }));
  // The order the animation walks through: top to bottom, left to right.
  const order = [...ids].sort((a, b) =>
    (layer.get(a)! - layer.get(b)!) || (position.get(a)!.x - position.get(b)!.x));
  return { position, back, order };
}

export function FlowView({ paperId, onCite }: { paperId: string; onCite: (c: Citation) => void }) {
  const [flow, setFlow] = useState<Flow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [detail, setDetail] = useState<Record<string, SubSteps | 'loading' | string>>({});

  const load = useCallback((refresh: boolean) => {
    setFlow(null);
    setError(null);
    setSelected(null);
    setPlaying(false);
    setDetail({});
    api.flow(paperId, refresh)
      .then((f) => { setFlow(f); setSelected(f.nodes[0]?.id ?? null); })
      .catch((e: Error) => setError(e.message));
  }, [paperId]);
  useEffect(() => load(false), [load]);

  const arranged = useMemo(() => (flow ? arrange(flow) : null), [flow]);

  // Step-through animation: move the highlight along the chart.
  useEffect(() => {
    if (!playing || !arranged) return;
    const timer = setInterval(() => {
      setSelected((current) => {
        const i = arranged.order.indexOf(current ?? '');
        if (i >= arranged.order.length - 1) { setPlaying(false); return current; }
        return arranged.order[i + 1];
      });
    }, STEP_MS);
    return () => clearInterval(timer);
  }, [playing, arranged]);

  const graph = useMemo(() => {
    if (!flow || !arranged) return null;
    const nodes: Node[] = flow.nodes.map((n, i) => {
      const active = n.id === selected;
      const decision = n.kind === 'decision';
      const terminal = n.kind === 'input' || n.kind === 'output';
      return {
        id: n.id,
        position: arranged.position.get(n.id)!,
        sourcePosition: Position.Bottom,
        targetPosition: Position.Top,
        data: {
          label: (
            <div>
              <div className="node-kind">{arranged.order.indexOf(n.id) + 1} · {KIND_LABEL[n.kind]}</div>
              <div style={{ fontWeight: 600 }}>{n.title}</div>
            </div>
          ),
        },
        ariaLabel: `Step ${i + 1}: ${n.title}`,
        style: {
          width: 220,
          padding: 10,
          textAlign: 'left' as const,
          color: '#14181F',
          borderRadius: terminal ? 999 : 10,
          background: active ? '#EEF0FD' : decision ? '#FFF1E3' : '#FFFFFF',
          border: `${active ? 3 : decision ? 2 : 1}px ${decision ? 'dashed' : 'solid'} ${active ? '#3B4BDB' : decision ? '#C2560C' : '#8A93A0'}`,
          boxShadow: active ? '0 6px 20px rgba(59, 75, 219, 0.25)' : 'none',
          paddingLeft: terminal ? 22 : 10,
        },
      };
    });
    const edges: Edge[] = flow.edges.map((e) => {
      const into = e.to === selected;
      const loop = arranged.back.has(`${e.from}>${e.to}`);
      return {
        id: `${e.from}>${e.to}`,
        source: e.from,
        target: e.to,
        label: e.label || (loop ? 'repeat' : undefined),
        type: 'smoothstep',
        animated: into && playing,
        markerEnd: { type: MarkerType.ArrowClosed, color: into ? '#3B4BDB' : '#6B7482' },
        style: {
          stroke: into ? '#3B4BDB' : '#6B7482',
          strokeWidth: into ? 3 : 1.5,
          strokeDasharray: loop ? '6 4' : undefined,
        },
      };
    });
    return { nodes, edges };
  }, [flow, arranged, selected, playing]);

  if (error) {
    return (
      <div className="card empty">
        <p className="error">{error}</p>
        <button className="btn" onClick={() => load(false)}>Try again</button>
      </div>
    );
  }
  if (!flow || !graph || !arranged) {
    return <p className="muted empty" aria-live="polite">Drawing the flowchart…</p>;
  }

  const node = flow.nodes.find((n) => n.id === selected) ?? flow.nodes[0];
  const sub = detail[node.id];
  const at = arranged.order.indexOf(node.id);
  const go = (delta: number) => {
    setPlaying(false);
    setSelected(arranged.order[Math.max(0, Math.min(arranged.order.length - 1, at + delta))]);
  };

  function play() {
    if (playing) { setPlaying(false); return; }
    if (at >= arranged!.order.length - 1) setSelected(arranged!.order[0]);
    setPlaying(true);
  }

  function expand() {
    setDetail((d) => ({ ...d, [node.id]: 'loading' }));
    api.expand(paperId, node.title, node.detail)
      .then((f) => setDetail((d) => ({ ...d, [node.id]: f })))
      .catch((e: Error) => setDetail((d) => ({ ...d, [node.id]: e.message })));
  }

  const math = (m: string) => `$$${m.replace(/^\$+|\$+$/g, '')}$$`;

  return (
    <section style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div>
          <h2 style={{ fontSize: 20 }}>{flow.title}</h2>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            Press Play to walk through it, or select any box. Dashed boxes are decisions; dashed arrows are loops.
          </p>
        </div>
        <div className="row">
          <button className="btn" onClick={() => go(-1)} disabled={at === 0}>Back</button>
          <button className="btn primary" onClick={play} aria-pressed={playing}>
            {playing ? 'Pause' : 'Play'}
          </button>
          <button className="btn" onClick={() => go(1)} disabled={at === arranged.order.length - 1}>Next</button>
          <button className="btn" onClick={() => load(true)}>Regenerate</button>
        </div>
      </div>

      <div className="chart-box">
        <ReactFlow
          nodes={graph.nodes}
          edges={graph.edges}
          fitView
          fitViewOptions={{ padding: 0.1, maxZoom: 1.1 }}
          nodesConnectable={false}
          onNodeClick={(_e, n) => { setPlaying(false); setSelected(n.id); }}
        >
          <Background />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>

      <div className="card" aria-live="polite">
        <div className="label" style={{ marginBottom: 4 }}>
          {at + 1} of {arranged.order.length} · {KIND_LABEL[node.kind]}
        </div>
        <h3 style={{ fontSize: 17, marginBottom: 6 }}>{node.title}</h3>
        <div style={{ fontSize: 15, marginBottom: 10 }}><Markdown text={node.detail} /></div>
        {node.math && <div className="math-box"><Markdown text={math(node.math)} /></div>}
        <div className="row">
          {node.citation ? (
            <>
              <span className="muted">Source:</span>
              <CiteChip citation={node.citation} onCite={onCite} />
            </>
          ) : (
            <span className="muted">No source found for this step. Treat it with care.</span>
          )}
          {typeof sub !== 'object' && (
            <button className="btn" disabled={sub === 'loading'} onClick={expand}>
              {sub === 'loading' ? 'Breaking it down…' : 'Break this step down further'}
            </button>
          )}
        </div>
        {typeof sub === 'string' && sub !== 'loading' && <p className="error">{sub}</p>}
        {typeof sub === 'object' && (
          <ol className="substeps">
            {sub.steps.map((s, i) => (
              <li key={i}>
                <strong>{s.title}</strong>
                <Markdown text={s.detail} />
                {s.math && <div className="math-box" style={{ margin: '6px 0' }}><Markdown text={math(s.math)} /></div>}
                {s.citation && <CiteChip citation={s.citation} onCite={onCite} />}
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
