"""Turn a PDF (or an arXiv link) into a paper record plus citeable text chunks.

Each chunk keeps its page number and bounding box so that answers can point
back to the exact place in the PDF.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pymupdf as fitz
import httpx

NUMBERED_HEADING = re.compile(r"^(\d{1,2}(\.\d{1,2}){0,2})\.?\s+[A-Z][^\n]{1,80}$")
# IEEE style: "II. RELATED WORK" and "A. Problem Setup"
ROMAN_HEADING = re.compile(r"^([IVX]{1,5}|[A-H])\.\s+[A-Z][^\n.]{2,80}$")
NAMED_HEADINGS = {
    "abstract", "introduction", "background", "related work", "method", "methods",
    "experiments", "results", "discussion", "conclusion", "conclusions",
    "acknowledgments", "acknowledgements", "references", "appendix",
}
ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")
MAX_CHUNK_CHARS = 1500
MIN_CHUNK_CHARS = 25


class IngestError(Exception):
    pass


def _clean(text: str) -> str:
    # Postgres cannot store NUL characters, and some PDFs contain them.
    text = text.replace("\x00", "").replace("-\n", "").replace("\n", " ")
    return re.sub(r"\s+", " ", text).strip()


def _is_heading(raw: str) -> bool:
    line = raw.strip()
    if "\n" in line or len(line) > 90:
        return False
    if NUMBERED_HEADING.match(line) or line.lower().rstrip(".:") in NAMED_HEADINGS:
        return True
    return bool(ROMAN_HEADING.match(line)) and len(line.split()) <= 10


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_CHUNK_CHARS:
        return [text]
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if current and len(current) + len(sentence) > MAX_CHUNK_CHARS:
            parts.append(current.strip())
            current = ""
        current += sentence + " "
    if current.strip():
        parts.append(current.strip())
    return parts


def _guess_title(doc: fitz.Document, fallback: str) -> str:
    """The title is usually the largest text in the top half of page one."""
    try:
        page = doc[0]
        spans = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                if abs(line.get("dir", (1, 0))[1]) > 0.1:
                    continue  # sideways text, e.g. the arXiv stamp in the margin
                for span in line["spans"]:
                    text = span["text"].strip()
                    if text and not text.startswith("arXiv:") and span["bbox"][1] < page.rect.height * 0.5:
                        spans.append(span)
        if spans:
            biggest = max(s["size"] for s in spans)
            title = _clean(" ".join(s["text"] for s in spans if s["size"] >= biggest - 0.5))
            if 5 < len(title) < 250:
                return title
    except Exception:
        pass
    meta = (doc.metadata or {}).get("title") or ""
    return meta.strip() or fallback


def parse_pdf(path: Path, fallback_title: str = "Untitled paper") -> dict:
    try:
        doc = fitz.open(path)
    except Exception as exc:
        raise IngestError(f"Could not open this file as a PDF: {exc}") from exc

    chunks: list[dict] = []
    section = ""
    in_references = False
    for page_number, page in enumerate(doc, start=1):
        for x0, y0, x1, y1, raw, _no, kind in page.get_text("blocks"):
            if kind != 0 or not raw.strip():
                continue
            if _is_heading(raw):
                section = _clean(raw)
                in_references = section.lower().rstrip(".:").endswith("references")
                continue
            if in_references:
                continue
            text = _clean(raw)
            bbox = [round(v, 1) for v in (x0, y0, x1, y1)]
            last = chunks[-1] if chunks else None
            if len(text) < MIN_CHUNK_CHARS:
                # Short blocks are often equations or labels: attach them to the
                # text before them so they stay citeable.
                if last and last["page"] == page_number and len(text) > 2:
                    last["text"] += " " + text
                    b = last["bbox"]
                    last["bbox"] = [min(b[0], bbox[0]), min(b[1], bbox[1]),
                                    max(b[2], bbox[2]), max(b[3], bbox[3])]
                continue
            for part in _split_long(text):
                chunks.append({"page": page_number, "section": section, "text": part, "bbox": bbox})

    if not chunks:
        raise IngestError(
            "No text could be read from this PDF. It may be a scan; text recognition is not supported yet."
        )
    return {"title": _guess_title(doc, fallback_title), "n_pages": doc.page_count, "chunks": chunks}


def arxiv_id_from(url_or_id: str) -> str:
    match = ARXIV_ID.search(url_or_id)
    if not match:
        raise IngestError("That does not look like an arXiv link or ID (expected something like 2006.11239).")
    return match.group(1) + (match.group(2) or "")


def fetch_arxiv(arxiv_id: str, dest: Path) -> dict:
    """Download the PDF to dest and return title/authors/year from the arXiv API."""
    meta = {"title": "", "authors": "", "year": "", "source": f"arXiv:{arxiv_id}"}
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        pdf = client.get(f"https://arxiv.org/pdf/{arxiv_id}")
        if pdf.status_code != 200 or not pdf.content.startswith(b"%PDF"):
            raise IngestError(f"arXiv did not return a PDF for {arxiv_id} (status {pdf.status_code}).")
        dest.write_bytes(pdf.content)
        try:
            feed = client.get("https://export.arxiv.org/api/query", params={"id_list": arxiv_id})
            ns = {"a": "http://www.w3.org/2005/Atom"}
            entry = ET.fromstring(feed.text).find("a:entry", ns)
            if entry is not None:
                meta["title"] = _clean(entry.findtext("a:title", "", ns))
                names = [a.findtext("a:name", "", ns) for a in entry.findall("a:author", ns)]
                meta["authors"] = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
                meta["year"] = entry.findtext("a:published", "", ns)[:4]
        except Exception:
            pass  # Metadata is a nicety; the PDF itself is enough to continue.
    return meta
