# Kali

Read, question and connect research papers.

Upload PDFs (or paste an arXiv link) and get:

- **Explained** – opens with a "Before you read" card (the background the paper assumes, with a
  short primer for each concept), then a guided walkthrough: the paper in two sentences, key points, then five
  parts (problem, key idea, how it works, findings, limits), each shown with the paper's own
  figures and a note on how to read them.
- **Read** – the paper beside an Ask panel. Select text or an equation to get a plain-words
  explanation, or clip a figure, diagram or table to have it explained.
- **Flowchart** – the paper's method as a branching flowchart with a step-through Play mode.
- **Glossary** – the paper's terms, acronyms and symbols, each defined as this paper uses it. The
  same words are underlined in Read; hover one to see its meaning.
- **Mindmap** – every paper in the workspace linked through the ideas they share.
- **Compare** – one row per paper, columns you define, export to CSV.
- **Ask** – chat across all papers, with suggested questions per paper.

Every answer, step, link and table cell carries a citation chip that jumps to the exact
passage in the PDF. Citations the model invents are dropped on the server.

## Run it

You need Python 3.9+ and Node 20+.

**Backend**

```bash
cd api
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then edit .env (see below)
uvicorn app.main:app --reload --env-file .env
```

**Frontend** (second terminal)

```bash
cd web
npm install
cp .env.example .env.local
npm run dev
```

Open http://localhost:3000.

## Choosing the AI provider

Set `LLM_PROVIDER` in `api/.env`:

| Value | Needs | Notes |
|---|---|---|
| `mock` (default) | nothing | Placeholder answers with real citations, for trying the app without a key. |
| `anthropic` | `ANTHROPIC_API_KEY` | Model set by `ANTHROPIC_MODEL`. |
| `openai` | `OPENAI_API_KEY`, `OPENAI_MODEL` | `OPENAI_BASE_URL` is optional, for compatible services. |

To add another provider, subclass `LLMProvider` in `api/app/llm/` and register it in
`api/app/llm/__init__.py`. Nothing else calls a model directly.

## Deploying to Vercel

`vercel.json` deploys both halves as one project using Vercel Services (beta): the Next.js app
serves the pages and `/api/*` goes to the FastAPI app. A hosted deployment has no durable disk,
so it needs:

- a Postgres database connected to the project (sets `DATABASE_URL`)
- a public Vercel Blob store connected to the project (PDFs and figure images live there)
- environment variables: `LLM_PROVIDER`, the provider's API key, and `PUBLIC_MODE=1`

With `PUBLIC_MODE=1` each browser gets its own library, libraries are limited to 12 papers of
25 MB, and AI calls are capped per visitor and overall per day (see `api/.env.example`).
Uploaded PDFs are stored at public, unguessable links.

## Layout

```
api/   FastAPI backend
  app/ingest.py     PDF and arXiv -> text chunks with page + bounding box
  app/retrieval.py  BM25 keyword search over chunks
  app/features.py   walkthrough, explain, chat, flowchart, mindmap, compare (all prompts live here)
  app/figures.py    finds figures and tables by their captions and crops them from the PDF
  app/llm/          provider interface and implementations
  app/store.py      SQLite locally, Postgres when hosted (papers, chunks, cached AI results)
  app/files.py      PDFs and figures: local disk, or Vercel Blob when hosted
  tests/            API tests, run against the mock provider
web/   Next.js frontend
  app/page.tsx            Library
  app/workspace/page.tsx  Workspace
  components/             Reader, FlowView, MindmapView, CompareView, AskPanel
```

## Tests

```bash
cd api && pip install -r requirements-dev.txt && python -m pytest
```

## Known gaps

- Equations are read from the PDF text layer, which is lossy for heavy math. Reading the
  LaTeX source for arXiv papers is the planned fix.
- Scanned PDFs (no text layer) are rejected; there is no OCR.
- Retrieval is keyword-based. Embeddings would help with paraphrased questions.
- One shared workspace, no accounts. Sharing is the next slice.
- Hover definitions match words in the PDF's text layer, so math symbols are rarely underlined
  in the page itself; they are listed in the Glossary tab.
- Clip region is mouse/touch only.
- Figures are found from their captions, so an unusual layout can be missed or mis-cropped.
