"""Provider router + failover wrapper."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.config import settings
from app.services.ai.base import BaseLLMProvider, LLMRequest, LLMResponse
from app.services.ai.gemini_provider import GeminiProvider

logger = logging.getLogger(__name__)


def _build_registry() -> dict[str, BaseLLMProvider]:
    registry: dict[str, BaseLLMProvider] = {
        "gemini-flash": GeminiProvider("flash"),
        "gemini-pro": GeminiProvider("pro"),
    }
    if settings.ANTHROPIC_API_KEY:
        try:
            from app.services.ai.claude_provider import ClaudeProvider
            registry["claude"] = ClaudeProvider()
            logger.info("ClaudeProvider registered (model: claude-sonnet-4-6)")
        except Exception as exc:
            logger.warning("ClaudeProvider init failed — Claude unavailable: %s", exc)
    return registry


def _is_pro_available() -> bool:
    """Hint for the router — Profile B free tier doesn't have Pro access."""
    from app.config import settings
    return settings.DEPLOYMENT_PROFILE == "production" or settings.LLM_DEFAULT_PROVIDER == "gemini-pro"


_REGISTRY = _build_registry()


def select_provider(*, kind: str, question: str = "") -> str:
    """kind: 'nl_to_sql' | 'summary' | 'insight_narrative' | 'metric_autogen'."""
    if settings.LLM_DEFAULT_PROVIDER == "claude" and "claude" not in _REGISTRY:
        logger.warning("LLM_DEFAULT_PROVIDER=claude but no Claude provider — falling back")
        return "gemini-flash"
    if kind in ("summary", "metric_autogen", "insight_narrative"):
        # Long-context / prose generation — Pro on Profile A, Flash on Profile B (Pro is paid only)
        return "gemini-pro" if _is_pro_available() else "gemini-flash"
    if kind == "nl_to_sql":
        q = question.lower()
        if any(w in q for w in ("why", "explain", "compare", "predict")) or len(question) > 100:
            # Profile A would route to Claude here
            return settings.LLM_DEFAULT_PROVIDER
        return settings.LLM_DEFAULT_PROVIDER
    return settings.LLM_DEFAULT_PROVIDER


async def complete_with_failover(req: LLMRequest, *, kind: str, question: str = "") -> LLMResponse:
    primary = select_provider(kind=kind, question=question)
    provider = _REGISTRY.get(primary) or _REGISTRY["gemini-flash"]
    try:
        return await provider.complete(req)
    except Exception as exc:
        logger.warning("Primary provider %s failed: %s — failing over", primary, exc)
        failover = _REGISTRY.get(settings.LLM_FAILOVER_PROVIDER) or _REGISTRY["gemini-flash"]
        try:
            await asyncio.sleep(2)
            return await failover.complete(req)
        except Exception as exc2:
            logger.exception("Failover also failed: %s", exc2)
            raise


async def embed(text: str) -> tuple[list[float], int]:
    """Returns (embedding vector, dim)."""
    provider_name = "gemini-flash"  # Profile B — Google embeddings, 768d
    provider = _REGISTRY[provider_name]
    vec = await provider.embed(text)
    return vec, provider.embedding_dim


def get_provider(name: str) -> BaseLLMProvider:
    return _REGISTRY[name]
