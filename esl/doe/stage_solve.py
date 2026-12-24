"""강성 스터디 단계 — 안 풀이: 하중별 정적 풀이와 하중 전달 진단 풀이, 진단 결과 모음(모드 무관).
층: 아래(쓰는 것) = stage_common·stage_load·stage_stiffness·stage_region.
위(쓰는 곳) = stage_pos_u_eval·stage_compare_post·진입점 stages. 계산은 esl.doe.evaluate.
계약: esl_load_transfer.md(LT-10·13·20), esl_fint.md §6.2.
"""
from __future__ import annotations

import os

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import load_transfer as ltm
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import (
    BASELINE, Ctx, LT_JSON, LT_LOADS_ALT, LT_SEP, _cmp_doc, _cmp_text, _lt, _lt_plan, design_dir)
from esl.doe.stage_load import _lt_design, _lt_ents, _lt_labels, _lt_prep_doc, _plan_loads
from esl.doe.stage_region import _ev_mask
from esl.doe.stage_stiffness import _a_direct, _sm, _sm_view_u, _solve6
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- 진단 풀이(모드 무관, LT-10·20)
def _lt_truth_compare(c: Ctx, ents, props: dict, h: float, rc: dict, skip: set, warns: list) -> dict:
    """④ 참값 a_direct(LT-10): A 메시(스터디 물성)·A 영역 auto 3-2-1 직접 풀이 — ``_a_direct``(강성 지표 참조와 같은 인수분해)."""
    ad = _a_direct(c, "study", rc, h, warns, [])
    return {e: _truth_row("a_direct", a, a["f"]) for e, a in ad.items() if e not in skip}


def _truth_row(kind: str, p: dict, f) -> dict:
    a = np.linalg.norm(np.asarray(f, dtype=np.float64), axis=1)
    return {"kind": kind, "C": p["C"], "umax": p["umax"], "f": None, "u": None, "sum_abs_f": float(a.sum()),
            "max_abs_f": float(a.max()) if a.size else 0.0}


def _lt_truth_raw(c: Ctx, ents, skip: set, warns: list, infos: list) -> dict:
    """②③ 참값 a_direct(LT-20): A 메시·ESL raw 자기 물성·자기 지지(rank < 6 → A auto + LT_TRUTH_AUTO_SUPPORT) 직접 풀이 —
    ``_a_direct``(강성 지표 참조 u_ref 와 같은 인수분해·같은 해). 배율은 전달 오차 + 모델 차(A ≠ B)."""
    ad = _a_direct(c, "raw", None, 0.0, warns, infos)
    return {e: _truth_row("a_direct", a, a["f"]) for e, a in ad.items() if e not in skip}


def _ev(c: Ctx, mesh: dict, sup, loads, region=None, keep_u=(), six=False) -> dict:
    """해석 1회: 옛 스냅샷 = ``evaluate.evaluate`` 그대로, 강성 지표 스냅샷 = ``_solve6``(같은 값 + 주 하중 변위 keep_u 전체,
    six = 6 dof 해 보관 — 베이스라인 참조 변위)."""
    rkw = {"region": region} if region is not None else {}
    if _sm(c) is None:
        return ev.evaluate(mesh, sup, loads, c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"],
                           keep_u=list(keep_u), **rkw)
    prim = [e for e, _ in loads if LT_SEP not in str(e)]
    evm = _ev_mask(c, mesh)                      # v0.24.0 평가 영역(새 스냅샷만 — esl_fint.md §6.2)
    if evm is not None:
        rkw["eval_nodes"] = evm
    return _solve6(mesh, sup, loads, c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"],
                   keep_u=list(dict.fromkeys(list(keep_u) + prim)), keep6=prim if six else (), **rkw)


def _lt_eval(c: Ctx, t, did: str, mesh: dict, sup: list, loads: list, region, dd: str, h: float) -> dict:
    """BD_EVAL 하중 전달 스냅샷(모든 모드): 주 방식 하중 + 진단 variant(베이스라인 = 참값·alt·셀 훑기, 안 = alt_designs 일 때
    alt)를 인수분해 1회로 풀고 run/designs/<did>/load_transfer.json(진단)을 쓴다. 반환 = 주 방식 evaluate 결과 형식."""
    from esl.opt import target as tg
    L, plan = _lt(c), _lt_plan(c)
    ents = _lt_ents(c)
    labels = _lt_labels(c)
    dg = L.get("diag") or {}
    last = getattr(c, "_lt_last", None)
    if last is not None and last.get("did") == did:
        dst, cache, info = last["dst"], last["cache"], last["info"]
    else:
        dst, cache, info = ltm.dst_mesh(mesh, t.frame, region if plan["mask"] != "none" else None, h), {}, None
    if info is None:                             # once 의 안 = 베이스라인 하중 그대로 → 베이스라인 행
        prow = next((x for x in _lt_prep_doc(c).get("shapes") or [] if x.get("id") == BASELINE), {}) or {}
        info = {"variant": _lt_prep_doc(c).get("variant"), "fast_path": prow.get("fast_path"),
                "transfer": prow.get("transfer"),
                "per_esl": [{"entry_id": p["entry_id"], **(p.get("primary") or {})} for p in prow.get("per_esl") or []]}
    dwarn: list = []
    dinfo: list = []
    alt = tp.alt_variant(L)
    alt_label = None if alt is None else tp.variant_label(*alt)
    variants = []                                # [(label, loads, info|None)]
    if dg.get("enabled"):
        if did == BASELINE:
            vlist = tp.sweep_variants(L)[1:]
        else:
            vlist = [alt] if tp.alt_designs(L, plan) else []
        for v in vlist:
            try:
                if plan["reuse"] == "once" and did != BASELINE:
                    a = U.load_npz(c.p("prep", LT_LOADS_ALT))
                    vl = [(str(e), a["F"][k]) for k, e in enumerate(a["entry_ids"].tolist())]
                    vi = None
                else:
                    vl, vi = _plan_loads(c, plan, BASELINE if did == BASELINE else did, dst, v, cache)
                variants.append((tp.variant_label(*v), vl, vi))
            except (EslError, OSError, KeyError) as exc:
                dwarn.append({"stage": tp.variant_label(*v), "err": getattr(exc, "code", type(exc).__name__)})
    if plan["reuse"] == "once" and did != BASELINE and not variants:   # once 의 안 = 베이스라인 하중 그대로 — 진단 문서 없음
        return _ev(c, mesh, sup, loads, region)
    truth: dict = {}
    ident_ids: set = set()
    if did == BASELINE and dg.get("enabled") and plan["truth"] in ("self_direct", "compare"):
        for e in ents:                           # 같은 메시 = 원본 절점력 직접(같은 인수분해)
            key = "topo" if plan["truth"] == "self_direct" else "topo+coords"
            if dst["elem_mask"] is None and ltm.same_mesh(e.raw, mesh, key, c.coord_tol()):
                f, _ = tg.entry_load(tg.Target("S1", mesh, t.frame, []), e.raw)
                truth[e.meta["entry_id"]] = {"kind": "direct_nodal", "f": np.asarray(f, dtype=np.float64)}
                ident_ids.add(e.meta["entry_id"])
    all_loads = list(loads)
    for vname, vl, _vi in variants:
        all_loads += [(f"{eid}{LT_SEP}{vname}", f) for eid, f in vl]
    for eid, tv in truth.items():
        all_loads.append((f"{eid}{LT_SEP}truth", tv["f"]))
    keep = []
    if ident_ids:
        keep = [eid for eid, _ in loads if eid in ident_ids]
        keep += [f"{eid}{LT_SEP}{vname}" for vname, vl, _ in variants for eid, _ in vl if eid in ident_ids]
        keep += [f"{eid}{LT_SEP}truth" for eid in ident_ids]
    r = _ev(c, mesh, sup, all_loads, region, keep, six=did == BASELINE)
    prim_ids = [eid for eid, _ in loads]
    by = {p["entry_id"]: p for p in r["per_esl"]}
    rp = {"per_esl": [by[e] for e in prim_ids], "warnings": [w for w in r["warnings"] if w.get("entry_id") in prim_ids],
          "stats": r["stats"], "u": {e: r["u"][e] for e in prim_ids if e in r.get("u", {})},
          "u6": {e: r["u6"][e] for e in prim_ids if e in (r.get("u6") or {})}}
    try:
        pv = {p["entry_id"]: p for p in info["per_esl"]}
        per = []
        for eid in prim_ids:
            row = {"entry_id": eid, "label": labels.get(eid, str(eid)[:8]),
                   "primary": {**{k: v for k, v in (pv.get(eid) or {}).items() if k != "entry_id"},
                               "C": by[eid]["C"], "umax": by[eid]["umax"]}}
            for vname, vl, vi in variants:
                if vname != alt_label:
                    continue
                q = next((x for x in (vi or {}).get("per_esl") or [] if x["entry_id"] == eid), {})
                rr = by.get(f"{eid}{LT_SEP}{vname}")
                if rr is not None:
                    row["alt"] = {**{k: v for k, v in q.items() if k != "entry_id"}, "variant": vname, "C": rr["C"],
                                  "umax": rr["umax"]}
            per.append(row)
        prow = next((x for x in _lt_prep_doc(c).get("shapes") or [] if x.get("id") == did), {}) or {}
        ddoc = {"id": did, "status": "OK", "variant": info.get("variant"), "fast_path": info.get("fast_path"),
                "transfer": info.get("transfer"), "per_esl": per}
        if prow.get("supports") is not None:
            ddoc["supports"] = {k: v for k, v in prow["supports"].items() if k != "nodes"}
        if prow.get("region") is not None:
            ddoc["region"] = prow["region"]
        if did == BASELINE and dg.get("enabled"):
            if plan["truth"] == "compare":
                truth.update(_lt_truth_compare(c, ents, U.read_json(c.p("prep", "base.json"))["props"], h, L["region"],
                                               set(truth), dwarn))
            elif plan["truth"] == "a_direct":
                truth.update(_lt_truth_raw(c, ents, set(truth), dwarn, dinfo))
            for eid in ident_ids:
                q = by[f"{eid}{LT_SEP}truth"]
                truth[eid].update(C=q["C"], umax=q["umax"], u=r["u"].get(f"{eid}{LT_SEP}truth"))
            vrows = [{"variant": info.get("variant"), "entry_id": eid, "f": f, "C": by[eid]["C"],
                      "umax": by[eid]["umax"], "u": r["u"].get(eid)} for eid, f in loads]
            for vname, vl, _vi in variants:
                for eid, f in vl:
                    q = by[f"{eid}{LT_SEP}{vname}"]
                    vrows.append({"variant": vname, "entry_id": eid, "f": f, "C": q["C"], "umax": q["umax"],
                                  "u": r["u"].get(f"{eid}{LT_SEP}{vname}")})
            rows = ltm.diag_rows(vrows, truth, labels)
            kinds = {v["kind"] for v in truth.values()}
            ddoc["d000"] = {"truth": (next(iter(kinds)) if len(kinds) == 1 else ("mixed" if kinds else None)),
                            "identity": bool(ident_ids) and len(ident_ids) == len(prim_ids), "rows": rows,
                            "n_factorizations": int(r["stats"].get("n_factorizations", 0))}
            del vrows
        ddoc["warnings"] = [_cmp_text("LT_DIAG_SKIPPED", stage=w["stage"], err=w["err"]) for w in dwarn] + dinfo
        U.write_json(c.writer.guard(os.path.join(dd, LT_JSON)), U.jsonable(ddoc))
    except (EslError, KeyError, ValueError, TypeError, FloatingPointError) as exc:   # 진단 실패는 결과를 막지 않음
        code = getattr(exc, "code", type(exc).__name__)
        U.write_json(c.writer.guard(os.path.join(dd, LT_JSON)),
                     {"id": did, "status": "OK", "variant": info.get("variant"),
                      "warnings": [_cmp_text("LT_DIAG_SKIPPED", stage="diag", err=code)]})
    r.clear()
    return rp


# ---------------------------------------------------------------- 결과 모음(모드 무관, LT-13·20)
def _lt_post(c: Ctx, R: dict, results: list[dict]) -> tuple[dict, dict, dict, list]:
    """BD_POST 진단 모음(post/load_transfer_diag.json) · result 요약 · ranking.csv 끝 열 값 · 경고(모든 모드).
    반환 (result.load_transfer, csv 열 {did: [...]}, diag 문서, 경고)."""
    L, plan = _lt(c), _lt_plan(c)
    pdoc = _lt_prep_doc(c)
    prow = {x["id"]: x for x in pdoc.get("shapes") or []}
    warns: list = []
    ddocs = {}
    for r in results:
        p = os.path.join(design_dir(c, r["id"]), LT_JSON)
        if os.path.isfile(p):
            try:
                ddocs[r["id"]] = U.read_json(p)
            except (OSError, ValueError):
                pass
    d0 = ddocs.get(BASELINE) or {}

    def worst_alt(dd):
        v = [float(x["alt"]["C"]) for x in dd.get("per_esl") or [] if x.get("alt") and x["alt"].get("C") is not None]
        return max(v) if v else None
    c0 = worst_alt(d0)
    alt = tp.alt_variant(L)
    once = plan["reuse"] == "once"
    csv_cols: dict = {}
    score_alt: dict = {}
    shapes = []
    base_prim = [x.get("primary") or {} for x in (prow.get(BASELINE) or {}).get("per_esl") or []]
    for r in results:
        did = r["id"]
        dd = ddocs.get(did) or {}
        pr = prow.get(did) or {}
        sa = None
        if alt is not None and r.get("status") == "OK":
            ca = worst_alt(dd)
            sa = None if ca is None or not c0 else ca / c0
        if sa is not None:
            score_alt[did] = sa
        if not once or did == BASELINE:          # once = 베이스라인 1행(모든 안 같은 하중), per_target = 대상마다
            per = dd.get("per_esl") or [{"entry_id": x["entry_id"], "label": x.get("label"), "primary": x.get("primary")}
                                        for x in pr.get("per_esl") or []]
            row = {"id": did, "status": r.get("status"), "transfer": pr.get("transfer") or dd.get("transfer"),
                   "per_esl": per}
            for k in ("supports", "region"):
                if pr.get(k) is not None:
                    row[k] = {kk: v for kk, v in pr[k].items() if kk != "nodes"}
            if sa is not None:
                row["score_alt"] = sa
            shapes.append(row)
        prim = base_prim if once else [x.get("primary") or {} for x in (dd.get("per_esl") or pr.get("per_esl") or [])]
        ff = [float(x["far_frac"]) for x in prim if x.get("far_frac") is not None]
        dm = [float(x["dM_rel_before"]) for x in prim if x.get("dM_rel_before") is not None]
        csv_cols[did] = [dd.get("variant") or pdoc.get("variant") or "", max(ff) if ff else "", max(dm) if dm else "",
                         "" if sa is None else sa]
        for w in dd.get("warnings") or []:
            warns.append(f"{w} — {did}")
    rows = (d0.get("d000") or {}).get("rows") or []
    order = [tp.variant_label(*v) for v in tp.sweep_variants(L)]
    summ = ltm.summary(rows, order)
    rank_same = None
    if alt is not None and score_alt:
        ids = [x["id"] for x in R["ranking"] if x["id"] in score_alt]
        if ids and len(ids) == len(R["ranking"]):
            rank_same = ids == sorted(ids, key=lambda i: (score_alt[i], ids.index(i)))
    ref = d0.get("d000") or {}
    diag = {"schema": ltm.DIAG_SCHEMA, "scenario": c.scn, "method": L["method"], "cell_size_mm": L.get("cell_size_mm"),
            "alt": None if alt is None else {"method": alt[0], "cell_size_mm": alt[1]},
            "plan": pdoc.get("plan") or {"id": plan["id"], "reuse": plan["reuse"]},
            "reference": {"did": BASELINE, "source": (_cmp_doc(c).get("reference_source") if plan["truth"] == "compare" else
                                                      plan["truth"]),
                          "identity": bool(ref.get("identity")), "truth": ref.get("truth")},
            "shapes": shapes, "d000": {"truth": ref.get("truth"), "rows": rows},
            "warnings": [*(pdoc.get("warnings") or []), *warns], "seconds": pdoc.get("seconds")}
    if once and score_alt:
        diag["score_alt"] = score_alt
    out = {**tp.public(L), "plan": plan["id"], "alt": diag["alt"], "truth": ref.get("truth"), "summary": summ,
           "rank_alt_same": rank_same, "warnings_n": len(diag["warnings"])}
    if "support" not in L:                       # ①②③ 결과 요약 키도 같은 모양(지지·영역 = 해당 없음)
        out.update(support=None, region_mode=None)
    return out, csv_cols, diag, warns


def _lt_view3d_ref(c: Ctx, t, results: list[dict], shown: list[str]) -> tuple[dict, dict, list]:
    """LT-9(④ 전용): 표시 형상(상위 k)의 최악 ESL 마다 d000 view3d post/view3d/d000_e<kk>/(인수분해 1회 + keep_u).
    반환 (view3d_ref{entry_id: dir}, view3d_esl{did: entry_id}, 경고)."""
    from esl.view3d import build_view
    by = {r["id"]: r for r in results}
    v_esl = {d: by[d].get("worst_entry_id") for d in [BASELINE] + shown if by.get(d) and by[d].get("worst_entry_id")}
    eids = [e["id"] for e in c.D["entries"]]
    want = sorted({v_esl[d] for d in shown if d in v_esl and v_esl[d] in eids}, key=eids.index)
    if not want:
        return {}, v_esl, []
    try:
        tgt, _reg, loads, _ = _lt_design(c, t, BASELINE)
        sel = [(e, f) for e, f in loads if e in want]
        r = ev.evaluate(tgt.mesh, list(tgt.supports), sel, c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"],
                        keep_u=[e for e, _ in sel])
        ref = {}
        for e, f in sel:
            name = f"{BASELINE}_e{eids.index(e):02d}"
            od = c.writer.fresh_dir(c.p("post", "view3d", name), c.out)
            build_view(od, node_id=tgt.mesh["node_id"], x0=tgt.mesh["x0"], conn=tgt.mesh["conn"],
                       elem_type=tgt.mesh["elem_type"], f=f, u_rel=_sm_view_u(c, BASELINE, tgt.mesh, r["u"][e]),
                       supports=[{"node_id": n, "dof": d} for n, d in tgt.supports], key=f"doe/{name}", esl_run_id=str(e))
            ref[e] = name
        return ref, v_esl, []
    except EslError as exc:
        return {}, v_esl, [f"VIEW3D_FAILED: {BASELINE}_e {exc.code}"]
