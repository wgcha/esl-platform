"""강성 스터디 단계 — 지그 3방식(고정·강제 변위·스프링): 방식별 기준 준비와 안 평가(켜짐 판정·출처 표는 stage_sources).
층: 아래(쓰는 것) = stage_common·stage_region·stage_jig·stage_sources·stage_pos_u.
위(쓰는 곳) = stage_jig_grid·stage_scene·stage_jig_view·stage_jig_post·stage_pos_u_eval.
계약: esl_jig_case.md §7.
"""
from __future__ import annotations

import json
import os
import time

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import mesh_gmsh as mg
from esl.doe.stage_common import BASELINE, Ctx, _cmp_text
from esl.doe.stage_jig import (
    JIG_BC_PATTERN, JIG_BC_VALUES, JIG_JSON, _jig, _jig_basis_of, _jig_design, _jig_doc_common, _jig_fit_legacy,
    _jig_legacy, _jig_npz_common, _jig_npz_tail, _jig_sm, _jig_stage)
from esl.doe.stage_pos_u import _lf_jig_force
from esl.doe.stage_region import _ev_cfg, _ev_mask
from esl.doe.stage_sources import _jig_fallback_src, _jig_files, _jig_src_ready, _jig_src_row
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.24.4 P2c 지그 3방식(esl_jig_case.md §7 — 새 스냅샷만)
JIG_BASIS_NPZ = "jig_basis.npz"                    # prep/ 공유 기저(세 방식 공통 — 정보·Case jig_basis.npz 와 같은 이름)


def _jig_pe(src: str) -> str:
    """출처 행 need 열(C_<pe>)의 pe — jig·jd·js(per_esl 키 C_<pe>·umax_<pe>·umax_<pe>_ev·WF_<pe>·Wg_<pe>)."""
    return str(_jig_src_row(src)["need"]).split("_", 1)[1]


def _jig_pe_keys(td: str, m: str, ev_on: bool) -> list:
    """방식 m 이 per_esl 에 쓰는 키(순서 고정): 옛 경로 = C_jig·umax_jig(·umax_jig_ev), 새 경로 = C·umax·WF·Wg(·umax_ev)."""
    from esl.mech import jig_bc
    pe = _jig_pe(jig_bc.METHODS[m]["src"])
    ks = [f"C_{pe}", f"umax_{pe}"] + ([] if _jig_legacy(td, m) else [f"WF_{pe}", f"Wg_{pe}"])
    return ks + ([f"umax_{pe}_ev"] if ev_on else [])


def _jig_umax(u3, mask) -> float:
    uu = u3 if mask is None else u3[np.asarray(mask, bool)]
    return float(np.linalg.norm(uu, axis=1).max()) if uu.size else 0.0


def _jig_bc_of(z, k: int | None) -> dict:
    """npz → BC(패턴 + 엔트리 k 의 값·바닥, k None = 값 0 — 분해용)."""
    from esl.mech import jig_bc
    b = {n: z[n] for n in JIG_BC_PATTERN}
    for n in JIG_BC_VALUES:
        v = np.asarray(z[n], dtype=np.float64)
        b[n] = np.zeros(v.shape[1]) if k is None else v[k]
    return jig_bc.load_bc(b)


def _jig_method_base(c: Ctx, sh: dict, m: str, J: dict, mesh: dict, h0, sha0: str, warns: list, infos: list,
                     t0: float) -> dict:
    """한 방식(새 경로 — §3.4·§3.7): 목표(METHODS.frame)·BC(tie_value·tie_stiff — 스프링 k 는 기준 K₀ 1회)·분해(구속 패턴이 공유
    분해와 같으면 공유, 다르면 자체 1회)·엔트리별 맞춤(3-2-1 면내 반력 0 등식)·응답·혼합 컴플라이언스 → prep/<src>.{npz,json}.
    반환 rows{eid: per_esl 키 값}."""
    from esl.doe import jig as jg
    from esl.mech import jig_bc
    tm: dict = {}
    t1 = time.monotonic()
    row = jig_bc.METHODS[m]
    src = row["src"]
    pe = _jig_pe(src)
    td = sh["td"]
    X, jidx, fit, omega = sh["X"], sh["jidx"], sh["fit"], sh["omega"]
    eids, u3, wts, basis = sh["eids"], sh["u3"], sh["wts"], sh["basis"]
    frame_in = {"jig_kabsch": lambda u: u, "part": lambda u: jig_bc.kabsch_part(X, u)}     # 열 값(frame) → 목표 입력
    tgts = {e: jig_bc.target(row["frame"], X, frame_in[row["frame"]](u3[e]), jidx, fit) for e in eids}
    sm0 = h0.model
    k = None
    if row["tie_stiff"] != "hard":                              # 열 값(스프링 행): k = 기준 설계 K₀ 로 1회(§3.5·§3.7)
        k = jig_bc.spring_k(sm0, sh["tie"], mode=str(J["spring_k_mode"]), alpha=float(J["spring_alpha"]),
                            value=J["spring_k_value"])
    BCs = {e: jig_bc.build_bc(row, sh["tie"], sh["aux"], tgts[e]["u_tgt"], k=k) for e in eids}
    sha = jig_bc.pattern_sha(BCs[eids[0]])
    shared = sha == sha0
    if shared:
        h, BR = h0, sh["BR"]
    else:
        tm["factor"] = time.monotonic()
        h = jig_bc.factorize(sm0, BCs[eids[0]])
        BR = jig_bc.basis_response(h, basis, fit, BCs[eids[0]])
        tm["factor"] = time.monotonic() - tm["factor"]
    em = _ev_mask(c, mesh)
    labels = {e["id"]: e.get("label") or e["id"][:8] for e in c.D["entries"]}
    rows, ents, a_mat, en, gN = {}, [], [], [], None
    tm["fit"] = time.monotonic()
    for e in eids:
        r = jig_bc.run_method(h, basis, BR["U"], tgts[e]["u_tgt"], BCs[e], fit, wts, jig_idx=jidx, ridge=float(J["ridge"]),
                              w_inplane=float(J["w_inplane"]), reg_force=float(J["reg_force"]),
                              reg_modes=float(J["reg_modes"]), active_tol=float(J["active_tol"]),
                              rc_basis=BR.get("rc_aux"))
        gN = r["fit"].get("g_N") if gN is None else gN
        u = np.asarray(r["u"], dtype=np.float64)[:, :3]
        E = r["energy"]
        C = jig_bc.per_esl_C(E["C_mix"], E["C_mix"], E["E"])          # 기준 = E_0(§3.8)
        rows[e] = {f"C_{pe}": C, f"umax_{pe}": _jig_umax(u, omega), f"WF_{pe}": float(E["W_F"]),
                   f"Wg_{pe}": float(E["W_g"])}
        if em is not None:
            rows[e][f"umax_{pe}_ev"] = _jig_umax(u, em if em.any() else None)
        rep = r["report"]
        fl = jig_bc.flags(m, rep, aux_rel=float(r["aux_reaction_rel"]), th=J)
        a_mat.append(np.asarray(r["a"], dtype=np.float64))
        en.append(E)
        ents.append({"entry_id": e, "label": labels.get(e, e[:8]), **{kk: rep[kk] for kk in (
            "mac", "umax_tgt", "umax_fit", "umax_err", "err_p95", "resid_rel", "F_sum_abs", "cancel_rel", "work_eff",
            "n_active")},
            "tie_rel": rep["tie_rel"] if row["tie_rel_warn"] else None, "rot_deg": float(tgts[e]["rot_deg"]),
            "with_modes": rep["with_modes"], "without_modes": rep["without_modes"], "modes": rep["modes"],
            "body": rep["body"],
            "forces": [{kk: f[kk] for kk in ("region", "F_n", "F_t1", "F_t2", "F", "active")} for f in rep["forces"]],
            "C_ref": C, "umax_ref": rows[e][f"umax_{pe}"],
            "energy": {**{kk: float(E[kk]) for kk in ("C_mix", "E", "W_F", "W_g", "R_sum")},
                       "aux_reaction_rel": float(r["aux_reaction_rel"])},
            "aux_eq": r["aux_eq"], "warnings": fl["warnings"], "info": fl["info"]})
    tm["fit"] = time.monotonic() - tm["fit"]
    h = BR = None                                              # 자체 분해(스프링)는 여기서 놓음 — 메모리 피크 = 분해 1개
    pat = jig_bc.save_bc(BCs[eids[0]])
    z = {**_jig_npz_common(sh, J), "entry_ids": np.asarray(eids), "a": np.stack(a_mat),
         "C_ref": np.asarray([rows[e][f"C_{pe}"] for e in eids], dtype=np.float64),
         "umax_ref": np.asarray([rows[e][f"umax_{pe}"] for e in eids], dtype=np.float64)}
    z = _jig_npz_tail(z, sh)
    z.update({n: pat[n] for n in JIG_BC_PATTERN})
    z.update({n: np.stack([jig_bc.save_bc(BCs[e])[n] for e in eids]) for n in JIG_BC_VALUES})
    z.update({"Cmix_ref": np.asarray([x["C_mix"] for x in en], dtype=np.float64),
              "E_ref": np.asarray([x["E"] for x in en], dtype=np.float64),
              "WF_ref": np.asarray([x["W_F"] for x in en], dtype=np.float64),
              "Wg_ref": np.asarray([x["W_g"] for x in en], dtype=np.float64),
              "method": np.asarray(m), "tie_dofs": np.asarray(td), "pattern_sha": np.asarray(sha)})
    jn, zn = _jig_files(src)
    c.writer.makedirs(c.p("prep"))
    mg.save_npz_det(c.writer.guard(c.p("prep", zn)), z)
    kk_ = np.asarray(pat["sp_k"], dtype=np.float64)
    lim = list(row["limits"]) + sorted({x for e_ in ents for x in e_["info"]})          # 정보 코드(JIG_AUX_REACTION) = 한계 caution
    doc = {"schema": jg.SCHEMA, "status": "ok", "code": None, "method": m, "method_name": row["name"], "tie_dofs": td,
           **_jig_doc_common(sh, J), "g_N": None if gN is None else float(gN), "modes": sh["mo"]["doc"],
           "bc": {"tie_dofs": td, "tie_text": jig_bc.TIE_DOFS[td]["text"], "n_jig": int(jidx.size),
                  "n_tie_rows": int(np.asarray(pat["bc_kind"] == jig_bc.KIND_TIE).sum() + kk_.size),
                  "n_aux": int(np.asarray(pat["bc_kind"] == jig_bc.KIND_AUX).sum()), "pattern_sha": sha,
                  "shared_factor": bool(shared)},
           "normals": None if sh["tie"] is None else sh["tie"].get("normals"),
           "aux321": None if sh["aux"] is None else {"nodes": [int(sh["nid"][i]) for i in sh["aux"]["nodes"]],
                                                     "n_dup": int(sh["aux"]["n_dup"]), "plane": sh["aux"]["plane"]},
           "rigid_free": None if sh["rf"] is None else int(sh["rf"]["rigid_free"]),
           "spring": None if k is None else {"k_mode": J["spring_k_mode"], "alpha": float(J["spring_alpha"]),
                                             "k_value": J["spring_k_value"], "alpha_scan": [],
                                             "k_stats": {"min": float(kk_.min()), "median": float(np.median(kk_)),
                                                         "max": float(kk_.max())}},
           "limits": lim, "entries": ents, "info": list(infos), "warnings": list(warns),
           "seconds": {kk: round(v, 3) for kk, v in tm.items()}, "seconds_total": round(time.monotonic() - t1, 3),
           "seconds_all": round(time.monotonic() - t0, 3)}
    if sh["rs"]["fill_reason"] is not None:
        doc["fill_reason"] = sh["rs"]["fill_reason"]
    c.write_json(os.path.join("prep", jn), U.jsonable(doc))
    return rows


def _jig_methods_base(c: Ctx, t, mesh: dict, loads: list, region, J: dict, warns: list, td: str, ms: tuple) -> dict:
    """새 스냅샷 베이스라인(§7): 공유 단계 1회(_jig_stage) → 방식마다(METHODS 열 — 이름 분기 없음) 옛 경로(_jig_fit_legacy) 또는
    새 경로(_jig_method_base). 반환 {src: rows | None}·실패 방식은 prep/<src>.json fallback(그 방식만). 공유 단계 예외는 호출자에게."""
    from esl.mech import jig_bc
    infos: list = []
    tm: dict = {}
    t0 = time.monotonic()
    sh = _jig_stage(c, t, mesh, loads, region, J, warns, infos, tm, td)
    if sh["BC0"] is None:                                       # 옛 tie 성분(xyz): 공유 분해 = jig.factor(FactorizedSolve)
        sh["tie"] = jig_bc.tie_rows(mesh, sh["jidx"], td, kink_deg=float(J["normal_kink_deg"]))
        sh["aux"] = jig_bc.aux_rows(sh["X"], ev.spc_of(mesh, list(t.supports)), sh["tie"], td,
                                    dup_deg=float(J["aux321_dup_deg"]))
        sh["BC0"] = jig_bc.build_bc(jig_bc.METHODS[jig_bc.basis_method()], sh["tie"], sh["aux"],
                                    np.zeros((sh["N"], 3)))
        h0 = jig_bc.SpcSolve(sh["h"], sh["BC0"])               # 같은 분해를 BC 인터페이스로(값 = 같은 구속 집합)
    else:
        h0 = sh["h"]
    sha0 = jig_bc.pattern_sha(sh["BC0"])
    out: dict = {}
    for m in sorted(ms, key=lambda m_: 0 if _jig_legacy(td, m_) else 1):     # 옛 경로 먼저(경고 목록 = 옛 jig.json 과 같은 시점)
        src = jig_bc.METHODS[m]["src"]
        try:
            if _jig_legacy(td, m):
                doc, got = _jig_fit_legacy(c, sh, J, warns, infos, tm, t0, mesh)
                c.write_json(os.path.join("prep", JIG_JSON), doc)
                out[src] = {e: {"C_jig": got["C_jig"][e], "umax_jig": got["umax_jig"][e],
                                **({"umax_jig_ev": got["umax_jig_ev"][e]} if "umax_jig_ev" in got else {})}
                            for e in got["C_jig"]}
            else:
                out[src] = _jig_method_base(c, sh, m, J, mesh, h0, sha0, warns, infos, t0)
        except Exception as exc:                                # noqa: BLE001 — 그 방식만(다른 방식·출처 무영향)
            err = exc.code if isinstance(exc, EslError) else f"{type(exc).__name__}: {exc}"[:500]
            w = _cmp_text("JIG_SKIPPED", stage=src, err=err)
            warns.append(w)
            _jig_fallback_src(c, src, m, td, "JIG_SKIPPED", err, warns)
            out[src] = None
    sh["h"] = h0 = None
    return out


def _jig_design_multi(c: Ctx, did: str, mesh: dict, loads: list, td: str, ms: tuple, warns: list) -> dict:
    """안(§3.7): 방식마다 기준 npz(a·BC 값·바닥·k 고정) → 구속 패턴 sha 묶음마다 안 K_d 분해 1회(fixed·prescribed 공유, spring 1) →
    엔트리 응답·C_<pe> = E_0 + (C_mix,d − C_mix,0). 옛 경로 방식(fixed·translation)은 _jig_design 그대로. 반환 {src: rows | None}."""
    from esl.doe import jig as jg
    from esl.mech import jig_bc
    out: dict = {}
    groups: dict = {}
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    em = _ev_mask(c, mesh)
    for m in ms:
        src = jig_bc.METHODS[m]["src"]
        if _jig_legacy(td, m):
            try:
                got = _jig_design(c, did, mesh, loads)
                out[src] = None if got is None else {e: {"C_jig": x["C_jig"], "umax_jig": x["umax_jig"],
                                                         **({"umax_jig_ev": x["umax_ev"]} if "umax_ev" in x else {})}
                                                     for e, x in got.items()}
            except Exception as exc:                            # noqa: BLE001 — 그 방식만
                out[src] = None
                warns.append(_cmp_text("JIG_DESIGN_FAILED", did=did,
                                       err=f"{src} " + (exc.code if isinstance(exc, EslError) else type(exc).__name__)))
            continue
        rd = _jig_src_ready(c, src)
        if rd is None:
            out[src] = None
            continue
        z = rd[1]
        groups.setdefault(str(np.asarray(z["pattern_sha"]).ravel()[0]), []).append((m, src, z))
    for mem in groups.values():
        try:
            z0 = mem[0][2]
            nb_ = np.asarray(z0["node_id"], dtype=np.int64)
            if np.array_equal(nb_, nid):
                pos = np.arange(nid.size)
            else:                                              # 같은 노드 ID 로 찾음(기준 인덱스 → 안 인덱스)
                o = np.argsort(nid)
                pos = o[np.searchsorted(nid, nb_, sorter=o).clip(0, nid.size - 1)]
                if not np.array_equal(nid[pos], nb_):
                    raise EslError("OUTPUT_INCONSISTENT", "안 노드 ID 가 지그 기준과 다름")

            def remap(b, pos=pos):
                return {**b, "bc_node": pos[np.asarray(b["bc_node"], dtype=np.int64)],
                        "sp_node": pos[np.asarray(b["sp_node"], dtype=np.int64)]}
            h = jig_bc.factorize(_jig_sm(mesh, c.solver_cfg()), remap(_jig_bc_of(z0, None)))
            for m, src, z in mem:
                pe = _jig_pe(src)
                eids = [str(e) for e in z["entry_ids"].tolist()]
                basis = _jig_basis_of(z, int(z["a"].shape[1]))
                omega = np.zeros(nid.size, bool)
                omega[pos[np.asarray(z["omega"], bool)]] = True
                rows = {}
                lfc = getattr(c, "_lf_ctx", None)                # v0.24.9 PU §2.2-3: spatial = 하중 벡터만 전달본(a·BC·k 그대로)
                for e, _F in loads:
                    k = eids.index(e)
                    Fb = jg.forces(basis, np.asarray(z["a"][k], dtype=np.float64), nb_.size)
                    if lfc is not None:
                        F = _lf_jig_force(c, lfc, nb_, Fb, f"{src}:{e}")
                    else:
                        F = np.zeros((nid.size, 3))
                        F[pos] = Fb
                    r = jig_bc.respond(h, F, remap(_jig_bc_of(z, k)))
                    u = np.asarray(r["u"], dtype=np.float64)[:, :3]
                    E = r["energy"]
                    if lfc is not None:                           # 기준 C_mix,0·E_0 = spatial d000(prep/load_follow.json)
                        if did == BASELINE:
                            lfc.setdefault("jig_ref", {}).setdefault(src, {})[e] = {"C_mix": float(E["C_mix"]),
                                                                                    "E": float(E["E"])}
                        ref = ((lfc.get("jig_ref") or {}).get(src) or {}).get(e)
                        if ref is None:
                            raise EslError("OUTPUT_INCONSISTENT", f"load_follow 지그 기준 없음 {src} {e}")
                        cz, ez = float(ref["C_mix"]), float(ref["E"])
                    else:
                        cz, ez = float(z["Cmix_ref"][k]), float(z["E_ref"][k])
                    rows[e] = {f"C_{pe}": jig_bc.per_esl_C(E["C_mix"], cz, ez),
                               f"umax_{pe}": _jig_umax(u, omega), f"WF_{pe}": float(E["W_F"]), f"Wg_{pe}": float(E["W_g"])}
                    if em is not None:
                        rows[e][f"umax_{pe}_ev"] = _jig_umax(u, em if em.any() else None)
                out[src] = rows
            h = None
        except Exception as exc:                                # noqa: BLE001 — 그 묶음 방식만(다른 묶음·출처 무영향)
            for m, src, _z in mem:
                out[src] = None
                warns.append(_cmp_text("JIG_DESIGN_FAILED", did=did, err=f"{src} " + (
                    exc.code if isinstance(exc, EslError) else f"{type(exc).__name__}: {exc}"[:300])))
    return out


def _jig_apply_multi(c: Ctx, t, did: str, mesh: dict, loads: list, region, r: dict, td: str, ms: tuple) -> list:
    """새 스냅샷 bd_eval 훅(§7): 방식마다 per_esl 키(_jig_pe_keys) — 실패 방식은 그 키만 null(순위 = 그 지표 n_failed). 베이스라인
    공유 단계 실패 = 모든 방식 fallback(같은 code — 옛 규칙: JIG_NO_TIE·JIG_SUPPORT_DEGENERATE 그대로, 그 밖 JIG_SKIPPED)."""
    from esl.mech import jig_bc
    J = _jig(c)
    warns: list = []
    res: dict = {}
    if did == BASELINE:
        code = detail = None
        try:
            res = _jig_methods_base(c, t, mesh, loads, region, J, warns, td, ms)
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
        except Exception as exc:                                # noqa: BLE001 — D-JIG-19: 지그 때문에 BASELINE_FAILED 금지
            detail = f"{type(exc).__name__}: {exc}"[:500]
            warns.append(_cmp_text("JIG_SKIPPED", stage="baseline", err=detail))
            code = "JIG_SKIPPED"
        if code is not None:
            for m in ms:
                _jig_fallback_src(c, jig_bc.METHODS[m]["src"], m, td, code, detail, warns)
            res = {jig_bc.METHODS[m]["src"]: None for m in ms}
        st = {jig_bc.METHODS[m]["src"]: ({"status": "ok", "code": None} if res.get(jig_bc.METHODS[m]["src"]) is not None
                                         else {"status": "fallback", "code": code or "JIG_SKIPPED"}) for m in ms}
        bm = jig_bc.METHODS[jig_bc.basis_method()]["src"]
        head = st.get(bm) or next(iter(st.values()))
        c._jig_status = {**head, "methods": st}
    else:
        res = _jig_design_multi(c, did, mesh, loads, td, ms, warns)
    ev_on = _ev_cfg(c) is not None
    for p in r["per_esl"]:
        for m in ms:
            vals = (res.get(jig_bc.METHODS[m]["src"]) or {}).get(p["entry_id"]) or {}
            for k in _jig_pe_keys(td, m, ev_on):
                p[k] = None if vals.get(k) is None else float(vals[k])
    return warns
