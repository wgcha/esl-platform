"""강성 스터디 단계 — 지그 결과 정리: 안 평가에서 지그 응답 적용, BD_POST 의 지그 블록, 지그 CSV 열.
층: 아래(쓰는 것) = stage_common·stage_region·stage_jig·stage_sources·stage_jig_methods·stage_jig_grid.
위(쓰는 곳) = stage_pos_u_eval·stage_post·stage_compare_post·진입점 stages.
계약: esl_jig_rank.md, esl_jig_case.md §7, esl_fint.md §6.2.
"""
from __future__ import annotations

import json

import numpy as np

from esl.doe import matrix as mx
from esl.doe.stage_common import BASELINE, Ctx, _cmp_text, _lt_plan
from esl.doe.stage_jig import JIG_CSV_COLS, _jig, _jig_baseline, _jig_design, _jig_doc, _jig_fallback, _jig_snap
from esl.doe.stage_jig_grid import _jg_post
from esl.doe.stage_jig_methods import _jig_apply_multi, _jig_pe
from esl.doe.stage_region import _ev_cfg
from esl.doe.stage_sources import _jg_kind, _jig_plan, _jig_single_legacy, _jig_src_doc
from esl.errors import EslError


# ---------------------------------------------------------------- BD_POST
def _jig_csv_arg(c: Ctx, jblk: dict | None) -> dict | None:
    """ranking.csv 지그 끝 열 인자: 옛 = {"block"}(JIG_CSV_COLS), 새 스냅샷(세 방식) = + pes(C_jig 열이 아닌 방식의 pe — 계획 순서)."""
    if _jig_snap(c) is None:
        return None
    from esl.mech import jig_bc
    try:
        td, ms = _jig_plan(c)
    except EslError:
        return {"block": jblk}
    if _jig_single_legacy(td, ms) or _jg_kind(c) == "none":    # v0.24.8: 지그 종류 값(base·grid = 방식 끝 열, none = 블록만)
        return {"block": jblk}
    pes = [_jig_pe(jig_bc.METHODS[m]["src"]) for m in ms]
    return {"block": jblk, "pes": [pe for pe in pes if f"C_{pe}" not in JIG_CSV_COLS]}


def _jig_pe_csv(r: dict, b: dict | None, pe: str, ranked: bool) -> list:
    """v0.24.4 P2c 끝 열 C_<pe>·umax_<pe>(jd·js — 새 스냅샷·방식 계산 시만): 행 비 = max_i C_<pe>(안) / max_i C_<pe>(기준)
    (지그 C_jig 열·rank._jig_aux 와 같은 정의 — C_<pe> = E_0 + ΔC_mix 라 = 최악 엔트리 s), umax 도 같은 비. 값 없음 = 빈 칸."""
    def mx(x, k):
        per = (x or {}).get("per_esl") or []
        vs = [p.get(k) for p in per]
        return max(float(v) for v in vs) if per and all(v is not None for v in vs) else None
    out = []
    for k in (f"C_{pe}", f"umax_{pe}"):
        a, b0 = (mx(r, k), mx(b, k)) if ranked else (None, None)
        out.append("" if a is None or b0 is None or not b0 > 0 else a / b0)
    return out


# ---------------------------------------------------------------- v0.24.0 평가 영역 마스크 (esl_fint.md §6.2)
def _jig_apply(c: Ctx, t, did: str, mesh: dict, loads: list, region, r: dict) -> list:
    """bd_eval 훅: per_esl 행에 C_jig·umax_jig. 예외는 잡아 null + JIG_SKIPPED(베이스라인 — fallback) | JIG_DESIGN_FAILED(안).
    반환 = 경고 문자열."""
    td, ms = _jig_plan(c)
    if not _jig_single_legacy(td, ms):                          # v0.24.4 P2c 새 스냅샷(세 방식·tie 법선) — 옛 흐름은 아래 그대로
        return _jig_apply_multi(c, t, did, mesh, loads, region, r, td, ms)
    J = _jig(c)
    warns: list = []
    rows: dict | None = None
    try:
        if did == BASELINE:
            try:
                got = _jig_baseline(c, t, mesh, loads, region, r, J, warns)
                rows = {e: {"C_jig": got["C_jig"][e], "umax_jig": got["umax_jig"][e],
                            **({"umax_ev": got["umax_jig_ev"][e]} if "umax_jig_ev" in got else {})} for e in got["C_jig"]}
                c._jig_status = {"status": "ok", "code": None}
            except EslError as exc:
                if exc.code in ("JIG_NO_TIE", "JIG_SUPPORT_DEGENERATE"):
                    det = {}
                    try:
                        det = json.loads(exc.message)
                    except ValueError:
                        pass
                    warns.append(_cmp_text(exc.code, **{k: v for k, v in det.items() if isinstance(v, (int, float, str))}))
                    code, detail = exc.code, exc.message
                else:
                    warns.append(_cmp_text("JIG_SKIPPED", stage="baseline", err=exc.code))
                    code, detail = "JIG_SKIPPED", exc.code
                _jig_fallback(c, code, detail, warns)
                c._jig_status = {"status": "fallback", "code": code}
            except Exception as exc:                                # noqa: BLE001 — D-JIG-19: 지그 때문에 BASELINE_FAILED 금지
                det = f"{type(exc).__name__}: {exc}"[:500]
                warns.append(_cmp_text("JIG_SKIPPED", stage="baseline", err=det))
                _jig_fallback(c, "JIG_SKIPPED", det, warns)
                c._jig_status = {"status": "fallback", "code": "JIG_SKIPPED"}
        else:
            got = _jig_design(c, did, mesh, loads)
            rows = None if got is None else {e: {"C_jig": x["C_jig"], "umax_jig": x["umax_jig"],
                                                 **({"umax_ev": x["umax_ev"]} if "umax_ev" in x else {})} for e, x in got.items()}
    except Exception as exc:                                    # noqa: BLE001 — D-JIG-19: 지그 때문에 안 평가 실패 금지
        rows = None                                             # 그 안의 C_jig·umax_jig 만 null(계약: metric jig = 순위 밖 n_failed["jig"])
        err = exc.code if isinstance(exc, EslError) else f"{type(exc).__name__}: {exc}"[:500]
        warns.append(_cmp_text("JIG_DESIGN_FAILED" if did != BASELINE else "JIG_SKIPPED", did=did,
                               stage="design", err=err))
    for p in r["per_esl"]:
        add = (rows or {}).get(p["entry_id"]) or {}
        p["C_jig"] = None if add.get("C_jig") is None else float(add["C_jig"])
        p["umax_jig"] = None if add.get("umax_jig") is None else float(add["umax_jig"])
        if _ev_cfg(c) is not None:                              # v0.24.0 평가 영역(새 스냅샷만 — 옛 결과 키 없음)
            p["umax_jig_ev"] = None if add.get("umax_ev") is None else float(add["umax_ev"])
    return warns


def _jig_post(c: Ctx, S_: dict | None, labels: dict) -> tuple[dict | None, list]:
    """BD_POST 지그 블록(_jig_post_fixed) + v0.24.4 P2c 새 스냅샷(세 방식) = 블록 methods{src: 방식 요약}(옛 스냅샷 = 그대로).
    v0.24.8: 지그 종류 grid = 격자 지그 블록(_jg_post — transfer "grid")."""
    if _jig_snap(c) is not None and _jg_kind(c) == "grid":
        return _jg_post(c, S_, labels)
    blk, warns = _jig_post_fixed(c, S_, labels)
    if blk is None:
        return blk, warns
    from esl.mech import jig_bc
    try:
        td, ms = _jig_plan(c)
    except EslError:
        return blk, warns
    if _jig_single_legacy(td, ms):
        return blk, warns
    meth = {}
    for m in ms:
        src = jig_bc.METHODS[m]["src"]
        jd = _jig_src_doc(c, src) or {}
        ents = jd.get("entries") or []
        macs = [float(e["mac"]) for e in ents]
        errs = [float(e["umax_err"]) for e in ents]
        ws = sorted({w for e in ents for w in e.get("warnings") or []})
        meth[src] = {"method": m, "method_name": jig_bc.METHODS[m]["name"], "tie_dofs": td,
                     "status": jd.get("status") or "fallback", "code": jd.get("code") if jd else "JIG_SKIPPED",
                     "detail": jd.get("detail"), "fit_mac_min": min(macs) if macs else None,
                     "fit_umax_err_max": max(errs) if errs else None, "warnings": ws, "limits": list(jd.get("limits") or []),
                     "n_jig": int((jd.get("fix") or {}).get("n_jig") or 0), "bc": jd.get("bc"),
                     "spring": jd.get("spring")}
    return {**blk, "tie_dofs": td, "methods": meth}, warns


def _jig_post_fixed(c: Ctx, S_: dict | None, labels: dict) -> tuple[dict | None, list]:
    """BD_POST 지그 블록 DoeJigOut(§4) + 경고 문자열(JIG_FIT_POOR·JIG_TIE_RELATIVE·JIG_UNSUPPORTED). 스냅샷에 지그 없음 = (None, [])."""
    J = _jig_snap(c)
    if J is None:
        return None, []
    th = {"mac_min": float(J["mac_min"]), "umax_err_max": float(J["umax_err_max"]), "tie_rel_warn": float(J["tie_rel_warn"]),
          "cancel_warn": float(J["cancel_warn"]), "work_eff_min": float(J["work_eff_min"]),
          "tie_spread_min": float(J["tie_spread_min"])}
    empty = {"region_source": None, "n_jig": 0, "n_regions": 0, "n_contact": 0, "n_patch": 0, "fit_mac_min": None,
             "fit_umax_err_max": None, "fit_mac_min_nomodes": None, "fit_umax_err_max_nomodes": None,
             "cancel_rel_max": None, "fit_work_eff_min": None, "tie_rel_max": None, "tie_spread": None, "n_modes": 0, "hz_jig": [], "hz_321": None,
             "hz_ratio": None, "th": th, "entries": []}
    plan = _lt_plan(c)
    if plan["sm_jig"] != "base":
        return {"status": "unsupported", "code": "JIG_UNSUPPORTED", **empty}, \
            ([_cmp_text("JIG_UNSUPPORTED")] if S_ is not None and S_["metric"] == "jig" else [])
    jd = _jig_doc(c)
    if jd is None:
        return {"status": "fallback", "code": "JIG_SKIPPED", **empty}, []
    fx = jd.get("fix") or {}
    base = {"region_source": jd.get("regions_from"), "n_jig": int(fx.get("n_jig") or 0),
            "n_regions": len(jd.get("regions") or []), "n_contact": int(jd.get("n_contact") or 0),
            "n_patch": int(jd.get("n_patch") or 0)}
    if jd.get("status") != "ok":
        return {"status": "fallback", "code": jd.get("code"), **{**empty, **base}, "th": th}, []
    ents = jd.get("entries") or []
    def _nm(e, k):
        wo = e.get("without_modes")
        return None if not wo or wo.get(k) is None else float(wo[k])

    out_e = [{"entry_id": e["entry_id"], "label": labels.get(e["entry_id"], e.get("label") or e["entry_id"][:8]),
              "mac": float(e["mac"]), "umax_err": float(e["umax_err"]), "mac_nomodes": _nm(e, "mac"),
              "umax_err_nomodes": _nm(e, "umax_err"), "err_p95": float(e["err_p95"]),
              "n_active": int(e["n_active"]), "F_sum_abs": float(e["F_sum_abs"]), "cancel_rel": float(e["cancel_rel"]),
              "work_eff": float(e.get("work_eff") if e.get("work_eff") is not None else 1.0),
              "rot_deg": float(e.get("rot_deg") or 0.0)}
             for e in ents]
    md = jd.get("modes") or {}
    lam = [float(v) for v in md.get("lam") or []]
    rho_u = float(md.get("rho_t_used") or 0.0)
    rho_now = float(J["rho_t_mm3"])
    sc_ = (rho_u / rho_now) if rho_now > 0 and rho_u > 0 else 1.0           # λ ∝ 1/ρ_t → hz = √(λ·ρ_used/ρ_now)/2π

    def _hz(ls):
        return [float(np.sqrt(v * sc_) / (2.0 * np.pi)) for v in ls]

    hz_j = _hz(lam)
    hz_3 = None if md.get("hz_321") is None else _hz([(2.0 * np.pi * v) ** 2 for v in md["hz_321"]])
    ratio = (hz_j[0] / hz_3[0]) if hz_j and hz_3 and hz_3[0] > 0 else None
    nms = [e["mac_nomodes"] for e in out_e if e["mac_nomodes"] is not None]
    nes = [e["umax_err_nomodes"] for e in out_e if e["umax_err_nomodes"] is not None]
    cans = [e["cancel_rel"] for e in out_e]
    macs = [float(e["mac"]) for e in ents]
    errs = [float(e["umax_err"]) for e in ents]
    ties = [float(e["tie_rel"]) for e in ents if e.get("tie_rel") is not None]
    warns: list = []
    poor = [e for e in out_e if e["mac"] < th["mac_min"] or e["umax_err"] > th["umax_err_max"]]
    if poor:
        det = ", ".join(f"{e['label']} MAC {e['mac']:.3f}·umax 오차 {e['umax_err'] * 100:.1f} %" for e in poor)
        warns.append(_cmp_text("JIG_FIT_POOR", detail=det))
    wes = [e["work_eff"] for e in out_e]
    lc = [e for e in out_e if e["work_eff"] < th["work_eff_min"]]            # D-JIG-18: 일 효율 미달 = 상쇄(경고만)
    if lc:
        w0 = min(lc, key=lambda e: e["work_eff"])
        warns.append(_cmp_text("JIG_LOAD_CANCEL", label=w0["label"], work_eff=f"{w0['work_eff']:.3f}",
                               F_sum_abs=f"{w0['F_sum_abs']:.3g}", n=len(lc)))
    tmax = max(ties) if ties else None
    if tmax is not None and tmax > th["tie_rel_warn"]:
        warns.append(_cmp_text("JIG_TIE_RELATIVE", tie_rel=f"{tmax:.3g}", tie_rel_warn=f"{th['tie_rel_warn']:.3g}"))
    tsp = None if jd.get("tie_spread") is None else float(jd["tie_spread"])
    if tsp is not None and tsp < th["tie_spread_min"]:                       # D-JIG-19: 지그 노드 몰림(경고만, 순위 계속)
        warns.append(_cmp_text("JIG_SUPPORT_WEAK", tie_spread=f"{tsp:.3g}", tie_spread_min=f"{th['tie_spread_min']:.3g}"))
    return {"status": "poor" if poor else "ok", "code": None, **base, "fit_mac_min": min(macs) if macs else None,
            "fit_umax_err_max": max(errs) if errs else None, "fit_mac_min_nomodes": min(nms) if nms else None,
            "fit_umax_err_max_nomodes": max(nes) if nes else None, "cancel_rel_max": max(cans) if cans else None, "fit_work_eff_min": min(wes) if wes else None,
            "tie_rel_max": tmax, "tie_spread": tsp, "n_modes": len(hz_j), "hz_jig": hz_j, "hz_321": hz_3, "hz_ratio": ratio,
            "th": th, "entries": out_e}, warns


def _jig_csv(rank: dict, rid: str, x: dict | None, blk: dict | None) -> list:
    """끝 열 JIG_CSV_COLS: C_jig = 행 score_jig(비), umax_jig = 행 umax_jig(비), jig_fit_mac·jig_umax_err = 스터디 공통(지그 없음 = 빈 칸)."""
    src = rank["baseline"] if rid == BASELINE else x
    vals = [(src or {}).get("score_jig"), (src or {}).get("umax_jig"), (blk or {}).get("fit_mac_min"),
            (blk or {}).get("fit_umax_err_max")]
    return ["" if v is None else v for v in vals]
