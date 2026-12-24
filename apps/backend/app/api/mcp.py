"""MCP server at POST /api/mcp (Streamable HTTP, stateless).

Speaks two generations of the protocol so both current and older clients work:
  - 2026-07-28: no handshake. Each request carries its version and client info.
  - 2025-11-25 and earlier: the client opens with `initialize`.

There are no sessions and no server-to-client stream, so any instance can answer
any request. Auth is an API key from Settings, sent as `Authorization: Bearer ifk_...`.
Spec: https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http
"""

import contextlib
import json
import logging
import uuid
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.api_keys import resolve_api_key
from app.config import settings
from app.database.session import get_db
from app.dependencies import access_to
from app.middleware.rate_limit import limiter
from app.models.dataset import Dataset
from app.services import audit, mcp_tools

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mcp", tags=["mcp"])

MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26")
_META = "io.modelcontextprotocol/"
_SERVER = {"name": settings.MCP_SERVER_NAME, "title": "InsightFlow", "version": "1.0.0"}
_INSTRUCTIONS = (
    "Business data with receipts. Call list_datasets first, then describe_dataset to see columns, "
    "measures and business rules. Use ask_dataset for a question, investigate_change for why a number "
    "moved, check_figures to test a draft before you send it, and run_sql when you need exact control. "
    "Answers carry a grade, the SQL behind them and data_loaded_at, when the data was last read: pass all three on. "
    "An investigation shows where a change sits, not what caused it."
)
_TOOL_TTL_MS = 3_600_000


class RpcError(Exception):
    def __init__(self, code: int, message: str, *, http: int = 200, data: Any = None):
        super().__init__(message)
        self.code, self.message, self.http, self.data = code, message, http, data


def _error(request_id: Any, exc: RpcError) -> JSONResponse:
    error: dict[str, Any] = {"code": exc.code, "message": exc.message}
    if exc.data is not None:
        error["data"] = exc.data
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": error}, status_code=exc.http)


def _origin_allowed(request: Request) -> bool:
    """Browsers send Origin; MCP clients usually do not. Block other sites' pages."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    if origin == settings.FRONTEND_URL.rstrip("/"):
        return True
    host = urlsplit(origin).hostname
    return settings.ENVIRONMENT == "development" and host in ("localhost", "127.0.0.1")


def _check_modern_headers(request: Request, body: dict[str, Any], version: str) -> None:
    """Headers must repeat what the body says, so a proxy cannot be fooled by either."""

    def mismatch(name: str) -> RpcError:
        return RpcError(-32020, f"Header {name} is missing or does not match the request body", http=400)

    if request.headers.get("mcp-protocol-version") != version:
        raise mismatch("MCP-Protocol-Version")
    if request.headers.get("mcp-method") != body.get("method"):
        raise mismatch("Mcp-Method")
    if body.get("method") == "tools/call":
        name = (body.get("params") or {}).get("name")
        if request.headers.get("mcp-name") != name:
            raise mismatch("Mcp-Name")


async def _dataset_name(db: AsyncSession, workspace: Any, given: Any) -> str | None:
    """What people call it, for the activity log. An id that is not one of theirs is kept as it was sent."""
    name = None
    with contextlib.suppress(ValueError):
        name = await db.scalar(
            select(Dataset.name).where(Dataset.id == uuid.UUID(str(given)), Dataset.workspace_id == workspace.id)
        )
    return name or (str(given)[:80] if given else None)


async def _call_tool(params: dict[str, Any], db: AsyncSession, user: Any, workspace: Any) -> dict[str, Any]:
    tool = mcp_tools.TOOLS.get(str(params.get("name") or ""))
    if not tool:
        raise RpcError(-32602, f"Unknown tool: {params.get('name')}")
    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        raise RpcError(-32602, "arguments must be an object")
    about = str(args.get("question") or args.get("sql") or args.get("metric") or "")[:300]
    audit.record(
        db, workspace.id, user, "mcp.called", tool.name, via="mcp", asked=about,
        dataset=await _dataset_name(db, workspace, args.get("dataset_id")),
    )
    await db.commit()
    try:
        data = await tool.run(db, user, workspace, args)
    except mcp_tools.ToolError as exc:
        # The model can read this and try again, so it is a result and not a protocol error.
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    except Exception:
        logger.exception("MCP tool %s failed", tool.name)
        return {
            "content": [{"type": "text", "text": "The tool failed on our side. Try again."}],
            "isError": True,
        }
    return {
        "content": [{"type": "text", "text": json.dumps(data, default=str, ensure_ascii=False)}],
        "structuredContent": json.loads(json.dumps(data, default=str)),
        "isError": False,
    }


@router.post("")
@limiter.limit("120/minute")
async def mcp_endpoint(request: Request, db: AsyncSession = Depends(get_db)) -> Response:
    if not _origin_allowed(request):
        return JSONResponse({"error": "Origin not allowed"}, status_code=403)

    header = request.headers.get("authorization") or ""
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    key = await resolve_api_key(token, db) if token else None
    if not key:
        return JSONResponse(
            {"error": "Send an API key from Settings as a Bearer token"},
            status_code=401, headers={"WWW-Authenticate": 'Bearer realm="insightflow"'},
        )

    try:
        body = json.loads(await request.body())
        json.dumps(body, ensure_ascii=False).encode()  # half of a character pair cannot be stored or sent on
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        return _error(None, RpcError(-32700, "Body is not valid JSON", http=400))
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0" or not isinstance(body.get("method"), str):
        return _error(None, RpcError(-32600, "Expected one JSON-RPC 2.0 request", http=400))
    if "id" not in body:
        return Response(status_code=202)  # a notification: nothing to say back

    request_id, method = body["id"], body["method"]
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    meta = params.get("_meta")
    version = meta.get(f"{_META}protocolVersion") if isinstance(meta, dict) else None
    modern = version is not None
    try:
        if modern:
            if version != MODERN:
                raise RpcError(
                    -32022, "Unsupported protocol version", http=400,
                    data={"supported": [MODERN], "requested": version},
                )
            _check_modern_headers(request, body, version)
        result = await _dispatch(method, params, modern, db, key)
    except RpcError as exc:
        return _error(request_id, exc)
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": result})


async def _dispatch(
    method: str, params: dict[str, Any], modern: bool, db: AsyncSession, key: Any
) -> dict[str, Any]:
    if modern and method == "server/discover":
        return {
            "resultType": "complete",
            "supportedVersions": [MODERN],
            "capabilities": {"tools": {}},
            "instructions": _INSTRUCTIONS,
            "ttlMs": _TOOL_TTL_MS,
            "cacheScope": "public",
            "_meta": {f"{_META}serverInfo": _SERVER},
        }
    if not modern and method == "initialize":
        asked = params.get("protocolVersion")
        return {
            "protocolVersion": asked if asked in LEGACY else LEGACY[0],
            "capabilities": {"tools": {}},
            "serverInfo": _SERVER,
            "instructions": _INSTRUCTIONS,
        }
    if not modern and method == "ping":
        return {}
    if method == "tools/list":
        listing: dict[str, Any] = {"tools": [t.describe() for t in mcp_tools.TOOLS.values()]}
        if modern:
            listing |= {"resultType": "complete", "ttlMs": _TOOL_TTL_MS, "cacheScope": "public"}
        return listing
    if method == "tools/call":
        user, workspace_id = key
        try:
            # Checked on every call, so removing someone also stops the keys they made.
            workspace = (await access_to(db, user, workspace_id)).workspace
        except HTTPException as exc:
            raise RpcError(-32603, "This key's owner is no longer in its workspace") from exc
        result = await _call_tool(params, db, user, workspace)
        return {"resultType": "complete", **result} if modern else result
    raise RpcError(-32601, f"Method not found: {method}", http=404 if modern else 200)


@router.get("")
@router.delete("")
async def no_stream() -> Response:
    """There is no server-to-client stream and no session to end."""
    return Response(status_code=405, headers={"Allow": "POST"})
