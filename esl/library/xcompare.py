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
OWN_KEYS = ("scene_key", "label", "cells", "rel_u", "rel_C")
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
           "XC_SOLVE_FAILED", "XC_NOT_IMPLEMENTED")

# ---------------------------------------------------------------- 계획 표 (§3.2 — 선언형, 빈 칸 = CONFIG_INVALID)
# 행 = 하중 항목 메시와 설계안 메시의 관계(판정 순서대로 첫 일치). 열만 읽어 공용 함수를 고른다.
#   test : 판정 이름(_RELATION_TESTS) · load : raw | node | work | none · sup : entry | node | xfer | none ·
#   disp : I | interp | none(기준 설계안 노드로 변위 옮기기) · kind : own | same_load | none
XPLAN = (
    {"relation": "self", "test": "mesh_sha", "load": "raw", "sup": "entry", "disp": "I", "kind": "own"},
    {"relation": "topo", "test": "topo_sha", "load": "node", "sup": "node", "disp": "I", "kind": "same_load"},
    {"relation": "cross", "test": "size_tol", "load": "work", "sup": "xfer", "disp": "interp", "kind": "same_load"},
    {"relation": "size", "test": "always", "load": "none", "sup": "none", "disp": "none", "kind": "none"},
)
XPLAN_COLS = ("relation", "test", "load", "sup", "disp", "kind")
XPLAN_VALUES = {"test": ("mesh_sha", "topo_sha", "size_tol", "always"), "load": ("raw", "node", "work", "none"),
                "sup": ("entry", "node", "xfer", "none"), "disp": ("I", "interp", "none"),
                "kind": ("own", "same_load", "none")}

# 하중 출처 표(§3.2): v0.25.3 은 full(전 노드 ESL)만 켬 — 키 집합 = esl.view3d_src.KEYS(check_plan).
SOURCES = {"jig": {"state": "later"}, "jig_disp": {"state": "later"}, "jig_spring": {"state": "later"},
           "full": {"state": "on"}, "bforce": {"state": "later"}, "fint": {"state": "later"}}
SOURCE_STATES = ("on", "later")


def check_plan(plan=XPLAN, sources=SOURCES) -> None:
    """계획 표·출처 표 검사: 모든 열 채움·알려진 값, 마지막 행 = always, 출처 키 = view3d_src.KEYS."""
    from esl import view3d_src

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
        if not isinstance(v, dict) or v.get("state") not in SOURCE_STATES:
            raise EslError("CONFIG_INVALID", f"xcompare.SOURCES[{k}].state — {list(SOURCE_STATES)}")


def source_ok(source: str | None) -> bool:
    """요청 출처가 이번 버전에서 켜져 있나(아니면 호출자가 422 XC_SOURCE_UNAVAILABLE)."""
    return (SOURCES.get(source or "full") or {}).get("state") == "on"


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
    o = dict(opts or {})
    if not source_ok(o.get("source")):
        raise EslError("XC_SOURCE_UNAVAILABLE", f"하중 출처 {o.get('source')!r} 는 이번 버전에서 꺼져 있음(full 만)")
    return empty_doc("skipped", "XC_NOT_IMPLEMENTED", "구현 중(껍데기)", thresholds=o.get("thresholds"),
                     entry_ids=[e.entry_id for e in entries]), {}


# ---------------------------------------------------------------- 그림 자료 (API ``/xcompare/fields`` 용)
def fields(doc: dict, arrays: dict, cells, max_cells: int | None = None) -> dict:
    """요청 칸 [(load, design)] → {grid{nx, ny}, range{F, u}, cells[{load, design, F_n, F_xi, F_eta, u, pin{xi, eta},
    outline}]}. range = 요청 칸 공통(F = max|F_n|, u = max u). 없는 칸 = EslError XC_NOT_AVAILABLE(404), 상한 초과 =
    INPUT_INVALID(422)."""
    cells = [(str(a), str(b)) for a, b in cells]
    lim = int(max_cells if max_cells is not None else (doc.get("thresholds") or {}).get("pair_fields_max", 4))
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


def save(doc: dict, arrays: dict | None, out_dir: str, writer: U.Writer) -> list[str]:
    """``xcompare.json`` (+ 배열이 있으면 ``xcompare.npz``) — 기존 파일은 _backup 이동. 반환 파일 이름 목록."""
    files = [JSON_NAME]
    U.write_json(writer.fresh_file(os.path.join(out_dir, JSON_NAME), out_dir), doc)
    if arrays:
        files.append(NPZ_NAME)
        _save_npz(writer.fresh_file(os.path.join(out_dir, NPZ_NAME), out_dir), arrays)
    return files


def load(out_dir: str) -> tuple[dict, dict | None] | None:
    """(doc, arrays | None) — ``xcompare.json`` 이 없으면 None(옛 분석)."""
    p = os.path.join(out_dir, JSON_NAME)
    if not os.path.isfile(p):
        return None
    q = os.path.join(out_dir, NPZ_NAME)
    return U.read_json(p), (U.load_npz(q) if os.path.isfile(q) else None)


def _now() -> float:
    return time.monotonic()
