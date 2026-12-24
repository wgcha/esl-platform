"""강성 스터디 단계 — 위치 변수 U: 비드 위치가 바뀔 때 하중 따라가기 준비, 지그 tie 노드 찾기(백엔드도 씀), 위치·단면 진단 표.
층: 아래(쓰는 것) = stage_common·stage_load·stage_stiffness·stage_jig.
위(쓰는 곳) = stage_select_prep·stage_jig_methods·stage_pos_u_eval·진입점 stages.
계약: esl_bead_pos_u.md, esl_virtual_bead.md.
"""
from __future__ import annotations

import os

import numpy as np

from esl.doe import settings
from esl.doe import load_transfer as ltm
from esl.doe import stiffness_metric as smm
from esl.doe.stage_common import BASELINE, Ctx, LF_JSON, _lf, _lt_plan
from esl.doe.stage_jig import _jig, _jig_nodes
from esl.doe.stage_load import _lt_h, _plan_loads
from esl.doe.stage_stiffness import SM_REF_NPZ, _sm_omega
from esl.errors import EslError
from esl.library import _util as U


# ====================================================================== v0.24.9 PU — 위치 변수 U(esl_bead_pos_u.md)
LF_SCHEMA = "esl/doe_load_follow/1"
LF_NULL_KEYS = ("C_lin", "C_ritz", "rho", "imbalance_rel")     # A0-2 확정: spatial 에서 무효인 SM_ROW_KEYS


def _lf_run(c: Ctx, lfc: dict, items: list) -> tuple[list, dict]:
    """원본 = 기준 메시 공칭 좌표 X0 위 노드 하중 [(key, F (기준 노드 순서))] → 안 메시 X_d(같은 위상) 셀 전달(배치 global — PU-12,
    양쪽 frame = 기준 frame) — ``_plan_loads(srcs=, placement=)`` 한 경로."""
    srcs = [ltm.src_load(k, lfc["base"], F, frame=lfc["frame"]) for k, F in items]
    return _plan_loads(c, lfc["plan"], lfc["did"], lfc["dst"], ("cell", _lf(c)["cell_mm"]), lfc["cache"], srcs=srcs,
                       placement={"kind": "global"})


def _lf_prepare(c: Ctx, t, bmeta: dict, did: str, mesh: dict, loads_node: list, region) -> dict:
    """§2.2-1·2: 안(d000 포함) 전 노드 ESL 하중 = prep/loads.npz(f0, 기준 좌표) → 안 좌표 셀 전달. 반환 ctx{loads, info, …}."""
    plan = _lt_plan(c)
    h = _lt_h(c, bmeta, mesh)
    lfc = {"plan": plan, "did": did, "frame": t.frame, "base": dict(t.mesh), "cache": {},
           "dst": ltm.dst_mesh(mesh, t.frame, region if plan["mask"] != "none" else None, h),
           "node_id": np.asarray(mesh["node_id"], dtype=np.int64), "stats": []}
    if did != BASELINE:
        p = c.p("prep", LF_JSON)
        if os.path.isfile(p):
            lfc["jig_ref"] = (U.read_json(p).get("jig") or {})
    loads, info = _lf_run(c, lfc, list(loads_node))
    lfc["loads"], lfc["info"] = loads, info
    lfc["stats"].append(info)
    return lfc


def _lf_jig_force(c: Ctx, lfc: dict, nb_: np.ndarray, Fb: np.ndarray, key: str) -> np.ndarray:
    """지그 맞춤 하중 Σa·기저(기준 npz 노드 순서 nb_) → 기준 메시 노드 순서 → 안 좌표 셀 전달(안 노드 순서)."""
    bid = np.asarray(lfc["base"]["node_id"], dtype=np.int64)
    o = np.argsort(bid)
    pos = o[np.searchsorted(bid, nb_, sorter=o).clip(0, bid.size - 1)]
    if not np.array_equal(bid[pos], nb_):
        raise EslError("OUTPUT_INCONSISTENT", "지그 기준 노드 ID 가 기준 메시와 다름")
    F0 = np.zeros((bid.size, 3))
    F0[pos] = Fb
    out, info = _lf_run(c, lfc, [(key, F0)])
    lfc["stats"].append(info)
    return np.asarray(out[0][1], dtype=np.float64)


def _lf_null_lin(r: dict) -> None:
    for p in r.get("per_esl") or []:
        for k in LF_NULL_KEYS:
            p[k] = None


def _lf_sm(c: Ctx, mesh: dict, region, r: dict) -> list:
    """spatial 안의 강성 지표 키: C_lin·C_ritz·rho·imbalance_rel = null, umax_def = 강체 제거 변위(Ω = 계획 sm_omega), C_ref =
    prep/sm_ref.npz(node 경로 기준 — 표시만). 경고 없음(PU_LIN_SKIPPED 는 결과에 1건)."""
    plan = _lt_plan(c)
    om = _sm_omega(plan, region)
    om_nodes = None if om is None else ltm.active_nodes(mesh, om)
    X = np.asarray(mesh["x0"], dtype=np.float64)
    u3 = r.get("u") or {}
    cref = {}
    p_ = c.p("prep", SM_REF_NPZ)
    if os.path.isfile(p_):
        z = U.load_npz(p_)
        cref = {str(e): float(v) for e, v in zip(z["entry_ids"].tolist(), z["C_ref"].tolist())}
    for p in r["per_esl"]:
        e = p["entry_id"]
        p.update({k: None for k in LF_NULL_KEYS})
        p["umax_def"] = smm.umax_def(X, u3[e], om_nodes) if e in u3 else None
    c._sm_cref = {p["entry_id"]: cref.get(p["entry_id"]) for p in r["per_esl"]}
    return []


def _lf_stats(infos: list) -> dict:
    """전달 진단 최악값 {dF_max, dM_max, corr_rel_max, small_frac_max}(엔트리·지그 하중 전부)."""
    rows = [p for i in infos for p in (i or {}).get("per_esl") or []]

    def mx_(k):
        v = [float(p[k]) for p in rows if p.get(k) is not None]
        return round(max(v), 12) if v else None
    return {"dF_max": mx_("dF_rel"), "dM_max": mx_("dM_rel"), "corr_rel_max": mx_("corr_rel"),
            "small_frac_max": mx_("small_frac")}


def _pos_u_tie_ids(c: Ctx, mesh: dict) -> np.ndarray:
    """PU-14: U 기저 hold 에 더할 지그 tie 노드 ID — 계획 jig_fix 출처(_jig_nodes 와 같은 함수). 지그 꺼짐·none = 빈."""
    J = _jig(c)
    plan = _lt_plan(c)
    if J is None or plan.get("jig_fix") in (None, "none"):
        return np.zeros(0, np.int64)
    try:
        return np.asarray(_jig_nodes(c, plan, mesh, J, [])["node_id"], dtype=np.int64)
    except EslError:
        return np.zeros(0, np.int64)


class _ReadCtx:
    """읽기 전용 최소 Ctx(백엔드 동기 호출용 — 쓰기·진행 없음): 스냅샷 doe·스터디 폴더만. Ctx 의 D·cfg·scn·max_mb·p 를 같은 규칙으로."""

    def __init__(self, doe: dict, out_dir: str):
        self.D = doe
        self.out = os.path.abspath(out_dir)
        self.full_cfg = doe.get("cfg") or {}
        self.cfg = settings({"bead_doe": self.full_cfg.get("bead_doe") or {}})
        self.scn = doe["scenario"]
        self.max_mb = float(self.cfg["limits"]["max_json_mb"])

    def p(self, *parts) -> str:
        return os.path.join(self.out, *parts)


def jig_tie_ids_at(doe: dict, out_dir: str, mesh: dict) -> np.ndarray:
    """(Backend API — v0.24.9 PU-14 · v0.25.0 INT-1) 지그 tie 노드 ID — 워커 select 기저(``_pos_u_tie_ids`` — pos_u U hold·가상 비드
    VB_FIXED 가 함께 쓰는 tie 집합)와 같은 함수를 스터디 스냅샷 doe·스터디 폴더(out_dir — prep/ 의 부모)로 읽기만 해서 부른다(백엔드
    derive_v2 의 tie_node_ids). pos_u 블록 유무·enabled 와 무관(워커와 같은 출처 — 계획 jig_fix·지그 없음 = 빈 배열). 쓰는 쪽(pos_u·
    가상 비드)의 켜짐 판정은 derive 가 한다."""
    return _pos_u_tie_ids(_ReadCtx(doe, out_dir), mesh)


pos_u_tie_ids_at = jig_tie_ids_at       # v0.24.9 계약 이름(esl_bead_pos_u.md INT-2) — 같은 함수


def _u_reason_key(b) -> dict:
    """params.json beads[] u_reason{code}(U 행 없을 때만 — U_OFF·pos_u 없음 = 키 없음, 옛 바이트 불변)."""
    code = getattr(b, "u_reason", None)
    return {"u_reason": {"code": code}} if code and code != "U_OFF" else {}


def _pos_diag(v: dict) -> dict:
    """basis.json graph_vars[].pos(§1.4 — U 변수만): dir·w_ref·band_mm·clipped·hold_n·straight_resid_mm + 가드·간격 진단."""
    i = v["info"]
    return {"dir": i.get("dir"), "w_ref": i.get("w_ref"), "band_mm": i.get("band_mm"), "clipped": bool(i.get("clipped")),
            "hold_n": int(i.get("hold_n_fixed") or 0), "straight_resid_mm": i.get("straight_resid_mm"),
            "guard_n": int(i.get("guard_n") or 0), "guard_frac": round(float(i.get("guard_frac") or 0.0), 4),
            "guard_left": int(i.get("guard_left") or 0), "gap_clip_n": int(i.get("gap_clip_n") or 0),
            "ends": [round(float(x), 6) for x in i.get("ends") or []]}


def _sec_diag(v: dict, gb=()) -> dict:
    """basis.json graph_vars[].section(§2.6 — floor_fixed 만): DF 진단(각·평면·입구 평활·이웃 간격·입구 가드·벽) / W1 한쪽
    정보(steep_deg = 같은 비드 DF 의 고정 쪽 공유 자식 벽 [θ_f, θ_f'] | None, center_shift_mm = ½·ext — 기본 범위 끝 ΔW 에서
    깊이면·입구 중심선이 열린 쪽으로 치우치는 양)."""
    from esl.morph import section as sec
    i = v["info"]
    if v["kind"] == "DF":
        d = sec.cot_from_df(i)
        out = {"mode": "floor_fixed", "cot_min_deg": d["cot_min_deg"], "cot_med_deg": d["cot_med_deg"],
               "cot_max_deg": d["cot_max_deg"], "floor_plan_max_mm": i.get("floor_plan_max_mm"),
               "angle_dev_mm": i.get("angle_dev_mm"), "entry_clipped_n": i.get("entry_clipped_n"),
               "entry_guard_n": i.get("entry_guard_n"), "entry_guard_left": i.get("entry_guard_left"),
               "band_clipped": any(w.get("code") == "SELECT_BLEND_CLIPPED" for w in i.get("warnings", [])),
               "wall_no_entry_n": i.get("wall_no_entry_n")}
        if i.get("steep_deg") is not None:
            out["steep_deg"] = i["steep_deg"]
        return out
    one = i.get("one_side") or {}
    base = str(v["name"]).rsplit("_", 1)[0]
    df = next((u for u in gb if u.get("kind") == "DF" and str(u["name"]).rsplit("_", 1)[0] == base), None)
    st = (df or {}).get("info", {}).get("steep_deg")
    ext = i.get("ext")
    return {"mode": "floor_fixed", "one_side": {"segs": sorted(int(k) for k in one),
                                                "fixed": {k: int(sum(o["fixed"][k] for o in one.values()))
                                                          for k in ("child", "shared", "junction", "edge", "own_wall")},
                                                "floor_nominal": i.get("floor_nominal"),
                                                "steep_deg": list(st) if st is not None else None,
                                                "center_shift_mm": (round(0.5 * float(ext), 3)
                                                                    if ext is not None else None)}}
