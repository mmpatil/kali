"""A provider that needs no API key.

It returns clearly labelled placeholder content with the right shape and real
citation ids taken from the prompt, so the whole app can be clicked through
(and tested) without spending anything.
"""
from __future__ import annotations

import json
import re

from .base import LLMProvider

NOTE = "(Placeholder answer: set LLM_PROVIDER in api/.env to get real output.)"


class MockProvider(LLMProvider):
    name = "mock"

    def complete(self, system, prompt, *, task="", image_png_b64=None, max_tokens=2000) -> str:
        ids = [int(i) for i in re.findall(r"\[c(\d+)\]", prompt)] or [0]
        papers = sorted(set(re.findall(r"^### (P\d+)", prompt, flags=re.M)))

        if task == "questions":
            return json.dumps({"questions": [
                "What problem does this paper solve?",
                "What is the key idea of the method?",
                "What are the main limitations?",
            ]})
        if task == "flow":
            kinds = ["input", "step", "decision", "step", "output"]
            return json.dumps({"title": "How the method works", "nodes": [
                {"id": f"n{n}", "kind": kinds[n - 1], "title": f"Placeholder {kinds[n - 1]} {n}",
                 "detail": NOTE, "math": "", "cite": ids[min(n, len(ids)) - 1]} for n in range(1, 6)],
                "edges": [{"from": "n1", "to": "n2", "label": ""}, {"from": "n2", "to": "n3", "label": ""},
                          {"from": "n3", "to": "n4", "label": "no"}, {"from": "n3", "to": "n5", "label": "yes"},
                          {"from": "n4", "to": "n2", "label": "repeat"}]})
        if task == "prerequisites":
            return json.dumps({"concepts": [
                {"name": f"Placeholder concept {n}", "primer": NOTE, "why": "Placeholder reason.",
                 "cite": ids[min(n, len(ids)) - 1], "check": "Placeholder self-check question?"}
                for n in (1, 2, 3)]})
        if task == "glossary":
            # Use acronyms that really occur in the paper so hovering can be tried without a key.
            counts: dict[str, int] = {}
            for word in re.findall(r"\b[A-Z]{2,6}\b", prompt):
                counts[word] = counts.get(word, 0) + 1
            common = sorted(counts, key=lambda w: -counts[w])[:6] or ["TERM"]
            return json.dumps({"terms": [
                {"term": w, "kind": "acronym", "definition": f"Placeholder definition of {w}.",
                 "latex": "", "cite": ids[0]} for w in common
            ] + [{"term": "x_t", "kind": "symbol", "definition": "Placeholder symbol.", "latex": "x_t", "cite": ids[0]}]})
        if task == "explained":
            labels = re.findall(r"^- ((?:Figure|Table) \S+) \(p\.", prompt, flags=re.M)
            heads = ["The problem", "The key idea", "How it works", "What they found", "Limits and open questions"]
            return json.dumps({
                "tldr": NOTE,
                "key_points": [{"text": f"Placeholder key point {n}", "cite": ids[min(n, len(ids)) - 1]} for n in (1, 2, 3)],
                "sections": [{"heading": h, "body": f"{NOTE} [c{ids[min(i, len(ids) - 1)]}]",
                              "figures": labels[i:i + 1]} for i, h in enumerate(heads)],
                "figure_notes": {label: "Placeholder note on how to read this figure." for label in labels},
            })
        if task == "expand":
            return json.dumps({"title": "How the method works", "steps": [
                {"title": f"Placeholder step {n}", "detail": NOTE, "math": "", "cite": ids[min(n, len(ids)) - 1]}
                for n in range(1, 5)
            ]})
        if task == "mindmap":
            first = {p: next((int(i) for i in re.findall(
                rf"### {p}\b.*?\[c(\d+)\]", prompt, flags=re.S)), ids[0]) for p in papers}
            concept = {"id": "k1", "label": "Shared placeholder idea", "papers": [
                {"paper": p, "relation": "uses", "cite": first[p]} for p in papers]}
            links = []
            if len(papers) > 1:
                links.append({"from": papers[0], "to": papers[1], "label": "builds on",
                              "explanation": NOTE, "cites": [first[papers[0]], first[papers[1]]]})
            return json.dumps({"concepts": [concept], "links": links})
        if task == "compare":
            cols = re.search(r"^COLUMNS: (.*)$", prompt, flags=re.M)
            columns = [c.strip() for c in cols.group(1).split("|")] if cols else []
            first = {p: next((int(i) for i in re.findall(
                rf"### {p}\b.*?\[c(\d+)\]", prompt, flags=re.S)), ids[0]) for p in papers}
            return json.dumps({"rows": {p: {c: {"value": f"Placeholder for {c}", "cite": first[p]}
                                             for c in columns} for p in papers}})
        return f"{NOTE} This is where the explanation would go, with a source [c{ids[0]}]."
