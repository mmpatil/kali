"""Find the figures and tables in a PDF and crop each one to a PNG.

Papers do not mark figures in a machine-readable way, so this works from the
captions: find a block that starts "Figure 3:" / "Fig. 3." / "Table 2:", then
gather the images and line art sitting next to it in the same column.
It is a heuristic and will miss or mis-crop some figures.
"""
from __future__ import annotations

import re
from pathlib import Path

import pymupdf

CAPTION = re.compile(r"^(Figure|Fig\.?|Table|TABLE)\s+(\d+|[IVX]+)\s*[:.]", re.I)
NEAR = 30      # max gap (pt) between a caption and its graphic
JOIN = 22      # max gap (pt) between two parts of the same graphic
PAD = 4


def _column(cap: pymupdf.Rect, page: pymupdf.Rect) -> tuple[float, float]:
    """The horizontal band the caption's figure lives in: one column or the full width."""
    mid = page.width / 2
    if cap.x1 <= mid + 15:
        return 0, mid
    if cap.x0 >= mid - 15:
        return mid, page.width
    return 0, page.width


def _graphics(page: pymupdf.Page) -> list[pymupdf.Rect]:
    rects = [pymupdf.Rect(info["bbox"]) for info in page.get_image_info()]
    for drawing in page.get_drawings():
        r = pymupdf.Rect(drawing["rect"])
        # Skip hairline page furniture such as footnote rules.
        if r.width > 4 or r.height > 4:
            rects.append(r)
    # Drop page-sized backgrounds; a full-page rectangle is never a figure.
    page_area = page.rect.width * page.rect.height
    return [r for r in rects if r.width * r.height < page_area * 0.9]


def _cluster(cap: pymupdf.Rect, graphics: list[pymupdf.Rect], above: bool) -> pymupdf.Rect | None:
    """Grow a region outward from the caption through touching graphics."""
    if above:
        pool = sorted((g for g in graphics if g.y1 <= cap.y0 + 4), key=lambda g: -g.y1)
        edge = cap.y0
        gap = lambda g, limit: edge - g.y1 <= limit
    else:
        pool = sorted((g for g in graphics if g.y0 >= cap.y1 - 4), key=lambda g: g.y0)
        edge = cap.y1
        gap = lambda g, limit: g.y0 - edge <= limit
    region = None
    for g in pool:
        if not gap(g, NEAR if region is None else JOIN):
            break
        region = pymupdf.Rect(g) if region is None else region | g
        edge = region.y0 if above else region.y1
    return region


def _text_table(cap: pymupdf.Rect, blocks: list[tuple], band: tuple[float, float]) -> pymupdf.Rect | None:
    """A table drawn with text only: take the blocks right under the caption."""
    region, edge = None, cap.y1
    for x0, y0, x1, y1, text, *_ in sorted(blocks, key=lambda b: b[1]):
        if y0 < cap.y1 - 2 or x1 < band[0] or x0 > band[1]:
            continue
        if y0 - edge > JOIN or len(text) > 600:
            break
        r = pymupdf.Rect(x0, y0, x1, y1)
        region = r if region is None else region | r
        edge = y1
    return region


def extract(pdf_path: Path, out_dir: Path) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(pdf_path)
    found: dict[str, dict] = {}
    for page_number, page in enumerate(doc, start=1):
        blocks = [b for b in page.get_text("blocks") if b[6] == 0]
        graphics = _graphics(page)
        for x0, y0, x1, y1, raw, *_ in blocks:
            match = CAPTION.match(raw.strip())
            if not match:
                continue
            is_table = match.group(1).lower().startswith("tab")
            label = f"{'Table' if is_table else 'Figure'} {match.group(2).upper()}"
            if label in found:
                continue
            cap = pymupdf.Rect(x0, y0, x1, y1)
            band = _column(cap, page.rect)
            # A graphic belongs to this caption's column when at least half of it lies there.
            mine = [g for g in graphics
                    if min(g.x1, band[1]) - max(g.x0, band[0]) >= 0.5 * max(g.width, 1)]
            first, second = (False, True) if is_table else (True, False)
            region, above = _cluster(cap, mine, above=first), first
            if region is None:
                region, above = _cluster(cap, mine, above=second), second
            if region is None and is_table:
                region = _text_table(cap, [b for b in blocks if b[:4] != (x0, y0, x1, y1)], band)
            if region is None or region.height < 20 or region.width < 30:
                continue
            clip = (region + (-PAD, -PAD, PAD, PAD)) & page.rect
            # Never let the crop run into the caption itself.
            if above:
                clip.y1 = min(clip.y1, cap.y0 - 1)
            else:
                clip.y0 = max(clip.y0, min(cap.y1 + 1, clip.y1 - 20)) if clip.y0 < cap.y1 and not is_table else clip.y0
            slug = label.lower().replace(" ", "-")
            page.get_pixmap(clip=clip, dpi=150).save(out_dir / f"{slug}.png")
            caption = re.sub(r"\s+", " ", raw.replace("-\n", "")).strip()
            found[label] = {
                "id": slug,
                "label": label,
                "kind": "table" if is_table else "figure",
                "page": page_number,
                "caption": caption[:400],
                "bbox": [round(v, 1) for v in clip],
            }
    return list(found.values())
