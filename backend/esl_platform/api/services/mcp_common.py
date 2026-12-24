"""MCP 도구 공용(계약 esl_mcp.md §3): 인수·도구 정의(스키마 = 검증), 소유 확인, 필드 고르기."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ...core.auth import Principal
from ...core.errors import DomainError, not_found
from ...core.repositories import cases as cases_repo
from ...core.repositories import doe as doe_repo
from ...core.repositories import jobs as jobs_repo
from ...core.repositories import library as lib_repo
from ..context import AppContext

ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
SURROGATE_RE = re.compile(r"[\ud800-\udfff]")
_BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")     # DB·파일 이름에 쓸 수 없는 글자


# ---------------------------------------------------------------- 인수 정의(스키마 = 검증)
@dataclass(frozen=True)
class Arg:
    name: str
    type: str                       # "string" | "integer" | "object"
    description: str
    required: bool = False
    default: Any = None
    minimum: int | None = None
    maximum: int | None = None
    max_length: int | None = None
    enum: tuple[str, ...] | None = None

    def schema(self) -> dict[str, Any]:
        d: dict[str, Any] = {"type": self.type, "description": self.description}
        for key, v in (("default", self.default), ("minimum", self.minimum), ("maximum", self.maximum),
                       ("maxLength", self.max_length), ("enum", None if self.enum is None else list(self.enum))):
            if v is not None:
                d[key] = v
        return d

    def check(self, v: Any) -> Any:
        if self.type == "integer":
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            if not isinstance(v, int) or isinstance(v, bool):
                raise bad(f"{self.name} 은(는) 정수여야 합니다")
            if (self.minimum is not None and v < self.minimum) or (self.maximum is not None and v > self.maximum):
                raise bad(f"{self.name} 범위: {self.minimum}~{self.maximum if self.maximum is not None else ''}")
            return v
        if self.type == "object":
            if not isinstance(v, dict):
                raise bad(f"{self.name} 은(는) 객체여야 합니다")
            return v
        if not isinstance(v, str):
            raise bad(f"{self.name} 은(는) 문자열이어야 합니다")
        if SURROGATE_RE.search(v):
            raise bad(f"{self.name} 에 쓸 수 없는 글자가 있습니다")
        if self.max_length is not None and len(v) > self.max_length:
            raise bad(f"{self.name} 은(는) {self.max_length}자 이하여야 합니다")
        if self.enum is not None and v not in self.enum:
            raise bad(f"{self.name} 은(는) {', '.join(self.enum)} 중 하나여야 합니다")
        return v


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    fn: Callable[..., dict[str, Any]]
    args: tuple[Arg, ...] = ()
    trim_front: bool = False        # 상한 초과 시 목록 앞쪽부터 줄임(로그 — 끝부분이 필요)
    read_only: bool = True
    destructive: bool = False
    audited: bool = False           # 성공·실패를 모두 사용 기록에 남김(나머지는 권한·제한 거부만)

    def definition(self) -> dict[str, Any]:
        schema: dict[str, Any] = {"type": "object", "properties": {a.name: a.schema() for a in self.args}}
        req = [a.name for a in self.args if a.required]
        if req:
            schema["required"] = req
        ann = {"readOnlyHint": self.read_only}
        if not self.read_only:
            ann["destructiveHint"] = self.destructive       # 생략하면 파괴적(true)으로 해석된다
        return {"name": self.name, "description": self.description, "inputSchema": schema, "annotations": ann}

    def validate(self, raw: dict[str, Any]) -> dict[str, Any]:
        known = {a.name for a in self.args}
        extra = sorted(str(k) for k in raw if k not in known)
        if extra:
            raise bad(f"모르는 인수입니다: {', '.join(extra)[:200]}")
        out = {}
        for a in self.args:
            v = raw.get(a.name)
            if v is None:
                if a.required:
                    raise bad(f"{a.name} 이(가) 필요합니다")
                out[a.name] = a.default
            else:
                out[a.name] = a.check(v)
        return out


def bad(message: str) -> DomainError:
    return DomainError("INVALID_PARAMS", message, status=422)


def check_text(value: Any) -> None:
    """실행 도구 인수의 모든 문자열(키 포함)에 제어 문자가 없어야 한다."""
    if isinstance(value, dict):
        for k, v in value.items():
            check_text(k)
            check_text(v)
    elif isinstance(value, list):
        for v in value:
            check_text(v)
    elif isinstance(value, str) and _BAD_CHARS.search(value):
        raise bad("인수에 쓸 수 없는 제어 문자가 있습니다")


# ---------------------------------------------------------------- 소유 확인
# 종류 → (행 조회, 없음 code, message) — 문구는 화면 API 의 "없음" 과 같다
_KINDS: dict[str, tuple[Callable[..., Any], str, str]] = {
    "case": (cases_repo.get_case, "CASE_NOT_FOUND", "Case 를 찾을 수 없습니다"),
    "job": (jobs_repo.get_job, "JOB_NOT_FOUND", "작업을 찾을 수 없습니다"),
    "esl_run": (cases_repo.get_esl_run, "ESL_RUN_NOT_FOUND", "ESL 결과를 찾을 수 없습니다"),
    "analysis": (lib_repo.get_analysis, "ANALYSIS_NOT_FOUND", "분석을 찾을 수 없습니다"),
    "study": (doe_repo.get_study, "DOE_NOT_FOUND", "강성 평가 스터디를 찾을 수 없습니다"),
}


def owned(ctx: AppContext, p: Principal, kind: str, oid: str) -> dict[str, Any]:
    get, code, message = _KINDS[kind]
    row = None
    if ID_RE.fullmatch(oid):
        with ctx.engine.connect() as conn:
            row = get(conn, oid)
            owner = row
            if row is not None and kind == "esl_run":       # 실행에는 project_id 가 없다 → Case
                owner = cases_repo.get_case(conn, row["case_id"])
        if row is not None and (owner is None or owner["project_id"] != p.token_project_id):
            row = None
    if row is None:
        raise not_found(code, message)
    return row


def pick(d: dict[str, Any] | None, *keys: str) -> dict[str, Any] | None:
    return None if d is None else {k: d[k] for k in keys if k in d}


def units(ctx: AppContext) -> dict[str, Any]:
    u = (ctx.config.core or {}).get("units") or {}
    return {k: u[k] for k in ("length", "force", "stress", "time") if k in u}


def warnings_out(ws: Any) -> list[Any]:
    """경고는 code·message 만(그 밖 키에는 경로·내부 값이 있을 수 있다)."""
    return [pick(w, "code", "message") if isinstance(w, dict) else str(w) for w in ws or []]
