"""MCP 사용 기록 ``api_audit``(계약 esl_mcp.md §3.1): 실행 도구의 성공·실패, 권한·제한 거부, MCP 토큰 발급·폐기.

- 인수 값·경로·토큰 원문은 저장하지 않는다 — 대상·작업은 UUID 모양일 때만, 인수는 sha256 만.
- 기록 실패는 로그만 남기고 도구 결과를 바꾸지 않는다(도구 트랜잭션과 별도).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, delete, func, insert, literal, or_, select

from ...core.auth import Principal
from ...core.db.tables import api_audit, mcp_plans
from ...core.errors import forbidden
from ..context import AppContext
from .history import decode_cursor, encode_cursor

log = logging.getLogger("esl_platform.api.mcp")

OK = "OK"
_UUID = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_COLS = ("id", "occurred_at", "user_id", "username", "client_token_id", "project_id", "tool", "kind", "target_id", "job_id",
         "result_code", "duration_ms", "params_sha256", "client_name")


def digest(value: Any) -> str:
    """정규화 JSON(키 정렬) sha256."""
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def as_id(v: Any) -> str | None:
    return v if isinstance(v, str) and _UUID.fullmatch(v) else None


def record(ctx: AppContext, *, user_id: str, username: str, client_token_id: str | None, project_id: str | None, tool: str,
           result_code: str = OK, kind: str | None = None, target_id: Any = None, job_id: Any = None,
           duration_ms: int | None = None, params_sha256: str | None = None, client_name: str | None = None) -> None:
    try:
        with ctx.engine.begin() as conn:
            conn.execute(insert(api_audit).values(
                id=str(uuid.uuid4()), user_id=user_id, username=username, client_token_id=client_token_id,
                project_id=project_id, tool=tool, kind=kind, target_id=as_id(target_id), job_id=as_id(job_id),
                result_code=result_code[:64], duration_ms=duration_ms, params_sha256=params_sha256,
                client_name=client_name))
    except Exception:
        log.exception("MCP 사용 기록 실패(%s %s)", tool, result_code)


def purge(ctx: AppContext) -> None:
    """보존 기간이 지난 기록과 만료된 실행 계획 삭제(plan_job 때). 실패해도 계획은 계속한다."""
    keep = literal(timedelta(days=ctx.settings.mcp.audit_retention_days))
    try:
        with ctx.engine.begin() as conn:
            conn.execute(delete(api_audit).where(api_audit.c.occurred_at < func.now() - keep))
            conn.execute(delete(mcp_plans).where(mcp_plans.c.expires_at < func.now()))
    except Exception:
        log.exception("MCP 지난 기록 정리 실패")


def list_audit(ctx: AppContext, principal: Principal, limit: int, cursor: str | None) -> dict[str, Any]:
    if not principal.is_global_admin:
        raise forbidden("MCP 사용 기록은 전역 관리자만 볼 수 있습니다")
    q = select(*[api_audit.c[k] for k in _COLS])
    if cursor:
        t, i = decode_cursor(cursor)
        q = q.where(or_(api_audit.c.occurred_at < t, and_(api_audit.c.occurred_at == t, api_audit.c.id < i)))
    with ctx.engine.connect() as conn:
        rows = [dict(r) for r in conn.execute(
            q.order_by(api_audit.c.occurred_at.desc(), api_audit.c.id.desc()).limit(limit + 1)).mappings()]
    more, rows = len(rows) > limit, rows[:limit]
    return {"items": rows, "has_more": more,
            "next_cursor": encode_cursor(rows[-1]["occurred_at"], rows[-1]["id"]) if more else None}
