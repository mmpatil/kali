"""Keyword retrieval (BM25) over a paper's chunks. No embeddings, so no extra key or service."""
from __future__ import annotations

import math
import re
from collections import Counter

TOKEN = re.compile(r"[a-z0-9_]+")
STOP = set("a an and are as at be by for from has have in is it of on or that the this to was were with what which how why does do".split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


def rank(chunks: list[dict], query: str, k: int = 8) -> list[dict]:
    """Return the k chunks that best match the query, best first."""
    if not chunks:
        return []
    docs = [tokenize(c["text"]) for c in chunks]
    q = tokenize(query)
    if not q:
        return chunks[:k]
    n = len(docs)
    avg_len = sum(len(d) for d in docs) / n or 1
    df = Counter(t for d in docs for t in set(d))
    k1, b = 1.5, 0.75
    scored = []
    for chunk, doc in zip(chunks, docs):
        tf = Counter(doc)
        score = 0.0
        for term in q:
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * len(doc) / avg_len))
        scored.append((score, chunk))
    scored.sort(key=lambda s: -s[0])
    hits = [c for s, c in scored[:k] if s > 0]
    return hits or chunks[:k]
