"""Gemini over plain REST (the google-generativeai SDK is end-of-life)."""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx

from app.config import settings
from app.services.ai.base import BaseLLMProvider, LLMError, LLMRequest, LLMResponse

_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def safe_parse_json(text: str) -> Any | None:
    """Parse JSON, tolerating code fences and stray text around one object."""
    cleaned = _FENCE_RE.sub("", text or "").strip()
    if not cleaned:
        return None
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if 0 <= start < end:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                return None
        return None


_client: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


def _http() -> httpx.AsyncClient:
    """One client for the process, so calls reuse the connection.

    A new client loads the certificates and does the TLS handshake again, which is most of a
    second on a small server. A client belongs to one event loop, so a new loop gets a new one.
    """
    global _client
    loop = asyncio.get_running_loop()
    if _client is None or _client[0] is not loop or _client[1].is_closed:
        _client = loop, httpx.AsyncClient(
            timeout=settings.LLM_TIMEOUT_SECONDS,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=5, keepalive_expiry=180),
        )
    return _client[1]


def _error(model: str, resp: httpx.Response) -> LLMError:
    """What went wrong, and how long Google asked us to wait."""
    message, wait = resp.text, None
    try:
        error = resp.json()["error"]
        message = error["message"]
        for detail in error.get("details", []):
            if match := re.fullmatch(r"([\d.]+)s", str(detail.get("retryDelay", ""))):
                wait = float(match[1])
            # The day's allowance is gone. The delay sent with it is a few seconds, which is no help.
            if any("PerDay" in str(v.get("quotaId", "")) for v in detail.get("violations", [])):
                wait = 3600.0
                break
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    if wait is None and resp.headers.get("retry-after", "").isdigit():
        wait = float(resp.headers["retry-after"])
    return LLMError(f"{model} returned HTTP {resp.status_code}: {message[:300]}", status=resp.status_code, retry_after=wait)


class GeminiProvider(BaseLLMProvider):
    def __init__(self, model_id: str):
        self.name = model_id
        self._model_id = model_id

    async def _post(self, model: str, method: str, body: dict[str, Any]) -> dict[str, Any]:
        if not settings.GOOGLE_GEMINI_API_KEY:
            raise LLMError("GOOGLE_GEMINI_API_KEY is not set")
        resp = await _http().post(
            f"{_BASE_URL}/{model}:{method}",
            headers={"x-goog-api-key": settings.GOOGLE_GEMINI_API_KEY},
            json=body,
        )
        if resp.status_code != 200:
            raise _error(model, resp)
        return resp.json()

    async def complete(self, req: LLMRequest) -> LLMResponse:
        effort = req.effort
        if effort == "minimal" and "lite" not in self._model_id:
            effort = "low"  # only the Lite models accept "minimal"
        config: dict[str, Any] = {
            "maxOutputTokens": req.output_limit,
            "thinkingConfig": {"thinkingLevel": effort},
        }
        if req.response_schema:
            config["responseMimeType"] = "application/json"
            config["responseJsonSchema"] = req.response_schema

        system = "\n\n".join(p for p in (req.cacheable_prefix, req.system_prompt) if p)
        data = await self._post(self._model_id, "generateContent", {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": req.user_prompt}]}],
            "generationConfig": config,
        })

        candidate = (data.get("candidates") or [{}])[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        finish = candidate.get("finishReason", "no_candidates")
        if not text or finish == "MAX_TOKENS":
            raise LLMError(f"{self.name} gave no complete answer (finish_reason={finish})")
        parsed = safe_parse_json(text) if req.response_schema else None
        if req.response_schema and parsed is None:
            raise LLMError(f"{self.name} did not return valid JSON")

        usage = data.get("usageMetadata") or {}
        return LLMResponse(
            text=text,
            parsed=parsed,
            tokens_in=usage.get("promptTokenCount", 0),
            tokens_out=usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
            cache_hit=False,
            provider=self.name,
        )
