"""강성 스터디 단계 — 위치 변수 U 의 평가: 하중 따라가기 기준 안 풀이(준비는 stage_pos_u, BD_POST 정리는 stage_post).
층: 아래(쓰는 것) = stage_common·stage_load·stage_stiffness·stage_region·stage_jig·stage_sources·stage_pos_u 등 10개.
위(쓰는 곳) = 진입점 stages.
계약: esl_bead_pos_u.md.
"""
from __future__ import annotations

import os

from esl.doe import evaluate as ev
from esl.doe.stage_common import Ctx, LF_JSON, _lf, _lt
from esl.doe.stage_jig import _jig
from esl.doe.stage_jig_methods import _jig_design_multi, _jig_pe_keys
from esl.doe.stage_jig_post import _jig_apply
from esl.doe.stage_load import _lt_h
from esl.doe.stage_pos_u import LF_SCHEMA, _lf_sm, _lf_stats
from esl.doe.stage_region import _ev_cfg
from esl.doe.stage_solve import _ev, _lt_eval
from esl.doe.stage_sources import _jig_plan, _jig_single_legacy
from esl.doe.stage_stiffness import _sm, _sm_apply
from esl.library import _util as U


# ====================================================================== v0.24.9 PU — 위치 변수 U(esl_bead_pos_u.md)
def _lf_baseline(c: Ctx, t, bmeta: dict, did: str, mesh: dict, sup: list, loads_node: list, reg_e, rkw: dict,
                 dd: str) -> dict:
    """PU-16·17 d000(spatial 스터디): (1) node 경로 1회 — 진단·sm_ref·지그 맞춤(a·BC·k, prep/<src>) = 지금과 같은 내용, (2) 같은
    메시에 spatial 하중으로 평가(지표 null·umax_def, 지그 = 하중 벡터만 전달본 → C_mix,0·E_0 기록) → prep/load_follow.json."""
    h = _lt_h(c, bmeta, mesh)
    if _lt(c) is not None:
        rn = _lt_eval(c, t, did, mesh, sup, loads_node, reg_e, dd, h)
    elif _sm(c) is not None:
        rn = _ev(c, mesh, sup, loads_node, rkw.get("region"), six=True)
    else:
        rn = ev.evaluate(mesh, sup, loads_node, c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"], **rkw)
    wn: list = []
    lfc = c._lf_ctx
    if _sm(c) is not None:
        wn += _sm_apply(c, t, did, mesh, loads_node, reg_e, h, rn)
        if _jig(c) is not None:
            c._lf_ctx = None                                    # 맞춤은 node 하중(지금 그대로)
            wn += _jig_apply(c, t, did, mesh, loads_node, reg_e, rn)
            c._lf_ctx = lfc
    ls = lfc["loads"]
    if _sm(c) is not None or _lt(c) is not None:
        r = _ev(c, mesh, sup, ls, rkw.get("region"), six=True)
    else:
        r = ev.evaluate(mesh, sup, ls, c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"], **rkw)
    r["warnings"] = list(r["warnings"]) + wn
    if _sm(c) is not None:
        _lf_sm(c, mesh, reg_e, r)
        if _jig(c) is not None:
            td, ms = _jig_plan(c)
            if _jig_single_legacy(td, ms):                   # 옛 단일 경로(지그 고정 병진) = node 값 그대로(정보만)
                byn = {p["entry_id"]: p for p in rn["per_esl"]}
                for p in r["per_esl"]:
                    for k in ("C_jig", "umax_jig", "umax_jig_ev"):
                        if k in byn.get(p["entry_id"], {}):
                            p[k] = byn[p["entry_id"]][k]
            else:
                r["warnings"] = list(r["warnings"]) + _jig_apply_spatial0(c, did, mesh, ls, r, td, ms)
    cn = {p["entry_id"]: float(p["C"]) for p in rn["per_esl"] if p.get("C") is not None}
    shift = [abs(float(p["C"]) - cn[p["entry_id"]]) / abs(cn[p["entry_id"]]) for p in r["per_esl"]
             if p.get("C") is not None and cn.get(p["entry_id"])]
    lf = _lf(c)
    doc = {"schema": LF_SCHEMA, "mode": "spatial", "cell_mm": lf["cell_mm"],
           "node": {"per_esl": {e: {"C": v} for e, v in cn.items()}},
           "d000_shift_rel": round(max(shift), 12) if shift else None,
           "jig": lfc.get("jig_ref") or {}, "transfer": _lf_stats(lfc["stats"])}
    c.write_json(os.path.join("prep", LF_JSON), U.jsonable(doc))
    return r


def _jig_apply_spatial0(c: Ctx, did: str, mesh: dict, loads: list, r: dict, td: str, ms: tuple) -> list:
    """spatial d000 지그 평가: 방식마다 기준 npz(node 맞춤 a·BC·k) 그대로 + 하중 벡터 = 전달본 → C_<pe> = E_0(score 1)."""
    from esl.mech import jig_bc
    warns: list = []
    res = _jig_design_multi(c, did, mesh, loads, td, ms, warns)
    ev_on = _ev_cfg(c) is not None
    for p in r["per_esl"]:
        for m in ms:
            vals = (res.get(jig_bc.METHODS[m]["src"]) or {}).get(p["entry_id"]) or {}
            for k in _jig_pe_keys(td, m, ev_on):
                p[k] = None if vals.get(k) is None else float(vals[k])
    return warns
