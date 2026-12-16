"""코어(`esl`) 호출 어댑터 — 플랫폼에서 코어를 부르는 **유일한** 곳.

- 계산은 `esl.pipeline.run(...)` 단일 진입점(계약 esl_platform_p1b.md §2). 코어 시그니처가 바뀌는 중일 수 있어
  `inspect.signature`로 받는 인자만 골라 넘긴다(설정은 `cfg=`(dict) 또는 `config_path_or_dict`/`config_path`).
- 동기 API(지지점 제안·저장, 경로 확인)에 필요한 소규모 보조 함수(`list_parts`, `scan_includes`,
  `pca_corners`, `pick_321`, 설정 검증, `/status` 용 솔버 백엔드 조회)도 여기서만 import 한다. 없으면 `CoreUnavailable`.
- 코어 오류(`esl.errors.EslError`)는 `CoreError(code, message)`로 바꿔 플랫폼 코드가 코어 예외 타입에 묶이지 않게 한다.
- P2(계약 esl_p2_library.md §7·§11) 예외 목록 확장: Case 보고서는 `esl.pipeline.run(stage="report")`(기존 진입점).
  전 요소 비교 API 용 `esl.report.field`(downsample·section·normalize·histogram·REASONS), 라이브러리
  `esl.library`(settings·entry·analysis·optdeck·report_analysis·scene_meta·_util.Writer, cli.reference_compliance)
  — 라이브러리 코어에는 플랫폼용 단일 진입점이 없어(파일 색인 기반 CLI) 등록·분석·덱·보고서 순서 조립을 여기서 한다.
"""

from __future__ import annotations

import copy
import importlib
import inspect
import time
from collections.abc import Callable
from typing import Any

DEFAULT_STAGES = ("extract", "tstar", "esl", "validate", "export")


class CoreError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class CoreUnavailable(CoreError):
    def __init__(self, what: str) -> None:
        super().__init__("CORE_UNAVAILABLE", f"코어 기능을 찾을 수 없습니다: {what}")


def _mod(name: str):
    try:
        return importlib.import_module(name)
    except ImportError as exc:  # pragma: no cover - 배포 오류
        raise CoreUnavailable(f"{name} ({exc})") from None


def _attr(module: str, name: str):
    m = _mod(module)
    fn = getattr(m, name, None)
    if fn is None:
        raise CoreUnavailable(f"{module}.{name}")
    return fn


def _esl_error_type():
    try:
        return importlib.import_module("esl.errors").EslError
    except (ImportError, AttributeError):  # pragma: no cover
        return ()


def _wrap(fn: Callable, *args, **kwargs):
    err = _esl_error_type()
    try:
        return fn(*args, **kwargs)
    except CoreError:
        raise
    except Exception as exc:
        if err and isinstance(exc, err):
            raise CoreError(getattr(exc, "code", "CORE_ERROR"), getattr(exc, "message", str(exc))) from None
        raise


# ---------------------------------------------------------------- 정보
def core_version() -> str:
    return str(getattr(_mod("esl"), "__version__", "unknown"))


def stages() -> tuple[str, ...]:
    return tuple(getattr(_mod("esl.pipeline"), "STAGES", DEFAULT_STAGES))


def solver_backends(core_cfg: dict | None) -> dict[str, Any]:
    """`GET /status` tools: 코어 ShellModel 과 같은 규칙(esl.mech.shell)으로 해석한 solver.backend 와 사용 가능 목록.

    - ``solver_backend``: 설정 값을 ``resolve_backend`` 로 해석한 값(= ShellModel.stats["backend"]; auto → 설치된
      직접법 1순위). 설정 백엔드가 미설치면 설정 값 그대로.
    - ``solver_backends_available``: ``available_backends()`` (우선순위 순) + ``iterative``(항상 가능).
    """
    requested = str(((core_cfg or {}).get("solver") or {}).get("backend") or "auto")
    shell = _mod("esl.mech.shell")
    avail = list(shell.available_backends())
    if "iterative" not in avail:
        avail.append("iterative")
    try:
        backend = shell.resolve_backend(requested)
    except Exception:  # 미설치 백엔드 지정 → 작업 실행 시 코어가 INPUT_INVALID
        backend = requested
    return {"solver_backend": backend, "solver_backends_available": avail}


# ---------------------------------------------------------------- 설정
def validate_core_settings(cfg: Any) -> dict:
    fn = _attr("esl.config", "validate_settings")
    return _wrap(fn, copy.deepcopy(cfg))


def load_core_config(path: str) -> dict:
    fn = _attr("esl.config", "load_config")
    return _wrap(fn, path)


# ---------------------------------------------------------------- 파이프라인
def run_signature() -> list[str]:
    return list(inspect.signature(_attr("esl.pipeline", "run")).parameters)


def run_pipeline(
    cfg: dict,
    rad: str,
    results: str,
    out: str,
    stage: str,
    *,
    frame: int | None = None,
    support_nodes: list[int] | None = None,
    echo: Callable[[str], None] | None = None,
    export_targets: list[str] | None = None,
    tag: str | None = None,
) -> dict:
    """`esl.pipeline.run` 1회 호출. 받지 않는 인자는 넘기지 않는다(시그니처 검사)."""
    fn = _attr("esl.pipeline", "run")
    params = inspect.signature(fn).parameters
    kw: dict[str, Any] = {}
    if "cfg" in params:
        kw["cfg"] = copy.deepcopy(cfg)
    elif "config_path_or_dict" in params:
        kw["config_path_or_dict"] = copy.deepcopy(cfg)
    elif "config" in params:
        kw["config"] = copy.deepcopy(cfg)
    else:
        raise CoreUnavailable("esl.pipeline.run 이 설정 dict 를 받지 않음")
    for name, value in (("rad", rad), ("results", results), ("out", out), ("stage", stage)):
        if name not in params:
            raise CoreUnavailable(f"esl.pipeline.run 인자 {name}")
        kw[name] = value
    if frame is not None:
        if "frame" not in params:
            raise CoreUnavailable("esl.pipeline.run 인자 frame")
        kw["frame"] = int(frame)
    if support_nodes is not None:
        if "support_nodes" not in params:
            raise CoreUnavailable("esl.pipeline.run 인자 support_nodes")
        kw["support_nodes"] = [int(n) for n in support_nodes]
    if echo is not None and "echo" in params:
        kw["echo"] = echo
    if export_targets is not None:
        if "export_targets" not in params:
            raise CoreUnavailable("esl.pipeline.run 인자 export_targets")
        kw["export_targets"] = [str(t) for t in export_targets]
    if tag is not None:
        if "tag" not in params:
            raise CoreUnavailable("esl.pipeline.run 인자 tag")
        kw["tag"] = str(tag)
    rec = _wrap(fn, **kw)
    return rec if isinstance(rec, dict) else {}


# ---------------------------------------------------------------- 동기 API 보조
def list_parts(rad: str, max_depth: int, include_path_map: dict | None = None) -> list[dict]:
    fn = _attr("esl.rad", "list_parts")
    kw: dict[str, Any] = {}
    params = inspect.signature(fn).parameters
    if "max_include_depth" in params:
        kw["max_include_depth"] = max_depth
    if "include_path_map" in params and include_path_map:
        kw["include_path_map"] = include_path_map
    return list(_wrap(fn, rad, **kw))


def scan_includes(rad: str, max_depth: int, include_path_map: dict | None = None) -> list[str]:
    fn = _attr("esl.rad", "scan_includes")
    kw: dict[str, Any] = {}
    params = inspect.signature(fn).parameters
    if "max_depth" in params:
        kw["max_depth"] = max_depth
    if "include_path_map" in params and include_path_map:
        kw["include_path_map"] = include_path_map
    return list(_wrap(fn, rad, **kw))


def extract_source_settings(core_settings: dict | None = None) -> dict:
    """설정 extract 의 h3d 변형률 결과 대체 키(기본값 채운 사본, 계약 esl_strain_fallback.md §2)."""
    return _wrap(_attr("esl.config", "extract_source_settings"), core_settings or {})


def bforce_settings(core_settings: dict | None = None) -> dict:
    """설정 bforce(경계력 ESL, 기본값 채움 — 계약 esl_bforce.md §9)."""
    return _wrap(_attr("esl.config", "bforce_settings"), core_settings or {})


def bforce_has_frame(extract_dir: str, frame: int) -> bool:
    """01_extract 에 그 프레임의 경계력 원자료가 있나(계약 esl_bforce_ondemand.md §1.3)."""
    return bool(_wrap(_attr("esl.io.bforce_csv", "has_frame"), extract_dir, int(frame)))


def bforce_merge(case_dir: str, fill_out: str, frames: list[int], *, tag: str, names: dict) -> dict:
    """bf 전용 추출 출력 → 01_extract/bforce.* 병합(§4.1). 오류 = CoreError(BF_FILL_OUTPUT·BF_FILL_MISMATCH 등)."""
    return _wrap(_attr("esl.io.bforce_ondemand", "merge"), case_dir, fill_out, list(frames), tag=tag, names=names)


def bforce_record(extract_dir: str, attempt: dict) -> None:
    """보충 시도 1건을 01_extract/bforce_ondemand.json 에 누적(§4.6)."""
    return _wrap(_attr("esl.io.bforce_ondemand", "record"), extract_dir, attempt)


def bforce_no_types_before(extract_dir: str, names: dict) -> dict | None:
    """판정 5: 같은 이름 후보로 종류를 하나도 못 찾은 이전 보충 기록(없으면 None)."""
    return _wrap(_attr("esl.io.bforce_ondemand", "no_types_before"), extract_dir, names)


# ---------------------------------------------------------------- v0.25.2 TM 직접 고른 t* — D 밖 프레임 채움(계약 esl_tstar_manual_jig_force.md §2.3·§2.4)
# 코어 접점 = esl.io.frame_fill(DECIDE·Facts·merge·기록 — 워커·백엔드 공용 독립 모듈)·esl.pipeline.frame_point. 판정·사실 모으기는
# worker/esl_worker/frame_fill.py 가 하고, 코어 호출은 이 래퍼만 거친다(코어 오류 = CoreError).
def frame_point(out_dir: str, cfg: dict | None, metric: str, frame_index: int) -> dict:
    """직접 고른 t* 의 값(§2.3): {frame_index, time, elem_id, value, auto{…}, ratio, rel, in_D, have}. 오류 FRAME_NOT_FOUND·PREREQUISITE_MISSING."""
    return _wrap(_attr("esl.pipeline", "frame_point"), out_dir, cfg or {}, metric, int(frame_index))


def frame_fill_facts_cls():
    """esl.io.frame_fill.Facts 클래스."""
    return _attr("esl.io.frame_fill", "Facts")


def frame_fill_decide(facts) -> dict:
    """판정 표 DECIDE(§2.4): {row, action: have|block|fill, code, text}."""
    return _wrap(_attr("esl.io.frame_fill", "decide"), facts)


def frame_fill_extract_facts(extract_dir: str, frame: int) -> dict:
    """01_extract 로 알 수 있는 사실 {have, dump_mode}."""
    return _wrap(_attr("esl.io.frame_fill", "extract_facts"), extract_dir, int(frame))


def frame_fill_frames_have(extract_dir: str) -> list[int]:
    """disp.npz·strain_frames.npz 둘 다에 있는 프레임(API frames_have)."""
    return [int(x) for x in _wrap(_attr("esl.io.frame_fill", "frames_have"), extract_dir)]


def frame_fill_request_keys(meta: dict, frame: int) -> dict:
    """TCL 채움 요청 키 {fr_only, fr_frames, strain_sources}."""
    return _wrap(_attr("esl.io.frame_fill", "request_keys"), meta, int(frame))


def frame_fill_merge(extract_dir: str, fill_out: str, frame: int, *, job_id: str | None = None) -> dict:
    """채움 출력 → 01_extract 병합 {frame, time, added}. 오류 FRAME_FILL_OUTPUT·FRAME_FILL_MISMATCH·FRAME_FILL_MERGE."""
    return _wrap(_attr("esl.io.frame_fill", "merge"), extract_dir, fill_out, int(frame), job_id=job_id)


def frame_fill_record(extract_dir: str, attempt: dict) -> None:
    """채움 시도 1건을 01_extract/frame_fill.json 에 누적."""
    return _wrap(_attr("esl.io.frame_fill", "record"), extract_dir, attempt)


def frame_fill_last_attempt(extract_dir: str, frame: int, job_id: str | None = None) -> dict | None:
    return _wrap(_attr("esl.io.frame_fill", "last_attempt"), extract_dir, int(frame), job_id)


def frame_fill_entry(extract_dir: str, frame: int) -> dict | None:
    """frames.json frames_fill 에서 그 프레임 항목(채운 프레임인지)."""
    return _wrap(_attr("esl.io.frame_fill", "fill_entry"), extract_dir, int(frame))


def frame_fill_read_meta(extract_dir: str) -> dict:
    """01_extract/frames.json(요청 키 request_keys 의 meta). 없거나 읽을 수 없으면 CoreError(PREREQUISITE_MISSING)."""
    import json as _json
    import os as _os

    p = _os.path.join(extract_dir, "frames.json")
    try:
        with open(p, encoding="utf-8-sig") as fh:
            d = _json.load(fh)
    except (OSError, ValueError):
        raise CoreError("PREREQUISITE_MISSING", "01_extract/frames.json 을 읽을 수 없습니다") from None
    if not isinstance(d, dict):
        raise CoreError("PREREQUISITE_MISSING", "01_extract/frames.json 형식 오류")
    return d


def tstar_manual_settings(core_settings: dict | None = None) -> dict:
    """tstar.manual_ratio_warn(v0.25.2 §2.5 — 코어 선택 키, 없으면 코어 기본값)."""
    return _wrap(_attr("esl.config", "tstar_manual_settings"), core_settings or {})


def dump_settings(core_settings: dict | None = None) -> dict:
    """extract.dump_keep·dump_max_bytes(기본값 채움)."""
    return _wrap(_attr("esl.config", "dump_settings"), core_settings or {})


def cumulative_prev(rad: str, part_title: str, out_csv: str, core_settings: dict | None = None) -> dict | None:
    """누적 씬(rad include 에 상태 파일 .sta/.str) 판정 → 대상 파트 이전 소성 CSV(prev.csv) 작성(계약
    esl_cumulative_input.md §15 Worker). 상태 파일이 없거나 cumulative.enabled=off 면 None(아무것도 쓰지 않음).
    반환 {n, state_files, min_increment, agg}. 코어 오류는 CoreError."""
    cfg = core_settings or {}
    cc = cfg.get("case") or {}
    cus = _attr("esl.config", "cumulative_settings")(cfg)
    if cus.get("enabled") in ("off", False):
        return None
    refs = scan_include_refs(rad, int(cc.get("rad_include_max_depth") or 8), cc.get("include_path_map") or None)
    is_state = _attr("esl.rad.state", "is_state_file")
    if not any(r.get("found") and is_state(r["path"]) for r in refs):
        return None
    parse = _attr("esl.rad", "parse_rad")
    model = _wrap(parse, rad, part_title, match=cc.get("part_title_match") or "exact_ci",
                  max_include_depth=int(cc.get("rad_include_max_depth") or 8),
                  material_override=cc.get("material_override") or None,
                  include_path_map=cc.get("include_path_map") or None,
                  thickness_source=cus["thickness_source"])
    if getattr(model, "state", None) is None:
        return None
    n = _wrap(_attr("esl.cumulative", "write_prev_csv"), model, out_csv, cus["epsp_agg"])
    return {"n": int(n), "state_files": [f["path"] for f in model.state["files"]],
            "min_increment": float(cus["min_increment"]), "agg": cus["epsp_agg"]}


def scan_include_refs(rad: str, max_depth: int, include_path_map: dict | None = None, follow=None) -> list[dict]:
    """include 참조(원문·경로·찾음 여부). follow(path) 가 참인 파일 안으로만 더 들어간다."""
    fn = _attr("esl.rad", "scan_include_refs")
    kw: dict[str, Any] = {"max_depth": max_depth, "follow": follow}
    if include_path_map:
        kw["include_path_map"] = include_path_map
    return list(_wrap(fn, rad, **kw))


def display_path(p):
    """사용자에게 보이는 경로 표기 통일(이슈 #24, esl.display.display_path)."""
    return _attr("esl.display", "display_path")(p)


def pca_corners(x0) -> dict:
    return _wrap(_attr("esl.mech.supports", "pca_corners"), x0)


def pick_321(x0, cand_idx) -> list[tuple[int, str]]:
    out = _wrap(_attr("esl.mech.supports", "pick_321"), x0, list(cand_idx))
    return [(int(i), str(d)) for i, d in out]


# v0.10.0(esl_menu_restructure.md §5): ② t* 확정 시 3-2-1 자동 선택·수동 3노드 검사(동기 API)
def support_check_settings(core_cfg: dict | None) -> dict:
    """코어 설정의 support.auto_check(없으면 기본값) — 코어 cfg 에는 주입하지 않는다."""
    return _attr("esl.config", "support_check_settings")(core_cfg or {})


def auto_support(x0, check_cfg: dict | None) -> dict:
    return _wrap(_attr("esl.mech.supports", "auto_321"), x0, check_cfg)


def check_support(x0, idx, check_cfg: dict | None) -> dict:
    return _wrap(_attr("esl.mech.supports", "check_321"), x0, list(idx), check_cfg)


def run_lib_export(spec: dict, echo: Callable[[str], None]) -> list[dict]:
    """EXPORT library 모드(자식 프로세스, esl_menu_restructure.md §6.2): spec["lib"] = esl_worker.lib_jobs.prepare_lib_export
    의 dict → 코어 esl.export.from_entry.run_items(항목별 try, 결과 = 항목 폴더 export.json)."""
    L = spec["lib"]
    run_items = _attr("esl.export.from_entry", "run_items")
    return _wrap(run_items, L["items"], spec["out"], L["targets"], L["cfg"], wait_s=float(L.get("wait_s") or 0.0),
                 echo=echo, progress=_progress(spec))


# ====================================================================== P2: 전 요소 비교(§7) — 동기 API 보조
def field_reasons() -> dict[int, str]:
    return {int(k): str(v) for k, v in _attr("esl.report.field", "REASONS").items()}


def field_downsample(xi, eta, eps_rad, valid, max_points: int):
    """(idx 오름차순, cell(dx,dy) 또는 None). esl.report.field.downsample 그대로."""
    return _wrap(_attr("esl.report.field", "downsample"), xi, eta, eps_rad, valid, int(max_points))


def field_normalize(v, rng):
    return _wrap(_attr("esl.report.field", "normalize"), v, rng)


def field_section(fixed_norm, along, n0, w_rel, w_val, at: float, band: float) -> dict:
    return _wrap(_attr("esl.report.field", "section"), fixed_norm, along, n0, w_rel, w_val, float(at), float(band))


def field_robust_range(values, kind: str) -> dict:
    """견고한 컬러 범위 {min, max, basis, raw}(계약 esl_disp_primary.md §14). kind = sym | zero | minmax."""
    return _wrap(_attr("esl.report.field", "robust_range"), values, kind)


def field_section_stats(s, w_rel, w_val, U) -> dict:
    """{dw, stats} — 단면 Δw 와 통계(§15.2). w_val=None 이면 dw 빈 배열."""
    return _wrap(_attr("esl.report.field", "section_stats"), s, w_rel, w_val, U)


def field_section_line(plane, xi_range, eta_range, axis: str, at: float, band: float) -> dict:
    return _wrap(_attr("esl.report.field", "section_line"), plane, xi_range, eta_range, axis, float(at), float(band))


def field_normalized_point(ab, xi_range, eta_range) -> tuple[float, float]:
    return _wrap(_attr("esl.report.field", "normalized_point"), ab, xi_range, eta_range)


def field_err_range(err_pct) -> float | None:
    """오차 % 대칭 색 범위 R(= 보고서 히스토그램 범위, P99 |오차| 의 nice ceil, 최소 1%)."""
    h = _wrap(_attr("esl.report.field", "histogram"), err_pct, 20)
    return h.get("range_pct")


# ====================================================================== 0.5.8: ④ 3D 하중 보기(계약 esl_3d_load.md §3)
def view3d_build(out_dir: str, **kw) -> dict:
    """``esl.view3d.build_view`` — out_dir 에 part.glb·(part_lod.glb)·values.bin·manifest.json 을 쓰고 manifest 를 돌려준다."""
    return _wrap(_attr("esl.view3d", "build_view"), out_dir, **kw)


def view3d_builder_version() -> int:
    return int(_attr("esl.view3d", "BUILDER_VERSION"))


def view3d_recon_build(out_dir: str, **kw) -> dict:
    """v0.24.1 ``esl.view3d.build_recon`` — out_dir 에 recon.bin·recon.json(목표·응답·오차) 을 쓰고 recon dict 를 돌려준다."""
    return _wrap(_attr("esl.view3d", "build_recon"), out_dir, **kw)


def view3d_src_plan() -> dict:
    """v0.24.1 3D 하중 출처 표(``esl.view3d_src``): {keys, rows(CASE_PLAN), recon_version}. 행은 읽기 전용으로 쓴다."""
    return {"keys": tuple(_attr("esl.view3d_src", "KEYS")), "rows": tuple(_attr("esl.view3d_src", "CASE_PLAN")),
            "recon_version": int(_attr("esl.view3d", "RECON_VERSION"))}


def view3d_case_status(**kw) -> dict:
    """v0.24.1 ``esl.view3d_src.case_status``(row, summary, have, doc_reason) — 순수 판정."""
    return _wrap(_attr("esl.view3d_src", "case_status"), **kw)


def val_src_plan() -> dict:
    """v0.24.3 ④ 검증 출처 표(``esl.val_src``, esl_validate_sources.md §2·§5): 행(VAL_PLAN 사본)·키·legacy 키·파일 이름·
    문구 표 사본. 백엔드는 행 열만 읽고 출처 이름으로 분기하지 않는다."""
    import copy

    vs = _mod("esl.val_src")
    return {"keys": tuple(vs.KEYS), "rows": copy.deepcopy(tuple(vs.VAL_PLAN)), "legacy": str(vs.legacy_key()),
            "sources_json": str(vs.SOURCES_JSON), "schema": str(vs.SCHEMA_SOURCES),
            "reason_text": dict(vs.REASON_TEXT), "note_text": dict(vs.NOTE_TEXT), "label": dict(vs.LABEL),
            "limit_class": dict(vs.LIMIT_CLASS), "limit_class_text": dict(vs.LIMIT_CLASS_TEXT)}


def val_row_status(**kw) -> dict:
    """v0.24.3 ``esl.val_src.row_status``(row, have_load, doc, summary) — 순수 판정 {status, code, reason}."""
    return _wrap(_attr("esl.val_src", "row_status"), **kw)


def val_reason_text(code: str | None, detail: str | None = None) -> str | None:
    """v0.24.3 ``esl.val_src.reason_text`` — 검증 출처 사유 문구(VAL_SRC_NOT_RUN·VALIDATION_FILES_GONE … 원본 한 곳)."""
    return _wrap(_attr("esl.val_src", "reason_text"), code, detail)


# ====================================================================== P2: 라이브러리(§1~§5, §11)
def _lib_cfg(cfg: dict) -> dict:
    """JSON 왕복(작업 params) 뒤의 라이브러리 설정 정리: ISTA 6 면 번호 키를 정수로."""
    cfg = copy.deepcopy(cfg)
    if cfg.get("_ista6"):
        cfg["_ista6"] = _wrap(_attr("esl.library.settings", "load_ista6_dict"), cfg["_ista6"])
    return cfg


def load_library_config(path: str) -> dict:
    return _wrap(_attr("esl.library.settings", "load"), path)


def validate_library_settings(d: Any, base_dir: str) -> dict:
    """설정 dict 검증(esl.library.settings 스키마) + ista6 표 읽기(상대경로는 base_dir 기준)."""
    import os

    import yaml

    st = _mod("esl.library.settings")
    cfg = _wrap(st.validate, copy.deepcopy(d))
    cfg["_path"] = None
    cfg["_ista6"] = None
    ip = (cfg.get("library") or {}).get("ista6")
    if ip:
        ip = ip if os.path.isabs(ip) else os.path.join(base_dir, ip)
        if not os.path.isfile(ip):
            raise CoreError("CONFIG_INVALID", f"library.ista6: 파일 없음 {ip}")
        with open(ip, encoding="utf-8-sig") as fh:
            cfg["_ista6"] = _wrap(st.load_ista6_dict, yaml.safe_load(fh), ip)
    return cfg


def interpret_orient(orient: str | None, drop_type: str | None, lib_cfg: dict) -> tuple[dict, list[str]]:
    """ISTA 6 orient 해석(면 목록·낙하 분류) — 메타 수정(PATCH) 시 drop_class 재계산."""
    cfg = _lib_cfg(lib_cfg)
    return _wrap(_attr("esl.library.scene_meta", "interpret_orient"), orient, drop_type, cfg.get("_ista6"))


def build_library_entry(case_dir: str, run_id: str, out_root: str, entry_id: str, lib_cfg: dict, *,
                        scene_path: str | None = None, registered_by: str | None = None,
                        mode_cfg: dict | None = None) -> dict:
    """Case 의 run 스냅샷(runs/<run_id>/)으로 라이브러리 항목을 만들어 ``<out_root>/entries/<entry_id>/`` 에 저장.

    코어 ``entry.build`` → entry_id 를 플랫폼 id 로 바꿈(코어 결정적 id 는 ``core_entry_id``) → ``entry.save``
    (Writer: out_root 안에서만 쓰고 Case 폴더와 겹치면 거부, 이미 있으면 ENTRY_EXISTS). 반환: 항목 meta(JSON).
    v0.7.0: 등록 시 meta.topo_sha256·deform_mode(변형 모드 자동 분류, 기준값 = mode_cfg = 설정 opt_run.mode)를 함께 계산.
    """
    import os

    en = _mod("esl.library.entry")
    st = _mod("esl.library.settings")
    U = _mod("esl.library._util")
    cfg = _lib_cfg(lib_cfg)
    lib = cfg["library"]
    e = _wrap(en.build, case_dir, run_id, scene_path=scene_path, rules=st.scene_rules(cfg), nx=lib["grid"]["nx"],
              ny=lib["grid"]["ny"], axis_ref=lib["axis_ref"], top_n=lib["top_nodes"], mass=None,
              registered_by=registered_by, mode_cfg=mode_cfg)
    e.meta["core_entry_id"] = e.meta["entry_id"]
    e.meta["entry_id"] = entry_id
    w = _wrap(U.Writer, out_root, inputs=[("Case 폴더", case_dir)])
    _wrap(en.save, e, os.path.join(out_root, "entries", entry_id), w)
    return U.jsonable(e.meta)


def sort_versions(versions) -> list[str]:
    """설계 버전 자연 정렬(v2 < v10) — esl.library.compare 규칙."""
    return list(_attr("esl.library.compare", "sort_versions")(versions))


def previous_version(versions, new: str) -> str | None:
    return _attr("esl.library.compare", "previous_version")(versions, new)


def _overlay(entry, ov: dict | None) -> None:
    """DB 메타(사용자 수정 가능)를 항목 meta 에 덮어쓴다: 분석·보고서가 DB 값을 쓰도록."""
    if not ov:
        return
    meta = entry.meta
    if ov.get("entry_id"):
        meta["entry_id"] = ov["entry_id"]
    m = dict(meta.get("model") or {})
    om = ov.get("model") or {}
    for k_db, k_core in (("name", "product"), ("inch", "inch"), ("version", "version"), ("date", "date")):
        if k_db in om:
            m[k_core] = om[k_db]
    if "product_mass" in om:
        pm = om["product_mass"]
        m["mass"] = {"value": pm, "source": "user"} if pm is not None else {"value": None, "source": None}
    meta["model"] = m
    s = dict(meta.get("scene") or {})
    for k_db, k_core in (("project", "project"), ("scenario", "scenario"), ("seq", "seq"), ("drop_type", "drop_type"),
                         ("drop_class", "drop_class"), ("round", "round"), ("scene_no", "scene"),
                         ("orient", "orient"), ("suffix", "suffix"), ("variant", "variant")):
        if k_db in (ov.get("scene") or {}):
            s[k_core] = ov["scene"][k_db]
    meta["scene"] = s
    if ov.get("verdict") is not None:
        q = dict(meta.get("quality") or {})
        q["verdict"] = ov["verdict"]
        # v0.10.0(esl_menu_restructure.md §7.4): 판정 원본 = DB quality(재검증 전환 반영) — status·scheme 도 덮어쓴다
        for k in ("status", "scheme"):
            if k in ov:
                q[k] = ov[k]
        meta["quality"] = q


def _load_entry(d: str, ov: dict | None, raw: bool):
    en = _mod("esl.library.entry")
    e = _wrap(en.load, d, raw=raw, verify=True)
    _overlay(e, ov)
    return e


def run_library_stage(spec: dict, echo: Callable[[str], None]) -> dict:
    """LIB_ANALYZE·LIB_COMPARE 의 코어 단계 1개(자식 프로세스). spec["stage"]: lib_analyze | lib_optdeck |
    lib_xcompare | lib_report | lib_compare.

    spec["lib"] = {cfg, lib_root, entries:[{id, dir, overlay}], target:{id, dir, overlay}|None, options, filters,
    analysis_id, title}. 산출물은 spec["out"](= <esl_root>/_analysis/<id>/) 아래만(Writer: 라이브러리 폴더와 겹치면 거부,
    기존 파일은 _backup/<ts>/ 로 이동).
    """
    stage = spec["stage"]
    fn = {"lib_analyze": _lib_analyze, "lib_optdeck": _lib_optdeck, "lib_xcompare": _lib_xcompare,
          "lib_report": _lib_report, "lib_compare": _lib_compare}.get(stage)
    if fn is None:
        raise CoreError("INPUT_INVALID", f"알 수 없는 라이브러리 단계: {stage}")
    return _wrap(fn, spec, echo)


def _writer(spec: dict):
    U = _mod("esl.library._util")
    return _wrap(U.Writer, spec["out"], inputs=[("라이브러리", spec["lib"]["lib_root"])])


def _lib_analyze(spec: dict, echo) -> dict:
    import os

    an = _mod("esl.library.analysis")
    L = spec["lib"]
    cfg = _lib_cfg(L["cfg"])
    out = spec["out"]
    tgt = L.get("target")
    target = _load_entry(tgt["dir"], tgt.get("overlay"), raw=True) if tgt else None
    entries = []
    for it in L["entries"]:
        e = _load_entry(it["dir"], it.get("overlay"), raw=False)
        if target is not None and e.meta.get("mesh_sha256") == target.meta.get("mesh_sha256"):
            e = _load_entry(it["dir"], it.get("overlay"), raw=True)
        entries.append(e)
    opts = dict(cfg["analysis"])
    oc = cfg.get("optdeck") or {}
    opts["deck_cases"] = (L.get("options") or {}).get("optdeck_cases") or oc.get("cases") or "all"
    opts["max_cases"] = oc.get("max_cases") or 60
    for k in ("normalization", "n_representative", "svd_energy", "worst_case", "target_mass", "target_inch"):
        v = (L.get("options") or {}).get(k)
        if v is not None:
            opts[k] = v
    echo(f"[lib_analyze] 항목 {len(entries)}개, 대상 {tgt['id'] if tgt else '없음'}, 옵션 "
         + ", ".join(f"{k}={opts[k]}" for k in ("normalization", "n_representative", "svd_energy", "worst_case",
                                                 "deck_cases", "max_cases")))
    res, arrays = _wrap(an.run, entries, target, opts)
    res["analysis_id"] = L["analysis_id"]
    res["filters"] = L.get("filters") or {}
    res["library_root"] = L["lib_root"]
    res["config_path"] = cfg.get("_path")
    w = _writer(spec)
    w.makedirs(out)
    files = _wrap(an.save, res, arrays, out, w)
    dk = res.get("deck") or {}
    echo(f"[lib_analyze] SVD r={res['svd']['n_modes']}, 대표 "
         + ", ".join(f"{lc['label']}={lc['entry_id']}" for lc in res["load_cases"])
         + f", 덱 {dk.get('mode')} subcase {dk.get('n_subcases')}" + (" (자동 축소)" if dk.get("reduced") else "")
         + f" → {os.path.basename(out)} ({', '.join(files)})")
    for x in res.get("warnings") or []:
        echo(f"  경고: {x}")
    return {"files": files}


def _read_analysis(out: str):
    import os

    U = _mod("esl.library._util")
    p = os.path.join(out, "analysis.json")
    if not os.path.isfile(p):
        raise CoreError("PREREQUISITE_MISSING", f"분석 결과가 없음: {p}")
    return U.read_json(p), U.load_npz(os.path.join(out, "mapped_loads.npz"))


def _lib_optdeck(spec: dict, echo) -> dict:
    import os

    import numpy as np

    od = _mod("esl.library.optdeck")
    lcli = _mod("esl.library.cli")
    U = _mod("esl.library._util")
    L = spec["lib"]
    cfg = _lib_cfg(L["cfg"])
    out = spec["out"]
    res, arrays = _read_analysis(out)
    if not res.get("target") or not L.get("target"):
        raise CoreError("INPUT_INVALID", "대상 모델 없는 분석은 덱을 만들 수 없음")
    tgt = _load_entry(L["target"]["dir"], L["target"].get("overlay"), raw=True)
    mesh = tgt.mesh()
    if not np.array_equal(np.asarray(arrays["node_id"]), np.asarray(mesh["node_id"])):
        raise CoreError("ID_MISMATCH", "mapped_loads.npz node_id 가 대상 메시와 다름")
    sup = [(s["node_id"], s["dof"]) for s in tgt.meta["esl"]["supports"]]
    an = _mod("esl.library.analysis")
    lcs = _wrap(an.optdeck_load_cases, res, arrays)
    oc = dict(cfg["optdeck"])
    oc.pop("cases", None)
    oc.pop("max_cases", None)
    obj = (L.get("options") or {}).get("objective")
    if obj:
        oc["objective"] = obj
    mode = oc.pop("reference_compliance")
    solver = oc.pop("solver")
    if mode == "solve":
        refs = _wrap(lcli.reference_compliance, mesh, sup, [x["f"] for x in lcs], solver)
        for x, rv in zip(lcs, refs):
            x["ref"] = rv
    oc["header"] = [f"analysis {L['analysis_id']} target {tgt.entry_id} ({res['target']['model'].get('product')})",
                    f"load cases: {', '.join(x['label'] + '=' + x['entry_id'] for x in lcs)}",
                    f"reference compliance: {mode}"]
    w = _writer(spec)
    od_dir = os.path.join(out, "opt")
    w.fresh_dir(od_dir, out)
    summ = _wrap(od.write, mesh, lcs, sup, oc, od_dir, w)
    summ["reference_compliance"] = mode
    summ["analysis_id"] = L["analysis_id"]
    summ["deck_cases"] = lcli._deck_brief(res)
    U.write_json(w.fresh_file(os.path.join(od_dir, "optdeck.json"), out), summ)
    echo(f"[lib_optdeck] opt/{summ['deck']} subcase {summ['n_subcases']}, 설계 요소 {summ['n_design_elems']} / "
         f"비설계 {summ['n_nondesign_elems']}, 목적 {summ['objective']}")
    return {"files": summ["files"]}


# ---------------------------------------------------------------- v0.25.3 하중 × 설계안 비교(esl_library_analysis_v2.md §7.2)
XC_JSON = "xcompare.json"
XC_NPZ = "xcompare.npz"


def xcompare_stub(status: str, code: str | None, text: str | None) -> dict:
    """건너뜀·실패 xcompare.json(코어 ``xcompare.empty_doc`` — §7.1 키를 모두 가진 빈 문서 + status·reason)."""
    return _wrap(_attr("esl.library.xcompare", "empty_doc"), status, code, text)


def xcompare_reason_text(code: str) -> str | None:
    """사유 코드 → 코어 문구 자원(resources/lib_summary_messages.json ``REASON_<code>``) — 없으면 None."""
    try:
        return _attr("esl.library.xcompare", "_messages")().get(f"REASON_{code}")
    except Exception:  # noqa: BLE001 - 자원이 없어도 사유 코드는 남긴다
        return None


def write_xcompare_stub(out: str, status: str, code: str, text: str | None = None) -> None:
    """작업 폴더(<esl_root>/_analysis/<id>/)에 건너뜀·실패 문서를 원자적으로 쓴다(이전 시도의 xcompare.json 은 덮어씀).
    text 가 없으면 코어 문구 자원의 ``REASON_<code>``. 코어를 못 불러오면(CoreUnavailable) 같은 키의 최소 문서."""
    import datetime
    import json
    import os

    from esl_platform.core.atomic import write_text_atomic

    text = text or xcompare_reason_text(code) or code
    try:
        doc = xcompare_stub(status, code, text)
    except Exception:  # noqa: BLE001 - 코어 모듈이 없어도 사유는 남긴다
        doc = {"schema": "esl/xcompare/1", "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "status": status, "reason": {"code": code, "text": text}, "source": "full", "base_design": None,
               "inputs": {}, "designs": [], "loads": [], "cells": [], "rows": [], "cols": [], "own": [],
               "pairs_load": [], "pairs_design": [], "summary": {"sentences": [], "limit": None}, "thresholds": {},
               "cut": {"loads": [], "designs": []}, "stats": {}, "warnings": []}
    os.makedirs(out, exist_ok=True)
    clear_xcompare_sources(out)          # 건너뜀·실패 전체 문서 = 이전 시도의 출처 문서·색인이 남아 어긋나지 않게 치운다
    write_text_atomic(os.path.join(out, XC_JSON), json.dumps(doc, ensure_ascii=False, indent=1) + "\n")


def clear_xcompare_sources(out: str) -> None:
    """v0.25.4: 이전 시도가 남긴 ``xcompare_<키>.json/.npz`` · ``xcompare_sources.json`` 을 지운다(전 노드 xcompare.json·npz 는 그대로).
    대상 = ``out``(그 분석 폴더) **바로 안**의 이름 꼴이 맞는 파일(링크면 링크 자신)뿐 — 하위·위 폴더·폴더 항목·링크 너머는 건드리지 않는다."""
    import os
    import re

    pat = re.compile(r"xcompare_[a-z][a-z0-9_]*\.(json|npz)")
    try:
        names = os.listdir(out)
    except OSError:
        return
    for n in names:
        p = os.path.join(out, n)
        if pat.fullmatch(n) and (os.path.islink(p) or os.path.isfile(p)):
            try:
                os.remove(p)
            except OSError:
                pass


def xcompare_full_source() -> str:
    """전 노드 출처 키(코어 ``esl.library.xcompare.FULL_SOURCE`` — 파일 이름 xcompare.json 그대로인 출처)."""
    return str(_attr("esl.library.xcompare", "FULL_SOURCE"))


def xcompare_env_jig_keys() -> tuple[str, ...]:
    """작업 params ``xcompare_env.jig`` 에 넣는 스터디 rank.jig 키(코어 ``esl.library.cli.XC_ENV_JIG_KEYS`` — 복제 금지 §9.1)."""
    return tuple(_attr("esl.library.cli", "XC_ENV_JIG_KEYS"))


def xcompare_headline(sentences) -> dict | None:
    """대표 문장 고르기(코어 ``esl.library.narrate.headline`` — 우선 표 HEADLINE_IDS·HEADLINE_SKIP 한 곳, D-0.25.4-23)."""
    return _wrap(_attr("esl.library.narrate", "headline"), sentences)


def xcompare_source_keys() -> list[str]:
    """코어 출처 표(``esl.library.xcompare.SOURCES``)에서 쓸 수 있는 키(state ≠ later). 코어를 못 읽으면 전 노드(full)만."""
    try:
        src = _attr("esl.library.xcompare", "SOURCES")
        return [k for k, v in src.items() if (v or {}).get("state") != "later"]
    except Exception:  # noqa: BLE001
        return [xcompare_full_source()]


def xcompare_defaults() -> dict:
    """라이브러리 설정 ``xcompare`` 블록 기본값(코어 ``esl.library.settings.XCOMPARE_DEFAULTS`` — 3곳 같은 이름·값의 원본).
    설정·저장 thresholds 에 키가 없을 때의 대체값을 여기서만 읽는다(백엔드·워커에 리터럴 금지)."""
    import copy

    out = copy.deepcopy(dict(_attr("esl.library.settings", "XCOMPARE_DEFAULTS")))
    # v0.25.4 §9.1: 하중 출처 키(sources·default_source·jig.max_factorizations) = 코어 XCOMPARE_SRC_DEFAULTS(판정 임계와 분리된 상수)
    out.update(copy.deepcopy(dict(_attr("esl.library.settings", "XCOMPARE_SRC_DEFAULTS"))))
    return out


def xcompare_fields(doc: dict, arrays: dict, cells, max_cells: int | None = None) -> dict:
    """GET …/xcompare/fields 본문(코어 ``xcompare.fields``). 없는 칸 = CoreError XC_NOT_AVAILABLE, 상한 초과 = INPUT_INVALID."""
    return _wrap(_attr("esl.library.xcompare", "fields"), doc, arrays, cells, max_cells)


def _xcompare_progress(spec: dict):
    """진행 파일 "<pct>|<문구>"(executor._core_progress 가 읽어 작업 progress_label 로). 문구 = "설계안 j/D" 또는 v0.25.4
    "출처 i/n · 설계안 j/D"(§8.1) — 출처가 있으면 % = (i − 1 + j/D) / n, 없으면 j/D."""
    import re

    path = spec.get("progress_path")
    last = [None, 0]

    def put(text: str) -> None:
        if not path:
            return
        ms = re.search(r"출처\s*(\d+)\s*/\s*(\d+)", str(text))
        md = re.search(r"설계안\s*(\d+)\s*/\s*(\d+)", str(text)) or (None if ms else re.search(r"(\d+)\s*/\s*(\d+)", str(text)))
        frac = None
        if ms and int(ms.group(2)) > 0:
            part = (int(md.group(1)) / int(md.group(2))) if md and int(md.group(2)) > 0 else 0.0
            frac = (int(ms.group(1)) - 1 + part) / int(ms.group(2))
        elif md and int(md.group(2)) > 0:
            frac = int(md.group(1)) / int(md.group(2))
        if frac is not None:
            last[1] = int(max(0, min(99, 100 * frac)))
        txt = f"{last[1]}|{text}"
        if txt == last[0]:
            return
        last[0] = txt
        from esl_platform.core.atomic import write_text_atomic

        write_text_atomic(path, txt, "utf-8")
    return put


def _xcompare_source_files(out: str) -> list[str]:
    """출처별 문서·색인(``xcompare_<키>.json/.npz`` · ``xcompare_sources.json``) 이름 — 정렬."""
    import os
    import re

    pat = re.compile(r"^xcompare_[a-z][a-z0-9_]*\.(json|npz)$")
    try:
        return sorted(n for n in os.listdir(out) if pat.match(n))
    except OSError:
        return []


def xcompare_saved_this_run(out: str, started: float) -> dict | None:
    """이번 실행이 쓴 ok 전 노드 xcompare.json(수정 시각 ≥ 시작) 이면 그 문서, 아니면 None."""
    import json
    import os

    p = os.path.join(out, XC_JSON)
    try:
        if os.path.getmtime(p) < started - 1.0:
            return None
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("status") == "ok" else None


def _lib_xcompare(spec: dict, echo) -> dict:
    """하중 × 설계안 비교(lib_xcompare) = 코어 진입점 ``esl.library.cli.xcompare_stage`` 한 곳(끔 = skipped, 코어 예외 = failed
    문서 — 분석은 성공). env = 코어 기본(``cli.xcompare_env()``) 위에 작업 params ``xcompare_env``(API 가 강성 스터디와 같은 읽기
    경로로 고정, §8.1) + 실행 때만 쓰는 raw_of·progress·units_label. 그 밖의 예외(항목·분석 읽기 등)도 분석을 실패시키지 않고
    xcompare.json status failed + 사유를 남긴다(취소·종료 신호 = BaseException 은 전파)."""
    import os

    L = spec["lib"]
    out = spec["out"]
    started = time.time()
    try:
        cfg = _lib_cfg(L["cfg"])
        cli = _mod("esl.library.cli")
        res, _arrays = _read_analysis(out)
        tgt = L.get("target")
        items = {it["id"]: it for it in L["entries"]}
        if tgt:
            items.setdefault(tgt["id"], tgt)
        target = _load_entry(tgt["dir"], tgt.get("overlay"), raw=False) if tgt else None
        entries = [_load_entry(it["dir"], it.get("overlay"), raw=False) for it in L["entries"]]

        def raw_of(entry_id: str):
            it = items[entry_id]
            return _load_entry(it["dir"], it.get("overlay"), raw=True).raw

        o = L.get("options") or {}
        env = {**_wrap(cli.xcompare_env), **(L.get("xcompare_env") or {})}
        env["raw_of"] = raw_of
        if env.get("units_label") is None:
            first = target or (entries[0] if entries else None)
            env["units_label"] = ((first.meta.get("model") or {}).get("units_label") or None) if first else None
        env["progress"] = _xcompare_progress(spec)
        echo(f"[lib_xcompare] 하중 항목 {len(entries)}개, 대상 {tgt['id'] if tgt else '없음'}, 기준 설계안 "
             f"{o.get('base_design') or '자동'}")
        w = _writer(spec)
        w.makedirs(out)
        asked = o.get("xcompare")
        doc = _wrap(cli.xcompare_stage, out, w, entries, target, res, cfg, env, o.get("base_design") or None,
                    enabled=None if asked is None else bool(asked), echo=echo)
        files = [XC_JSON] + ([XC_NPZ] if doc.get("status") == "ok" and os.path.isfile(os.path.join(out, XC_NPZ)) else [])
        files += _xcompare_source_files(out)
        for x in doc.get("warnings") or []:
            echo(f"  경고: {x.get('text') if isinstance(x, dict) else x}")
        return {"files": files, "status": doc.get("status")}
    except Exception as exc:                           # noqa: BLE001 - 비교 실패 = 경고(분석은 성공). 취소·종료(BaseException)는 전파
        code = getattr(exc, "code", None) or "XC_FAILED"
        text = (getattr(exc, "message", None) or str(exc) or type(exc).__name__)[:500]
        echo(f"[lib_xcompare] 실패 — {code}: {text}")
        kept = xcompare_saved_this_run(out, started)
        if kept is not None:             # v0.25.4 §5: 전 노드 문서가 이미 저장됐다면(그 뒤 지그 출처 쪽 예외) 그대로 둔다 — 분석·전 노드 비교는 실패 아님
            echo("[lib_xcompare] 전 노드 비교는 먼저 저장됨 — 그대로 두고 출처 단계 실패만 기록")
            return {"files": [XC_JSON] + ([XC_NPZ] if os.path.isfile(os.path.join(out, XC_NPZ)) else [])
                    + _xcompare_source_files(out), "status": kept.get("status"), "source_failed": f"{code}: {text}"}
        write_xcompare_stub(out, "failed", str(code), text)
        return {"files": [XC_JSON], "status": "failed"}


def _xcompare_sources_for_report(out: str) -> dict | None:
    """보고서 ``xc_sources``(§8.4) = 코어 ``esl.library.cli.sources_view(out)`` 그대로 — {"index": 색인, "docs": {키: {"doc", "arrays"}}}.
    색인 없음(옛·전 노드만 분석) = None(write 에 인수 자체를 안 넘김 = v0.25.3 호출). 출처 파일을 못 읽으면 보고서는 v0.25.3 구성으로."""
    try:
        view = _attr("esl.library.cli", "sources_view")
    except CoreUnavailable:
        return None
    try:
        return _wrap(view, out)
    except Exception:  # noqa: BLE001 - 출처 문서를 못 읽어도 보고서는 만든다(전 노드 구성)
        return None


def _lib_report(spec: dict, echo) -> dict:
    import os

    ra = _mod("esl.library.report_analysis")
    U = _mod("esl.library._util")
    L = spec["lib"]
    out = spec["out"]
    res, arrays = _read_analysis(out)
    op = os.path.join(out, "opt", "optdeck.json")
    opt = U.read_json(op) if os.path.isfile(op) else None
    w = _writer(spec)
    html = w.fresh_file(os.path.join(out, "report.html"), out)
    info = {"analysis_id": L["analysis_id"], "filters": res.get("filters") or {}}
    if L.get("title"):
        info["title"] = L["title"]
    # v0.25.3 §7.5: xcompare.json 이 있으면 새 구성(ok) 또는 옛 구성 + 사유 1줄(skipped·failed), 없으면 v0.25.2 그대로(xc=None)
    xl = _wrap(_attr("esl.library.xcompare", "load"), out)
    # v0.25.4 §8.4: 색인이 있으면 출처별 문서도 읽어 xc_sources 로(없으면 인수 자체를 안 넘김 = v0.25.3 호출 그대로)
    extra = {}
    xs = _xcompare_sources_for_report(out)
    if xs is not None:
        extra["xc_sources"] = xs
    _wrap(ra.write, res, html, arrays, opt, info, xc=None if xl is None else {"doc": xl[0], "arrays": xl[1]}, **extra)
    echo(f"[lib_report] report.html ({os.path.getsize(html) / 1024:.0f} KB)"
         + ("" if xl is None else f", 비교 {xl[0].get('status')}"))
    return {"files": ["report.html"]}


def _lib_compare(spec: dict, echo) -> dict:
    """설계 버전 비교(§12.2): spec["lib"] = {cfg, lib_root, comparison_id, model, base_version, new_version,
    base:[{id, dir, overlay}], new:[...], options, filters, title}. 산출 <esl_root>/_compare/<id>/compare.json·report.html."""
    import os

    cmp = _mod("esl.library.compare")
    L = spec["lib"]
    cfg = _lib_cfg(L["cfg"])
    out = spec["out"]
    base = [_load_entry(it["dir"], it.get("overlay"), raw=False) for it in L.get("base") or []]
    new = [_load_entry(it["dir"], it.get("overlay"), raw=False) for it in L.get("new") or []]
    crit = dict(cfg.get("convergence") or {})
    o = L.get("options") or {}
    if o.get("cos_min") is not None:
        crit["cos_min"] = o["cos_min"]
    an_cfg = cfg.get("analysis") or {}
    copts = {"n_representative": o.get("n_representative") or an_cfg.get("n_representative"),
             "seed": an_cfg.get("seed"), "n_init": an_cfg.get("n_init")}
    echo(f"[lib_compare] {L.get('model')} {L.get('base_version')}({len(base)}) → {L.get('new_version')}({len(new)}), "
         f"기준 {crit}")
    res = _wrap(cmp.compare, base, new, crit, copts)
    res.update(comparison_id=L["comparison_id"], model=L.get("model"), base_version=L.get("base_version"),
               new_version=L.get("new_version"), filters=L.get("filters") or {}, library_root=L["lib_root"])
    w = _writer(spec)
    w.makedirs(out)
    info = {"title": L["title"]} if L.get("title") else None
    files = _wrap(cmp.save, res, out, w, info)
    cv = res["convergence"]
    echo(f"[lib_compare] 짝 {res['n_paired']}개, cos 최소 {res['aggregate']['cos_min']:.4f}, 대표 동일 "
         f"{res['representatives']['rep_same']} → {cv['label']} ({os.path.basename(out)}: {', '.join(files)})")
    for x in res.get("warnings") or []:
        echo(f"  경고: {x}")
    return {"files": files}


# ====================================================================== v0.7.0 비드 최적화 OPT_RUN(계약 esl_opt_run.md §4·§6·§9)
# 코어 esl.opt(대상·하중·선정·덱·.out 해석·후처리·보고서) 조립. 산출물은 spec["out"](= <esl_root>/_opt/<id>/) 아래만 —
# Writer 입력 목록(라이브러리·템플릿·S1 Case 입력 rad 폴더)에는 쓰지 않는다. 단계 요약 JSON(target/prep.json,
# load/load.json, deck/optdeck.json)의 warnings 를 executor 가 작업 경고로 올린다.
OPT_STAGES = ("opt_prep", "opt_load", "opt_deck", "opt_post")


def opt_osout():
    """esl.opt.osout(OptiStruct .out 해석·판정) — 워커 OS_SOLVE 가 코어와 같은 판정 기준을 쓰도록."""
    return _mod("esl.opt.osout")


def _opt_inputs(L: dict) -> list[tuple[str, str]]:
    import os

    ins = [("라이브러리", L["lib_root"]), ("템플릿", L["templates_root"])]
    base = L.get("base") or {}
    if base.get("rad_path"):
        ins.append(("Case 입력", os.path.dirname(base["rad_path"])))
    return ins


def _opt_writer(out: str, L: dict):
    U = _mod("esl.library._util")
    return _wrap(U.Writer, out, inputs=_opt_inputs(L))


def opt_fresh_dir(out: str, sub: str, L: dict) -> str | None:
    """<out>/<sub> 를 비운다(이전 내용 → <out>/_backup/<UTC>/<sub>, 삭제 없음). 옮긴 경로(없으면 None)."""
    import os

    w = _opt_writer(out, L)
    d = os.path.join(out, sub)
    moved = None
    if os.path.isdir(d) and os.listdir(d):
        moved = _wrap(w.backup, d, out)
    _wrap(w.makedirs, d)
    return moved


def run_opt_stage(spec: dict, echo: Callable[[str], None]) -> dict:
    """OPT_RUN 코어 단계 1개(자식 프로세스). spec["lib"] = esl_worker.opt_jobs.prepare 의 dict."""
    fn = {"opt_prep": _opt_prep, "opt_load": _opt_load, "opt_deck": _opt_deck, "opt_post": _opt_post}.get(spec["stage"])
    if fn is None:
        raise CoreError("INPUT_INVALID", f"알 수 없는 최적화 단계: {spec['stage']}")
    return _wrap(fn, spec, echo)


def _progress(spec: dict):
    import os

    path = spec.get("progress_path")
    last = [-1]

    def put(pct: float) -> None:
        p = int(max(0.0, min(100.0, float(pct))))
        if not path or p <= last[0]:
            return
        last[0] = p
        from esl_platform.core.atomic import write_text_atomic

        write_text_atomic(path, str(p), "ascii")
    return put


def _scene_label(meta: dict) -> str | None:
    s = meta.get("scene") or {}
    parts = [s.get("seq") if s.get("seq") is not None else s.get("scene"), s.get("drop_type"), s.get("orient"),
             s.get("round")]
    txt = " ".join(str(p) for p in parts if p not in (None, ""))
    return txt or None


def _opt_cfg(L: dict) -> dict:
    return _attr("esl.opt", "settings")(L.get("cfg") or {})


# ---------------------------------------------------------------- v0.24.4 P3: 하중 출처 선택(계약 esl_jig_case.md §9)
# 작업 params `load_source`(출처 키 — 없으면 아래 함수가 전부 None/원래 경로 = v0.24.3 동작·산출물 바이트 동일). 출처 이름으로
# 분기하지 않고 코어 검증 출처 계획 표(``esl.val_src.VAL_PLAN``)의 열만 읽는다: ``legacy``(= 항목 자신의 f — 항목 raw 그대로),
# ``support == "jig"``(= 지그 계열 — 04_esl <file>.npz 의 bc 배열이 지지). 하중 찾기 = 코어 ``esl.library.source_load.find``
# (A3 — ``find(key, meta, raw) -> (dir | None, doc | None, f | None, bc | None, why)``).
def opt_source_row(L: dict) -> dict | None:
    """작업이 고른 출처의 계획 행(없음 = None). 모르는 키 = INPUT_INVALID."""
    key = L.get("load_source")
    if not key:
        return None
    for r in val_src_plan()["rows"]:
        if r["key"] == key:
            return r
    raise CoreError("INPUT_INVALID", f"모르는 하중 출처입니다: {key}")


def jig_method_of_source(key: str) -> str | None:
    """출처 키 → 지그 방식 이름(방식 표 ``esl.mech.jig_bc.METHODS`` 열 src 가 key 인 행, 없음 = None) — 스터디가 그 방식을 계산하게."""
    for name, row in _mod("esl.mech.jig_bc").METHODS.items():
        if row["src"] == key:
            return str(name)
    return None


def jig_support_rows(bc: dict, x0, smax: int, node_id, src: str | None = None) -> list[dict]:
    """v0.24.9 BM(계약 esl_bead_pos_u.md §10.2·INT-1): 지그 3D 지지 표식 행 = 코어 ``esl.mech.jig_bc.support_rows`` 그대로(Case 3D 와
    스터디 사이드카가 같은 함수). 일반형 [{node_id, dof, kind, dirs, val}], 방향·값 배열 없는 옛 npz = [{node_id, dof}]."""
    return _wrap(_attr("esl.mech.jig_bc", "support_rows"), bc, x0, smax, node_id, src)


def jig_method_names() -> tuple[str, ...]:
    """지그 방식 이름(방식 표 순서)."""
    return tuple(str(n) for n in _mod("esl.mech.jig_bc").METHODS)


def jig_support_reason(doc: dict | None) -> str | None:
    """지그 ESL 진단 json(doc: method·tie_dofs)이 비드 최적화에 전달 가능한가 — 가능 = None, 아니면 사유 문구.
    규칙 원본은 코어 ``esl.opt.target.jig_support_reason`` 한 곳(열 값만 읽음) — 이 함수는 위임만 한다."""
    return _attr("esl.opt.target", "jig_support_reason")(doc)


def opt_jig_supports(doc: dict | None, bc: dict | None) -> list[tuple[int, str]]:
    """지그 ESL(doc, bc 배열) → 대상 지지 [(노드 ID, "123")](tie 노드, 정렬). 전달 불가 = LOAD_SOURCE_UNSUPPORTED.
    규칙 원본은 코어 ``esl.opt.target.jig_supports`` 한 곳 — 코어 EslError 는 CoreError 로 바꿔 돌려준다."""
    return _wrap(_attr("esl.opt.target", "jig_supports"), doc, bc)


def _opt_source_find(L: dict, row: dict, e):
    """항목 e(raw 읽음) 의 출처 하중 → (f (N,3) 원본 노드 순서, 04_esl 폴더, doc, bc). 하중 없음 = LOAD_SOURCE_UNAVAILABLE."""
    sl = _mod("esl.library.source_load")
    d, doc, f, bc, why = sl.find(row["key"], e.meta, e.raw)
    if f is None:
        raise CoreError("LOAD_SOURCE_UNAVAILABLE", f"{e.meta.get('entry_id')}: {row['key']} 하중을 찾을 수 없음 — {why}")
    return f, d, doc, bc


def _opt_source_supports(L: dict, row: dict, t, echo) -> list[tuple[int, str]]:
    """S1 지그 계열 출처: 모든 항목이 같은 지지(노드 집합)여야 한다 — 덱은 지지 하나. 반환 = 대상 지지."""
    en = _mod("esl.library.entry")
    tg = _mod("esl.opt.target")
    sets: dict[str, list] = {}
    for it in L["entries"]:
        e = en.load(it["dir"], raw=True)
        _f, _d, doc, bc = _opt_source_find(L, row, e)
        sets[it["id"]] = opt_jig_supports(doc, bc)
        del e
    sup = _wrap(tg.source_supports, t, sets)        # 항목 간 같은 지지·대상 메시 노드·강체 6모드 — 코어 한 곳
    echo(f"[opt_prep] 하중 출처 {row['key']}: 지그 지지 {len(sup)}개 노드(병진 123) — 3-2-1 대신 사용")
    return sup


def _opt_source_summary(e, f) -> dict:
    """S2 셀 매핑용: 출처 하중 f 로 셀 요약을 다시 만든다(등록 때와 같은 함수·인수, 항목의 격자·프레임)."""
    nz = _mod("esl.library.normalize")
    en = _mod("esl.library.entry")
    g = e.meta["grid"]
    top_n = int(len(e.summary["top_node_id"])) if "top_node_id" in e.summary else 50
    gs = nz.grid_summary(e.raw["x0"], f, int(g["nx"]), int(g["ny"]), e.meta["frame"], top_n=top_n,
                         node_id=e.raw["node_id"])
    return {**e.summary, **{k: gs[k] for k in en.SUMMARY_KEYS}, "nx": g["nx"], "ny": g["ny"], "frame": e.meta["frame"]}



def _opt_prep(spec: dict, echo) -> dict:
    """OR-1: 대상(S1 parse_rad 제자리 / S2 template.npz) → 동일성·크기 → 3-2-1 → 금지 영역·비설계 → target/."""
    import os

    U = _mod("esl.library._util")
    en = _mod("esl.library.entry")
    tg = _mod("esl.opt.target")
    ident = _mod("esl.opt.identity")
    ko = _mod("esl.opt.keepout")
    post = _mod("esl.opt.post")
    L = spec["lib"]
    out = spec["out"]
    cfg = _opt_cfg(L)
    prog = _progress(spec)
    prog(0)
    tdir = os.path.join(out, "target")
    warns: list[str] = []
    prev_sha = None
    pj = os.path.join(tdir, "target.json")
    if os.path.isfile(pj):
        try:
            prev_sha = ((U.read_json(pj).get("source") or {}).get("rad") or {}).get("sha256")
        except (OSError, ValueError):
            prev_sha = None
    w = _opt_writer(out, L)
    w.fresh_dir(tdir, out)
    ents = L["entries"]
    size_info = None
    if L["scenario"] == "S1":
        base = L["base"]
        core = L.get("core") or {}
        cc = core.get("case") or {}
        parse_kw = {"match": cc.get("part_title_match") or "exact_ci",
                    "max_include_depth": int(cc.get("rad_include_max_depth") or 8),
                    "include_path_map": cc.get("include_path_map") or None}
        tol = float(((core.get("coord_check") or {}).get("max_rel"))
                    or _attr("esl.config", "COORD_CHECK_DEFAULTS")["max_rel"])
        bdir = next((e["dir"] for e in ents if e["id"] == base["entry_id"]), None)
        if bdir is None:
            raise CoreError("INPUT_INVALID", "기준 ESL 이 선택 목록에 없음")
        be = en.load(bdir, raw=True)
        echo(f"[opt_prep] S1 기준 Case 입력 rad 제자리 읽기: {base['rad_path']} (파트 {base['part_title']})")
        t = tg.case_target(base["rad_path"], base["part_title"], be.meta, be.raw, coord_tol_rel=tol, parse_kw=parse_kw)
        prog(60)
        for e in ents:
            if e["id"] == base["entry_id"]:
                continue
            o = en.load(e["dir"], raw=True)
            rows = ident.check_entries(t.mesh, [(e["id"], o.raw)], tol)
            ident.assert_same(rows)
            t.source["identity"] = list(t.source.get("identity") or []) + rows
            del o
        sha = (t.source.get("rad") or {}).get("sha256")
        if prev_sha and sha and prev_sha != sha:
            warns.append(f"INPUT_CHANGED: 기준 Case 입력 rad 가 이전 실행 이후 바뀜(sha256 {prev_sha[:12]}… → {sha[:12]}…) "
                         "— 모델 동일성을 다시 확인하고 진행")
        echo(f"[opt_prep] 대상 노드 {t.n_nodes} · 요소 {t.n_elems}, 같은 모델 {len(t.source.get('identity') or [])}개 "
             "확인" + (f", 법선 반대 요소 {t.normals.get('normals_opposite')}개(원 연결 유지)"
                     if t.normals.get("normals_opposite") else ""))
    else:
        sz = _mod("esl.opt.size")
        tp = L["template"]
        arrs = U.load_npz(os.path.join(tp["dir"], "template.npz"))
        tmeta = U.read_json(os.path.join(tp["dir"], "template.json"))
        prog(30)
        rows = []
        for e in ents:
            m = U.read_json(os.path.join(e["dir"], "entry.json"))
            fr = m.get("frame") or {}
            g = m.get("grid") or e.get("grid") or {}
            rows.append({"entry_id": e["id"], "inch": e.get("inch"), "L_xi": float(fr.get("L_xi") or e.get("L_xi")),
                         "L_eta": float(fr.get("L_eta") or e.get("L_eta")),
                         "grid": (int(g["nx"]), int(g["ny"])) if g.get("nx") and g.get("ny") else None})
        size_info = sz.assert_ok(rows, cfg["size"], {"inch": tp.get("inch"), "L_xi": tp["L_xi"], "L_eta": tp["L_eta"]})
        warns += list(size_info["warnings"])
        sup = [(int(s["node_id"]), str(s["dof"])) for s in ((L.get("options") or {}).get("supports") or [])] or None
        t = tg.template_target(arrs, tmeta, sup, {"template_id": tp["id"], "file_name": tp.get("file_name"),
                                                  "format": tp.get("format"), "sha256": tp.get("sha256")})
        prog(60)
        echo(f"[opt_prep] S2 템플릿 {tp['id']}: 노드 {t.n_nodes} · 요소 {t.n_elems}, 크기 검사 통과(ESL {len(rows)}개)"
             + (f", 법선 정렬 {t.normals.get('normals_flipped')}개" if t.normals.get("normals_flipped") else ""))
    srow = opt_source_row(L)
    if srow is not None:                                    # v0.24.4 P3: 하중 출처 — 지그 계열이면 지지를 그 지그로 바꿈
        t.source["load_source"] = {"key": srow["key"]}
        if srow["support"] == "jig":
            if L["scenario"] != "S1":
                raise CoreError("LOAD_SOURCE_UNSUPPORTED", f"{srow['key']}: 지그 하중은 기존 형상 최적화(S1)에서만 씁니다 — "
                                "템플릿(셀 매핑)은 후속")
            t.supports = _opt_source_supports(L, srow, t, echo)
            t.source["load_source"]["support"] = "jig"
    des_cfg = L.get("design") or {}
    k = ko.compute(t.mesh, t.frame, des_cfg.get("keepout"), cfg["keepout"])
    warns += list(k["warnings"])
    des, dinfo = tg.design_mask(t, des_cfg.get("nondesign_pids") or [], k["mask"])
    prog(90)
    warns = list(t.warnings) + warns
    t.warnings = warns
    meta = tg.save(t, tdir, w, extra={"design": des, "keepout_reason": k["reason"]})
    post.write_keepout_png(os.path.join(tdir, "keepout.png"), t, {"rects": k["rects"]}, des, cfg["post"]["png_px"], w)
    c = k["counts"]
    summ = {"scenario": t.scenario, "n_nodes": t.n_nodes, "n_elems": t.n_elems, "keepout": c, "design": dinfo,
            "normals": t.normals, "supports": meta["supports"], "topo_sha256": t.topo_sha256,
            "size": None if size_info is None else U.jsonable(size_info)}
    if srow is not None:
        summ["load_source"] = U.jsonable(t.source["load_source"])
    U.write_json(w.fresh_file(os.path.join(tdir, "prep.json"), out),
                 {"summary": U.jsonable(summ), "rects": U.jsonable(k["rects"]), "auto": k["auto"], "warnings": warns})
    echo(f"[opt_prep] 금지 영역 요소: 구멍 {c['n_elems_auto_hole']} · 가장자리 {c['n_elems_auto_edge']} · 사각형 "
         f"{c['n_elems_rects']} (구멍 루프 {c['n_holes']}개), 비설계 PID 요소 {dinfo['n_nondesign_pid']}, 설계 요소 "
         f"{dinfo['n_design_elems']}/{dinfo['n_elems']}")
    for x in warns:
        echo(f"  경고: {x}")
    prog(100)
    return {"files": ["target/target.npz", "target/target.json", "target/keepout.png", "target/prep.json"]}


def _opt_load(spec: dict, echo) -> dict:
    """OR-2: 후보 ESL 하중(S1 직접 / S2 셀 매핑) → 초기 컴플라이언스(분해 1회) → 전략 A/B/C → load/."""
    import os

    import numpy as np

    U = _mod("esl.library._util")
    en = _mod("esl.library.entry")
    tg = _mod("esl.opt.target")
    sl = _mod("esl.opt.select")
    eo = _mod("esl.opt")
    L = spec["lib"]
    out = spec["out"]
    cfg = _opt_cfg(L)
    prog = _progress(spec)
    prog(0)
    t, _extra = tg.load(os.path.join(out, "target"))
    w = _opt_writer(out, L)
    ldir = os.path.join(out, "load")
    w.fresh_dir(ldir, out)
    dirs = {e["id"]: e["dir"] for e in L["entries"]}
    cands = []
    for e in L["entries"]:
        m = U.read_json(os.path.join(e["dir"], "entry.json"))
        cands.append({"entry_id": e["id"], "mode": e.get("mode"), "scene": _scene_label(m)})

    srow = opt_source_row(L)
    own = srow is None or bool(srow["legacy"])             # 출처 없음·legacy 출처 = 항목 자신의 f(지금 경로 그대로)
    src_dirs: dict[str, str] = {}

    def load_fn(eid: str):
        if own:
            if t.scenario == "S1":
                e = en.load(dirs[eid], raw=True)
                f, _info = tg.entry_load(t, e.raw)
            else:
                e = en.load(dirs[eid], raw=False)
                f, _info = tg.entry_load(t, None, e.summary_for_mapping())
            return f
        e = en.load(dirs[eid], raw=True)                    # v0.24.4 P3: 출처 하중(Case 04_esl <file>.npz) 으로 바꿔 넣음
        fs, sdir, _doc, _bc = _opt_source_find(L, srow, e)
        src_dirs[eid] = sdir
        if t.scenario == "S1":
            f, _info = tg.entry_load(t, {"node_id": e.raw["node_id"], "f": fs})
        else:
            if srow["support"] == "jig":
                raise CoreError("LOAD_SOURCE_UNSUPPORTED", f"{srow['key']}: 지그 하중은 템플릿(셀 매핑) 최적화에서 쓸 수 없음")
            f, _info = tg.entry_load(t, None, _opt_source_summary(e, fs))
        return f

    def progress(k: int, K: int) -> None:
        prog(20 + 80 * k / max(1, K))
        if k:
            echo(f"[opt_load] 후보 {k}/{K}")

    o = L.get("options") or {}
    ms = eo.load_method_sources()
    strategy = o.get("load_strategy") or cfg["loads"]["default_strategy"]
    norm = o.get("objective_norm") or cfg["loads"]["default_objective_norm"]
    if srow is not None:
        echo(f"[opt_load] 하중 출처 {srow['key']}" + (" (항목 자신의 하중)" if own else " — Case 04_esl 출처 하중으로 교체"))
    echo(f"[opt_load] 후보 ESL {len(cands)}개, 전략 {strategy}"
         + (f" k={o.get('k')}" if strategy == "C" else "") + f", 목표 기준 {norm}, 대상 쉘 모델 조립·분해 1회")
    u_store = os.path.join(ldir, "u_cand.npy") if strategy in ("A", "C") else None
    sel, forces, comp = sl.run(t, cands, load_fn, strategy=strategy, objective_norm=norm, k=o.get("k"), cfg=cfg,
                               u_store=w.guard(u_store) if u_store else None, sources_ref=eo.sources_ref(ms),
                               progress=progress)
    U.write_json(w.fresh_file(os.path.join(ldir, "selection.json"), out), sel)
    if u_store and os.path.isfile(u_store):
        # 후보 변위 memmap(22만 노드 × 200 ≈ 0.5 GB)은 이 단계의 작업 파일 — 결과 목록·묶음에 넣지 않도록 정리
        import gc

        gc.collect()
        try:
            os.remove(w.guard(u_store))
        except OSError as exc:
            echo(f"[opt_load] 작업 파일 u_cand.npy 를 지우지 못함(무시): {exc}")
    labs = sorted((r for r in sel["rows"] if r.get("label")), key=lambda r: r["label"])
    arrs = {"node_id": np.asarray(t.mesh["node_id"], dtype=np.int64),
            "labels": np.array([r["label"] for r in labs]), "entry_ids": np.array([r["entry_id"] for r in labs])}
    for r in labs:
        arrs[f"f_{r['label']}"] = np.asarray(forces[r["entry_id"]], dtype=np.float64)
    np.savez_compressed(w.fresh_file(os.path.join(ldir, "loads.npz"), out), **arrs)
    for r in sel["rows"]:
        echo(f"[opt_load] {r['entry_id']} 모드 {r.get('mode')} C0 {r['C0']:.4g} umax {r['umax']:.4g} → {r['status']}"
             + (f" {r['label']}" if r.get("label") else "")
             + (f" (→ {r['merged_into']}, MAC {r['mac_to_target']}, 부호 {r['sign']})" if r.get("merged_into") else ""))
    echo(f"[opt_load] 선정: ESL {sel['n_selected_esl']} → 케이스 {sel['n_cases']}, C_ref {sel['C_ref']:.4g}"
         + (f", 제외 모드 {sel['excluded_modes']}" if sel.get("excluded_modes") else ""))
    summ = {"strategy": sel["strategy"], "objective_norm": sel["objective_norm"], "n_selected_esl": sel["n_selected_esl"],
            "n_cases": sel["n_cases"], "C_ref": sel["C_ref"], "solver": comp["stats"]}
    if srow is not None:
        summ["load_source"] = {"key": srow["key"], "entries": dict(sorted(src_dirs.items()))}
    U.write_json(w.fresh_file(os.path.join(ldir, "load.json"), out),
                 {"summary": U.jsonable(summ), "C": np.asarray(comp["C"]).tolist(),
                  "umax": np.asarray(comp["umax"]).tolist(), "entry_ids": comp["entry_ids"],
                  "warnings": list(sel.get("warnings") or [])})
    prog(100)
    return {"files": ["load/selection.json", "load/loads.npz", "load/load.json"]}


def _opt_deck(spec: dict, echo) -> dict:
    """OR-3: optdeck.write(minmax, POS = C_ref | C⁰, 비설계 = PID ∪ 금지 영역, server 카드) → deck/."""
    import os

    U = _mod("esl.library._util")
    tg = _mod("esl.opt.target")
    od = _mod("esl.library.optdeck")
    L = spec["lib"]
    out = spec["out"]
    cfg = _opt_cfg(L)
    prog = _progress(spec)
    prog(0)
    t, extra = tg.load(os.path.join(out, "target"))
    sel = U.read_json(os.path.join(out, "load", "selection.json"))
    la = U.load_npz(os.path.join(out, "load", "loads.npz"))
    forces = {str(e): la[f"f_{lab}"] for lab, e in zip(la["labels"].tolist(), la["entry_ids"].tolist())}
    lcs = tg.deck_load_cases(sel, forces)
    lib_cfg = L.get("library") or {}
    design = tg.deck_design(t, design=extra["design"], bead=(L.get("design") or {}).get("bead")
                            or cfg["bead_defaults"], run_id=L["run_id"], desmax=int(cfg["solve"]["desmax"]),
                            selection=sel, optdeck_cfg=lib_cfg.get("optdeck") or {})
    w = _opt_writer(out, L)
    ddir = os.path.join(out, "deck")
    w.fresh_dir(ddir, out)
    summ = od.write(t.mesh, lcs, t.supports, design, ddir, w)
    summ["opt_run_id"] = L["run_id"]
    summ["load_strategy"] = sel["strategy"]
    summ["objective_norm"] = sel["objective_norm"]
    summ["C_ref"] = sel["C_ref"]
    U.write_json(w.fresh_file(os.path.join(ddir, "optdeck.json"), out), summ)
    for s in summ["subcases"]:
        echo(f"[opt_deck] subcase {s['subcase']} {s['label']} = {s['entry_id']} POS {s['ref']}")
    echo(f"[opt_deck] deck/{summ['deck']} subcase {summ['n_subcases']}, 설계 요소 {summ['n_design_elems']} / 비설계 "
         f"{summ['n_nondesign_elems']}, DESMAX {cfg['solve']['desmax']}")
    prog(100)
    return {"files": [f"deck/{f}" for f in summ["files"]]}


def _opt_post(spec: dict, echo) -> dict:
    """OR-5: post/shape.csv(hw) → 비드 산출물·history.csv → opt.json(OptResult) → report.html."""
    import os

    import numpy as np

    U = _mod("esl.library._util")
    tg = _mod("esl.opt.target")
    po = _mod("esl.opt.post")
    oo = _mod("esl.opt.osout")
    rp = _mod("esl.opt.report_opt")
    eo = _mod("esl.opt")
    L = spec["lib"]
    out = spec["out"]
    cfg = _opt_cfg(L)
    prog = _progress(spec)
    prog(50)
    t, extra = tg.load(os.path.join(out, "target"))
    sel = U.read_json(os.path.join(out, "load", "selection.json"))
    dk = U.read_json(os.path.join(out, "deck", "optdeck.json"))
    prep = U.read_json(os.path.join(out, "target", "prep.json"))
    stem = os.path.splitext(dk["deck"])[0]
    pdir = os.path.join(out, "post")
    w = _opt_writer(out, L)
    shape = po.read_shape_csv(os.path.join(pdir, "shape.csv"), t.mesh["node_id"])
    echo(f"[opt_post] Shape Change 노드 {len(shape)}개")
    design = L.get("design") or {}
    bead = design.get("bead") or cfg["bead_defaults"]
    rects = prep.get("rects") or []
    bs = po.write_outputs(pdir, t, shape, design=extra["design"], keepout_reason=extra["keepout_reason"], rects=rects,
                          bead=bead, post_cfg=cfg["post"], writer=w)
    prog(70)
    with open(os.path.join(out, "solve", stem + ".out"), encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    parsed = oo.parse_out(text, cfg["solve"])
    hist = oo.history(parsed, sel)
    with open(w.fresh_file(os.path.join(pdir, "history.csv"), out), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(oo.history_csv(hist, sel))
    subcases, cwarn = oo.subcase_summary(parsed, sel, float(cfg["loads"]["c0_tol"]))
    sm = L.get("solve_meta") or {}
    warns = list(L.get("warnings") or []) + list(prep.get("warnings") or []) + list(sel.get("warnings") or []) \
        + list(bs.get("warnings") or []) + cwarn
    res = po.assemble_result(selection=sel, parsed=parsed, desmax=int(cfg["solve"]["desmax"]), subcases=subcases,
                             keepout_counts=(prep.get("summary") or {}).get("keepout") or {},
                             n_design_elems=int(np.asarray(extra["design"], dtype=bool).sum()), bead_summary=bs,
                             normals=t.normals, solve_meta=sm, warnings=warns)
    U.write_json(w.fresh_file(os.path.join(out, "opt.json"), out), res)
    prog(85)
    with open(os.path.join(out, "target", "keepout.png"), "rb") as fh:
        kpng = fh.read()
    summ = prep.get("summary") or {}
    ctx = {"run": {"id": L["run_id"], "scenario": L["scenario"], "title": L.get("title"),
                   "created_at": L.get("created_at"), "entry_ids": L.get("entry_ids") or [e["id"] for e in L["entries"]]},
           "selection": sel, "result": res,
           "target": {"n_nodes": t.n_nodes, "n_elems": t.n_elems, "source": t.source,
                      "identity": t.source.get("identity") or [], "size": (summ.get("size") or {}).get("entries"),
                      "normals": t.normals, "warnings": t.warnings},
           "keepout": {"counts": summ.get("keepout") or {}, "rects": rects, "auto": prep.get("auto") or {},
                       "cfg": cfg["keepout"]},
           "design": {"bead": bead, "nondesign_pids": design.get("nondesign_pids") or []},
           "deck": {"desmax": int(cfg["solve"]["desmax"]), "n_design_elems": dk.get("n_design_elems"),
                    "n_nondesign_elems": dk.get("n_nondesign_elems")},
           "history": hist, "bead_grid": rp.bead_grid(t.mesh, t.frame, bs["elem_h"], extra["design"],
                                                      cells=tuple(cfg["post"]["report_map_cells"])),
           "keepout_png": kpng, "sources": eo.load_method_sources()}
    rp.write(w.fresh_file(os.path.join(out, "report.html"), out), ctx)
    echo(f"[opt_post] 비드 최대 높이 {bs['height_max']:.3g} mm, 비드 면적 {bs['area_frac'] * 100:.1f} %, "
         f"{'수렴' if res['converged'] else '미수렴'} 반복 {res['iterations']}/{res['desmax']} → opt.json·report.html")
    for x in res.get("warnings") or []:
        echo(f"  경고: {x}")
    prog(100)
    return {"files": ["opt.json", "report.html"] + [f"post/{f}" for f in bs["files"]] + ["post/history.csv"]}


# ====================================================================== v0.9.0 비드 DOE(계약 esl_bead_doe.md §4·§6·§9)
# 코어 esl.doe 조립. 코어 단계(bd_*)는 자식 프로세스에서 ``esl.doe.stages.run_stage`` 1회 — 반환 dict(경고·요약)는
# ``<step 로그>.stage.json`` 으로 남겨 부모(doe_jobs)가 읽는다. paicad 판정·argv·보고 JSON 읽기(esl.doe.paicad_io)는
# 가벼운 순수 함수라 워커 부모 프로세스에서 쓴다(외부 실행은 paicad_proc). 쓰기는 spec["out"](= <esl_root>/_doe/<id>/)
# 아래만 — 코어 Writer 의 입력 목록(라이브러리 항목·① Case 입력·업로드)에는 쓰지 않는다.
DOE_STAGES = ("bd_input", "bd_mesh0", "bd_loads", "bd_matrix", "bd_eval", "bd_post", "bd_select_grid")


def doe_paicad_io():
    """esl.doe.paicad_io(argv 템플릿·PROGRESS/RESULT·판정·버전·보고 JSON) — 워커가 코어와 같은 판정 기준을 쓰도록."""
    return _mod("esl.doe.paicad_io")


def doe_settings(cfg: dict | None) -> dict:
    """작업 스냅샷 cfg(bead_doe·opt_run·commands) → 코어 bead_doe 설정(기본값 위에 합침)."""
    return _attr("esl.doe", "settings")({"bead_doe": (cfg or {}).get("bead_doe") or {}})


def doe_stage_spec(spec: dict) -> dict:
    L = spec.get("lib") or {}
    doe = dict(L.get("doe") or {})
    doe.update(L.get("extra") or {})
    return {"stage": spec["stage"], "out": spec["out"], "progress_path": spec.get("progress_path"), "doe": doe}


def stage_out_path(log_path: str) -> str:
    return log_path[:-4] + ".stage.json" if log_path.endswith(".log") else log_path + ".stage.json"


def is_state_include(spec: str, path: str | None) -> bool:
    """include 가 Radioss 상태 파일(.sta/.str 확장자 또는 #RADIOSS STATE FILE 머리)인지 — 누적 씬 판정(esl_cumulative_input.md §2)."""
    st = _mod("esl.rad.state")
    return bool(st.has_state_ext(spec) or (path and st.is_state_file(path)))


VERIFY_STAGES = ("vd_patch", "vd_compare")       # = esl.verify.stages.STAGES(esl.pipeline.VERIFY_STAGES)


def run_verify_stage(spec: dict, echo: Callable[[str], None]) -> dict:
    """v0.12.0 검증 낙하 코어 단계 1개(자식 프로세스, 계약 esl_scx_relay.md SR6). spec["vd"] = esl.verify.stages 입력."""
    if spec.get("stage") not in VERIFY_STAGES:
        raise CoreError("INPUT_INVALID", f"알 수 없는 검증 낙하 단계: {spec.get('stage')}")
    run_stage = _attr("esl.verify.stages", "run_stage")
    vd = dict(spec.get("vd") or {})
    vd["stage"] = spec["stage"]
    _wrap(run_stage, vd, echo)
    return {}


def run_doe_stage(spec: dict, echo: Callable[[str], None]) -> dict:
    """비드 DOE 코어 단계 1개(자식 프로세스). spec["lib"] = {doe: 작업 params.doe, extra?: {design, paicad, …}}."""
    import json

    if spec.get("stage") not in DOE_STAGES:
        raise CoreError("INPUT_INVALID", f"알 수 없는 강성 평가 스터디 단계: {spec.get('stage')}")
    run_stage = _attr("esl.doe.stages", "run_stage")
    res = _wrap(run_stage, doe_stage_spec(spec), echo)
    U = _mod("esl.library._util")
    from esl_platform.core.atomic import write_text_atomic

    write_text_atomic(stage_out_path(spec["log_path"]), json.dumps(U.jsonable(res or {}), ensure_ascii=False))
    return res or {}


def doe_writer(out: str, doe: dict):
    """연구 폴더 Writer(입력 목록 = 코어 stages.Ctx 와 같음 — 항목·Case 입력·업로드 폴더 쓰기 거부)."""
    S = _mod("esl.doe.stages")
    return _wrap(lambda: S.Ctx({"doe": doe, "out": out}).writer)


def doe_fresh_dir(out: str, rel: str, doe: dict) -> str:
    """<out>/<rel> 를 빈 폴더로(이전 내용 → <out>/_backup/<UTC>/<rel>, 삭제 없음). 절대경로."""
    import os

    w = doe_writer(out, doe)
    return _wrap(w.fresh_dir, os.path.join(out, rel), out)


def doe_assem_full(out: str, doe: dict, starter: str, case_dir: str, roots: list[str], rel: str, *, max_mb: float,
                   max_depth: int, include_path_map: dict | None, engine_rad: bool, fixed_scan: dict | None,
                   guard_wrap: Callable | None = None) -> dict:
    """v0.12.1 모델 전체(starter include 트리) 사본 <out>/<rel>/ + 스캔 정규화(esl.doe.assem_full). 매니페스트.
    guard_wrap(guard) → 쓰기 경로 검사 감싸기(v0.12.3 inproc.stop_guard — 취소 시 협조적 중단·파일 수)."""
    import os

    A = _mod("esl.doe.assem_full")
    w = doe_writer(out, doe)
    g = guard_wrap(w.guard) if guard_wrap else w.guard
    _wrap(A.drop_derived, out, g, (os.path.basename(rel),))     # 파생물 — _backup 에 쌓지 않고 삭제
    d = _wrap(w.makedirs, os.path.join(out, rel))
    return _wrap(A.copy_model_full, starter, case_dir, roots, d, max_mb=max_mb, include_path_map=include_path_map,
                 max_depth=max_depth, engine_rad=engine_rad, fixed_scan=fixed_scan, guard=g)


def doe_assem_summary(man: dict) -> dict:
    return _mod("esl.doe.assem_full").summary(man)


def doe_restore_out_files(out: str, doe: dict, out_files_dir: str, rels: list[str], man: dict,
                          guard_wrap: Callable | None = None) -> int:
    """paicad run 모핑 사본 중 스캔 정규화한 파일 → 원본 + 모핑 /NODE 좌표. guard_wrap = doe_assem_full 과 같음."""
    w = doe_writer(out, doe)
    g = guard_wrap(w.guard) if guard_wrap else w.guard
    return _wrap(_mod("esl.doe.assem_full").restore_out_files, out_files_dir, rels, man, guard=g)


def doe_assem_check(d: str, max_mb: float) -> dict:
    """조립 폴더(제자리) 검사: 링크·정션 거부, rad/inc 합계 상한(ASSEM_TOO_LARGE)."""
    return _wrap(_attr("esl.doe.scenario", "assem_dir_check"), d, max_mb)


def doe_select_prep_info(out: str) -> dict | None:
    """v0.16.2 select BD_GEOM plan 재료(esl.doe.stages.select_prep_info — {select_base, bead_source, assem, part_id, part_title,
    step_rel}). 코어에 없으면(옛 코어) None — 호출자가 prep/input.json·작업 스펙으로 대신 판단."""
    try:
        fn = _attr("esl.doe.stages", "select_prep_info")
    except CoreUnavailable:
        return None
    return _wrap(fn, out)


def doe_design_sha(doe: dict, out: str, did: str) -> str:
    """BD-D-16 안 input_sha256(= bd_eval 이 done.json 에 쓰는 값) — 이어하기에서 paicad 를 다시 돌릴지 판단."""
    S = _mod("esl.doe.stages")

    def calc() -> str:
        return S.design_sha(S.Ctx({"doe": doe, "out": out}), did)      # 코어 bd_eval 과 같은 함수(④ 형상 기준 포함)
    return _wrap(calc)


def doe_record_design(doe: dict, out: str, did: str, status: str, code: str | None, message: str | None) -> None:
    """코어 평가 자식이 결과를 남기지 못하고 끝난 안(크래시·메모리) → result.json·done.json(상태 FAILED_* — 재시도 대상)."""
    import os

    S = _mod("esl.doe.stages")
    ev = _mod("esl.doe.evaluate")
    U = _mod("esl.library._util")

    def rec() -> None:
        c = S.Ctx({"doe": doe, "out": out})
        dd = S.design_dir(c, did)
        c.writer.makedirs(dd)
        doc = ev.result_doc(did, status, S._design_values(c, did), code=code, message=message)
        U.write_json(c.writer.guard(os.path.join(dd, ev.RESULT_JSON)), doc)
        ev.write_done(dd, doe_design_sha(doe, out, did), status, c.writer)
    _wrap(rec)


def doe_reusable(design_dir: str, sha: str) -> dict | None:
    return _wrap(_attr("esl.doe.evaluate", "reusable"), design_dir, sha)


def doe_parallel_limit(n_nodes: int, parallel: int, memory_margin: float, backend: str = "auto") -> dict:
    return _wrap(_attr("esl.doe.evaluate", "parallel_limit"), int(n_nodes), int(parallel), float(memory_margin), backend)


def doe_messages() -> dict:
    return _wrap(_attr("esl.doe", "load_messages"))


# ====================================================================== v0.24.4 Case 지그 tie 준비(계약 esl_jig_case.md §5.1)
# 워커 jig_prep 가 쓰는 코어 호출(코어 호출은 이 어댑터만). 계산(지그 3방식)은 코어 stage_esl 이 한다 — 워커는 tie(paicad fixed-scan)만 준비.
def jig_settings(core_settings: dict | None) -> dict:
    """코어 Case 절 ``jig.*`` → 해석된 설정(기본 = ``esl.mech.jig.JIG_DEFAULTS``). 코어 ``esl.config.jig_settings`` 가 있으면 그것(스키마 검사 포함),
    없으면(코어 병합 전) 기본값 위에 ``jig`` 절을 얹는다. 설정 오류 = CoreError."""
    fn = getattr(_mod("esl.config"), "jig_settings", None)
    if fn is not None:
        return _wrap(fn, core_settings or {})
    base = copy.deepcopy(_attr("esl.mech.jig", "JIG_DEFAULTS"))
    sect = (core_settings or {}).get("jig")
    if sect is None:
        return base
    if not isinstance(sect, dict):
        raise CoreError("CONFIG_INVALID", "jig 절은 매핑이어야 함")
    base.update(copy.deepcopy(sect))
    return base


def jig_model_files(starter: str, roots: list[str], *, include_path_map: dict | None, max_depth: int,
                    engine_rad: bool = False) -> list[str]:
    """starter include 트리 전체 파일(정규화 절대경로, 첫 항목 = starter) — 지그 캐시 키 매니페스트용(assem_full.model_closure 재사용)."""
    return _wrap(_attr("esl.doe.assem_full", "model_closure"), starter, list(roots), include_path_map=include_path_map,
                 max_depth=max_depth, engine_rad=engine_rad)


def assem_full_to(dest: str, starter: str, case_dir: str, roots: list[str], *, max_mb: float, max_depth: int,
                  include_path_map: dict | None, engine_rad: bool, fixed_scan: dict | None, guard: Callable) -> dict:
    """모델 전체 사본 → ``dest``(Case 안 ``_jig/assem_full`` — 호출부가 비운 폴더) + 스캔 정규화(esl.doe.assem_full). 매니페스트.
    guard = 쓰기 경로 검사(호출부가 Case 의 ``_jig`` 아래만 허용). 연구 Writer 를 쓰지 않는 Case 용."""
    import os

    A = _mod("esl.doe.assem_full")
    os.makedirs(guard(dest), exist_ok=True)
    return _wrap(A.copy_model_full, starter, case_dir, list(roots), dest, max_mb=max_mb, include_path_map=include_path_map,
                 max_depth=max_depth, engine_rad=engine_rad, fixed_scan=fixed_scan, guard=guard)


def fixed_scan_summary(scan_dir: str, max_mb: float = 64) -> dict:
    """fixed-scan 출력 읽기 검증(esl.io.fixed_scan.read_fixed) → {n_nodes, n_clusters, kinds{종류 비트: 노드 수}}. 읽기 실패 = CoreError."""
    r = _wrap(_attr("esl.io.fixed_scan", "read_fixed"), scan_dir, max_mb)
    km = r["kind_mask"]
    names = list(_attr("esl.io.fixed_scan", "FIXED_KINDS"))
    return {"n_nodes": int(len(r["node_id"])), "n_clusters": len(r["clusters"]),
            "kinds": {k: int(sum(1 for m in km if (int(m) >> i) & 1)) for i, k in enumerate(names)}}
