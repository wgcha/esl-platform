"""강성 스터디 단계 — ④ 형상 비교의 후처리(BD_POST): 순위·메시 품질 순위·메시 편향 확인·CSV·결과 문서.
층: 아래(쓰는 것) = stage_common·stage_input·stage_region·stage_jig·stage_sources·stage_jig_grid·stage_rank 등 14개.
위(쓰는 곳) = 진입점 stages.
계약: esl_step_compare.md §5, esl_compare_mesh_options.md, esl_jig_grid_map.md.
"""
from __future__ import annotations

import csv
import io
import os

import numpy as np

from esl.doe import load_method_sources
from esl.doe import evaluate as ev
from esl.doe import mesh_gmsh as mg
from esl.doe import rank as rk
from esl.doe import scenario as sc
from esl.doe import stiffness_metric as smm
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import (
    BASELINE, Ctx, LT_CSV_COLS, LT_DIAG_JSON, _bs, _cmp_by, _cmp_doc, _cmp_mesh_dir, _cmp_name, _cmp_text, _lt,
    _msg_fmt, _shape, design_dir)
from esl.doe.stage_compare_load import _lt_mesh_loads
from esl.doe.stage_design import _cfg_hash
from esl.doe.stage_input import REF_CASE_MSG
from esl.doe.stage_jig import JIG_CSV_COLS
from esl.doe.stage_jig_grid import _jg_nf, _jg_nf_shapes, _jg_warn_rows
from esl.doe.stage_jig_post import _jig_csv, _jig_csv_arg, _jig_pe_csv, _jig_post
from esl.doe.stage_jig_view import _jig_extras, _other_view
from esl.doe.stage_post import PER_ESL_COLS, SM_CSV_MID, _ref_csv, _sm_csv, _view3d
from esl.doe.stage_rank import _sm_post, _sm_post_warn
from esl.doe.stage_region import _ev_summary
from esl.doe.stage_scene import _scn_begin, _scn_finish
from esl.doe.stage_solve import _lt_post, _lt_view3d_ref
from esl.doe.stage_sources import _jg_kind, _jg_out_counts, _jg_rank_marks
from esl.errors import EslError
from esl.library import _util as U
from esl.mesh import route as mroute


# ---------------------------------------------------------------- ④ 형상 직접 비교 (v0.14.0, esl_step_compare.md §5)
# 폴더: input/shapes/<did>.step · prep/{shapes.json, shapes/<did>/mesh/, base.json, base_mesh.npz, loads.npz, compare.json}
# · run/designs/<did>/ · post/ · best/<did>/(형상 메시 ch_r.rad·ch_r.fem) · report.html. paicad 단계 없음(BD_GEOM SKIPPED).
LT_LIMIT_MSG = ("하중은 ESL 원본 절점력을 모든 형상(기준 포함)에 같은 규칙으로 옮긴 것입니다(일 등가 = 형상 면 최근접점 형상함수, 셀 = "
                "셀 합력·합모멘트 최소노름 분배) — 하중 전달 방식·진단 요약(기준 대비 umax·C 배율, MAC)은 '하중 전달' 절")
LIMIT_MSG = ("형상마다 새 메시 — 작은 차이는 메시 차이일 수 있음(잡음 바닥 미측정)", "모든 STEP 이 같은 좌표계·같은 위치라는 전제"
             "(어긋난 형상은 정렬 검사로 제외)", "형상 단순화는 작은 구멍 메움만(면적 < compare.defeature.min_hole_area_mm2, "
             "enabled: false 면 없음) — 필렛 제거·비드 억제(min_bead_height_mm, 기록만) 없음, 그 외는 gmsh 설정만 같게")


# ---------------------------------------------------------------- v0.16.0 메시 방식(esl_compare_mesh_options.md §4A·§7)
def _defeat_lists(c: Ctx, shapes: list[dict]) -> dict:
    """보고서 '작은 형상 억제' 절: defeature 형상의 mesh/defeature.json(없으면 빈 목록)."""
    out = {}
    for x in shapes:
        if x.get("mesh_method") == "defeature":
            p = os.path.join(_cmp_mesh_dir(c, x["id"]), mg.DEFEAT_LIST)
            out[x["id"]] = U.read_json(p) if os.path.isfile(p) else {"n": 0, "features": []}
    return out


# ---------------------------------------------------------------- v0.24.8 격자 지그(esl_jig_grid_map.md — 순수 모듈 esl.mech.grid_map,
# 계획 열 jig_fix grid·jig_ctx shape). 다른 메시 계획(④·옛 ③)에서 Case 지그(04_esl 맞춤 하중·tie·g·스프링 k)를 cell_mm 공통 격자로 형상마다
# 사상해 지그 변위·스프링 방식으로 푼다. 호출부는 지그 종류 값(_jg_kind = tp.jig_kind)만 읽는다 — 시나리오 이름 분기 없음.
MQ_CSV_COLS = ["mq_fail_ratio", "mq_tria_pct"]       # v0.21.0 SH-23 끝 열(새 스냅샷만)


def _sel_mq_base(c: Ctx, inp: dict) -> dict | None:
    """③(bs_mq = base) 기준 메시 품질(prep/input.json mesh.quality — step_graph.mesh0 기록) → {summary{fail_ratio, tria_pct, warn},
    warning(구조화 MESH_QUALITY_RANK{scope base, fail_ratio, tria_pct} | None)}. 품질 기록 없음(옛 코어)·해당 없음 = None."""
    if _bs(c, "bs_mq") != "base":
        return None
    q = (inp.get("mesh") or {}).get("quality")
    if not isinstance(q, dict) or q.get("fail_ratio") is None:
        return None
    fl = mroute.rank_flag(q, _shape(c)["mesh_route"]["rank_quality"])
    summ = {"fail_ratio": q["fail_ratio"], "tria_pct": q.get("tria_pct"), "warn": fl is not None}
    warning = None
    if fl is not None:
        msg = _cmp_text("MESH_QUALITY_RANK", fail_ratio=f"{float(q['fail_ratio']) * 100:.1f} %",
                        tria_pct=f"{float(q.get('tria_pct') or 0.0):.1f}")
        warning = {"code": "MESH_QUALITY_RANK", "message": msg, "scope": "base", "fail_ratio": q["fail_ratio"],
                   "tria_pct": q.get("tria_pct")}
    return {"summary": summ, "warning": warning}


def _cmp_mq_rank(c: Ctx, R: dict, shapes: dict) -> dict | None:
    """v0.21.0 SH-22·23(계획 열 bs_mq = shapes, 새 스냅샷만): compare.json 형상 행 mq(메시 품질 미달) → 순위 행 mq{fail_ratio,
    tria_pct} + 행 warn += MESH_QUALITY_RANK(순위 그대로), 결과 경고 {scope shapes, n, shapes[{id, name, fail_ratio, tria_pct}]}(기준
    d000 포함), summary.best_clean_mq = 품질 경고 없는 최상위 형상 id(없으면 None). 해당 없음 = None."""
    if _bs(c, "bs_mq") != "shapes":
        return None
    rows = []
    for x in R["ranking"]:
        fl = (shapes.get(x["id"]) or {}).get("mq")
        if isinstance(fl, dict):
            x["mq"] = {"fail_ratio": fl["fail_ratio"], "tria_pct": fl["tria_pct"]}
            x["warn"] = list(x.get("warn") or []) + ["MESH_QUALITY_RANK"]
            rows.append({"id": x["id"], "name": (shapes.get(x["id"]) or {}).get("name"), **x["mq"]})
    b = (shapes.get(BASELINE) or {}).get("mq")
    if isinstance(b, dict):
        rows.insert(0, {"id": BASELINE, "name": (shapes.get(BASELINE) or {}).get("name"),
                        "fail_ratio": b["fail_ratio"], "tria_pct": b["tria_pct"]})
    warning = None
    if rows:
        msg = _cmp_text("MESH_QUALITY_RANK", fail_ratio=f"{max(r['fail_ratio'] for r in rows) * 100:.1f} %",
                        tria_pct=f"{max(r['tria_pct'] for r in rows):.1f}")
        warning = {"code": "MESH_QUALITY_RANK", "message": msg, "scope": "shapes", "n": len(rows), "shapes": rows}
    best = next((x["id"] for x in R["ranking"] if "mq" not in x), None)
    return {"rows": rows, "warning": warning, "best_clean_mq": best}


def _cmp_ranking_csv(rank: dict, results: list[dict], shapes: dict, entry_ids: list[str], lt_cols: dict | None = None,
                     sm_key: str | None = None, mq_cols: bool = False, jig: dict | None = None, ref_col: bool = False) -> str:
    """④ ranking.csv: 변수 열 대신 name·file_name. v0.16.0 끝 열(§7·C2-D-22) = source·mesh_method·hausdorff_mm·refine_h_mm·
    elem_ratio_ref(기존 열 위치 불변). v0.20.0 LT-13 lt_cols(새 스냅샷만) = 끝 열 lt_method·lt_far_frac·lt_dM_rel·score_alt."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    mid_h = (SM_CSV_MID + [f"C_{e}" for e in entry_ids] + [f"C_solve_{e}" for e in entry_ids]) if sm_key else \
        (["score", "improvement", "worst", "umax", "epsmax"] + [f"C_{e}" for e in entry_ids])
    w.writerow(["id", "rank", "status", "name", "file_name"] + mid_h + PER_ESL_COLS + [f"ratio_{e}" for e in entry_ids]
               + MESH_CSV_COLS + (LT_CSV_COLS if lt_cols is not None else []) + (MQ_CSV_COLS if mq_cols else [])
               + (JIG_CSV_COLS if jig is not None else [])
               + [f"{k}_{pe}" for pe in (jig or {}).get("pes") or () for k in ("C", "umax")]   # v0.24.8 격자 지그만(pes)
               + (["jig_ref"] if ref_col else []))                                           # 통합 INT-10(강제 부여 스냅샷만)
    rr = {x["id"]: x for x in rank["ranking"]}
    b0 = next((r for r in results if r["id"] == BASELINE), None)
    for r in sorted(results, key=lambda x: x["id"]):
        x = rr.get(r["id"])
        sh = shapes.get(r["id"]) or {}
        head = [r["id"], "", r["status"], sh.get("name") or "", sh.get("file_name") or ""]
        C = {p["entry_id"]: p["C"] for p in r.get("per_esl") or []}
        extra = [""] * (len(PER_ESL_COLS) + len(entry_ids))
        if r["id"] == BASELINE:
            row = head + [1.0, 0.0, rank["baseline"]["worst_entry_id"], rank["baseline"]["umax"], rank["baseline"]["epsmax"]]
            extra = [1.0, 0.0, False, 0, 0, 0.0, ""] + [1.0 if e in C else "" for e in entry_ids]
        elif x is not None:
            head[1] = x["rank"]
            row = head + [x["score"], x["improvement"], x["worst_entry_id"], x["umax"], x["epsmax"]]
            ratio = {p["entry_id"]: p["ratio"] for p in x.get("per_esl") or []}
            extra = [x.get(k, "") if x.get(k) is not None else "" for k in PER_ESL_COLS] + [ratio.get(e, "")
                                                                                       for e in entry_ids]
        else:
            row = head + ["", "", "", "", ""]
        row = (row[:5] + _sm_csv(rank, r, x, entry_ids, sm_key)) if sm_key else (row + [C.get(e, "") for e in entry_ids])
        mqv = (x or {}).get("mq") if mq_cols else None
        w.writerow(row + extra + _mesh_csv(sh)
                   + ((lt_cols.get(r["id"]) or [""] * len(LT_CSV_COLS)) if lt_cols is not None else [])
                   + (([mqv["fail_ratio"], mqv["tria_pct"]] if mqv else ["", ""]) if mq_cols else [])
                   + (_jig_csv(rank, r["id"], x, jig["block"]) if jig is not None else [])
                   + [v for pe in (jig or {}).get("pes") or () for v in _jig_pe_csv(r, b0, pe, x is not None or
                                                                                      r["id"] == BASELINE)]
                   + (_ref_csv(r["id"], x) if ref_col else []))
    return buf.getvalue()


MESH_CSV_COLS = ["source", "mesh_method", "hausdorff_mm", "refine_h_mm", "elem_ratio_ref"]


def _mesh_csv(sh: dict) -> list:
    fd = sh.get("fidelity") or {}
    rf = sh.get("refine") or {}
    v = [sh.get("source"), sh.get("mesh_method"), fd.get("hausdorff_mm"), rf.get("h_mm") if rf else None,
         rf.get("elem_ratio_ref") if rf else None]
    return ["" if x is None else x for x in v]


def _cmp_export(c: Ctx, did: str, props: dict) -> list[str]:
    """SC-D-11 형상 메시 산출물 → best/<did>/{ch_r.rad, ch_r.fem}(전 OK 형상, keep_files_top 무관)."""
    dz = ev.load_design(design_dir(c, did))
    ne = dz["conn"].shape[0]
    mesh = {"node_id": dz["node_id"], "x0": dz["x"], "conn": dz["conn"], "elem_type": dz["type"], "elem_pid": dz["pid"],
            "elem_id": np.arange(1, ne + 1, dtype=np.int64), "thickness": np.full(ne, float(props["t"])),
            "E": np.full(ne, float(props["E"])), "nu": np.full(ne, float(props["nu"]))}
    bd = c.writer.fresh_dir(c.p("best", did), c.out)
    from esl.doe import export_mesh
    return export_mesh.write(bd, mesh, guard=c.writer.guard)


MESH_HEAD_CODES = ("COMPARE_MESH_METHOD_MIXED", "REMESH_USED", "REMESH_FIDELITY_WARN", "MESH_INPUT_SIZE_DIFF",
                   "MESH_INPUT_DISCONNECTED", "MESH_REFINED")


def _refine_hr(c: Ctx, row: dict) -> float:
    """수렴 점검 h_r(C2-D-24): 전역 = 세분화 h, 국부 = 그 형상의 평균 요소 크기 √(ΣA/n)(같은 면에 같은 Field 를 줄 수
    없으므로 전역 대표값). 하한 refine.min_size_mm, 1e-3 mm 반올림(캐시 키)."""
    from esl.doe import mesh_refine as mr
    rf = row.get("refine") or {}
    if rf.get("kind") != "local":
        h = float(rf["h_mm"])
    else:
        m = mg.load_mesh(_cmp_mesh_dir(c, row["id"]))
        conn = np.asarray(m["conn"])
        A = mg._elem_area(np.asarray(m["x0"]), np.where(conn >= 0, conn, conn[:, :1]), np.asarray(m["elem_type"]))
        h = float(np.sqrt(float(np.sum(A)) / max(int(A.size), 1)))
    return round(max(h, float(mr._rcfg(c.cfg)["min_size_mm"])), 3)


def _cmp_refine_bias(c: Ctx, t, doc: dict, results: list[dict], tol_rank: float, echo) -> tuple[dict, list, list]:
    """C2-D-24 수렴 점검: 세분화 형상이 쓴 h_r 마다 기준 d000 STEP 을 h_r 로 다시 메시·해석(같은 frame·하중 규칙, 캐시
    run/designs/d000_h<h>/ — done.json 해시 같으면 재사용) → δ_e = C_ref(h_r)/C_ref(h) − 1. 반환 ({id: refine_bias}, 경고, info)."""
    from esl.doe import mesh_refine as mr
    rc = mr._rcfg(c.cfg)
    conv = rc.get("convergence") or {}
    by_res = {r["id"]: r for r in results}
    refined = [s for s in doc["shapes"] if s.get("mesh_method") == "refine" and s.get("refine")
               and (by_res.get(s["id"]) or {}).get("status") == "OK" and s["id"] != BASELINE]
    if not conv.get("enabled", True) or not refined:
        return {}, [], []
    ref = next(s for s in doc["shapes"] if s["id"] == BASELINE)
    if doc.get("reference_source") == "case" or ref.get("source") != "step":
        echo("[bd_post] 수렴 점검 생략 — 기준이 Case 메시 또는 메시 입력")
        return {}, [], [_cmp_text("REFINE_CONVERGENCE_SKIPPED")]
    tol = float(conv["tol"]) if conv.get("tol") is not None else float(tol_rank)
    base = by_res[BASELINE]
    C_h = {p["entry_id"]: float(p["C"]) for p in base.get("per_esl") or []}
    row0 = _cmp_by(c).get(BASELINE) or {}
    src = c.p(row0["rel"])
    bmeta = U.read_json(c.p("prep", "base.json"))
    props = bmeta["props"]
    ccfg = sc.compare_cfg(c.cfg)
    hr_of = {s["id"]: _refine_hr(c, s) for s in refined}
    from esl.doe import mesh_remesh
    tools = mesh_remesh.build_versions()
    C_hr: dict[float, dict | None] = {}
    errs: dict[float, str] = {}
    for hr in sorted(set(hr_of.values()), reverse=True):
        dd = design_dir(c, f"{BASELINE}_h{hr:g}")
        c.writer.makedirs(dd)
        sha = ev.config_hash({"step": row0.get("sha256"), "h_r": hr, "cfg": _cfg_hash(c), "props": props,
                              "profile": bmeta.get("profile"), "frame": ev.config_hash(bmeta["frame"]),
                              "refine": ev.config_hash({k: v for k, v in rc.items() if k != "convergence"}),
                              "entries": [e["id"] for e in c.D["entries"]],
                              "tools": tools,      # 판정(tol·same_h)은 캐시 키 아님, gmsh·occ 버전은 키(메시가 바뀜)
                              **({"load_transfer": ev.config_hash(tp.hash_view(_lt(c)))} if _lt(c) else {})})
        prev = ev.reusable(dd, sha)
        if prev is not None and prev.get("status") == "OK":
            C_hr[hr] = {p["entry_id"]: float(p["C"]) for p in U.read_json(os.path.join(dd, ev.RESULT_JSON))["per_esl"]}
            echo(f"[bd_post] 수렴 점검 d000 h {hr:g} mm — 이전 결과 재사용")
            continue
        try:
            a = {"stage": "refine_global", "max_elems": int(rc["max_elems"])}
            mesh, meta = mg.run_isolated(src, os.path.join(dd, "mesh"), hr, mr.attempt_cfg(ccfg, a), props,
                                         opt_cfg=c.ocfg, max_elems=int(rc["max_elems"]))
            if _lt(c) is not None:              # v0.20.0 LT-1 같은 규칙(영역·지지 이전·하중 전달)
                dt, reg_r, loads = _lt_mesh_loads(c, t, mesh)
                rkw_r = {"region": reg_r} if reg_r is not None else {}
            else:
                dt = sc.compare_target(mesh, t.frame)
                loads, _ = sc.entry_loads(dt, c.entries(raw=False), c.mapping_opts())
                rkw_r = {}
            r = ev.evaluate(dt.mesh, list(dt.supports), loads, c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"],
                            **rkw_r)
            rd = ev.result_doc(f"{BASELINE}_h{hr:g}", "OK", {}, mesh={"n_nodes": dt.n_nodes, "n_elems": dt.n_elems, "h": hr},
                               solve=r["stats"], per_esl=r["per_esl"], warnings=r["warnings"])
            U.write_json(c.writer.guard(os.path.join(dd, ev.RESULT_JSON)), rd)
            ev.write_done(dd, sha, "OK", c.writer)
            C_hr[hr] = {p["entry_id"]: float(p["C"]) for p in r["per_esl"]}
            echo(f"[bd_post] 수렴 점검 d000 h {hr:g} mm · 요소 {dt.n_elems} · solve {r['stats']['seconds']:.1f} s")
        except EslError as exc:
            if exc.code == "GMSH_UNAVAILABLE":
                raise
            C_hr[hr] = None
            errs[hr] = f"{exc.code}: {exc.message}"
            echo(f"[bd_post] 수렴 점검 d000 h {hr:g} mm 실패 {exc.code}: {exc.message}")
    out, warns, infos = {}, [], []
    same_h = bool(conv.get("same_h_baseline", False))
    for s in refined:
        hr = hr_of[s["id"]]
        cr = C_hr.get(hr)
        if cr is None:
            out[s["id"]] = {"h_mm": hr, "delta_max": None, "tol": tol, "over_tol": False, "per_esl": [],
                            "error": errs.get(hr)}
            infos.append(f"REFINE_CONVERGENCE_SKIPPED: {s['id']} {s['name']} 기준 d000 h {hr:g} mm 해석 실패 — {errs.get(hr)}")
            continue
        per = [{"entry_id": e, "delta": cr[e] / C_h[e] - 1.0, "C_h": C_h[e], "C_hr": cr[e]}
               for e in C_h if C_h[e] > 0 and e in cr]
        dmax = max((abs(p["delta"]) for p in per), default=0.0)
        b = {"h_mm": hr, "delta_max": dmax, "tol": tol, "over_tol": bool(dmax > tol), "per_esl": per,
             "same_h_baseline": same_h}
        if same_h:
            mine = {p["entry_id"]: float(p["C"]) for p in by_res[s["id"]].get("per_esl") or []}
            for p in per:
                if p["entry_id"] in mine and p["C_hr"] > 0:
                    p["ratio_same_h"] = mine[p["entry_id"]] / p["C_hr"]
            if mine and cr:
                sc_h = max(mine.values()) / max(cr[e] for e in mine if e in cr)
                b.update(score_same_h=sc_h, improvement_same_h=1.0 - sc_h)
        out[s["id"]] = b
        if b["over_tol"]:
            warns.append(_cmp_text("MESH_REFINE_BIAS", name=f"{s['id']} {s['name']}", h=f"{hr:g}",
                                   delta=f"{dmax * 100:.2f} %", tol=f"{tol * 100:g} %"))
    return out, warns, infos


def _shape_ext(s: dict, bias: dict | None = None) -> dict:
    """v0.16.0 결과 shape 보강(§3): source·mesh_method(+ part_id, fidelity, refine, refine_bias 있을 때만)."""
    out = {"source": s.get("source") or "step", "mesh_method": s.get("mesh_method")}
    if s.get("source") == "mesh":
        out["part_id"] = s.get("part_id")
    for k in ("fidelity", "refine", "diag"):
        if s.get(k):
            out[k] = s[k]
    if s.get("mesh_method") == "defeature" and s.get("defeature"):   # v0.16.1 §5A.5(cad 형상의 holes 기록은 넣지 않음 — 바이트 불변)
        out["defeature"] = s["defeature"]
    if bias:
        out["refine_bias"] = bias
    return out


def _cmp_post(c: Ctx, echo) -> dict:
    """BD_POST ④: 순위·ESL별 지표(§11·§11.4 그대로), 민감도 생략(COMPARE_NO_PARAMS), 형상 이름, view3d(기준 + 상위 k),
    메시 산출물(전 OK 형상), report.html → post/result.json."""
    c.progress(0)
    t, bmeta = sc.load_base(c.p("prep"))
    doc = _cmp_doc(c)
    shapes = {r["id"]: r for r in doc["shapes"]}
    results = []
    for r in doc["shapes"]:
        p = os.path.join(design_dir(c, r["id"]), ev.RESULT_JSON)
        if r["status"] == "READY" and os.path.isfile(p):
            results.append(U.read_json(p))
        elif r["status"] == "READY":
            results.append(ev.result_doc(r["id"], "CANCELED", {}))
        else:
            results.append(ev.result_doc(r["id"], r["status"], {}, code=r.get("code"), message=r.get("message")))
    S_ = _sm_post(c)
    nf = _jg_nf(c, None) if S_ is not None and S_.get("grid_rank") else None     # v0.24.8 JG §3: 격자 순위만(그 밖 None 그대로)
    c._jg_nf = nf
    nf_kw = _jg_nf_shapes(c, results) if nf is not None else {}                  # fix JG-26: 메시가 다른 형상만 nf_d
    R = rk.rank(results, noise_floor=nf, tol=float(c.cfg["rank"]["ratio_tol"]), extra_failed={"FAILED_SIZE": "size"}, **nf_kw,
                **({"metric": S_["metric_effective"], "lin_form": S_["lin_form"],
                    "lin_valid": float(S_["lin_valid"])} if S_ else {}))
    rk.attach_shapes(R, shapes)
    _jg_rank_marks(c, R, S_["metric_effective"] if S_ else "solve", S_["lin_form"] if S_ else None)   # v0.25.2(새 스냅샷만)
    mq_res = _cmp_mq_rank(c, R, shapes)          # v0.21.0 SH-23: 메시 품질 미달 형상 ⚠(순위 유지) — 새 스냅샷만(없으면 None)
    bias, bias_w, bias_i = _cmp_refine_bias(c, t, doc, results, float(R["ratio_tol"]), echo)     # v0.16.0 C2-D-24
    for x in R["ranking"]:
        x["shape"].update(_shape_ext(shapes.get(x["id"]) or {}, bias.get(x["id"])))
        b = bias.get(x["id"]) or {}
        if b.get("improvement_same_h") is not None:            # same_h_baseline: 원래 개선율과 함께 표시
            x["improvement_same_h"] = b["improvement_same_h"]
    R["baseline"]["shape"].update(_shape_ext(shapes.get(BASELINE) or {}))
    labels = {e["id"]: e.get("label") or e["id"][:8] for e in c.D["entries"]}
    for x in R["ranking"]:
        for p in x["per_esl"]:
            p["label"] = labels.get(p["entry_id"], p["entry_id"][:8])
    by = {x["id"]: x for x in R["ranking"]}
    for r in results:
        if r["id"] == BASELINE:
            r["score"] = 1.0
        elif r["id"] in by:
            r["score"] = by[r["id"]]["score"]
        p = os.path.join(design_dir(c, r["id"]), ev.RESULT_JSON)
        if os.path.isfile(p):
            U.write_json(c.writer.guard(p), r)
    c.progress(20)
    c.writer.makedirs(c.p("post"))
    eids = [e["id"] for e in c.D["entries"]]
    L = _lt(c)
    lt_res = lt_cols = lt_diag = None
    lt_w: list = []
    if L is not None:                            # v0.20.0 LT-10·13 진단 모음·요약·CSV 끝 열
        try:
            lt_res, lt_cols, lt_diag, lt_w = _lt_post(c, R, results)
        except (EslError, OSError, ValueError, KeyError) as exc:
            lt_w = [_cmp_text("LT_DIAG_SKIPPED", stage="post", err=getattr(exc, "code", type(exc).__name__))]
            lt_res, lt_cols = {**tp.public(L), "summary": [], "warnings_n": 1}, {}
    jblk, jig_w = _jig_post(c, S_, labels)       # v0.23.0 ④ = unsupported 블록(스냅샷에 rank.jig 있을 때만)
    with open(c.writer.guard(c.p("post", "ranking.csv")), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_cmp_ranking_csv(R, results, shapes, eids, lt_cols,
                                  smm.metric_key(S_["metric_effective"], S_["lin_form"]) if S_ else None,
                                  mq_cols=mq_res is not None, jig=_jig_csv_arg(c, jblk), ref_col="counts" in R))

    def shp(did):
        s = shapes.get(did) or {}
        return {"name": s.get("name"), "file_name": s.get("file_name"), "reference": bool(s.get("reference")),
                **_shape_ext(s, bias.get(did))}
    c.write_json(os.path.join("post", "designs.json"), {"designs": [{"id": r["id"], "status": r["status"],
                                                                    "code": r.get("code"), "score": r.get("score"),
                                                                    "shape": shp(r["id"])} for r in results]})
    warns = [w["code"] for w in R["warnings"]]
    inp = U.read_json(c.p("prep", "input.json"))
    if doc["reference_source"] == "case":
        warns.append(f"COMPARE_REF_CASE_MESH: {REF_CASE_MSG}")
    warns += [w for w in doc.get("warnings") or [] if str(w).split(":", 1)[0] in MESH_HEAD_CODES] + bias_w + lt_w \
        + _sm_post_warn(S_) + jig_w
    if mq_res is not None and mq_res["warning"] is not None:      # v0.21.0 SH-23: 문자열은 작업 경고, 구조화 dict 는 결과 warnings
        warns.append(mq_res["warning"]["message"])
    k = int(c.cfg["view3d"]["top_k"])
    top = [x["id"] for x in R["ranking"][:k]]
    v3 = []
    _scn_begin(c, t, results, [BASELINE] + top, source="bd_post", fresh=True, echo=echo)   # v0.25.1 씬 3D(기존 3D 가 분해를 넘김)
    for did in [BASELINE] + top:
        res = next(r for r in results if r["id"] == did)
        try:
            v3.append(_view3d(c, t, bmeta, did, inp, res))
        except EslError as exc:
            warns.append(f"VIEW3D_FAILED: {did} {exc.code}")
    v3_ref = v3_esl = None
    if L is not None:                            # LT-9 3D 비교 같은 ESL(result.view3d 목록 불변)
        v3_ref, v3_esl, vw = _lt_view3d_ref(c, t, results, top)
        warns += vw
    if _jg_kind(c) == "grid":                    # v0.24.8 JG §2.3·§5: 격자 지그 사이드카(보기·jd·js 3D) — grid 만(옛 ④ 바이트 불변)
        _jig_extras(c, t, None, results, None, S_, shown=[BASELINE] + top, v3_jig=None, source="bd_post", echo=echo)
    _scn_finish(c)                               # v0.25.1 씬 3D 묶음 마무리(새 파일만)
    c.progress(60)
    props = bmeta["props"]
    best_files: dict[str, list[str]] = {}
    for r in results:
        if r.get("status") == "OK":
            best_files[r["id"]] = _cmp_export(c, r["id"], props)
    c.progress(85)
    inline = len(R["ranking"]) * len(R["esl_order"]) <= int(c.cfg["rank"]["per_esl_inline_max"])
    esl = [{"entry_id": e, "label": labels.get(e, e[:8])} for e in R["esl_order"]]
    c.write_json(os.path.join("post", "per_esl.json"),
                 {"esl": esl, "ratio_tol": R["ratio_tol"], "designs": {x["id"]: x["per_esl"] for x in R["ranking"]},
                  "names": {x["id"]: x["shape"]["name"] for x in R["ranking"]}})
    order_, best_ref = rk.best_order(R["ranking"])         # 통합 INT-10: 최적(산출물 대상) = 참고(jig_ref) 아닌 최상위 — 순위는 그대로
    best_id = order_[0] if order_ else None
    if best_ref:
        warns.append("BEST_IS_REF: " + _msg_fmt("BEST_IS_REF", did=best_id))
    out = {"scenario": "compare", "reference_source": doc["reference_source"], "C_ref": R["C_ref"],
           "baseline": R["baseline"], "n_ok": R["n_ok"], "n_skipped": R["n_skipped"], "n_failed": R["n_failed"],
           "ranking": [{kk: v for kk, v in x.items() if kk != "C" and (kk != "per_esl" or inline)} for x in R["ranking"]],
           "per_esl_inline": inline, "ratio_tol": R["ratio_tol"], "esl": esl, "sensitivity": None,
           "sensitivity_reason": "COMPARE_NO_PARAMS", "boundary_warnings_n": 0, "view3d": v3,
           "best": None if best_id is None else {"id": best_id, "files": best_files.get(best_id, [])},
           "best_all": [{"id": i, "files": f} for i, f in sorted(best_files.items())], "noise_floor": nf,
           "matrix_sha256": None, "profile": doc.get("profile"), "warnings": warns, **_jg_out_counts(R)}
    if mq_res is not None:                       # v0.21.0 SH-23: 결과 warnings 에 구조화 MESH_QUALITY_RANK, summary.best_clean_mq
        if mq_res["warning"] is not None:
            out["warnings"] = [mq_res["warning"] if w is mq_res["warning"]["message"] else w for w in warns]
        out["summary"] = {"best_clean_mq": mq_res["best_clean_mq"]}
    ms = load_method_sources()
    ctx = {"study": {"id": c.D.get("id"), "title": c.D.get("title"), "scenario": "compare",
                     "created_at": c.D.get("created_at"), "entry_ids": eids},
           "inputs": {"inch": c.D.get("inch"), "props": props, "mesh_size_mm": bmeta.get("h"),
                      "entries": [{"entry_id": e["id"], "label": e.get("label"), "case": e.get("case")}
                                  for e in c.D["entries"]]},
           "versions": {"paicad": None, "gmsh": bmeta.get("gmsh_version")}, "shapes": doc["shapes"],
           "profile": doc.get("profile"), "reference_source": doc["reference_source"],
           "result": {**R, "sensitivity": None}, "sources": ms, "ranking_rows": c.cfg["limits"]["ranking_report_rows"],
           "defeature_lists": _defeat_lists(c, doc["shapes"]),
           "esl": esl, "limits_extra": list(LIMIT_MSG) + _mesh_limits(doc["shapes"]), "warnings": warns,
           "refine_bias": bias, "mesh_mode": doc.get("mesh_mode"),
           "best": None if best_id is None else {"id": best_id, "files": best_files.get(best_id, [])}}
    if mq_res is not None:                       # v0.21.0 SH-24 보고서 한계 절 1줄 자료
        ctx["mesh_quality"] = {"scope": "shapes", "rows": mq_res["rows"], "best_clean": mq_res["best_clean_mq"]}
    if S_ is not None:                           # v0.20.0 SM-7 보고서 강성 지표 절, §6 최상위 metric·lin_form
        ctx["stiffness"] = dict(S_)
        out.update(metric=R.get("metric"), lin_form=R.get("lin_form"), C_ref_solve=R.get("C_ref_solve"),
                   metric_effective=S_["metric_effective"], cross_mesh=S_["cross_mesh"],
                   **({"n_fallback": R["n_fallback"]} if "n_fallback" in R else {}))
    if jblk is not None:                         # v0.23.0 ④ jig = unsupported 블록
        out["jig"] = jblk
        ctx["jig"] = jblk
    evs = _ev_summary(c, t)                      # v0.24.0 평가 영역 요약(새 스냅샷만)
    if evs is not None:
        out["eval_region"] = evs
    if L is not None:
        out.update(load_transfer=lt_res, view3d_ref=v3_ref or {}, view3d_esl=v3_esl or {})
        ctx["load_transfer"] = {"result": lt_res, "diag": lt_diag}
        ctx["limits_extra"] = ctx["limits_extra"] + [LT_LIMIT_MSG]
        if lt_diag is not None:
            c.write_json(os.path.join("post", LT_DIAG_JSON), U.jsonable(lt_diag))
    ov = _other_view(c, R, S_["metric_effective"] if S_ else "solve")    # v0.25.2 §4.2(주 순위 빈 때만 — 그 밖 보고서 불변)
    if ov is not None:
        ctx["other_view"] = ov
    from esl.doe import report_doe
    report_doe.write(c.writer.guard(c.p("report.html")), ctx)
    out["cleanup_bytes"] = 0
    if bias:
        out["refine_bias"] = bias
    if _jg_kind(c) == "grid":                    # v0.24.8: JIG_GRID_* 결과 경고 = {code, message(+ 필드)}
        out["warnings"] = _jg_warn_rows(c, out["warnings"])
    c.write_json(os.path.join("post", "result.json"), out)
    echo(f"[bd_post] ④ 성공 {R['n_ok']} · 최적 {best_id or '-'}"
         + (f" ({_cmp_name(c, best_id)}) score {by[best_id]['score']:.4f}" if best_id else ""))
    c.progress(100)
    ret = {"files": ["post/result.json", "post/ranking.csv", "post/designs.json", "post/per_esl.json", "report.html"]
           + ([f"post/{LT_DIAG_JSON}"] if L is not None and lt_diag is not None else []),
           "warnings": warns, "result": out}
    if bias_i:
        ret["info"] = bias_i
    return ret


MESH_LIMIT_MSG = {
    "refine": "세분화 형상은 요소 크기가 기준 메시와 달라 메시 의존 오차를 포함합니다 — 수렴 점검 δ 참고",
    "remesh": "재메시는 CAD 면 구조를 버린 근사입니다(단순화 후 CAD 대비 편차 표시) — 구멍 둘레 분할 미적용, 필렛이 접선으로 "
              "이어진 비드는 면 분류에 실패할 수 있음(REMESH_CLASSIFY_FAILED)",
    "mesh_input": "메시 입력은 그대로 사용합니다 — 크기·품질은 사용자 메시 책임",
    "defeature": "형상 단순화 형상은 작은 형상(구멍·낮은 딤플·버링·작은 필렛)을 억제한 메시라 강성에 억제 영향이 섞입니다 — "
                 "억제 목록·억제 영역 편차(작은 형상 억제 절) 참고"}


def _mesh_limits(rows: list[dict]) -> list[str]:
    """§9 한계 절 추가(쓰인 방식만 — 정상 STEP 만이면 없음)."""
    ms = {r.get("mesh_method") for r in rows if r.get("status") in ("READY", "OK") or r.get("mesh_method")}
    ms |= {"remesh"} if "fallback" in ms else set()
    ms.discard("mesh_input") if not any(r.get("source") == "mesh" for r in rows) else None
    return [MESH_LIMIT_MSG[k] for k in ("refine", "remesh", "mesh_input", "defeature") if k in ms]
