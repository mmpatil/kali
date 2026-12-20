"""Storage for papers, their text chunks, cached AI results and usage counters.

Two backends behind the same functions:
- SQLite in DATA_DIR (the default, for running locally)
- Postgres when DATABASE_URL is set (for a hosted deployment)
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Iterator

from . import config

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    workspace TEXT NOT NULL DEFAULT 'local',
    title TEXT NOT NULL,
    authors TEXT NOT NULL DEFAULT '',
    year TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    n_pages INTEGER NOT NULL DEFAULT 0,
    pdf_url TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    page INTEGER NOT NULL,
    section TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    bbox TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_paper ON chunks(paper_id, idx);
CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage (
    day TEXT NOT NULL, scope TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (day, scope)
);
"""
POSTGRES_SCHEMA = (
    SQLITE_SCHEMA
    .replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
    .replace("created_at REAL", "created_at DOUBLE PRECISION")
)

_lock = threading.Lock()
_ready: set[str] = set()   # databases whose schema has been checked in this process
_pg = None                 # one shared Postgres connection per process


def _sqlite() -> sqlite3.Connection:
    path = str(config.data_dir() / "kali.db")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path not in _ready:
        # Databases created before workspaces and hosted PDFs existed need two new columns.
        existing = {r["name"] for r in conn.execute("PRAGMA table_info(papers)")}
        if existing and "workspace" not in existing:
            conn.execute("ALTER TABLE papers ADD COLUMN workspace TEXT NOT NULL DEFAULT 'local'")
        if existing and "pdf_url" not in existing:
            conn.execute("ALTER TABLE papers ADD COLUMN pdf_url TEXT NOT NULL DEFAULT ''")
        conn.executescript(SQLITE_SCHEMA)
        conn.commit()
        _ready.add(path)
    return conn


def _postgres(fresh: bool = False):
    """Opening a Postgres connection is slow, so one is kept open and shared."""
    global _pg
    import psycopg
    from psycopg.rows import dict_row

    url = config.database_url()
    if fresh or _pg is None or _pg.closed or getattr(_pg, "_kali_url", None) != url:
        _pg = psycopg.connect(url, autocommit=True, row_factory=dict_row)
        _pg._kali_url = url
    if url not in _ready:
        for statement in POSTGRES_SCHEMA.split(";"):
            if statement.strip():
                _pg.execute(statement)
        _ready.add(url)
    return _pg


@contextmanager
def _session() -> Iterator:
    """Yields run(sql, params) -> list of dict rows. Everything inside is one transaction.

    SQL is written with ? placeholders and translated for Postgres.
    """
    if config.database_url():
        import psycopg

        with _lock:
            try:
                conn = _postgres()
                conn.execute("SELECT 1")
            except psycopg.Error:
                conn = _postgres(fresh=True)  # the idle connection was dropped; reconnect once
            with conn.transaction():
                def run(sql: str, params: tuple = ()) -> list[dict]:
                    cur = conn.execute(sql.replace("?", "%s"), params)
                    return list(cur.fetchall()) if cur.description else []
                yield run
    else:
        conn = _sqlite()
        try:
            def run(sql: str, params: tuple = ()) -> list[dict]:
                cur = conn.execute(sql, params)
                return [dict(r) for r in cur.fetchall()] if cur.description else []
            yield run
            conn.commit()
        finally:
            conn.close()


def _chunk(row: dict) -> dict:
    row = dict(row)
    row["bbox"] = json.loads(row["bbox"])
    return row


# ---------- papers and chunks ----------

def add_paper(paper_id: str, meta: dict, chunks: list[dict], workspace: str = "local") -> None:
    with _session() as run:
        run(
            "INSERT INTO papers (id, workspace, title, authors, year, source, n_pages, pdf_url, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (paper_id, workspace, meta["title"], meta.get("authors", ""), meta.get("year", ""),
             meta.get("source", ""), meta.get("n_pages", 0), meta.get("pdf_url", ""), time.time()),
        )
        # A few multi-row inserts instead of one round trip per chunk.
        for start in range(0, len(chunks), 100):
            batch = chunks[start:start + 100]
            params: list = []
            for i, c in enumerate(batch, start=start):
                params += [paper_id, i, c["page"], c["section"], c["text"], json.dumps(c["bbox"])]
            run("INSERT INTO chunks (paper_id, idx, page, section, text, bbox) VALUES "
                + ",".join(["(?,?,?,?,?,?)"] * len(batch)), tuple(params))


def list_papers(workspace: str = "local") -> list[dict]:
    with _session() as run:
        rows = run(
            "SELECT p.*, (SELECT COUNT(*) FROM chunks c WHERE c.paper_id = p.id) AS n_chunks "
            "FROM papers p WHERE p.workspace = ? ORDER BY p.created_at", (workspace,))
        cached = {r["key"] for r in run("SELECT key FROM cache WHERE key LIKE ?", ("flow2:%",))}
    for row in rows:
        row["has_flow"] = f"flow2:{row['id']}" in cached
    return rows


def count_papers(workspace: str) -> int:
    with _session() as run:
        return run("SELECT COUNT(*) AS n FROM papers WHERE workspace = ?", (workspace,))[0]["n"]


def get_paper(paper_id: str) -> dict | None:
    with _session() as run:
        rows = run("SELECT * FROM papers WHERE id = ?", (paper_id,))
    return rows[0] if rows else None


def delete_paper(paper_id: str) -> None:
    with _session() as run:
        run("DELETE FROM chunks WHERE paper_id = ?", (paper_id,))
        run("DELETE FROM papers WHERE id = ?", (paper_id,))
        run("DELETE FROM cache WHERE key LIKE ?", (f"%:{paper_id}%",))


def chunks_for(paper_id: str) -> list[dict]:
    with _session() as run:
        rows = run("SELECT * FROM chunks WHERE paper_id = ? ORDER BY idx", (paper_id,))
    return [_chunk(r) for r in rows]


# ---------- cache ----------

def cache_get(key: str):
    with _session() as run:
        rows = run("SELECT value FROM cache WHERE key = ?", (key,))
    return json.loads(rows[0]["value"]) if rows else None


def cache_set(key: str, value) -> None:
    with _session() as run:
        run("INSERT INTO cache (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, json.dumps(value)))


# ---------- usage counters (public deployments) ----------

def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def usage_today(scope: str) -> int:
    with _session() as run:
        rows = run("SELECT n FROM usage WHERE day = ? AND scope = ?", (_today(), scope))
    return rows[0]["n"] if rows else 0


def usage_add(scope: str) -> None:
    with _session() as run:
        run("INSERT INTO usage (day, scope, n) VALUES (?, ?, 1) "
            "ON CONFLICT(day, scope) DO UPDATE SET n = usage.n + 1", (_today(), scope))
