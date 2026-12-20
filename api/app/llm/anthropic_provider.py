from __future__ import annotations

import os

import httpx

from .base import LLMError, LLMProvider


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self) -> None:
        self.key = os.environ.get("ANTHROPIC_API_KEY", "")
        self.model = os.environ.get("ANTHROPIC_MODEL", "") or "claude-sonnet-5-5"
        if not self.key:
            raise LLMError("ANTHROPIC_API_KEY is not set. Add it to api/.env or set LLM_PROVIDER=mock.")

    def complete(self, system, prompt, *, task="", image_png_b64=None, max_tokens=2000) -> str:
        content: list[dict] = []
        if image_png_b64:
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/png", "data": image_png_b64}})
        content.append({"type": "text", "text": prompt})
        try:
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": self.key, "anthropic-version": "2023-06-01"},
                json={"model": self.model, "max_tokens": max_tokens, "system": system,
                      "messages": [{"role": "user", "content": content}]},
                timeout=180,
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach the Anthropic API: {exc}") from exc
        if resp.status_code != 200:
            raise LLMError(f"Anthropic API error {resp.status_code}: {resp.text[:300]}")
        return "".join(b.get("text", "") for b in resp.json().get("content", []) if b.get("type") == "text")
