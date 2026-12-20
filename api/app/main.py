"""HTTP API for the paper reader. Run with: uvicorn app.main:app --reload --env-file .env"""
from __future__ import annotations

import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import config, features, figures, files, ingest, store
from .llm import LLMError, LLMProvider, get_provider
from .llm.limits import LimitedProvider, LimitError

WORKSPACE_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

app = FastAPI(title="Kali paper reader API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


@app.exception_handler(LLMError)
def llm_error(_request, exc: LLMError):
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.exception_handler(LimitError)
def limit_error(_request, exc: LimitError):
    return JSONResponse(status_code=429, content={"detail": str(exc)})


@app.exception_handler(files.FileError)
def file_error(_request, exc: files.FileError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(ingest.IngestError)
def ingest_error(_request, exc: ingest.IngestError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


def workspace(x_workspace: Optional[str] = Header(default=None)) -> str:
    """Whose library this request belongs to.

    Run locally there is one shared library. On a public deployment each browser
    sends its own random id, so visitors never see each other's papers.
    """
    if not config.public_mode():
        return "local"
    if not x_workspace or not WORKSPACE_ID.match(x_workspace):
        raise HTTPException(400, "Missing or invalid workspace id.")
    return x_workspace


def llm(ws: str = Depends(workspace)) -> LLMProvider:
    provider = get_provider()
    return LimitedProvider(provider, ws) if config.public_mode() else provider


def _pdf_path(paper_id: str) -> Path:
    return config.data_dir() / "pdfs" / f"{paper_id}.pdf"


def _require(paper_id: str, ws: str | None = None) -> dict:
    """The paper, or a 404. With ws given, it must also belong to that workspace."""
    paper = store.get_paper(paper_id)
    if not paper or (ws is not None and paper["workspace"] != ws):
        raise HTTPException(404, "Paper not found.")
    return paper


def owned(paper_id: str, ws: str = Depends(workspace)) -> dict:
    return _require(paper_id, ws)


def _require_all(paper_ids: list[str], ws: str) -> list[str]:
    ids = []
    for pid in dict.fromkeys(paper_ids):
        paper = store.get_paper(pid)
        if paper and paper["workspace"] == ws:
            ids.append(pid)
    if not ids:
        raise HTTPException(400, "Add at least one paper first.")
    return ids


def _check_room(ws: str) -> None:
    if config.public_mode() and store.count_papers(ws) >= config.max_papers_per_workspace():
        raise HTTPException(400, f"This demo keeps up to {config.max_papers_per_workspace()} papers per "
                                 "library. Remove one to add another.")


def _check_pdf(data: bytes) -> None:
    if len(data) > config.max_pdf_bytes():
        raise HTTPException(413, f"That PDF is larger than {config.max_pdf_bytes() // (1024 * 1024)} MB.")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "Only PDF files are supported.")


def _ingest(data: bytes, meta: dict, ws: str, pdf_url: str = "") -> dict:
    """Parse a PDF, crop its figures, and store everything. Returns the new paper."""
    paper_id = uuid.uuid4().hex[:12]
    hosted = config.blob_enabled()
    work = Path(tempfile.mkdtemp(prefix="kali-")) if hosted else None
    pdf_path = (work / "paper.pdf") if work else _pdf_path(paper_id)
    fig_dir = (work / "figures") if work else config.data_dir() / "figures" / paper_id
    uploaded: list[str] = []
    try:
        pdf_path.write_bytes(data)
        parsed = ingest.parse_pdf(pdf_path, fallback_title=meta.get("title") or "Untitled paper")
        try:
            found = figures.extract(pdf_path, fig_dir)
        except Exception:
            found = []  # figures are a bonus; never fail an import over them
        for f in found:
            f["paper_id"] = paper_id
            if hosted:
                f["image"] = files.put(f"figures/{paper_id}/{f['id']}.png",
                                       (fig_dir / f"{f['id']}.png").read_bytes(), "image/png")
                uploaded.append(f["image"])
            else:
                f["image"] = f"/api/papers/{paper_id}/figures/{f['id']}.png"
        if hosted and not pdf_url:
            pdf_url = files.put(f"papers/{paper_id}.pdf", data, "application/pdf")
            uploaded.append(pdf_url)
        meta = {**meta, "title": meta.get("title") or parsed["title"],
                "n_pages": parsed["n_pages"], "pdf_url": pdf_url}
        store.add_paper(paper_id, meta, parsed["chunks"], ws)
        store.cache_set(f"figures:{paper_id}", {"figures": found})
    except Exception:
        files.delete(uploaded + ([pdf_url] if pdf_url else []))
        if not hosted:
            pdf_path.unlink(missing_ok=True)
            shutil.rmtree(fig_dir, ignore_errors=True)
        raise
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)
    return store.get_paper(paper_id)


# ---------- papers ----------

@app.get("/api/health")
def health():
    return {
        "ok": True,
        "provider": config.llm_provider_name(),
        "public": config.public_mode(),
        "hosted_files": config.blob_enabled(),
        "max_pdf_mb": config.max_pdf_bytes() // (1024 * 1024),
        "max_papers": config.max_papers_per_workspace() if config.public_mode() else None,
    }


@app.get("/api/papers")
def list_papers(ws: str = Depends(workspace)):
    return store.list_papers(ws)


@app.post("/api/papers")
async def upload_paper(file: UploadFile = File(...), ws: str = Depends(workspace)):
    _check_room(ws)
    data = await file.read()
    _check_pdf(data)
    return _ingest(data, {"source": file.filename or "upload"}, ws)


class FromUrlIn(BaseModel):
    url: str = Field(max_length=2000)
    filename: str = Field(default="upload", max_length=300)


@app.post("/api/papers/from-url")
def add_from_url(body: FromUrlIn, ws: str = Depends(workspace)):
    """Hosted deployments: the browser uploads the PDF straight to the file store, then sends its link here."""
    if not config.blob_enabled():
        raise HTTPException(400, "This server stores files locally; upload the PDF directly instead.")
    try:
        _check_room(ws)
        data = files.fetch(body.url, config.max_pdf_bytes())
        _check_pdf(data)
    except Exception:
        files.delete([body.url])  # do not keep a file that will never be used
        raise
    return _ingest(data, {"source": body.filename}, ws, pdf_url=body.url)


class ArxivIn(BaseModel):
    url: str


@app.post("/api/papers/arxiv")
def add_arxiv(body: ArxivIn, ws: str = Depends(workspace)):
    _check_room(ws)
    arxiv_id = ingest.arxiv_id_from(body.url)
    with tempfile.TemporaryDirectory(prefix="kali-arxiv-") as tmp:
        path = Path(tmp) / "paper.pdf"
        meta = ingest.fetch_arxiv(arxiv_id, path)
        data = path.read_bytes()
    _check_pdf(data)
    return _ingest(data, meta, ws)


@app.get("/api/papers/{paper_id}/pdf")
def paper_pdf(paper_id: str):
    # Loaded by the PDF viewer, which cannot send the workspace header; ids are unguessable.
    _require(paper_id)
    path = _pdf_path(paper_id)
    if not path.exists():
        raise HTTPException(404, "This paper's PDF is not stored on this server.")
    return FileResponse(path, media_type="application/pdf")


@app.delete("/api/papers/{paper_id}")
def delete_paper(paper: dict = Depends(owned)):
    paper_id = paper["id"]
    figure_urls = [f.get("image", "") for f in features.figures_for(paper_id)]
    store.delete_paper(paper_id)
    files.delete(figure_urls + [paper.get("pdf_url", "")])
    _pdf_path(paper_id).unlink(missing_ok=True)
    shutil.rmtree(config.data_dir() / "figures" / paper_id, ignore_errors=True)
    return {"ok": True}


# ---------- single-paper AI features ----------

class ExplainIn(BaseModel):
    text: str = Field(min_length=1, max_length=6000)
    page: Optional[int] = None


@app.post("/api/papers/{paper_id}/explain")
def explain(body: ExplainIn, paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    return features.explain(ai, paper["id"], body.text, body.page)


class ClipIn(BaseModel):
    page: int
    image_png_b64: str = Field(min_length=1, max_length=8_000_000)


@app.post("/api/papers/{paper_id}/clip")
def clip(body: ClipIn, paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    image = body.image_png_b64.split(",", 1)[-1]  # accept a data: URL too
    return features.explain_clip(ai, paper["id"], body.page, image)


@app.get("/api/papers/{paper_id}/questions")
def questions(paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    return features.questions(ai, paper["id"])


@app.get("/api/papers/{paper_id}/flow")
def flow(refresh: bool = False, paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    return features.flow(ai, paper["id"], refresh)


@app.get("/api/papers/{paper_id}/explained")
def explained(refresh: bool = False, paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    return features.explained(ai, paper["id"], refresh)


@app.get("/api/papers/{paper_id}/prerequisites")
def prerequisites(refresh: bool = False, paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    return features.prerequisites(ai, paper["id"], refresh)


@app.get("/api/papers/{paper_id}/glossary")
def glossary(refresh: bool = False, paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    return features.glossary(ai, paper["id"], refresh)


@app.get("/api/papers/{paper_id}/figures")
def list_figures(paper: dict = Depends(owned)):
    return features.figures_for(paper["id"])


@app.get("/api/papers/{paper_id}/figures/{figure_id}.png")
def figure_image(paper_id: str, figure_id: str):
    # Loaded by <img>, which cannot send the workspace header; ids are unguessable.
    _require(paper_id)
    path = config.data_dir() / "figures" / paper_id / f"{figure_id}.png"
    if not any(f["id"] == figure_id for f in features.figures_for(paper_id)) or not path.exists():
        raise HTTPException(404, "Figure not found.")
    return FileResponse(path, media_type="image/png")


@app.post("/api/papers/{paper_id}/figures/{figure_id}/explain")
def explain_figure(figure_id: str, paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    return features.explain_figure(ai, paper["id"], figure_id)


class ExpandIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    detail: str = Field(default="", max_length=2000)


@app.post("/api/papers/{paper_id}/flow/expand")
def expand(body: ExpandIn, paper: dict = Depends(owned), ai: LLMProvider = Depends(llm)):
    return features.expand_step(ai, paper["id"], body.title, body.detail)


# ---------- cross-paper AI features ----------

class Message(BaseModel):
    role: str
    text: str


class ChatIn(BaseModel):
    paper_ids: list[str]
    question: str = Field(min_length=1, max_length=4000)
    history: list[Message] = []


@app.post("/api/chat")
def chat(body: ChatIn, ws: str = Depends(workspace), ai: LLMProvider = Depends(llm)):
    ids = _require_all(body.paper_ids, ws)
    return features.chat(ai, ids, body.question, [m.model_dump() for m in body.history])


class PapersIn(BaseModel):
    paper_ids: list[str]
    refresh: bool = False


@app.post("/api/mindmap")
def mindmap(body: PapersIn, ws: str = Depends(workspace), ai: LLMProvider = Depends(llm)):
    return features.mindmap(ai, _require_all(body.paper_ids, ws), body.refresh)


class CompareIn(PapersIn):
    columns: Optional[list[str]] = None


@app.post("/api/compare")
def compare(body: CompareIn, ws: str = Depends(workspace), ai: LLMProvider = Depends(llm)):
    return features.compare(ai, _require_all(body.paper_ids, ws), body.columns, body.refresh)
