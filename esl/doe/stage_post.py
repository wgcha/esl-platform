"""강성 스터디 단계 — 후처리 산출물(BD_POST): 순위 CSV, 안 3D, 최적안 묶음, 하중 따라가기 결과 정리, 중간 파일 정리.
층: 아래(쓰는 것) = stage_common·stage_jig·stage_select·stage_design·stage_scene·stage_jig_post.
위(쓰는 곳) = stage_compare_post·진입점 stages.
계약: esl_bead_doe.md §4·§9.
"""
from __future__ import annotations

import csv
import io
import os
import shutil

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import matrix as mx
from esl.doe import mesh_gmsh as mg
from esl.doe import paicad_io as pio
from esl.doe import scenario as sc
from esl.doe.stage_common import BASELINE, Ctx, LF_JSON, LT_CSV_COLS, _lf, design_dir, params_table
from esl.doe.stage_design import _view3d_input
from esl.doe.stage_jig import JIG_CSV_COLS
from esl.doe.stage_jig_post import _jig_csv, _jig_pe_csv
from esl.doe.stage_scene import SCENE_KEY_OF, _scn_feed, _scn_full_p
from esl.doe.stage_select import _sel_best
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- BD_POST
PER_ESL_COLS = ["worst_ratio", "min_improvement", "all_improved", "n_improved", "n_worsened", "geo_mean_improvement",
                "pareto"]


SM_CSV_MID = ["score", "improvement", "worst", "metric", "score_solve", "imbalance_max", "rho_min", "rho_max", "umax_def",
              "epsmax"]


def _sm_csv(rank: dict, r: dict, x: dict | None, entry_ids: list[str], sm_key: str) -> list:
    """강성 지표 스냅샷 CSV 가운데 열(§6): SM_CSV_MID + C_<i>(metric 값) + C_solve_<i>(재풀이 C)."""
    pe = {p["entry_id"]: p for p in r.get("per_esl") or []}
    met = rank.get("metric") or "lin"
    if r["id"] == BASELINE:
        b = rank["baseline"]
        mid = [1.0, 0.0, b.get("worst_entry_id"), met, b.get("score_solve"), b.get("imbalance_max"), b.get("rho_min"),
               b.get("rho_max"), b.get("umax_def"), b.get("epsmax")]
    elif x is not None:
        mid = [x["score"], x["improvement"], x["worst_entry_id"], met, x.get("score_solve"), x.get("imbalance_max"),
               x.get("rho_min"), x.get("rho_max"), x.get("umax_def"), x["epsmax"]]
    else:
        mid = [""] * len(SM_CSV_MID)
    mid = ["" if v is None else v for v in mid]
    cm = [("" if (pe.get(e) or {}).get(sm_key) is None else pe[e][sm_key]) for e in entry_ids]
    cs = [(pe.get(e) or {}).get("C", "") for e in entry_ids]
    return mid + cm + cs


def _ref_csv(rid: str, x: dict | None) -> list:
    """통합 INT-10 맨 끝 열 jig_ref(강제 부여 스냅샷 격자 지그 결과만 — 옛 CSV 바이트 불변): 순위 행 True/False, 기준·순위 밖 = 빈 칸."""
    return [""] if rid == BASELINE or x is None else [bool(x.get("jig_ref"))]


def _ranking_csv(rank: dict, results: list[dict], names: list[str], entry_ids: list[str],
                 lt_cols: dict | None = None, sm_key: str | None = None, jig: dict | None = None, ref_col: bool = False) -> str:
    """①②③ ranking.csv. v0.20.0 LT-13·20 lt_cols(새 스냅샷만) = 끝 열 lt_method·lt_far_frac·lt_dM_rel·score_alt.
    sm_key(강성 지표 스냅샷 — per_esl 의 metric 키) = 가운데 열 SM_CSV_MID·C_<i>(metric)·C_solve_<i>(§6).
    jig(v0.23.0 — {"block": DoeJigOut | None}, 스냅샷에 지그 있을 때만) = 맨 끝 열 JIG_CSV_COLS."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    mid_h = (SM_CSV_MID + [f"C_{e}" for e in entry_ids] + [f"C_solve_{e}" for e in entry_ids]) if sm_key else \
        (["score", "improvement", "worst", "umax", "epsmax"] + [f"C_{e}" for e in entry_ids])
    w.writerow(["id", "rank", "status"] + names + mid_h + PER_ESL_COLS + [f"ratio_{e}" for e in entry_ids]
               + (LT_CSV_COLS if lt_cols is not None else []) + (JIG_CSV_COLS if jig is not None else [])
               + [f"{k}_{pe}" for pe in (jig or {}).get("pes") or () for k in ("C", "umax")] + (["jig_ref"] if ref_col else []))
    rr = {x["id"]: x for x in rank["ranking"]}
    b0 = next((r for r in results if r["id"] == BASELINE), None)
    for r in sorted(results, key=lambda x: x["id"]):
        x = rr.get(r["id"])
        C = {p["entry_id"]: p["C"] for p in r.get("per_esl") or []}
        extra = [""] * (len(PER_ESL_COLS) + len(entry_ids))
        if r["id"] == BASELINE:
            row = [r["id"], "", r["status"]] + [r["values"].get(n, "") for n in names] + [1.0, 0.0,
                   rank["baseline"]["worst_entry_id"], rank["baseline"]["umax"], rank["baseline"]["epsmax"]]
            extra = [1.0, 0.0, False, 0, 0, 0.0, ""] + [1.0 if e in C else "" for e in entry_ids]
        elif x is not None:
            row = [r["id"], x["rank"], r["status"]] + [r["values"].get(n, "") for n in names] + [
                x["score"], x["improvement"], x["worst_entry_id"], x["umax"], x["epsmax"]]
            ratio = {p["entry_id"]: p["ratio"] for p in x.get("per_esl") or []}
            extra = [x.get(k, "") if x.get(k) is not None else "" for k in PER_ESL_COLS] + [ratio.get(e, "")
                                                                                       for e in entry_ids]
        else:
            row = [r["id"], "", r["status"]] + [r["values"].get(n, "") for n in names] + ["", "", "", "", ""]
        if sm_key:
            row = row[:3 + len(names)] + _sm_csv(rank, r, x, entry_ids, sm_key)
        else:
            row = row + [C.get(e, "") for e in entry_ids]
        w.writerow(row + extra + ((lt_cols.get(r["id"]) or [""] * len(LT_CSV_COLS)) if lt_cols is not None else [])
                   + (_jig_csv(rank, r["id"], x, jig["block"]) if jig is not None else [])
                   + [v for pe in (jig or {}).get("pes") or () for v in _jig_pe_csv(r, b0, pe, x is not None or
                                                                                      r["id"] == BASELINE)]
                   + (_ref_csv(r["id"], x) if ref_col else []))
    return buf.getvalue()


def _view3d(c: Ctx, t, bmeta, did: str, inp: dict, res: dict) -> str | None:
    """안(또는 베이스라인)의 최악 ESL 로 view3d 파일 → post/view3d/<did>/. v0.25.1: 입력부 = ``_view3d_input``(씬 묶음 전 노드 출처와
    같은 함수 — 메시·지지·하중 바이트 같음)."""
    from esl.view3d import build_view
    mesh, sup, loads = _view3d_input(c, t, bmeta, did, inp)
    worst_id = res.get("worst_entry_id")
    sel = [(e, f) for e, f in loads if e == worst_id] or loads[:1]
    P = _scn_full_p(c, t, did, mesh, sup, loads)        # v0.25.1: evaluate 와 같은 분해·풀이(같은 u) — 씬 묶음이 같은 분해를 이어 씀
    s0 = P["get"](str(sel[0][0]))
    od = c.writer.fresh_dir(c.p("post", "view3d", did), c.out)
    build_view(od, node_id=mesh["node_id"], x0=mesh["x0"], conn=mesh["conn"], elem_type=mesh["elem_type"], f=sel[0][1],
               u_rel=s0["u_view"], supports=[{"node_id": n, "dof": d} for n, d in sup],
               key=f"doe/{did}", esl_run_id=str(sel[0][0]))
    _scn_feed(c, SCENE_KEY_OF["_scn_full"], did, P)
    return did


def _copy_tree(src: str, dst: str, writer: U.Writer) -> list[str]:
    out = []
    for root, _dirs, files in os.walk(src, followlinks=False):
        for name in sorted(files):
            s = os.path.join(root, name)
            if os.path.islink(s):
                continue
            rel = os.path.relpath(s, src)
            d = os.path.join(dst, rel)
            writer.makedirs(os.path.dirname(d))
            shutil.copyfile(s, writer.guard(d))
            out.append(rel.replace(os.sep, "/"))
    return out


def _best(c: Ctx, did: str, values: dict, warns: list) -> list[str]:
    """BD-D-18 산출물 → best/<did>/ (파일 목록, best/<did> 기준 상대경로)."""
    dd = design_dir(c, did)
    bd = c.writer.fresh_dir(c.p("best", did), c.out)
    files = []
    U.write_json(c.writer.guard(os.path.join(bd, "values.json")), mx.values_doc(values))
    files.append("values.json")
    if c.scn == "select":
        return files + _sel_best(c, did, bd)
    if c.scn in ("same", "mesh"):
        src = os.path.join(dd, "paicad", "out_files")
        if os.path.isdir(src):
            files += ["include/" + r for r in _copy_tree(src, os.path.join(bd, "include"), c.writer)]
        brep = os.path.join(dd, "paicad", "update", pio.SAMPLE_BREP)
    else:
        dz = ev.load_design(dd)
        _, bmeta = sc.load_base(c.p("prep"))
        ne = dz["conn"].shape[0]
        pr = bmeta["props"]
        mesh = {"node_id": dz["node_id"], "x0": dz["x"], "conn": dz["conn"], "elem_type": dz["type"],
                "elem_pid": dz["pid"], "elem_id": np.arange(1, ne + 1, dtype=np.int64),
                "thickness": np.full(ne, float(pr["t"])), "E": np.full(ne, float(pr["E"])),
                "nu": np.full(ne, float(pr["nu"]))}
        from esl.doe import export_mesh
        files += export_mesh.write(bd, mesh, guard=c.writer.guard)
        brep = os.path.join(dd, "update", pio.SAMPLE_BREP)
    if os.path.isfile(brep):
        shutil.copyfile(brep, c.writer.guard(os.path.join(bd, pio.SAMPLE_BREP)))
        files.append(pio.SAMPLE_BREP)
        ok, _ = mg.available()
        if ok:
            try:
                mg.export_step_isolated(os.path.join(bd, pio.SAMPLE_BREP), os.path.join(bd, "sample.step"), c.cfg)
                files.append("sample.step")
            except EslError as exc:
                warns.append(f"STEP_EXPORT_SKIPPED: {did} {exc.message}")
        else:
            warns.append(f"STEP_EXPORT_SKIPPED: {did} (gmsh 없음 — BREP 만)")
        for junk in ("mesh.log", "mesh_error.json"):
            p = os.path.join(bd, junk)
            if os.path.exists(p):
                os.remove(c.writer.guard(p))
    return files


def _cleanup(c: Ctx, keep: set[str]) -> int:
    """BD-D-17: 상위 k·베이스라인 외 안의 paicad morph/files·out_files 삭제(워커가 만든 중간 파일). 지운 바이트."""
    root = c.p("run", "designs")
    freed = 0
    if not os.path.isdir(root):
        return 0
    for did in sorted(os.listdir(root)):
        if did in keep:
            continue
        for sub in (("paicad", "morph", "files"), ("paicad", "out_files")):
            p = os.path.join(root, did, *sub)
            if os.path.isdir(p) and not os.path.islink(p):
                c.writer.guard(p)
                for r, _d, fs in os.walk(p):
                    freed += sum(os.path.getsize(os.path.join(r, f)) for f in fs)
                shutil.rmtree(p)
    return freed


# ====================================================================== v0.24.9 PU — 위치 변수 U(esl_bead_pos_u.md)
def _lf_post(c: Ctx, m: dict) -> dict | None:
    """BD_POST result.json load_follow{mode, cell_mm, n_pos_vars, dF_max, dM_max, corr_rel_max, small_frac_max, d000_shift_rel}
    — 행렬 load_follow = spatial 일 때만(prep/load_follow.json 에서)."""
    if m.get("load_follow") != "spatial":
        return None
    p = c.p("prep", LF_JSON)
    d = U.read_json(p) if os.path.isfile(p) else {}
    tab = {r["name"]: r.get("type") for r in params_table(c)}
    tr = d.get("transfer") or {}
    return {"mode": "spatial", "cell_mm": float(_lf(c)["cell_mm"]),
            "n_pos_vars": sum(1 for x in m["spec"]["params"] if tab.get(x["name"]) == "U"),
            "dF_max": tr.get("dF_max"), "dM_max": tr.get("dM_max"), "corr_rel_max": tr.get("corr_rel_max"),
            "small_frac_max": tr.get("small_frac_max"), "d000_shift_rel": d.get("d000_shift_rel")}
