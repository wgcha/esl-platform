"""강성 스터디 단계 — 순위 지표 선택: 어느 하중 출처·지표로 순위를 매길지와 그 경고, 순위에 넣을 결과 행.
층: 아래(쓰는 것) = stage_common·stage_stiffness·stage_jig·stage_sources·stage_jig_grid.
위(쓰는 곳) = stage_jig_view·stage_nodal_view·stage_compare_post·진입점 stages. 순위 계산은 esl.doe.rank.
계약: esl_stiffness_metric.md, esl_jig_view.md §2.1, esl_jig_case.md.
"""
from __future__ import annotations

import os

from esl.doe import transfer_plan as tp
from esl.doe.stage_common import BASELINE, Ctx, _cmp_text, _lf_mode, _lt_plan, design_dir
from esl.doe.stage_jig import _jig
from esl.doe.stage_jig_grid import _jg_cfg
from esl.doe.stage_sources import (
    NODAL_BY_KEY, RANK_SOURCES, _jg_kind, _jg_rank_src, _jig_rank_src, _jig_src_doc, _jig_src_row, _nf, _pk,
    _src_ready)
from esl.doe.stage_stiffness import _sm
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.20.0 강성 지표 1차 섭동 (esl_stiffness_metric.md)
# 순수 모듈 stiffness_metric(지표·강체 제거) + load_transfer.build_disp(변위 보간 S_t) + 계획 표 열 sm_ref·sm_disp·sm_omega.
def _sm_post(c: Ctx) -> dict | None:
    """BD_POST 순위 지표(결정 A): 스냅샷 rank + metric_effective(계획 열 sm_rank — 다른 메시 = solve)·cross_mesh. 옛 = None."""
    S_ = _sm(c)
    if S_ is None:
        return None
    plan = _lt_plan(c)
    if _jg_kind(c) == "grid":                    # v0.24.8 JG §3: 격자 지그 순위 = ok 인 첫 방식(없음 = solve)
        jsrc = _jg_rank_src(c) if S_["metric"] == "jig" else None
        eff = tp.metric_effective(plan, S_["metric"], jsrc is not None, kind="grid")
        if eff == "jig":
            eff = _jig_src_row(jsrc)["metric"]
        out = {**S_, "metric_effective": eff, "cross_mesh": tp.cross_mesh(plan), "grid_rank": eff != "solve" and jsrc is not None,
               "grid_src": jsrc, "grid_cell_mm": float(_jg_cfg(c)["cell_mm"])}
        ls = c.D.get("load_source")
        if ls is not None:
            out["load_source"] = str(ls)
            out["metric_default"] = out["metric_effective"]
        return out
    jig_ok = False
    jsrc = _jig_rank_src(c) if S_["metric"] == "jig" and _jig(c) is not None else None
    if jsrc is not None:                                      # v0.23.0: 지그 순위는 베이스라인 지그 status ok 일 때만
        jd = _jig_src_doc(c, jsrc)
        jig_ok = bool(jd and jd.get("status") == "ok")
    eff = tp.metric_effective(plan, S_["metric"], jig_ok, **({"spatial": True} if _lf_mode(c) == "spatial" else {}))
    if eff == "jig" and jsrc is not None:                     # v0.24.5 §12: 지그 순위 = 첫 계산 방식의 출처 지표(jig·jd·js)
        eff = _jig_src_row(jsrc)["metric"]
    out = {**S_, "metric_effective": eff, "cross_mesh": tp.cross_mesh(plan)}
    ls = c.D.get("load_source")
    if ls is not None:                         # v0.24.4 P3(esl_jig_case.md §9 — 새 스냅샷만, 키 없음 = 지금 동작·바이트 동일):
        out["load_source"] = str(ls)           # 순위 기준 = 출처 행 metric 열(bd_post _ls_rank_input 에서 준비 확인 후 바꿈)
        out["metric_default"] = out["metric_effective"]
    return out


def _ls_rank_input(c: Ctx, S_: dict | None, results: list) -> tuple[list, list]:
    """v0.24.4 P3 스터디 load_source(§9): 기본 탭·report.html·ranking.csv 기준 = RANK_SOURCES[key].metric(열 — 이름 분기 없음).
    "effective" 행(전 노드) = 기본 지표 그대로. 노드 힘 출처(사이드카 열이 NODAL_SOURCES 행)는 안 사이드카 per_esl 값을 사본에 합침
    (result.json 불변). 베이스라인에 그 출처 값이 없거나(need 열) 다른 메시 비교면 = 기본 지표 + 경고 LOAD_SOURCE_FALLBACK.
    반환 (순위 입력 results, 경고). S_["metric_effective"] 를 바꿈(metric_default = 원래 값)."""
    if S_ is None or S_.get("load_source") is None:
        return results, []
    key = S_["load_source"]
    row = next((s_ for s_ in RANK_SOURCES if s_["key"] == key), None)
    if row is None:
        raise EslError("CONFIG_INVALID", f"load_source {key!r} — {[s_['key'] for s_ in RANK_SOURCES]}")
    if row["metric"] == "effective":
        return results, []
    if S_["cross_mesh"]:
        return results, [_cmp_text("LOAD_SOURCE_FALLBACK", key=key, reason="다른 메시 비교(재풀이 C 순위)")]
    res2 = results
    ns = NODAL_BY_KEY.get(str(row["sidecar"]))
    if ns is not None:
        res2 = _ns_merge(c, ns, results)
    b = next((r for r in res2 if r["id"] == BASELINE), None)
    if not _src_ready(b, row):
        return results, [_cmp_text("LOAD_SOURCE_FALLBACK", key=key, reason=f"베이스라인에 {row['need']} 값 없음")]
    S_["metric_effective"] = row["metric"]
    return res2, []


def _ns_merge(c: Ctx, ns: dict, results: list) -> list:
    """안 사이드카(run/designs/<did>/<file>.json — prep 하중 sha 와 같은 것만) per_esl 값을 results 사본의 per_esl 에 합침(읽기만)."""
    pj = c.p("prep", _nf(ns, "prep"))
    sha = U.read_json(pj).get("loads_sha") if os.path.isfile(pj) else None
    keys = [_pk(ns, k) for k in ("C", "umax", "epsmax", "umax_ev")]
    out = []
    for r in results:
        x = dict(r)
        sp = os.path.join(design_dir(c, r["id"]), _nf(ns, "design"))
        sd = U.read_json(sp) if os.path.isfile(sp) else None
        side = {p["entry_id"]: p for p in (sd or {}).get("per_esl") or []} \
            if isinstance(sd, dict) and sd.get("loads_sha") == sha else {}
        if r.get("per_esl"):
            x["per_esl"] = [{**p, **{k: (side.get(p["entry_id"]) or {}).get(k) for k in keys
                                     if k in (side.get(p["entry_id"]) or {}) or not k.endswith("_ev")}}
                            for p in r["per_esl"]]
        out.append(x)
    return out


def _sm_post_warn(S_: dict | None) -> list:
    """다른 메시 비교 경고 SM_CROSS_MESH(결과 1개) — 같은 메시 계획·옛 스냅샷 = 없음."""
    if S_ and S_.get("grid_rank"):               # v0.24.8 JG §3: 격자 지그 순위 = 정보 JIG_GRID_RANK(SM_CROSS_MESH 대신 — 배타)
        from esl.mech import jig_bc
        m = next((m for m, r_ in jig_bc.METHODS.items() if r_["src"] == S_.get("grid_src")), None)
        return [_cmp_text("JIG_GRID_RANK", cell_mm=f"{float(S_.get('grid_cell_mm') or 0):g}",
                          method=jig_bc.METHODS[m]["name"] if m else "")]
    return [_cmp_text("SM_CROSS_MESH")] if S_ and S_["cross_mesh"] else []
