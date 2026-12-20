"""The one interface every AI provider implements.

To add a provider: subclass LLMProvider in a new file and register it in
app/llm/__init__.py. Nothing else in the codebase talks to a model directly.
"""
from __future__ import annotations

class LLMError(Exception):
    """Raised when a provider is misconfigured or its API call fails."""


class LLMProvider:
    name = "base"

    def complete(
        self,
        system: str,
        prompt: str,
        *,
        task: str = "",
        image_png_b64: str | None = None,
        max_tokens: int = 2000,
    ) -> str:
        """Return the model's text reply.

        task is a short label for the kind of request (e.g. "flow"); real
        providers ignore it, the mock provider uses it to shape its reply.
        """
        raise NotImplementedError
