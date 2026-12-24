"""Every AI call goes through here: limits first, then a model, then another when one is slow or down."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

import httpx

from app.config import settings
from app.services.ai import budget
from app.services.ai.base import AIBusy, BaseLLMProvider, LLMError, LLMRequest, LLMResponse
from app.services.ai.gemini_provider import GeminiProvider

logger = logging.getLogger(__name__)

_BUSY_STATUSES = frozenset({429, 500, 502, 503, 504})


@dataclass(frozen=True)
class Patience:
    """How long a kind of call may take, in seconds."""

    slot: float  # the longest wait for a free slot, or for as long as the provider asked
    each: float  # one try
    total: float
    waiting: bool = False  # a person is looking at the screen


# "narrate" and most background work have a version written by rules to fall back on, so they give up
# early. A question has none. Neither has a document check, which can need more than a minute's slots.
_PATIENCE = {
    "plan": Patience(12, 15, 30, waiting=True),
    "narrate": Patience(3, 10, 14, waiting=True),
    "document_check": Patience(65, settings.LLM_TIMEOUT_SECONDS, 130),
}
_DEFAULT = Patience(20, settings.LLM_TIMEOUT_SECONDS, 60)

_LEAST_SECONDS = 4  # not worth calling with less than this left after a wait
_REST_SECONDS = 30
_resting: dict[str, float] = {}  # it was too slow, so until then the other models go first
_refused: dict[str, float] = {}  # it said itself not to call before then


def _build_registry() -> dict[str, BaseLLMProvider]:
    main = GeminiProvider(settings.GEMINI_MODEL)
    registry: dict[str, BaseLLMProvider] = {
        "gemini-flash": main,
        "gemini-pro": main,  # kept so existing env files still resolve
    }
    if settings.GEMINI_FALLBACK_MODEL:
        registry["gemini-fallback"] = GeminiProvider(settings.GEMINI_FALLBACK_MODEL)
    if settings.ANTHROPIC_API_KEY:
        try:
            from app.services.ai.claude_provider import ClaudeProvider

            registry["claude"] = ClaudeProvider()
        except Exception as exc:
            logger.warning("Claude is unavailable: %s", exc)
    return registry


_REGISTRY = _build_registry()


def provider_chain() -> list[BaseLLMProvider]:
    """Providers to try, in order. One that was just too slow goes last."""
    names = [settings.LLM_DEFAULT_PROVIDER, settings.LLM_FAILOVER_PROVIDER, "gemini-fallback"]
    chain: dict[str, BaseLLMProvider] = {}
    for name in names:
        provider = _REGISTRY.get(name)
        if provider:
            chain.setdefault(provider.name, provider)
    now = time.monotonic()
    return sorted(chain.values(), key=lambda p: _resting.get(p.name, 0) > now)


async def _call(
    provider: BaseLLMProvider, req: LLMRequest, give: Patience, deadline: float, *, patience: float
) -> LLMResponse:
    """Wait up to `patience` seconds until the model may be called, then call it once."""
    name = provider.name
    now = time.monotonic()
    patience = max(0, min(patience, deadline - now - _LEAST_SECONDS))
    wait = max(0, _refused.get(name, 0) - now)
    if wait > patience:
        raise AIBusy
    await asyncio.sleep(wait)
    counted = await budget.spend()
    try:
        await budget.slot(name, patience=patience - wait, waiting=give.waiting)
    except BaseException:
        await budget.give_back(counted)
        raise
    left = deadline - time.monotonic()
    try:
        async with asyncio.timeout(min(give.each, left)):
            resp = await provider.complete(req)
    except (TimeoutError, httpx.TimeoutException):
        if left >= give.each:
            _resting[name] = time.monotonic() + _REST_SECONDS
        raise
    except LLMError as exc:
        if exc.status == 429:
            _refused[name] = time.monotonic() + (exc.retry_after or 30)
        raise
    _resting.pop(name, None)
    return resp


def _is_busy(exc: Exception) -> bool:
    """Worth another try: refused, overloaded, or a kept-open connection the other side had closed."""
    slow = isinstance(exc, (TimeoutError, httpx.TimeoutException))
    return not slow and (
        isinstance(exc, (AIBusy, httpx.TransportError)) or getattr(exc, "status", None) in _BUSY_STATUSES
    )


async def complete_with_failover(req: LLMRequest, *, kind: str) -> LLMResponse:
    """Ask the first model that can take the call now. If none can, wait for one, once.

    Raises AIBusy, with a message to show, when no model could answer in time.
    """
    give = _PATIENCE.get(kind, _DEFAULT)
    deadline = time.monotonic() + give.total
    to_try = provider_chain()
    if not to_try:
        raise RuntimeError("No AI provider is configured")
    last: Exception = AIBusy()
    for patience in (0, give.slot):
        if patience and to_try:
            await asyncio.sleep(1)
        busy = []
        for provider in to_try:
            if time.monotonic() >= deadline - 1:
                break
            try:
                return await _call(provider, req, give, deadline, patience=patience)
            except budget.UsedUp:
                raise  # another model would count towards the same allowance
            except Exception as exc:
                last = exc
                if _is_busy(exc):
                    busy.append(provider)
                logger.warning("%s failed for %s (%s: %s)", provider.name, kind, type(exc).__name__, str(exc)[:200])
        to_try = busy
    if _is_busy(last) or isinstance(last, (TimeoutError, httpx.TimeoutException)):
        raise AIBusy from last
    raise last
