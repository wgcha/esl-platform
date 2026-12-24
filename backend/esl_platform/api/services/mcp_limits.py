"""MCP 토큰별 분당 제한(계약 esl_mcp.md §3.1). 고정 1분 창, API 프로세스 메모리(uvicorn 1개 — deploy/esl_service.py)."""

from __future__ import annotations

import threading
import time

from ...core.errors import DomainError

_LOCK = threading.Lock()
_window = -1
_hits: dict[tuple[str, str], int] = {}


def hit(token_id: str, what: str, limit: int) -> None:
    """1회 센다. 이번 1분에 limit 를 넘으면 RATE_LIMITED."""
    global _window
    now = time.monotonic()
    with _LOCK:
        if int(now // 60) != _window:
            _window = int(now // 60)
            _hits.clear()
        n = _hits[(token_id, what)] = _hits.get((token_id, what), 0) + 1
    if n > limit:
        wait = 60 - int(now % 60)
        raise DomainError("RATE_LIMITED", f"요청이 너무 잦습니다(1분에 {limit}회까지). {wait}초 뒤 다시 시도하세요", status=429,
                          retry_after_s=wait)
