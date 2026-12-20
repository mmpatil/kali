'use client';

import ReactMarkdown from 'react-markdown';
import rehypeKatex from 'rehype-katex';
import remarkMath from 'remark-math';
import type { Citation } from '@/lib/api';

export function citeLabel(c: Citation): string {
  // "3.2 Method" -> §3.2, "IV. EXPERIMENTS" -> §IV, "A. Setup" -> §A
  const number = c.section.match(/^(\d+(\.\d+)*|[IVX]+(?=\.)|[A-H](?=\.))/)?.[0];
  return number ? `§${number} · p.${c.page}` : `p.${c.page}`;
}

export function CiteChip({ citation, onCite }: { citation: Citation; onCite: (c: Citation) => void }) {
  return (
    <button
      type="button"
      className="chip"
      title={`${citation.paper_title}: ${citation.snippet}`}
      aria-label={`Open source: ${citation.paper_title}, page ${citation.page}`}
      onClick={() => onCite(citation)}
    >
      {citeLabel(citation)}
    </button>
  );
}

/** Renders AI text with math, turning [c12] tags into chips that jump to the passage. */
export function Markdown({
  text,
  citations = [],
  onCite,
}: {
  text: string;
  citations?: Citation[];
  onCite?: (c: Citation) => void;
}) {
  const byId = new Map(citations.map((c) => [String(c.id), c]));
  const linked = text.replace(/\s*\[c(\d+)\]/g, (_m, id: string) =>
    byId.has(id) ? ` [${id}](#cite-${id})` : '',
  );
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={{
          a({ href, children }) {
            const id = href?.startsWith('#cite-') ? href.slice(6) : null;
            const citation = id ? byId.get(id) : undefined;
            if (citation && onCite) return <CiteChip citation={citation} onCite={onCite} />;
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            );
          },
        }}
      >
        {linked}
      </ReactMarkdown>
    </div>
  );
}
