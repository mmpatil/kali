"""Where PDFs and figure images are kept.

Locally they are plain files under DATA_DIR. On a hosted deployment there is
no durable disk, so they go to a Vercel Blob store (public links with random,
unguessable names) and only their URLs are stored in the database.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

import httpx

from . import config

BLOB_HOST = re.compile(r"^[a-z0-9-]+\.public\.blob\.vercel-storage\.com$")


class FileError(Exception):
    pass


def is_blob_url(url: str) -> bool:
    """Only links into a Vercel Blob store are ever fetched by the server."""
    parts = urlparse(url)
    return parts.scheme == "https" and bool(BLOB_HOST.match(parts.hostname or ""))


def put(pathname: str, data: bytes, content_type: str) -> str:
    """Upload to the Blob store and return the public URL."""
    from vercel.blob import sync as blob

    result = blob.put_blob(pathname, data, access="public", content_type=content_type, add_random_suffix=True)
    return result.url


def fetch(url: str, max_bytes: int) -> bytes:
    """Download a file from the Blob store, refusing anything larger than max_bytes."""
    if not is_blob_url(url):
        raise FileError("That link does not point to this app's file store.")
    data = bytearray()
    try:
        with httpx.stream("GET", url, timeout=60, follow_redirects=False) as resp:
            if resp.status_code != 200:
                raise FileError(f"The uploaded file could not be read (status {resp.status_code}).")
            for part in resp.iter_bytes():
                data += part
                if len(data) > max_bytes:
                    raise FileError(f"That file is larger than {max_bytes // (1024 * 1024)} MB.")
    except httpx.HTTPError as exc:
        raise FileError(f"The uploaded file could not be read: {exc}") from exc
    return bytes(data)


def delete(urls: list[str]) -> None:
    """Best effort: a file left behind costs a little storage but breaks nothing."""
    urls = [u for u in urls if is_blob_url(u)]
    if not urls or not config.blob_enabled():
        return
    try:
        from vercel.blob import sync as blob

        blob.delete_blob(urls)
    except Exception:
        pass
