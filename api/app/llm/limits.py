"""Daily caps on AI calls, so a public deployment cannot run up an unbounded bill.

Only real model calls count: anything answered from the cache is free.
"""
from __future__ import annotations

from .. import config, store
from .base import LLMProvider


class LimitError(Exception):
    """Raised when today's allowance is used up."""


class LimitedProvider(LLMProvider):
    def __init__(self, inner: LLMProvider, workspace: str) -> None:
        self.inner = inner
        self.name = inner.name
        self.workspace = workspace

    def complete(self, system, prompt, *, task="", image_png_b64=None, max_tokens=2000) -> str:
        if store.usage_today("all") >= config.daily_ai_limit():
            raise LimitError("This demo has reached its AI budget for today. Please come back tomorrow.")
        if store.usage_today(f"ws:{self.workspace}") >= config.workspace_daily_ai_limit():
            raise LimitError("You have reached today's limit for AI requests on this demo. Please come back tomorrow.")
        # Count before calling, so a burst of parallel requests cannot slip past the cap.
        store.usage_add("all")
        store.usage_add(f"ws:{self.workspace}")
        return self.inner.complete(system, prompt, task=task, image_png_b64=image_png_b64, max_tokens=max_tokens)
