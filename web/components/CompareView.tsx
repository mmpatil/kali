'use client';

import { useCallback, useEffect, useState } from 'react';
import { api, type Citation, type Compare } from '@/lib/api';
import { CiteChip } from './Markdown';

const norm = (v: string) => v.trim().toLowerCase().replace(/[.\s]+$/, '');

function toCsv(table: Compare): string {
  const cell = (v: string) => `"${v.replace(/"/g, '""')}"`;
  const lines = [['Paper', ...table.columns].map(cell).join(',')];
  for (const row of table.rows) {
    lines.push([row.title, ...table.columns.map((c) => row.cells[c]?.value ?? '')].map(cell).join(','));
  }
  return lines.join('\n');
}

export function CompareView({ paperIds, onCite }: { paperIds: string[]; onCite: (c: Citation) => void }) {
  const [table, setTable] = useState<Compare | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [newColumn, setNewColumn] = useState('');
  const key = paperIds.join(',');

  const load = useCallback((columns: string[] | null, refresh = false) => {
    setLoading(true);
    setError(null);
    api.compare(key.split(',').filter(Boolean), columns, refresh)
      .then(setTable)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [key]);
  useEffect(() => { setTable(null); load(null); }, [load]);

  function addColumn(e: React.FormEvent) {
    e.preventDefault();
    const name = newColumn.trim();
    if (!name || !table || table.columns.some((c) => norm(c) === norm(name))) return;
    setNewColumn('');
    load([...table.columns, name]);
  }

  function removeColumn(name: string) {
    if (table && table.columns.length > 1) load(table.columns.filter((c) => c !== name));
  }

  function exportCsv() {
    if (!table) return;
    const url = URL.createObjectURL(new Blob([toCsv(table)], { type: 'text/csv' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'paper-comparison.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  // A cell is "shared" when another paper has the same answer in that column.
  const shared = new Set<string>();
  if (table) {
    for (const col of table.columns) {
      const counts = new Map<string, number>();
      for (const row of table.rows) {
        const v = norm(row.cells[col]?.value ?? '');
        if (v && v !== 'not stated') counts.set(v, (counts.get(v) ?? 0) + 1);
      }
      for (const [v, n] of counts) if (n > 1) shared.add(`${col}\u0000${v}`);
    }
  }

  return (
    <section style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-end' }}>
        <div>
          <h2 style={{ fontSize: 20 }}>Your papers side by side</h2>
          <p className="muted" style={{ margin: '4px 0 0' }}>
            One row per paper. Add a column for anything you want pulled out.
          </p>
        </div>
        <div className="row">
          <form className="row" onSubmit={addColumn}>
            <label htmlFor="new-column" className="small muted">New column</label>
            <input
              id="new-column"
              className="input"
              style={{ width: 180, flex: 'none' }}
              value={newColumn}
              onChange={(e) => setNewColumn(e.target.value)}
              placeholder="e.g. Robot platform"
            />
            <button className="btn" disabled={loading || !table || !newColumn.trim()}>Add column</button>
          </form>
          <button className="btn" disabled={!table} onClick={exportCsv}>Export CSV</button>
        </div>
      </div>

      <div aria-live="polite">
        {loading && <p className="muted">Filling in the table…</p>}
        {error && (
          <p className="error">
            {error} <button className="btn" onClick={() => load(table?.columns ?? null)}>Try again</button>
          </p>
        )}
      </div>

      {table && (
        <>
          <div className="table-box">
            <table>
              <thead>
                <tr>
                  <th scope="col">Paper</th>
                  {table.columns.map((col) => (
                    <th scope="col" key={col}>
                      {col}{' '}
                      {table.columns.length > 1 && (
                        <button
                          className="chip"
                          style={{ color: 'var(--muted)' }}
                          aria-label={`Remove column ${col}`}
                          disabled={loading}
                          onClick={() => removeColumn(col)}
                        >
                          ×
                        </button>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {table.rows.map((row) => (
                  <tr key={row.paper_id}>
                    <th scope="row">{row.title}</th>
                    {table.columns.map((col) => {
                      const cell = row.cells[col];
                      const isShared = shared.has(`${col}\u0000${norm(cell?.value ?? '')}`);
                      return (
                        <td key={col} className={isShared ? 'shared' : undefined}>
                          {cell?.value}{' '}
                          {cell?.citation && <CiteChip citation={cell.citation} onCite={onCite} />}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted" style={{ margin: 0 }}>
            <span className="swatch" />
            Shaded cells match across papers. Chips open the passage a cell came from.
          </p>
        </>
      )}
    </section>
  );
}
