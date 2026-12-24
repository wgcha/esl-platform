"""MCP 작업 실행(계약 esl_mcp.md §3.1): list_job_kinds · plan_job · run_job · cancel_job.

- 종류별 차이는 선언 표 ``KINDS`` 한 곳. 사전조건·생성은 기존 서비스 함수만 부른다(여기서 다시 계산하지 않음).
- 확인 토큰의 소비와 작업 생성은 한 트랜잭션이다: ``insert_job`` 이 작업 출처(``jobs_repo.job_origin``)의 ``after`` 로 계획 행을
  "아직 안 씀"일 때만 사용 처리하고, 0행이면 예외 → 작업도 함께 롤백. 그래서 동시 두 요청은 작업 1개, 생성이 실패하거나 도중에
  프로세스가 죽으면 토큰은 안 쓴 상태로 남고, 작업이 생겼으면 토큰은 반드시 사용됨이다.
"""

from __future__ import annotations

import secrets
import statistics
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy import and_, func, insert, literal, select, update

from ...core.auth import Principal
from ...core.db.tables import cases as cases_t
from ...core.db.tables import jobs as jobs_t
from ...core.db.tables import mcp_plans
from ...core.errors import DomainError, conflict, forbidden
from ...core.job_types import JOB_TYPES
from ...core.repositories import jobs as jobs_repo
from ...core.state_machine import QUEUED, SUCCEEDED, TERMINAL
from .. import schemas
from ..context import AppContext
from ..deps import CONFIRM_TOKEN_PREFIX
from . import comparisons as comparisons_svc
from . import jobs as jobs_svc
from . import library as library_svc
from . import mcp_audit, mcp_limits
from .client_tokens import secret_hash
from .common import require_execute, require_library_config
from .mcp_common import bad, check_text, owned, pick

ESTIMATE_SAMPLES = 20
ENTRY_IDS_SHOWN = 20


# ---------------------------------------------------------------- 종류 표
@dataclass(frozen=True)
class Checked:
    """생성 전 확인 결과. target = 사용자에게 보여 줄 대상 요약, pins = 확인 토큰에 함께 묶을 값(params 로 드러나지 않는 대상)."""

    target: dict[str, Any]
    warnings: tuple[dict[str, str], ...] = ()
    pins: Any = None


@dataclass(frozen=True)
class JobKind:
    kind: str
    label: str
    job_type: str
    heavy: bool                                    # True = 확인 토큰 필요
    needs_case: bool                               # False = 프로젝트 대상(라이브러리)
    model: type[BaseModel]                         # 웹 요청 모델(값 검증)
    params: dict[str, str]                         # MCP 로 받는 인수(웹의 부분집합) → 설명
    check: Callable[..., Checked]                  # (ctx, conn, principal, case_id, params) — 쓰기 없음
    create: Callable[..., dict[str, Any]]          # (ctx, principal, case_id, params) → 만든 작업 {job, ...}
    fill: Callable[[dict[str, Any]], dict[str, Any]] = lambda case: {}   # 생략한 인수의 현재 값(계획 때 본 대상으로 고정)


def _case_check(job_type: str, describe: Callable[..., Checked]) -> Callable[..., Checked]:
    def check(ctx: AppContext, conn, p: Principal, case_id: str, params: dict[str, Any]) -> Checked:
        case, prepared = jobs_svc.check_create(ctx, conn, p, case_id, job_type, params)
        last = jobs_repo.latest_job(conn, case_id, job_type)
        if last is not None and last["state"] not in TERMINAL:
            raise conflict("CASE_JOB_BUSY", "같은 Case 에서 같은 종류의 작업이 대기 중이거나 실행 중입니다")
        d = describe(case, prepared)
        return Checked({"case_title": case["title"], "part_title": case["part_title"], **d.target}, d.warnings)
    return check


def _case_create(job_type: str) -> Callable[..., dict[str, Any]]:
    def create(ctx: AppContext, p: Principal, case_id: str, params: dict[str, Any]) -> dict[str, Any]:
        job = jobs_svc.create_job(ctx, p, case_id, schemas.JobCreate(job_type=job_type, params=params))
        return {"job": job, "case_id": case_id}
    return create


def _d_extract(case: dict[str, Any], pr: dict[str, Any]) -> Checked:
    h = pr.get("h3d")
    return Checked({"input_kind": case.get("input_kind"), **({} if h is None else pick(h, "hot_k", "top_n"))})


def _d_solve(case: dict[str, Any], pr: dict[str, Any]) -> Checked:
    ts = case.get("tstar") or {}
    return Checked({**pick(pr, "frame_index", "metric", "support_set_id"), "n_support_nodes": len(pr["support_node_ids"]),
                    "time": ts.get("time") if pr["frame_index"] == ts.get("frame_index") else None})


def _d_validate(case: dict[str, Any], pr: dict[str, Any]) -> Checked:
    return Checked(pick(pr, "esl_run_id", "frame_index"))


def _d_export(case: dict[str, Any], pr: dict[str, Any]) -> Checked:
    warn = () if pr["validation_verdict"] else ({"code": "EXPORT_UNVALIDATED", "message": "검증 결과가 없는 ESL 결과입니다"},)
    return Checked(pick(pr, "esl_run_id", "frame_index", "targets", "validation_verdict"), warn)


def _d_report(case: dict[str, Any], pr: dict[str, Any]) -> Checked:
    return Checked(pick(pr, "esl_run_id", "validation_id"))


def _analyze_check(ctx: AppContext, conn, p: Principal, case_id: None, params: dict[str, Any]) -> Checked:
    require_execute(p, p.token_project_id)
    require_library_config(ctx)
    rows, target, excluded = library_svc.select_analysis(conn, _project_body(schemas.AnalysisCreate, p, params))
    library_svc.xcompare_env(ctx)                 # 설정이 잘못되어 생성이 실패할 경우를 계획에서 미리 알린다
    ids = [e["id"] for e in rows]
    return Checked({"title": params.get("title"), "n_entries": len(ids), "entry_ids": ids[:ENTRY_IDS_SHOWN],
                    "excluded_ineligible": excluded, "target_entry_id": target["id"] if target else None}, pins=ids)


def _analyze_create(ctx: AppContext, p: Principal, case_id: None, params: dict[str, Any]) -> dict[str, Any]:
    a = library_svc.create_analysis(ctx, p, _project_body(schemas.AnalysisCreate, p, params))
    return {"job": a["job"], "analysis_id": a["id"]}


def _compare_check(ctx: AppContext, conn, p: Principal, case_id: None, params: dict[str, Any]) -> Checked:
    require_execute(p, p.token_project_id)
    require_library_config(ctx)
    base_v, base, new, n = comparisons_svc.select_comparison(conn, _project_body(schemas.ComparisonCreate, p, params))
    return Checked({"model": params["model"], "base_version": base_v, "new_version": params["new_version"],
                    "n_base": len(base), "n_new": len(new), "n_paired": n})


def _compare_create(ctx: AppContext, p: Principal, case_id: None, params: dict[str, Any]) -> dict[str, Any]:
    c = comparisons_svc.create_comparison(ctx, p, _project_body(schemas.ComparisonCreate, p, params))
    return {"job": c["job"], "comparison_id": c["id"]}


def _project_body(model: type[BaseModel], p: Principal, params: dict[str, Any]) -> BaseModel:
    return model(project_id=p.token_project_id, **params)


def _case_kind(kind: str, label: str, job_type: str, heavy: bool, model: type[BaseModel], params: dict[str, str],
               describe: Callable[..., Checked], **kw: Any) -> JobKind:
    return JobKind(kind, label, job_type, heavy, True, model, params, _case_check(job_type, describe), _case_create(job_type),
                   **kw)


def _current_run(case: dict[str, Any]) -> dict[str, Any]:
    return {"esl_run_id": case.get("current_esl_run_id") or ""}      # 없으면 "" → 기존 확인이 PREREQUISITE_MISSING


def _current_solve(case: dict[str, Any]) -> dict[str, Any]:
    return {"frame_index": (case.get("tstar") or {}).get("frame_index"),
            "support_set_id": case.get("current_support_set_id")}


_RUN = "ESL 결과 ID(생략 = 현재 결과)"
KINDS: dict[str, JobKind] = {k.kind: k for k in (
    _case_kind("case_extract", "① 추출", "CASE_EXTRACT", True, schemas.CaseExtractParams,
               {"hot_k": "h3d 입력 Case 만: 추출할 고변형 요소 수", "top_n": "h3d 입력 Case 만: t* 후보 시점 수"}, _d_extract),
    _case_kind("esl_solve", "③ 등가정적하중 계산", "ESL_SOLVE", True, schemas.EslSolveParams,
               {"frame_index": "t* 후보 프레임 번호(생략 = 확정된 t*)", "support_set_id": "저장된 지지점 세트 ID(생략 = 현재 세트)"},
               _d_solve, fill=_current_solve),
    _case_kind("validate", "④ 검증", "VALIDATE", True, schemas.RunRefParams, {"esl_run_id": _RUN}, _d_validate,
               fill=_current_run),
    _case_kind("export", "내보내기 파일 만들기", "EXPORT", False, schemas.ExportParams,
               {"esl_run_id": _RUN, "targets": "만들 형식(생략 = 전부)"}, _d_export, fill=_current_run),
    _case_kind("case_report", "Case 보고서", "CASE_REPORT", False, schemas.CaseReportParams,
               {"validation_id": "보고서에 넣을 검증 결과 ID(생략 = 자동)"}, _d_report),
    JobKind("lib_analyze", "라이브러리 종합분석", "LIB_ANALYZE", True, False, schemas.AnalysisCreate,
            {"title": "제목", "target_entry_id": "대상 라이브러리 항목 ID", "filters": "분석할 항목 고르기(entry_ids 또는 조건)",
             "options": "분석 옵션"}, _analyze_check, _analyze_create),
    JobKind("lib_compare", "설계 버전 비교", "LIB_COMPARE", False, False, schemas.ComparisonCreate,
            {"model": "모델 이름", "new_version": "비교할 버전", "base_version": "기준 버전(생략 = 바로 앞 버전)", "title": "제목",
             "filters": "항목 조건", "options": "비교 옵션"}, _compare_check, _compare_create),
)}
# MCP 로 실행하지 않는 작업 종류(사유). 새 JOB_TYPES 는 KINDS 나 여기에 넣어야 시험을 통과한다
EXCLUDED_JOB_TYPES: dict[str, str] = {
    "OPT_RUN": "비드 최적화는 화면에서 설계 영역을 정해 실행합니다",
    "DOE_PREP": "강성 평가 스터디는 화면에서 만듭니다",
    "DOE_PREVIEW": "강성 평가 스터디는 화면에서 만듭니다",
    "DOE_RUN": "강성 평가 스터디는 화면에서 실행합니다",
    "SCX_FETCH": "파일 내려받기는 화면에서 합니다",
    "VERIFY_DROP": "Radioss 검증 낙하는 화면에서 제출합니다",
    "VERIFY_POST": "Radioss 검증 낙하 후처리는 자동으로 이어집니다",
}


# ---------------------------------------------------------------- 인수 설명(웹 모델 → 단일 type 스키마)
_KEEP = ("type", "enum", "minimum", "maximum", "exclusiveMinimum", "maxLength", "minItems")


def _flat(node: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    if "$ref" in node:
        node = defs[node["$ref"].rsplit("/", 1)[-1]]
    if "anyOf" in node:                            # Optional = 값 | null
        return _flat(next(x for x in node["anyOf"] if x.get("type") != "null"), defs)
    out = {k: node[k] for k in _KEEP if k in node}
    if "items" in node:
        out["items"] = _flat(node["items"], defs)
    if "properties" in node:
        out["properties"] = {k: _flat(v, defs) for k, v in node["properties"].items()}
    return out


def _params_schema(k: JobKind) -> dict[str, Any]:
    full = k.model.model_json_schema()
    defs, props = full.get("$defs") or {}, full["properties"]
    filled = k.fill({})
    return {name: {**_flat(props[name], defs), "description": desc,
                   "required": name in full.get("required", ()) and name not in filled}
            for name, desc in k.params.items()}


def list_job_kinds(ctx: AppContext, p: Principal) -> dict[str, Any]:
    return {"items": [{"kind": k.kind, "label": k.label, "heavy": k.heavy, "confirm_required": k.heavy,
                       "case_id_required": k.needs_case, "params": _params_schema(k)} for k in KINDS.values()],
            "not_available": [{"job_type": t, "reason": why} for t, why in EXCLUDED_JOB_TYPES.items()],
            "how": "plan_job 결과를 사용자에게 보여 주고 동의를 받은 뒤 run_job 을 부른다. confirm_required 가 true 면 plan_job 이 준 "
                   "confirm_token 이 필요하다."}


# ---------------------------------------------------------------- 계획
def _request(ctx: AppContext, p: Principal, kind: str, case_id: str | None, raw: dict[str, Any] | None
             ) -> tuple[JobKind, dict[str, Any]]:
    """종류·대상·인수 확인 → (종류, 정규화한 params). 생략한 인수는 지금 값으로 채운다."""
    k = KINDS.get(kind)
    if k is None:
        raise bad(f"모르는 작업 종류입니다: {kind[:40]} (list_job_kinds 참고)")
    if k.needs_case != (case_id is not None):
        raise bad(f"{k.kind} 에는 case_id 가 필요합니다" if k.needs_case else f"{k.kind} 에는 case_id 를 쓰지 않습니다")
    raw = {n: v for n, v in (raw or {}).items() if v is not None}
    check_text(raw)
    extra = sorted(set(raw) - set(k.params))
    if extra:
        raise bad(f"{k.kind} 이(가) 받지 않는 인수입니다: {', '.join(extra)[:200]} (받는 인수: {', '.join(k.params) or '없음'})")
    if k.needs_case:
        case = owned(ctx, p, "case", case_id)
        raw = {**{n: v for n, v in k.fill(case).items() if v is not None}, **raw}
        body = jobs_svc.parse_params(k.model, raw)
    else:
        body = jobs_svc.parse_params(k.model, {**raw, "project_id": p.token_project_id})
    return k, body.model_dump(exclude_none=True, exclude={"project_id"})


def _digest(params: dict[str, Any], pins: Any) -> str:
    return mcp_audit.digest({"params": params, "pins": pins})


def _estimate_s(conn, p: Principal, k: JobKind, case_id: str | None) -> tuple[float | None, int]:
    """이 프로젝트의 같은 종류(추출은 같은 입력 종류) 최근 성공 작업의 소요 시간 중앙값."""
    j = jobs_t.c
    q = select(func.extract("epoch", j.finished_at - j.started_at)).where(and_(
        j.project_id == p.token_project_id, j.job_type == k.job_type, j.state == SUCCEEDED, j.started_at.isnot(None),
        j.finished_at.isnot(None)))
    if k.job_type == "CASE_EXTRACT":
        kind = select(cases_t.c.input_kind).where(cases_t.c.id == case_id).scalar_subquery()
        q = q.where(j.case_id.in_(select(cases_t.c.id).where(cases_t.c.input_kind == kind)))
    xs = [float(x) for x in conn.execute(q.order_by(j.finished_at.desc()).limit(ESTIMATE_SAMPLES)).scalars()]
    return (round(statistics.median(xs), 1) if xs else None), len(xs)


def _queued(conn, k: JobKind) -> int:
    return int(conn.execute(select(func.count()).select_from(jobs_t).where(and_(
        jobs_t.c.lane == JOB_TYPES[k.job_type].lane, jobs_t.c.state == QUEUED))).scalar_one())


def problem(exc: DomainError) -> dict[str, Any]:
    """오류 → {code, message + 다음 행동에 필요한 값}. 경로는 도구 응답 공통 처리에서 가린다."""
    return {"code": exc.code, "message": exc.message, **(pick(exc.extra, *PROBLEM_KEYS) or {})}


PROBLEM_KEYS = ("missing", "candidates", "versions", "errors", "entry_ids", "problems", "active_job_ids", "job_id", "retry_after_s")


def plan_job(ctx: AppContext, p: Principal, kind: str, case_id: str | None, params: dict[str, Any] | None) -> dict[str, Any]:
    cfg = ctx.settings.mcp
    mcp_limits.hit(p.client_token_id, "plans", cfg.plans_per_min)
    k, canon = _request(ctx, p, kind, case_id, params)
    problems: list[dict[str, Any]] = []
    chk = Checked({})
    with ctx.engine.connect() as conn:
        try:
            chk = k.check(ctx, conn, p, case_id, canon)
        except DomainError as exc:
            problems.append(problem(exc))
        ahead = _queued(conn, k)
        est, n = _estimate_s(conn, p, k, case_id)
    out = {"kind": k.kind, "label": k.label, "case_id": case_id,
           "params": {n: v for n, v in canon.items() if v != ""}, "ready": not problems, "target": chk.target,
           "problems": problems, "warnings": list(chk.warnings), "queue_ahead": ahead, "estimate_s": est,
           "estimate_samples": n, "confirm_required": k.heavy, "confirm_token": None, "confirm_expires_at": None,
           "units": {"estimate_s": "s(최근 성공 작업의 중앙값, null = 기록 없음)"}}
    mcp_audit.purge(ctx)
    if problems:
        out["next"] = "problems 를 먼저 해결한 뒤 plan_job 을 다시 부른다."
        return out
    if k.heavy:
        raw = CONFIRM_TOKEN_PREFIX + secrets.token_urlsafe(32)
        pid = str(uuid.uuid4())
        with ctx.engine.begin() as conn:
            conn.execute(insert(mcp_plans).values(
                id=pid, confirm_hash=secret_hash(raw), client_token_id=p.client_token_id, project_id=p.token_project_id,
                kind=k.kind, case_id=case_id, params_sha256=_digest(canon, chk.pins),
                expires_at=func.now() + literal(timedelta(seconds=cfg.confirm_ttl_s))))
            out["confirm_expires_at"] = conn.execute(select(mcp_plans.c.expires_at).where(mcp_plans.c.id == pid)).scalar_one()
        out["confirm_token"] = raw
    out["next"] = "이 계획을 사용자에게 보여 주고 동의를 받은 뒤 같은 kind·case_id·params 로 run_job 을 부른다" + (
        "(confirm_token 포함)." if k.heavy else ".")
    return out


# ---------------------------------------------------------------- 실행
def _confirm_invalid(why: str, **extra: Any) -> DomainError:
    return conflict("CONFIRM_INVALID", f"확인 토큰을 쓸 수 없습니다: {why}. plan_job 을 다시 불러 사용자 동의를 받으세요", **extra)


def _plan_row(ctx: AppContext, p: Principal, k: JobKind, case_id: str | None, canon: dict[str, Any], token: str) -> str:
    """확인 토큰이 이 요청의 것인지 확인 → 계획 ID. 여기서는 쓰지 않는다(소비는 작업 생성 트랜잭션)."""
    with ctx.engine.connect() as conn:
        r = conn.execute(select(mcp_plans, (mcp_plans.c.expires_at <= func.now()).label("expired")).where(and_(
            mcp_plans.c.confirm_hash == secret_hash(token), mcp_plans.c.client_token_id == p.client_token_id))).mappings().first()
        if r is None:
            raise _confirm_invalid("모르는 토큰이거나 만료되었습니다")
        if r["used_at"] is not None:
            raise _confirm_invalid("이미 사용했습니다", job_id=r["used_job_id"])
        if r["expired"]:
            raise _confirm_invalid("만료되었습니다")
        if r["kind"] != k.kind or r["case_id"] != case_id:
            raise _confirm_invalid("계획한 종류·대상과 다릅니다")
        pins = None if k.needs_case else k.check(ctx, conn, p, case_id, canon).pins
    if r["params_sha256"] != _digest(canon, pins):
        raise _confirm_invalid("계획한 인수와 다르거나 그 사이 대상(t*·지지점·결과·라이브러리 항목)이 바뀌었습니다")
    return r["id"]


def _origin(ctx: AppContext, p: Principal, plan_id: str | None) -> jobs_repo.JobOrigin:
    limit = ctx.settings.mcp.max_active_jobs

    def before(conn) -> None:       # 토큰별 잠금 → 동시 요청도 한도를 넘지 않는다
        conn.execute(select(func.pg_advisory_xact_lock(func.hashtext("esl-mcp-jobs:" + p.client_token_id))))
        ids = list(conn.execute(select(jobs_t.c.id).where(and_(
            jobs_t.c.client_token_id == p.client_token_id, jobs_t.c.state.notin_(list(TERMINAL))))).scalars())
        if len(ids) >= limit:
            raise DomainError("TOKEN_ACTIVE_JOB_LIMIT", f"이 연결로 만든 작업이 이미 {len(ids)}개 진행 중입니다(최대 {limit}개). "
                              "끝나기를 기다리거나 취소하세요", status=429, active_job_ids=ids)

    def after(conn, job_id: str) -> None:
        if plan_id is None:
            return
        n = conn.execute(update(mcp_plans).where(and_(
            mcp_plans.c.id == plan_id, mcp_plans.c.used_at.is_(None), mcp_plans.c.expires_at > func.now()))
            .values(used_at=func.now(), used_job_id=job_id)).rowcount
        if n != 1:
            raise _confirm_invalid("이미 사용했거나 만료되었습니다")

    return jobs_repo.JobOrigin(p.client_token_id, before, after)


def run_job(ctx: AppContext, p: Principal, kind: str, case_id: str | None, params: dict[str, Any] | None,
            confirm_token: str | None) -> dict[str, Any]:
    k, canon = _request(ctx, p, kind, case_id, params)
    plan_id = None
    if k.heavy:
        if not confirm_token:
            raise DomainError("CONFIRM_REQUIRED", "무거운 작업입니다. plan_job 결과를 사용자에게 보여 주고 동의를 받은 뒤 그 "
                              "confirm_token 과 함께 부르세요", status=428)
        plan_id = _plan_row(ctx, p, k, case_id, canon, confirm_token)
    var = jobs_repo.job_origin.set(_origin(ctx, p, plan_id))
    try:
        out = k.create(ctx, p, case_id, canon)
    finally:
        jobs_repo.job_origin.reset(var)
    job = out.pop("job")
    return {"job_id": job["id"], "kind": k.kind, **pick(job, "job_type", "state", "queue_position"), **out,
            "next": "get_job 으로 진행 상태를 확인한다."}


def cancel_job(ctx: AppContext, p: Principal, job_id: str) -> dict[str, Any]:
    job = owned(ctx, p, "job", job_id)
    if job["client_token_id"] != p.client_token_id:
        raise forbidden("이 MCP 연결로 만든 작업만 취소할 수 있습니다")
    j = jobs_svc.cancel_job(ctx, p, job_id)
    return {"job_id": j["id"], **pick(j, "job_type", "state", "cancel_requested")}
