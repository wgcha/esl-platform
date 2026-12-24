"""서비스 공용: 설정 확인(503), Case 조회(404), 권한(403), 직렬화(lease_* 제거)."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy.engine import Connection

from ...core.auth import Principal
from ...core.errors import DomainError, forbidden, not_found
from ...core.inputs import esl_run_stale, extract_stale  # noqa: F401 - 서비스들이 여기서 import
from ...core.repositories import cases as cases_repo
from ...core.repositories import jobs as jobs_repo
from ...core.repositories.jobs import LEASE_COLUMNS
from ...core.state_machine import QUEUED
from ...core.verdicts import PASSING, is_passing  # noqa: F401 - 통과 판정 한 곳(계약 esl_validate_tiers.md §4.1)
from ..context import AppContext


def require_config_ok(ctx: AppContext) -> None:
    if not ctx.config.ok:
        raise DomainError("CONFIG_INVALID", "설정 검증 실패로 쓰기 작업을 할 수 없습니다", status=503,
                          errors=ctx.config.errors())


def require_execute(principal: Principal, project_id: str) -> None:
    if not principal.can_execute(project_id):
        raise forbidden("이 프로젝트에서 실행 권한(power 이상)이 없습니다")


def load_case(conn: Connection, case_id: str, *, for_update: bool = False) -> dict[str, Any]:
    case = cases_repo.get_case(conn, case_id, for_update=for_update)
    if case is None:
        raise not_found("CASE_NOT_FOUND", "Case 를 찾을 수 없습니다")
    return case


def load_job(conn: Connection, job_id: str, *, for_update: bool = False) -> dict[str, Any]:
    job = jobs_repo.get_job(conn, job_id, for_update=for_update)
    if job is None:
        raise not_found("JOB_NOT_FOUND", "작업을 찾을 수 없습니다")
    return job


def case_dir(ctx: AppContext, case: dict[str, Any]) -> str:
    return os.path.join(ctx.settings.storage.esl_root, case["folder_name"])


def analysis_dir(ctx: AppContext, analysis: dict[str, Any]) -> str:
    """<esl_root>/_analysis/<id> (dir_rel 은 esl_root 기준 상대경로)."""
    return os.path.join(ctx.settings.storage.esl_root, *analysis["dir_rel"].split("/"))


def require_library_config(ctx: AppContext) -> dict[str, Any]:
    require_config_ok(ctx)
    if ctx.config.library is None:
        raise DomainError("LIBRARY_CONFIG_MISSING", "라이브러리 설정(library)이 없어 등록·분석을 할 수 없습니다",
                          status=503)
    return ctx.config.library


RUN_ALL_JOB_TYPES = ("CASE_EXTRACT", "ESL_SOLVE", "VALIDATE")


def require_no_run_all(conn: Connection, case_id: str) -> None:
    """v0.13.0 RA-D-7: 그 Case 의 일괄 실행 체인이 RUNNING 이면 상태 변경 API 는 409 RUN_ALL_ACTIVE."""
    from ...core.repositories import run_all as run_all_repo

    run = run_all_repo.running_for_case(conn, case_id)
    if run is not None:
        raise DomainError("RUN_ALL_ACTIVE", "일괄 실행 중인 Case 입니다 — 먼저 [일괄 취소] 하세요", status=409,
                          run_all_id=run["id"])


def require_active_case(case: dict[str, Any]) -> None:
    if case["status"] != "ACTIVE":
        raise DomainError("CASE_ARCHIVED", "보관된 Case 입니다", status=409)


# ---------------------------------------------------------------- 직렬화
def case_out(ctx: AppContext, case: dict[str, Any], stage_status: dict | None = None,
             h3d_metas: dict[str, Any] | None = None) -> dict[str, Any]:
    """h3d_metas = {h3d_path: meta} (목록은 한 번에 조회해 넘김). None 이면 H3D 입력 Case 만 여기서 조회."""
    d = dict(case)
    d["input_h3d_meta"] = None
    if case.get("input_kind") == "H3D" and case.get("h3d_path"):
        if h3d_metas is not None:
            d["input_h3d_meta"] = h3d_metas.get(case["h3d_path"])
        else:
            from .uploads import h3d_meta_for

            with ctx.engine.connect() as conn:
                d["input_h3d_meta"] = h3d_meta_for(conn, case["h3d_path"])
    d["case_dir"] = case_dir(ctx, case)
    d["folder_path"] = d["case_dir"]
    if stage_status is not None:
        d["stage_status"] = stage_status
    return d


def require_job_view(principal: Principal, job: dict[str, Any]) -> None:
    """OPT_RUN 작업(opt_runs 에 묶인 작업)·비드 DOE 작업(bead_does)·SCX_FETCH(업로드 세션, v0.11.0)는 그 프로젝트 조회 권한이
    있어야 조회(최적화 실행·DOE 연구 조회와 같은 규칙)."""
    if (job.get("opt_run_id") or job.get("bead_doe_id") or job.get("upload_id") or job.get("verify_drop_id")) \
            and principal.role(job["project_id"]) is None:
        raise forbidden("이 프로젝트의 조회 권한이 없습니다")


def job_out(conn: Connection, job: dict[str, Any], *, with_steps: bool = False) -> dict[str, Any]:
    d = {k: v for k, v in job.items() if k not in LEASE_COLUMNS and k not in ("queue_seq", "holds_slot", "client_token_id",
                                                                                 "env_snapshot")}
    d["cancel_requested"] = job.get("cancel_requested_at") is not None
    d.pop("cancel_requested_at", None)
    d.pop("cancel_requested_by", None)
    params = dict(job.get("params") or {})
    params.pop("settings", None)  # 코어 설정 스냅샷은 크고 내부용
    if isinstance(params.get("base"), dict) and "rad_path" in params["base"]:
        # OPT_RUN S1: 서버 절대경로는 응답에 넣지 않는다(파일명 rad_file_name 만)
        params["base"] = {k: v for k, v in params["base"].items() if k != "rad_path"}
    if job.get("bead_doe_id"):
        # 비드 DOE(v0.9.0): params.doe 는 워커용 스냅샷(입력·Case·업로드 절대경로, 설정) — 응답에는 요약만
        doe = params.get("doe") if isinstance(params.get("doe"), dict) else {}
        params = {"bead_doe_id": params.get("bead_doe_id"), "kind": params.get("kind"), "out_rel": params.get("out_rel"),
                  "rev": doe.get("rev"), "matrix_sha256": doe.get("matrix_sha256")}
    if job.get("verify_drop_id"):
        # v0.12.0 검증 낙하: params 는 워커용(Case rad·DOE 폴더 절대경로, 코어 설정) — 응답에는 대상 id 만
        params = {k: params.get(k) for k in ("verify_drop_id", "bead_doe_id", "design_id", "case_id") if k in params}
    d["params"] = params
    d["queue_position"] = None
    if job["state"] == QUEUED and job.get("queue_seq") is not None:
        from sqlalchemy import and_, func, select

        from ...core.db.tables import jobs

        d["queue_position"] = int(conn.execute(
            select(func.count()).where(and_(jobs.c.state == QUEUED, jobs.c.lane == job["lane"],
                                            jobs.c.queue_seq <= job["queue_seq"]))
        ).scalar_one())
    if with_steps:
        d["steps"] = [{k: v for k, v in s.items() if k not in ("outputs", "log_rel", "id", "job_id", "command")}
                      for s in jobs_repo.get_steps(conn, job["id"])]
    return d


def esl_run_out(case: dict[str, Any], run: dict[str, Any], conn: Connection | None = None) -> dict[str, Any]:
    d = dict(run)
    d["latest_validation_id"] = None
    if conn is not None:
        vals = cases_repo.list_validations(conn, esl_run_id=run["id"])
        d["latest_validation_id"] = vals[0]["id"] if vals else None
    d["stale"] = esl_run_stale(case, run)
    d["is_current"] = case.get("current_esl_run_id") == run["id"]
    return d


def validation_status(val: dict[str, Any]) -> str:
    """표시 상태(계약 esl_disp_primary.md §3.3): scheme 이 없으면 LEGACY(이전 판정 체계), 아니면 verdict."""
    return val["verdict"] if val.get("scheme") else "LEGACY"


def validation_out(case: dict[str, Any], run: dict[str, Any], val: dict[str, Any]) -> dict[str, Any]:
    d = dict(val)
    d["status"] = validation_status(val)
    d["stale"] = esl_run_stale(case, run) or case.get("current_esl_run_id") != run["id"]
    return d
