"""LLM provider abstraction."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

Effort = Literal["minimal", "low", "medium", "high"]

BUSY = "The AI is busy. Try again in a minute."


@dataclass
class LLMRequest:
    system_prompt: str
    user_prompt: str
    cacheable_prefix: str | None = None
    # A JSON Schema. Every object in it must list its properties, because the
    # stricter providers reject open-ended objects.
    response_schema: dict[str, Any] | None = None
    max_tokens: int = 2048
    # How hard the model should think. Sampling knobs (temperature, top_p) are
    # gone on purpose: current Gemini and Claude models reject or ignore them.
    effort: Effort = "low"

    @property
    def output_limit(self) -> int:
        """Thinking is billed against the same limit, so leave room for it, but not without end."""
        return self.max_tokens + {"minimal": 512, "low": 3072, "medium": 6144, "high": 12288}[self.effort]


@dataclass
class LLMResponse:
    text: str
    parsed: dict[str, Any] | None
    tokens_in: int
    tokens_out: int
    cache_hit: bool
    provider: str


class LLMError(RuntimeError):
    """The provider answered, but not with something usable.

    `retry_after` is how many seconds the provider asked us to wait.
    """

    def __init__(self, message: str, *, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class AIBusy(RuntimeError):
    """No model could take the call in time. The message is safe to show."""

    def __init__(self, message: str = BUSY):
        super().__init__(message)


class BaseLLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def complete(self, req: LLMRequest) -> LLMResponse: ...
