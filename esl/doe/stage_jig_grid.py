"""강성 스터디 단계 — 격자 지그: 메시가 다른 형상에 지그 변위·힘을 3 mm 격자로 옮겨 평가·순위·경고(켜짐·준비 판정은 stage_sources).
층: 아래(쓰는 것) = stage_common·stage_load·stage_stiffness·stage_region·stage_jig·stage_sources·stage_jig_methods.
위(쓰는 곳) = stage_rank·stage_design·stage_scene·stage_jig_view·stage_jig_post·stage_compare_load·stage_compare_post 등 8개.
계산은 esl.mech.grid_map·esl.doe.jig_grid(라이브러리 비교와 공용). 계약: esl_jig_grid_map.md, esl_tstar_manual_jig_force.md.
"""
from __future__ import annotations

import os
import time

import numpy as np

from esl.doe import settings
from esl.doe import evaluate as ev
from esl.doe import jig_grid as jgm
from esl.doe import load_transfer as ltm
from esl.doe import mesh_gmsh as mg
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import BASELINE, Ctx, _cmp_text, _lt_plan, design_dir
from esl.doe.stage_jig import _jig_snap
from esl.doe.stage_jig_methods import _jig_pe
from esl.doe.stage_load import _lt_ents, _lt_h, _lt_placement, _plan_loads
from esl.doe.stage_region import _ev_cfg, _ev_mask
from esl.doe.stage_sources import JG_JSON, _jg_doc, _jg_methods, _jg_raw, _jg_ready, _jg_run_doc, _jg_runs, _jig_plan
from esl.doe.stage_stiffness import _sm
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.24.8 격자 지그(esl_jig_grid_map.md — 순수 모듈 esl.mech.grid_map,
# 계획 열 jig_fix grid·jig_ctx shape). 다른 메시 계획(④·옛 ③)에서 Case 지그(04_esl 맞춤 하중·tie·g·스프링 k)를 cell_mm 공통 격자로 형상마다
# 사상해 지그 변위·스프링 방식으로 푼다. 호출부는 지그 종류 값(_jg_kind = tp.jig_kind)만 읽는다 — 시나리오 이름 분기 없음.
JG_DIR = "jig_grid"                                # prep/jig_grid/g<k>.npz
JG_LOAD_KEYS = jgm.LOAD_KEYS                       # v0.25.4: 본문 = esl.doe.jig_grid(모드 무관 모듈 — §3.1)
JG_RANGES = {"tie_capture_rel": (0.0, 1.0, True, False), "tie_normal_deg": (0.0, 90.0, True, True),
             "tie_miss_frac_max": (0.0, 1.0, False, False), "sample_normal_deg": (0.0, 90.0, True, False),
             "noise_floor_min": (0.0, 0.2, False, False), "noise_floor_mismatch": (0.0, 0.2, False, False),
             "mesh_tri_frac_warn": (0.0, 1.0, True, False)}


def _jg_cfg(c: Ctx) -> dict:
    """계산용 격자 설정 = DEFAULTS rank.jig_grid 위에 스냅샷 원본(해시는 원본 — _cfg_hash). 범위 밖 = CONFIG_INVALID(§7.1).
    v0.25.2(esl_tstar_manual_jig_force.md §3.6): grid_map.LEGACY_ABSENT 키(tie_force)는 스냅샷 원본에 있을 때만 — 없으면(옛 스냅샷)
    DEFAULTS 에서 채우지 않고 그 값(None = 강제 부여 끔, 옛 결과·해시 바이트 불변). 있으면 DEFAULTS 블록 위에 합쳐 검증(check_tie_force)."""
    from esl.doe import check_tie_force
    from esl.mech import grid_map as gm
    raw = _jg_raw(c) or {}
    g = {**settings()["rank"]["jig_grid"], **raw}
    for k, v in gm.LEGACY_ABSENT.items():
        g[k] = check_tie_force(raw[k], f"스냅샷 rank.jig_grid.{k}") if k in raw else v

    def num(k):
        v = g.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not np.isfinite(float(v)):
            raise EslError("CONFIG_INVALID", f"rank.jig_grid.{k} = {v!r}")
        return float(v)
    lo = float(c.cfg["load_transfer"]["cell_min_mm"])
    cm = num("cell_mm")
    if not lo <= cm <= tp.CELL_MAX_MM:
        raise EslError("CONFIG_INVALID", f"rank.jig_grid.cell_mm {cm:g} ∉ [{lo:g}, {tp.CELL_MAX_MM:g}]")
    cv = g.get("conv_mm") or []
    if not isinstance(cv, list) or len(cv) > 3 or any(isinstance(x, bool) or not isinstance(x, (int, float))
                                                      or not lo <= float(x) <= tp.CELL_MAX_MM or float(x) == cm for x in cv):
        raise EslError("CONFIG_INVALID", f"rank.jig_grid.conv_mm {cv!r}(≤ 3개, 각 {lo:g}..{tp.CELL_MAX_MM:g}, cell_mm 와 다름)")
    for k, (a, b, lo_open, hi_open) in JG_RANGES.items():
        v = num(k)
        if (v <= a if lo_open else v < a) or (v >= b if hi_open else v > b):
            raise EslError("CONFIG_INVALID", f"rank.jig_grid.{k} = {v:g}")
    if not num("tie_capture_rel") <= num("tie_snap_rel") <= 2.0:
        raise EslError("CONFIG_INVALID", "rank.jig_grid.tie_snap_rel ∉ [tie_capture_rel, 2]")
    nb = g.get("sample_nbr")
    if isinstance(nb, bool) or not isinstance(nb, int) or not 1 <= nb <= 3:
        raise EslError("CONFIG_INVALID", f"rank.jig_grid.sample_nbr {nb!r} ∉ 1..3")
    for k in ("area_ratio_warn", "mesh_h_ratio_warn"):
        if num(k) <= 1.0:
            raise EslError("CONFIG_INVALID", f"rank.jig_grid.{k} ≤ 1")
    for k in ("conv_warn", "frame_shift_warn", "load_resid_warn", "tie_force_far_warn_mm"):
        if num(k) <= 0.0:
            raise EslError("CONFIG_INVALID", f"rank.jig_grid.{k} ≤ 0")
    g["conv_mm"] = [float(x) for x in cv]
    return g


def _jg_U(raw: dict, P, frames) -> dict:
    """엔트리 1개의 프레임 열 변위 — 본문 ``jig_grid.frame_disp``(v0.25.4 이동)."""
    return jgm.frame_disp(raw, P, frames)


def _jg_mesh_of_raw(raw: dict) -> dict:
    return jgm.mesh_of_raw(raw)


def _jg_sup_x(raw: dict) -> np.ndarray | None:
    """엔트리 3-2-1 A 좌표 — 본문 ``jig_grid.sup_x``."""
    return jgm.sup_x(raw)


def _jg_text(code: str, **kw) -> str:
    return _cmp_text(code, **kw)


def _jg_note(method_name: str | None) -> str:
    """SOURCE_MISSING {rank_note}: 다음 ok 방식이 있으면 "순위는 지그 {방식} 방식으로 매깁니다", 없으면 "지금은 재풀이(solve) 순위입니다"."""
    from esl.doe import message
    return message("JG_RANK_NOTE_NEXT").format(method=method_name) if method_name else message("JG_RANK_NOTE_SOLVE")


def _jg_prep(c: Ctx, t, echo=None) -> list:
    """BD_LOADS(④ _cmp_loads_lt 끝·옛 ③ bd_loads 끝) — 엔트리·방식마다 Case 지그 find → 원천 묶음 → 격자 값(grid_map.build_group) →
    prep/jig_grid/g<k>.npz + prep/jig_grid.json. 예외·없음 = 그 방식 fallback(JIG_GRID_SOURCE_MISSING) — BD_LOADS 실패로 만들지 않음.
    반환 = 경고 문자열."""
    from esl.library import source_load as srcl
    from esl.mech import grid_map as gm
    from esl.mech import jig_bc
    t0 = time.monotonic()
    cfg = _jg_cfg(c)
    s = float(cfg["cell_mm"])
    ms = _jg_methods(c)
    plan = _lt_plan(c)
    ents = _lt_ents(c)
    labels = {e["id"]: e.get("label") or e["id"][:8] for e in c.D["entries"]}
    td_snap = _jig_plan(c)[0]
    warns: list = []
    info: list = []
    mdoc: dict = {}
    found: dict = {}
    miss: list = []
    for m in ms:
        row = jig_bc.METHODS[m]
        src = str(row["src"])
        rows, missing, first = [], [], None
        for e in ents:
            eid = str(e.meta.get("entry_id"))
            try:
                d, jd, f, bc, why = srcl.find(src, e.meta, e.raw)
            except EslError as exc:
                d = jd = f = bc = None
                why = f"{exc.code}: {exc.message}"
            if f is None or bc is None or jd is None:
                missing.append((eid, why))
                rows.append({"entry_id": eid, "source": None, "status": "missing", "reason": why})
                continue
            bci = jgm.index_bc(bc, e.raw["node_id"], f"Case {src}")
            found[(eid, src)] = {"jd": jd, "f": np.asarray(f, dtype=np.float64), "bc": bci}
            first = first or jd
            en_ = jd.get("energy") or {}
            kk = np.asarray(bc.get("sp_k", []), dtype=np.float64)
            rows.append({"entry_id": eid, "source": d, "status": "ok",
                         "npz_sha256": U.sha256_file(os.path.join(d, f"{src}.npz")),
                         "fit_mac": (jd.get("fit") or {}).get("mac"), "fit_umax_err": (jd.get("fit") or {}).get("umax_err"),
                         "recon_mac": (jd.get("recon") or {}).get("mac"), "C_mix": en_.get("C_mix"), "E": en_.get("E"),
                         "k_sum": float(kk.sum()) if row["tie_stiff"] != "hard" and kk.size else None})
        mdoc[src] = {"status": "ok" if not missing else "fallback",
                     "code": None if not missing else "JIG_GRID_SOURCE_MISSING",
                     "reason": None if not missing else missing[0][1], "method": m,
                     "tie_dofs": (first or {}).get("tie_dofs"), "spring": (first or {}).get("spring"), "entries": rows}
        miss += [(eid, m, why) for eid, why in missing]
    ok_m = [m for m in ms if mdoc[jig_bc.METHODS[m]["src"]]["status"] == "ok"]
    # 원천 묶음(§1.2) — 본문 = jig_grid.source_groups(찾기 = 위 루프, 묶음 키·sp_k 일치 확인은 모듈)
    items = []
    for e in ents:
        eid = str(e.meta.get("entry_id"))
        fd = {}
        for m in ok_m:
            src = jig_bc.METHODS[m]["src"]
            if (eid, src) in found:
                x = found[(eid, src)]
                fd[src] = {"doc": x["jd"], "f": x["f"], "bc": x["bc"]}
        items.append({"entry_id": eid, "raw": e.raw, "frame": e.meta["frame"], "found": fd})
    groups, dropped = jgm.source_groups(items, ok_m)
    for eid, m, why in dropped:                                 # 같은 묶음 sp_k 불일치 = 그 엔트리만 그 방식 fallback(§1.2)
        src = jig_bc.METHODS[m]["src"]
        found.pop((eid, src))
        for r_ in mdoc[src]["entries"]:
            if r_["entry_id"] == eid:
                r_.update(status="fallback", reason=why)
        miss.append((eid, m, why))
    gdocs = []
    c.writer.makedirs(c.p("prep", JG_DIR))
    for gi, g in enumerate(groups):
        _G, arr, gd = jgm.build(g, s, ok_m)
        rel = f"prep/{JG_DIR}/g{gi}.npz"
        mg.save_npz_det(c.writer.guard(c.p(*rel.split("/"))), {k: np.asarray(v) for k, v in arr.items()})
        gdocs.append({"g": gi, **gd, "npz": rel, "sha256": U.sha256_file(c.p(*rel.split("/")))})
        if g["tie_dofs"] != td_snap:
            info.append(f"tie 구속 성분 = Case 값 {g['tie_dofs']}(스냅샷 rank.jig.tie_dofs {td_snap} 와 다름)")
    ok_any = any(mdoc[jig_bc.METHODS[m]["src"]]["status"] == "ok" for m in ms) and bool(gdocs)
    nxt = next((jig_bc.METHODS[m]["name"] for m in ok_m), None)
    note = _jg_note(nxt)                          # v0.24.8 fix: 문구 원본 resources/doe_messages.json(조사 "방식으로" — "스프링 로" 오류 수정)
    rows_w = []
    for eid, m, why in miss:
        txt = _jg_text("JIG_GRID_SOURCE_MISSING", entry=labels.get(eid, eid), method=jig_bc.METHODS[m]["name"],
                       rank_note=note, reason=why)
        warns.append(txt)
        rows_w.append({"code": "JIG_GRID_SOURCE_MISSING", "message": txt, "entry": labels.get(eid, eid), "entry_id": eid,
                       "method": m, "reason": why})
    doc = {"schema": gm.SCHEMA, "status": "ok" if ok_any else "fallback",
           "code": None if ok_any else "JIG_GRID_SOURCE_MISSING", "cell_mm": s,
           "placement": {"kind": _lt_placement(c, plan).get("kind")},
           "frame_sha": ev.config_hash(ents[0].meta.get("frame")) if ents else None, "methods": mdoc, "groups": gdocs,
           "warnings": warns, "warning_rows": rows_w, "info": info, "seconds": round(time.monotonic() - t0, 3)}
    c.write_json(os.path.join("prep", JG_JSON), U.jsonable(doc))
    if echo is not None:
        echo(f"[bd_loads] 격자 지그 {s:g} mm · 묶음 {len(gdocs)} · 방식 "
             + ", ".join(f"{jig_bc.METHODS[m]['name']} {mdoc[jig_bc.METHODS[m]['src']]['status']}" for m in ms)
             + f" · {doc['seconds']:.2f}s")
    return warns


def _jg_prep_safe(c: Ctx, t, echo=None) -> list:
    """_jg_prep 실패 격리: 예외 = prep/jig_grid.json fallback(모든 방식) + 경고 — BD_LOADS 계속."""
    try:
        return _jg_prep(c, t, echo)
    except Exception as exc:                                    # noqa: BLE001 — 격자 지그 때문에 BD_LOADS 실패 금지
        from esl.mech import grid_map as gm
        from esl.mech import jig_bc
        err = exc.code if isinstance(exc, EslError) else f"{type(exc).__name__}: {exc}"[:300]
        ms = _jg_methods(c)
        w = [_jg_text("JIG_GRID_SOURCE_MISSING", entry="*", method=jig_bc.METHODS[m]["name"],
                      rank_note=_jg_note(None), reason=err) for m in ms]
        rows_w = [{"code": "JIG_GRID_SOURCE_MISSING", "message": t_, "entry": "*", "entry_id": None, "method": m, "reason": err}
                  for t_, m in zip(w, ms)]
        c.writer.makedirs(c.p("prep"))
        c.write_json(os.path.join("prep", JG_JSON), {"schema": gm.SCHEMA, "status": "fallback", "code": "JIG_GRID_SOURCE_MISSING",
                                                     "cell_mm": None, "placement": None, "frame_sha": None,
                                                     "methods": {jig_bc.METHODS[m]["src"]: {
                                                         "status": "fallback", "code": "JIG_GRID_SOURCE_MISSING", "reason": err,
                                                         "method": m, "tie_dofs": None, "spring": None, "entries": []}
                                                         for m in ms},
                                                     "groups": [], "warnings": w, "warning_rows": rows_w, "info": [],
                                                     "seconds": 0.0})
        return w


def _jg_merge_map(maps: list, cfg: dict | None = None) -> dict:
    """묶음별 map → 형상 map — 본문 ``jig_grid.merge_map``(v0.25.4 이동)."""
    return jgm.merge_map(maps, cfg)


def _jg_shape(c: Ctx, t, did: str, mesh: dict, sup: list, region, *, keep_u: bool = False, conv: bool = False,
              only: list | None = None) -> dict:
    """공용 실행기 어댑터(평가·d000 수렴·3D·다시 만들기 공용 — §2.3): 배치·R_pl·ŷ, 방식·엔트리 하중(_plan_loads cell(s) srcs=Case
    맞춤 하중), grid_map.run_shape(묶음마다). 형상 메시·지지·영역은 호출자가 그 모드 실행 함수로 준 값. 반환 {methods{src: {status, code,
    err, rows{eid}, pattern_sha, shared}}, map, factor, load{src: {eid: 행}}, u?, loads?, bc{src: {eid: BC}}, recon?, values?}."""
    from esl.mech import grid_map as gm
    from esl.mech import jig as mj
    from esl.mech import jig_bc
    doc = _jg_doc(c)
    if doc is None or doc.get("status") != "ok":
        raise EslError("JIG_GRID_SOURCE_MISSING", "prep/jig_grid.json 없음·fallback")
    cfg = _jg_cfg(c)
    s = float(doc.get("cell_mm") or cfg["cell_mm"])
    J = _sm(c)["jig"]
    plan = _lt_plan(c)
    ms = [m for m in _jg_methods(c) if (doc["methods"].get(jig_bc.METHODS[m]["src"]) or {}).get("status") == "ok"
          and (only is None or jig_bc.METHODS[m]["src"] in only)]
    ents = {str(e.meta.get("entry_id")): e for e in _lt_ents(c)}
    pl = _lt_placement(c, plan)
    last = getattr(c, "_lt_last", None) or {}
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    if last.get("did") == did and last.get("dst") is not None and \
            np.array_equal(np.asarray(last["dst"]["mesh"]["node_id"], dtype=np.int64), nid):
        dst, cache = last["dst"], last.get("cache") if last.get("cache") is not None else {}
    else:
        bmeta = U.read_json(c.p("prep", "base.json"))
        dst = ltm.dst_mesh(mesh, t.frame, region if plan["mask"] != "none" else None, _lt_h(c, bmeta, mesh))
        cache = {}
    o_ = np.argsort(nid)
    sup_idx = [(int(o_[np.searchsorted(nid, int(n), sorter=o_)]), str(d)) for n, d in sup]
    omega = ltm.active_nodes(mesh, region) if plan["sm_omega"] != "all" and region is not None else None
    evm = _ev_mask(c, mesh)
    srcs = [str(jig_bc.METHODS[m]["src"]) for m in ms]
    frames = sorted({str(jig_bc.METHODS[m]["frame"]) for m in ms})
    raws = {eid: e.raw for eid, e in ents.items()}

    def load_fn(sl, variant):                                     # 공용 실행기 하중 자리(_plan_loads — 계획 배치·셀 전달)
        return _plan_loads(c, plan, did, dst, variant, cache, srcs=sl)
    results, recons = [], []
    for g in doc["groups"]:
        z = U.load_npz(c.p(*g["npz"].split("/")))
        eids = [str(e) for e in g["entry_ids"]]
        e0 = ents[eids[0]]
        fr_A = e0.meta["frame"]
        G = gm.group_from_arrays(z, fr_A, s)
        values = None
        if conv and cfg["conv_mm"]:
            def values(z=z, eids=eids, e0=e0, fr_A=fr_A, G=G):    # 하중 전달 뒤(옛 순서 — 전달 캐시 순서 그대로)
                vals = []
                XA = np.asarray(e0.raw["x0"], dtype=np.float64)
                wA = mj.node_weights(_jg_mesh_of_raw(e0.raw))
                P = G["skel"]["idx"]
                Ufr = {fr: np.stack([_jg_U(ents[eid].raw, P, [fr])[fr] for eid in eids], axis=0) for fr in frames}
                for s2 in cfg["conv_mm"]:
                    GF2 = gm.grid_frame(fr_A, s2)
                    f2 = gm.build_field(GF2, XA, wA, Ufr)
                    l2 = {}
                    for src in srcs:
                        okv = np.asarray(z[f"ok_{src}"], bool) if f"ok_{src}" in z else np.ones(len(eids), bool)
                        sl = [ltm.src_load(eid, ents[eid].raw, np.asarray(z[f"f_{src}"][k], dtype=np.float64), fr_A)
                              for k, eid in enumerate(eids) if okv[k]]
                        if sl:
                            l2[src], _ = _plan_loads(c, plan, did, dst, ("cell", float(s2)), cache, srcs=sl)
                    vals.append({"key": float(s2), "loads": l2, "field": f2, "GF": GF2})
                return vals
        gr = jgm.run_group(mesh, sup_idx, G, z, eids, raws=raws, methods=ms, cell_mm=s, placement=pl, frame_A=fr_A,
                           frame_dst=dst["frame"], load_fn=load_fn, tie_dofs=g["tie_dofs"], jig_params=J, cfg=cfg,
                           solver_cfg=c.solver_cfg(), omega=omega, ev_mask=evm, keep_u=keep_u or conv, values=values,
                           marks_max=int(c.cfg["view3d"]["jig_force_marks_max"]))
        rc: dict = {}
        if conv:                                                  # d000 재현: u_S(파트 Kabsch 제거) vs ũ_rel(형상 노드 복셀 표본)
            for src in srcs:
                for eid, u in ((gr["res"].get("u") or {}).get(src) or {}).items():
                    k = eids.index(eid)
                    sf = gm.sample_field(G["field"], G["GF"], gr["Xs_A"],
                                         np.asarray(mj.node_weights(mesh)["normal"]) @ gr["R"], "part", k,
                                         nbr=int(cfg["sample_nbr"]), normal_deg=float(cfg["sample_normal_deg"]))
                    rc.setdefault(src, {})[eid] = gm.recon(mesh["x0"], u, sf["u"] @ gr["R"].T, omega)
        results.append(gr)
        recons.append(rc)
    return jgm.merge(results, cfg, srcs, keep_u=keep_u, recon=recons)


def _jg_conv(cfg: dict, res: dict) -> dict:
    """d000 격자 크기 수렴(§4.2): 크기마다 방식별 최악 ΔΠ_s = |C_mix(s) − C_mix(cell)|/E_0, Δumax, MAC(u_s, u_cell)."""
    from esl.mech import grid_map as gm
    out: dict = {}
    for src, m_ in res["methods"].items():
        rows = []
        for s2 in cfg["conv_mm"]:
            vv = (res["values"].get(float(s2)) or {}).get(src) or {}
            dp, du, mc = [], [], []
            for eid, r0 in m_["rows"].items():
                rv = vv.get(eid)
                if rv is None or not r0["E"] > 0:
                    continue
                dp.append(abs(rv["C_mix"] - r0["C_mix"]) / r0["E"])
                du.append(abs(rv["umax"] - r0["umax"]) / r0["umax"] if r0["umax"] > 0 else 0.0)
                u0 = (res["u"].get(src) or {}).get(eid)
                if u0 is not None:
                    mv = gm.mac(rv["u"], u0)
                    if mv is not None:
                        mc.append(float(mv))
            rows.append({"cell_mm": float(s2), "dpi_max": max(dp) if dp else None, "dumax_max": max(du) if du else None,
                         "mac_min": min(mc) if mc else None})
        out[src] = rows
    return out


def _jg_apply(c: Ctx, t, did: str, mesh: dict, sup: list, loads: list, region, r: dict) -> list:
    """bd_eval 훅(grid): 방식마다 per_esl C_<pe>·umax_<pe>·WF_<pe>·Wg_<pe>(·umax_<pe>_ev) — C_<pe> = E_0 + (C_mix,d − C_mix,0)(기준 d000),
    run/designs/<did>/jig_grid.json, d000 이면 c._jig_status(result.json sm.jig). 예외 = 그 형상 키 null + JIG_DESIGN_FAILED(d000 = 경고 +
    방식 fallback — BASELINE_FAILED 금지). 반환 = 경고 문자열."""
    from esl.mech import grid_map as gm
    from esl.mech import jig_bc
    t0 = time.monotonic()
    warns: list = []
    infos: list = []
    ms = _jg_methods(c)
    srcs = [str(jig_bc.METHODS[m]["src"]) for m in ms]
    cfg = _jg_cfg(c)
    doc = _jg_doc(c)
    res = None
    err = None
    try:                                                        # v0.24.8 fix JG-23: 형상 메시 통계(기준 d000 과 메시 방식 비교 — BD_POST)
        mstat = gm.mesh_stats(mesh)
    except Exception:                                           # noqa: BLE001 — 진단 때문에 형상 평가 실패 금지
        mstat = None
    if doc is None or doc.get("status") != "ok":
        err = "JIG_GRID_SOURCE_MISSING"
    else:
        try:
            res = _jg_shape(c, t, did, mesh, sup, region, conv=did == BASELINE)
        except Exception as exc:                                # noqa: BLE001 — 격자 지그 때문에 형상 평가 실패 금지
            err = exc.code if isinstance(exc, EslError) else f"{type(exc).__name__}: {exc}"[:300]
            warns.append(_jg_text("JIG_DESIGN_FAILED", did=did, stage="grid", err=err))
    ref: dict = {}
    if res is not None:
        if did == BASELINE:
            ref = {s_: res["methods"][s_]["rows"] for s_ in res["methods"] if res["methods"][s_]["status"] == "ok"}
        else:
            d0 = _jg_run_doc(c, BASELINE) or {}
            for s_, md in (d0.get("methods") or {}).items():
                if md.get("status") == "ok":
                    ref[s_] = {e["entry_id"]: e for e in md.get("entries") or []}
    ev_on = _ev_cfg(c) is not None
    mdoc: dict = {}
    for m, src in zip(ms, srcs):
        pe = _jig_pe(src)
        rm = (res or {}).get("methods", {}).get(src)
        pst = ((doc or {}).get("methods") or {}).get(src) or {}
        if rm is None:
            st = {"status": "fallback" if pst.get("status") != "ok" else "failed",
                  "code": pst.get("code") or ("JIG_DESIGN_FAILED" if err else "JIG_GRID_SOURCE_MISSING"), "rows": {}}
        else:
            st = rm
            if rm["status"] != "ok" and rm["code"] != "JIG_GRID_TIE_MISS":     # tie 놓침은 아래 map 경고 1건
                code = rm["code"] or "JIG_DESIGN_FAILED"
                warns.append(_jg_text(code, did=did, stage=f"grid {m}", err=rm.get("err") or "", rigid_free="", comp=""))
        rows = st.get("rows") or {}
        if did != BASELINE and st.get("status") == "ok" and src not in ref and pst.get("status") == "ok":
            warns.append(_jg_text("JIG_GRID_NO_REF", method=jig_bc.METHODS[m]["name"], err="d000 격자 지그 없음"))
        if did == BASELINE and st.get("status") != "ok" and pst.get("status") == "ok":
            warns.append(_jg_text("JIG_GRID_NO_REF", method=jig_bc.METHODS[m]["name"], err=st.get("code")))
        for p in r["per_esl"]:
            eid = p["entry_id"]
            row = rows.get(eid)
            rf = (ref.get(src) or {}).get(eid)
            ok = row is not None and rf is not None and float(rf["E"]) > 0
            p[f"C_{pe}"] = float(jig_bc.per_esl_C(row["C_mix"], rf["C_mix"], rf["E"])) if ok else None
            p[f"umax_{pe}"] = float(row["umax"]) if ok else None
            p[f"WF_{pe}"] = float(row["W_F"]) if ok else None
            p[f"Wg_{pe}"] = float(row["W_g"]) if ok else None
            if ev_on:
                p[f"umax_{pe}_ev"] = float(row["umax_ev"]) if ok and row.get("umax_ev") is not None else None
        ld = (res or {}).get("load", {}).get(src) or {}
        mdoc[src] = {"status": st.get("status"), "code": st.get("code"), "pattern_sha": st.get("pattern_sha"),
                     "shared_factor": bool(st.get("shared")),
                     "entries": [{"entry_id": eid, **rows[eid], "load": ld.get(eid)} for eid in rows]}
        for eid, lr in ld.items():
            dF, dM = float(lr.get("dF_rel") or 0.0), float(lr.get("dM_rel") or 0.0)
            if max(dF, dM) > float(cfg["load_resid_warn"]):
                warns.append(_jg_text("JIG_GRID_LOAD_RESID", did=did, dF=f"{dF:.2e}", dM=f"{dM:.2e}",
                                      tol=f"{float(cfg['load_resid_warn']):g}"))
    mp = (res or {}).get("map")
    if mp:
        tt, smp = mp["tie"], mp["sample"]
        if "n_force" in tt:                                     # v0.25.2 강제 부여 스냅샷(§3.5): 강제·먼 강제·못 붙임 경고
            warns += _jg_force_warns(did, tt, cfg)
        elif tt.get("n_miss"):
            fail = tt["n_clusters"] and tt["n_miss"] / tt["n_clusters"] > float(cfg["tie_miss_frac_max"])
            warns.append(_jg_text("JIG_GRID_TIE_MISS", did=did, n_miss=tt["n_miss"], n_clusters=tt["n_clusters"],
                                  fail=" — 이 형상은 격자 지그 순위에서 빠집니다" if fail else ""))
        if tt.get("n_snap"):                                    # v0.24.8 fix JG-24: 1노드 snap 클러스터 = 형상 경고(순위 행 경고 수에 보임)
            warns.append(_jg_text("JIG_GRID_TIE_SNAP_SHAPE", did=did, n=int(tt["n_snap"])))
        if _jg_area_out(tt, float(cfg["area_ratio_warn"])):
            infos.append(_jg_area_text(did, tt, float(cfg["area_ratio_warn"])))
        if smp.get("n_outside"):
            infos.append(_jg_text("JIG_GRID_OUTSIDE", did=did, n=smp["n_outside"]))
        tol = float(cfg["frame_shift_warn"]) * float(cfg["cell_mm"])
        if mp.get("frame_shift_mm") is not None and mp["frame_shift_mm"] > tol:
            infos.append(_jg_text("JIG_GRID_FRAME_SHIFT", did=did, mm=f"{mp['frame_shift_mm']:.3g}", tol=f"{tol:.3g}"))
    out = {"did": did, "schema": gm.RUN_SCHEMA, "status": "ok" if res is not None and any(
        v.get("status") == "ok" for v in mdoc.values()) else "failed", "code": err, "methods": mdoc,
        "map": None if not mp else {"tie": mp["tie"], "sample": mp["sample"], "frame_shift_mm": mp.get("frame_shift_mm"),
                                    "sup_shift_mm": mp.get("sup_shift_mm")},
        "factor": (res or {}).get("factor") or {"n": 0, "seconds": 0.0}, "warnings": warns, "info": infos, "mesh": mstat}
    if did == BASELINE and res is not None:
        rec = {}
        for src, rr in res["recon"].items():
            macs = [x["mac"] for x in rr.values() if x.get("mac") is not None]
            errs = [abs(x["umax_err"]) for x in rr.values() if x.get("umax_err") is not None]
            rec[src] = {"mac_min": min(macs) if macs else None, "umax_err_max": max(errs) if errs else None}
        out["recon"] = rec
        out["conv"] = _jg_conv(cfg, res)
        st = {src: ({"status": "ok", "code": None} if mdoc[src]["status"] == "ok"
                    else {"status": "fallback", "code": mdoc[src]["code"] or "JIG_GRID_NO_REF"}) for src in srcs}
        head = next((v for v in st.values() if v["status"] == "ok"), next(iter(st.values()), {"status": "fallback",
                                                                                             "code": err}))
        c._jig_status = {**head, "methods": st}
    elif did == BASELINE:
        c._jig_status = {"status": "fallback", "code": err or "JIG_GRID_SOURCE_MISSING",
                         "methods": {src: {"status": "fallback", "code": err or "JIG_GRID_SOURCE_MISSING"} for src in srcs}}
    out["seconds"] = round(time.monotonic() - t0, 3)
    c.writer.makedirs(design_dir(c, did))
    U.write_json(c.writer.guard(os.path.join(design_dir(c, did), JG_JSON)), U.jsonable(out))
    return warns


def _jg_fmt(v, f: str = ".3g") -> str:
    return jgm.fmt(v, f)


def _jg_force_fields(did: str, tt: dict, cfg: dict) -> dict:
    """§3.5 강제 경고 문구 자리 값(형상 경고·스터디 요약 공용) — 본문 ``jig_grid.force_slots``(v0.25.4 이동)."""
    return {"did": did, **jgm.force_slots(tt, cfg["tie_force_far_warn_mm"])}


def _jg_force_warns(did: str, tt: dict, cfg: dict) -> list:
    """형상 경고(§3.5): JIG_GRID_TIE_FORCED(강제 ≥ 1) · JIG_GRID_TIE_FAR(먼 강제 ≥ 1 — 먼 순 상위 5곳) · JIG_GRID_TIE_UNPLACED(못 붙임 ≥ 1 —
    한도 문구는 한도를 준 설정만, 빠짐 꼬리 = 비율 > tie_miss_frac_max)."""
    out = []
    f = _jg_force_fields(did, tt, cfg)
    if f["n_force"]:
        out.append(_jg_text("JIG_GRID_TIE_FORCED", **f))
    if f["n_far"]:
        far_l = sorted((float(m["dist"]) for m in tt.get("marks") or [] if m.get("far")), reverse=True)[:5]
        out.append(_jg_text("JIG_GRID_TIE_FAR", did=did, n_far=f["n_far"], far=f["far"],
                            list=", ".join(_jg_fmt(x) for x in far_l)))
    n_m = int(tt.get("n_miss") or 0)
    if n_m:
        lim = (tt.get("force") or {}).get("limit_mm")
        fail = f["n_clusters"] and n_m / f["n_clusters"] > float(cfg["tie_miss_frac_max"])
        out.append(_jg_text("JIG_GRID_TIE_UNPLACED", did=did, n_miss=n_m, n_clusters=f["n_clusters"],
                            limit="" if lim is None else f"(거리 한도 {float(lim):g} mm)",
                            fail=" — 이 형상은 격자 지그 순위에서 빠집니다" if fail else ""))
    sh = tt.get("shift") or {}
    if sh.get("over"):                                      # 통합 INT-11: 구멍 위치가 한 방향으로 어긋남(마지막 — 앞 행 순서 불변)
        out.append(_jg_text("JIG_GRID_TIE_SHIFT", **_jg_shift_fields(did, sh)))
    return out


def _jg_shift_fields(did: str, sh: dict) -> dict:
    return {"did": did, **jgm.shift_slots(sh)}


def _jg_area_out(tt: dict, rw: float) -> bool:
    return (tt.get("area_ratio_min") is not None and tt["area_ratio_min"] < 1.0 / rw) or \
        (tt.get("area_ratio_max") is not None and tt["area_ratio_max"] > rw)


def _jg_area_text(did: str, tt: dict, rw: float) -> str:
    """JIG_GRID_AREA_RATIO 문구(배율 숫자 서식 = 유효 3자리, 스프링 없음 = –)."""
    return _jg_text("JIG_GRID_AREA_RATIO", did=did, lo=_jg_fmt(tt.get("area_ratio_min")), hi=_jg_fmt(tt.get("area_ratio_max")),
                    rmin=_jg_fmt(1.0 / rw), rmax=f"{rw:g}", kmin=_jg_fmt(tt.get("k_scale_min")), kmax=_jg_fmt(tt.get("k_scale_max")))


def _jg_mesh_sum(runs: dict, cfg: dict) -> dict | None:
    """v0.24.8 fix JG-23: 기준 d000 ↔ 형상 메시 비교 요약 {h_ref, h_min, h_max, tri_ref, tri_max, mismatch, n_shapes(다른 형상 수)}.
    d000 메시 통계가 없으면(옛 run 문서) None."""
    from esl.mech import grid_map as gm
    m0 = (runs.get(BASELINE) or {}).get("mesh")
    if not isinstance(m0, dict) or not m0.get("h"):
        return None
    hs, tris, bad = [], [], []
    for did, rd in runs.items():
        m = rd.get("mesh")
        if did == BASELINE or not isinstance(m, dict) or not m.get("h"):
            continue
        hs.append(float(m["h"]))
        tris.append(float(m["tri_frac"]))
        if gm.mesh_mismatch(m0, m, h_ratio_warn=float(cfg["mesh_h_ratio_warn"]), tri_frac_warn=float(cfg["mesh_tri_frac_warn"])):
            bad.append(did)
    return {"h_ref": float(m0["h"]), "h_min": min(hs) if hs else None, "h_max": max(hs) if hs else None,
            "tri_ref": float(m0["tri_frac"]), "tri_max": max(tris) if tris else None, "mismatch": bool(bad), "n_shapes": len(bad),
            "shapes": {did: {"h": float(runs[did]["mesh"]["h"]), "tri": float(runs[did]["mesh"]["tri_frac"])} for did in bad}}


def _jg_nf(c: Ctx, mesh_noise) -> float:
    """격자 순위 기본 noise_floor nf_base(§3) = max(방식·엔트리 최악 ΔΠ_5(conv_mm 중 가장 작은 크기 — 없으면 뺌), noise_floor_min,
    옛 ③ 메시 잡음 바닥). 기준 d000 과 메시 방식이 다른 형상의 nf_d 는 _jg_nf_shapes(fix JG-26 — 스터디 전체에 걸지 않음)."""
    cfg = _jg_cfg(c)
    vals = [float(cfg["noise_floor_min"])]
    if mesh_noise is not None:
        vals.append(float(mesh_noise))
    conv = (_jg_run_doc(c, BASELINE) or {}).get("conv") or {}
    if cfg["conv_mm"]:
        s5 = min(cfg["conv_mm"])
        dp = [r_["dpi_max"] for rows in conv.values() for r_ in rows
              if r_.get("cell_mm") == s5 and r_.get("dpi_max") is not None]
        if dp:
            vals.append(max(dp))
    return float(max(vals))


def _jg_nf_shapes(c: Ctx, results: list) -> dict:
    """fix JG-26 형상별 오차 범위: 기준 d000 과 메시 방식이 다른 형상(JG-23 판정) d 의 nf_d = max(nf_base, noise_floor_mismatch),
    같은 형상 = nf_base. c._jg_nf_by = {did: nf_d}(없으면 None), 그 형상 result 의 warnings 에 정보 JIG_GRID_MESH_MISMATCH_SHAPE 1건
    (다시 실행해도 1건 — 옛 줄을 지우고 넣음). 반환 = rank 인수({} = 인수 없음 — 메시가 모두 같으면 옛 호출 그대로)."""
    nf0 = getattr(c, "_jg_nf", None)
    ms_ = _jg_mesh_sum(_jg_runs(c), _jg_cfg(c)) if nf0 is not None else None
    by = {}
    if ms_ is not None and ms_["mismatch"]:
        nfm = max(float(nf0), float(_jg_cfg(c)["noise_floor_mismatch"]))
        by = {did: nfm for did in sorted(ms_["shapes"])}
    c._jg_nf_by = by or None
    tag = "JIG_GRID_MESH_MISMATCH_SHAPE"
    for r in results:
        ws = r.get("warnings")
        if ws is None or not isinstance(ws, list):
            if r["id"] not in by:
                continue
            ws = []
        kept = [w for w in ws if not (isinstance(w, str) and w.startswith(tag + ":"))]
        if r["id"] in by:
            sh = ms_["shapes"][r["id"]]
            kept.append(_jg_text(tag, did=r["id"], h=_jg_fmt(sh["h"]), tri=_jg_fmt(sh["tri"], ".2f"), h_ref=_jg_fmt(ms_["h_ref"]),
                                 tri_ref=_jg_fmt(ms_["tri_ref"], ".2f"), nf=f"{by[r['id']] * 100:.3g}"))
        if len(kept) != len(ws) or r["id"] in by:
            r["warnings"] = kept
    return {"noise_floor_by_id": by} if by else {}


def _jg_post(c: Ctx, S_: dict | None, labels: dict) -> tuple[dict, list]:
    """BD_POST 격자 지그 블록(result.json jig — §6): 기존 DoeJigOut 필드 + transfer "grid" + grid 요약 + methods{src: {…, grid}}."""
    from esl.mech import jig_bc
    J = _jig_snap(c) or {}
    cfg = _jg_cfg(c)
    th = {k: float(J[k]) for k in ("mac_min", "umax_err_max", "tie_rel_warn", "cancel_warn", "work_eff_min", "tie_spread_min")
          if k in J}
    doc = _jg_doc(c) or {}
    ms = _jg_methods(c)
    warns: list = list(doc.get("warnings") or [])
    runs = _jg_runs(c)
    d0 = runs.get(BASELINE) or {}
    meth: dict = {}
    macs, errs, n_jig = [], [], 0
    for g in doc.get("groups") or []:
        n_jig = max(n_jig, int(g.get("n_tie") or 0))
    for m in ms:
        src = str(jig_bc.METHODS[m]["src"])
        pm = (doc.get("methods") or {}).get(src) or {}
        ents = [e for e in pm.get("entries") or [] if e.get("status") == "ok"]
        fm = [float(e["fit_mac"]) for e in ents if e.get("fit_mac") is not None]
        fe = [float(e["fit_umax_err"]) for e in ents if e.get("fit_umax_err") is not None]
        rm = [float(e["recon_mac"]) for e in ents if e.get("recon_mac") is not None]
        macs += fm
        errs += fe
        n_ok = sum(1 for rd in runs.values() if ((rd.get("methods") or {}).get(src) or {}).get("status") == "ok")
        n_fail = sum(1 for rd in runs.values() if ((rd.get("methods") or {}).get(src) or {}).get("status") not in ("ok", None))
        rc = (d0.get("recon") or {}).get(src) or {}
        sp = pm.get("spring") or None
        ready = _jg_ready(c, src)
        meth[src] = {"method": m, "method_name": jig_bc.METHODS[m]["name"], "tie_dofs": pm.get("tie_dofs"),
                     "status": "ok" if ready else ("fallback" if pm.get("status") != "ok" else "fallback"),
                     "code": None if ready else (pm.get("code") or "JIG_GRID_NO_REF"), "detail": pm.get("reason"),
                     "fit_mac_min": min(fm) if fm else None, "fit_umax_err_max": max(fe) if fe else None,
                     "warnings": [], "limits": list(jig_bc.METHODS[m]["limits"]), "n_jig": n_jig, "bc": None,
                     "spring": sp,
                     "grid": {"n_ok": n_ok, "n_failed": n_fail, "case_recon_mac_min": min(rm) if rm else None,
                              "recon_mac_d000": rc.get("mac_min"), "recon_umax_err_d000": rc.get("umax_err_max"),
                              "alpha": None if sp is None else sp.get("alpha"),
                              "conv": [{"cell_mm": x["cell_mm"], "dpi_max": x["dpi_max"], "dumax_max": x["dumax_max"],
                                        "mac_min": x["mac_min"]} for x in (d0.get("conv") or {}).get(src) or []]}}
        if pm.get("status") == "ok" and not ready and ((d0.get("methods") or {}).get(src) or {}).get("status") != "ok":
            er_ = ((d0.get("methods") or {}).get(src) or {}).get("code") or "d000 없음"
            txt = _jg_text("JIG_GRID_NO_REF", method=jig_bc.METHODS[m]["name"], err=er_)
            warns.append(txt)
            c._jg_rows = {**(getattr(c, "_jg_rows", None) or {}),
                          txt: {"code": "JIG_GRID_NO_REF", "message": txt, "method": m, "reason": er_}}
    vals = lambda f: [v for rd in runs.values() for v in f(rd) if v is not None]      # noqa: E731
    tie = lambda rd: [((rd.get("map") or {}).get("tie") or {})]                        # noqa: E731
    ld = lambda rd: [e.get("load") or {} for md in (rd.get("methods") or {}).values() for e in md.get("entries") or []]  # noqa: E731
    miss = vals(lambda rd: [(t_.get("n_miss") or 0) / t_["n_clusters"] if t_.get("n_clusters") else None for t_ in tie(rd)])
    conv_rows = [x for rows in (d0.get("conv") or {}).values() for x in rows]
    if cfg["conv_mm"]:
        s5 = min(cfg["conv_mm"])
        dp5 = [x["dpi_max"] for x in conv_rows if x["cell_mm"] == s5 and x.get("dpi_max") is not None]
        if dp5 and max(dp5) > float(cfg["conv_warn"]):
            txt = _jg_text("JIG_GRID_CONV", cell_mm=f"{float(cfg['cell_mm']):g}", mm=f"{s5:g}", dpi=f"{max(dp5):.3g}",
                           tol=f"{float(cfg['conv_warn']):g}")
            warns.append(txt)
            c._jg_rows = {**(getattr(c, "_jg_rows", None) or {}),
                          txt: {"code": "JIG_GRID_CONV", "message": txt, "cell_mm": float(s5), "dpi_max": float(max(dp5)),
                                "tol": float(cfg["conv_warn"])}}
    mn = lambda xs: min(xs) if xs else None      # noqa: E731
    mx_ = lambda xs: max(xs) if xs else None     # noqa: E731
    grid = {"cell_mm": doc.get("cell_mm"), "n_groups": len(doc.get("groups") or []), "n_shapes": len(runs),
            "n_shapes_failed": sum(1 for rd in runs.values() if rd.get("status") != "ok"),
            "tie_miss_max": mx_(miss), "tie_area_ratio_min": mn(vals(lambda rd: [t_.get("area_ratio_min") for t_ in tie(rd)])),
            "tie_area_ratio_max": mx_(vals(lambda rd: [t_.get("area_ratio_max") for t_ in tie(rd)])),
            "k_scale_min": mn(vals(lambda rd: [t_.get("k_scale_min") for t_ in tie(rd)])),
            "k_scale_max": mx_(vals(lambda rd: [t_.get("k_scale_max") for t_ in tie(rd)])),
            "noise_floor": getattr(c, "_jg_nf", None),
            "noise_floor_mismatch_applied": [{"id": did, "noise_floor": v} for did, v in sorted((getattr(c, "_jg_nf_by", None) or {}).items())],
            "load_dF_max": mx_(vals(lambda rd: [x.get("dF_rel") for x in ld(rd)])),
            "load_dM_max": mx_(vals(lambda rd: [x.get("dM_rel") for x in ld(rd)])),
            "corr_rel_max": mx_(vals(lambda rd: [x.get("corr_rel") for x in ld(rd)])),
            "small_frac_max": mx_(vals(lambda rd: [x.get("small_frac") for x in ld(rd)])),
            "frame_shift_max_mm": mx_(vals(lambda rd: [(rd.get("map") or {}).get("frame_shift_mm")])),
            "sample_outside_max": mx_(vals(lambda rd: [((rd.get("map") or {}).get("sample") or {}).get("n_outside")])),
            "warnings": list(doc.get("info") or [])}
    if cfg.get("tie_force") is not None:                   # v0.25.2 §6.3: 강제·참고용 형상 수(강제 부여 스냅샷만)
        grid["n_forced_shapes"] = sum(1 for rd in runs.values() if ((rd.get("map") or {}).get("tie") or {}).get("n_force"))
        grid["n_ref_shapes"] = sum(1 for rd in runs.values() if ((rd.get("map") or {}).get("tie") or {}).get("ref"))
    sw = _jg_study_warns(c, runs, cfg)                     # v0.24.8 fix JG-23·24: 메시 차이·체결부 잡기 요약(스터디 경고 + grid.warnings)
    ms_ = _jg_mesh_sum(runs, cfg)
    grid["mesh"] = None if ms_ is None else {k: ms_[k] for k in ("h_ref", "h_min", "h_max", "tri_ref", "tri_max", "mismatch")}
    warns += sw
    grid["warnings"] += sw
    any_ok = any(v["status"] == "ok" for v in meth.values())
    poor = any_ok and ((macs and min(macs) < th.get("mac_min", 0.0)) or (errs and max(errs) > th.get("umax_err_max", 1e9)))
    if poor:
        warns.append(_cmp_text("JIG_FIT_POOR", detail=f"Case 지그 맞춤 MAC {min(macs):.3f}·umax 오차 {max(errs) * 100:.1f} %"))
    blk = {"status": ("poor" if poor else "ok") if any_ok else "fallback",
           "code": None if any_ok else (doc.get("code") or "JIG_GRID_NO_REF"),
           "region_source": None, "n_jig": n_jig, "n_regions": 0, "n_contact": 0, "n_patch": 0,
           "fit_mac_min": min(macs) if macs else None, "fit_umax_err_max": max(errs) if errs else None,
           "fit_mac_min_nomodes": None, "fit_umax_err_max_nomodes": None, "cancel_rel_max": None, "fit_work_eff_min": None,
           "tie_rel_max": None, "tie_spread": None, "n_modes": 0, "hz_jig": [], "hz_321": None, "hz_ratio": None, "th": th,
           "entries": [], "transfer": "grid", "grid": grid, "tie_dofs": next((v["tie_dofs"] for v in meth.values()
                                                                           if v.get("tie_dofs")), None),
           "methods": meth}
    return blk, warns


def _jg_study_warns(c: Ctx, runs: dict, cfg: dict) -> list:
    """스터디 요약 경고(v0.24.8 fix JG-23·24 — 형상별 jig_grid.json 에만 있던 것을 올림): 정보 JIG_GRID_MESH_MISMATCH(기준과 메시 방식이 다른
    형상 있음), 경고 JIG_GRID_TIE_SNAP(1노드 snap 클러스터가 있는 형상 수·형상당 최대), JIG_GRID_TIE_MISS·JIG_GRID_AREA_RATIO(최악 형상 1건씩 —
    형상별 문구 그대로). 구조화 행(필드)은 c._jg_rows 로 _jg_warn_rows 가 붙임."""
    out: list = []

    def put(txt: str, row: dict):
        out.append(txt)
        c._jg_rows = {**(getattr(c, "_jg_rows", None) or {}), txt: {"code": txt.split(":", 1)[0], "message": txt, **row}}
    ms_ = _jg_mesh_sum(runs, cfg)
    if ms_ is not None and ms_["mismatch"]:
        nf = getattr(c, "_jg_nf", None)                      # fix JG-26: 메시가 다른 형상의 nf_d = max(nf_base, noise_floor_mismatch)
        nf = max(float(nf) if nf is not None else float(cfg["noise_floor_min"]), float(cfg["noise_floor_mismatch"]))
        f = {k: ms_[k] for k in ("n_shapes", "h_ref", "h_min", "h_max", "tri_ref", "tri_max")}
        put(_jg_text("JIG_GRID_MESH_MISMATCH", nf=f"{nf * 100:.3g}", **{k: _jg_fmt(v) for k, v in f.items() if k != "n_shapes"},
                     n_shapes=ms_["n_shapes"]), f)
    tie = {did: ((rd.get("map") or {}).get("tie") or {}) for did, rd in runs.items()}
    snap = {did: int(t_.get("n_snap") or 0) for did, t_ in tie.items() if t_.get("n_snap")}
    if snap:
        f = {"n_shapes": len(snap), "n_clusters_max": max(snap.values())}
        put(_jg_text("JIG_GRID_TIE_SNAP", **f), f)
    fon = {did: t_ for did, t_ in tie.items() if "n_force" in t_}     # v0.25.2 강제 부여 형상(§3.5 — 최악 형상 1건씩)
    if fon:
        frc = {did: t_ for did, t_ in fon.items() if t_.get("n_force") and t_.get("n_clusters")}
        if frc:
            did, t_ = max(frc.items(), key=lambda kv: (int(kv[1]["n_force"]) / int(kv[1]["n_clusters"]), kv[0]))
            fl = _jg_force_fields(did, t_, cfg)
            put(_jg_text("JIG_GRID_TIE_FORCED", **fl), {"did": did, "n_force": fl["n_force"], "n_clusters": fl["n_clusters"],
                                                       "n_far": fl["n_far"], "n_shapes": len(frc)})
        fars = {did: t_ for did, t_ in fon.items() if t_.get("n_far")}
        if fars:
            did, t_ = max(fars.items(), key=lambda kv: (int(kv[1]["n_far"]), kv[0]))
            put(_jg_force_warns(did, {**t_, "n_force": 0, "n_miss": 0}, cfg)[0], {"did": did, "n_far": int(t_["n_far"]),
                                                                                 "n_shapes": len(fars)})
        ums = {did: t_ for did, t_ in fon.items() if t_.get("n_miss") and t_.get("n_clusters")}
        if ums:
            did, t_ = max(ums.items(), key=lambda kv: (int(kv[1]["n_miss"]) / int(kv[1]["n_clusters"]), kv[0]))
            put(_jg_force_warns(did, {**t_, "n_force": 0, "n_far": 0}, cfg)[0],
                {"did": did, "n_miss": int(t_["n_miss"]), "n_clusters": int(t_["n_clusters"]), "n_shapes": len(ums)})
        shf = {did: t_ for did, t_ in fon.items() if (t_.get("shift") or {}).get("over")}
        if shf:                                             # 통합 INT-11: 구멍 위치 어긋남 최악 형상 1건
            did, t_ = max(shf.items(), key=lambda kv: (float(kv[1]["shift"]["mm"]), kv[0]))
            put(_jg_text("JIG_GRID_TIE_SHIFT", **_jg_shift_fields(did, t_["shift"])),
                {"did": did, "mm": float(t_["shift"]["mm"]), "n_shapes": len(shf)})
        if any(t_.get("ref") for t_ in fon.values()):
            put(_jg_text("JIG_GRID_TIE_HINT"), {"n_shapes": sum(1 for t_ in fon.values() if t_.get("ref"))})
    miss = {did: (int(t_["n_miss"]) / int(t_["n_clusters"]), t_) for did, t_ in tie.items()
            if t_.get("n_miss") and t_.get("n_clusters") and "n_force" not in t_}
    if miss:
        did, (fr, t_) = max(miss.items(), key=lambda kv: (kv[1][0], kv[0]))
        fail = fr > float(cfg["tie_miss_frac_max"])
        put(_jg_text("JIG_GRID_TIE_MISS", did=did, n_miss=t_["n_miss"], n_clusters=t_["n_clusters"],
                     fail=" — 이 형상은 격자 지그 순위에서 빠집니다" if fail else ""),
            {"did": did, "n_miss": int(t_["n_miss"]), "n_clusters": int(t_["n_clusters"]), "n_shapes": len(miss)})
    rw = float(cfg["area_ratio_warn"])

    def bad_area(t_):
        lo, hi = t_.get("area_ratio_min"), t_.get("area_ratio_max")
        return max(1.0 / lo if lo else 0.0, float(hi) if hi is not None else 0.0)
    area = {did: t_ for did, t_ in tie.items() if _jg_area_out(t_, rw)}
    if area:
        did, t_ = max(area.items(), key=lambda kv: (bad_area(kv[1]), kv[0]))
        put(_jg_area_text(did, t_, rw), {"did": did, "lo": t_.get("area_ratio_min"), "hi": t_.get("area_ratio_max"),
                                         "n_shapes": len(area)})
    return out


def _jg_warn_rows(c: Ctx, warns: list) -> list:
    """result.json warnings(grid 만): JIG_GRID_* 문자열 → {code, message(+ 필드)} — prep 의 SOURCE_MISSING 행은 entry·entry_id·
    method·reason 를 더함. 그 밖 경고는 그대로(옛·base 결과 바이트 불변 — 호출부가 grid 일 때만 부름)."""
    rows = {r_["message"]: r_ for r_ in (_jg_doc(c) or {}).get("warning_rows") or []}
    rows.update(getattr(c, "_jg_rows", None) or {})
    out = []
    for w in warns:
        if isinstance(w, str) and w.startswith("JIG_GRID_"):
            out.append(dict(rows.get(w) or {"code": w.split(":", 1)[0], "message": w}))
        else:
            out.append(w)
    return out


def _jg_cfg_hash(c: Ctx) -> str:
    """_cfg_hash keep["jig_grid"](grid 일 때만 — §7.2): 스냅샷 원본 hash_view·방식·kink·dup·prep/jig_grid.json(시간 키 제외) sha."""
    from esl.mech import grid_map as gm
    J = _sm(c)["jig"]
    doc = _jg_doc(c)
    prep = None
    if doc is not None:
        prep = ev.config_hash({k: v for k, v in doc.items() if k not in ("seconds",)})
    return ev.config_hash({"grid": gm.hash_view(_jg_raw(c)), "methods": _jg_methods(c),
                           "kink": float(J["normal_kink_deg"]), "dup": float(J["aux321_dup_deg"]), "prep": prep})
