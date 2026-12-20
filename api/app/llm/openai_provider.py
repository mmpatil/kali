from __future__ import annotations

import os

import httpx

from .base import LLMError, LLMProvider


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self) -> None:
        self.key = os.environ.get("OPENAI_API_KEY", "")
        self.model = os.environ.get("OPENAI_MODEL", "")
        self.base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        if not self.key or not self.model:
            raise LLMError("OPENAI_API_KEY and OPENAI_MODEL must both be set to use LLM_PROVIDER=openai.")

    def complete(self, system, prompt, *, task="", image_png_b64=None, max_tokens=2000) -> str:
        content: list[dict] = [{"type": "text", "text": prompt}]
        if image_png_b64:
            content.append({"type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{image_png_b64}"}})
        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"},
                json={"model": self.model, "max_completion_tokens": max_tokens,
                      "messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": content}]},
                timeout=180,
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach the OpenAI API: {exc}") from exc
        if resp.status_code != 200:
            raise LLMError(f"OpenAI API error {resp.status_code}: {resp.text[:300]}")
        return resp.json()["choices"][0]["message"]["content"] or ""
