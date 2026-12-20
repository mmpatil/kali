"""Everything the AI does: explain, chat, flow diagrams, mindmap, comparison table.

Every feature follows the same rule: the model only sees tagged excerpts
([c123]) and every claim, step, link or table cell must point back to one.
Tags the model invents are dropped before anything reaches the browser.
"""
from __future__ import annotations

import hashlib
import json
import re

from . import store
from .llm import LLMError, LLMProvider
from .retrieval import rank

SYSTEM = (
    "You help an engineer understand research papers. Be precise and plain-spoken. "
    "Only state what the provided excerpts support; if they do not cover something, say so. "
    "Write math in LaTeX between $ signs. Cite excerpts by their tag, for example [c12], "
    "right after the claim they support. Never invent a tag."
)
JSON_RULE = "Reply with one JSON object only, no prose before or after it."
TAG = re.compile(r"\[c(\d+)\]")


def _untag(text) -> str:
    """Plain text with any citation tags removed."""
    return re.sub(r"\s*\[c\d+\]", "", str(text)).strip()


DEFAULT_COLUMNS = ["Problem", "Core idea", "Trained with", "Output", "Limitations"]


# ---------- helpers ----------

def _fmt(chunks: list[dict], per_chunk: int | None = None) -> str:
    lines = []
    for c in chunks:
        text = c["text"] if per_chunk is None else c["text"][:per_chunk]
        where = f"p.{c['page']}" + (f", {c['section']}" if c["section"] else "")
        lines.append(f"[c{c['id']}] ({where}) {text}")
    return "\n".join(lines)


def _citation(chunk: dict, titles: dict[str, str]) -> dict:
    return {
        "id": chunk["id"],
        "paper_id": chunk["paper_id"],
        "paper_title": titles.get(chunk["paper_id"], ""),
        "page": chunk["page"],
        "section": chunk["section"],
        "snippet": chunk["text"][:220],
        "bbox": chunk["bbox"],
    }


def _cited_text(raw: str, allowed: dict[int, dict], titles: dict[str, str]) -> dict:
    """Keep only tags that refer to excerpts the model was actually shown."""
    used: list[int] = []

    def keep(match: re.Match) -> str:
        cid = int(match.group(1))
        if cid not in allowed:
            return ""
        if cid not in used:
            used.append(cid)
        return match.group(0)

    text = TAG.sub(keep, raw).strip()
    return {"text": text, "citations": [_citation(allowed[i], titles) for i in used]}


def _one(cid, allowed: dict[int, dict], titles: dict[str, str]) -> dict | None:
    try:
        cid = int(str(cid).strip("[]c "))
    except (TypeError, ValueError):
        return None
    return _citation(allowed[cid], titles) if cid in allowed else None


def _parse_json(raw: str) -> dict:
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end <= start:
        raise LLMError("The AI reply was not in the expected format. Try again.")
    try:
        return json.loads(raw[start:end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError("The AI reply was not in the expected format. Try again.") from exc


def _titles(paper_ids: list[str]) -> dict[str, str]:
    out = {}
    for pid in paper_ids:
        paper = store.get_paper(pid)
        if paper:
            out[pid] = paper["title"]
    return out


def _head(chunks: list[dict], max_chars: int) -> list[dict]:
    out, total = [], 0
    for c in chunks:
        total += len(c["text"])
        if total > max_chars:
            break
        out.append(c)
    return out or chunks[:1]


def _dedupe(chunks: list[dict]) -> list[dict]:
    seen, out = set(), []
    for c in chunks:
        if c["id"] not in seen:
            seen.add(c["id"])
            out.append(c)
    return out


def _digest(paper_id: str, query: str) -> list[dict]:
    """A compact view of one paper for cross-paper prompts: its opening plus the best matches."""
    chunks = store.chunks_for(paper_id)
    return _dedupe(chunks[:8] + rank(chunks, query, 8))


def _key(prefix: str, *parts) -> str:
    return prefix + ":" + hashlib.sha1(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


# ---------- single-paper features ----------

def explain(llm: LLMProvider, paper_id: str, text: str, page: int | None) -> dict:
    chunks = store.chunks_for(paper_id)
    titles = _titles([paper_id])
    same_page = [c for c in chunks if c["page"] == page]
    context = _dedupe(rank(same_page, text, 3) + rank(chunks, text, 6))
    prompt = (
        f"Paper: {titles.get(paper_id, '')}\n\nEXCERPTS:\n{_fmt(context)}\n\n"
        f"The reader selected this on page {page}:\n\"\"\"{text[:2000]}\"\"\"\n\n"
        "Explain it in plain words in under 150 words. If it is an equation, say what each "
        "symbol means and what the equation does. Cite the excerpts you rely on."
    )
    raw = llm.complete(SYSTEM, prompt, task="explain", max_tokens=700)
    return _cited_text(raw, {c["id"]: c for c in context}, titles)


def explain_clip(llm: LLMProvider, paper_id: str, page: int, image_png_b64: str, caption: str = "") -> dict:
    chunks = store.chunks_for(paper_id)
    titles = _titles([paper_id])
    context = [c for c in chunks if c["page"] == page][:12] or chunks[:6]
    prompt = (
        f"Paper: {titles.get(paper_id, '')}\n\nTEXT FROM THE SAME PAGE:\n{_fmt(context)}\n\n"
        f"The image is a region from page {page} of the paper (a figure, diagram, table or equation). "
        + (f"Its caption reads: \"{caption}\". " if caption else "") +
        "Explain what it shows in plain words in under 180 words, and how to read it. "
        "Cite the page text you rely on."
    )
    raw = llm.complete(SYSTEM, prompt, task="clip", image_png_b64=image_png_b64, max_tokens=800)
    return _cited_text(raw, {c["id"]: c for c in context}, titles)


def chat(llm: LLMProvider, paper_ids: list[str], question: str, history: list[dict]) -> dict:
    titles = _titles(paper_ids)
    context: list[dict] = []
    everything: list[dict] = []
    for pid in titles:
        chunks = store.chunks_for(pid)
        everything += chunks
        context += rank(chunks, question, 3)  # every paper gets a voice
    context = _dedupe(context + rank(everything, question, 8))
    blocks = []
    for pid, title in titles.items():
        mine = [c for c in context if c["paper_id"] == pid]
        if mine:
            blocks.append(f"### {title}\n{_fmt(mine)}")
    past = "\n".join(f"{m['role'].upper()}: {m['text'][:600]}" for m in history[-6:])
    prompt = (
        "EXCERPTS:\n" + "\n\n".join(blocks) + "\n\n"
        + (f"CONVERSATION SO FAR:\n{past}\n\n" if past else "")
        + f"QUESTION: {question}\n\n"
        "Answer in under 200 words. Cite the excerpt behind each claim. "
        "When the question spans papers, say which paper each point comes from."
    )
    raw = llm.complete(SYSTEM, prompt, task="chat", max_tokens=900)
    return _cited_text(raw, {c["id"]: c for c in context}, titles)


def questions(llm: LLMProvider, paper_id: str) -> dict:
    key = f"questions:{paper_id}"
    cached = store.cache_get(key)
    if cached:
        return {"questions": [_untag(q) for q in cached["questions"]]}
    context = _head(store.chunks_for(paper_id), 8000)
    prompt = (
        f"EXCERPTS:\n{_fmt(context)}\n\n"
        "Write three short questions a careful reader should ask to understand this paper. "
        "Make them specific to this paper, not generic, each under 20 words, with no citation tags. "
        f'{JSON_RULE} Shape: {{"questions": ["...", "...", "..."]}}'
    )
    data = _parse_json(llm.complete(SYSTEM, prompt, task="questions", max_tokens=400))
    result = {"questions": [_untag(q) for q in data.get("questions", [])][:3]}
    store.cache_set(key, result)
    return result


def _steps(data: dict, allowed: dict[int, dict], titles: dict[str, str]) -> list[dict]:
    steps = []
    for s in data.get("steps", [])[:8]:
        if not isinstance(s, dict) or not s.get("title"):
            continue
        steps.append({
            "title": str(s["title"]),
            "detail": str(s.get("detail", "")),
            "math": str(s.get("math", "")),
            "citation": _one(s.get("cite"), allowed, titles),
        })
    if not steps:
        raise LLMError("The AI did not return any steps. Try again.")
    return steps


FLOW_SHAPE = (
    '{"title": "short name of the process", "steps": [{"title": "3-6 words", '
    '"detail": "one or two plain sentences", "math": "LaTeX for the key formula or empty", "cite": 12}]}'
)


GRAPH_SHAPE = (
    '{"title": "short name of the process", "nodes": [{"id": "n1", "kind": "input|step|decision|output", '
    '"title": "3-6 words", "detail": "one or two plain sentences", '
    '"math": "LaTeX for the key formula or empty", "cite": 12}], '
    '"edges": [{"from": "n1", "to": "n2", "label": "empty, or yes/no/a short condition"}]}'
)
NODE_KINDS = {"input", "step", "decision", "output"}


def _graph(data: dict, allowed: dict[int, dict], titles: dict[str, str]) -> dict:
    nodes, ids = [], set()
    for n in data.get("nodes", [])[:14]:
        if not isinstance(n, dict) or not n.get("title") or not n.get("id") or str(n["id"]) in ids:
            continue
        ids.add(str(n["id"]))
        kind = str(n.get("kind", "step")).lower()
        nodes.append({
            "id": str(n["id"]),
            "kind": kind if kind in NODE_KINDS else "step",
            "title": str(n["title"]),
            "detail": str(n.get("detail", "")),
            "math": str(n.get("math", "")),
            "citation": _one(n.get("cite"), allowed, titles),
        })
    if len(nodes) < 2:
        raise LLMError("The AI did not return a usable flowchart. Try again.")
    edges, seen = [], set()
    for e in data.get("edges", []):
        if not isinstance(e, dict):
            continue
        a, b = str(e.get("from", "")), str(e.get("to", ""))
        if a in ids and b in ids and a != b and (a, b) not in seen:
            seen.add((a, b))
            edges.append({"from": a, "to": b, "label": str(e.get("label", "") or "")})
    if not edges:  # fall back to a simple chain so the diagram is still connected
        edges = [{"from": x["id"], "to": y["id"], "label": ""} for x, y in zip(nodes, nodes[1:])]
    return {"nodes": nodes, "edges": edges}


def flow(llm: LLMProvider, paper_id: str, refresh: bool = False) -> dict:
    key = f"flow2:{paper_id}"
    cached = None if refresh else store.cache_get(key)
    if cached:
        return cached
    titles = _titles([paper_id])
    context = _head(store.chunks_for(paper_id), 50000)
    prompt = (
        f"Paper: {titles.get(paper_id, '')}\n\nEXCERPTS:\n{_fmt(context)}\n\n"
        "Draw the paper's main method as a flowchart with 6 to 11 nodes. Start with the inputs "
        "(kind \"input\") and end with what the method produces (kind \"output\"). Use kind "
        "\"decision\" wherever the method checks a condition or branches, and label the edges "
        "leaving it. Where the method repeats (a training loop, an iteration until convergence), "
        "add an edge that goes back to the earlier node. Show parallel paths as parallel paths, "
        "not as one line. Each node needs the tag number of the excerpt it comes from in "
        f"\"cite\". {JSON_RULE} Shape: {GRAPH_SHAPE}"
    )
    data = _parse_json(llm.complete(SYSTEM, prompt, task="flow", max_tokens=3000))
    result = {"title": str(data.get("title", "How the method works")),
              **_graph(data, {c["id"]: c for c in context}, titles)}
    store.cache_set(key, result)
    return result


def expand_step(llm: LLMProvider, paper_id: str, step_title: str, step_detail: str) -> dict:
    key = _key(f"expand:{paper_id}", step_title)
    cached = store.cache_get(key)
    if cached:
        return cached
    titles = _titles([paper_id])
    chunks = store.chunks_for(paper_id)
    context = rank(chunks, f"{step_title} {step_detail}", 12)
    prompt = (
        f"Paper: {titles.get(paper_id, '')}\n\nEXCERPTS:\n{_fmt(context)}\n\n"
        f"One step of the paper's method is: \"{step_title}\" ({step_detail}).\n"
        "Break this single step into 2 to 5 smaller steps, using only the excerpts. "
        f"{JSON_RULE} Shape: {FLOW_SHAPE}"
    )
    data = _parse_json(llm.complete(SYSTEM, prompt, task="expand", max_tokens=1400))
    result = {"title": step_title, "steps": _steps(data, {c["id"]: c for c in context}, titles)}
    store.cache_set(key, result)
    return result


# ---------- figures and the guided walkthrough ----------

def figures_for(paper_id: str) -> list[dict]:
    """The paper's own figures and tables, cropped from the PDF when it was imported."""
    key = f"figures:{paper_id}"
    cached = store.cache_get(key)
    if cached is not None:
        return cached["figures"]
    # Papers imported before figures were cropped at import time: do it now if the PDF is on disk.
    from . import config, figures
    pdf = config.data_dir() / "pdfs" / f"{paper_id}.pdf"
    if not pdf.exists():
        return []
    found = figures.extract(pdf, config.data_dir() / "figures" / paper_id)
    for f in found:
        f["paper_id"] = paper_id
        f["image"] = f"/api/papers/{paper_id}/figures/{f['id']}.png"
    store.cache_set(key, {"figures": found})
    return found


def explain_figure(llm: LLMProvider, paper_id: str, figure_id: str) -> dict:
    import base64
    from . import config, files
    figure = next((f for f in figures_for(paper_id) if f["id"] == figure_id), None)
    if not figure:
        raise LLMError("That figure was not found.")
    key = f"figexplain:{paper_id}:{figure_id}"
    cached = store.cache_get(key)
    if cached:
        return cached
    if figure["image"].startswith("http"):
        png = files.fetch(figure["image"], 20 * 1024 * 1024)
    else:
        png = (config.data_dir() / "figures" / paper_id / f"{figure_id}.png").read_bytes()
    result = explain_clip(llm, paper_id, figure["page"], base64.b64encode(png).decode(), figure["caption"])
    store.cache_set(key, result)
    return result


SECTIONS = ["The problem", "The key idea", "How it works", "What they found", "Limits and open questions"]


def explained(llm: LLMProvider, paper_id: str, refresh: bool = False) -> dict:
    """A guided walkthrough of the paper, built around its own figures."""
    key = f"explained:{paper_id}"
    cached = None if refresh else store.cache_get(key)
    if cached:
        return cached
    titles = _titles([paper_id])
    context = _head(store.chunks_for(paper_id), 50000)
    figs = figures_for(paper_id)
    by_label = {f["label"].lower(): f for f in figs}
    fig_list = "\n".join(f"- {f['label']} (p.{f['page']}): {f['caption'][:300]}" for f in figs) or "(none found)"
    prompt = (
        f"Paper: {titles.get(paper_id, '')}\n\nEXCERPTS:\n{_fmt(context)}\n\n"
        f"FIGURES AND TABLES IN THE PAPER:\n{fig_list}\n\n"
        "Write a guided walkthrough for an engineer reading this paper for the first time.\n"
        "- \"tldr\": the whole paper in two sentences, no jargon.\n"
        "- \"key_points\": the 4 to 6 things worth remembering, one sentence each, each with the "
        "tag number of its excerpt in \"cite\".\n"
        f"- \"sections\": exactly these five headings, in order: {', '.join(SECTIONS)}. Each body is "
        "60 to 130 words of plain language, defines any term it needs, and cites excerpts inline "
        "with [c12]-style tags. In \"figures\" list the labels (from the list above) of the 0 to 2 "
        "figures or tables that best show what that section says; use each figure at most once.\n"
        "- \"figure_notes\": for every figure you used, one or two sentences on what to look at in "
        "it and what it shows.\n"
        f"{JSON_RULE} Shape: "
        '{"tldr": "...", "key_points": [{"text": "...", "cite": 12}], "sections": [{"heading": "The problem", '
        '"body": "... [c12]", "figures": ["Figure 1"]}], "figure_notes": {"Figure 1": "..."}}'
    )
    data = _parse_json(llm.complete(SYSTEM, prompt, task="explained", max_tokens=4000))
    allowed = {c["id"]: c for c in context}
    notes = {str(k).lower(): str(v) for k, v in (data.get("figure_notes") or {}).items()}
    used: set[str] = set()
    sections = []
    for sec in data.get("sections", [])[:6]:
        if not isinstance(sec, dict) or not sec.get("heading"):
            continue
        shown = []
        for label in sec.get("figures") or []:
            fig = by_label.get(str(label).lower())
            if fig and fig["id"] not in used:
                used.add(fig["id"])
                shown.append({**fig, "note": notes.get(fig["label"].lower(), "")})
        sections.append({"heading": str(sec["heading"]), "figures": shown,
                         **_cited_text(str(sec.get("body", "")), allowed, titles)})
    if not sections:
        raise LLMError("The AI did not return a walkthrough. Try again.")
    points = [{"text": _untag(p.get("text", "")), "citation": _one(p.get("cite"), allowed, titles)}
              for p in data.get("key_points", [])[:6] if isinstance(p, dict) and p.get("text")]
    result = {
        "tldr": _untag(data.get("tldr", "")),
        "key_points": points,
        "sections": sections,
        "other_figures": [{**f, "note": ""} for f in figs if f["id"] not in used],
    }
    store.cache_set(key, result)
    return result


# ---------- before you read ----------

BACKGROUND_SYSTEM = (
    "You help an engineer get ready to read a research paper. You may use your own general "
    "knowledge to explain background concepts, because the paper assumes them and does not "
    "explain them. Be precise and plain-spoken, and write math in LaTeX between $ signs. "
    "When you say where the paper relies on a concept, use only the provided excerpts."
)


def prerequisites(llm: LLMProvider, paper_id: str, refresh: bool = False) -> dict:
    """The background a paper takes for granted, each with a short primer."""
    key = f"prereq:{paper_id}"
    cached = None if refresh else store.cache_get(key)
    if cached:
        return cached
    titles = _titles([paper_id])
    context = _head(store.chunks_for(paper_id), 40000)
    prompt = (
        f"Paper: {titles.get(paper_id, '')}\n\nEXCERPTS:\n{_fmt(context)}\n\n"
        "List the 3 to 5 background concepts this paper assumes the reader already knows and does "
        "not explain itself. Pick the ones whose absence would most block understanding; skip "
        "anything the paper teaches. For each give:\n"
        "- \"name\": the concept, 1 to 4 words.\n"
        "- \"primer\": two or three sentences teaching it from scratch, with one concrete example "
        "or intuition. No citation tags.\n"
        "- \"why\": one sentence on where this paper leans on it.\n"
        "- \"cite\": the tag number of the excerpt where the paper relies on it.\n"
        "- \"check\": one short question the reader can ask themselves to see if they have it.\n"
        "Order them so each one builds on the ones before. "
        f"{JSON_RULE} Shape: "
        '{"concepts": [{"name": "...", "primer": "...", "why": "...", "cite": 12, "check": "..."}]}'
    )
    data = _parse_json(llm.complete(BACKGROUND_SYSTEM, prompt, task="prerequisites", max_tokens=2500))
    allowed = {c["id"]: c for c in context}
    concepts = []
    for c in data.get("concepts", [])[:6]:
        if not isinstance(c, dict) or not c.get("name") or not c.get("primer"):
            continue
        concepts.append({
            "name": _untag(c["name"]),
            "primer": _untag(c["primer"]),
            "why": _untag(c.get("why", "")),
            "check": _untag(c.get("check", "")),
            "citation": _one(c.get("cite"), allowed, titles),
        })
    if not concepts:
        raise LLMError("The AI did not return any background concepts. Try again.")
    result = {"concepts": concepts}
    store.cache_set(key, result)
    return result


# ---------- glossary ----------

TERM_KINDS = {"term", "acronym", "symbol"}


def glossary(llm: LLMProvider, paper_id: str, refresh: bool = False) -> dict:
    """The paper's own vocabulary: terms, acronyms and symbols, each defined as this paper uses it."""
    key = f"glossary:{paper_id}"
    cached = None if refresh else store.cache_get(key)
    if cached:
        return cached
    titles = _titles([paper_id])
    context = _head(store.chunks_for(paper_id), 50000)
    prompt = (
        f"Paper: {titles.get(paper_id, '')}\n\nEXCERPTS:\n{_fmt(context)}\n\n"
        "Build a glossary of what a newcomer would have to look up to read this paper: 15 to 30 entries.\n"
        "- kind \"acronym\": abbreviations, written exactly as the paper writes them, with the "
        "expansion at the start of the definition.\n"
        "- kind \"term\": technical terms and names the paper introduces or relies on, written "
        "exactly as they appear in the text (so they can be found by search).\n"
        "- kind \"symbol\": the main mathematical symbols. Put a short plain-text form in \"term\" "
        "(for example \"V(x)\" or \"beta_t\") and the LaTeX in \"latex\".\n"
        "Each definition is one or two plain sentences saying what it means in THIS paper, no "
        "citation tags. Give the tag number of the excerpt that defines or first uses it in \"cite\". "
        f"{JSON_RULE} Shape: "
        '{"terms": [{"term": "HJ reachability", "kind": "term", "definition": "...", "latex": "", "cite": 12}]}'
    )
    data = _parse_json(llm.complete(SYSTEM, prompt, task="glossary", max_tokens=4000))
    allowed = {c["id"]: c for c in context}
    terms, seen = [], set()
    for t in data.get("terms", []):
        if not isinstance(t, dict):
            continue
        name = re.sub(r"\s+", " ", str(t.get("term", ""))).strip()
        definition = _untag(t.get("definition", ""))
        if not (2 <= len(name) <= 60) or not definition or name.lower() in seen:
            continue
        seen.add(name.lower())
        kind = str(t.get("kind", "term")).lower()
        terms.append({
            "term": name,
            "kind": kind if kind in TERM_KINDS else "term",
            "definition": definition,
            "latex": str(t.get("latex", "") or "").strip().strip("$"),
            "citation": _one(t.get("cite"), allowed, titles),
        })
        if len(terms) == 40:
            break
    if not terms:
        raise LLMError("The AI did not return a glossary. Try again.")
    result = {"terms": terms}
    store.cache_set(key, result)
    return result


# ---------- cross-paper features ----------

def _labelled(paper_ids: list[str], query: str):
    """Give each paper a short label (P1, P2...) and build the shared prompt context."""
    titles = _titles(paper_ids)
    labels = {f"P{i + 1}": pid for i, pid in enumerate(titles)}
    allowed: dict[int, dict] = {}
    blocks = []
    for label, pid in labels.items():
        digest = _digest(pid, query)
        allowed.update({c["id"]: c for c in digest})
        blocks.append(f"### {label}: {titles[pid]}\n{_fmt(digest, per_chunk=600)}")
    return titles, labels, allowed, "\n\n".join(blocks)


def mindmap(llm: LLMProvider, paper_ids: list[str], refresh: bool = False) -> dict:
    key = _key("mindmap", sorted(paper_ids))
    cached = None if refresh else store.cache_get(key)
    if cached:
        return cached
    titles, labels, allowed, context = _labelled(
        paper_ids, "method approach objective loss model architecture contribution")
    prompt = (
        f"PAPERS:\n{context}\n\n"
        "Build a mindmap that links these papers through the ideas they share or build on. "
        "Give 3 to 8 concepts. Prefer concepts that connect two or more papers; include a "
        "single-paper concept only when it is central. For each paper a concept touches, give the "
        "relation in 1-3 words (introduces, uses, extends, replaces...) and the tag number of the "
        "excerpt that shows it. Then list direct paper-to-paper links, each with a one or two "
        f"sentence explanation and the tag numbers that support it. {JSON_RULE} Shape: "
        '{"concepts": [{"id": "k1", "label": "2-4 words", "papers": [{"paper": "P1", '
        '"relation": "introduces", "cite": 12}]}], "links": [{"from": "P1", "to": "P2", '
        '"label": "2-4 words", "explanation": "...", "cites": [12, 40]}]}'
    )
    data = _parse_json(llm.complete(SYSTEM, prompt, task="mindmap", max_tokens=2500))
    concepts = []
    for i, k in enumerate(data.get("concepts", [])[:10]):
        members = []
        for m in k.get("papers", []) if isinstance(k, dict) else []:
            pid = labels.get(str(m.get("paper", "")))
            if pid:
                members.append({"paper_id": pid, "relation": str(m.get("relation", "")),
                                "citation": _one(m.get("cite"), allowed, titles)})
        if members and k.get("label"):
            concepts.append({"id": f"k{i}", "label": str(k["label"]), "papers": members})
    links = []
    for link in data.get("links", [])[:10]:
        a, b = labels.get(str(link.get("from", ""))), labels.get(str(link.get("to", "")))
        if a and b and a != b:
            cites = [_one(c, allowed, titles) for c in link.get("cites", [])]
            links.append({"from_id": a, "to_id": b, "label": str(link.get("label", "")),
                          "explanation": str(link.get("explanation", "")),
                          "citations": [c for c in cites if c]})
    result = {"papers": [{"id": pid, "title": t} for pid, t in titles.items()],
              "concepts": concepts, "links": links}
    store.cache_set(key, result)
    return result


def compare(llm: LLMProvider, paper_ids: list[str], columns: list[str] | None, refresh: bool = False) -> dict:
    columns = [c.strip()[:60] for c in (columns or DEFAULT_COLUMNS) if c.strip()][:10]
    key = _key("compare", sorted(paper_ids), columns)
    cached = None if refresh else store.cache_get(key)
    if cached:
        return cached
    titles, labels, allowed, context = _labelled(paper_ids, " ".join(columns))
    prompt = (
        f"PAPERS:\n{context}\n\n"
        f"COLUMNS: {' | '.join(columns)}\n\n"
        "Fill a comparison table: one row per paper, one cell per column. Keep each cell under "
        "15 words. When two papers share the same answer for a column, use exactly the same "
        "wording in both cells. If the excerpts do not say, write \"Not stated\". Give the tag "
        f"number of the supporting excerpt in \"cite\" (or null). {JSON_RULE} Shape: "
        '{"rows": {"P1": {"<column name>": {"value": "...", "cite": 12}}}}'
    )
    data = _parse_json(llm.complete(SYSTEM, prompt, task="compare", max_tokens=2500))
    rows = []
    for label, pid in labels.items():
        raw_cells = data.get("rows", {}).get(label, {})
        cells = {}
        for col in columns:
            cell = raw_cells.get(col) if isinstance(raw_cells, dict) else None
            if isinstance(cell, dict):
                cells[col] = {"value": str(cell.get("value", "")),
                              "citation": _one(cell.get("cite"), allowed, titles)}
            else:
                cells[col] = {"value": "Not stated", "citation": None}
        rows.append({"paper_id": pid, "title": titles[pid], "cells": cells})
    result = {"columns": columns, "rows": rows}
    store.cache_set(key, result)
    return result
