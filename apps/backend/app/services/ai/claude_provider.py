"""Anthropic Claude provider (Profile A — requires ANTHROPIC_API_KEY)."""
from __future__ import annotations

import json
import logging
from typing import Any

from app.config import settings
from app.services.ai.base import BaseLLMProvider, LLMRequest, LLMResponse

logger = logging.getLogger(__name__)

MODEL_ID = "claude-sonnet-4-6"

NL_QUERY_TOOL: dict[str, Any] = {
    "name": "emit_nl_query_result",
    "description": "Return the SQL, chart config, insight, confidence, and followups for the user question.",
    "input_schema": {
        "type": "object",
        "properties": {
            "sql": {"type": "string"},
            "chart_type": {
                "type": "string",
                "enum": ["bar", "line", "pie", "scatter", "heatmap", "histogram", "area", "table"],
            },
            "chart_config": {"type": "object"},
            "insight": {"type": "string"},
            "confidence": {"type": "number"},
            "followups": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        },
        "required": ["sql", "chart_type", "chart_config", "insight", "confidence", "followups"],
    },
}


class ClaudeProvider(BaseLLMProvider):
    name = MODEL_ID

    def __init__(self) -> None:
        if not settings.ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY is not set — cannot initialise ClaudeProvider")
        try:
            from anthropic import AsyncAnthropic
        except ImportError as exc:
            raise RuntimeError("anthropic package not installed — run: pip install anthropic") from exc

        from anthropic import AsyncAnthropic as _AC
        self._client = _AC(api_key=settings.ANTHROPIC_API_KEY)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        from anthropic import AsyncAnthropic  # noqa: F401 — imported for type checking

        # Build system block: cacheable schema prefix + static instructions.
        system_blocks: list[dict[str, Any]] = []
        if req.cacheable_prefix:
            system_blocks.append({
                "type": "text",
                "text": req.cacheable_prefix,
                "cache_control": {"type": "ephemeral"},
            })
        system_blocks.append({"type": "text", "text": req.system_prompt})

        # If a response schema is provided, use structured tool_use output so the
        # response is already a parsed dict (no markdown fence stripping needed).
        use_tool = req.response_schema is not None

        kwargs: dict[str, Any] = {
            "model": MODEL_ID,
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
            "system": system_blocks,
            "messages": [{"role": "user", "content": req.user_prompt}],
        }

        if use_tool:
            kwargs["tools"] = [NL_QUERY_TOOL]
            kwargs["tool_choice"] = {"type": "tool", "name": "emit_nl_query_result"}

        resp = await self._client.messages.create(**kwargs)

        tokens_in: int = resp.usage.input_tokens
        tokens_out: int = resp.usage.output_tokens
        cache_hit: bool = getattr(resp.usage, "cache_read_input_tokens", 0) > 0

        if use_tool:
            # Structured tool_use: result is in content[0].input as a dict.
            tool_block = next(
                (b for b in resp.content if getattr(b, "type", None) == "tool_use"),
                None,
            )
            if tool_block is None:
                raise RuntimeError("Claude returned no tool_use block")
            parsed: dict[str, Any] | None = tool_block.input  # already a dict
            text = json.dumps(parsed)
        else:
            text_block = next(
                (b for b in resp.content if getattr(b, "type", None) == "text"),
                None,
            )
            text = text_block.text if text_block else ""
            parsed = None

        return LLMResponse(
            text=text,
            parsed=parsed,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cache_hit=cache_hit,
            provider=MODEL_ID,
        )

    @property
    def embedding_dim(self) -> int:
        # Claude doesn't provide embeddings — this provider is NL→SQL only.
        # Embeddings are handled by GeminiProvider or OpenAI.
        return 0

    async def embed(self, text: str) -> list[float]:
        raise NotImplementedError("ClaudeProvider does not support embeddings")
