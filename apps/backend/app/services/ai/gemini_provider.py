"""Gemini provider (Flash + Pro variants)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

import google.generativeai as genai

from app.config import settings
from app.services.ai.base import BaseLLMProvider, LLMRequest, LLMResponse

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)

# Probed once on first failure: if the installed google-generativeai SDK is too old
# to know thinking_config, skip it on all subsequent calls.
_THINKING_CONFIG_SUPPORTED: bool | None = None


def _strip_fences(text: str) -> str:
    return _FENCE_RE.sub("", text).strip()


def _extract_response_text(resp: Any) -> str:
    """Read text from Gemini response without raising on empty parts.

    The SDK's `.text` accessor raises ValueError when the response has no Part
    (e.g. MAX_TOKENS reached, SAFETY block, or thinking ate the whole budget).
    Walk candidates -> content.parts manually instead.
    """
    candidates = getattr(resp, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        if not content:
            continue
        parts = getattr(content, "parts", None) or []
        for part in parts:
            t = getattr(part, "text", None)
            if t:
                return t.strip()
    return ""


def _finish_reason(resp: Any) -> str:
    candidates = getattr(resp, "candidates", None) or []
    if not candidates:
        return "no_candidates"
    fr = getattr(candidates[0], "finish_reason", None)
    return str(fr) if fr is not None else "unknown"


def _safe_parse_json(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = _strip_fences(text)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Try to extract the first JSON object substring
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                return None
        return None


class GeminiProvider(BaseLLMProvider):
    def __init__(self, variant: str = "flash"):
        self.variant = variant
        self.name = f"gemini-{variant}"
        if not settings.GOOGLE_GEMINI_API_KEY:
            logger.warning("GOOGLE_GEMINI_API_KEY not set — AI calls will fail")
        else:
            genai.configure(api_key=settings.GOOGLE_GEMINI_API_KEY)
        # Profile B (free tier): Flash variants only. Pro is paid since Apr 2026.
        # The router falls back to flash for any "pro" request when Pro isn't available.
        if variant == "flash":
            model_id = "gemini-2.5-flash"
        elif variant == "pro":
            # Try 2.5-pro (paid); if user lacks billing, the router's failover
            # will catch the 429/403 and re-issue against flash.
            model_id = "gemini-2.5-pro"
        else:
            model_id = "gemini-2.5-flash-lite"
        self._model_id = model_id

    async def complete(self, req: LLMRequest) -> LLMResponse:
        full_prompt = ""
        if req.cacheable_prefix:
            full_prompt += req.cacheable_prefix + "\n\n"
        full_prompt += req.system_prompt + "\n\n" + req.user_prompt

        global _THINKING_CONFIG_SUPPORTED
        generation_config: dict[str, Any] = {
            "temperature": req.temperature,
            "max_output_tokens": req.max_tokens,
        }
        if req.response_schema:
            generation_config["response_mime_type"] = "application/json"
        # 2.5-flash is a "thinking" model — by default it spends output tokens on
        # internal reasoning before emitting visible text. For our deterministic
        # template-filling prompts (NL→SQL, EDA summary, insights), disable it to
        # save tokens and avoid MAX_TOKENS truncation. (thinking_budget=0 disables
        # thinking on 2.5 models — but only newer SDKs know the field.)
        if _THINKING_CONFIG_SUPPORTED is not False:
            generation_config["thinking_config"] = {"thinking_budget": 0}

        def _build_call(cfg: dict[str, Any]):
            mdl = genai.GenerativeModel(self._model_id, generation_config=cfg)
            return lambda: mdl.generate_content(full_prompt)

        try:
            resp = await asyncio.to_thread(_build_call(generation_config))
            if _THINKING_CONFIG_SUPPORTED is None:
                _THINKING_CONFIG_SUPPORTED = True
        except (TypeError, ValueError) as exc:
            if "thinking_config" in str(exc):
                _THINKING_CONFIG_SUPPORTED = False
                generation_config.pop("thinking_config", None)
                logger.info("google-generativeai SDK doesn't support thinking_config — disabled")
                resp = await asyncio.to_thread(_build_call(generation_config))
            else:
                raise
        text = _extract_response_text(resp)
        parsed = _safe_parse_json(text) if req.response_schema else None

        usage = getattr(resp, "usage_metadata", None)
        tokens_in = getattr(usage, "prompt_token_count", 0) if usage else 0
        tokens_out = getattr(usage, "candidates_token_count", 0) if usage else 0

        if not text:
            # Surface a clean error rather than ValueError from .text accessor;
            # the router uses this to trigger failover.
            finish = _finish_reason(resp)
            raise RuntimeError(f"gemini returned empty response (finish_reason={finish})")

        return LLMResponse(
            text=text,
            parsed=parsed,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cache_hit=False,
            provider=self.name,
        )

    async def embed(self, text: str) -> list[float]:
        if not settings.GOOGLE_GEMINI_API_KEY:
            return [0.0] * self.embedding_dim
        # gemini-embedding-001 is 3072d native but supports output_dimensionality.
        # text-embedding-004 is 768d. Try the new model first; truncate/zero-pad to 768
        # so the cache schema (pgvector(768)) accepts any provider's output.
        candidates = [
            ("models/gemini-embedding-001", {"output_dimensionality": 768}),
            ("models/text-embedding-004", {}),
            ("models/embedding-001", {}),
        ]
        for model_name, extra in candidates:
            try:
                def _call(m=model_name, e=extra) -> Any:
                    return genai.embed_content(
                        model=m, content=text, task_type="retrieval_query", **e
                    )
                result = await asyncio.to_thread(_call)
                vec = result.get("embedding") or []
                if vec:
                    if len(vec) > self.embedding_dim:
                        vec = vec[: self.embedding_dim]
                    elif len(vec) < self.embedding_dim:
                        vec = list(vec) + [0.0] * (self.embedding_dim - len(vec))
                    return list(vec)
            except Exception as exc:
                logger.debug("Embed via %s failed: %s", model_name, exc)
                continue
        logger.warning("All embedding model candidates failed — returning zero vector (cache disabled)")
        return [0.0] * self.embedding_dim

    @property
    def embedding_dim(self) -> int:
        return 768  # pgvector column dim; we pad/truncate provider output to this
