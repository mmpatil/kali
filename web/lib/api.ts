// In development the API runs on its own port. A production build is served
// from the same address as the API unless NEXT_PUBLIC_API_URL says otherwise.
export const API = (
  process.env.NEXT_PUBLIC_API_URL ??
  (process.env.NODE_ENV === 'production' ? '' : 'http://localhost:8000')
).replace(/\/$/, '');

/**
 * A random id for this browser. A public deployment uses it to give every
 * visitor their own library; a local server ignores it.
 */
let memoryId: string | null = null;
function workspaceId(): string {
  const fresh = () =>
    typeof crypto !== 'undefined' && crypto.randomUUID
      ? crypto.randomUUID()
      : `w-${Math.random().toString(36).slice(2)}${Date.now().toString(36)}`;
  try {
    let id = window.localStorage.getItem('kali-workspace');
    if (!id) {
      id = fresh();
      window.localStorage.setItem('kali-workspace', id);
    }
    return id;
  } catch {
    // Storage can be blocked (private windows, embedded views): fall back to this tab only.
    memoryId ??= fresh();
    return memoryId;
  }
}

export type Health = {
  provider: string;
  public: boolean;
  hosted_files: boolean;
  max_pdf_mb: number;
  max_papers: number | null;
};

export type Paper = {
  id: string;
  title: string;
  authors: string;
  year: string;
  source: string;
  n_pages: number;
  n_chunks: number;
  has_flow: boolean;
  pdf_url: string;
};

export type Citation = {
  id: number;
  paper_id: string;
  paper_title: string;
  page: number;
  section: string;
  snippet: string;
  bbox: [number, number, number, number];
};

export type Cited = { text: string; citations: Citation[] };
export type FlowStep = { title: string; detail: string; math: string; citation: Citation | null };
export type SubSteps = { title: string; steps: FlowStep[] };
export type FlowNode = FlowStep & { id: string; kind: 'input' | 'step' | 'decision' | 'output' };
export type Flow = { title: string; nodes: FlowNode[]; edges: { from: string; to: string; label: string }[] };
export type Figure = {
  id: string;
  label: string;
  kind: 'figure' | 'table';
  paper_id: string;
  page: number;
  caption: string;
  bbox: [number, number, number, number];
  image: string;
  note: string;
};
export type Prerequisite = {
  name: string;
  primer: string;
  why: string;
  check: string;
  citation: Citation | null;
};
export type GlossaryTerm = {
  term: string;
  kind: 'term' | 'acronym' | 'symbol';
  definition: string;
  latex: string;
  citation: Citation | null;
};
export type Explained = {
  tldr: string;
  key_points: { text: string; citation: Citation | null }[];
  sections: (Cited & { heading: string; figures: Figure[] })[];
  other_figures: Figure[];
};
export type Mindmap = {
  papers: { id: string; title: string }[];
  concepts: {
    id: string;
    label: string;
    papers: { paper_id: string; relation: string; citation: Citation | null }[];
  }[];
  links: { from_id: string; to_id: string; label: string; explanation: string; citations: Citation[] }[];
};
export type Compare = {
  columns: string[];
  rows: { paper_id: string; title: string; cells: Record<string, { value: string; citation: Citation | null }> }[];
};
export type ChatTurn = { role: 'user' | 'assistant'; text: string };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    const headers = new Headers(init?.headers);
    headers.set('X-Workspace', workspaceId());
    resp = await fetch(`${API}${path}`, { ...init, headers });
  } catch {
    throw new Error(`Cannot reach the backend${API ? ` at ${API}` : ''}. Is it running?`);
  }
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const body = await resp.json();
      if (typeof body.detail === 'string') detail = body.detail;
    } catch {
      /* keep the generic message */
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

const post = <T,>(path: string, body: unknown) =>
  request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });

export const api = {
  health: () => request<Health>('/api/health'),
  papers: () => request<Paper[]>('/api/papers'),
  /** Hosted deployments: the PDF goes straight to the file store, then the API reads it from there. */
  uploadHosted: async (file: File) => {
    const { upload } = await import('@vercel/blob/client');
    const blob = await upload(`uploads/${file.name.replace(/[^\w.-]+/g, '_')}`, file, {
      access: 'public',
      handleUploadUrl: '/blob/upload',
      contentType: 'application/pdf',
    });
    return post<Paper>('/api/papers/from-url', { url: blob.url, filename: file.name });
  },
  upload: (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<Paper>('/api/papers', { method: 'POST', body: form });
  },
  addArxiv: (url: string) => post<Paper>('/api/papers/arxiv', { url }),
  remove: (id: string) => request<{ ok: boolean }>(`/api/papers/${id}`, { method: 'DELETE' }),
  pdfUrl: (paper: Pick<Paper, 'id' | 'pdf_url'>) => paper.pdf_url || `${API}/api/papers/${paper.id}/pdf`,
  explain: (id: string, text: string, page: number | null) =>
    post<Cited>(`/api/papers/${id}/explain`, { text, page }),
  clip: (id: string, page: number, image_png_b64: string) =>
    post<Cited>(`/api/papers/${id}/clip`, { page, image_png_b64 }),
  questions: (id: string) => request<{ questions: string[] }>(`/api/papers/${id}/questions`),
  flow: (id: string, refresh = false) => request<Flow>(`/api/papers/${id}/flow?refresh=${refresh}`),
  expand: (id: string, title: string, detail: string) =>
    post<SubSteps>(`/api/papers/${id}/flow/expand`, { title, detail }),
  explained: (id: string, refresh = false) => request<Explained>(`/api/papers/${id}/explained?refresh=${refresh}`),
  explainFigure: (id: string, figureId: string) =>
    post<Cited>(`/api/papers/${id}/figures/${figureId}/explain`, {}),
  prerequisites: (id: string, refresh = false) =>
    request<{ concepts: Prerequisite[] }>(`/api/papers/${id}/prerequisites?refresh=${refresh}`),
  glossary: (id: string, refresh = false) =>
    request<{ terms: GlossaryTerm[] }>(`/api/papers/${id}/glossary?refresh=${refresh}`),
  imageUrl: (path: string) => (path.startsWith('http') ? path : `${API}${path}`),
  chat: (paper_ids: string[], question: string, history: ChatTurn[]) =>
    post<Cited>('/api/chat', { paper_ids, question, history }),
  mindmap: (paper_ids: string[], refresh = false) => post<Mindmap>('/api/mindmap', { paper_ids, refresh }),
  compare: (paper_ids: string[], columns: string[] | null, refresh = false) =>
    post<Compare>('/api/compare', { paper_ids, columns, refresh }),
};
