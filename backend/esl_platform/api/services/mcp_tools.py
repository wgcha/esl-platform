"""MCP 도구 표와 조회 도구(계약 esl_mcp.md §3): MCP 토큰의 프로젝트만. 계산 없이 기존 서비스 함수를 부른다.
실행 도구(§3.1)는 mcp_jobs·mcp_cases, 인수·소유 확인 공용은 mcp_common.

- 도구 정의(``TOOLS``) 한 곳에서 inputSchema 와 인수 검증이 함께 나온다(``$ref``·``anyOf`` 없음, 모르는 인수는 오류).
- ID 도구는 ``owned`` 로 대상의 ``project_id`` 를 먼저 확인한다 — 다른 프로젝트·없음·잘못된 형식은 같은 code·message.
- 응답은 고른 필드만 담고, 마지막에 모든 문자열의 서버 절대경로를 가린 뒤(``_scrub``) 60,000자 안으로 줄인다.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy import select

from ...core.auth import Principal
from ...core.core_outputs import jsonable
from ...core.db.tables import client_tokens as client_tokens_t
from ...core.errors import DomainError
from ..context import AppContext
from . import cases as cases_svc
from . import doe as doe_svc
from . import history as history_svc
from . import jobs as jobs_svc
from . import library as library_svc
from . import mcp_audit, mcp_cases, mcp_jobs
from . import results as results_svc
from .mcp_common import SURROGATE_RE, Arg, Tool, owned, pick, units, warnings_out

log = logging.getLogger("esl_platform.api.mcp")

RESULT_MAX_CHARS = 60_000
STRING_MAX_CHARS = 4_000


# ---------------------------------------------------------------- 공용
def _page(rows: list[Any], limit: int) -> dict[str, Any]:
    return {"items": rows[:limit], "total": len(rows), "truncated": len(rows) > limit}


def _match(query: str | None, *values: Any) -> bool:
    q = (query or "").strip().casefold()
    return not q or any(q in str(v).casefold() for v in values if v is not None)


# ---------------------------------------------------------------- Case
def _list_cases(ctx: AppContext, p: Principal, query: str | None, status: str, limit: int) -> dict[str, Any]:
    rows = [{**pick(c, "title", "part_title", "status", "step_status", "library", "created_at", "created_by_name"),
             "case_id": c["id"]}
            for c in cases_svc.list_cases(ctx, p.token_project_id, status)
            if _match(query, c["title"], c["part_title"], c["folder_name"])]
    return _page(rows, limit)


def _validation(ctx: AppContext, case_id: str) -> dict[str, Any] | None:
    vals = results_svc.list_validations(ctx, case_id)
    if not vals:
        return None
    v = vals[0]                 # 최신
    out = {"validation_id": v["id"], **pick(v, "esl_run_id", "status", "verdict", "mac", "disp_max_rel",
                                             "disp_rms_rel", "fail_reasons", "cond_reasons", "undetermined_reason",
                                             "stale", "created_at")}
    out["umax_err"] = (v.get("disp") or {}).get("umax_err")
    try:
        rows = results_svc.val_sources(ctx, v["id"])["rows"]
    except DomainError as exc:
        out["sources_error"] = {"code": exc.code, "message": exc.message}
        return out
    out["sources"] = []
    for r in rows:
        src = pick(r, "key", "available", "status", "code", "reason", "fail_reasons", "cond_reasons",
                    "undetermined_reason")
        if r["available"]:
            try:
                d = results_svc.get_validation(ctx, v["id"], r["key"])
                src.update(mac=d.get("mac"), umax_err=(d.get("disp") or {}).get("umax_err"),
                           disp_max_rel=d.get("disp_max_rel"))
            except DomainError as exc:
                src.update(code=exc.code, reason=exc.message)
        out["sources"].append(src)
    return out


def _get_case(ctx: AppContext, p: Principal, case_id: str) -> dict[str, Any]:
    owned(ctx, p, "case", case_id)
    c = cases_svc.get_case(ctx, case_id)
    runs = cases_svc.list_esl_runs(ctx, case_id)
    run = next((r for r in runs if r["is_current"]), runs[0] if runs else None)
    return {
        "case_id": c["id"],
        **pick(c, "title", "part_title", "status", "input_kind", "step_status", "created_at", "created_by_name"),
        "tstar": pick(c.get("tstar"), "metric", "frame_index", "time", "elem_id", "value", "source", "manual"),
        "esl_run": None if run is None else {
            "esl_run_id": run["id"], **pick(run, "status", "frame_index", "time", "metric", "is_current", "stale",
                                             "forces", "created_at"), "warnings": warnings_out(run.get("warnings"))},
        "n_esl_runs": len(runs),
        "validation": _validation(ctx, case_id),
        "units": {**units(ctx), "mac": "-", "umax_err": "비율", "disp_max_rel": "비율", "disp_rms_rel": "비율"},
    }


# ---------------------------------------------------------------- 작업
def _list_jobs(ctx: AppContext, p: Principal, case_id: str | None, state: str | None, limit: int,
               cursor: str | None) -> dict[str, Any]:
    if case_id is not None:
        owned(ctx, p, "case", case_id)
    h = history_svc.list_history(ctx, p, project_id=p.token_project_id, case_id=case_id, job_type=None, state=state,
                                 mine=False, q=None, dt_from=None, dt_to=None, cursor=cursor, limit=limit)
    items = [{"job_id": i["id"], **pick(
        i, "job_type", "state", "case_id", "analysis_id", "subject_title", "created_by_name", "created_at",
        "finished_at", "duration_s", "progress_pct", "failure_code", "failure_message", "result_state", "stale",
        "result_ref")} for i in h["items"]]
    return {"items": items, "truncated": h["has_more"], "next_cursor": h["next_cursor"],
            "units": {"duration_s": "s", "progress_pct": "%"}}


def _get_job(ctx: AppContext, p: Principal, job_id: str) -> dict[str, Any]:
    owned(ctx, p, "job", job_id)
    j = jobs_svc.get_job(ctx, job_id, p)
    return {"job_id": j["id"],
            **pick(j, "job_type", "state", "case_id", "analysis_id", "queue_position", "queued_at", "started_at",
                    "finished_at", "current_step_no", "progress_pct", "progress_label", "cancel_requested",
                    "failure_code", "failure_message"),
            "steps": [pick(s, "step_no", "step_key", "state", "started_at", "finished_at", "exit_code",
                            "failure_code", "failure_message") for s in j.get("steps") or []],
            "warnings": warnings_out(j.get("warnings")), "units": {"progress_pct": "%"}}


def _get_job_log(ctx: AppContext, p: Principal, job_id: str, step: int | None, lines: int) -> dict[str, Any]:
    owned(ctx, p, "job", job_id)
    d = jobs_svc.job_log(ctx, job_id, step, 0, p, tail=True)
    got = d["lines"]
    return {"job_id": job_id, "step": d["step"], "lines": got[-lines:], "total": len(got),
            "truncated": len(got) > lines, "eof": d["eof"]}


# ---------------------------------------------------------------- ESL 하중
def _get_esl_forces(ctx: AppContext, p: Principal, esl_run_id: str, top: int) -> dict[str, Any]:
    owned(ctx, p, "esl_run", esl_run_id)
    d = results_svc.forces(ctx, esl_run_id, top)
    u = units(ctx)
    return {"esl_run_id": esl_run_id, "rows": d["rows"], "total": d["n_nodes"],
            "truncated": d["n_nodes"] > len(d["rows"]),
            "units": {"x,y,z": u.get("length"), "fx,fy,fz,mag": u.get("force")}}


# ---------------------------------------------------------------- 라이브러리·종합분석
def _list_library(ctx: AppContext, p: Principal, query: str | None, limit: int) -> dict[str, Any]:
    rows = []
    for e in library_svc.list_entries(ctx, p.token_project_id, "ACTIVE"):
        m, s = e.get("model") or {}, e.get("scene") or {}
        if not _match(query, m.get("name"), e.get("case_title"), s.get("drop_type"), s.get("orient"), e.get("note")):
            continue
        rows.append({"entry_id": e["id"],
                     **pick(e, "case_id", "case_title", "esl_run_id", "status", "eligible", "ineligible_reason",
                             "note", "registered_at", "registered_by_name"),
                     "model": pick(m, "name", "inch", "version", "date", "part_title"),
                     "scene": pick(s, "scenario", "drop_type", "drop_class", "orient", "scene_no"),
                     "quality": pick(e.get("quality"), "status", "verdict", "mac", "disp_max_rel")})
    return {**_page(rows, limit), "units": {"model.inch": "inch", "mac": "-", "disp_max_rel": "비율"}}


def _list_analyses(ctx: AppContext, p: Principal, limit: int) -> dict[str, Any]:
    rows = [{"analysis_id": a["id"], **pick(a, "title", "status", "n_entries", "created_at", "created_by_name"),
             "headline": (((a.get("result") or {}).get("xcompare")) or {}).get("headline")}
            for a in library_svc.list_analyses(ctx, p.token_project_id, p)]
    return _page(rows, limit)


def _get_analysis(ctx: AppContext, p: Principal, analysis_id: str) -> dict[str, Any]:
    owned(ctx, p, "analysis", analysis_id)
    a = library_svc.get_analysis(ctx, analysis_id, p)
    out = {"analysis_id": a["id"], **pick(a, "title", "status", "n_entries", "created_at", "created_by_name")}
    res = a.get("result")
    if not isinstance(res, dict):
        return {**out, "result": None}
    xc = res.get("xcompare")
    out["result"] = {
        **pick(res, "n_cases", "svd", "envelope"),
        "headline": (xc or {}).get("headline"),
        "xcompare": pick(xc, "status", "n_loads", "n_designs", "base_design", "source", "sources"),
        "load_cases": res.get("load_cases"), "clusters": res.get("clusters"),
        "warnings": warnings_out(res.get("warnings")),
    }
    if xc is not None:
        try:
            summ = library_svc.xcompare_doc(ctx, analysis_id, p).get("summary") or {}
            out["result"]["sentences"] = [s.get("text") for s in summ.get("sentences") or []]
            out["result"]["limit_text"] = (summ.get("limit") or {}).get("text")
        except DomainError as exc:
            out["result"]["sentences_error"] = {"code": exc.code, "message": exc.message}
    return out


# ---------------------------------------------------------------- 강성 스터디
def _list_studies(ctx: AppContext, p: Principal, limit: int) -> dict[str, Any]:
    rows = [{"study_id": s["id"], **pick(s, "title", "scenario", "phase", "result_ready", "created_at",
                                          "created_by_name"), "n_entries": len(s["entry_ids"])}
            for s in doe_svc.list_studies(ctx, p, p.token_project_id)]
    return _page(rows, limit)


def _get_study(ctx: AppContext, p: Principal, study_id: str, top: int) -> dict[str, Any]:
    owned(ctx, p, "study", study_id)
    s = doe_svc.get_study(ctx, p, study_id)
    job = s.get("job")
    out = {"study_id": s["id"], **pick(s, "title", "scenario", "phase", "result_ready", "created_at",
                                        "created_by_name"),
           "n_entries": len(s["entry_ids"]),
           "job": None if job is None else {"job_id": job["id"], **pick(
               job, "job_type", "state", "progress_pct", "failure_code", "failure_message")},
           "ranking": None}
    if not s["result_ready"]:
        return out
    try:
        r = doe_svc.results(ctx, p, study_id)        # sort 기본(score) = 화면 기본 정렬
    except DomainError as exc:
        out["result_error"] = {"code": exc.code, "message": exc.message}
        return out
    ranking = r.get("ranking") or []
    u = units(ctx)
    out.update(
        pick(r, "n_ok", "n_skipped", "n_failed", "C_ref", "baseline", "metric", "metric_effective", "sort", "esl"),
        ranking=[pick(x, "rank", "id", "design_id", "score", "score_solve", "improvement", "worst_ratio",
                       "n_improved", "n_worsened", "worst_entry_id", "umax", "umax_def", "epsmax", "values",
                       "warnings_n", "warn", "basis") for x in ranking[:top]],
        total=len(ranking), truncated=len(ranking) > top, warnings=warnings_out(r.get("warnings")),
        units={"score": "비율(기준 = 1, 작을수록 좋음)", "umax,umax_def": u.get("length"), "epsmax": "변형률(-)"})
    return out


# ---------------------------------------------------------------- 도구 표
def _id(name: str, what: str, required: bool = True) -> Arg:
    return Arg(name, "string", f"{what} ID", required=required)


def _limit(default: int, maximum: int, name: str = "limit", what: str = "최대 개수") -> Arg:
    return Arg(name, "integer", what, default=default, minimum=1, maximum=maximum)


_QUERY = Arg("query", "string", "제목·이름 검색어", max_length=200)
_ROOT = Arg("root", "integer", "폴더 루트 번호(list_case_inputs 의 roots)", minimum=0, maximum=1000)
_PATH = Arg("path", "string", "루트 기준 상대 폴더 경로('/' 구분, 생략 = 루트)", max_length=1024)
_PART = Arg("part_title", "string", "대상 파트 이름(생략 = 서버 기본값)", max_length=200)
_KIND = Arg("kind", "string", "작업 종류", required=True, enum=tuple(mcp_jobs.KINDS))
_PARAMS = Arg("params", "object", "종류별 인수(list_job_kinds 의 params). 없으면 생략")

TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("list_cases", "Case 목록: 제목·파트·단계 상태·라이브러리 등록 현황. 여기서 case_id 를 찾는다.", _list_cases,
         (_QUERY, Arg("status", "string", "Case 상태", default="ACTIVE", enum=("ACTIVE", "ARCHIVED")),
          _limit(20, 50))),
    Tool("get_case", "Case 요약: 현재 t*, 최근 ESL 결과(esl_run_id), 최신 검증의 출처별 판정·MAC·최대 변위 오차.",
         _get_case, (_id("case_id", "Case"),)),
    Tool("list_jobs", "작업 이력(최신 순): 종류·상태·실패 사유. 다음 쪽은 next_cursor 를 cursor 로 넘긴다.", _list_jobs,
         (_id("case_id", "Case", False), Arg("state", "string", "작업 상태", enum=tuple(history_svc.STATES)),
          _limit(20, 100), Arg("cursor", "string", "이전 응답의 next_cursor", max_length=512))),
    Tool("get_job", "작업 1건의 상태·진행률·단계·오류.", _get_job, (_id("job_id", "작업"),)),
    Tool("get_job_log", "작업 단계 로그의 끝부분(서버 경로는 가려짐).", _get_job_log,
         (_id("job_id", "작업"), Arg("step", "integer", "단계 번호(생략하면 마지막으로 실행한 단계)", minimum=1),
          _limit(100, 300, "lines", "끝에서 몇 줄")), trim_front=True),
    Tool("get_esl_forces", "ESL 결과의 등가정적하중을 큰 순서로(절점 좌표·힘 성분).", _get_esl_forces,
         (_id("esl_run_id", "ESL 결과"), _limit(20, 100, "top", "큰 순서로 몇 개"))),
    Tool("list_library", "ESL 라이브러리 항목(등록된 것): 모델·낙하 씬·판정.", _list_library, (_QUERY, _limit(20, 100))),
    Tool("list_analyses", "라이브러리 종합분석 목록과 대표 문장.", _list_analyses, (_limit(20, 100),)),
    Tool("get_analysis", "종합분석 1건의 대표 문장·요약(하중 케이스·군집).", _get_analysis,
         (_id("analysis_id", "종합분석"),)),
    Tool("list_studies", "강성 평가 스터디 목록과 상태.", _list_studies, (_limit(20, 100),)),
    Tool("get_study", "강성 평가 스터디 상태와 설계안 순위(결과가 있을 때, 화면 기본 정렬).", _get_study,
         (_id("study_id", "스터디"), _limit(10, 50, "top", "순위 상위 몇 개"))),
    # ---- 실행(§3.1)
    Tool("list_job_kinds", "실행할 수 있는 작업 종류와 필요한 params. plan_job·run_job 전에 확인한다.", mcp_jobs.list_job_kinds),
    Tool("list_case_inputs", "Case 로 만들 수 있는 입력: 인수 없이 부르면 내 완료된 업로드와 폴더 루트 목록, root(와 path)를 주면 그 폴더 "
         "확인과 하위 폴더 이름.", mcp_cases.list_case_inputs, (_ROOT, _PATH, _PART)),
    Tool("create_case", "Case 를 만든다(계산은 하지 않음). 입력은 list_case_inputs 에서 찾은 upload_id 또는 root+path 중 하나. 만들기 전에 "
         "제목·폴더 이름·입력을 사용자에게 확인받는다.", mcp_cases.create_case,
         (Arg("title", "string", "Case 제목(프로젝트 안에서 유일)", required=True, max_length=200),
          Arg("folder_name", "string", "결과 폴더 이름(영문·숫자·_·-, 64자 이하)", required=True, max_length=64),
          _PART, _id("upload_id", "완료된 업로드", False), _ROOT, _PATH), read_only=False, audited=True),
    Tool("plan_job", "작업을 만들지 않고 실행 가능 여부·대상·대기 수·예상 시간을 확인한다. 이 계획을 사용자에게 보여 주고 동의를 받은 뒤 "
         "run_job 을 부른다. 무거운 작업이면 confirm_token 을 준다(10분, 1회용).", mcp_jobs.plan_job,
         (_KIND, _id("case_id", "Case", False), _PARAMS), audited=True),
    Tool("run_job", "작업을 실행 대기열에 넣는다. 반드시 plan_job 결과를 사용자에게 보여 주고 동의를 받은 뒤에만 부른다. kind·case_id·params 는 "
         "계획과 같아야 한다.", mcp_jobs.run_job,
         (_KIND, _id("case_id", "Case", False), _PARAMS,
          Arg("confirm_token", "string", "plan_job 이 준 확인 토큰(무거운 작업에 필요)", max_length=200)),
         read_only=False, audited=True),
    Tool("cancel_job", "이 연결로 만든 작업을 취소한다. 사용자가 요청했을 때만 부른다.", mcp_jobs.cancel_job, (_id("job_id", "작업"),),
         read_only=False, destructive=True, audited=True),
)}


def definitions() -> list[dict[str, Any]]:
    return [t.definition() for t in TOOLS.values()]


# ---------------------------------------------------------------- 실행
# \\서버\공유 폴더\a b.h3d — 중간 구간은 공백 허용, 마지막 구간은 확장자까지·따옴표/줄 끝까지·공백 전까지 순
_UNC = re.compile(r"""\\{2,}[^\s"',;\\]+\\+(?:[^\\/"'\r\n,;:<>|]+\\+)*"""
                  r"""(?:[^\\/"'\r\n,;:<>|]*?\.[A-Za-z0-9]{1,8}(?![\w.\\/])|[^\\/"'\r\n,;:<>|]*(?=["'\r\n]|$)|[^\s"',;]*)""")
# file: URL 과 //서버/공유 (http:// 처럼 ':' 뒤나 "a//b" 처럼 글자 뒤의 // 는 두지 않는다)
_SLASH = re.compile(r"""(?i:(?<![\w])file:/+|(?<![\w:/.\-›~])//(?=[\w.$\-]+/))[^\s"',;\]\)]*""")
_GLUED = re.compile(r"(?<=[\w)\]]{2}):(?=/(?!/))")      # "문구:/abs/path" — 기존 마스커가 ':' 뒤는 URL 로 보고 넘긴다


def _scrub(obj: Any, mask: Callable[[str], str]) -> Any:
    if isinstance(obj, dict):
        return {k: v if k == "confirm_token" else _scrub(v, mask) for k, v in obj.items()}   # 확인 토큰은 그대로 돌려줘야 한다
    if isinstance(obj, (list, tuple)):
        return [_scrub(v, mask) for v in obj]
    if isinstance(obj, str):
        s = _SLASH.sub("‹…›", _UNC.sub("‹…›", mask(_GLUED.sub(": ", obj))))
        return s if len(s) <= STRING_MAX_CHARS else s[:STRING_MAX_CHARS] + "…"
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def _dumps(obj: Any) -> str:
    # DB 밖에서 온 문자열(파일 이름 등)의 짝 없는 서로게이트는 응답을 UTF-8 로 못 만든다
    return SURROGATE_RE.sub("\ufffd", json.dumps(obj, ensure_ascii=False, allow_nan=False))


def _lists(obj: Any):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _lists(v)
    elif isinstance(obj, list):
        if obj:
            yield obj
        for v in obj:
            yield from _lists(v)


def fit(obj: dict[str, Any], *, front: bool = False, limit: int = RESULT_MAX_CHARS) -> str:
    """JSON 문자열. 상한을 넘으면 가장 큰 목록을 뒤에서부터(front 면 앞에서부터) 줄이고 truncated:true."""
    text = _dumps(obj)
    while len(text) > limit:
        target = max(_lists(obj), key=lambda x: len(_dumps(x)), default=None)
        if target is None:
            return _dumps({"truncated": True, "message": "결과가 너무 큽니다"})
        n = max(1, len(target) * (len(text) - limit) // len(text))
        if front:
            del target[:n]
        else:
            del target[-n:]
        obj["truncated"] = True
        text = _dumps(obj)
    return text


def project_name(ctx: AppContext, p: Principal) -> str:
    with ctx.engine.connect() as conn:
        name = conn.execute(select(client_tokens_t.c.project_name)
                            .where(client_tokens_t.c.id == p.client_token_id)).scalar_one_or_none()
    return name or p.token_project_id or ""


def call(ctx: AppContext, p: Principal, tool: Tool, arguments: dict[str, Any], *, client_name: str | None = None,
         denied: DomainError | None = None) -> tuple[str, bool]:
    """(결과 텍스트, isError). denied = 전송 계층이 이미 정한 거부(분당 요청 초과) — 도구를 부르지 않는다."""
    mask = jobs_svc._masker(ctx, p)
    t0 = time.monotonic()
    out: dict[str, Any] = {}
    status = 200
    try:
        if denied is not None:
            raise denied
        out = tool.fn(ctx, p, **tool.validate(arguments))
        text, code = fit(_scrub(jsonable(out), mask), front=tool.trim_front), mcp_audit.OK
    except DomainError as exc:
        text, code, status = _dumps(_scrub(jsonable(mcp_jobs.problem(exc)), mask)), exc.code, exc.status
    except Exception:
        log.exception("MCP 도구 %s 오류", tool.name)
        code, status = "INTERNAL_ERROR", 500
        text = _dumps({"code": code, "message": "서버 내부 오류가 발생했습니다"})
    if tool.audited or status in (401, 403, 429):
        kind = arguments.get("kind")
        mcp_audit.record(
            ctx, user_id=p.user_id, username=p.username, client_token_id=p.client_token_id, project_id=p.token_project_id,
            tool=tool.name, result_code=code, kind=kind if isinstance(kind, str) and kind in mcp_jobs.KINDS else None,
            target_id=next((v for v in (out.get("case_id"), out.get("analysis_id"), out.get("comparison_id"),
                                        *(arguments.get(k) for k in ("case_id", "upload_id", "job_id"))) if v), None),
            job_id=out.get("job_id") or arguments.get("job_id"), duration_ms=int((time.monotonic() - t0) * 1000),
            params_sha256=mcp_audit.digest({k: v for k, v in arguments.items() if k != "confirm_token"}),
            client_name=client_name)
    return text, code != mcp_audit.OK
