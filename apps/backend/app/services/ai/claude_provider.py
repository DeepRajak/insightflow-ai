"""Anthropic Claude provider (optional: needs ANTHROPIC_API_KEY)."""
from __future__ import annotations

import logging
from typing import Any

from app.config import settings
from app.services.ai.base import BaseLLMProvider, LLMError, LLMRequest, LLMResponse
from app.services.ai.gemini_provider import safe_parse_json

logger = logging.getLogger(__name__)


class ClaudeProvider(BaseLLMProvider):
    def __init__(self) -> None:
        if not settings.ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        from anthropic import AsyncAnthropic

        self.name = settings.ANTHROPIC_MODEL
        self._client = AsyncAnthropic(
            api_key=settings.ANTHROPIC_API_KEY, timeout=settings.LLM_TIMEOUT_SECONDS,
            max_retries=0,  # router.py decides when to try again
        )

    async def complete(self, req: LLMRequest) -> LLMResponse:
        system: list[dict[str, Any]] = []
        if req.cacheable_prefix:
            system.append({
                "type": "text",
                "text": req.cacheable_prefix,
                "cache_control": {"type": "ephemeral"},
            })
        system.append({"type": "text", "text": req.system_prompt})

        extra: dict[str, Any] = {}
        if req.response_schema:
            extra["output_config"] = {
                "format": {"type": "json_schema", "schema": req.response_schema}
            }
        from anthropic import APIConnectionError, APIStatusError

        try:
            resp = await self._client.messages.create(
                model=self.name,
                max_tokens=req.output_limit,
                system=system,  # type: ignore[arg-type]
                messages=[{"role": "user", "content": req.user_prompt}],
                extra_body=extra or None,
            )
        except APIStatusError as exc:
            wait = exc.response.headers.get("retry-after", "")
            raise LLMError(
                f"{self.name} returned HTTP {exc.status_code}: {exc.message[:300]}",
                status=exc.status_code, retry_after=float(wait) if wait.isdigit() else None,
            ) from exc
        except APIConnectionError as exc:
            raise LLMError(f"{self.name} could not be reached", status=503) from exc
        # Anything but a clean finish (refusal, truncation, schema failure) goes to failover.
        if resp.stop_reason != "end_turn":
            raise LLMError(f"{self.name} stopped early: {resp.stop_reason}")
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        parsed = safe_parse_json(text) if req.response_schema else None
        if not text or (req.response_schema and parsed is None):
            raise LLMError(f"{self.name} gave no usable answer")
        return LLMResponse(
            text=text,
            parsed=parsed,
            tokens_in=resp.usage.input_tokens,
            tokens_out=resp.usage.output_tokens,
            cache_hit=(getattr(resp.usage, "cache_read_input_tokens", 0) or 0) > 0,
            provider=self.name,
        )
