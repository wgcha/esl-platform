"""강성 스터디 단계 — 강성 지표(1차 섭동): 기준 풀이 저장·안별 C_solve·score_lin, 직접 풀이 비교, 지표 결과 행.
층: 아래(쓰는 것) = stage_common·stage_load.
위(쓰는 곳) = stage_region·stage_jig·stage_sources·stage_pos_u·stage_jig_grid·stage_nodal·stage_rank 등 13개. 계산은 esl.doe.stiffness_metric.
계약: esl_stiffness_metric.md.
"""
from __future__ import annotations

import json
import time

import numpy as np

from esl.doe import settings
from esl.doe import evaluate as ev
from esl.doe import compare_lt as clt
from esl.doe import eval_region as evr
from esl.doe import load_transfer as ltm
from esl.doe import mesh_gmsh as mg
from esl.doe import stiffness_metric as smm
from esl.doe.stage_common import BASELINE, Ctx, _cmp_text, _lt, _lt_plan
from esl.doe.stage_load import _lt_ents, _lt_load_region, _lt_placement
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.20.0 강성 지표 1차 섭동 (esl_stiffness_metric.md)
# 순수 모듈 stiffness_metric(지표·강체 제거) + load_transfer.build_disp(변위 보간 S_t) + 계획 표 열 sm_ref·sm_disp·sm_omega.
SM_REF_NPZ = "sm_ref.npz"
SM_REF_SCHEMA = "esl/doe_sm_ref/1"
SM_SCHEMA = 1
SM_ROW_KEYS = ("C_lin", "C_ritz", "rho", "imbalance_rel", "umax_def")
# v0.24.5 하위 호환 상수(D-0.24.5-VT-16 — 하드코딩 금지의 예외, 값 고정이 목적이라 설정으로 빼지 않음. 바꾸지 말 것):
# ≤ v0.24.3 스냅샷(rank.jig 에 키 없음)에 _sm 이 설정 기본 대신 병합하는 값 = v0.24.4(main 9b6b2587) DEFAULTS rank.jig 의 같은 키.
# 계산은 이 값을 읽지 않는다(방식 = _jig_plan 이 스냅샷 원본에서 → jig_bc.LEGACY_ABSENT fixed 만). 쓰임은 _cfg_hash 의 jig 해시
# 보기뿐 — v0.24.5 DEFAULTS methods 가 [prescribed, spring] 으로 바뀌어도 옛 스터디 이어하기·안 추가 input_sha256 이 main 과 바이트
# 동일(캐시 적중). 새 스냅샷은 methods 를 명시하므로(백엔드 rank_snapshot — 설정 전체 고정) 이 값과 무관
LEGACY_JIG_MERGE: dict = {"methods": ("fixed", "prescribed", "spring")}


def _sm(c: Ctx) -> dict | None:
    """스냅샷 doe.rank(새 스터디) → {metric, lin_form, lin_valid, imbalance_warn, jig}. 없으면 None(옛 = solve, 지표 계산 없음).
    v0.23.0 D-JIG-8: 스냅샷 rank 에 metric 키가 없으면 solve(DEFAULTS 기본이 jig 로 바뀌어도 옛 동작 유지). jig = 스냅샷 rank.jig 를
    설정 기본 위에 합친 값(스냅샷에 없으면 None). v0.24.5: 스냅샷에 없는 LEGACY_JIG_MERGE 키는 설정 기본 대신 그 호환 상수(해시 불변)."""
    r = c.D.get("rank")
    if not isinstance(r, dict) or c.scn not in ("same", "mesh", "step", "compare", "select"):
        return None
    base = settings()["rank"]
    out = {k: r.get(k, base[k]) for k in ("lin_form", "lin_valid", "imbalance_warn")}
    out["metric"] = r.get("metric", "solve")
    if out["metric"] not in smm.METRICS or out["lin_form"] not in smm.LIN_FORMS:
        raise EslError("CONFIG_INVALID", f"rank.metric {out['metric']} / lin_form {out['lin_form']}")
    rj = r.get("jig")
    out["jig"] = ({**base["jig"], **{k: list(v) for k, v in LEGACY_JIG_MERGE.items() if k not in rj}, **rj}
                  if isinstance(rj, dict) else None)
    # v0.24.0 평가 영역(esl_fint.md §6.2): 스냅샷에 eval_region 이 있을 때만(옛 스냅샷 = None — 계산·키 없음)
    ev_ = r.get("eval_region")
    out["eval"] = None
    if ev_ is not None:
        mode = ev_.get("mode") if isinstance(ev_, dict) else ev_
        if mode not in evr.EVAL_MODES:
            raise EslError("CONFIG_INVALID", f"rank.eval_region {mode} — {list(evr.EVAL_MODES)}")
        get = (lambda k, d: ev_.get(k, d)) if isinstance(ev_, dict) else (lambda k, d: r.get("eval_" + k, d))
        out["eval"] = {"mode": mode, "free_edge_mm": float(get("free_edge_mm", base["eval_free_edge_mm"])),
                       "boxes": list(get("boxes", base["eval_boxes"]) or [])}
    return out


def _solve6(mesh: dict, supports, loads, solver_cfg: dict, *, reaction_warn: float, keep_u=(), keep6=(),
            region=None, eval_nodes=None) -> dict:
    """``evaluate.evaluate`` 와 같은 계산(같은 식·같은 순서 — per_esl·warnings·stats 비트 동일) + keep6 ESL 의 6 dof 해
    (회전 포함, 강성 지표 참조 변위용). evaluate.py 는 변경하지 않는다(회전을 돌려주는 인자가 없어 여기서 같은 흐름)."""
    from esl.mech import supports as msup
    from esl.mech.shell import ShellModel, solver_check_kwargs
    from esl.mech.strain import eps_eq_max_layer
    from esl.opt.target import support_check
    sr = support_check(mesh, supports)
    if sr["rank"] < 6 or sr["sigma_ratio"] < msup.DEGENERATE_RATIO:
        raise EslError("SUPPORT_DEGENERATE", f"3-2-1 지지가 강체 6모드를 구속하지 못함: {list(supports)}")
    t0 = time.monotonic()
    sm_ = ShellModel(mesh["x0"], mesh["conn"], mesh["elem_type"], mesh["thickness"], mesh["E"], mesh["nu"],
                     drill_factor=float(solver_cfg["drill_factor"]), backend=str(solver_cfg["backend"]),
                     **solver_check_kwargs(solver_cfg))
    h = sm_.factorize(ev.spc_of(mesh, supports))
    per, warns, keep, keep_6 = [], [], {}, {}
    want, want6 = set(keep_u or ()), set(keep6 or ())
    for eid, F in loads:
        F = np.asarray(F, dtype=np.float64)
        u, R = h.solve(F)
        ut = u[:, :3]
        C = float(np.sum(F * ut))
        if region is not None:
            rn = np.zeros(ut.shape[0], bool)
            rc = np.asarray(mesh["conn"], dtype=np.int64)[np.asarray(region, bool)]
            rn[rc[rc >= 0]] = True
            umax = float(np.max(np.linalg.norm(ut[rn], axis=1))) if rn.any() else 0.0
        else:
            umax = float(np.max(np.linalg.norm(ut, axis=1))) if ut.size else 0.0
        eps = eps_eq_max_layer(sm_.strains(u))
        if region is not None:
            eps = eps[np.asarray(region, bool)]
        epsmax = float(np.max(eps)) if eps.size else 0.0
        sabs = float(np.linalg.norm(F, axis=1).sum())
        rr = float(np.linalg.norm(R.sum(axis=0)) / sabs) if sabs > 0 else 0.0
        if rr > float(reaction_warn):
            warns.append({"code": "REACTION_RESIDUAL", "entry_id": eid, "ratio": rr})
        per.append({"entry_id": eid, "C": C, "umax": umax, "epsmax": epsmax, "reaction_rel": rr})
        if eval_nodes is not None:                       # v0.24.0 평가 영역 umax(새 스냅샷만 — esl_fint.md §6.2)
            per[-1]["umax_ev"] = ev.umax_in(ut, eval_nodes)
        if eid in want:
            keep[eid] = ut.copy()
        if eid in want6:
            keep_6[eid] = np.array(u[:, :6], dtype=np.float64, copy=True)
    return {"per_esl": per, "warnings": warns, "u": keep, "u6": keep_6,
            "stats": {"n_factorizations": int(sm_.stats.get("n_factorizations", 0)), "n_solves": h.n_solves,
                      "backend": sm_.stats.get("backend"), "seconds": round(time.monotonic() - t0, 3)}}


def _a_direct(c: Ctx, kind: str, rc: dict | None, h: float, warns: list, infos: list) -> dict:
    """참값·참조 변위 a_direct(LT-10/§13.7 = SM-1 같은 인수분해 — c 에 1회 캐시): A 메시(원본 메시 sha 별) 직접 풀이.
    kind = raw(②③ — ESL raw 물성·자기 지지, rank < 6 → A auto + LT_TRUTH_AUTO_SUPPORT) | study(④ — 스터디 물성·A 영역 auto).
    반환 {entry_id: {C, umax, u6, mesh, sha}}."""
    key = ("a_direct", kind)
    cache = getattr(c, "_adirect", {})
    if key in cache:
        return cache[key]
    out: dict = {}
    groups: dict = {}
    for e in _lt_ents(c):
        groups.setdefault(ltm.mesh_sha(e.raw), []).append(e)
    for sha, es in groups.items():
        raw = es[0].raw
        try:
            ne = int(np.asarray(raw["elem_type"]).size)
            if kind == "study":
                am = clt.a_direct_mesh(raw, U.read_json(c.p("prep", "base.json"))["props"])
                reg, _ = clt.region_of(am, np.asarray(raw["x0"]), rc or {"mode": "all", "pad_mm": None, "min_frac": 0.5}, h)
                sup = clt.auto_supports(am, reg)
            else:
                am = {k: np.asarray(raw[k]) for k in ("node_id", "x0", "elem_id", "elem_type", "conn")}
                am["elem_pid"] = np.asarray(raw.get("elem_pid", np.zeros(ne, np.int64)))
                for k in ("thickness", "E", "nu"):
                    am[k] = np.broadcast_to(np.asarray(raw[k], dtype=np.float64), (ne,)).copy()
                reg = None
                sup = [(int(n), str(d)) for n, d in zip(np.asarray(raw.get("support_node_id", [])).tolist(),
                                                        np.asarray(raw.get("support_dof", [])).tolist())]
                if not sup or not clt._support_ok(am, sup):
                    from esl.opt import target as tg
                    sup = tg.auto_supports(am)
                    infos.append(_cmp_text("LT_TRUTH_AUTO_SUPPORT", sha=sha))
            ids = [e.meta["entry_id"] for e in es]
            r = _solve6(am, sup, [(e.meta["entry_id"], np.asarray(e.raw["f"], dtype=np.float64)) for e in es],
                        c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"], keep6=ids, region=reg)
            for e, p in zip(es, r["per_esl"]):
                out[e.meta["entry_id"]] = {"C": p["C"], "umax": p["umax"], "u6": r["u6"][e.meta["entry_id"]],
                                           "mesh": am, "sha": sha, "f": np.asarray(e.raw["f"], dtype=np.float64)}
        except EslError as exc:
            warns.append({"stage": f"a_direct {sha}", "err": exc.code})
    cache[key] = out
    c._adirect = cache
    return out


def _sm_placement(c: Ctx, plan: dict, e, frame: dict) -> dict:
    pl = dict(_lt_placement(c, plan))
    if pl.get("kind") == "frame":
        pl.update(src_frame=e.meta.get("frame"), dst_frame=frame)
    return pl


def _sm_omega(plan: dict, region):
    return region if plan["sm_omega"] != "all" else None


def _sm_eval(c: Ctx, t, did: str, mesh: dict, loads: list, region, h: float, u3: dict, u6: dict) -> tuple[dict, list]:
    """안(베이스라인 포함) 강성 지표(§2): K_t 조립(Ω 요소) · u_t = S u_ref(계획 sm_disp) · metrics · umax_def.
    베이스라인에서 참조 변위(sm_ref: base | a_direct)·C_ref 를 만들어 prep/sm_ref.npz 에 1회 저장(안은 읽기만).
    결정 A(2026-11-13): 계획 sm_ref = none(다른 메시 — 옛 ③·④) 이면 지표 없이 umax_def 만(순위 = 재풀이 C, post 의 sm_rank).
    반환 ({entry_id: per_esl 추가 키}, 경고 문자열)."""
    S, plan, L = _sm(c), _lt_plan(c), _lt(c)
    wcfg = (L or settings()["load_transfer"])["work"]
    om = _sm_omega(plan, region)
    om_nodes = None if om is None else ltm.active_nodes(mesh, om)
    X = np.asarray(mesh["x0"], dtype=np.float64)
    if plan["sm_ref"] == "none":
        return {eid: {"C_lin": None, "C_ritz": None, "rho": None, "imbalance_rel": None,
                      "umax_def": smm.umax_def(X, u3[eid], om_nodes) if eid in u3 else None} for eid, _F in loads}, []
    ents = {e.meta["entry_id"]: e for e in _lt_ents(c)}
    idn = {"key": plan["identity"], "coord_tol_rel": c.coord_tol()}
    disp_b, disp_d = plan["sm_disp"]
    warns: list = []
    path = c.p("prep", SM_REF_NPZ)
    if did == BASELINE:
        ref = {}
        dw, di = [], []
        ad = None
        for eid, F in loads:
            kind = plan["sm_ref"]
            if kind == "base_or_a_direct":
                kind = "base" if om is None and ltm.same_mesh(ents[eid].raw, mesh, "topo+coords", c.coord_tol()) \
                    else "a_direct"
            if kind == "base":
                u_ref = smm.remove_rigid(X, u6[eid])
                ref[eid] = {"kind": "base", "u_ref": u_ref, "K_A": None, "F_A": np.asarray(F, dtype=np.float64)}
            else:
                if ad is None:
                    ad = _a_direct(c, "study" if plan["truth"] == "compare" else "raw",
                                   (L or {}).get("region"), h, dw, di)
                a = ad.get(eid)
                if a is None:
                    raise EslError("SM_SKIPPED", f"a_direct 풀이 없음 {eid}")
                ref[eid] = {"kind": "a_direct", "u_ref": smm.remove_rigid(a["mesh"]["x0"], a["u6"]),
                            "mesh": a["mesh"], "F_A": a["f"]}
        K_t = smm.stiffness(mesh, c.solver_cfg(), elem_mask=om)
        Ks: dict = {}
        out, u_base, C_ref = {}, [], {}
        S_cache: dict = {}
        for eid, F in loads:
            rf = ref[eid]
            if rf["kind"] == "base":              # 같은 K_t(같은 Ω) → 베이스라인 ρ = 1 정확(결정 A)
                K_A = K_t
                ut6, sinfo = rf["u_ref"], {"kind": "I", "far_frac": 0.0}
            else:
                am = rf["mesh"]
                sha = ltm.mesh_sha(am)
                if sha not in Ks:
                    Ks[sha] = smm.stiffness(am, c.solver_cfg())
                K_A = Ks[sha]
                pl = _sm_placement(c, plan, ents[eid], t.frame)
                skey = (sha, json.dumps(U.jsonable({k: v for k, v in pl.items() if k in ("kind", "R", "t")}),
                                        sort_keys=True))
                if skey not in S_cache:
                    S_cache[skey] = ltm.build_disp(am, mesh, pl, wcfg, h, idn)
                Sm, sinfo = S_cache[skey]
                ut6 = smm.apply_disp(Sm, rf["u_ref"], sinfo.get("R"))
            C_ref[eid] = smm.reference(K_A, rf["u_ref"], rf["F_A"])["C_ref"]
            out[eid] = _sm_row(c, S, K_t, ut6, F, C_ref[eid], eid, X, u3, om_nodes, sinfo, warns)
            u_base.append(ut6)
        doc = {"schema": np.asarray(SM_REF_SCHEMA), "entry_ids": np.asarray([e for e, _ in loads]),
               "C_ref": np.asarray([C_ref[e] for e, _ in loads], dtype=np.float64),
               "ref_kind": np.asarray([ref[e]["kind"] for e, _ in loads])}
        if disp_d == "I":                         # once: 베이스라인 u_t 1회 → 모든 안 같은 노드
            doc.update(node_id=np.asarray(mesh["node_id"], dtype=np.int64), u=np.stack(u_base))
        else:                                     # per_target: 원본 공간 u_ref(강체 제거) — 안마다 S_t
            for k, (eid, _F) in enumerate(loads):
                doc[f"u_a_{k}"] = ref[eid]["u_ref"]
        mg.save_npz_det(c.writer.guard(path), doc)
        warns += [_cmp_text("LT_DIAG_SKIPPED", stage=w["stage"], err=w["err"]) for w in dw] + di
        return out, warns
    z = U.load_npz(path)
    eids = [str(e) for e in z["entry_ids"].tolist()]
    K_t = smm.stiffness(mesh, c.solver_cfg(), elem_mask=om)
    out = {}
    S_cache = {}
    for eid, F in loads:
        k = eids.index(eid)
        if disp_d == "I":
            nb = np.asarray(z["node_id"], dtype=np.int64)
            nm = np.asarray(mesh["node_id"], dtype=np.int64)
            ut6 = z["u"][k] if np.array_equal(nb, nm) else z["u"][k][np.searchsorted(nb, nm, sorter=np.argsort(nb))
                                                                   .clip(0, nb.size - 1)]
            sinfo = {"kind": "I", "far_frac": 0.0}
        else:
            e = ents[eid]
            am = e.raw
            pl = _sm_placement(c, plan, e, t.frame)
            skey = (ltm.mesh_sha(am), json.dumps(U.jsonable({kk: v for kk, v in pl.items() if kk in ("kind", "R", "t")}),
                                                 sort_keys=True))
            if skey not in S_cache:
                S_cache[skey] = ltm.build_disp(am, mesh, pl, wcfg, h, idn)
            Sm, sinfo = S_cache[skey]
            ut6 = smm.apply_disp(Sm, z[f"u_a_{k}"], sinfo.get("R"))
        out[eid] = _sm_row(c, S, K_t, ut6, F, float(z["C_ref"][k]), eid, X, u3, om_nodes, sinfo, warns)
    return out, warns


def _sm_row(c: Ctx, S: dict, K_t, ut6, F, C_ref: float, eid, X, u3: dict, om_nodes, sinfo: dict, warns: list) -> dict:
    m = smm.metrics(K_t, ut6, F, C_ref, lin_valid=float(S["lin_valid"]), imbalance_warn=float(S["imbalance_warn"]),
                    node_mask=om_nodes, entry_id=eid)
    for w in m["warnings"]:
        kw = {k: (f"{v:.3g}" if isinstance(v, float) else v) for k, v in w.items() if k != "code"}
        warns.append(_cmp_text(w["code"], lin_valid=S["lin_valid"], imbalance_warn=S["imbalance_warn"], **kw))
    row = {"C_lin": m["C_lin"], "C_ritz": m["C_ritz"], "rho": m["rho"], "imbalance_rel": m["imbalance_rel"],
           "umax_def": smm.umax_def(X, u3[eid], om_nodes) if eid in u3 else None, "C_ref": C_ref}
    if sinfo.get("kind") == "interp":
        row["sm_far_frac"] = sinfo.get("far_frac")
    return row


def _sm_view_u(c: Ctx, did: str, mesh: dict, u3):
    """3D 색·변형(SM-3): 강도 지표 스냅샷 = 강체 제거 u_def(Ω = 계획 sm_omega 영역 노드), 옛 = 해석값 그대로."""
    if _sm(c) is None:
        return u3
    plan = _lt_plan(c)
    reg = None
    if plan["sm_omega"] == "compare_region":
        reg = _lt_load_region(c, did)
    elif plan["sm_omega"] == "step_region":
        from esl.doe import step_graph as sg
        reg = sg.load_region(c.p("prep"))
    om = None if reg is None else ltm.active_nodes(mesh, reg)
    try:
        return smm.remove_rigid(np.asarray(mesh["x0"], dtype=np.float64), np.asarray(u3, dtype=np.float64), om)[:, :3]
    except EslError:
        return u3


def _sm_apply(c: Ctx, t, did: str, mesh: dict, loads: list, region, h: float, r: dict) -> list:
    """bd_eval 훅: per_esl 행에 SM 키(C_lin·C_ritz·rho·imbalance_rel·umax_def …)를 넣고 경고 문자열을 돌려줌. 실패 = 키 None +
    SM_SKIPPED(그 안은 lin 순위 밖 — rank)."""
    try:
        rows, warns = _sm_eval(c, t, did, mesh, loads, region, h, r.get("u") or {}, r.get("u6") or {})
    except (EslError, KeyError, ValueError, OSError) as exc:
        rows, warns = {}, [_cmp_text("SM_SKIPPED", stage="eval", err=getattr(exc, "code", type(exc).__name__))]
    for p in r["per_esl"]:
        add = rows.get(p["entry_id"]) or {k: None for k in SM_ROW_KEYS}
        p.update({k: v for k, v in add.items() if k != "C_ref"})
    c._sm_cref = {e: v.get("C_ref") for e, v in rows.items()}
    return warns
