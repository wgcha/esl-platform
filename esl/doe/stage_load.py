"""강성 스터디 단계 — 하중 전달: 엔트리 하중을 안·형상 메시로 옮기기(배치 결정·목표 하중·지지점·영역 파일), 경계 매핑, 파라미터 표.
층: 아래(쓰는 것) = stage_common.
위(쓰는 곳) = stage_stiffness·stage_pos_u·stage_select_prep·stage_jig_grid·stage_nodal·stage_design·stage_scene 등 11개.
계산은 esl.doe.load_transfer·compare_lt, 모드 차이는 esl.doe.transfer_plan 의 계획 열.
계약: esl_load_transfer.md §13.3, esl_bead_shape_v021.md §2, esl_bead_doe.md §8.
"""
from __future__ import annotations

import os

import numpy as np

from esl.doe import settings
from esl.doe import boundary as bnd
from esl.doe import compare_lt as clt
from esl.doe import load_transfer as ltm
from esl.doe import mesh_gmsh as mg
from esl.doe import paicad_io as pio
from esl.doe import scenario as sc
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import (
    BASELINE, Ctx, LT_JSON, LT_LOADS_ALT, LT_REGION_NPZ, LT_TRANSFER_NPZ, _cmp_mesh_dir, _cmp_text, _ds,
    _is_mesh_base, _lt, _lt_plan)
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- 4 BD_LOADS
def _features(c: Ctx) -> dict:
    return pio.read_features(c.p("prep", "extract"), c.max_mb)


def _params_out(c: Ctx, doc: dict, frame: dict) -> dict:
    opts = c.cfg["paicad"].get("options") or {}
    out = {"beads": pio.beads_table(doc, frame), "params": pio.params_table(doc, opts),
           "warnings": pio.extract_warnings(doc)}
    dsv, dsr = _ds(c)
    if dsr is not None:                          # v0.24.7 DM §1.4·§4.3: floor_fixed 스냅샷만(entry_fixed 바이트 불변)
        out["warnings"] += pio.section_info(dsv)
        wr = pio.w_reasons(doc, opts)
        for b in out["beads"]:
            if wr.get(b["id"]):
                b["w_reason"] = {"code": wr[b["id"]]}
    return out


def _boundary(c: Ctx, t, ents, info: list, region=None) -> dict:
    """②③ 경계 매핑 경고(§8.2). A = 선택 ESL 기준 항목(첫 항목), B = 기준 메시. v0.18.0 region(새 ③) = B 구멍 후보를
    평가 영역 부분 메시에서만(SG-D-20c) — None = 지금 동작."""
    bc = c.cfg
    a = ents[0]
    fa = a.meta["frame"]
    raw = a.raw
    nid = np.asarray(raw["node_id"], dtype=np.int64)
    pos = {int(v): i for i, v in enumerate(nid.tolist())}
    sup = [{"node_id": int(s["node_id"]), "dof": s["dof"], "xyz": np.asarray(raw["x0"])[pos[int(s["node_id"])]].tolist()}
           for s in (a.meta.get("esl") or {}).get("supports") or [] if int(s["node_id"]) in pos]
    a_known = os.path.isfile(c.p("prep", "a_fixed", pio.SCAN_JSON))
    a_fx = None
    if a_known:
        try:
            a_fx = pio.fixed_points(pio.read_fixed(c.p("prep", "a_fixed"), c.max_mb))
        except EslError:
            a_known = False
    a_pts = bnd.a_fastener_points(fa, a_fx, sup)
    b_fx = None
    if _is_mesh_base(c) and os.path.isfile(c.p("prep", "fixed", pio.SCAN_JSON)):   # AD-D-18 select_base mesh 도
        fx = pio.read_fixed(c.p("prep", "fixed"), c.max_mb)
        b_fx = pio.fixed_points(fx)
        if not b_fx:
            info.append("B_NO_FASTENERS")
    bmesh = t.mesh
    if region is not None:
        from esl.doe import step_graph as sg
        bmesh = sg.submesh({k: t.mesh[k] for k in ("node_id", "x0", "conn", "elem_type")}, region)
        bmesh.pop("_node_index")
    cands = bnd.b_candidates(t.frame, bmesh, b_fx, c.ocfg["keepout"]["hole_min_perimeter_mm"])
    lps = []
    for e in ents:
        lps += bnd.load_points([(e.meta["entry_id"], e.raw["node_id"], e.raw["x0"], e.raw["f"])], e.meta["frame"],
                               bc["boundary"]["load_share_min"], bc["limits"]["cluster_k_max"])
    from esl.opt.keepout import project_ab
    a_sab = [project_ab(fa, s["xyz"])[0].tolist() for s in sup]
    b_sab = [s["ab"] for s in sc.supports_ab(t)]
    res = bnd.check(fa, t.frame, a_pts, lps, cands, bc, a_fastener_known=a_known, a_supports_ab=a_sab,
                    b_supports_ab=b_sab)
    for x in res["info"]:
        info.append(x["code"])
    for q in res["load_points"]:
        q.pop("frame", None)
    return U.jsonable(res)


# ---------------------------------------------------------------- v0.21.0 BEAD_SHAPE(esl_bead_shape_v021.md §2) — 계획 열만 읽음
def _lt_ents(c: Ctx):
    if not hasattr(c, "_lt_ents_cache"):
        c._lt_ents_cache = c.entries(raw=True)
    return c._lt_ents_cache


def _lt_srcs(ents) -> list[dict]:
    return [ltm.src_load(e.meta.get("entry_id"), e.raw, e.raw["f"], e.meta.get("frame"), e.summary_for_mapping())
            for e in ents]


def _lt_h(c: Ctx, bmeta: dict, mesh: dict | None = None) -> float:
    """사영 길이 척도 h: 기준 메타 h(③④ 메시 크기) → ④ 프로필 → 대상 메시 모서리 길이 중앙값(①②)."""
    if bmeta.get("h"):
        return float(bmeta["h"])
    if _lt_plan(c)["dst"] == "shape" or mesh is None:   # 계획 열 dst shape(형상마다 메시 = ④) → 프로필 크기
        return float(sc.compare_profile(c.cfg)["size_mm"])
    from esl.opt.mesh_check import _edge_lengths
    L = _edge_lengths(np.asarray(mesh["x0"], dtype=np.float64), np.asarray(mesh["conn"], dtype=np.int64),
                      np.asarray(mesh["elem_type"]).astype(int))
    return float(np.nanmedian(L))


def _lt_inp(c: Ctx) -> dict:
    p = c.p("prep", "input.json")
    return (U.read_json(p).get("load_transfer") or {}) if os.path.isfile(p) else {}


def _lt_placement(c: Ctx, plan: dict) -> dict:
    """배치(LT-23): 계획 global = 그대로, auto = 준비(BD_LOADS)에서 베이스라인으로 1회 정한 값(prep/input.json)."""
    if plan["placement"] != "auto":
        return {"kind": "global"}
    pl = getattr(c, "_lt_place", None) or _lt_inp(c).get("placement") or {"kind": "global"}
    return {k: v for k, v in pl.items() if k in ("kind", "R", "t")}


def _lt_decide_placement(c: Ctx, plan: dict, t, region, h: float, fc: dict | None = None) -> tuple[dict, list]:
    """②③ placement auto: 구멍 특징 frame 판정(``step_graph.frame_check`` — ③ select 는 fixed_transfer 결과 재사용) ok →
    global, 강체 맞춤 ok → rigid(R, t), 아니면 frame(정규화 사상) + 정보 LT_PLACEMENT."""
    if plan["placement"] != "auto":
        return {"kind": "global"}, []
    from esl.doe import step_graph as sg
    if fc is None:
        raw = _lt_ents(c)[0].raw
        fc = sg.frame_check({k: raw[k] for k in ("x0", "conn", "elem_type", "node_id")}, t.mesh, region, c.cfg, h=h,
                            hole_min_perimeter=float(c.ocfg["keepout"]["hole_min_perimeter_mm"]))
    pl = sg.placement_of(fc)                     # v0.25.3 §3.2: 판정 = 순수 함수(종합분석 v2 와 공용)
    info = [] if pl["kind"] == "global" else [_cmp_text("LT_PLACEMENT", kind=pl["kind"],
                                                         resid_med_mm=pl.get("resid_med_mm"))]
    return U.jsonable(pl), info


def _lt_method(c: Ctx, variant=None) -> dict:
    """v0.24.9 PU: 하중 전달 스냅샷이 없는 스터디의 하중 공간 고정(셀 전달)은 설정 load_transfer(기본값)로 — 기존 호출 불변."""
    return tp.method_of(_lt(c) or settings(c.cfg)["load_transfer"], variant, c.mapping_opts())


def _plan_loads(c: Ctx, plan: dict, did: str, dst: dict, variant=None, cache: dict | None = None,
                srcs: list | None = None, placement: dict | None = None) -> tuple[list, dict | None]:
    """하중 자리 하나(§13.3): reuse once 이고 안(did ≠ d000) = 베이스라인 노드 하중(prep/loads.npz) 그대로, 그 밖 = 공용 실행기
    ``run_transfer_plan``(identity 키·배치는 계획에서). variant = (method, cell_size_mm) — None = 주 방식.
    srcs = 전달할 원천 하중(v0.24.0 경계력 ESL — esl_bforce.md §5.2), None = 엔트리 전 노드 ESL(기존).
    placement(v0.24.9 PU-12) = None 이면 계획 배치(_lt_placement — 지금 그대로), 주면 그 값(하중 공간 고정 = global)."""
    if plan["reuse"] == "once" and did != BASELINE and variant is None and srcs is None:
        _, loads = sc.load_loads(c.p("prep"))
        return loads, None
    rp = {"identity": {"key": plan["identity"], "coord_tol_rel": c.coord_tol()},
          "placement": _lt_placement(c, plan) if placement is None else dict(placement)}
    return ltm.run_transfer_plan(rp, _lt_srcs(_lt_ents(c)) if srcs is None else srcs, dst, _lt_method(c, variant),
                                 cache if cache is not None else {})


def _lt_target_loads(c: Ctx, did: str, tgt, region, h: float) -> list:
    """per_target 대상(옛 ③ 안·view3d) 하중 — 계획 그대로 ``_plan_loads``, 진단 풀이용 문맥(c._lt_last) 기록."""
    plan = _lt_plan(c)
    dst = ltm.dst_mesh(tgt.mesh, tgt.frame, region if plan["mask"] != "none" else None, h)
    cache: dict = {}
    loads, info = _plan_loads(c, plan, did, dst, None, cache)
    c._lt_last = {"did": did, "dst": dst, "cache": cache, "info": info, "region": region}
    return loads


def _lt_warn_text(w: dict) -> str:
    kw = {k: (f"{v:.3g}" if isinstance(v, float) else v) for k, v in w.items() if k != "code"}
    return _cmp_text(w["code"], **kw)


def _lt_labels(c: Ctx) -> dict:
    return {e["id"]: e.get("label") or e["id"][:8] for e in c.D["entries"]}


def _lt_row(c: Ctx, did: str, info: dict, **extra) -> dict:
    """prep/load_transfer.json 형상(대상) 행(§5 형식 — register 가 lt{} 로 붙임)."""
    lab = _lt_labels(c)
    return U.jsonable({"id": did, "status": "READY", "warnings": [], **extra, "transfer": info["transfer"],
                       "fast_path": info["fast_path"],
                       "per_esl": [{"entry_id": p["entry_id"], "label": lab.get(p["entry_id"], str(p["entry_id"])[:8]),
                                    "primary": {k: v for k, v in p.items() if k != "entry_id"}}
                                   for p in info["per_esl"]]})


def _lt_far_text(L: dict, info: dict) -> tuple[str | None, str | None]:
    state, ff = ltm.far_state(info, L["work"])
    tr = info["transfer"]
    if state == "LT_TRANSFER_FAILED":
        return state, _cmp_text(state, far_frac=f"{ff:.3g}", fail=f"{float(L['work']['fail_frac']):g}",
                                dist=f"{float(L['work']['fail_dist_mm']):g}",
                                max_mm=f"{tr['max_dist_mm']:.3g}")
    if state == "LT_FAR_NODES":
        return state, _cmp_text(state, far_n=tr["far_n"], far_frac=f"{ff:.3g}", max_mm=f"{tr['max_dist_mm']:.3g}")
    return None, None


def _lt_ldoc(c: Ctx, plan: dict, placement: dict) -> dict:
    L = _lt(c)
    alt = tp.alt_variant(L)
    d = {"schema": tp.SCHEMA, "scenario": c.scn, "method": L["method"], "cell_size_mm": L.get("cell_size_mm"),
         "variant": tp.variant_label(*tp.primary_variant(L)),
         "alt": None if alt is None else {"method": alt[0], "cell_size_mm": alt[1]},
         "plan": {"id": plan["id"], "reuse": plan["reuse"], "placement": placement,
                  "alt_designs": tp.alt_designs(L, plan), "version": tp.PLAN_VERSION},
         "shapes": [], "warnings": []}
    if "support" in L:
        d.update(support=L["support"], region_mode=(L.get("region") or {}).get("mode"))
    return d


def _lt_base_loads(c: Ctx, t, bmeta: dict, ents, region=None, fc: dict | None = None) -> tuple[list, dict]:
    """①②③ 베이스라인 전달(계획 dst = baseline·design 의 베이스라인): 배치 1회 결정 → ``_plan_loads(d000)`` → 먼 노드 판정
    (BASELINE_FAILED LT_TRANSFER_FAILED) → prep/load_transfer.json(베이스라인 1행) · (alt_designs ∧ once) prep/loads_alt.npz.
    반환 (loads, linfo) — linfo 는 input.json.loads 형식, c._lt_inp_rec = input.json.load_transfer."""
    L, plan = _lt(c), _lt_plan(c)
    h = _lt_h(c, bmeta, t.mesh)
    pl, pinfo = _lt_decide_placement(c, plan, t, region, h, fc)
    c._lt_place = pl
    dst = ltm.dst_mesh(t.mesh, t.frame, region if plan["mask"] != "none" else None, h)
    cache: dict = {}
    loads, info = _plan_loads(c, plan, BASELINE, dst, None, cache)
    state, msg = _lt_far_text(L, info)
    if state == "LT_TRANSFER_FAILED":
        raise EslError("BASELINE_FAILED", f"{msg} — 셀 방식을 고르거나 기준 모델을 확인하세요")
    warns = [_lt_warn_text(w) for w in info["warnings"]] + ([msg] if msg else [])
    ldoc = _lt_ldoc(c, plan, pl)
    ldoc["warnings"] = warns + pinfo
    ldoc["shapes"].append(_lt_row(c, BASELINE, info, region=None if region is None else
                                  {"n_in": int(np.sum(region)), "n_out": int(np.size(region) - np.sum(region))}))
    if plan["reuse"] == "once" and tp.alt_designs(L, plan):          # LT-20: alt 하중도 베이스라인 1회
        al, _ = _plan_loads(c, plan, BASELINE, dst, tp.alt_variant(L), cache)
        mg.save_npz_det(c.writer.guard(c.p("prep", LT_LOADS_ALT)),
                        {"node_id": np.asarray(t.mesh["node_id"], dtype=np.int64),
                         "entry_ids": np.asarray([str(e) for e, _ in al]), "F": np.stack([f for _, f in al])})
    c.write_json(os.path.join("prep", LT_JSON), U.jsonable(ldoc))
    c._lt_inp_rec = U.jsonable({**tp.public(L), "plan": plan["id"], "placement": pl, "fast_path": info["fast_path"]})
    linfo = {"method": info["variant"], "fast_path": info["fast_path"],
             "per_entry": U.jsonable([{"entry_id": p["entry_id"], "strategy": p["strategy"], "dF_rel": p.get("dF_rel"),
                                       "dM_rel": p.get("dM_rel"), "far_frac": p.get("far_frac")}
                                      for p in info["per_esl"]]),
             "warnings": warns}
    return loads, linfo


# ---------------------------------------------------------------- ④ 전용(지지 이전·영역 — compare_lt)
def _lt_shape_dir(c: Ctx, did: str) -> str:
    return c.p("prep", "shapes", did)


def _lt_load_region(c: Ctx, did: str):
    p = os.path.join(_lt_shape_dir(c, did), LT_REGION_NPZ)
    if not os.path.isfile(p):
        return None
    return np.asarray(U.load_npz(p)["region"], bool)


def _lt_save_region(c: Ctx, did: str, region) -> None:
    d = _lt_shape_dir(c, did)
    p = os.path.join(d, LT_REGION_NPZ)
    if region is None:
        if os.path.isfile(p):
            os.remove(c.writer.guard(p))
        return
    c.writer.makedirs(d)
    mg.save_npz_det(c.writer.guard(p), {"region": np.asarray(region, bool)})


def _lt_prep_doc(c: Ctx) -> dict:
    p = c.p("prep", LT_JSON)
    return U.read_json(p) if os.path.isfile(p) else {}


def _lt_dst(c: Ctx, tgt, region, h: float) -> dict:
    return ltm.dst_mesh(tgt.mesh, tgt.frame, region, h)


def _lt_file_cache(c: Ctx, dst: dict, did: str | None) -> tuple[dict, str | None, str]:
    """④ W 파일 캐시(prep/shapes/<did>/transfer.npz, 키 = 대상 sha·work 설정) → run_transfer_plan cache dict."""
    L = _lt(c)
    key = clt.work_key(dst["mesh"], dst["elem_mask"], L["work"], dst["h"])
    path = None if did is None else os.path.join(_lt_shape_dir(c, did), LT_TRANSFER_NPZ)
    W = clt.load_work(path, key) if path else {}
    m = _lt_method(c)
    return {ltm.cache_key(sha, dst, None, m): w for sha, w in W.items()}, path, key


def _lt_save_cache(c: Ctx, cache: dict, path: str | None, key: str) -> None:
    if cache and path:
        c.writer.makedirs(os.path.dirname(path))
        clt.save_work(path, {k[0]: w for k, w in cache.items()}, key, c.writer)


def _lt_supports(c: Ctx, t, mesh: dict, did: str, region, h: float, ref_sup: list | None) -> tuple:
    """LT-7 지지 → (compare_target, 지지 정보). d000 = 영역 auto, 형상 = transfer(실패 → 영역 auto + fallback)."""
    L = _lt(c)
    if did == BASELINE or L["support"] == "auto" or not ref_sup:
        tgt = sc.compare_target(mesh, t.frame, region=region)
        return tgt, {"mode": "auto", "max_dist_mm": None}
    tol = float(L["support_tol_mm"]) if L.get("support_tol_mm") is not None else 2.0 * float(h)
    sup, info = clt.transfer_supports(ref_sup, mesh, region, tol)
    tgt = sc.compare_target(mesh, t.frame, supports=sup)
    return tgt, info


def _lt_design(c: Ctx, t, did: str, variant=None):
    """④ BD_EVAL·view3d: 형상 메시·영역(prep)·지지(prep 기록, 없으면 다시)·하중 → (Target, 영역, loads, info)."""
    bmeta = U.read_json(c.p("prep", "base.json"))
    h = _lt_h(c, bmeta)
    mesh = dict(t.mesh) if did == BASELINE else mg.load_mesh(_cmp_mesh_dir(c, did))
    reg = _lt_load_region(c, did)
    pdoc = _lt_prep_doc(c)
    row = next((x for x in pdoc.get("shapes") or [] if x.get("id") == did), None)
    nodes = ((row or {}).get("supports") or {}).get("nodes")
    if nodes:
        tgt = sc.compare_target(mesh, t.frame, supports=[(int(s["node_id"]), str(s["dof"])) for s in nodes])
    else:
        ref = next((x for x in pdoc.get("shapes") or [] if x.get("id") == BASELINE), None)
        tgt, _ = _lt_supports(c, t, mesh, did, reg, h, ((ref or {}).get("supports") or {}).get("nodes"))
    dst = _lt_dst(c, tgt, reg, h)
    cache, _p, _k = _lt_file_cache(c, dst, did)
    loads, info = _plan_loads(c, _lt_plan(c), did, dst, variant, cache)
    c._lt_last = {"did": did, "dst": dst, "cache": cache, "info": info, "region": reg}
    return tgt, reg, loads, info
