'use client';

import { Background, Controls, Position, ReactFlow, type Edge, type Node } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, type Citation, type Mindmap } from '@/lib/api';
import { CiteChip } from './Markdown';

const ROW = 110;

function layout(map: Mindmap, selected: string | null): { nodes: Node[]; edges: Edge[] } {
  const left = map.papers.filter((_, i) => i % 2 === 0);
  const right = map.papers.filter((_, i) => i % 2 === 1);
  const rows = Math.max(left.length, right.length, map.concepts.length, 1);
  const y = (index: number, count: number) => ((rows - count) / 2 + index) * ROW;
  const side = new Map<string, 'left' | 'right'>();
  const nodes: Node[] = [];

  const paperNode = (p: { id: string; title: string }, i: number, count: number, where: 'left' | 'right') => {
    side.set(p.id, where);
    nodes.push({
      id: p.id,
      position: { x: where === 'left' ? 0 : 600, y: y(i, count) },
      data: { label: p.title },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      style: { width: 220, border: '2px solid #3B4BDB', borderRadius: 8, fontWeight: 600, padding: 10 },
    });
  };
  left.forEach((p, i) => paperNode(p, i, left.length, 'left'));
  right.forEach((p, i) => paperNode(p, i, right.length, 'right'));

  map.concepts.forEach((k, i) => {
    nodes.push({
      id: k.id,
      position: { x: 310, y: y(i, map.concepts.length) + 6 },
      data: { label: k.label },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      style: {
        width: 180, borderRadius: 999, background: '#FFF1E3',
        border: `${selected === k.id ? 3 : 1}px solid #C2560C`, padding: 8,
      },
    });
  });

  const edges: Edge[] = [];
  for (const k of map.concepts) {
    for (const m of k.papers) {
      const fromLeft = side.get(m.paper_id) === 'left';
      edges.push({
        id: `${k.id}-${m.paper_id}`,
        source: fromLeft ? m.paper_id : k.id,
        target: fromLeft ? k.id : m.paper_id,
        label: m.relation,
        style: { stroke: '#9AA3B0', strokeWidth: 2 },
      });
    }
  }
  return { nodes, edges };
}

export function MindmapView({ paperIds, onCite }: { paperIds: string[]; onCite: (c: Citation) => void }) {
  const [map, setMap] = useState<Mindmap | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const key = paperIds.join(',');

  const load = useCallback((refresh: boolean) => {
    setMap(null);
    setError(null);
    setSelected(null);
    api.mindmap(key.split(',').filter(Boolean), refresh).then(setMap).catch((e: Error) => setError(e.message));
  }, [key]);
  useEffect(() => load(false), [load]);

  const graph = useMemo(() => (map ? layout(map, selected) : null), [map, selected]);
  const titles = useMemo(() => new Map(map?.papers.map((p) => [p.id, p.title])), [map]);

  if (error) {
    return (
      <div className="card empty">
        <p className="error">{error}</p>
        <button className="btn" onClick={() => load(false)}>Try again</button>
      </div>
    );
  }
  if (!map || !graph) return <p className="muted empty" aria-live="polite">Linking your papers…</p>;

  const concept = map.concepts.find((k) => k.id === selected);

  return (
    <section style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div>
          <h2 style={{ fontSize: 20 }}>How your papers connect</h2>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            Outlined boxes are papers. Pills are ideas they share. Select a pill to see the evidence.
          </p>
        </div>
        <button className="btn" onClick={() => load(true)}>Regenerate</button>
      </div>

      {map.papers.length < 2 && (
        <p className="muted">Add a second paper to see links between papers.</p>
      )}

      <div className="map-box">
        <ReactFlow
          nodes={graph.nodes}
          edges={graph.edges}
          fitView
          fitViewOptions={{ padding: 0.12, maxZoom: 1.1 }}
          nodesConnectable={false}
          onNodeClick={(_e, node) => setSelected(map.concepts.some((k) => k.id === node.id) ? node.id : null)}
          onPaneClick={() => setSelected(null)}
        >
          <Background />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>

      {concept && (
        <div className="card">
          <h3 style={{ fontSize: 17, marginBottom: 8 }}>{concept.label}</h3>
          <ul style={{ margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 6 }}>
            {concept.papers.map((m) => (
              <li key={m.paper_id}>
                <strong>{titles.get(m.paper_id)}</strong> {m.relation}{' '}
                {m.citation && <CiteChip citation={m.citation} onCite={onCite} />}
              </li>
            ))}
          </ul>
        </div>
      )}

      {map.links.map((link, i) => (
        <div className="card" key={i}>
          <h3 style={{ fontSize: 17, marginBottom: 6 }}>
            {titles.get(link.from_id)} → {titles.get(link.to_id)}
          </h3>
          {link.label && <div className="label" style={{ marginBottom: 6 }}>{link.label}</div>}
          <p style={{ margin: '0 0 10px', fontSize: 15 }}>{link.explanation}</p>
          <div className="row">
            {link.citations.map((c) => <CiteChip key={c.id} citation={c} onCite={onCite} />)}
          </div>
        </div>
      ))}
    </section>
  );
}
