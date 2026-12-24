"""강성 스터디 단계 — 지그 순위의 기본: 지그 설정·tie 노드·표면·모드·기준 준비, 안 응답 1건, 옛 스냅샷(지그 고정) 경로.
층: 아래(쓰는 것) = stage_common·stage_stiffness·stage_region.
위(쓰는 곳) = stage_sources·stage_pos_u·stage_jig_methods·stage_jig_grid·stage_rank·stage_design·stage_scene 등 13개. 계산은 esl.doe.jig·esl.mech.jig.
계약: esl_jig_rank.md, esl_jig_case.md.
"""
from __future__ import annotations

import json
import os
import time

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import load_transfer as ltm
from esl.doe import mesh_gmsh as mg
from esl.doe import paicad_io as pio
from esl.doe import scenario as sc
from esl.doe.stage_common import Ctx, _cmp_text, _lt_plan
from esl.doe.stage_region import _ev_mask
from esl.doe.stage_stiffness import SM_REF_NPZ, _sm, _sm_omega
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.23.0 지그 순위 (esl_jig_rank.md — 공용 순수 모듈 esl.doe.jig, 계획 열 sm_jig·jig_fix·jig_ctx)
JIG_NPZ = "jig.npz"
JIG_JSON = "jig.json"
JIG_CSV_COLS = ["C_jig", "umax_jig", "jig_fit_mac", "jig_umax_err"]      # 새 스냅샷만(끝 열)


def _jig(c: Ctx) -> dict | None:
    """지그 설정: 스냅샷 rank.jig 가 있고 enabled 이고 계획 sm_jig = base 일 때만(아니면 None). 시나리오 이름 분기 없음."""
    S_ = _sm(c)
    if S_ is None or S_.get("jig") is None or not S_["jig"].get("enabled"):
        return None
    return S_["jig"] if _lt_plan(c)["sm_jig"] == "base" else None


def _jig_snap(c: Ctx) -> dict | None:
    """스냅샷에 지그 설정이 있는가(계획 무관 — ④ post 의 unsupported 블록·CSV 끝 열 판정)."""
    S_ = _sm(c)
    if S_ is None or S_.get("jig") is None or not S_["jig"].get("enabled"):
        return None
    return S_["jig"]


def _jig_doc(c: Ctx) -> dict | None:
    p = c.p("prep", JIG_JSON)
    return U.read_json(p) if os.path.isfile(p) else None


def _jig_hmax(mesh: dict) -> float:
    """대상 최대 요소 변 길이(deck 표면 읽기 상자 여유)."""
    X = np.asarray(mesh["x0"], dtype=np.float64)
    C = np.asarray(mesh["conn"], dtype=np.int64)
    quad = np.asarray(mesh["elem_type"]) != 3
    h = 0.0
    for a, b, only_quad in ((0, 1, False), (1, 2, False), (2, 3, True), (3, 0, True)):
        ok = (C[:, a] >= 0) & (C[:, b] >= 0) & (quad if only_quad else True)
        if np.any(ok):
            h = max(h, float(np.linalg.norm(X[C[ok, a]] - X[C[ok, b]], axis=1).max()))
    tri = (~quad) & (C[:, 2] >= 0)
    if np.any(tri):
        h = max(h, float(np.linalg.norm(X[C[tri, 2]] - X[C[tri, 0]], axis=1).max()))
    return h


def _jig_nodes(c: Ctx, plan: dict, mesh: dict, J: dict, infos: list) -> dict:
    """계획 열 jig_fix → 지그 노드(select_jig_nodes 결과). 출처 없음·읽기 실패 = JIG_NO_TIE 로 취급."""
    from esl.doe import jig as jg
    src = plan["jig_fix"]
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    if src == "fixed":
        d = c.p("prep", "fixed")
        try:
            if not os.path.isfile(os.path.join(d, pio.SCAN_JSON)):
                raise EslError("FIXED_INFO_MISSING", "prep/fixed 없음")
            fx = pio.read_fixed(d, c.max_mb)
        except EslError:
            return {"idx": np.zeros(0, np.int64), "node_id": np.zeros(0, np.int64), "n_comp": 0, "code": "JIG_NO_TIE",
                    "detail": {"reason": "FIXED_INFO_MISSING", "n_missing": 0}, "source": src}
        bits = 0
        for k in J["fix_kinds"]:
            bits |= 1 << pio.FIXED_KINDS.index(k)
        out = jg.select_jig_nodes(mesh, np.asarray(fx["node_id"], dtype=np.int64),
                                  kind_mask=np.asarray(fx["kind_mask"], dtype=np.int64), kind_bits=bits)
    elif src == "xfer":
        p = c.p("prep", "select", "fixed_transfer.json")
        ids = np.asarray(U.read_json(p).get("node_id") or [], dtype=np.int64) if os.path.isfile(p) \
            else np.zeros(0, np.int64)
        out = jg.select_jig_nodes(mesh, ids)
        infos.append(_cmp_text("JIG_FIX_UNFILTERED"))
    else:
        raise EslError("JIG_NO_TIE", "지그 노드 출처 없음(jig_fix none)")
    return {**out, "source": src}


def _jig_deck_path(c: Ctx, ctx: str) -> str:
    """jig_ctx 의 deck 시작 파일(case = 원 Case starter, mesh = input/mesh 사본). `_sel_rad_files` 선례와 같은 검사(D-JIG-19):
    링크·허용 루트(case = case_dir | starter 폴더, mesh = input/mesh) 밖 = PATH_OUTSIDE_ROOT, 확장자·파일 아님 = RAD_PARSE_ERROR."""
    if ctx == "case":
        b = c.D.get("base") or {}
        rad = os.path.normpath(os.path.abspath(b["rad_path"]))
        root = os.path.normpath(os.path.abspath(b.get("case_dir") or os.path.dirname(rad)))
    else:
        inp = U.read_json(c.p("prep", "input.json"))
        root = os.path.normpath(os.path.abspath(c.p("input", "mesh")))
        rad = os.path.normpath(os.path.join(root, *str(inp["mesh"]["main"]).replace("\\", "/").split("/")))
    if os.path.islink(rad) or not U.is_within(U.real_path(rad), U.real_path(root)):
        raise EslError("PATH_OUTSIDE_ROOT", f"지그 표면 deck 이 링크이거나 허용 폴더 밖: {os.path.basename(rad)}")
    if os.path.splitext(rad)[1].lower() not in sc.MESH_EXT or not os.path.isfile(rad):
        raise EslError("RAD_PARSE_ERROR", f"지그 표면 deck 파일이 아님: {os.path.basename(rad)}")
    return rad


def _jig_surface(c: Ctx, plan: dict, mesh: dict, fit_mask, J: dict, warns: list):
    """계획 열 jig_ctx → (surf | None, 사유 | None, 요약 | None). 읽기 실패·상한 초과는 경고 후 패치로(deck 읽기만 — 쓰기 없음)."""
    from esl.doe import jig_surf as js
    ctx = plan["jig_ctx"]
    if ctx == "none":
        return None, "no_deck", None
    try:
        rad = _jig_deck_path(c, ctx)
        kw = c.parse_kw()
        ipm, depth = kw["include_path_map"], kw["max_include_depth"]
        pid = int(U.read_json(c.p("prep", "input.json"))["part_id"])
        X = np.asarray(mesh["x0"], dtype=np.float64)
        Xf = X[np.asarray(fit_mask, bool)]
        surf = js.other_surfaces(rad, pid, Xf.min(axis=0), Xf.max(axis=0), include_path_map=ipm, max_include_depth=depth,
                                 max_line_bytes=c.max_line(), max_tris=int(J["max_surf_tris"]),
                                 pad_mm=float(J["contact_gap_mm"]) + _jig_hmax(mesh))
    except EslError as exc:
        code = "JIG_SURF_TOO_LARGE" if exc.code == "JIG_SURF_TOO_LARGE" else "JIG_SURF_UNAVAILABLE"
        warns.append(_cmp_text(code, err=exc.code))
        return None, "surf_failed", None
    except (OSError, KeyError, ValueError) as exc:
        warns.append(_cmp_text("JIG_SURF_UNAVAILABLE", err=type(exc).__name__))
        return None, "surf_failed", None
    return surf, None, {"source": ctx, "n_tris": int(surf["tri"].shape[0]), "n_parts": surf["n_parts"],
                        "n_shell": surf["n_shell"], "n_solid_faces": surf["n_solid_faces"],
                        "thickness_known": surf.get("thickness_known"), "seconds": surf["seconds"]}


def _jig_basis_of(z: dict, nb: int) -> dict:
    return {"reg_ptr": z["reg_ptr"], "reg_node": z["reg_node"], "reg_w": z["reg_w"], "reg_dir": z["reg_dir"],
            "reg_sign": z["reg_sign"], "reg_kind": z["reg_kind"], "reg_part": z["reg_part"],
            "body_w": z["body_w"] if "body_w" in z else None, "col_kind": z["col_kind"],
            "mode_f": z["mode_f"] if "mode_f" in z else None, "nb": int(nb), "n_normal_free": 0}


def _jig_modes(c: Ctx, t, mesh: dict, h, wts: dict, jidx, J: dict, infos: list) -> dict:
    """베이스라인 모드 관성(D-JIG-15): 집중질량 → 지그 구속 최저 n 개(σ = 0 이면 지그 분해 재사용) → g_k, 그리고 3-2-1 정보 모드.
    실패 = infos 에 JIG_MODES_FAILED 후 모드 없이(g None). 반환 {g, lam, lam321, doc}."""
    from esl.doe import jig as jg
    n_req = int(J["n_modes"])
    rho = float(J["rho_t_mm3"])
    sg = float(J["modes_sigma"])
    N = int(np.asarray(mesh["node_id"]).size)
    doc = {"n_req": n_req, "n_conv": 0, "sigma": sg, "lam": [], "hz": [], "rho_t_used": rho, "hz_321": None,
           "hz_ratio": None, "ok": True}
    out = {"g": None, "lam": None, "lam321": None, "doc": doc}
    if n_req <= 0:
        return out
    m = jg.lumped_mass(wts, rho)
    M6 = jg.mass_diag6(m)
    K = h.model.K()
    tol, mi = float(J["modes_tol"]), int(J["modes_maxiter"])

    def fail(stage: str, ex: EslError | None, md: dict | None) -> None:
        det = getattr(ex, "detail", None) or {}
        err = (md or {}).get("err") or det.get("err") or (ex.code if ex is not None else "UNKNOWN")
        nc = int((md or {}).get("n_conv", det.get("n_conv", 0)))
        infos.append(_cmp_text("JIG_MODES_FAILED", stage=stage, err=err, n_conv=nc))
        if stage == "jig":
            doc["ok"], doc["err"] = False, str(err)

    try:
        if hasattr(h, "fixed_t"):                  # v0.24.4 BC 분해(jig_bc — tie 법선·3-2-1 면내): 변환 공간 모드(같은 정의·같은 질량)
            from esl.mech import jig_bc
            md = jig_bc.modes(h, wts, n_req, rho, sigma=sg, tol=tol, maxiter=mi)
            out["g"] = md["g"]
        else:
            fixed = np.asarray([6 * int(p) + int(d) for p, d in h.cons], dtype=np.int64)
            md = jg.jig_modes(K, M6, fixed, n_req, sg, opinv=jg.opinv_from(h, N) if sg == 0.0 else None, tol=tol,
                              maxiter=mi)
            out["g"] = jg.mode_loads(md["phi"], m)
        out["lam"] = np.asarray(md["lam"], dtype=np.float64)
        doc["n_conv"] = int(md["n_conv"])
        doc["lam"] = [float(v) for v in out["lam"]]
        doc["hz"] = [float(v) for v in md["hz"]]
        if not md.get("ok", True):
            fail("jig", None, md)
    except EslError as ex:
        if ex.code != "JIG_MODES_FAILED":
            raise
        fail("jig", ex, None)
    if bool(J["modes_ref321"]):
        try:
            spc = ev.spc_of(mesh, list(t.supports))
            f3 = np.asarray([6 * int(p) + int(ch) - 1 for p, d in spc for ch in str(d)], dtype=np.int64)
            m3 = jg.jig_modes(K, M6, np.unique(f3), n_req, sg, tol=tol, maxiter=mi)
            out["lam321"] = np.asarray(m3["lam"], dtype=np.float64)
            doc["hz_321"] = [float(v) for v in m3["hz"]]
            if doc["hz"]:
                doc["hz_ratio"] = float(doc["hz"][0] / doc["hz_321"][0]) if doc["hz_321"][0] > 0 else None
        except EslError as ex:
            if ex.code != "JIG_MODES_FAILED":
                raise
            fail("321", ex, None)
    return out


def _jig_sm(mesh: dict, solver_cfg: dict):
    """지그 쉘 모델(``jig.factor`` 와 같은 생성 인자 — 같은 메시면 같은 K)."""
    from esl.doe import jig as jg
    cfg = solver_cfg or {}
    return jg.ShellModel(mesh["x0"], mesh["conn"], mesh["elem_type"], mesh["thickness"], mesh["E"], mesh["nu"],
                         drill_factor=float(cfg.get("drill_factor", 1e-4)), backend=str(cfg.get("backend", "auto")),
                         **jg.solver_check_kwargs(cfg))


def _jig_tie_legacy(td: str) -> bool:
    """TIE_DOFS 열: 전역 3축(xyz)·3-2-1 면내 없음 = 옛 공유 분해 경로(``jig.factor`` — 옛 스냅샷 바이트 동일)."""
    from esl.mech import jig_bc
    row = jig_bc.TIE_DOFS[td]
    return row["dirs"] == "xyz" and row["aux321"] == "none"


def _jig_legacy(td: str, m: str) -> bool:
    """방식 행이 옛 산술 경로인가(METHODS 열 tie_value zero ∧ tie_stiff hard + 옛 tie 성분) — prep/jig.* 를 옛 코드 그대로 씀."""
    from esl.mech import jig_bc
    row = jig_bc.METHODS[m]
    return _jig_tie_legacy(td) and row["tie_value"] == "zero" and row["tie_stiff"] == "hard"


def _jig_stage(c: Ctx, t, mesh: dict, loads: list, region, J: dict, warns: list, infos: list, tm: dict, td: str) -> dict:
    """공유 단계(esl_jig_case.md §7 — 세 방식 공통): 지그 노드 → 참조 변위(sm_ref) → deck 표면·영역 → 공유 분해·모드·기저·기저 응답.
    분해는 TIE_DOFS 열로 고름: 옛 성분(xyz·면내 없음) = ``jig.factor``(옛 산술 그대로), 그 밖 = ``jig_bc.factorize``(공유 기저 방식의
    값 0 구속 집합 — tie 법선 + 3-2-1 면내). EslError = 호출자가 fallback(JIG_NO_TIE·JIG_SUPPORT_DEGENERATE 는 코드 그대로)."""
    from esl.doe import jig as jg
    from esl.mech import jig_bc
    plan = _lt_plan(c)
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    N = nid.size
    X = np.asarray(mesh["x0"], dtype=np.float64)
    om = _sm_omega(plan, region)
    omega = np.ones(N, bool) if om is None else np.asarray(ltm.active_nodes(mesh, om), bool)
    sel = _jig_nodes(c, plan, mesh, J, infos)
    if sel["code"] is not None:
        raise EslError(sel["code"], json.dumps(U.jsonable(sel["detail"]), ensure_ascii=False))
    jidx = np.asarray(sel["idx"], dtype=np.int64)
    spread = jg.support_spread(X, jidx)                       # D-JIG-19 진단: 지그 노드 분포(판정은 BD_POST)
    fit = omega.copy()
    fit[jidx] = False                                          # F = Ω \ J(맞춤 노드)
    z = U.load_npz(c.p("prep", SM_REF_NPZ))                    # 참조 변위: 베이스라인 once 해
    eids_ref = [str(e) for e in z["entry_ids"].tolist()]
    nb_ = np.asarray(z["node_id"], dtype=np.int64)
    ordn = np.argsort(nb_)
    pos = ordn[np.searchsorted(nb_, nid, sorter=ordn).clip(0, nb_.size - 1)]
    eids = [e for e, _F in loads]
    u3 = {e: np.asarray(z["u"][eids_ref.index(e)], dtype=np.float64)[pos][:, :3] for e in eids}
    tm["surf"] = time.monotonic()
    surf, why, surf_info = _jig_surface(c, plan, mesh, fit, J, warns)
    tm["surf"] = time.monotonic() - tm["surf"]
    wts = jg.node_weights(mesh)
    tm["regions"] = time.monotonic()
    rs = jg.select_regions(mesh, fit, jidx, surf, gap_mm=float(J["contact_gap_mm"]), knn=int(J["knn"]),
                           chunk_nodes=int(J["chunk_nodes"]), max_regions=int(J["max_regions"]),
                           min_regions=int(J["min_regions"]), min_nodes=int(J["min_region_nodes"]),
                           min_area_mm2=float(J["min_region_area_mm2"]), patch_count=int(J["patch_count"]), weights=wts,
                           surf_reason=why)
    tm["regions"] = time.monotonic() - tm["regions"]
    if rs["fill_reason"] is not None:
        warns.append(_cmp_text("JIG_REGION_FALLBACK", reason=rs["fill_reason"], n_contact=rs["n_contact"],
                               n_patch=rs["n_patch"]))
    tm["basis"] = time.monotonic()
    tie = aux = BC0 = None
    rf = None
    if _jig_tie_legacy(td):
        h = jg.factor(mesh, jidx, c.solver_cfg())
    else:
        tie = jig_bc.tie_rows(mesh, jidx, td, kink_deg=float(J["normal_kink_deg"]))
        aux = jig_bc.aux_rows(X, ev.spc_of(mesh, list(t.supports)), tie, td, dup_deg=float(J["aux321_dup_deg"]))
        BC0 = jig_bc.build_bc(jig_bc.METHODS[jig_bc.basis_method()], tie, aux, np.zeros((N, 3)))
        rf = jig_bc.rigid_free(X, jig_bc.components(mesh), BC0)
        if rf["rigid_free"] > 0:
            bad = [cc for cc in rf["per_comp"] if cc["free"] > 0]
            raise EslError("JIG_SUPPORT_DEGENERATE", json.dumps({"n_comp": len(rf["per_comp"]), "rigid_free": int(
                rf["rigid_free"]), "bad_comp_nodes": [int(cc["n_nodes"]) for cc in bad]}, ensure_ascii=False))
        h = jig_bc.factorize(_jig_sm(mesh, c.solver_cfg()), BC0)
    mo = _jig_modes(c, t, mesh, h, wts, jidx, J, infos)                    # 모드 관성(D-JIG-15) — 실패 = 모드 없이
    basis = jg.load_basis(mesh, rs["regions"], wts, omega, body_force=bool(J["body_force"]),
                          tangential=bool(J["basis_tangential"]), modes=mo["g"])
    BR = jg.basis_response(h, basis, fit) if BC0 is None else jig_bc.basis_response(h, basis, fit, BC0)
    tm["basis"] = time.monotonic() - tm["basis"]
    if basis["n_normal_free"]:
        infos.append(_cmp_text("JIG_NORMAL_FREE", n=int(basis["n_normal_free"])))
    if BR["null_cols"]:
        infos.append(_cmp_text("JIG_BASIS_NULL", n=len(BR["null_cols"])))
    return {"plan": plan, "nid": nid, "N": N, "X": X, "omega": omega, "sel": sel, "jidx": jidx, "spread": spread,
            "fit": fit, "eids": eids, "u3": u3, "surf_info": surf_info, "rs": rs, "wts": wts, "h": h, "mo": mo,
            "basis": basis, "BR": BR, "tie": tie, "aux": aux, "BC0": BC0, "rf": rf, "td": td}


def _jig_npz_common(sh: dict, J: dict) -> dict:
    """prep/<src>.npz 공통 배열(옛 prep/jig.npz 와 같은 이름·순서 — 지그 3D·진단이 같은 함수로 읽음)."""
    from esl.doe import jig as jg
    basis = sh["basis"]
    z = {"schema": np.asarray(jg.SCHEMA), "node_id": sh["nid"], "jig_idx": sh["jidx"], "omega": sh["omega"],
         "col_kind": np.asarray(basis["col_kind"], dtype=np.int8), "reg_ptr": basis["reg_ptr"], "reg_node": basis["reg_node"],
         "reg_w": basis["reg_w"], "reg_dir": basis["reg_dir"], "reg_sign": basis["reg_sign"], "reg_kind": basis["reg_kind"],
         "reg_part": basis["reg_part"]}
    return z


def _jig_npz_tail(z: dict, sh: dict) -> dict:
    from esl.doe import jig as jg
    basis, mo = sh["basis"], sh["mo"]
    if basis["body_w"] is not None:
        z["body_w"] = np.asarray(basis["body_w"], dtype=np.float64)
    dens = jg.load_density(basis, sh["wts"])                               # §5.5 면적당 밀도 키(v0.24.0 전달용 — 저장만)
    for k in ("node_area", "reg_area", "reg_q", "body_q", "mode_q"):
        if dens[k] is not None:
            z[k] = np.asarray(dens[k], dtype=np.float64)
    if basis["mode_f"] is not None:
        z["mode_f"] = np.asarray(basis["mode_f"], dtype=np.float64)
        z["mode_lam"] = np.asarray(mo["lam"], dtype=np.float64)
        z["mode_rho_t"] = np.asarray([mo["doc"]["rho_t_used"]], dtype=np.float64)
    if mo["lam321"] is not None:
        z["mode_lam_321"] = np.asarray(mo["lam321"], dtype=np.float64)
    return z


def _jig_doc_common(sh: dict, J: dict) -> dict:
    """prep/<src>.json 공통 머리(옛 jig.json 과 같은 이름·뜻)."""
    sel, spread, rs, surf_info = sh["sel"], sh["spread"], sh["rs"], sh["surf_info"]
    basis = sh["basis"]
    doc = {"fix": {"source": sel["source"], "kinds": list(J["fix_kinds"]) if sel["source"] == "fixed" else None,
                   "n_jig": int(sh["jidx"].size), "n_comp": int(sel["n_comp"]),
                   "n_missing": int((sel["detail"] or {}).get("n_missing", 0)),
                   "jig_std": spread["jig_std"], "part_std": spread["part_std"]},
           "tie_spread": spread["tie_spread"],
           "regions_from": rs["regions_from"], "n_contact": int(rs["n_contact"]), "n_patch": int(rs["n_patch"]),
           "surf": None if surf_info is None else {**surf_info, "n_contact_nodes": int(rs["n_contact_nodes"]),
                                                   "n_found": int(rs.get("n_found", rs["n_contact"]))},
           "regions": _jig_regions_doc(sh), "nb": int(basis["nb"]), "body_force": bool(J["body_force"]),
           "ridge": float(J["ridge"]), "tangential": bool(J["basis_tangential"]), "w_inplane": float(J["w_inplane"]),
           "reg_force": float(J["reg_force"]), "reg_modes": float(J["reg_modes"])}
    return doc


def _jig_regions_doc(sh: dict) -> list:
    from esl.doe import jig as jg
    regs = []
    for k, rg in enumerate(sh["rs"]["regions"]):
        regs.append({"id": k, "kind": "contact" if int(rg["kind"]) == jg.REGION_CONTACT else "patch",
                     "part": int(rg["part"]) if int(rg["kind"]) == jg.REGION_CONTACT else None,
                     "n_nodes": int(np.asarray(rg["nodes"]).size), "area_mm2": float(rg["area"]),
                     "center": [float(v) for v in rg["center"]], "normal": [float(v) for v in sh["basis"]["reg_dir"][k][0]],
                     "sign": int(sh["basis"]["reg_sign"][k])})
    return regs


def _jig_fit_legacy(c: Ctx, sh: dict, J: dict, warns: list, infos: list, tm: dict, t0: float, mesh: dict) -> tuple[dict, dict]:
    """옛 산술 경로(fixed·translation — v0.23.0 그대로): 지그 Kabsch 목표 → 맞춤(BVLS) → 하중 → 기준 재현 → prep/jig.{npz,json}.
    반환 {C_jig{eid}, umax_jig{eid}(, umax_jig_ev)}."""
    from esl.doe import jig as jg
    X, N, jidx, fit, omega = sh["X"], sh["N"], sh["jidx"], sh["fit"], sh["omega"]
    u3, eids, wts, basis, BR, h, mo = sh["u3"], sh["eids"], sh["wts"], sh["basis"], sh["BR"], sh["h"], sh["mo"]
    tg_ = {e: jg.target_disp(X, u3[e], jidx, fit) for e in eids}          # 유한 회전 Kabsch(D-JIG-16)
    area = np.asarray(wts["area"], dtype=np.float64)
    w_fit = area[fit] / max(float(area[fit].mean()), 1e-300)
    tm["fit"] = time.monotonic()
    n_fit = np.asarray(wts["normal"], dtype=np.float64)[fit]
    fits = {e: jg.fit_loads(BR["U"], tg_[e]["u_tgt"][fit], w_fit, n_fit, basis, ridge=float(J["ridge"]),
                            w_inplane=float(J["w_inplane"]), reg_force=float(J["reg_force"]),
                            reg_modes=float(J["reg_modes"])) for e in eids}
    fits_nm = {}
    if basis["mode_f"] is not None:                                        # 모드 제외 맞춤(진단 — 추가 solve 없음)
        fits_nm = {e: jg.fit_loads(BR["U"], tg_[e]["u_tgt"][fit], w_fit, n_fit, basis, ridge=float(J["ridge"]),
                                   w_inplane=float(J["w_inplane"]), reg_force=float(J["reg_force"]),
                                   reg_modes=float(J["reg_modes"]), drop_kinds=(jg.COL_MODE,)) for e in eids}
    F_i = {e: jg.forces(basis, fits[e]["a"], N) for e in eids}
    tm["fit"] = time.monotonic() - tm["fit"]
    tm["respond"] = time.monotonic()
    rows = {x["entry_id"]: x for x in jg.respond(h, [(e, F_i[e]) for e in eids], umax_mask=omega, keep_u=True,
                                                 ev_mask=_ev_mask(c, mesh))}
    tm["respond"] = time.monotonic() - tm["respond"]
    labels = {e["id"]: e.get("label") or e["id"][:8] for e in c.D["entries"]}
    ents, a_mat = [], []
    for e in eids:
        ur = np.asarray(rows[e]["u"], dtype=np.float64)
        unm = None if e not in fits_nm else np.einsum("k,kmi->mi", fits_nm[e]["a"], BR["U"])
        rep = jg.fit_report(ur[:, :3] if ur.shape[1] > 3 else ur, tg_[e]["u_tgt"], fit, wts, basis,
                            fits[e]["a"], jig_idx=jidx, active_tol=float(J["active_tol"]), u_fit_nomodes=unm)
        a_mat.append(fits[e]["a"])
        ents.append({"entry_id": e, "label": labels.get(e, e[:8]), **{k: rep[k] for k in (
            "mac", "umax_tgt", "umax_fit", "umax_err", "err_p95", "resid_rel", "F_sum_abs", "cancel_rel", "work_eff",
            "n_active")},
            "tie_rel": tg_[e]["tie_rel"], "rot_deg": float(tg_[e]["rot_deg"]), "react_rel": rows[e]["react_rel"],
            "with_modes": rep["with_modes"], "without_modes": rep["without_modes"], "modes": rep["modes"],
            "body": rep["body"],
            "forces": [{k: f[k] for k in ("region", "F_n", "F_t1", "F_t2", "F", "active")} for f in rep["forces"]],
            "C_ref": float(rows[e]["C_jig"]), "umax_ref": float(rows[e]["umax_jig"])})
    regs = _jig_regions_doc(sh)
    doc_npz = {**_jig_npz_common(sh, J), "entry_ids": np.asarray(eids), "a": np.stack(a_mat),
               "C_ref": np.asarray([rows[e]["C_jig"] for e in eids], dtype=np.float64),
               "umax_ref": np.asarray([rows[e]["umax_jig"] for e in eids], dtype=np.float64)}
    doc_npz = _jig_npz_tail(doc_npz, sh)
    c.writer.makedirs(c.p("prep"))
    mg.save_npz_det(c.writer.guard(c.p("prep", JIG_NPZ)), doc_npz)
    sel, spread, rs, surf_info = sh["sel"], sh["spread"], sh["rs"], sh["surf_info"]
    doc = {"schema": jg.SCHEMA, "status": "ok", "code": None,
           "fix": {"source": sel["source"], "kinds": list(J["fix_kinds"]) if sel["source"] == "fixed" else None,
                   "n_jig": int(jidx.size), "n_comp": int(sel["n_comp"]), "n_missing": int((sel["detail"] or {}).get("n_missing", 0)),
                   "jig_std": spread["jig_std"], "part_std": spread["part_std"]},
           "tie_spread": spread["tie_spread"],
           "regions_from": rs["regions_from"], "n_contact": int(rs["n_contact"]), "n_patch": int(rs["n_patch"]),
           "surf": None if surf_info is None else {**surf_info, "n_contact_nodes": int(rs["n_contact_nodes"]),
                                                   "n_found": int(rs.get("n_found", rs["n_contact"]))},
           "regions": regs, "nb": int(basis["nb"]), "body_force": bool(J["body_force"]), "ridge": float(J["ridge"]),
           "tangential": bool(J["basis_tangential"]), "w_inplane": float(J["w_inplane"]),
           "reg_force": float(J["reg_force"]), "reg_modes": float(J["reg_modes"]), "g_N": float(next(iter(fits.values()))["g_N"]) if fits else None,
           "modes": mo["doc"], "entries": ents, "info": infos, "warnings": list(warns),
           "seconds": {k: round(v, 3) for k, v in tm.items()}, "seconds_total": round(time.monotonic() - t0, 3)}
    if rs["fill_reason"] is not None:
        doc["fill_reason"] = rs["fill_reason"]
    return doc, {"C_jig": {e: float(rows[e]["C_jig"]) for e in eids}, "umax_jig": {e: float(rows[e]["umax_jig"]) for e in eids},
                 **({"umax_jig_ev": {e: float(rows[e]["umax_ev"]) for e in eids}}
                    if all("umax_ev" in rows[e] for e in eids) else {})}


def _jig_baseline(c: Ctx, t, mesh: dict, loads: list, region, r: dict, J: dict, warns: list) -> dict:
    """베이스라인(옛 스냅샷 — fixed·translation): 지그 노드 → 목표 변형 → 영역 → 기저 → 맞춤 → 기준 재현 → prep/jig.{npz,json}.
    반환 {C_jig{eid}, umax_jig{eid}}. EslError = 호출자가 fallback 으로 처리(JIG_NO_TIE·JIG_SUPPORT_DEGENERATE 는 코드 그대로, 그 밖
    JIG_SKIPPED). 계산 = 공유 단계(_jig_stage, 옛 분해 경로) + 옛 맞춤(_jig_fit_legacy) — v0.23.0 과 같은 산술·같은 순서."""
    infos: list = []
    tm: dict = {}
    t0 = time.monotonic()
    from esl.mech import jig_bc
    sh = _jig_stage(c, t, mesh, loads, region, J, warns, infos, tm, str(jig_bc.LEGACY_ABSENT["tie_dofs"]))
    doc, out = _jig_fit_legacy(c, sh, J, warns, infos, tm, t0, mesh)
    c.write_json(os.path.join("prep", JIG_JSON), doc)
    return out


def _jig_fallback(c: Ctx, code: str, detail: str | None, warns: list) -> None:
    """베이스라인 지그 실패 = prep/jig.json status fallback + code(베이스라인 실패로 만들지 않음). 낡은 jig.npz 는 지우지 않고 무시(status 우선)."""
    from esl.doe import jig as jg
    c.write_json(os.path.join("prep", JIG_JSON), {"schema": jg.SCHEMA, "status": "fallback", "code": code,
                                                  "detail": detail, "warnings": list(warns)})
    p = c.p("prep", JIG_NPZ)
    if os.path.isfile(p):
        os.remove(c.writer.guard(p))


def _jig_design(c: Ctx, did: str, mesh: dict, loads: list) -> dict | None:
    """안: prep/jig.npz → 하중 F_i = forces(basis, a_i) → design_response(안 mesh, 같은 지그 노드). None = 지그 없음(npz 없음·fallback)."""
    from esl.doe import jig as jg
    jd = _jig_doc(c)
    pz = c.p("prep", JIG_NPZ)
    if jd is None or jd.get("status") != "ok" or not os.path.isfile(pz):
        return None
    z = U.load_npz(pz)
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    nb_ = np.asarray(z["node_id"], dtype=np.int64)
    if np.array_equal(nb_, nid):
        jidx, omega = np.asarray(z["jig_idx"], dtype=np.int64), np.asarray(z["omega"], bool)
    else:                                                      # 같은 노드 ID 로 찾음
        o = np.argsort(nid)
        jidx = o[np.searchsorted(nid, nb_[z["jig_idx"]], sorter=o)]
        omega = np.zeros(nid.size, bool)
        omega[o[np.searchsorted(nid, nb_[np.asarray(z["omega"], bool)], sorter=o)]] = True
    eids = [str(e) for e in z["entry_ids"].tolist()]
    basis = _jig_basis_of(z, int(z["a"].shape[1]))
    ld = [(e, jg.forces(basis, np.asarray(z["a"][eids.index(e)], dtype=np.float64), nb_.size)) for e, _F in loads]
    r = jg.design_response(mesh, jidx, ld, c.solver_cfg(), umax_mask=omega, ev_mask=_ev_mask(c, mesh))
    return {x["entry_id"]: x for x in r["rows"]}


# ---------------------------------------------------------------- v0.24.4 P2c 지그 3방식(esl_jig_case.md §7 — 새 스냅샷만)
JIG_BC_PATTERN = ("bc_node", "bc_dir", "bc_kind", "sp_node", "sp_dir", "sp_k")     # 엔트리 공통(구속 패턴)
JIG_BC_VALUES = ("bc_val", "sp_g")                                                 # 엔트리마다(K × 행) — 기준 목표 고정
