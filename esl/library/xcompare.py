"""라이브러리 종합분석 v2 — 하중 × 설계안 비교(강성 C · 변형 umax) + 등가하중 · 변형 모드 비교
(계약 docs/contracts/esl_library_analysis_v2.md §3·§4·§5·§7.1, D-0.25.3-3~9).

``run(entries, target, opts, env) -> (doc, arrays)`` — ``xcompare.json``(``SCHEMA``) 문서 + ``xcompare.npz`` 배열.

- 하중 = 분석 항목 1개의 전 노드 ESL(raw ``f``) + 3-2-1, 설계안 = 항목(+ 대상)의 서로 다른 ``mesh_sha256``.
- 칸(하중 k × 설계안 d)마다 관계(``XPLAN`` 행 — self · topo · cross · size)를 판정하고 그 행의 열(load · sup · disp)만
  읽어 공용 함수를 고른다(관계 이름으로 분기하지 않음). 계산은 전부 기존 함수 호출: 풀이·C·umax = ``evaluate.evaluate``,
  평가 영역 = ``eval_region.eval_mask``, 다른 메시 전달 = ``load_transfer.run_transfer_plan``, 지지 이전 =
  ``compare_lt.transfer_supports``, 변위 보간 = ``load_transfer.build_disp`` + ``stiffness_metric.apply_disp``, 강체 제거 =
  ``stiffness_metric.remove_rigid``, MAC = ``bforce.mac``, 모드 비율 = ``modes.classify``, umax 위치 = ``cfield.umax_pin``,
  하중 패턴 = ``pattern``(특징·cos·하중 중심·집중도). 문장 = ``narrate.build``(규칙 표 → 문구 자원).
- 파일 IO·설정 해석 없음: 임계는 ``opts["thresholds"]``(``settings.xcompare_thresholds``), 솔버·평가 영역·전달·모드 기준은
  ``env``(작업 params ``xcompare_env`` — 강성 스터디 스냅샷과 같은 읽기 경로)로 받는다. 저장·읽기는 ``save``·``load`` 두
  함수만(분석 폴더 ``<esl_root>/_analysis/<id>/`` — 바이트 결정적).

인수
----
entries : 분석 항목(LibraryEntry) — ``raw`` 가 없으면 ``env["raw_of"](entry_id) -> raw dict`` 로 읽는다(고른 하중·설계안만).
target  : 대상 항목(LibraryEntry | None) — 있으면 그 메시도 설계안이고 기준 후보.
opts    : {"base_design": 항목 ID | None, "source": "full", "thresholds": {§8.1 + cos_min}, "analysis": analysis.json 결과
           (load_cases·clusters·cases — 고르기 순서·패턴 묶음 꼬리표) | None, "grid": {nx, ny} | None}
env     : {"solver": {drill_factor, backend, …점검 키}, "reaction_warn": float,
           "eval_region": {"mode", "free_edge_mm", "boxes"}, "load_transfer": 스터디 load_transfer 설정(방법·work),
           "mode": opt_run.mode 기준값, "frame": {frame_min_holes, frame_match_mm, frame_resid_mm, hole_min_perimeter_mm},
           "units_label": str | None, "raw_of": callable | None, "messages": {코드: 문구} | None, "progress": callable | None}
"""
from __future__ import annotations

import os
import time
import zipfile

import numpy as np

from esl.errors import EslError
from esl.library import _util as U
from esl.library import narrate, pattern

SCHEMA = "esl/xcompare/1"
JSON_NAME = "xcompare.json"
NPZ_NAME = "xcompare.npz"
STATUSES = ("ok", "skipped", "failed")

# 문서 최상위 키(§7.1) — B1(응답 스키마)·F1(api/types.ts) 이 같은 이름을 쓴다.
DOC_KEYS = ("schema", "created_at", "status", "reason", "source", "base_design", "inputs", "designs", "loads", "cells",
            "rows", "cols", "own", "pairs_load", "pairs_design", "summary", "thresholds", "cut", "stats", "warnings")
DESIGN_KEYS = ("id", "label", "mesh_sha256", "topo_sha256", "entry_id", "n_nodes", "version", "product")
LOAD_KEYS = ("id", "label", "scene_key", "design", "verdict", "cluster", "sum_abs_f")
CELL_KEYS = ("load", "design", "relation", "kind", "C", "umax", "umax_at", "mode", "rel_C", "rel_u", "transfer",
             "reaction_rel", "skipped")
ROW_KEYS = ("load", "order", "best", "best_u")
COL_KEYS = ("design", "worst_load", "worst_load_u", "C_worst", "umax_worst", "rel_C_worst", "rel_u_worst")
OWN_KEYS = ("scene_key", "label", "cells", "a", "b", "rel_u", "rel_C")
PAIR_LOAD_KEYS = ("a", "b", "cos", "force_ratio", "center_a", "center_b", "shift", "conc_a", "conc_b", "mac",
                  "cluster_same", "same_scene", "verdict")
PAIR_DESIGN_KEYS = ("load", "a", "b", "mac", "mode_delta", "umax_shift", "verdict")
SENTENCE_KEYS = ("id", "level", "code", "text", "refs")
# 칸 종류(§1.3): own = 낙하 그대로(하중을 자기 설계안에), same_load = 같은 하중을 다른 설계안에.
KINDS = ("own", "same_load")

# xcompare.npz 키(§7.1): grid_F (K, D, nx, ny, 3 국부 성분 ξ·η·n) · grid_u (K, D, nx, ny) 강체 제거 변위 셀 평균 ‖u‖ ·
# load_id (K,) · design_id (D,) · outline_<design id> (S, 2, 2) 설계안 외곽 선분(정규화 좌표). 비운 칸 = 0.
NPZ_KEYS = ("grid_F", "grid_u", "load_id", "design_id")
OUTLINE_PREFIX = "outline_"

# 사유 코드(문서 reason·칸 skipped·API 오류). 문구는 resources/lib_summary_messages.json.
REASONS = ("XC_DISABLED", "XC_FAILED", "XC_NO_DESIGN", "XC_SIZE_MISMATCH", "XC_SOURCE_UNAVAILABLE", "XC_MEMORY",
           "XC_SOLVE_FAILED", "XC_NOT_IMPLEMENTED", "XC_JIG_NO_SOURCE", "XC_JIG_FAILED", "XC_JIG_BUDGET", "XC_NOT_AVAILABLE")

# v0.25.4 지그 출처(계약 esl_library_xcompare_jig.md §4.3·§6.1) — 출처 문서의 새 키(전 노드 문서에는 없음).
# cells[].jig · cells[].jig_map(grid 칸만) · loads[].jig · inputs.jig · 최상위 source_compare(출처 ≥ 2 계산일 때).
CELL_JIG_KEYS = ("C_mix", "E", "W_F", "W_g", "R_sum", "ref", "pattern_sha", "via")
CELL_JIG_VIA = ("case", "node", "grid")
JIG_MAP_KEYS = ("n_clusters", "n_band", "n_snap", "n_force", "n_miss", "n_far", "dist_max_mm", "area_ratio_min",
                "area_ratio_max", "load_dF_rel", "load_dM_rel", "shift_mm", "ref", "codes")
LOAD_JIG_KEYS = ("status", "code", "reason", "fit_mac", "recon_mac", "umax_err", "warnings", "npz_sha256")
LOAD_JIG_STATUSES = ("ok", "missing")
INPUTS_JIG_KEYS = ("cell_mm", "tie_force", "methods")
# 출처 색인 xcompare_sources.json(§6.1) — 전 노드만 계산한 분석에는 없다.
SOURCES_SCHEMA = "esl/xcompare_sources/1"
SOURCES_JSON = "xcompare_sources.json"
SOURCES_DOC_KEYS = ("schema", "created_at", "default", "effective", "order", "items", "agree", "sentence", "stats")
SOURCE_ITEM_KEYS = ("key", "label", "short", "status", "reason", "file", "npz", "n_loads", "n_loads_ok", "n_cells_ok",
                    "n_cells_ref")
AGREE_KEYS = ("a", "b", "verdict", "best_a", "best_b", "rows_n", "rows_flip")
AGREE_VERDICTS = ("same", "partial", "diff", "na")
SOURCE_COMPARE_KEYS = AGREE_KEYS
# 전 노드 문서 cfg_sha256 = v0.25.3 과 같은 env 키 집합(지그 env 는 빼고) — 지그 문서는 포함(§9.1)
ENV_JIG_KEYS = ("jig", "jig_grid")

# ---------------------------------------------------------------- 계획 표 (§3.2 — 선언형, 빈 칸 = CONFIG_INVALID)
# 행 = 하중 항목 메시와 설계안 메시의 관계(판정 순서대로 첫 일치). 열만 읽어 공용 함수를 고른다.
#   test : 판정 이름(_RELATION_TESTS) · load : raw | node | work | none · sup : entry | node | xfer | none ·
#   disp : I | interp | none(기준 설계안 노드로 변위 옮기기) · kind : own | same_load | none ·
#   jig : case | node | grid | none(v0.25.4 — 지그 경계를 설계안에 놓는 법, 출처 표 solve = jig 일 때만 읽음)
XPLAN = (
    {"relation": "self", "test": "mesh_sha", "load": "raw", "sup": "entry", "disp": "I", "kind": "own", "jig": "case"},
    {"relation": "topo", "test": "topo_sha", "load": "node", "sup": "node", "disp": "I", "kind": "same_load",
     "jig": "node"},
    {"relation": "cross", "test": "size_tol", "load": "work", "sup": "xfer", "disp": "interp", "kind": "same_load",
     "jig": "grid"},
    {"relation": "size", "test": "always", "load": "none", "sup": "none", "disp": "none", "kind": "none", "jig": "none"},
)
XPLAN_COLS = ("relation", "test", "load", "sup", "disp", "kind", "jig")
XPLAN_VALUES = {"test": ("mesh_sha", "topo_sha", "size_tol", "always"), "load": ("raw", "node", "work", "none"),
                "sup": ("entry", "node", "xfer", "none"), "disp": ("I", "interp", "none"),
                "kind": ("own", "same_load", "none"), "jig": ("case", "node", "grid", "none")}

# 하중 출처 표(§3.2 v0.25.4) — 키 집합 = esl.view3d_src.KEYS(check_plan). 실행기는 열만 읽는다(출처 이름 분기 금지).
#   state : on(켤 수 있고 기본 설정에 들어감) · opt(설정 xcompare.sources 에 적을 때만) · later(설정에 적으면 CONFIG_INVALID)
#   solve : sup321(3-2-1 지지 + evaluate) · jig(지그 경계 + jig_bc) · load : entry(항목 raw f) · case(source_load.find 의 f·bc)
#   method : jig_bc.METHODS 키(solve = jig) · none · limit : S-LIMIT 문구 코드(자원)
SOURCES = {
    "jig": {"state": "later", "solve": "jig", "load": "case", "method": "fixed", "limit": "LIMIT_JIG"},
    "jig_disp": {"state": "opt", "solve": "jig", "load": "case", "method": "prescribed", "limit": "LIMIT_JIG_DISP"},
    "jig_spring": {"state": "on", "solve": "jig", "load": "case", "method": "spring", "limit": "LIMIT_JIG_SPRING"},
    "full": {"state": "on", "solve": "sup321", "load": "entry", "method": "none", "limit": "LIMIT_FULL"},
    "bforce": {"state": "later", "solve": "sup321", "load": "case", "method": "none", "limit": "LIMIT_FULL"},
    "fint": {"state": "later", "solve": "sup321", "load": "case", "method": "none", "limit": "LIMIT_FULL"},
}
SOURCE_COLS = ("state", "solve", "load", "method", "limit")
SOURCE_STATES = ("on", "opt", "later")
SOURCE_VALUES = {"state": SOURCE_STATES, "solve": ("sup321", "jig"), "load": ("entry", "case")}
FULL_SOURCE = "full"                  # 전 노드 출처 키(파일 이름 xcompare.json 그대로 — §6.1, 표 정의 값)


def check_plan(plan=XPLAN, sources=SOURCES) -> None:
    """계획 표·출처 표 검사: 모든 열 채움·알려진 값, 마지막 행 = always, 출처 키 = view3d_src.KEYS, solve = jig 행의 method 는
    ``jig_bc.METHODS[method].src == 키``, ``load = entry`` ⇔ ``source_load.SOURCES[키].accept == "raw"``."""
    from esl import view3d_src
    from esl.library import source_load as srcl
    from esl.mech import jig_bc

    if not plan:
        raise EslError("CONFIG_INVALID", "xcompare.XPLAN 이 비어 있음")
    seen = set()
    for i, row in enumerate(plan):
        for col in XPLAN_COLS:
            v = row.get(col) if isinstance(row, dict) else None
            if v is None or v == "":
                raise EslError("CONFIG_INVALID", f"xcompare.XPLAN[{i}].{col} 빈 칸")
            if col in XPLAN_VALUES and v not in XPLAN_VALUES[col]:
                raise EslError("CONFIG_INVALID", f"xcompare.XPLAN[{i}].{col} = {v!r} — {list(XPLAN_VALUES[col])}")
        if set(row) - set(XPLAN_COLS):
            raise EslError("CONFIG_INVALID", f"xcompare.XPLAN[{i}] 모르는 열 {sorted(set(row) - set(XPLAN_COLS))}")
        if row["relation"] in seen:
            raise EslError("CONFIG_INVALID", f"xcompare.XPLAN 관계 {row['relation']} 중복")
        seen.add(row["relation"])
    if plan[-1]["test"] != "always":
        raise EslError("CONFIG_INVALID", "xcompare.XPLAN 마지막 행 test = always 여야 함")
    if set(sources) != set(view3d_src.KEYS):
        raise EslError("CONFIG_INVALID", f"xcompare.SOURCES 키 {sorted(sources)} ≠ view3d_src.KEYS {sorted(view3d_src.KEYS)}")
    for k, v in sources.items():
        if not isinstance(v, dict):
            raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{k}] 사전이어야 함")
        for col in SOURCE_COLS:
            if v.get(col) in (None, ""):
                raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{k}].{col} 빈 칸")
            if col in SOURCE_VALUES and v[col] not in SOURCE_VALUES[col]:
                raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{k}].{col} = {v[col]!r} — {list(SOURCE_VALUES[col])}")
        if set(v) - set(SOURCE_COLS):
            raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{k}] 모르는 열 {sorted(set(v) - set(SOURCE_COLS))}")
        if v["solve"] == "jig":
            if v["method"] not in jig_bc.METHODS or jig_bc.METHODS[v["method"]]["src"] != k:
                raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{k}].method {v['method']!r} — METHODS[method].src ≠ 키")
        elif v["method"] != "none":
            raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{k}].method = {v['method']!r} (solve sup321 = none)")
        if (v["load"] == "entry") != (srcl.SOURCES[k]["accept"] == "raw"):
            raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{k}].load {v['load']!r} ↔ source_load.accept")
    if sources.get(FULL_SOURCE, {}).get("state") != "on":
        raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{FULL_SOURCE}] 는 on 이어야 함(전 노드 비교 필수)")


def source_ok(source: str | None) -> bool:
    """요청 출처가 이번 버전에서 계산할 수 있는 출처인가(state on·opt — 아니면 호출자가 422 XC_SOURCE_UNAVAILABLE).
    파일이 있는지는 따로(``load`` 가 None → 404 XC_NOT_AVAILABLE)."""
    return (SOURCES.get(source or FULL_SOURCE) or {}).get("state") in ("on", "opt")


def file_names(source: str | None = None) -> tuple[str, str]:
    """출처 → (json, npz) 파일 이름(§6.1): None·전 노드 = ``xcompare.json``·``xcompare.npz``(이름 그대로), 그 밖
    ``xcompare_<키>.json``·``.npz``. 모르는 키 = INPUT_INVALID."""
    if source is None or source == FULL_SOURCE:
        return JSON_NAME, NPZ_NAME
    if source not in SOURCES:
        raise EslError("INPUT_INVALID", f"모르는 하중 출처 {source!r} — {list(SOURCES)}")
    return f"xcompare_{source}.json", f"xcompare_{source}.npz"


# ---------------------------------------------------------------- 문서
def empty_doc(status: str, code: str | None = None, text: str | None = None, *, thresholds: dict | None = None,
              entry_ids=(), base_design=None, source: str = "full") -> dict:
    """비교 없이 끝난 문서(skipped·failed) — 화면·보고서는 옛 구성 + 사유 1줄. 키 집합은 ok 문서와 같다."""
    if status not in STATUSES:
        raise EslError("INPUT_INVALID", f"status {status!r} — {list(STATUSES)}")
    return U.jsonable({
        "schema": SCHEMA, "created_at": U.utcnow(), "status": status,
        "reason": None if code is None else {"code": code, "text": text or code},
        "source": source, "base_design": base_design,
        "inputs": {"entry_ids": list(entry_ids), "mesh_sha256": [], "cfg_sha256": None},
        "designs": [], "loads": [], "cells": [], "rows": [], "cols": [], "own": [], "pairs_load": [], "pairs_design": [],
        "summary": {"sentences": [], "limit": None}, "thresholds": dict(thresholds or {}),
        "cut": {"loads": [], "designs": []}, "stats": {"n_factorizations": 0, "n_solves": 0, "seconds": 0.0},
        "warnings": []})


def run(entries, target, opts: dict | None, env: dict | None) -> tuple[dict, dict]:
    """하중 × 설계안 비교 실행 → (doc, arrays). 실패는 EslError(호출자가 ``empty_doc("failed", …)`` 로 저장 — 분석은 성공)."""
    t0 = time.monotonic()
    check_plan()
    o = dict(opts or {})
    env = dict(env or {})
    source = o.get("source") or FULL_SOURCE
    srow = SOURCES.get(source) or {}
    if not source_ok(source) or srow.get("solve") != "sup321" or srow.get("load") != "entry":
        raise EslError("XC_SOURCE_UNAVAILABLE", f"하중 출처 {source!r} 는 run 으로 풀지 않음(지그 출처 = run_source)")
    th = thresholds_of(o.get("thresholds"))
    entries = list(entries)
    if not entries:
        raise EslError("INPUT_INVALID", "비교할 하중(항목)이 없음")
    msgs = env.get("messages") or _messages()
    progress = env.get("progress") or (lambda _s: None)
    ctx = _Ctx(entries, target, env, th)
    designs, cut_designs = _pick_designs(ctx, o.get("base_design"), int(th["max_designs"]), msgs)
    loads, cut_loads = _pick_loads(entries, o.get("analysis") or {}, int(th["max_loads"]))
    base = designs[0]["id"] if not any(d["is_base"] for d in designs) else next(d["id"] for d in designs if d["is_base"])
    lrecs, scene_lab = _load_records(loads, designs, o.get("analysis") or {}, msgs)
    g = o.get("grid") or (ctx.design_entry(base).meta.get("grid") or {})
    nx, ny = int(g["nx"]), int(g["ny"])
    K, D = len(loads), len(designs)
    grid_F = np.zeros((K, D, nx, ny, 3))
    grid_M = np.zeros((K, D, nx, ny, 3))
    grid_u = np.zeros((K, D, nx, ny))
    cells: dict = {}
    ud: dict = {}
    warns: list = []
    stats = {"n_factorizations": 0, "n_solves": 0}
    for di, d in enumerate(designs):
        progress(f"설계안 {di + 1}/{D} — {d['label']}")
        _solve_design(ctx, d, di, loads, cells, ud, grid_F, grid_M, grid_u, warns, stats, msgs, nx, ny)
    # ---- 행렬 지표(§4)
    order = [d["id"] for d in designs]
    lid = [e.entry_id for e in loads]
    _rel_to_base(cells, lid, order, base)
    rows = _rows(cells, lid, order)
    cols = _cols(cells, lid, order, base)
    own = _own(cells, lrecs, order, base, scene_lab)
    # ---- 등가하중·변형 모드 비교(§5)
    pairs_load = _pairs_load(ctx, loads, lrecs, designs, base, cells, ud, grid_F, grid_M, th)
    pairs_design = _pairs_design(ctx, lid, designs, cells, ud, th, warns, msgs)
    warns += _mapping_warnings(lrecs, o.get("analysis") or {}, th)
    _cell_labels(cells, lrecs, designs, scene_lab, msgs)
    _warning_texts(warns, cells, lrecs, designs, msgs)
    units = _units(ctx, env)
    doc = {"schema": SCHEMA, "created_at": U.utcnow(), "status": "ok", "reason": None, "source": source,
           "base_design": base,
           "inputs": {"entry_ids": [e.entry_id for e in entries], "mesh_sha256": [d["mesh_sha256"] for d in designs],
                      "cfg_sha256": _cfg_sha(th, _env_of(env, srow)), "units_label": units,
                      "length_unit": narrate.length_unit(units, _length_units()),
                      "force_unit": narrate.force_unit(units, _force_units())},
           "designs": [{k: d[k] for k in DESIGN_KEYS} | {"is_base": d["is_base"], "versions": d["versions"]}
                       for d in designs],
           "loads": lrecs, "cells": [cells[(k, dd)] for k in lid for dd in order],
           "rows": rows, "cols": cols, "own": own, "pairs_load": pairs_load, "pairs_design": pairs_design,
           "summary": {"sentences": [], "limit": None}, "thresholds": th,
           "cut": {"loads": cut_loads, "designs": cut_designs},
           "stats": {**stats, "seconds": 0.0}, "warnings": warns}
    doc = U.jsonable(doc)
    doc["summary"] = U.jsonable(narrate.build(doc, msgs, {**th, "length_unit": doc["inputs"]["length_unit"],
                                                          "limit_code": srow["limit"], "full_source": FULL_SOURCE}))
    doc["stats"]["seconds"] = round(time.monotonic() - t0, 3)
    arrays = {"grid_F": grid_F, "grid_u": grid_u, "load_id": np.array(lid, dtype=str),
              "design_id": np.array(order, dtype=str)}
    for d in designs:
        m = ctx.mesh(d)
        arrays[OUTLINE_PREFIX + d["id"]] = _an().boundary_outline(m["x0"], m["conn"], m["elem_type"], d["frame"])
    return doc, arrays


# ---------------------------------------------------------------- 설정·자원
def thresholds_of(th: dict | None) -> dict:
    """판정 임계 = settings.XCOMPARE_DEFAULTS + convergence.cos_min 기본 위에 호출자 값(설정 해석은 호출자 — 여기선 채움만)."""
    from esl.library import settings as st
    out = dict(st.XCOMPARE_DEFAULTS)
    out["cos_min"] = st.DEFAULTS[("convergence", "cos_min")]
    for k, v in (th or {}).items():
        if k not in out:
            raise EslError("CONFIG_INVALID", f"xcompare thresholds: 모르는 키 {k}")
        out[k] = v
    return out


def _messages() -> dict:
    from esl.io import messages as mio
    return mio.messages(narrate.MESSAGES_PATH)


def _length_units() -> dict:
    """단위계 → 길이 단위 표(자원 ``lib_summary_messages.json`` 의 ``length_units`` — §6.3)."""
    from esl.io import messages as mio
    return mio.section(narrate.MESSAGES_PATH, "length_units")


def _force_units() -> dict:
    """단위계 → 힘 단위 표(자원 ``force_units`` — §11.2, 길이는 ``length_units.scales_m``)."""
    from esl.io import messages as mio
    return {**mio.section(narrate.MESSAGES_PATH, "force_units"),
            "scales_m": mio.section(narrate.MESSAGES_PATH, "length_units")["scales_m"],
            "length_names": mio.section(narrate.MESSAGES_PATH, "length_units")["names"]}


def _env_of(env: dict, srow: dict) -> dict:
    """출처 문서 cfg_sha256 의 env(§9.1): 지그 env 키(ENV_JIG_KEYS)는 solve = jig 출처 문서만 — 전 노드 문서 = v0.25.3 키 집합."""
    if srow.get("solve") == "jig":
        return env
    return {k: v for k, v in env.items() if k not in ENV_JIG_KEYS}


def _cfg_sha(th: dict, env: dict) -> str:
    import hashlib
    import json
    keep = {k: v for k, v in env.items() if k not in ("raw_of", "messages", "progress")}
    s = json.dumps(U.jsonable({"thresholds": th, "env": keep}), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _units(ctx, env) -> str | None:
    if env.get("units_label"):
        return str(env["units_label"])
    for e in ctx.all_entries:
        u = (e.meta.get("model") or {}).get("units_label")
        if u:
            return str(u)
    return None


def _an():
    from esl.library import analysis
    return analysis


# ---------------------------------------------------------------- 고르기 (§3.3)
class _Ctx:
    """항목 raw·설계안 메시·전달 캐시(실행 1회 수명)."""

    def __init__(self, entries, target, env, th):
        self.entries = entries
        self.target = target
        self.all_entries = ([target] if target is not None else []) + list(entries)
        self.env = env
        self.th = th
        self._raw: dict = {}
        self._mesh: dict = {}
        self._h: dict = {}
        self._place: dict = {}
        self._disp: dict = {}
        self.by_id = {e.entry_id: e for e in self.all_entries}

    def raw(self, e) -> dict:
        eid = e.entry_id
        if eid not in self._raw:
            r = e.raw
            if r is None:
                f = self.env.get("raw_of")
                r = f(eid) if callable(f) else None
            if r is None:
                raise EslError("INPUT_INVALID", f"항목 {eid}: 원본(raw) 배열 없음 — env raw_of 필요")
            self._raw[eid] = {k: r[k] for k in _RAW_NEED if k in r}
        return self._raw[eid]

    def design_entry(self, did):
        return self.by_id[self.designs[did]["entry_id"]]

    def mesh(self, d) -> dict:
        if d["id"] not in self._mesh:
            r = self.raw(self.by_id[d["entry_id"]])
            ne = int(np.asarray(r["elem_type"]).size)
            self._mesh[d["id"]] = {"node_id": np.asarray(r["node_id"]), "x0": np.asarray(r["x0"], dtype=np.float64),
                                   "conn": np.asarray(r["conn"]), "elem_type": np.asarray(r["elem_type"]),
                                   "thickness": np.asarray(r["thickness"]), "E": np.asarray(r["E"]),
                                   "nu": np.asarray(r["nu"]),
                                   "elem_id": np.asarray(r.get("elem_id", np.arange(1, ne + 1))),
                                   "elem_pid": np.asarray(r.get("elem_pid", np.ones(ne, dtype=np.int64)))}
        return self._mesh[d["id"]]

    def h(self, d) -> float:
        """사영 길이 척도 h = 설계안 메시 모서리 길이 중앙값(스터디 ①② ``_lt_h`` 와 같은 계산)."""
        if d["id"] not in self._h:
            from esl.opt.mesh_check import _edge_lengths
            m = self.mesh(d)
            L = _edge_lengths(m["x0"], np.asarray(m["conn"], dtype=np.int64), np.asarray(m["elem_type"]).astype(int))
            self._h[d["id"]] = float(np.nanmedian(L))
        return self._h[d["id"]]

    def placement(self, src_key, src_mesh, src_frame, d) -> dict:
        """원본 메시 → 설계안 배치(스터디 ②③ auto 판정 ``step_graph.frame_check`` + ``placement_of``), 쌍마다 1회."""
        key = (src_key, d["id"])
        if key not in self._place:
            from esl.doe import step_graph as sg
            fr = self.env.get("frame") or {}
            ft = {k: fr[k] for k in ("frame_min_holes", "frame_match_mm", "frame_resid_mm") if k in fr}
            cfg = {"select": {"step_graph": {"fixed_transfer": ft}}} if ft else None
            kw = {"hole_min_perimeter": float(fr["hole_min_perimeter_mm"])} if fr.get("hole_min_perimeter_mm") else {}
            tm = self.mesh(d)
            fc = sg.frame_check({k: src_mesh[k] for k in ("x0", "conn", "elem_type", "node_id")},
                                {k: tm[k] for k in ("x0", "conn", "elem_type", "node_id")}, None, cfg, h=self.h(d), **kw)
            pl = sg.placement_of(fc)
            out = {k: v for k, v in pl.items() if k in ("kind", "R", "t")}
            if out["kind"] == "frame":
                out.update(src_frame=src_frame, dst_frame=d["frame"])
            self._place[key] = out
        return self._place[key]


_RAW_NEED = ("node_id", "x0", "elem_id", "elem_type", "conn", "elem_pid", "thickness", "E", "nu", "f",
             "support_node_id", "support_dof", "u_rel")


def _version_rank(designs) -> dict:
    from esl.library import compare as cmp
    vs = cmp.sort_versions([d["version"] for d in designs])
    return {v: i for i, v in enumerate(vs)}


def _pick_designs(ctx, base_entry, max_designs, msgs=None) -> tuple[list, list]:
    """설계안 = 서로 다른 mesh_sha256(대표 항목 = 대상 → 첫 항목). 버전 자연 정렬, 기준 = base_design → 대상 → 첫째.
    상한 초과 = 기준 + 항목 수 많은 순(동률 = 정렬 순)."""
    groups: dict = {}
    for e in ctx.all_entries:
        m = e.meta.get("mesh_sha256")
        if m not in groups:
            md = e.meta.get("model") or {}
            groups[m] = {"mesh_sha256": m, "topo_sha256": e.meta.get("topo_sha256"), "entry_id": e.entry_id,
                         "version": None if md.get("version") is None else str(md.get("version")),
                         "product": md.get("product"), "n_nodes": int(md.get("n_nodes") or 0) or None,
                         "frame": e.meta["frame"], "n": 0, "is_base": False}
    vers: dict = {}
    for e in ctx.all_entries:                 # 같은 메시(= 한 설계안)에 묶인 버전들 — 두께만 다른 버전도 묶인다(한계 문장)
        v = (e.meta.get("model") or {}).get("version")
        if v is not None:
            vers.setdefault(e.meta.get("mesh_sha256"), set()).add(str(v))
    for e in ctx.entries:
        groups[e.meta.get("mesh_sha256")]["n"] += 1
    ds = list(groups.values())
    from esl.library import compare as cmp
    for d in ds:
        d["versions"] = cmp.sort_versions(vers.get(d["mesh_sha256"]) or [])
    vr = _version_rank(ds)
    ds.sort(key=lambda d: (vr.get(d["version"], len(vr)), str(d["product"]), str(d["mesh_sha256"])))
    if base_entry:
        e = ctx.by_id.get(str(base_entry))
        if e is None:
            raise EslError("BASE_DESIGN_INVALID", f"기준 설계안 {base_entry} 가 분석 항목·대상이 아님")
        bm = e.meta.get("mesh_sha256")
    elif ctx.target is not None:
        bm = ctx.target.meta.get("mesh_sha256")
    else:
        bm = ds[0]["mesh_sha256"]
    for d in ds:
        d["is_base"] = d["mesh_sha256"] == bm
    cut = []
    if len(ds) > max_designs:
        rest = sorted([d for d in ds if not d["is_base"]], key=lambda d: (-d["n"], ds.index(d)))
        keep = {id(d) for d in [x for x in ds if x["is_base"]] + rest[:max(0, max_designs - 1)]}
        cut = [d["mesh_sha256"] for d in ds if id(d) not in keep]
        ds = [d for d in ds if id(d) in keep]
    labels = design_labels(ds, msgs)
    for i, d in enumerate(ds):
        d["id"] = f"D{i + 1}"
        d["label"] = labels[i]
        if d["n_nodes"] is None:
            d["n_nodes"] = int(np.asarray(ctx.raw(ctx.by_id[d["entry_id"]])["node_id"]).size)
    ctx.designs = {d["id"]: d for d in ds}
    return ds, cut


def _pick_loads(entries, an_res, max_loads) -> tuple[list, list]:
    """하중 = 분석 항목 전부. 상한 초과 = 패턴 묶음 대표 → 최악 → Σ|f| 큰 순(결정적), 행 순서 = 입력 순서."""
    if len(entries) <= max_loads:
        return list(entries), []
    ids = [e.entry_id for e in entries]
    prio = []
    cl = an_res.get("clusters") or []
    src = ([c.get("medoid_entry") for c in cl] + [c.get("worst_entry") for c in cl]) if cl else \
        [lc.get("entry_id") for lc in an_res.get("load_cases") or []]
    for eid in src:
        if eid in ids and eid not in prio:
            prio.append(eid)
    sab = {e.entry_id: float((e.meta.get("summary") or {}).get("sum_abs_f") or 0.0) for e in entries}
    rest = sorted([i for i in ids if i not in prio], key=lambda i: (-sab[i], ids.index(i)))
    pick = set((prio + rest)[:max_loads])
    return [e for e in entries if e.entry_id in pick], [i for i in ids if i not in pick]


# ---------------------------------------------------------------- 표시 이름(라벨) — 문장·행렬·그림 제목·보고서가 같은 라벨
# 문구·구분자는 resources/lib_summary_messages.json(LOAD_LABEL*·DESIGN_LABEL*·LABEL_SRC·DROP_*) — 코드에는 키만.
def _msgs(msgs) -> dict:
    return msgs if msgs is not None else _messages()


def design_label(d: dict, multi_product: bool, msgs=None) -> str:
    """설계안 라벨 = 버전만(DESIGN_LABEL), 설계안끼리 모델 이름이 다를 때만 "모델 · 버전"(DESIGN_LABEL_MODEL).
    버전이 없으면 모델 → 메시 해시 앞 6자리."""
    m = _msgs(msgs)
    v, p = d.get("version"), d.get("product")
    if v is None:
        return str(p) if p is not None else str(d.get("mesh_sha256") or "")[:6]
    if multi_product and p is not None:
        return m["DESIGN_LABEL_MODEL"].format(product=p, version=v)
    return m["DESIGN_LABEL"].format(version=v)


def design_labels(ds, msgs=None) -> list:
    """설계안 목록 → 라벨(같은 라벨이 둘 이상이면 LABEL_SRC 로 메시 해시 앞 6자리를 괄호에)."""
    m = _msgs(msgs)
    multi = len({d.get("product") for d in ds if d.get("product") is not None}) > 1
    labs = [design_label(d, multi, m) for d in ds]
    return [m["LABEL_SRC"].format(label=x, src=str(d.get("mesh_sha256") or "")[:6]) if labs.count(x) > 1 else x
            for x, d in zip(labs, ds)]


def load_label(meta: dict, msgs=None) -> str:
    """하중 라벨 = 씬 라벨만(설계안 이름 없음): 낙하 유형 낱말(DROP_*) · Scene 번호 · orient — 같은 씬 필드
    (``compare.SCENE_KEYS`` 의 drop_type·scene·orient, 낙하 분류는 drop_class 우선). 예 "꼭지점 S3 · 146"."""
    m = _msgs(msgs)
    s = meta.get("scene") or {}
    kind = s.get("drop_class") or s.get("drop_type")
    word = m.get(f"DROP_{kind}", str(kind)) if kind else "?"
    scene = s.get("scene") if s.get("scene") is not None else "?"
    if s.get("orient"):
        return m["LOAD_LABEL_ORIENT"].format(drop=word, scene=scene, orient=s.get("orient"))
    return m["LOAD_LABEL"].format(drop=word, scene=scene)


def load_labels(loads, designs, msgs=None) -> list:
    """하중 항목 목록 → 라벨. 씬 라벨이 같은 하중이 둘 이상이면 출처(그 하중 항목의 설계안 라벨 — 버전)를 괄호로
    (LABEL_SRC, 예 "꼭지점 S3 · 146 (v073)"). 그래도 같으면(같은 버전·다른 시나리오 등) 씬 라벨 자리에 기존
    ``compare.scene_label``(시나리오·seq·round·suffix 포함), 그래도 같으면 끝에 순번(``LABEL_SEQ`` "… [2]")."""
    from esl.library import compare as cmp
    m = _msgs(msgs)
    dlab = {d["mesh_sha256"]: d["label"] for d in designs}
    multi = len({d.get("product") for d in designs if d.get("product") is not None}) > 1

    def src(e):
        if e.meta.get("mesh_sha256") in dlab:
            return dlab[e.meta.get("mesh_sha256")]
        md = e.meta.get("model") or {}
        return design_label({"version": md.get("version"), "product": md.get("product"),
                             "mesh_sha256": e.meta.get("mesh_sha256")}, multi, m)

    short = [load_label(e.meta, m) for e in loads]
    out = [m["LABEL_SRC"].format(label=x, src=src(e)) if short.count(x) > 1 else x for x, e in zip(short, loads)]
    out = [m["LABEL_SRC"].format(label=cmp.scene_label(e.meta), src=src(e)) if out.count(x) > 1 else x
           for x, e in zip(out, loads)]
    seen: dict = {}                       # 그래도 같으면(씬 키·메시까지 같은 항목) 끝에 순번(LABEL_SEQ) — 목록 순서대로 1, 2, …
    res = []
    for x in out:
        if out.count(x) > 1:
            seen[x] = seen.get(x, 0) + 1
            res.append(m["LABEL_SEQ"].format(label=x, n=seen[x]))
        else:
            res.append(x)
    return res


def _load_records(loads, designs, an_res, msgs=None) -> tuple[list, dict]:
    """하중 행 기록 + {하중 id: 씬 라벨(출처 괄호 없음)} — 후자는 낙하 그대로(own) 행 이름."""
    from esl.library import compare as cmp
    dm = {d["mesh_sha256"]: d["id"] for d in designs}
    cl = {c.get("entry_id"): c.get("cluster") for c in an_res.get("cases") or []}
    labels = load_labels(loads, designs, msgs)
    out, scene_lab = [], {}
    for e, lab in zip(loads, labels):
        q = e.meta.get("quality") or {}
        scene_lab[e.entry_id] = load_label(e.meta, msgs)
        out.append({"id": e.entry_id, "label": lab, "scene_key": "|".join(cmp.scene_key(e.meta)),
                    "design": dm.get(e.meta.get("mesh_sha256")), "verdict": q.get("verdict"),
                    "cluster": cl.get(e.entry_id),
                    "sum_abs_f": float((e.meta.get("summary") or {}).get("sum_abs_f") or 0.0),
                    "drop_class": (e.meta.get("scene") or {}).get("drop_class")
                    or (e.meta.get("scene") or {}).get("drop_type")})
    return out, scene_lab


# ---------------------------------------------------------------- 관계 판정·계획 열 함수 (§3.2)
def _t_mesh(a, b, th):
    return a.get("mesh_sha256") is not None and a.get("mesh_sha256") == b.get("mesh_sha256")


def _t_topo(a, b, th):
    return bool(a.get("topo_sha256")) and a.get("topo_sha256") == b.get("topo_sha256")


def _t_size(a, b, th):
    fa, fb = a["frame"], b["frame"]
    tol = float(th["size_tol"])
    return all(abs(float(fb[k]) / float(fa[k]) - 1.0) <= tol for k in ("L_xi", "L_eta"))


_TESTS = {"mesh_sha": _t_mesh, "topo_sha": _t_topo, "size_tol": _t_size, "always": lambda a, b, th: True}


def relation(src_meta: dict, dst_meta: dict, th: dict, plan=XPLAN) -> dict:
    """하중 항목 메시(src) ↔ 설계안 메시(dst) 관계 = 판정 순서대로 첫 일치 XPLAN 행."""
    for row in plan:
        if _TESTS[row["test"]](src_meta, dst_meta, th):
            return row
    raise EslError("CONFIG_INVALID", "xcompare.XPLAN 일치 행 없음")


def _supports_of(raw) -> list:
    return [(int(n), str(dof)) for n, dof in zip(np.asarray(raw["support_node_id"]).tolist(),
                                                  np.asarray(raw["support_dof"]).tolist())]


def _ld_raw(ctx, e, d):
    return np.asarray(ctx.raw(e)["f"], dtype=np.float64), None


def _ld_node(ctx, e, d):
    r = ctx.raw(e)
    m = ctx.mesh(d)
    nid = np.asarray(m["node_id"], dtype=np.int64)
    order = np.argsort(nid, kind="stable")
    pos = order[np.searchsorted(nid[order], np.asarray(r["node_id"], dtype=np.int64))]
    F = np.zeros((nid.size, 3))
    F[pos] = np.asarray(r["f"], dtype=np.float64)
    return F, None


def _ld_work(ctx, e, d):
    from esl.doe import load_transfer as ltm
    from esl.doe import transfer_plan as tp
    r = ctx.raw(e)
    lt = ctx.env.get("load_transfer") or {}
    if not lt:
        from esl.doe import DEFAULTS
        lt = DEFAULTS["load_transfer"]
    m = ctx.mesh(d)
    smesh = {k: r[k] for k in ltm.MESH_KEYS}
    src = ltm.src_load(e.entry_id, smesh, r["f"], e.meta.get("frame"), e.summary_for_mapping())
    pl = ctx.placement(e.meta.get("mesh_sha256"), smesh, e.meta.get("frame"), d)
    if not hasattr(ctx, "_dst") or ctx._dst[0] != d["id"]:
        ctx._dst = (d["id"], ltm.dst_mesh({k: m[k] for k in ltm.MESH_KEYS}, d["frame"], None, ctx.h(d)), {})
    plan = {"identity": {"key": "none"}, "placement": {k: v for k, v in pl.items() if k in ("kind", "R", "t")}}
    out, info = ltm.run_transfer_plan(plan, [src], ctx._dst[1], tp.method_of(lt, None, ctx.env.get("mapping")),
                                      ctx._dst[2])
    p = info["per_esl"][0]
    tr = {"far_frac": p.get("far_frac"), "dF_rel": p.get("dF_rel"), "dM_rel": p.get("dM_rel"),
          "fail_frac": p.get("fail_frac"), "placement": pl["kind"], "strategy": p.get("strategy"),
          "warnings": [w.get("code") for w in info.get("warnings") or []]}
    return np.asarray(out[0][1], dtype=np.float64), tr


def _sp_entry(ctx, e, d):
    return _supports_of(ctx.raw(e)), {"mode": "entry"}


def _sp_xfer(ctx, e, d):
    from esl.doe import compare_lt as clt
    from esl.doe import load_transfer as ltm
    r = ctx.raw(e)
    sup = _supports_of(r)
    nid = np.asarray(r["node_id"], dtype=np.int64)
    pos = {int(v): i for i, v in enumerate(nid.tolist())}
    xs = np.asarray(r["x0"], dtype=np.float64)[[pos[n] for n, _ in sup]]
    pl = ctx.placement(e.meta.get("mesh_sha256"), {k: r[k] for k in ltm.MESH_KEYS}, e.meta.get("frame"), d)
    xp, _ = ltm.place(xs, np.zeros_like(xs), pl)
    lt = ctx.env.get("load_transfer") or {}
    tol = float(lt["support_tol_mm"]) if lt.get("support_tol_mm") is not None else 2.0 * ctx.h(d)
    ref = [{"xyz": xp[i].tolist(), "dof": dof} for i, (_, dof) in enumerate(sup)]
    return clt.transfer_supports(ref, ctx.mesh(d), None, tol)


_LOAD_FN = {"raw": _ld_raw, "node": _ld_node, "work": _ld_work}
_SUP_FN = {"entry": _sp_entry, "node": _sp_entry, "xfer": _sp_xfer}


def _disp_op(ctx, a, b):
    """설계안 b 변위 → 설계안 a 노드 연산자(계획 열 disp: I = 같은 노드 ID 순열, interp = build_disp, none = None).
    반환 (S, R) | None. 쌍마다 1회."""
    key = (a["id"], b["id"])
    if key not in ctx._disp:
        from esl.doe import load_transfer as ltm
        row = relation(b, a, ctx.th)
        ma, mb = ctx.mesh(a), ctx.mesh(b)
        lt = ctx.env.get("load_transfer") or {}
        if not lt:
            from esl.doe import DEFAULTS
            lt = DEFAULTS["load_transfer"]
        if row["disp"] == "none":
            ctx._disp[key] = None
        elif row["disp"] == "I":
            S, info = ltm.build_disp(mb, ma, None, lt["work"], ctx.h(a), identity={"key": "topo"})
            ctx._disp[key] = (S, info.get("R"))
        else:
            pl = ctx.placement(b["mesh_sha256"], mb, b["frame"], a)
            S, info = ltm.build_disp(mb, ma, pl, lt["work"], ctx.h(a), identity={"key": "none"})
            ctx._disp[key] = (S, info.get("R"))
    return ctx._disp[key]


# ---------------------------------------------------------------- 설계안 풀이 (§4.1)
def _skip(code, msgs, detail=None) -> dict:
    """비운 칸 사유: text = 사용자 문구(자원 REASON_*), detail = 개발자용 원문(예외 코드·메시지 — 화면은 data 속성만)."""
    out = {"code": code, "text": msgs.get(f"REASON_{code}", code)}
    if detail:
        out["detail"] = str(detail)
    return out


def _cell0(load, d, row) -> dict:
    return {"load": load, "design": d["id"], "relation": row["relation"],
            "kind": row["kind"] if row["kind"] in KINDS else None, "C": None, "umax": None, "umax_at": None,
            "mode": None, "rel_C": None, "rel_u": None, "transfer": None, "reaction_rel": None, "skipped": None}


def _memory_ok(ctx, n_nodes) -> tuple[bool, dict | None]:
    mm = ctx.env.get("memory_margin")
    if mm is None:
        return True, None
    from esl.doe import evaluate as ev
    sv = ctx.env.get("solver") or {}
    pl = ev.parallel_limit(int(n_nodes), 1, float(mm), str(sv.get("backend", "auto")))
    av = pl.get("available_bytes")
    return (not av or pl["estimate_bytes"] <= float(av) * float(mm)), pl


def _solve_design(ctx, d, di, loads, cells, ud, grid_F, grid_M, grid_u, warns, stats, msgs, nx, ny):
    from esl.doe import eval_region as evr
    from esl.doe import evaluate as ev
    from esl.doe import stiffness_metric as smm
    from esl.library import normalize as nz
    from esl.mech import cfield as cf
    from esl.opt import modes as om
    m = ctx.mesh(d)
    x0 = m["x0"]
    fr = d["frame"]
    rows = {}
    for e in loads:
        row = relation(e.meta, d, ctx.th)
        rows[e.entry_id] = row
        cells[(e.entry_id, d["id"])] = _cell0(e.entry_id, d, row)
    ok, mem = _memory_ok(ctx, x0.shape[0])
    if not ok:
        for e in loads:
            c = cells[(e.entry_id, d["id"])]
            if rows[e.entry_id]["load"] != "none":
                c["skipped"] = _skip("XC_MEMORY", msgs, f"estimate {mem['estimate_bytes']:.0f} B > "
                                     f"available {mem.get('available_bytes')} B × memory_margin {ctx.env.get('memory_margin')}")
        warns.append({"code": "XC_MEMORY", "design": d["id"], "_v": mem["estimate_bytes"] / 1024 ** 3})
    from esl.doe import DEFAULTS as DD
    er = ctx.env.get("eval_region")
    evmask = None
    if er:
        evmask = evr.eval_mask(x0, m["conn"], m["elem_type"], er.get("mode", DD["rank"]["eval_region"]),
                               float(er.get("free_edge_mm", DD["rank"]["eval_free_edge_mm"])),
                               er.get("boxes") or DD["rank"]["eval_boxes"])
    groups: dict = {}
    Fk: dict = {}
    for e in loads:
        row = rows[e.entry_id]
        c = cells[(e.entry_id, d["id"])]
        if c["skipped"] is not None:
            continue
        if row["load"] == "none":
            c["skipped"] = _skip("XC_SIZE_MISMATCH", msgs)
            continue
        try:
            F, tr = _LOAD_FN[row["load"]](ctx, e, d)
            sup, sinfo = _SUP_FN[row["sup"]](ctx, e, d)
        except EslError as exc:
            c["skipped"] = _skip("XC_FAILED", msgs, f"{exc.code}: {exc.message}")
            continue
        if tr is not None:
            tr["support"] = sinfo.get("mode")
        c["transfer"] = tr
        Fk[e.entry_id] = F
        groups.setdefault(tuple(sup), []).append((e.entry_id, F))
    sv = ctx.env.get("solver") or _opt_defaults()["solver"]
    rw = float(ctx.env["reaction_warn"] if ctx.env.get("reaction_warn") is not None else DD["solve"]["reaction_warn"])
    k_of = {e.entry_id: i for i, e in enumerate(loads)}
    for sup, lds in groups.items():
        try:
            r = ev.evaluate(m, list(sup), lds, sv, reaction_warn=rw, keep_u=[x[0] for x in lds], eval_nodes=evmask)
        except EslError as exc:
            for eid, _ in lds:
                cells[(eid, d["id"])]["skipped"] = _skip("XC_SOLVE_FAILED", msgs, f"{exc.code}: {exc.message}")
            continue
        stats["n_factorizations"] += int(r["stats"]["n_factorizations"])
        stats["n_solves"] += int(r["stats"]["n_solves"])
        for w in r["warnings"]:
            warns.append({"code": w.get("code"), "design": d["id"], "load": w.get("entry_id"), "_v": w.get("ratio")})
        for p in r["per_esl"]:
            eid = p["entry_id"]
            c = cells[(eid, d["id"])]
            u = np.asarray(r["u"][eid], dtype=np.float64)
            pin = cf.umax_pin(u, evmask)
            xi = eta = None
            if pin["index"] is not None:
                loc = nz.local_coords(fr, x0[pin["index"]])[0]
                xi, eta = float(loc[0]), float(loc[1])
            u_def = smm.remove_rigid(x0, u)[:, :3]
            mc = ctx.env.get("mode") or _mode_defaults()
            try:
                cl = om.classify(x0, m["conn"], m["elem_type"], u_def, fr, mc)
                mt = cl.get("metrics") or {}
                mode = {"bend": mt.get("bend"), "twist": mt.get("twist"), "dent": mt.get("resid"),
                        "name": cl.get("mode")}
            except EslError:
                mode = {"bend": None, "twist": None, "dent": None, "name": None}
            k = k_of[eid]
            gs = nz.grid_summary(x0, Fk[eid], nx, ny, fr, top_n=1)
            grid_F[k, di] = gs["cell_F_loc"]
            grid_M[k, di] = gs["cell_M_loc"]
            grid_u[k, di] = pattern.cell_mean(fr, x0, np.linalg.norm(u_def, axis=1), nx, ny)
            ud[(eid, d["id"])] = u_def
            zk = None if xi is None else "ZONE_" + pattern.zone(xi, eta)
            mode["label"] = msgs.get("MODE_" + (mode["name"] or "none"))
            c.update(C=float(p["C"]), umax=float(p["umax_ev"] if "umax_ev" in p else p["umax"]),
                     umax_at=None if xi is None else {"xi": xi, "eta": eta, "zone": zk, "zone_label": msgs.get(zk)},
                     mode=mode, reaction_rel=float(p.get("reaction_rel") or 0.0))
    if hasattr(ctx, "_dst"):
        del ctx._dst


def _opt_defaults() -> dict:
    from esl.opt import DEFAULTS
    return DEFAULTS


def _mode_defaults() -> dict:
    return _opt_defaults()["mode"]


# ---------------------------------------------------------------- 행렬 지표 (§4.1·§4.3)
def _ok(c) -> bool:
    return c is not None and c.get("skipped") is None and c.get("C") is not None


def _ratio(a, b):
    return None if a is None or b is None or float(b) == 0.0 else float(a) / float(b) - 1.0


def _rel_to_base(cells, lid, order, base):
    for k in lid:
        b = cells.get((k, base))
        for dd in order:
            c = cells[(k, dd)]
            if _ok(c) and _ok(b):
                c["rel_C"] = _ratio(c["C"], b["C"])
                c["rel_u"] = _ratio(c["umax"], b["umax"])


def _rows(cells, lid, order) -> list:
    out = []
    for k in lid:
        cs = [cells[(k, dd)] for dd in order if _ok(cells[(k, dd)])]
        cs_c = sorted(cs, key=lambda c: (c["C"], order.index(c["design"])))
        cs_u = sorted(cs, key=lambda c: (c["umax"], order.index(c["design"])))
        out.append({"load": k, "order": [c["design"] for c in cs_c], "best": cs_c[0]["design"] if cs_c else None,
                    "best_u": cs_u[0]["design"] if cs_u else None})
    return out


def _cols(cells, lid, order, base) -> list:
    out = []
    for dd in order:
        cs = [cells[(k, dd)] for k in lid if _ok(cells[(k, dd)])]
        if not cs:
            out.append({"design": dd, "worst_load": None, "worst_load_u": None, "C_worst": None, "umax_worst": None,
                        "rel_C_worst": None, "rel_u_worst": None})
            continue
        wc, wu = cs[0], cs[0]
        for c in cs[1:]:                    # evaluate.worst 와 같은 규칙(최대, 동률 = 앞)
            if c["C"] > wc["C"]:
                wc = c
            if c["umax"] > wu["umax"]:
                wu = c
        out.append({"design": dd, "worst_load": wc["load"], "worst_load_u": wu["load"], "C_worst": wc["C"],
                    "umax_worst": wu["umax"], "rel_C_worst": None, "rel_u_worst": None})
    b = next((c for c in out if c["design"] == base), None)
    for c in out:
        if b is not None and c["C_worst"] is not None:
            c["rel_C_worst"] = _ratio(c["C_worst"], b["C_worst"])
            c["rel_u_worst"] = _ratio(c["umax_worst"], b["umax_worst"])
    return out


def _cell_labels(cells, lrecs, designs, scene_lab, msgs) -> None:
    """칸 라벨(그림 제목·툴팁 — 화면·보고서 같은 글자) = CELL_LABEL "하중 × 설계안". 하중 라벨이 이미 그 설계안(출처 괄호)을
    말하면(자기 설계안 칸 + 출처 괄호 붙은 라벨) 하중 라벨만."""
    dl = {d["id"]: d["label"] for d in designs}
    for L in lrecs:
        for d in designs:
            c = cells.get((L["id"], d["id"]))
            if c is None:
                continue
            named = L["design"] == d["id"] and L["label"] != scene_lab.get(L["id"], L["label"])
            c["label"] = L["label"] if named else msgs["CELL_LABEL"].format(load=L["label"], design=dl[d["id"]])


def _warning_texts(warns, cells, lrecs, designs, msgs) -> None:
    """경고 목록 글자(§7.4 — 화면·보고서에 원시 코드 대신): 자원 ``WARN_<code>``(없으면 ``WARN_OTHER``)를 칸·하중·설계안 라벨로
    채운다. 코드는 ``code`` 키 그대로, 원문(예외 메시지)은 ``detail``. 임시 값 ``_v`` 는 지움."""
    dl = {d["id"]: d["label"] for d in designs}
    ll = {L["id"]: L["label"] for L in lrecs}
    for w in warns:
        v = w.pop("_v", None)
        extra = w.pop("_s", None) or {}                     # v0.25.4 격자 지그 경고 자리 값(jig_grid.force_slots·shift_slots)
        code = w.get("code") or ""
        c = cells.get((w.get("load"), w.get("design"))) or {}
        slots = {"cell": c.get("label") or ll.get(w.get("load")) or dl.get(w.get("design"), ""),
                 "load": ll.get(w.get("load"), ""), "design": dl.get(w.get("design"), ""),
                 "v": "" if v is None else f"{float(v):.3g}", "gb": "" if v is None else f"{float(v):.3g}", **extra}
        key = f"WARN_{code}" if f"WARN_{code}" in msgs else "WARN_OTHER"
        w["text"] = narrate.fill(msgs, key, **{k: slots[k] for k in narrate.SLOTS[key]})
        if key == "WARN_OTHER" and code:
            w.setdefault("detail", code)


def _mapping_warnings(lrecs, an_res, th) -> list:
    """분석 매핑(대상 메시 위 셀 합력·합모멘트 보존, esl_p2_library §3) 상대오차 > ``mapping_cons_warn`` 인 하중 →
    경고 {code MAPPING_CONSERVATION, load, text}(S-TRUST 가 "조심" 문장으로). 자기 메시 항목(매핑 없음)은 제외."""
    lim = float(th["mapping_cons_warn"])
    cons = {c.get("entry_id"): (c.get("mapping") or {}).get("conservation_rel_max") for c in an_res.get("cases") or []}
    out = []
    for L in lrecs:
        v = cons.get(L["id"])
        if v is not None and float(v) > lim:
            out.append({"code": "MAPPING_CONSERVATION", "load": L["id"], "_v": float(v)})
    return out


def _own(cells, lrecs, order, base, scene_lab=None) -> list:
    """낙하 그대로(§4.3): 같은 씬 키의 self 칸이 설계안 2개 이상 → 행. a = 기준(없으면 앞), b = |rel_u| 최대."""
    by: dict = {}
    for L in lrecs:
        c = cells.get((L["id"], L["design"])) if L["design"] else None
        if c is None or not _ok(c) or c["kind"] != "own":
            continue
        g = by.setdefault(L["scene_key"], {})
        g.setdefault(L["design"], (L, c))               # 같은 설계안에 같은 키가 여럿이면 첫 항목
    out = []
    for key, g in by.items():
        if len(g) < 2:
            continue
        ds = sorted(g, key=order.index)
        a = base if base in g else ds[0]
        La, ca = g[a]
        best, bd = None, None
        for dd in ds:
            if dd == a:
                continue
            r = _ratio(g[dd][1]["umax"], ca["umax"])
            if r is not None and (bd is None or abs(r) > abs(bd) + 1e-15):
                best, bd = dd, r
        if best is None:
            continue
        cb = g[best][1]
        out.append({"scene_key": key, "label": (scene_lab or {}).get(La["id"], La["label"]),
                    "cells": [{"design": dd, "load": g[dd][0]["id"], "umax": g[dd][1]["umax"], "C": g[dd][1]["C"]}
                              for dd in ds],
                    "a": a, "b": best, "rel_u": bd, "rel_C": _ratio(cb["C"], ca["C"])})
    return out


# ---------------------------------------------------------------- 등가하중·변형 모드 비교 (§5)
def _verdict3(v, hi, lo):
    if v is None:
        return None
    return "same" if v >= float(hi) else ("similar" if v >= float(lo) else "diff")


def _pairs_load(ctx, loads, lrecs, designs, base, cells, ud, grid_F, grid_M, th, feat_of=None, skip=()) -> list:
    from esl.mech import bforce
    di = [d["id"] for d in designs].index(base)
    fb = ctx.designs[base]["frame"]
    nx, ny = grid_F.shape[2], grid_F.shape[3]
    Lc = pattern.cell_size(fb["L_xi"], fb["L_eta"], nx, ny)
    feats, Fc = [], []
    for k, e in enumerate(loads):
        c = cells[(e.entry_id, base)]
        if _ok(c):
            feats.append(pattern.cell_feature(grid_F[k, di], grid_M[k, di], Lc))
            Fc.append(grid_F[k, di])
        else:                                            # 기준에 올릴 수 없는 하중 = 항목 자기 격자 특징
            fe = e if feat_of is None else feat_of(e)    # v0.25.4 지그 출처 = 지그 하중으로 만든 항목 격자 요약(§4.3)
            feats.append(pattern.feature(fe))
            Fc.append(np.asarray(fe.summary["cell_F_loc"], dtype=np.float64))
    frac = float(th["conc_cell_frac"])
    cen = [pattern.load_center(F) for F in Fc]
    con = [pattern.concentration(F, frac) for F in Fc]
    out = []
    for i in range(len(loads)):
        for j in range(i + 1, len(loads)):
            a, b = lrecs[i], lrecs[j]
            if a["id"] in skip or b["id"] in skip:           # v0.25.4 지그 자료 없는 하중 = 쌍 비교에서 뺌(§5)
                continue
            ca, cb = cells[(a["id"], base)], cells[(b["id"], base)]
            mac = bforce.mac(ud[(a["id"], base)], ud[(b["id"], base)]) if _ok(ca) and _ok(cb) else None
            cs = pattern.cos(feats[i], feats[j])
            sh = None if cen[i] is None or cen[j] is None else [cen[j][0] - cen[i][0], cen[j][1] - cen[i][1]]
            out.append({"a": a["id"], "b": b["id"], "cos": cs,
                        "force_ratio": None if not a["sum_abs_f"] else b["sum_abs_f"] / a["sum_abs_f"],
                        "center_a": None if cen[i] is None else list(cen[i]),
                        "center_b": None if cen[j] is None else list(cen[j]), "shift": sh,
                        "conc_a": con[i], "conc_b": con[j], "mac": mac,
                        "cluster_same": a["cluster"] is not None and a["cluster"] == b["cluster"],
                        "same_scene": a["scene_key"] == b["scene_key"],
                        "verdict": {"pattern": _verdict3(cs, th["cos_min"], th["cos_diff"]),
                                    "mode": _verdict3(mac, th["mac_same"], th["mac_diff"])}})
    return out


def _pairs_design(ctx, lid, designs, cells, ud, th, warns, msgs) -> list:
    from esl.doe import stiffness_metric as smm
    from esl.mech import bforce
    out = []
    for k in lid:
        for i in range(len(designs)):
            for j in range(i + 1, len(designs)):
                a, b = designs[i], designs[j]
                ca, cb = cells[(k, a["id"])], cells[(k, b["id"])]
                if not (_ok(ca) and _ok(cb)):
                    continue
                mac = None
                try:
                    op = _disp_op(ctx, a, b)
                except EslError as exc:
                    op = None
                    if not any(w.get("code") == "XC_DISP_FAILED" and w.get("design") == b["id"] for w in warns):
                        warns.append({"code": "XC_DISP_FAILED", "design": b["id"], "detail": f"{exc.code}: {exc.message}"})
                if op is not None:
                    S, R = op
                    ub = smm.apply_disp(S, ud[(k, b["id"])], R)
                    mac = bforce.mac(ud[(k, a["id"])], ub)
                ma, mb = ca.get("mode") or {}, cb.get("mode") or {}
                md = {x: (None if ma.get(x) is None or mb.get(x) is None else float(mb[x]) - float(ma[x]))
                      for x in ("bend", "twist", "dent")}
                pa, pb = ca.get("umax_at"), cb.get("umax_at")
                us = None if not pa or not pb else float(np.hypot(pb["xi"] - pa["xi"], pb["eta"] - pa["eta"]))
                out.append({"load": k, "a": a["id"], "b": b["id"], "mac": mac, "mode_delta": md, "umax_shift": us,
                            "verdict": {"mode": _verdict3(mac, th["mac_same"], th["mac_diff"])}})
    return out


# ---------------------------------------------------------------- 그림 자료 (API ``/xcompare/fields`` 용)
def fields(doc: dict, arrays: dict, cells, max_cells: int | None = None) -> dict:
    """요청 칸 [(load, design)] → {grid{nx, ny}, range{F, u}, cells[{load, design, F_n, F_xi, F_eta, u, pin{xi, eta},
    outline}]}. range = 요청 칸 공통(F = max|F_n|, u = max u). 없는 칸 = EslError XC_NOT_AVAILABLE(404), 상한 초과 =
    INPUT_INVALID(422)."""
    cells = [(str(a), str(b)) for a, b in cells]
    th = doc.get("thresholds") or {}
    lim = int(max_cells if max_cells is not None else th.get("pair_fields_max", thresholds_of(None)["pair_fields_max"]))
    if len(cells) > lim:
        raise EslError("INPUT_INVALID", f"칸 {len(cells)}개 > pair_fields_max {lim}")
    lid = [str(x) for x in np.asarray(arrays["load_id"]).tolist()]
    did = [str(x) for x in np.asarray(arrays["design_id"]).tolist()]
    GF = np.asarray(arrays["grid_F"], dtype=np.float64)
    Gu = np.asarray(arrays["grid_u"], dtype=np.float64)
    by = {(c["load"], c["design"]): c for c in doc.get("cells") or []}
    out, fmax, umax = [], 0.0, 0.0
    for ld, dd in cells:
        if ld not in lid or dd not in did or (ld, dd) not in by:
            raise EslError("XC_NOT_AVAILABLE", f"칸 {ld}:{dd} 없음")
        k, d = lid.index(ld), did.index(dd)
        F, u = GF[k, d], Gu[k, d]
        fmax = max(fmax, float(np.abs(F[..., 2]).max()) if F.size else 0.0)
        umax = max(umax, float(u.max()) if u.size else 0.0)
        at = by[(ld, dd)].get("umax_at") or {}
        ol = arrays.get(OUTLINE_PREFIX + dd)
        out.append({"load": ld, "design": dd, "F_n": F[..., 2].tolist(), "F_xi": F[..., 0].tolist(),
                    "F_eta": F[..., 1].tolist(), "u": u.tolist(),
                    "pin": None if at.get("xi") is None else {"xi": at["xi"], "eta": at["eta"]},
                    "outline": [] if ol is None else np.asarray(ol).tolist()})
    nx, ny = (int(GF.shape[2]), int(GF.shape[3])) if GF.ndim == 5 else (0, 0)
    return U.jsonable({"grid": {"nx": nx, "ny": ny}, "range": {"F": fmax, "u": umax}, "cells": out})


# ---------------------------------------------------------------- 출처 색인 (§6.1·§6.2·§6.3)
def _base_filled(doc: dict) -> bool:
    """기준 설계안 열에 채운 칸이 1개 이상인가(기본 출처 규칙 §6.2)."""
    b = doc.get("base_design")
    return any(_ok(c) for c in doc.get("cells") or [] if c.get("design") == b)


def _rebuild_summary(doc: dict, msgs: dict, th: dict) -> None:
    """문서 문장 다시 만들기(같은 순수 함수 narrate.build — 출처 일치 판정을 넣은 뒤)."""
    srow = SOURCES.get(doc.get("source")) or {}
    doc["summary"] = U.jsonable(narrate.build(doc, msgs, {**th, "length_unit": (doc.get("inputs") or {}).get("length_unit"),
                                                          "limit_code": srow.get("limit"), "full_source": FULL_SOURCE}))


def finish_sources(docs: dict, order: list, default: str, msgs: dict, th: dict) -> dict:
    """출처 문서들(키 → 문서, 전 노드 포함) → 색인(stats 제외 — 호출자가 채움). 기본 출처 = order 에서 status ok 이고 기준 열에 채운
    칸이 있는 첫 출처(없으면 전 노드). 일치 판정 = (실제 기본 a, 다른 ok 출처 b) 마다 ``narrate.agree``. S-SRC 문장(한 곳):
    기본 ≠ 실제 = SRC_FALLBACK, 아니면 (a, 주 비교 b — a 가 지그면 전 노드, 전 노드면 설정 순 첫 ok 지그) 판정. ok 인 지그 문서에는
    그 출처가 든 판정을 ``source_compare`` 로 넣고 문장을 다시 만든다(실제 기본 문서의 S-SRC = 색인 문장). 전 노드 문서는 건드리지 않음."""
    sig = float(th["sig_pct"])
    eff = next((k for k in order if k in docs and docs[k].get("status") == "ok" and _base_filled(docs[k])), FULL_SOURCE)
    oks = [k for k in order if k in docs and docs[k].get("status") == "ok"]
    others = [k for k in oks if k != eff]
    main_b = FULL_SOURCE if eff != FULL_SOURCE and FULL_SOURCE in others else (others[0] if others else None)
    agree = [narrate.agree(docs[eff], docs[b], sig) for b in others] if eff in docs else []
    full = docs.get(FULL_SOURCE) or {}
    if default != eff:
        why = (docs.get(default) or {}).get("reason") or {}
        sc_main = {"a": default, "b": eff, "verdict": "fallback", "why": why.get("text") or why.get("code") or ""}
    else:
        sc_main = next((x for x in agree if x["b"] == main_b), None)
    sentence = narrate.src_sentence(sc_main, full.get("designs") or (docs.get(eff) or {}).get("designs"), msgs)
    for k, d in docs.items():
        if k == FULL_SOURCE or d.get("status") != "ok":
            continue
        sc = (sc_main if k == eff and default == eff else
              next((x for x in agree if x["b"] == k), None) or (narrate.agree(d, full, sig) if full.get("status") == "ok"
                                                                 else None))
        if sc is not None and sc.get("verdict") != "fallback":
            d["source_compare"] = {kk: sc.get(kk) for kk in AGREE_KEYS}
        _rebuild_summary(d, msgs, th)
    items = []
    for k in order:
        d = docs.get(k) or {}
        jn, zn = file_names(k)
        rs = d.get("reason")
        cells = d.get("cells") or []
        items.append({"key": k, "label": msgs.get(f"SRC_{k}", k), "short": msgs.get(f"SRC_{k}", k),
                      "status": d.get("status") or "skipped",
                      "reason": None if not rs else {"code": rs.get("code"), "text": rs.get("text")},
                      "file": jn, "npz": zn if d.get("status") == "ok" else None, "n_loads": len(d.get("loads") or []),
                      "n_loads_ok": sum(1 for x in d.get("loads") or [] if (x.get("jig") or {}).get("status", "ok") == "ok"),
                      "n_cells_ok": sum(1 for c in cells if _ok(c)),
                      "n_cells_ref": sum(1 for c in cells if _ok(c) and (c.get("jig_map") or {}).get("ref"))})
    return U.jsonable({"schema": SOURCES_SCHEMA, "created_at": U.utcnow(), "default": default, "effective": eff,
                       "order": list(order), "items": items,
                       "agree": [{kk: x.get(kk) for kk in AGREE_KEYS} for x in agree],
                       "sentence": sentence, "stats": {"seconds": 0.0, "n_factorizations": 0}})


# ---------------------------------------------------------------- 지그 출처 (§4 — 새 식 0)
def run_source(key: str, full_doc: dict, entries, target, opts: dict | None, env: dict | None) -> tuple[dict, dict]:
    """지그 출처 문서 1개 → (doc, arrays). 전 노드 문서가 고른 하중·설계안·기준·메모리 판정을 그대로 쓴다(§9.3). 칸 계산 = 계획
    열(SOURCES.solve·load·method, XPLAN.jig)로 고른 공용 함수(새 식 0 — jig_bc.factorize·respond·per_esl_C, jig_grid.run_group).
    문장은 출처 일치 판정 없이 만든다(``finish_sources`` 가 판정을 넣고 다시). opts = run 의 opts + {"jig": {max_factorizations}}.
    env = run 의 env + {"jig": 스터디 rank.jig 경계 값, "jig_grid": 스터디 rank.jig_grid 블록}(``cli.xcompare_env``)."""
    t0 = time.monotonic()
    check_plan()
    srow = SOURCES.get(key) or {}
    if srow.get("solve") != "jig" or srow.get("state") not in ("on", "opt"):
        raise EslError("XC_SOURCE_UNAVAILABLE", f"하중 출처 {key!r} 는 지그 출처가 아님")
    from esl.doe import jig_grid as jgm
    from esl.library import settings as st
    o = dict(opts or {})
    env = dict(env or {})
    th = thresholds_of(o.get("thresholds"))
    jbud = {**st.XCOMPARE_SRC_DEFAULTS["jig"], **(o.get("jig") or {})}
    msgs = env.get("messages") or _messages()
    progress = env.get("progress") or (lambda _s: None)
    entries = list(entries)
    if not entries:
        raise EslError("INPUT_INVALID", "비교할 하중(항목)이 없음")
    ctx = _Ctx(entries, target, env, th)
    designs, cut_designs = _pick_designs(ctx, o.get("base_design"), int(th["max_designs"]), msgs)
    loads, cut_loads = _pick_loads(entries, o.get("analysis") or {}, int(th["max_loads"]))
    if [d["mesh_sha256"] for d in designs] != list((full_doc.get("inputs") or {}).get("mesh_sha256") or []) or \
            [e.entry_id for e in loads] != [x["id"] for x in full_doc.get("loads") or []]:
        raise EslError("OUTPUT_INCONSISTENT", "지그 출처 하중·설계안이 전 노드 문서와 다름(같은 행·열이어야 함)")
    base = full_doc["base_design"]
    lrecs, scene_lab = _load_records(loads, designs, o.get("analysis") or {}, msgs)
    g = o.get("grid") or (ctx.design_entry(base).meta.get("grid") or {})
    nx, ny = int(g["nx"]), int(g["ny"])
    K, D = len(loads), len(designs)
    jenv = _jig_env(env)
    # ---- 1. 하중마다 Case 지그 하중·경계(§4.1 — source_load.find 읽기 전용, 받는 조건 그대로)
    found, ljig = {}, {}
    for e in loads:
        ljig[e.entry_id], fd = _jig_find(key, e, ctx, msgs)
        if fd is not None:
            found[e.entry_id] = fd
    items = [{"entry_id": e.entry_id, "raw": ctx.raw(e), "frame": e.meta["frame"],
              "found": {key: {"doc": found[e.entry_id]["doc"], "f": found[e.entry_id]["f"], "bc": found[e.entry_id]["bc_idx"]}}}
             for e in loads if e.entry_id in found]
    groups, dropped = jgm.source_groups(items, [srow["method"]])
    for eid, _m, why in dropped:                              # 같은 묶음 sp_k 불일치 = 그 하중만 비움(§5)
        found.pop(eid, None)
        ljig[eid] = _jig_missing("JIG_SPRING_MISMATCH", why, key, msgs)
    gid = {eid: gi for gi, gr in enumerate(groups) for eid in gr["eids"]}
    if not found:                                             # 모든 하중이 지그 자료 없음 → 문서 skipped(§5)
        first = next(iter(ljig.values()), {})
        return empty_doc("skipped", "XC_JIG_NO_SOURCE", f"{msgs['REASON_XC_JIG_NO_SOURCE']}: {first.get('reason') or ''}"
                         .rstrip(": "), thresholds=th, entry_ids=[e.entry_id for e in entries], base_design=base,
                         source=key), None
    for L in lrecs:
        L["jig"] = ljig[L["id"]]
        if L["id"] in found:
            L["sum_abs_f"] = float(np.linalg.norm(found[L["id"]]["f"], axis=1).sum())
    # ---- 2. 칸 관계 · 메모리(전 노드 판정 그대로) · 분해 예산(§9.3)
    rel = {(e.entry_id, d["id"]): relation(e.meta, d, th) for e in loads for d in designs}
    mem_bad = {c["design"]: c["skipped"] for c in full_doc.get("cells") or []
               if (c.get("skipped") or {}).get("code") == "XC_MEMORY"}
    allowed, over = _jig_budget(designs, base, groups, rel, mem_bad, int(jbud["max_factorizations"]))
    # ---- 3. 설계안마다 풀이(분해 = 원천 묶음마다 1, 차례로 — 분해를 놓고 다음)
    grid_F = np.zeros((K, D, nx, ny, 3))
    grid_M = np.zeros((K, D, nx, ny, 3))
    grid_u = np.zeros((K, D, nx, ny))
    cells: dict = {}
    ud: dict = {}
    warns: list = []
    stats = {"n_factorizations": 0, "n_solves": 0}
    k_of = {e.entry_id: i for i, e in enumerate(loads)}
    for di, d in enumerate(designs):
        progress(f"설계안 {di + 1}/{D} — {d['label']}")
        todo: dict = {}
        for e in loads:
            eid = e.entry_id
            row = rel[(eid, d["id"])]
            c = _cell0(eid, d, row)
            c["jig"] = None
            cells[(eid, d["id"])] = c
            if d["id"] in mem_bad and row["load"] != "none":
                c["skipped"] = dict(mem_bad[d["id"]])
            elif row["jig"] == "none":
                c["skipped"] = _skip("XC_SIZE_MISMATCH", msgs)
            elif eid not in found:
                c["skipped"] = {"code": "XC_JIG_NO_SOURCE", "text": ljig[eid]["reason"] or msgs["REASON_XC_JIG_NO_SOURCE"],
                                "detail": ljig[eid]["code"]}
            elif (d["id"], gid[eid]) not in allowed:
                c["skipped"] = _skip("XC_JIG_BUDGET", msgs)
            else:
                todo.setdefault(gid[eid], []).append(eid)
        m = ctx.mesh(d)
        evmask = _ev_mask_of(ctx, m)
        for gi, eids in todo.items():
            col = rel[(eids[0], d["id"])]["jig"]
            try:
                res = _JIG_FN[col](ctx, d, groups[gi], eids, found, jenv, srow, evmask, stats)
            except EslError as exc:
                for eid in eids:
                    cells[(eid, d["id"])]["skipped"] = _skip("XC_JIG_FAILED", msgs, f"{exc.code}: {exc.message}")
                continue
            for eid in eids:
                c = cells[(eid, d["id"])]
                r = res.get(eid)
                if r is None or r.get("err"):
                    c["skipped"] = _skip("XC_JIG_FAILED", msgs, (r or {}).get("err") or "JIG_DESIGN_FAILED")
                    continue
                _jig_cell(ctx, c, d, di, k_of[eid], r, evmask, grid_F, grid_M, grid_u, ud, msgs, nx, ny)
                for w in r.get("warns") or []:
                    warns.append({**w, "load": eid, "design": d["id"]})
        if hasattr(ctx, "_dst"):
            del ctx._dst
    # ---- 4. 지표(§4.3): C = per_esl_C(기준 = 같은 행의 기준 설계안 칸, 비면 첫 채운 칸) → LA2 식 그대로
    order = [d["id"] for d in designs]
    lid = [e.entry_id for e in loads]
    _jig_ref_C(cells, lid, order, base)
    _rel_to_base(cells, lid, order, base)
    rows = _rows(cells, lid, order)
    cols = _cols(cells, lid, order, base)
    own = _own(cells, lrecs, order, base, scene_lab)
    miss = {eid for eid in lid if eid not in found}
    feat = _jig_feat(ctx, found, nx, ny)
    pairs_load = _pairs_load(ctx, loads, lrecs, designs, base, cells, ud, grid_F, grid_M, th, feat_of=feat, skip=miss)
    pairs_design = _pairs_design(ctx, lid, designs, cells, ud, th, warns, msgs)
    _cell_labels(cells, lrecs, designs, scene_lab, msgs)
    _warning_texts(warns, cells, lrecs, designs, msgs)
    warns += [dict(w) for w in full_doc.get("warnings") or [] if w.get("code") == "XC_MEMORY"]   # 메모리 판정 = 전 노드 그대로
    units = _units(ctx, env)
    jg = jenv["grid"]
    doc = {"schema": SCHEMA, "created_at": U.utcnow(), "status": "ok", "reason": None, "source": key, "base_design": base,
           "inputs": {"entry_ids": [e.entry_id for e in entries], "mesh_sha256": [d["mesh_sha256"] for d in designs],
                      "cfg_sha256": _cfg_sha(th, _env_of(env, srow)), "units_label": units,
                      "length_unit": narrate.length_unit(units, _length_units()),
                      "force_unit": narrate.force_unit(units, _force_units()),
                      "jig": {"cell_mm": float(jg["cell_mm"]), "tie_force": jg.get("tie_force"), "methods": [srow["method"]]}},
           "designs": [{k: d[k] for k in DESIGN_KEYS} | {"is_base": d["is_base"], "versions": d["versions"]}
                       for d in designs],
           "loads": lrecs, "cells": [cells[(k, dd)] for k in lid for dd in order],
           "rows": rows, "cols": cols, "own": own, "pairs_load": pairs_load, "pairs_design": pairs_design,
           "summary": {"sentences": [], "limit": None}, "thresholds": th,
           "cut": {"loads": cut_loads, "designs": cut_designs},
           "stats": {**stats, "seconds": 0.0, "n_groups": len(groups), "n_budget_cut": len(over)}, "warnings": warns}
    doc = U.jsonable(doc)
    _rebuild_summary(doc, msgs, th)
    doc["stats"]["seconds"] = round(time.monotonic() - t0, 3)
    arrays = {"grid_F": grid_F, "grid_u": grid_u, "load_id": np.array(lid, dtype=str),
              "design_id": np.array(order, dtype=str)}
    for d in designs:
        m = ctx.mesh(d)
        arrays[OUTLINE_PREFIX + d["id"]] = _an().boundary_outline(m["x0"], m["conn"], m["elem_type"], d["frame"])
    return doc, arrays


def _jig_env(env: dict) -> dict:
    """지그 env(§9.1 — 스터디 설정 그대로 받은 값) → {jig: 경계 값, grid: 격자 설정(강제 부여 블록 검증 · conv_mm 실수)}. 없으면 코어
    기본값(esl.doe DEFAULTS rank.jig·rank.jig_grid — 새 스냅샷과 같은 채움)."""
    import copy

    from esl.doe import DEFAULTS as DD
    from esl.doe import check_tie_force
    jg = {**copy.deepcopy(DD["rank"]["jig_grid"]), **copy.deepcopy(env.get("jig_grid") or {})}
    if jg.get("tie_force") is not None:
        jg["tie_force"] = check_tie_force(jg["tie_force"], "xcompare env jig_grid.tie_force")
    jg["conv_mm"] = [float(x) for x in jg.get("conv_mm") or []]
    return {"jig": {**DD["rank"]["jig"], **(env.get("jig") or {})}, "grid": jg}


def _ev_mask_of(ctx, m):
    from esl.doe import DEFAULTS as DD
    from esl.doe import eval_region as evr
    er = ctx.env.get("eval_region")
    if not er:
        return None
    return evr.eval_mask(m["x0"], m["conn"], m["elem_type"], er.get("mode", DD["rank"]["eval_region"]),
                         float(er.get("free_edge_mm", DD["rank"]["eval_free_edge_mm"])),
                         er.get("boxes") or DD["rank"]["eval_boxes"])


def _jig_missing(code: str, detail: str, key: str, msgs: dict) -> dict:
    src = msgs.get(f"SRC_{key}", key)
    text = narrate.fill(msgs, "REASON_JIG_NOT_FOUND", src=src) if code.endswith("_NOT_FOUND") else \
        narrate.fill(msgs, "REASON_JIG_OTHER", src=src, why=code)
    return {"status": "missing", "code": code, "reason": text, "fit_mac": None, "recon_mac": None, "umax_err": None,
            "warnings": [], "npz_sha256": None}


def _jig_find(key: str, e, ctx, msgs: dict) -> tuple[dict, dict | None]:
    """하중 1개 → (loads[].jig 행, 찾은 자료 {f (항목 노드 순), bc_ids, bc_idx, doc} | None). 받는 조건 = source_load.find 그대로."""
    from esl.doe import jig_grid as jgm
    from esl.library import source_load as srcl
    raw = ctx.raw(e)
    try:
        if "u_rel" not in raw:
            raise EslError("JIG_NO_DATA", "항목 raw 에 u_rel 없음")
        d, jd, f, bc, why = srcl.find(key, e.meta, raw)
        if f is None or bc is None or jd is None:
            return _jig_missing(str(why).split(":", 1)[0] or "JIG_NOT_FOUND", why, key, msgs), None
        bci = jgm.index_bc(bc, raw["node_id"], f"Case {key}")
    except EslError as exc:
        return _jig_missing(exc.code, f"{exc.code}: {exc.message}", key, msgs), None
    zn = srcl.row(key)["npz"]
    row = {"status": "ok", "code": None, "reason": None, "fit_mac": (jd.get("fit") or {}).get("mac"),
           "recon_mac": (jd.get("recon") or {}).get("mac"), "umax_err": (jd.get("recon") or {}).get("umax_err"),
           "warnings": [str(w) for w in jd.get("warnings") or []], "npz_sha256": U.sha256_file(os.path.join(d, zn))}
    return row, {"f": np.asarray(f, dtype=np.float64), "bc_ids": bc, "bc_idx": bci, "doc": jd}


def _jig_budget(designs, base, groups, rel, mem_bad, cap: int) -> tuple[set, list]:
    """분해 예산(§9.3): (설계안, 원천 묶음) 쌍을 ① 기준 설계안 × 묶음(하중 많은 순, 동률 = 묶음 번호) ② 각 설계안의 자기 묶음(self —
    설계안 순) ③ 나머지(설계안 순 · 하중 많은 순 · 묶음 번호) 순서로 cap 개까지. 풀 칸이 없는 쌍(크기 다름·메모리)은 세지 않음. 결정적.
    반환 (허용 쌍 집합, 넘친 쌍 목록)."""
    def live(did, gi):
        return did not in mem_bad and any(rel[(eid, did)]["jig"] != "none" for eid in groups[gi]["eids"])

    by_n = sorted(range(len(groups)), key=lambda gi: (-len(groups[gi]["eids"]), gi))
    seq = [(base, gi) for gi in by_n]
    for d in designs:
        seq += [(d["id"], gi) for gi in range(len(groups)) if rel[(groups[gi]["eids"][0], d["id"])]["jig"] == "case"]
    for d in designs:
        seq += [(d["id"], gi) for gi in by_n]
    out, seen = [], set()
    for p in seq:
        if p not in seen and live(*p):
            seen.add(p)
            out.append(p)
    return set(out[:max(0, cap)]), out[max(0, cap):]


def _jig_sm(ctx, m):
    """지그 쉘 모델 — 스터디 ``stages._jig_sm`` 과 같은 생성 인자(같은 메시면 같은 K)."""
    from esl.doe import jig as jg
    cfg = ctx.env.get("solver") or _opt_defaults()["solver"]
    return jg.ShellModel(m["x0"], m["conn"], m["elem_type"], m["thickness"], m["E"], m["nu"],
                         drill_factor=float(cfg.get("drill_factor", 1e-4)), backend=str(cfg.get("backend", "auto")),
                         **jg.solver_check_kwargs(cfg))


def _jig_ids(ctx, d, grp, eids, found, jenv, srow, evmask, stats) -> dict:
    """XPLAN.jig = case · node(§4.2): Case 지그 경계·하중을 노드 ID 로 설계안 인덱스에 옮겨(방향·g·k·F 고정) 구속 패턴마다 분해 1회
    (``jig_bc.factorize``) → 하중마다 ``jig_bc.respond``. Case 재현 풀이·스터디 같은 메시 지그와 같은 호출."""
    from esl.mech import jig_bc
    m = ctx.mesh(d)
    nid = np.asarray(m["node_id"], dtype=np.int64)
    o = np.argsort(nid, kind="stable")

    def pos(ids):
        ids = np.asarray(ids, dtype=np.int64).reshape(-1)
        p = o[np.searchsorted(nid, ids, sorter=o).clip(0, max(nid.size - 1, 0))]
        if ids.size and not np.array_equal(nid[p], ids):
            raise EslError("MODEL_MISMATCH", "Case 지그 노드가 설계안 메시 밖")
        return p
    pats: dict = {}
    for eid in eids:
        b = found[eid]["bc_ids"]
        BC = jig_bc.load_bc({**{k: b[k] for k in jig_bc.BC_KEYS}, "bc_node": pos(b["bc_node"]), "sp_node": pos(b["sp_node"])})
        F = np.zeros((nid.size, 3))
        F[pos(ctx.raw(ctx.by_id[eid])["node_id"])] = found[eid]["f"]
        pats.setdefault(jig_bc.pattern_sha(BC), []).append((eid, BC, F))
    sm = _jig_sm(ctx, m)
    out = {}
    for sha, mem in pats.items():
        h = jig_bc.factorize(sm, mem[0][1])
        stats["n_factorizations"] += 1
        for eid, BC, F in mem:
            r = jig_bc.respond(h, F, BC)
            stats["n_solves"] += 1
            u = np.asarray(r["u"], dtype=np.float64)[:, :3]
            aux = float(jig_bc.aux_reaction_rel(F, BC, r["rc"]))
            w = []
            if aux > float(jenv["jig"]["aux_reaction_warn"]):
                w.append({"code": "JIG_AUX_REACTION", "_v": aux})
            out[eid] = {"u": u, "F": F, "energy": r["energy"], "aux": aux, "pattern_sha": sha, "transfer": None,
                        "map": None, "warns": w}
        h = None
    return out


def _jig_grid(ctx, d, grp, eids, found, jenv, srow, evmask, stats) -> dict:
    """XPLAN.jig = grid(§4.2): 원천 묶음 격자 값(``jig_grid.build`` — 묶음마다 1회 캐시) → ``jig_grid.run_group``(tie 잡기 band → snap →
    강제 부여, 하중 = 셀 전달 ``load_transfer.run_transfer_plan``(cell_mm — 합력·모멘트 보존), 3-2-1 면내 = 전 노드와 같은 이전 지지(xfer))."""
    from esl.doe import DEFAULTS as DD
    from esl.doe import evaluate as ev
    from esl.doe import jig_grid as jgm
    from esl.doe import load_transfer as ltm
    from esl.doe import transfer_plan as tp
    from esl.mech import grid_map as gm
    cfg = jenv["grid"]
    s = float(cfg["cell_mm"])
    method = srow["method"]
    if not hasattr(ctx, "_jgb"):
        ctx._jgb = {}
    gk = grp["key"]
    if gk not in ctx._jgb:
        _G, arr, _gd = jgm.build(grp, s, [method])
        arr = {k: np.asarray(v) for k, v in arr.items()}
        ctx._jgb[gk] = (gm.group_from_arrays(arr, grp["items"][0]["frame"], s), arr)
    G, arr = ctx._jgb[gk]
    e0 = ctx.by_id[grp["eids"][0]]
    r0 = ctx.raw(e0)
    m = ctx.mesh(d)
    sup, sinfo = _sp_xfer(ctx, e0, d)
    sup_idx = ev.spc_of(m, sup)
    smesh = {k: r0[k] for k in ltm.MESH_KEYS}
    pl = ctx.placement(e0.meta.get("mesh_sha256"), smesh, e0.meta.get("frame"), d)
    lt = ctx.env.get("load_transfer") or DD["load_transfer"]
    if not hasattr(ctx, "_dst") or ctx._dst[0] != d["id"]:
        ctx._dst = (d["id"], ltm.dst_mesh({k: m[k] for k in ltm.MESH_KEYS}, d["frame"], None, ctx.h(d)), {})
    dst, cache = ctx._dst[1], ctx._dst[2]
    rp = {"identity": {"key": "none"}, "placement": {k: v for k, v in pl.items() if k in ("kind", "R", "t")}}

    def load_fn(sl, variant):
        return ltm.run_transfer_plan(rp, sl, dst, tp.method_of(lt, variant, ctx.env.get("mapping")), cache)
    raws = {eid: ctx.raw(ctx.by_id[eid]) for eid in grp["eids"]}
    gr = jgm.run_group(m, sup_idx, G, arr, grp["eids"], raws=raws, methods=[method], cell_mm=s, placement=pl,
                       frame_A=e0.meta["frame"], frame_dst=d["frame"], load_fn=load_fn, tie_dofs=grp["tie_dofs"],
                       jig_params=jenv["jig"], cfg=cfg, solver_cfg=ctx.env.get("solver") or _opt_defaults()["solver"],
                       omega=None, ev_mask=evmask, keep_u=True, values=None,
                       marks_max=int(DD["view3d"]["jig_force_marks_max"]))
    res = gr["res"]
    src = next(iter(res["methods"]))
    rm = res["methods"][src]
    stats["n_factorizations"] += int(res["factor"]["n"])
    tt, smp = (res.get("map") or {}).get("tie") or {}, (res.get("map") or {}).get("sample") or {}
    F_of = dict(gr["loads"].get(src) or [])
    out = {}
    for eid in eids:
        row = rm["rows"].get(eid)
        if rm["status"] != "ok" or row is None:
            out[eid] = {"err": f"{rm.get('code') or 'JIG_DESIGN_FAILED'}: {rm.get('err') or ''}".strip()}
            continue
        stats["n_solves"] += 1
        lr = (gr["load"].get(src) or {}).get(eid) or {}
        w, codes = _jig_map_warns(tt, smp, res.get("map") or {}, lr, row, cfg, jenv)
        jm = {"n_clusters": int(tt.get("n_clusters") or 0),
              "n_band": int(tt.get("n_clusters") or 0) - int(tt.get("n_miss") or 0) - int(tt.get("n_snap") or 0)
              - int(tt.get("n_force") or 0),
              "n_snap": int(tt.get("n_snap") or 0), "n_force": int(tt.get("n_force") or 0), "n_miss": int(tt.get("n_miss") or 0),
              "n_far": int(tt.get("n_far") or 0), "dist_max_mm": (tt.get("force") or {}).get("dist_max_mm"),
              "area_ratio_min": tt.get("area_ratio_min"), "area_ratio_max": tt.get("area_ratio_max"),
              "load_dF_rel": lr.get("dF_rel"), "load_dM_rel": lr.get("dM_rel"),
              "shift_mm": (tt.get("shift") or {}).get("mm") if (tt.get("shift") or {}).get("over") else None,
              "ref": bool(tt.get("ref")), "codes": codes}
        out[eid] = {"u": np.asarray(res["u"][src][eid], dtype=np.float64)[:, :3], "F": np.asarray(F_of[eid], dtype=np.float64),
                    "energy": row, "aux": float(row.get("aux_reaction_rel") or 0.0), "pattern_sha": rm.get("pattern_sha"),
                    "umax_ev": row.get("umax_ev"),
                    "transfer": {"dF_rel": lr.get("dF_rel"), "dM_rel": lr.get("dM_rel"), "small_frac": lr.get("small_frac"),
                                 "placement": pl.get("kind"), "support": sinfo.get("mode")},
                    "map": jm, "warns": w}
    return out


# 격자 지그 매핑 경고(§7 — 스터디와 같은 코드·같은 임계): 문구 = 자원 WARN_<code>, 자리 값 = jig_grid.force_slots·shift_slots
def _jig_map_warns(tt, smp, mp, lr, row, cfg, jenv) -> tuple[list, list]:
    from esl.doe import jig_grid as jgm
    w = []
    if "n_force" in tt:
        f = jgm.force_slots(tt, cfg["tie_force_far_warn_mm"])
        if f["n_force"]:
            w.append({"code": "JIG_GRID_TIE_FORCED", "_s": {k: f[k] for k in ("n_force", "n_clusters", "pct", "dmin", "dmed",
                                                                                "dmax", "ref")}})
        if f["n_far"]:
            w.append({"code": "JIG_GRID_TIE_FAR", "_s": {"n_far": f["n_far"], "far": f["far"]}})
    if tt.get("n_miss"):
        w.append({"code": "JIG_GRID_TIE_UNPLACED", "_s": {"n_miss": int(tt["n_miss"]), "n_clusters": int(tt.get("n_clusters") or 0)}})
    sh = tt.get("shift") or {}
    if sh.get("over"):
        f = jgm.shift_slots(sh)
        w.append({"code": "JIG_GRID_TIE_SHIFT", "_s": {"mm": f["mm"], "tol": f["tol"]}})
    if tt.get("n_snap"):
        w.append({"code": "JIG_GRID_TIE_SNAP", "_s": {"n": int(tt["n_snap"])}})
    dF, dM = float(lr.get("dF_rel") or 0.0), float(lr.get("dM_rel") or 0.0)
    if max(dF, dM) > float(cfg["load_resid_warn"]):
        w.append({"code": "JIG_GRID_LOAD_RESID", "_s": {"dF": f"{dF:.2e}", "dM": f"{dM:.2e}"}})
    rw = float(cfg["area_ratio_warn"])
    if (tt.get("area_ratio_min") is not None and tt["area_ratio_min"] < 1.0 / rw) or \
            (tt.get("area_ratio_max") is not None and tt["area_ratio_max"] > rw):
        w.append({"code": "JIG_GRID_AREA_RATIO", "_s": {"lo": jgm.fmt(tt.get("area_ratio_min")),
                                                         "hi": jgm.fmt(tt.get("area_ratio_max"))}})
    if smp.get("n_outside"):
        w.append({"code": "JIG_GRID_OUTSIDE", "_s": {"n": int(smp["n_outside"])}})
    tol = float(cfg["frame_shift_warn"]) * float(cfg["cell_mm"])
    if mp.get("frame_shift_mm") is not None and mp["frame_shift_mm"] > tol:
        w.append({"code": "JIG_GRID_FRAME_SHIFT", "_s": {"mm": jgm.fmt(mp["frame_shift_mm"])}})
    aux = float(row.get("aux_reaction_rel") or 0.0)
    if aux > float(jenv["jig"]["aux_reaction_warn"]):
        w.append({"code": "JIG_AUX_REACTION", "_v": aux})
    return w, [x["code"] for x in w]


_JIG_FN = {"case": _jig_ids, "node": _jig_ids, "grid": _jig_grid}


def _jig_cell(ctx, c, d, di, k, r, evmask, grid_F, grid_M, grid_u, ud, msgs, nx, ny) -> None:
    """칸 값(§4.3): jig{C_mix, E, W_F, W_g, R_sum, ref, pattern_sha, via} · umax(평가 영역 max‖u‖ — 격자 = run_shape umax_ev) ·
    umax_at · mode · grid(F·u) · reaction_rel(3-2-1 면내 반력비) · jig_map(grid 칸). C·rel 은 행 기준이 정해진 뒤(_jig_ref_C)."""
    from esl.doe import stiffness_metric as smm
    from esl.library import normalize as nz
    from esl.mech import cfield as cf
    from esl.opt import modes as om
    m = ctx.mesh(d)
    x0 = m["x0"]
    fr = d["frame"]
    u = r["u"]
    E = r["energy"]
    pin = cf.umax_pin(u, evmask)
    umax = float(r["umax_ev"]) if r.get("umax_ev") is not None else float(pin["value"])
    xi = eta = None
    if pin["index"] is not None:
        loc = nz.local_coords(fr, x0[pin["index"]])[0]
        xi, eta = float(loc[0]), float(loc[1])
    u_def = smm.remove_rigid(x0, u)[:, :3]
    mc = ctx.env.get("mode") or _mode_defaults()
    try:
        cl = om.classify(x0, m["conn"], m["elem_type"], u_def, fr, mc)
        mt = cl.get("metrics") or {}
        mode = {"bend": mt.get("bend"), "twist": mt.get("twist"), "dent": mt.get("resid"), "name": cl.get("mode")}
    except EslError:
        mode = {"bend": None, "twist": None, "dent": None, "name": None}
    gs = nz.grid_summary(x0, r["F"], nx, ny, fr, top_n=1)
    grid_F[k, di] = gs["cell_F_loc"]
    grid_M[k, di] = gs["cell_M_loc"]
    grid_u[k, di] = pattern.cell_mean(fr, x0, np.linalg.norm(u_def, axis=1), nx, ny)
    ud[(c["load"], d["id"])] = u_def
    zk = None if xi is None else "ZONE_" + pattern.zone(xi, eta)
    mode["label"] = msgs.get("MODE_" + (mode["name"] or "none"))
    via = {row["relation"]: row["jig"] for row in XPLAN}[c["relation"]]
    c.update(umax=umax, umax_at=None if xi is None else {"xi": xi, "eta": eta, "zone": zk, "zone_label": msgs.get(zk)},
             mode=mode, reaction_rel=float(r["aux"]), transfer=r.get("transfer"),
             jig={"C_mix": float(E["C_mix"]), "E": float(E["E"]), "W_F": float(E["W_F"]), "W_g": float(E["W_g"]),
                  "R_sum": float(E["R_sum"]), "ref": None, "pattern_sha": r.get("pattern_sha"), "via": via})
    c["_C_pending"] = True
    if r.get("map") is not None:
        c["jig_map"] = r["map"]


def _jig_ref_C(cells, lid, order, base) -> None:
    """§4.3: C = jig_bc.per_esl_C(C_mix, C_mix,ref, E_ref) — ref = 같은 하중 행의 기준 설계안 칸, 비면 설계안 순서 첫 채운 칸."""
    from esl.mech import jig_bc
    for k in lid:
        row = [cells[(k, dd)] for dd in order]
        ok = [c for c in row if c.pop("_C_pending", False)]
        if not ok:
            continue
        b = cells[(k, base)]
        ref = b if any(c is b for c in ok) else ok[0]
        for c in ok:
            c["C"] = float(jig_bc.per_esl_C(c["jig"]["C_mix"], ref["jig"]["C_mix"], ref["jig"]["E"]))
            c["jig"]["ref"] = ref["design"]


def _jig_feat(ctx, found, nx, ny):
    """기준 설계안에 못 올린 하중의 패턴 특징 = 지그 하중으로 만든 항목 격자 요약(``source_load.summary_for_mapping`` 과 같은
    ``normalize.grid_summary`` · 같은 격자·프레임)."""
    from types import SimpleNamespace

    from esl.library import normalize as nz

    def feat(e):
        if e.entry_id not in found:
            return e
        g = e.meta["grid"]
        r = ctx.raw(e)
        gs = nz.grid_summary(r["x0"], found[e.entry_id]["f"], int(g["nx"]), int(g["ny"]), e.meta["frame"], top_n=0)
        return SimpleNamespace(meta=e.meta, summary={"cell_F_loc": gs["cell_F_loc"], "cell_M_loc": gs["cell_M_loc"]})
    del nx, ny
    return feat


# ---------------------------------------------------------------- 저장·읽기 (분석 폴더만)
_ZIP_DATE = (1980, 1, 1, 0, 0, 0)


def _save_npz(path: str, arrays: dict) -> None:
    """키 정렬·zip 날짜 고정 npz(allow_pickle=False 로 읽힘) — 같은 배열 = 같은 바이트(V-0253-13)."""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for k in sorted(arrays):
            zi = zipfile.ZipInfo(f"{k}.npy", date_time=_ZIP_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            with zf.open(zi, "w", force_zip64=True) as fh:
                np.lib.format.write_array(fh, np.ascontiguousarray(arrays[k]), allow_pickle=False)


def save(doc: dict, arrays: dict | None, out_dir: str, writer: U.Writer, source: str | None = None) -> list[str]:
    """출처 문서(+ 배열이 있으면 npz) — 이름 = ``file_names(source)``(None = 전 노드 ``xcompare.json`` 그대로). 기존 파일은
    _backup 이동. 반환 파일 이름 목록."""
    jn, zn = file_names(source)
    files = [jn]
    U.write_json(writer.fresh_file(os.path.join(out_dir, jn), out_dir), doc)
    if arrays:
        files.append(zn)
        _save_npz(writer.fresh_file(os.path.join(out_dir, zn), out_dir), arrays)
    return files


def load(out_dir: str, source: str | None = None) -> tuple[dict, dict | None] | None:
    """(doc, arrays | None) — 그 출처 파일이 없으면 None(옛 분석·그 출처를 계산하지 않은 분석)."""
    jn, zn = file_names(source)
    p = os.path.join(out_dir, jn)
    if not os.path.isfile(p):
        return None
    q = os.path.join(out_dir, zn)
    return U.read_json(p), (U.load_npz(q) if os.path.isfile(q) else None)


def save_sources(idx: dict, out_dir: str, writer: U.Writer) -> list[str]:
    """출처 색인 ``xcompare_sources.json``(§6.1 — 스키마 ``SOURCES_SCHEMA``). 반환 파일 이름 목록."""
    U.write_json(writer.fresh_file(os.path.join(out_dir, SOURCES_JSON), out_dir), idx)
    return [SOURCES_JSON]


def load_sources(out_dir: str) -> dict | None:
    """출처 색인 — 없으면 None(v0.25.3 분석·전 노드만 계산한 분석 → 화면 = 출처 1개)."""
    p = os.path.join(out_dir, SOURCES_JSON)
    return U.read_json(p) if os.path.isfile(p) else None


def _now() -> float:
    return time.monotonic()
