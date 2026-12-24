"""강성 스터디 단계 — 지그 3D·진단 뷰: 출처별 순위 보기, 지그 진단·하중 정의 탭 자료, 지그 응답 3D(같은 메시·격자), 3D 다시 만들기.
층: 아래(쓰는 것) = stage_common·stage_stiffness·stage_jig·stage_sources·stage_jig_methods·stage_jig_grid·stage_rank 등 9개.
위(쓰는 곳) = stage_nodal_view·stage_compare_post·진입점 stages.
계약: esl_jig_view.md, esl_viewer_hv.md §8, esl_jig_case.md, esl_jig_grid_map.md.
"""
from __future__ import annotations

import os
import shutil
import time

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import paicad_io as pio
from esl.doe import rank as rk
from esl.doe import scenario as sc
from esl.doe.stage_common import BASELINE, Ctx, NOISE, _annotate, _cmp_doc, _lt_plan, _sens, design_dir
from esl.doe.stage_design import _jg_mesh_of
from esl.doe.stage_jig import JIG_NPZ, _jig, _jig_basis_of, _jig_doc, _jig_sm, _jig_surface
from esl.doe.stage_jig_grid import _jg_shape
from esl.doe.stage_jig_methods import _jig_bc_of
from esl.doe.stage_rank import _sm_post
from esl.doe.stage_scene import (
    SCENE_VIEW_JSON, _jig_support_rows, _jig_view_mesh, _post_results, _scn_begin, _scn_feed, _scn_finish,
    _scn_jig_grid_p, _scn_jig_p, _scn_wants)
from esl.doe.stage_sources import (
    RANK_SOURCES, _jg_any_ready, _jg_kind, _jg_out_counts, _jg_rank_marks, _jg_ready, _jig_any_ready, _jig_ready,
    _jig_src_ready, _src_need, _src_ready)
from esl.doe.stage_stiffness import SM_REF_NPZ
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.24.4 P2c 지그 3방식(esl_jig_case.md §7 — 새 스냅샷만)
def _jig_resp_rows(c: Ctx, mesh: dict, z, jidx, ld: list, keep: dict | None = None) -> list:
    """지그 3D 응답 행(u 포함): 옛 npz(BC 배열 없음) = ``design_response``(병진 고정 — 옛 그대로: ``factor`` + ``respond``), 새 npz = 저장
    BC(엔트리 값·바닥·k)로 같은 경계 재풀이(view 메시 = 기준 위상 — 같은 노드 순서). keep(v0.25.1) = 연 분해를 keep["h"] 에 남김(씬 묶음이
    같은 분해로 후진대입만 — ``_scn_jig_p(st=keep)``)."""
    from esl.doe import jig as jg
    if "bc_node" not in z:
        h = jg.factor(mesh, jidx, c.solver_cfg())              # = design_response(같은 분해·응답 — 통계만 없음)
        if keep is not None:
            keep["h"] = h
        return jg.respond(h, ld, keep_u=True)
    from esl.mech import jig_bc
    zeids = [str(e) for e in z["entry_ids"].tolist()]
    h = jig_bc.factorize(_jig_sm(mesh, c.solver_cfg()), _jig_bc_of(z, None))
    if keep is not None:
        keep["h"] = h
    return [{"entry_id": e, "u": np.asarray(jig_bc.respond(h, F, _jig_bc_of(z, zeids.index(e)))["u"], dtype=np.float64)[:, :3]}
            for e, F in ld]


def _jig_view3d(c: Ctx, t, results: list, shown: list) -> tuple[dict, list]:
    """v0.23.2 지그 3D(esl_v0232_fixes.md §4.1): 3D 비교 대상 안마다 e_d = 순위 행 worst 엔트리(rank._agg(per_esl, "C_jig") — 순위표 '최악 ESL' 과 같은 함수·값)로 지그 응답
    변위장 → post/view3d/<did>_jig/, 베이스라인은 쓰인 엔트리마다 d000_jig_e<kk>/. 조건 = 지그 계산됨(jig.json ok·jig.npz) ∧ 설정
    view3d.jig. 반환 ({view3d_jig, view3d_jig_esl, view3d_jig_ref} | {}, 경고 문자열). v0.24.6: 출처 표 v3d_store = result 행(지그 고정)
    — 본문은 _jig_v3d_build 공용. 표식 = ``_jig_support_rows``(방식 3D·Case 3D 와 같은 코어 ``jig_bc.support_rows`` — v0.24.9 INT-5:
    BC 배열 있는 jig.npz(normal) = tie_fixed 법선 + aux 면내, 배열 없는 옛 jig.npz(translation) = 옛 '123' 바이트 그대로)."""
    vc = c.cfg["view3d"]
    jd = _jig_doc(c)
    pz = c.p("prep", JIG_NPZ)
    if not vc.get("jig") or _jig(c) is None or jd is None or jd.get("status") != "ok" or not os.path.isfile(pz):
        return {}, []
    row = next(s_ for s_ in RANK_SOURCES if s_["v3d_store"] == "result")
    return _jig_v3d_build(c, t, results, shown, U.load_npz(pz), row)


def _jig_view3d_src(c: Ctx, t, results: list, shown: list, row: dict) -> tuple[dict, list]:
    """v0.24.6 스터디 지그 방식 3D(esl_viewer_hv.md §8.1 — R-JIGC-2): 출처 표 행 row(v3d_store = sidecar — jig_disp·jig_spring)의 응답
    변위장 → post/view3d/<did>_<v3d_tag>/·d000_<v3d_tag>_e<kk>/, 키 row.v3d. 조건 = view3d.jig ∧ _jig_src_ready(prep/<src>.json ok ∧
    npz), 아니면 ({}, []). 비교 안 = shown(≠ d000) 중 per_esl 이 모두 row.need(C_<pe>) 를 가진 안, worst = rank._agg(…, need).
    응답 = 저장 BC 재풀이(_jig_resp_rows — 강제 변위 값·스프링 바닥·k), 표식 = ``_jig_support_rows``(코어 jig_bc.support_rows — 지그 고정
    3D·Case 3D 와 같은 함수). 실패 = 그 안·기준만 경고 VIEW3D_FAILED: <did>_<tag> <code>. 호출부는 열만 읽음(출처 이름 분기 없음)."""
    if not c.cfg["view3d"].get("jig"):
        return {}, []
    rd = _jig_src_ready(c, row["key"])
    if rd is None:
        return {}, []
    return _jig_v3d_build(c, t, results, shown, rd[1], row)


def _jig_v3d_build(c: Ctx, t, results: list, shown: list, z, row: dict) -> tuple[dict, list]:
    """지그 응답 3D 공용(지그 고정 _jig_view3d · 방식 _jig_view3d_src): 출처 표 행 열 key·need·v3d·v3d_tag 만 읽음. z = 방식 npz,
    표식 = ``_jig_support_rows``(한 경로 — INT-5). 안 폴더 <did>_<tag>, 기준 d000_<tag>_e<kk>. 기준 실패 = 비교 불가 → ({}, 경고)."""
    from esl.doe import jig as jg
    from esl.view3d import build_view
    need, tag = str(row["need"]), str(row["v3d_tag"])
    kd, ke, kr = row["v3d"]
    vc = c.cfg["view3d"]
    zeids = [str(e) for e in z["entry_ids"].tolist()]
    order = [str(e["id"]) for e in c.D["entries"]]
    basis = _jig_basis_of(z, int(z["a"].shape[1]))
    nb_ = np.asarray(z["node_id"], dtype=np.int64)
    by = {r["id"]: r for r in results}
    pick: dict = {}
    for did in shown:
        if did == BASELINE:
            continue
        per = (by.get(did) or {}).get("per_esl") or []
        if not per or any(p.get(need) is None for p in per):
            continue                                            # need 없음 = 그 안만 지그 3D 없음
        e = str(rk._agg({"id": did, "per_esl": per}, need)["worst"])     # 순위 행 worst 와 같은 함수(D-0.23.2-n) — 별도 규칙 계산 금지
        if e in zeids:
            pick[did] = e
    if not pick:
        return {}, []
    smax = int(vc["jig_support_max"])
    out = {kd: {}, ke: {}, kr: {}}
    warns: list = []

    def _write(name: str, did: str, ents: list) -> dict:
        mesh = _jig_view_mesh(c, t, did)
        nid = np.asarray(mesh["node_id"], dtype=np.int64)
        if np.array_equal(nb_, nid):
            def rmap(i):
                return np.asarray(i, dtype=np.int64)
        else:
            o = np.argsort(nid)

            def rmap(i):
                return o[np.searchsorted(nid, nb_[np.asarray(i, dtype=np.int64)], sorter=o)]
        jidx = rmap(z["jig_idx"])
        ld = [(e, jg.forces(basis, np.asarray(z["a"][zeids.index(e)], dtype=np.float64), nb_.size)) for e in ents]
        st: dict = {}
        rows = _jig_resp_rows(c, mesh, z, jidx, ld, keep=st)     # v0.25.1: 연 분해를 st 에 남김 — 씬 묶음이 이어 씀(후진대입만)
        names = {}
        for (e, F), rr in zip(ld, rows):
            sup = _jig_support_rows(z, e, rmap, mesh["x0"], smax, nid, str(row["key"]))   # dof(옛) + kind·dirs·val(엔트리 BC)
            nm = name if name else f"{BASELINE}_{tag}_e{order.index(e):02d}"
            od = c.writer.fresh_dir(c.p("post", "view3d", nm), c.out)
            build_view(od, node_id=nid, x0=mesh["x0"], conn=mesh["conn"], elem_type=mesh["elem_type"], f=F, u_rel=rr["u"],
                       supports=sup, key=f"doe/{nm}", esl_run_id=str(e))
            names[e] = nm
        if _scn_wants(c, str(row["key"]), did):
            _scn_feed(c, str(row["key"]), did, _scn_jig_p(c, t, did, str(row["key"]), z, mesh, st=st))
        return names

    for did in [d for d in shown if d in pick]:
        try:
            _write(f"{did}_{tag}", did, [pick[did]])
            out[kd][did] = f"{did}_{tag}"
            out[ke][did] = pick[did]
        except Exception as exc:                                # noqa: BLE001 — 지그 3D 때문에 BD_POST 실패 금지
            warns.append(f"VIEW3D_FAILED: {did}_{tag} {getattr(exc, 'code', type(exc).__name__)}")
    need_e = sorted({e for e in out[ke].values()}, key=order.index)
    if need_e:
        try:
            out[kr] = _write("", BASELINE, need_e)
        except Exception as exc:                                # noqa: BLE001
            warns.append(f"VIEW3D_FAILED: {BASELINE}_{tag} {getattr(exc, 'code', type(exc).__name__)}")
            return {}, warns                                     # 기준 없이 안만 = 비교 불가 → 지그 3D 없음(화면은 기존 컨투어)
    if not out[kd]:
        return {}, warns
    return out, warns


# ---------------------------------------------------------------- v0.23.3 지그 진단 뷰 · 하중 정의 탭 · 3D 다시 만들기 (esl_jig_view.md)
JIG_VIEW_JSON = "jig_view.json"                    # post/ 사이드카(새 파일 — result.json·ranking.csv 불변)
JIG_VIEW_SCHEMA = "esl/doe_jig_view/1"
JIG_DIAG_SCHEMA = "esl/doe_jig_diag/1"
JIG_REGIONS_SCHEMA = "esl/doe_jig_regions/1"
JIG_REGIONS_JSON = "regions.json"


def _jig_tie_info(c: Ctx, mesh: dict, jidx) -> dict:
    """§1.6 지그 노드의 상대 부품(계산 불변·보고만): deck 표면(계획 jig_ctx — 지그 노드 상자) 최근접 삼각형의 파트(틈 ≤ view3d.jig_tie_gap_mm),
    fixed-scan 클러스터·종류(jig_fix fixed). 상대 부품을 못 얻으면(deck 없음·실패) 모두 −1 → 클러스터 크기 분포만."""
    from esl.doe import jig as jg
    plan = _lt_plan(c)
    J = _jig(c)
    X = np.asarray(mesh["x0"], dtype=np.float64)
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    jidx = np.asarray(jidx, dtype=np.int64)
    cluster = kinds = None
    if plan["jig_fix"] == "fixed" and os.path.isfile(os.path.join(c.p("prep", "fixed"), pio.SCAN_JSON)):
        try:
            fx = pio.read_fixed(c.p("prep", "fixed"), c.max_mb)
            fid = np.asarray(fx["node_id"], dtype=np.int64)
            o = np.argsort(fid, kind="stable")
            pos = np.searchsorted(fid[o], nid[jidx]).clip(0, max(fid.size - 1, 0))
            hit = fid.size > 0
            hit = np.zeros(jidx.size, bool) if not hit else fid[o][pos] == nid[jidx]
            src = o[pos] if fid.size else pos
            cluster = np.where(hit, np.asarray(fx["cluster"], dtype=np.int64)[src] if fid.size else -1, -1)
            km = np.where(hit, np.asarray(fx["kind_mask"], dtype=np.int64)[src] if fid.size else 0, 0)
            bs, bm = 1 << pio.FIXED_KINDS.index("INTER_TYPE2_SECONDARY"), 1 << pio.FIXED_KINDS.index("INTER_TYPE2_MAIN")
            kinds = ["SECONDARY" if int(k) & bs else "MAIN" if int(k) & bm else "" for k in km.tolist()]
        except (EslError, OSError, KeyError, ValueError):
            cluster = kinds = None
    partner = np.full(jidx.size, -1, dtype=np.int64)
    titles: dict = {}
    source = "none"
    mask = np.zeros(nid.size, bool)
    mask[jidx] = True
    surf, why, _info = _jig_surface(c, plan, mesh, mask, J, [])
    if surf is not None:
        source = "deck"
        titles = dict(surf.get("part_titles") or {})
        if int(np.asarray(surf["tri"]).shape[0]):
            r = jg.nearest_tri(X[jidx], surf, gap_mm=float(c.cfg["view3d"]["jig_tie_gap_mm"]), knn=int(J["knn"]),
                               chunk_nodes=int(J["chunk_nodes"]))
            ok = np.asarray(r["tri"]) >= 0
            partner[ok] = np.asarray(surf["tri_part"], dtype=np.int64)[np.asarray(r["tri"])[ok]]
    elif why == "surf_failed":
        source = "failed"
    tg = jg.tie_groups(X, jidx, partner, cluster=cluster, kinds=kinds, titles=titles)
    return {**tg, "titles": titles, "source": source}


def _jig_group_sample(X, jidx, group_of, smax: int):
    """진단 3D tie 마커: 상대 부품 그룹마다 최원점 샘플(그룹 몫 = max(1, round(smax·n_g/|J|))) — 작은 그룹도 보이게. 반환 (노드 인덱스, 그룹)."""
    from esl.doe import jig as jg
    jidx = np.asarray(jidx, dtype=np.int64)
    g = np.asarray(group_of, dtype=np.int64)
    idx, grp = [], []
    for k in sorted(set(g.tolist())):
        Jg = jidx[g == k]
        m = max(1, int(round(smax * Jg.size / max(jidx.size, 1))))
        s_ = jg.support_sample(X, Jg, m)
        idx += [int(v) for v in s_]
        grp += [k] * int(s_.size)
    return np.asarray(idx, dtype=np.int64), grp


def _jig_diag(c: Ctx, t, jd: dict, z: dict, labels: dict) -> dict:
    """§1 기준 d000 엔트리별 지그 진단: u_tgt(sm_ref + target_disp — 베이스라인과 같은 함수)·u_fit(jig.npz a → 종류별 하중 → 같은 지그
    분해) → post/view3d/d000_jigdiag_e<kk>_{tgt,fit,err}/ + _fit/regions.json, 반환 jig_diag(§1.5). 계산 불변(보고만)."""
    from esl.doe import jig as jg
    from esl.view3d import build_view
    vc = c.cfg["view3d"]
    mesh = dict(t.mesh)
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    N = nid.size
    X = np.asarray(mesh["x0"], dtype=np.float64)
    nb_ = np.asarray(z["node_id"], dtype=np.int64)
    if not np.array_equal(nb_, nid):
        raise EslError("OUTPUT_INCONSISTENT", "jig.npz 노드 ID 가 기준 메시와 다름")
    jidx = np.asarray(z["jig_idx"], dtype=np.int64)
    omega = np.asarray(z["omega"], bool)
    fit = omega.copy()
    fit[jidx] = False
    zeids = [str(e) for e in z["entry_ids"].tolist()]
    order = [str(e["id"]) for e in c.D["entries"]]
    sr = U.load_npz(c.p("prep", SM_REF_NPZ))
    eids_ref = [str(e) for e in sr["entry_ids"].tolist()]
    nr = np.asarray(sr["node_id"], dtype=np.int64)
    ordn = np.argsort(nr)
    pos = ordn[np.searchsorted(nr, nid, sorter=ordn).clip(0, nr.size - 1)]
    basis = _jig_basis_of(z, int(z["a"].shape[1]))
    wts = jg.node_weights(mesh)
    h = jg.factor(mesh, jidx, c.solver_cfg()) if "bc_node" not in z else None    # v0.24.4: 새 npz = 저장 BC 분해(아래)
    if h is None:
        from esl.mech import jig_bc
        h = jig_bc.factorize(_jig_sm(mesh, c.solver_cfg()), _jig_bc_of(z, None))
    ti = _jig_tie_info(c, mesh, jidx)                             # §1.6 상대 부품별 tie 요약(보고만)
    titles = ti["titles"]
    sup_idx, sup_grp = _jig_group_sample(X, jidx, ti["group_of"], int(vc["jig_support_max"]))
    sup = [{"node_id": int(nid[i]), "dof": "123"} for i in sup_idx]
    jents = {e["entry_id"]: e for e in jd.get("entries") or []}
    jregs = [{**g, "part_title": None if g.get("part") is None else titles.get(int(g["part"]))} for g in jd.get("regions") or []]
    rverts = jg.region_vertices(basis)
    reg_doc = {"schema": JIG_REGIONS_SCHEMA,
               "regions": [{**{k: g.get(k) for k in ("id", "kind", "part", "part_title", "n_nodes", "area_mm2", "center",
                                                      "normal")},
                            "vertices": [int(v) for v in (rverts[k] if k < len(rverts) else [])]}
                           for k, g in enumerate(jregs)],
               "jig_vertices": [int(v) for v in sup_idx], "jig_groups": sup_grp}
    ents = []
    for e in [x for x in order if x in zeids]:
        kk = order.index(e)
        a = np.asarray(z["a"][zeids.index(e)], dtype=np.float64)
        F = jg.forces(basis, a, N)
        kr = jg.kind_response(h, jg.kind_forces(basis, a, N))
        u_tgt = jg.target_disp(X, np.asarray(sr["u"][eids_ref.index(e)], dtype=np.float64)[pos][:, :3], jidx, fit)["u_tgt"]
        u_fit = kr["u"]
        if "bc_node" in z:                                    # v0.24.4 새 npz: 값·바닥 해 u_g 더함(3-2-1 면내 프레임 고정점 등)
            from esl.mech import jig_bc
            bc_e = _jig_bc_of(z, zeids.index(e))
            if jig_bc.needs_ground(bc_e):
                u_fit = u_fit + np.asarray(jig_bc.solve(h, np.zeros((N, 3)), bc_e)[0], dtype=np.float64)[:, :3]
        rep = jg.diag_report(u_tgt, u_fit, kr["parts"], wts, fit)
        tr_g = jg.group_tie_rel(u_tgt, jidx, ti["group_of"], len(ti["groups"]), rep["umax_tgt"])
        dirs = {}
        for tag, u in (("tgt", u_tgt), ("fit", u_fit), ("err", u_fit - u_tgt)):
            nm = f"{BASELINE}_jigdiag_e{kk:02d}_{tag}"
            od = c.writer.fresh_dir(c.p("post", "view3d", nm), c.out)
            build_view(od, node_id=nid, x0=X, conn=mesh["conn"], elem_type=mesh["elem_type"], f=F, u_rel=u,
                       supports=sup, key=f"doe/{nm}", esl_run_id=e)
            if tag == "fit":
                U.write_json(c.writer.guard(os.path.join(od, JIG_REGIONS_JSON)), reg_doc)
            dirs[tag] = nm
        je = jents.get(e) or {}
        wo = je.get("without_modes") or {}
        kinds = {int(g["id"]): g.get("kind") for g in jregs}
        fz = [{"region": int(f["region"]), "kind": kinds.get(int(f["region"]), "patch"),
               "F": [float(v) for v in f["F"]], "F_mag": float(np.linalg.norm(f["F"])), "F_n": float(f["F_n"]),
               "F_t1": float(f["F_t1"]), "F_t2": float(f["F_t2"]), "active": bool(f["active"])}
              for f in je.get("forces") or []]
        ents.append({"entry_id": e, "label": labels.get(e, e[:8]), "kk": kk, "dirs": dirs,
                     "mac": float(je.get("mac", 0.0)), "umax_err": float(je.get("umax_err", 0.0)),
                     "mac_nomodes": None if wo.get("mac") is None else float(wo["mac"]),
                     "umax_err_nomodes": None if wo.get("umax_err") is None else float(wo["umax_err"]),
                     "work_eff": float(je.get("work_eff") if je.get("work_eff") is not None else 1.0),
                     "tie_rel": float(je.get("tie_rel") or 0.0), "tie_rel_groups": tr_g,
                     "rot_deg": float(je.get("rot_deg") or 0.0),
                     "umax_tgt": rep["umax_tgt"], "umax_fit": rep["umax_fit"], "err_max": rep["err_max"],
                     "contrib": rep["contrib"], "tgt_out_frac": rep["tgt_out_frac"], "forces": fz,
                     "F_region_sum": [float(v) for v in np.sum([f["F"] for f in fz], axis=0)] if fz else [0.0, 0.0, 0.0],
                     "body": None if je.get("body") is None else [float(v) for v in je["body"]],
                     "modes": [{"k": int(m["k"]), "a": float(m["a"])} for m in je.get("modes") or []]})
    fx = jd.get("fix") or {}
    return {"schema": JIG_DIAG_SCHEMA, "n_jig": int(fx.get("n_jig") or jidx.size),
            "tie_spread": None if jd.get("tie_spread") is None else float(jd["tie_spread"]),
            "n_contact": int(jd.get("n_contact") or 0), "n_patch": int(jd.get("n_patch") or 0),
            "regions_from": jd.get("regions_from"),
            "regions": [{"id": int(g["id"]), "kind": g["kind"], "part": g.get("part"), "part_title": g.get("part_title"),
                         "n_nodes": int(g["n_nodes"]), "area_mm2": float(g["area_mm2"]),
                         "center": [float(v) for v in g["center"]]} for g in jregs],
            "tie_groups": ti["groups"], "tie_partner_source": ti["source"],
            "entries": ents}


def _view_rows(R: dict, results: list, src: dict) -> dict:
    """§2 보기 행 정리(섞임 금지) — 출처 표 행 src 의 열만 읽음: drop 키 제거, umax_pe 가 있으면 umax·umax_all = 그 per_esl 값(mm,
    최악 ESL·전 ESL 최대)·εmax 없음(null), per_esl 항목에서 drop_pe 키 제거."""
    pe_all = {r["id"]: {p["entry_id"]: p for p in r.get("per_esl") or []} for r in results}

    def fix(x: dict, rid: str) -> None:
        for k in src["drop"]:
            x.pop(k, None)
        uk = src.get("uev_pe")                                 # v0.24.0 umax(평가 영역) — 그 출처 per_esl 키만(없으면 뺌)
        if "umax_ev" in x or uk is not None:
            pe_ = pe_all.get(rid) or {}
            ue = {e: (None if p.get(uk) is None else float(p[uk])) for e, p in pe_.items()} if uk else {}
            if uk and pe_ and all(uk in p for p in pe_.values()):
                x["umax_ev"] = ue.get(x.get("worst_entry_id"))
                x["umax_ev_all"] = max((v for v in ue.values() if v is not None), default=None)
                for p in x.get("per_esl") or []:
                    p["umax_ev"] = ue.get(p["entry_id"])
            else:
                x.pop("umax_ev", None)
                x.pop("umax_ev_all", None)
                for p in x.get("per_esl") or []:
                    p.pop("umax_ev", None)
        if src["umax_pe"] is None:
            return
        pe = pe_all.get(rid) or {}
        um = {e: (None if p.get(src["umax_pe"]) is None else float(p[src["umax_pe"]])) for e, p in pe.items()}
        x["umax"] = um.get(x.get("worst_entry_id"))
        x["umax_all"] = max((v for v in um.values() if v is not None), default=None)
        ek = src.get("eps_pe")                                 # v0.24.0 열 eps_pe(None = εmax 없음 — 지그 그대로)
        em = {e: (None if ek is None or p.get(ek) is None else float(p[ek])) for e, p in pe.items()}
        x["epsmax"] = em.get(x.get("worst_entry_id")) if ek else None
        x["epsmax_all"] = max((v for v in em.values() if v is not None), default=None) if ek else None
        for p in x.get("per_esl") or []:
            for k in src["drop_pe"]:
                p.pop(k, None)
            p["umax"] = um.get(p["entry_id"])
            p["epsmax"] = em.get(p["entry_id"]) if ek else None

    for x in R["ranking"]:
        fix(x, x["id"])
    fix(R["baseline"], BASELINE)
    return R


def _other_view(c: Ctx, R: dict, metric: str | None) -> dict | None:
    """§4.2 보고서 다른 하중 출처 순위: 주 순위가 비면 출처 표 순서에서 순위가 1행 이상인 첫 보기(사이드카 rank_views — 주 지표와 같은
    보기는 뺌) → {label, view}, 없으면 None(보고서 그대로)."""
    if R.get("ranking"):
        return None
    for src in RANK_SOURCES:
        fn = JIG_VIEW_JSON if src["sidecar"] == "jig" else f"{src['sidecar']}_view.json"
        p = c.p("post", fn)
        try:
            doc = U.read_json(p) if os.path.isfile(p) else None
        except (OSError, ValueError):
            doc = None
        v = ((doc or {}).get("rank_views") or {}).get(src["key"])
        if isinstance(v, dict) and v.get("ranking") and v.get("metric") != metric:
            return {"label": src["label"], "key": src["key"], "view": v}
    return None


def _rank_views(c: Ctx, m: dict, results: list, noise, S_: dict | None, labels: dict) -> tuple[dict | None, dict]:
    """§2 하중 정의 보기 {jig, full}(베이스라인 C_jig 가 모두 있을 때만) + 인라인이 아닐 때 per_esl{view: {id: [...]}}."""
    b = next((r for r in results if r["id"] == BASELINE), None)
    if S_ is None or b is None or b.get("status") != "OK":
        return None, {}
    views, per = {}, {}                                        # v0.24.4 P2c: 행마다 need(_src_ready) — jig·full = 옛 _jig_ref 조건 그대로
    for src in RANK_SOURCES:                                   # 출처 표 행마다(§2.1) — 이 사이드카(jig_view) 행만
        if src["sidecar"] != "jig":
            continue
        if not _src_ready(b, {**src, "need": _src_need(c, src)}):   # v0.24.4: need 없음 = 이 스터디가 계산하지 않은 방식(jd·js — 보기 없음).
            continue                                           # full = need_rank 열(스터디 지그 순위 출처의 need — 옛 = C_jig 그대로)
        views[src["key"]], pv = _rank_view_one(c, m, results, noise, S_, labels, src)
        if pv is not None:
            per[src["key"]] = pv
    return (views or None), per


def _rank_view_one(c: Ctx, m: dict, results: list, noise, S_: dict | None, labels: dict, src: dict) -> tuple[dict, dict | None]:
    """출처 행 하나의 보기(§2 — 출처 표 열만 읽음): rank(metric) → 주석 → 행 정리 → 민감도. 반환 (보기, 인라인 아니면 per_esl)."""
    me = (S_.get("metric_default") or S_["metric_effective"]) if S_ else "solve"     # load_source 가 바꾼 기준과 무관(전 노드 보기)
    side_m = {s_["metric"] for s_ in RANK_SOURCES if s_["sidecar"] == src["sidecar"] and s_["metric"] != "effective"}
    metric = src["metric"] if src["metric"] != "effective" else ("solve" if me in side_m else me)   # 같은 사이드카 출처 지표
    # (jig·jd·js — v0.24.5 기본 순위 jd 포함)면 전 노드 보기 = solve(옛: jig → solve 와 같음)
    kw = {"lin_form": S_["lin_form"], "lin_valid": float(S_["lin_valid"])} if S_ else {}
    if src["v3d_store"] == "sidecar" and getattr(c, "_jg_nf", None) is not None:
        noise = c._jg_nf                                       # v0.24.8 JG §3: 격자 출처 보기(jd·js)도 같은 noise_floor
        if getattr(c, "_jg_nf_by", None):                      # fix JG-26: 형상별 오차 범위도 같게
            kw["noise_floor_by_id"] = c._jg_nf_by
    R = rk.rank(results, noise_floor=noise, tol=float(c.cfg["rank"]["ratio_tol"]), metric=metric, **kw)
    if m is None and _lt_plan(c)["dst"] == "shape":            # v0.24.8 ④ 격자 지그 보기(행렬 없음): 형상 이름(rk.attach_shapes)
        rk.attach_shapes(R, {x["id"]: x for x in _cmp_doc(c)["shapes"]})
    best_clean = _annotate(c, R, results, labels)
    _view_rows(R, results, src)
    sc = {BASELINE: 1.0, **{x["id"]: x["score"] for x in R["ranking"]}}
    sens = _sens(c, m, results, sc) if m is not None else {"null": True, "reason": "COMPARE_NO_PARAMS"}
    inline = len(R["ranking"]) * len(R["esl_order"]) <= int(c.cfg["rank"]["per_esl_inline_max"])
    _jg_rank_marks(c, R, metric, kw.get("lin_form"))          # v0.25.2: 지그 출처 보기만 참고용 행(새 스냅샷만), counts
    view = {"metric": metric, "C_ref": R["C_ref"], "baseline": R["baseline"], "n_ok": R["n_ok"],
            "n_skipped": R["n_skipped"], "n_failed": R["n_failed"],
            "ranking": [{k: v for k, v in x.items() if k != "C" and (k != "per_esl" or inline)} for x in R["ranking"]],
            "per_esl_inline": inline, "sensitivity": None if sens.get("null") else sens,
            "sensitivity_reason": sens.get("reason"), "best_clean": best_clean, **_jg_out_counts(R)}
    return view, (None if inline else {x["id"]: x["per_esl"] for x in R["ranking"]})


def _jig_extras(c: Ctx, t, m: dict, results: list, noise, S_: dict | None, *, shown: list, v3_jig: dict | None,
                source: str, v3_src: dict | None = None, echo=None) -> dict | None:
    """BD_POST·3D 다시 만들기 공용(§1·§2·§4): 지그 진단 3D + 하중 정의 보기 → post/jig_view.json. v3_jig = result.json 에 지그 응답 3D 가
    없을 때 새로 만들 값(다시 만들기), BD_POST 는 None. 조건 밖(지그 미계산·view3d.jig_diag 끔) = 아무것도 쓰지 않음(None).
    v0.24.6(esl_viewer_hv.md §8.1): 출처 표 v3d_store = sidecar 행(지그 변위·스프링) 3D 키 row.v3d·view3d_src_seconds{tag} — v3_src =
    다시 만들기가 옛 사이드카에서 옮겨 적을 키(_jig_src_carry — 있는 행은 덮지 않음), 없는 행은 준비됐으면 새로 만듦(_jig_v3d_sidecar).
    만들 것이 없으면 새 키 없음(옛 스터디 사이드카 바이트 동일)."""
    ready = _jig_ready(c)
    if not c.cfg["view3d"].get("jig_diag") or (ready is None and not _jig_any_ready(c) and not _jg_any_ready(c)):
        return None                                           # v0.24.8: 격자 지그 방식이 준비돼도 보기(_jg_any_ready — grid 만 참)                                           # v0.24.4 P2c: 고정 실패여도 다른 방식이 준비되면 보기(격리)
    labels = {e["id"]: e.get("label") or e["id"][:8] for e in c.D["entries"]}
    doc: dict = {"schema": JIG_VIEW_SCHEMA, "source": source}
    warns: list = []
    if v3_jig:
        doc.update(v3_jig)
    doc.update(_jig_v3d_sidecar(c, t, results, shown, v3_src or {}, warns, echo))
    try:
        if ready is not None and c.cfg["view3d"].get("jig"):   # 진단 3D 는 지그 3D(view3d.jig) 도 켜져 있을 때만 — 끄면 jig 이름 폴더 0(V-0232-3)
            doc["jig_diag"] = _jig_diag(c, t, ready[0], ready[1], labels)
    except Exception as exc:                                # noqa: BLE001 — 진단 때문에 BD_POST 실패 금지
        warns.append(f"VIEW3D_FAILED: jigdiag {getattr(exc, 'code', type(exc).__name__)}")
    try:
        views, per = _rank_views(c, m, results, noise, S_, labels)
        if views is not None:
            doc["rank_views"] = views
            if per:
                doc["per_esl"] = per
    except Exception as exc:                                # noqa: BLE001
        warns.append(f"VIEW3D_FAILED: rank_views {getattr(exc, 'code', type(exc).__name__)}")
    doc["warnings"] = warns
    c.writer.makedirs(c.p("post"))
    c.write_json(os.path.join("post", JIG_VIEW_JSON), U.jsonable(doc))
    return doc


def _jig_v3d_sidecar(c: Ctx, t, results: list, shown: list, keep: dict, warns: list, echo=None) -> dict:
    """사이드카 지그 방식 3D(출처 표 v3d_store = sidecar 행마다 — 열만 읽음): keep 에 그 행 키(row.v3d[0])가 있으면 그 행 키·시간을
    옮겨 적음(덮지 않음), 없으면 _jig_view3d_src(준비 안 됨 = 키 없음). 시간 view3d_src_seconds{tag: s}(새로 만든 행만 — 옮겨 적은
    행은 옛 값). 실패 격리: 행마다 try — 경고만(warns), BD_POST·다시 만들기 실패 금지. 반환 = 사이드카에 더할 키(없으면 {})."""
    out: dict = {}
    secs: dict = {}
    old_secs = keep.get("view3d_src_seconds") if isinstance(keep.get("view3d_src_seconds"), dict) else {}
    for row in RANK_SOURCES:
        if row["v3d_store"] != "sidecar":
            continue
        tag = str(row["v3d_tag"])
        if isinstance(keep.get(row["v3d"][0]), dict):
            out.update({k: keep[k] for k in row["v3d"] if k in keep})
            if tag in old_secs:
                secs[tag] = old_secs[tag]
            continue
        t0 = time.monotonic()
        try:
            v3, w = (_jg_view3d_src if _jg_kind(c) == "grid" else _jig_view3d_src)(c, t, results, shown, row)
        except Exception as exc:                                # noqa: BLE001 — 3D 때문에 보기·BD_POST 실패 금지
            v3, w = {}, [f"VIEW3D_FAILED: {tag} {getattr(exc, 'code', type(exc).__name__)}"]
        warns.extend(w)
        if v3:
            out.update(v3)
            secs[tag] = round(time.monotonic() - t0, 3)
            if echo is not None:
                echo(f"[bd_post jig3d] {tag} 안 {len(v3[row['v3d'][0]])} · 기준 {len(v3[row['v3d'][2]])} · {secs[tag]:.2f}s")
    if secs:
        out["view3d_src_seconds"] = secs
    return out


def _jig_src_carry(c: Ctx) -> dict:
    """다시 만들기: 옛 사이드카(post/jig_view.json)의 사이드카 행 3D 키(row.v3d)·view3d_src_seconds — 없으면 {}(옛 스터디 = 새로 만듦)."""
    p = c.p("post", JIG_VIEW_JSON)
    try:
        old = U.read_json(p) if os.path.isfile(p) else None
    except (OSError, ValueError):
        old = None
    if not isinstance(old, dict):
        return {}
    ks = [k for row in RANK_SOURCES if row["v3d_store"] == "sidecar" for k in row["v3d"]] + ["view3d_src_seconds"]
    return {k: old[k] for k in ks if k in old}


def _prune_view3d_backups(c: Ctx, keep: int) -> list:
    """§3 다시 만들기 백업 한도: `<out>/_backup/<ts>/post/view3d/…` 만 담은 백업(= 다시 만들기가 옮긴 이전 진단 폴더)을 최근 keep 개만
    남기고 삭제(keep 0 = 모두). 다른 단계 백업(_backup/<ts> 안에 post/view3d 외 내용)은 건드리지 않는다. 스터디 폴더 안·링크 아님만 지움
    (심볼릭 링크는 따라가지 않고 링크 자체도 두며, 실제 경로가 출력 루트 밖이면 건너뜀). 반환 = 지운 ts 이름."""
    root = os.path.join(c.out, "_backup")
    if keep < 0 or not os.path.isdir(root) or os.path.islink(root):
        return []
    mine = []
    for ts in sorted(os.listdir(root)):
        d = os.path.join(root, ts)
        if os.path.islink(d) or not os.path.isdir(d):
            continue
        if os.listdir(d) != ["post"]:
            continue
        pd = os.path.join(d, "post")
        if os.path.islink(pd) or os.listdir(pd) != ["view3d"] or os.path.islink(os.path.join(pd, "view3d")):
            continue
        mine.append(ts)
    gone = []
    for ts in (mine[:-keep] if keep > 0 else mine):
        d = os.path.join(root, ts)
        try:
            c.writer.guard(d)                                 # 실제 경로가 출력 루트 밖이면 EslError — 지우지 않음
        except EslError:
            continue
        shutil.rmtree(d, ignore_errors=True)
        gone.append(ts)
    return gone


def _post_view3d(c: Ctx, echo=print) -> dict:
    """§3 3D 다시 만들기(post_mode view3d): post/view3d/<새 폴더>·post/jig_view.json 만 쓴다(ranking.csv·result.json·per_esl.json·
    designs.json·report.html·best/·안 result.json 불변). result.json 에 지그 응답 3D 가 없으면(v0.23.1 실행) 만들어 사이드카에.
    v0.24.6(esl_viewer_hv.md §8.2): 지그 변위·스프링 3D(출처 표 v3d_store = sidecar) — 옛 사이드카에 있으면 옮겨 적고, 없고 그 방식이
    준비됐으면(prep/<src>.json ok ∧ npz) 새로 만듦(멱등). 옛 단일 경로 스터디 = 새 키 없음(v0.24.5 사이드카와 같음)."""
    c.progress(0)
    rp = c.p("post", "result.json")
    if not os.path.isfile(rp):
        raise EslError("RESULT_NOT_READY", "post/result.json 이 없습니다 — 실행이 끝난 스터디만 3D 를 다시 만들 수 있습니다")
    res0 = U.read_json(rp)
    t, _bmeta = sc.load_base(c.p("prep"))
    m, results = _post_results(c)                             # v0.24.8 ④(계획 dst shape — 격자 지그) = 행렬 없음(m = None), 형상 결과만
    for r in results:                                         # 순위 score 는 bd_post 가 안 result.json 에 써 둔 값(읽기만)
        if r["id"] == BASELINE:
            r["score"] = 1.0
    noise = res0.get("noise_floor")
    S_ = _sm_post(c)
    if S_ is not None and S_.get("grid_rank"):                # v0.24.8 JG §3: 격자 출처 보기 = 순위와 같은 nf, 그 밖 보기 = 원래 잡음 바닥
        c._jg_nf = noise
        c._jg_nf_by = {str(x["id"]): float(x["noise_floor"]) for x in                 # fix JG-26: 형상별 nf = 결과에 적힌 값
                       ((res0.get("jig") or {}).get("grid") or {}).get("noise_floor_mismatch_applied") or []} or None
        noise = None
        npth = os.path.join(design_dir(c, NOISE), ev.RESULT_JSON)
        if _lt_plan(c)["dst"] == "design" and os.path.isfile(npth):     # 안마다 다시 메시(계획 dst design = 옛 ③)만 메시 잡음 바닥
            nr = U.read_json(npth)
            b = next((r for r in results if r["id"] == BASELINE), None)
            if nr.get("status") == "OK" and b is not None and b.get("status") == "OK":
                noise = abs(float(nr["C_max"]) / float(b["C_max"]) - 1.0)
    shown = [str(d) for d in res0.get("view3d") or [] if d]
    _scn_begin(c, t, results, shown, source="regen", fresh=False, echo=echo)      # v0.25.1 §2.5: 빠진 씬 3D 도 모두(보충)
    v3, vjw = ({}, []) if isinstance(res0.get("view3d_jig"), dict) else _jig_view3d(c, t, results, shown)
    c.progress(40)
    doc = _jig_extras(c, t, m, results, noise, S_, shown=shown, v3_jig=v3 or None, source="view3d_regen",
                      v3_src=_jig_src_carry(c), echo=echo)       # v0.24.6 §8.2: 지그 변위·스프링 3D — 있으면 옮겨 적고 없으면 만듦
    if doc is not None and vjw:
        doc["warnings"] = list(doc.get("warnings") or []) + vjw
        c.write_json(os.path.join("post", JIG_VIEW_JSON), U.jsonable(doc))
    sdoc = _scn_finish(c)
    gone = _prune_view3d_backups(c, int(c.cfg["view3d"].get("regen_keep_backups", 1)))
    if gone:
        echo(f"[bd_post view3d] 이전 진단 백업 {len(gone)}개 삭제(최근 {c.cfg['view3d'].get('regen_keep_backups', 1)}개만 유지)")
    echo(f"[bd_post view3d] 지그 진단 {'있음' if doc and doc.get('jig_diag') else '없음'}"
         f" · 하중 정의 보기 {'있음' if doc and doc.get('rank_views') else '없음'}"
         f" · 지그 응답 3D {'새로 만듦' if v3 else '기존 유지'}"
         f" · 지그 방식 3D {','.join(str(r_['v3d_tag']) for r_ in RANK_SOURCES if r_['v3d_store'] == 'sidecar' and doc and r_['v3d'][0] in doc) or '없음'}")
    c.progress(100)
    files = ([] if doc is None else ["post/" + JIG_VIEW_JSON]) + ([] if sdoc is None else ["post/" + SCENE_VIEW_JSON])
    return {"files": files, "warnings": list((doc or {}).get("warnings") or vjw), "result": None}


# ---------------------------------------------------------------- v0.24.8 격자 지그(esl_jig_grid_map.md — 순수 모듈 esl.mech.grid_map,
# 계획 열 jig_fix grid·jig_ctx shape). 다른 메시 계획(④·옛 ③)에서 Case 지그(04_esl 맞춤 하중·tie·g·스프링 k)를 cell_mm 공통 격자로 형상마다
# 사상해 지그 변위·스프링 방식으로 푼다. 호출부는 지그 종류 값(_jg_kind = tp.jig_kind)만 읽는다 — 시나리오 이름 분기 없음.
def _jg_view3d_src(c: Ctx, t, results: list, shown: list, row: dict) -> tuple[dict, list]:
    """격자 지그 방식 3D(§5 — 출처 표 행 row 의 키·폴더 그대로): 비교 안 = shown 중 per_esl 이 모두 row.need 를 가진 형상, worst =
    rank._agg(…, need), 응답 = _jg_shape(keep_u) 재실행(결정적 — 평가와 같은 값), 메시·지지·영역 = 그 모드 실행 함수, 표식 =
    jig_bc.support_rows(형상 인덱스 — INT-5 한 경로). 실패 = 그 형상만 VIEW3D_FAILED."""
    from esl.mech import jig_bc
    from esl.view3d import build_view
    if not c.cfg["view3d"].get("jig") or not _jg_ready(c, row["key"]):
        return {}, []
    need, tag = str(row["need"]), str(row["v3d_tag"])
    kd, ke, kr = row["v3d"]
    order = [str(e["id"]) for e in c.D["entries"]]
    by = {r["id"]: r for r in results}
    pick: dict = {}
    for did in shown:
        if did == BASELINE:
            continue
        per = (by.get(did) or {}).get("per_esl") or []
        if not per or any(p.get(need) is None for p in per):
            continue
        pick[did] = str(rk._agg({"id": did, "per_esl": per}, need)["worst"])
    if not pick:
        return {}, []
    smax = int(c.cfg["view3d"]["jig_support_max"])
    src = str(row["key"])
    out = {kd: {}, ke: {}, kr: {}}
    warns: list = []

    def _write(name: str, did: str, ents_: list) -> dict:
        mesh, sup, reg = _jg_mesh_of(c, t, did)
        res = _jg_shape(c, t, did, mesh, sup, reg, keep_u=True, only=[src])
        if res["methods"][src]["status"] != "ok":
            raise EslError(res["methods"][src]["code"] or "JIG_DESIGN_FAILED", res["methods"][src].get("err") or "")
        nid = np.asarray(mesh["node_id"], dtype=np.int64)
        names = {}
        fset = None if res.get("force_nodes") is None else {int(nid[i]) for i in np.asarray(res["force_nodes"], np.int64)}
        tie_ = ((res.get("map") or {}).get("tie") or {}) if fset is not None else {}
        marks = tie_.get("marks") if fset is not None else None
        far_ = (tie_.get("force") or {}).get("far_mm")      # 통합 INT: marks[].far 를 정한 임계(기록 값) → manifest tie_far_mm
        for e in ents_:
            BC = res["bc"][src][e]
            sup = jig_bc.support_rows(BC, mesh["x0"], smax, nid, src)      # v0.24.9 INT-5: 스터디·Case 3D 와 같은 코어 함수
            if fset:                                            # v0.25.2 §4.3: 강제로 붙인 지지 = via force(그 노드만)
                sup = [{**r_, "via": "force"} if int(r_["node_id"]) in fset else r_ for r_ in sup]
            nm = name or f"{BASELINE}_{tag}_e{order.index(e):02d}"
            od = c.writer.fresh_dir(c.p("post", "view3d", nm), c.out)
            build_view(od, node_id=nid, x0=mesh["x0"], conn=mesh["conn"], elem_type=mesh["elem_type"], f=res["loads"][src][e],
                       u_rel=res["u"][src][e], supports=sup,
                       key=f"doe/{nm}", esl_run_id=str(e), tie_marks=marks, tie_far_mm=far_)
            names[e] = nm
        if _scn_wants(c, src, did):                            # v0.25.1: 같은 _jg_shape 결과(전 엔트리 응답)로 씬 묶음 — 추가 풀이 없음
            _scn_feed(c, src, did, _scn_jig_grid_p(c, t, did, src, mesh, reg, res))
        return names

    for did in [d for d in shown if d in pick]:
        try:
            _write(f"{did}_{tag}", did, [pick[did]])
            out[kd][did] = f"{did}_{tag}"
            out[ke][did] = pick[did]
        except Exception as exc:                                # noqa: BLE001 — 3D 때문에 BD_POST 실패 금지
            warns.append(f"VIEW3D_FAILED: {did}_{tag} {getattr(exc, 'code', type(exc).__name__)}")
    need_e = sorted({e for e in out[ke].values()}, key=order.index)
    if need_e:
        try:
            out[kr] = _write("", BASELINE, need_e)
        except Exception as exc:                                # noqa: BLE001
            warns.append(f"VIEW3D_FAILED: {BASELINE}_{tag} {getattr(exc, 'code', type(exc).__name__)}")
            return {}, warns
    if not out[kd]:
        return {}, warns
    return out, warns
