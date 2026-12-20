"""Settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from pathlib import Path


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def data_dir() -> Path:
    # Serverless hosts only allow writes under /tmp.
    default = "/tmp/kali-data" if os.environ.get("VERCEL") else "./data"
    d = Path(os.environ.get("DATA_DIR", default)).resolve()
    (d / "pdfs").mkdir(parents=True, exist_ok=True)
    return d


def cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "http://localhost:3000")
    return [o.strip() for o in raw.split(",") if o.strip()]


def llm_provider_name() -> str:
    return os.environ.get("LLM_PROVIDER", "mock").strip().lower()


def database_url() -> str:
    """Postgres connection string. Empty means: use the local SQLite file."""
    return (os.environ.get("DATABASE_URL_POOLED") or os.environ.get("DATABASE_URL")
            or os.environ.get("POSTGRES_URL") or "")


def blob_enabled() -> bool:
    """True when a Vercel Blob store is connected; PDFs and figures then live there, not on disk."""
    return bool(os.environ.get("BLOB_READ_WRITE_TOKEN") or os.environ.get("BLOB_STORE_ID"))


def public_mode() -> bool:
    """On a public deployment every browser gets its own library and AI usage is capped."""
    return _flag("PUBLIC_MODE")


def max_pdf_bytes() -> int:
    return _int("MAX_PDF_MB", 25 if public_mode() else 50) * 1024 * 1024


def max_papers_per_workspace() -> int:
    return _int("MAX_PAPERS_PER_WORKSPACE", 12)


def daily_ai_limit() -> int:
    """AI calls allowed per day across all visitors (public mode only)."""
    return _int("DAILY_AI_LIMIT", 500)


def workspace_daily_ai_limit() -> int:
    """AI calls allowed per day for one visitor (public mode only)."""
    return _int("WORKSPACE_DAILY_AI_LIMIT", 80)
