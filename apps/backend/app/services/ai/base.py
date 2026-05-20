"""LLM provider abstraction."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class LLMRequest:
    system_prompt: str
    user_prompt: str
    cacheable_prefix: str | None = None
    response_schema: dict[str, Any] | None = None
    max_tokens: int = 2048
    temperature: float = 0.2
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResponse:
    text: str
    parsed: dict[str, Any] | None
    tokens_in: int
    tokens_out: int
    cache_hit: bool
    provider: str
    raw: dict[str, Any] | None = None


class BaseLLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def complete(self, req: LLMRequest) -> LLMResponse: ...

    @abstractmethod
    async def embed(self, text: str) -> list[float]: ...

    @property
    @abstractmethod
    def embedding_dim(self) -> int: ...
