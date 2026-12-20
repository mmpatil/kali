from __future__ import annotations

from .. import config
from .base import LLMError, LLMProvider


def get_provider() -> LLMProvider:
    """Build the provider named by LLM_PROVIDER. Add new providers here."""
    name = config.llm_provider_name()
    if name == "mock":
        from .mock_provider import MockProvider
        return MockProvider()
    if name == "anthropic":
        from .anthropic_provider import AnthropicProvider
        return AnthropicProvider()
    if name == "openai":
        from .openai_provider import OpenAIProvider
        return OpenAIProvider()
    raise LLMError(f"Unknown LLM_PROVIDER '{name}'. Use mock, anthropic or openai.")


__all__ = ["LLMError", "LLMProvider", "get_provider"]
