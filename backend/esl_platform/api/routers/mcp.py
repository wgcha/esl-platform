"""MCP Streamable HTTP(무상태) 전송 — ``POST /mcp/stream``(계약 esl_mcp.md §2)와 사용 기록 조회 ``GET /mcp/audit``(§3.1).
openapi 에는 넣지 않는다.

요청 = JSON-RPC 2.0 메시지 1개, 응답 application/json. 세션 id·SSE·배치 없음. 도구는 services/mcp_tools.py.
"""

from __future__ import annotations

import json
import logging
import math
import re
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from ... import __version__
from ...core.auth import Principal
from ...core.errors import DomainError
from ..context import AppContext
from ..deps import MCP_TOKEN_PREFIX, client_bearer, get_ctx, get_principal
from ..services import mcp_audit, mcp_limits, mcp_tools

router = APIRouter(tags=["mcp"])
log = logging.getLogger("esl_platform.api.mcp")

PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
MAX_BODY_BYTES = 256 * 1024
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL = -32700, -32600, -32601, -32602, -32603
RATE_LIMITED = -32000       # 서버 정의 오류(도구 호출이 아닌 요청의 분당 제한)


class _RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


_SURROGATE = re.compile(r"[\ud800-\udfff]")      # 짝 없는 서로게이트: UTF-8 로 되돌려 보낼 수 없다


def _bad_names(params: dict[str, Any]) -> bool:
    """도구 이름이나 객체 키(인수 이름)에 서로게이트가 있는지(재귀 없이)."""
    name = params.get("name")
    if isinstance(name, str) and _SURROGATE.search(name):
        return True
    stack: list[Any] = [params]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            if any(_SURROGATE.search(k) for k in v):
                return True
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return False


def _result(mid: Any, result: dict[str, Any]) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": mid, "result": result})


def _error(mid: Any, code: int, message: str, status: int = 200) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}, status_code=status)


async def _body(request: Request) -> bytes:
    """본문을 상한까지만 읽는다(Content-Length 가 없거나 틀려도 넘으면 413)."""
    too_large = DomainError("PAYLOAD_TOO_LARGE", f"요청 본문은 {MAX_BODY_BYTES // 1024} KiB 이하여야 합니다", status=413)
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise too_large
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_BODY_BYTES:
            raise too_large
    return bytes(buf)


def _authenticate(request: Request) -> Principal:
    """esl_at_ Bearer 만. 그 밖의 자격(업로드용 esl_ct_·세션 쿠키·다른 Bearer)은 대시보드에 묻지 않고 거부."""
    if (client_bearer(request) or "").startswith(MCP_TOKEN_PREFIX):
        return get_principal(request)
    if request.headers.get("authorization") or request.cookies.get(get_ctx(request).settings.auth.cookie_name):
        raise DomainError("CLIENT_TOKEN_REQUIRED", "MCP 는 MCP 전용 연결로만 쓸 수 있습니다. ESL_mcp.bat 으로 연결하세요",
                          status=403)
    raise DomainError("AUTHENTICATION_REQUIRED", "MCP 연결이 필요합니다. ESL_mcp.bat 으로 연결하세요", status=401)


def _initialize(ctx: AppContext, principal: Principal, params: dict[str, Any]) -> dict[str, Any]:
    want = params.get("protocolVersion")
    name = mcp_tools.project_name(ctx, principal)
    return {"protocolVersion": want if want in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[-1],
            "capabilities": {"tools": {}}, "serverInfo": {"name": "esl-platform", "version": __version__},
            "instructions": f"ESL 해석 결과를 조회하고 작업을 실행하는 연결입니다. 프로젝트 '{name}' 의 자료만 보입니다. "
                            "먼저 list_cases 로 Case 를 찾으세요. 작업 실행은 plan_job 결과를 사용자에게 보여 주고 동의를 받은 뒤 "
                            "run_job 으로 하세요."}


# 무상태라 initialize 의 clientInfo.name 을 토큰별로 기억해 사용 기록에 적는다(표시용 — 판단에 쓰지 않음, 재시작하면 비움)
_client_names: dict[str, str] = {}


def _remember_client(principal: Principal, params: dict[str, Any]) -> None:
    info = params.get("clientInfo")
    name = info.get("name") if isinstance(info, dict) else None
    if isinstance(name, str) and name.strip():
        if len(_client_names) > 10_000:
            _client_names.clear()
        _client_names[principal.client_token_id] = re.sub(r"[^A-Za-z0-9 ._-]", "_", name.strip())[:64]


def _count(ctx: AppContext, principal: Principal) -> DomainError | None:
    try:
        mcp_limits.hit(principal.client_token_id, "requests", ctx.settings.mcp.requests_per_min)
    except DomainError as exc:
        return exc
    return None


def _dispatch(ctx: AppContext, principal: Principal, method: str, params: dict[str, Any], denied: DomainError | None
              ) -> dict[str, Any]:
    if denied is not None and method != "tools/call":
        raise _RpcError(RATE_LIMITED, f"{denied.code}: {denied.message}")
    if method == "initialize":
        _remember_client(principal, params)
        return _initialize(ctx, principal, params)
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": mcp_tools.definitions()}
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise _RpcError(INVALID_PARAMS, "params 형식이 올바르지 않습니다(name 문자열, arguments 객체)")
        tool = mcp_tools.TOOLS.get(name)
        if tool is None:
            raise _RpcError(INVALID_PARAMS, f"모르는 도구입니다: {name[:100]}")
        text, is_error = mcp_tools.call(ctx, principal, tool, arguments, denied=denied,
                                        client_name=_client_names.get(principal.client_token_id))
        return {"content": [{"type": "text", "text": text}], "isError": is_error}
    raise _RpcError(METHOD_NOT_FOUND, f"모르는 method 입니다: {method[:100]}")


def _valid_id(mid: Any) -> bool:
    if mid is None or isinstance(mid, str):
        return True
    return isinstance(mid, (int, float)) and not isinstance(mid, bool) and (isinstance(mid, int) or math.isfinite(mid))


@router.post("/mcp/stream", include_in_schema=False)
async def stream(request: Request) -> Response:
    ctx = get_ctx(request)
    if not ctx.settings.mcp.enabled:
        raise DomainError("MCP_DISABLED", "MCP 연결이 꺼져 있습니다(설정 mcp.enabled)", status=404)
    if "origin" in request.headers:
        raise DomainError("MCP_ORIGIN_FORBIDDEN", "브라우저에서는 MCP 를 쓸 수 없습니다", status=403)
    principal = await run_in_threadpool(_authenticate, request)
    denied = _count(ctx, principal)           # 알림·형식 오류도 요청으로 센다
    raw = await _body(request)
    try:
        msg = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return _error(None, PARSE_ERROR, "JSON 을 읽을 수 없습니다", status=400)
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _error(None, INVALID_REQUEST, "JSON-RPC 2.0 메시지 1개만 받습니다(배치 없음)")
    if "id" not in msg:                       # 알림
        return Response(status_code=202)
    mid = msg["id"]
    if not _valid_id(mid) or (isinstance(mid, str) and _SURROGATE.search(mid)):
        return _error(None, INVALID_REQUEST, "id 형식이 올바르지 않습니다")
    if _SURROGATE.search(msg["method"]):
        return _error(mid, INVALID_REQUEST, "method 에 쓸 수 없는 글자가 있습니다")
    params = msg.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _error(mid, INVALID_PARAMS, "params 는 객체여야 합니다")
    if _bad_names(params):
        return _error(mid, INVALID_PARAMS, "도구 이름·인수 이름에 쓸 수 없는 글자가 있습니다")
    try:
        return _result(mid, await run_in_threadpool(_dispatch, ctx, principal, msg["method"], params, denied))
    except _RpcError as exc:
        return _error(mid, exc.code, exc.message)
    except Exception:
        log.exception("MCP %s 오류", msg["method"])
        return _error(mid, INTERNAL, "서버 내부 오류가 발생했습니다")


@router.get("/mcp/stream", include_in_schema=False)
@router.delete("/mcp/stream", include_in_schema=False)
def stream_not_allowed() -> Response:
    """SSE·세션 없음. 경로를 선언해 두어야 화면 정적 파일 마운트가 GET 을 받지 않는다."""
    raise DomainError("METHOD_NOT_ALLOWED", "허용되지 않는 메서드입니다", status=405)


@router.get("/mcp/audit", include_in_schema=False)
def audit(request: Request, limit: int = Query(default=50, ge=1, le=200), cursor: str | None = Query(default=None, max_length=512),
          principal: Principal = Depends(get_principal)) -> dict[str, Any]:
    """MCP 사용 기록(최신순). 전역 관리자 세션만."""
    return mcp_audit.list_audit(get_ctx(request), principal, limit, cursor)
