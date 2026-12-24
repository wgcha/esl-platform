"""강성 스터디 단계 — 노드 힘 출처(경계력·내력)의 후처리: 결과 블록·출처별 보기·3D 사이드카.
층: 아래(쓰는 것) = stage_common·stage_sources·stage_nodal·stage_rank·stage_scene·stage_jig_view.
위(쓰는 곳) = 진입점 stages.
계약: esl_bforce.md §5·§6, esl_fint.md §5, esl_view3d_sources.md.
"""
from __future__ import annotations

import os

from esl.doe import rank as rk
from esl.doe import scenario as sc
from esl.doe.stage_common import BASELINE, Ctx, _collect, _lt_plan, _matrix, design_dir
from esl.doe.stage_jig_view import _rank_view_one
from esl.doe.stage_nodal import (
    _bf_region, _ns_block, _ns_design, _ns_loads, _ns_mac_min, _ns_prep, _ns_recon_one, _ns_recon_ref)
from esl.doe.stage_rank import _sm_post
from esl.doe.stage_scene import _jig_view_mesh, _scn_feed, _scn_nodal_p, _scn_wants
from esl.doe.stage_sources import NODAL_BY_KEY, RANK_SOURCES, _nf, _ns_cfg, _ns_on, _pk, _src_ready
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.24.0 노드 힘 출처 — 경계력·내력 ESL (esl_bforce.md §5·§6, esl_fint.md §5)
BF_VIEW_JSON = "bforce_view.json"                  # post/ (보기·블록·3D)
BF_VIEW_SCHEMA = "esl/doe_bforce_view/1"


def _ns_post(c: Ctx, ns: dict, t, bmeta: dict, m: dict, results: list, noise, S_: dict | None, *, shown: list, source: str,
             fresh_prep: bool = False, echo=print) -> dict | None:
    """BD_POST·추가 계산 공용(esl_bforce.md §5.4·§5.5·§6): prep 하중 → 사이드카 없는(또는 하중이 바뀐) OK 안 계산 → 보기·3D·블록 →
    post/<file>_view.json. 계획 열 none·설정 끔 = 아무것도 쓰지 않음(None)."""
    if not _ns_on(c, ns):
        return None
    labels = {e["id"]: e.get("label") or e["id"][:8] for e in c.D["entries"]}
    doc: dict = {"schema": BF_VIEW_SCHEMA, "source": source, "load_source": ns["key"], "settings": _ns_cfg(c, ns)}
    warns: list = []
    vj = os.path.join("post", _nf(ns, "view"))
    pdoc = _ns_prep(c, ns, t, bmeta, fresh=fresh_prep)
    if pdoc.get("status") != "ok":
        doc.update({ns["key"]: _ns_block(ns, pdoc, mac_min=_ns_mac_min(c, ns, pdoc)), "warnings": warns})
        c.writer.makedirs(c.p("post"))
        c.write_json(vj, U.jsonable(doc))
        return doc
    region = _bf_region(c)
    sup = list(t.supports)
    side: dict = {}
    n_fail = 0
    for r in [r for r in results if r.get("status") == "OK"]:
        did = r["id"]
        sp = os.path.join(design_dir(c, did), _nf(ns, "design"))
        sd = U.read_json(sp) if os.path.isfile(sp) else None
        if not isinstance(sd, dict) or sd.get("loads_sha") != pdoc.get("loads_sha"):
            try:
                sd, _ = _ns_design(c, ns, did, _jig_view_mesh(c, t, did), sup, region)
            except Exception as exc:                            # noqa: BLE001 — 그 안 값만 null
                err = exc.code if isinstance(exc, EslError) else type(exc).__name__
                warns.append(f"{ns['code']}_DESIGN_FAILED: {did} {err}")
                n_fail += 1
                continue
        side[did] = {p["entry_id"]: p for p in sd.get("per_esl") or []}
    keys = [_pk(ns, k) for k in ("C", "umax", "epsmax")]
    kev = _pk(ns, "umax_ev")
    res2 = []
    for r in results:
        x = dict(r)
        if r.get("per_esl"):
            rows_ = []
            for p in r["per_esl"]:
                sx = (side.get(r["id"]) or {}).get(p["entry_id"], {})
                q = {**p, **{kk: sx.get(kk) for kk in keys}}
                if kev in sx:                                  # 평가 영역 umax(새 스냅샷만)
                    q[kev] = sx[kev]
                rows_.append(q)
            x["per_esl"] = rows_
        res2.append(x)
    src = next(s_ for s_ in RANK_SOURCES if s_["sidecar"] == ns["key"])
    b = next((r for r in res2 if r["id"] == BASELINE), None)
    if _src_ready(b, src):
        view, per = _rank_view_one(c, m, res2, noise, S_, labels, src)
        doc["rank_views"] = {src["key"]: view}
        if per is not None:
            doc["per_esl"] = {src["key"]: per}
        if _ns_cfg(c, ns).get("view3d") and c.cfg["view3d"].get("top_k") is not None:
            try:
                doc.update(_ns_view3d(c, ns, t, res2, shown, sup, region, warns))
            except Exception as exc:                            # noqa: BLE001 — 3D 때문에 보기 실패 금지
                warns.append(f"VIEW3D_FAILED: {ns['key']} {getattr(exc, 'code', type(exc).__name__)}")
    else:
        warns.append(f"{ns['code']}_BASELINE_FAILED: 베이스라인 {ns['name']} 풀이 없음")
    doc[ns["key"]] = _ns_block(ns, pdoc, n_designs=len(side), n_failed=n_fail, mac_min=_ns_mac_min(c, ns, pdoc))
    doc["warnings"] = warns
    c.writer.makedirs(c.p("post"))
    c.write_json(vj, U.jsonable(doc))
    echo(f"[bd_post {ns['key']}] 등급 {doc[ns['key']]['grade_min']} · 안 {len(side)}(실패 {n_fail}) · 보기 "
         f"{'있음' if doc.get('rank_views') else '없음'}")
    return doc


def _bf_post(c: Ctx, t, bmeta: dict, m: dict, results: list, noise, S_: dict | None, *, shown: list, source: str,
             fresh_prep: bool = False, echo=print) -> dict | None:
    return _ns_post(c, NODAL_BY_KEY["bforce"], t, bmeta, m, results, noise, S_, shown=shown, source=source,
                    fresh_prep=fresh_prep, echo=echo)


def _ns_view3d(c: Ctx, ns: dict, t, res2: list, shown: list, sup: list, region, warns: list) -> dict:
    """§5.5 3D: 표시 안마다 순위 행 worst 엔트리(rank._agg(per_esl, C_<pe>)) 응답 + 하중 화살표 → post/view3d/<did>_<pe>/, 기준
    d000_<pe>_e<kk>/ (기존 view3d 형식). v0.24.1: 기준 폴더에 재현 진단(recon.*) 추가 → view3d_<pe>_recon{엔트리: 폴더}(있을 때만)."""
    from esl.view3d import build_view
    pe, ck = ns["pe"], _pk(ns, "C")
    order = [str(e["id"]) for e in c.D["entries"]]
    by = {r["id"]: r for r in res2}
    pick = {}
    for did in [d for d in shown if d != BASELINE]:
        per = (by.get(did) or {}).get("per_esl") or []
        if per and all(p.get(ck) is not None for p in per):
            pick[did] = str(rk._agg({"id": did, "per_esl": per}, ck)["worst"])
    kd, ke, kr = f"view3d_{pe}", f"view3d_{pe}_esl", f"view3d_{pe}_ref"
    out = {kd: {}, ke: {}, kr: {}}
    supd = [{"node_id": int(n), "dof": str(d)} for n, d in sup]

    recon: dict = {}

    def _write(did: str, ents: list, name_of, ref: dict | None = None) -> dict:
        mesh = _jig_view_mesh(c, t, did)
        want = _scn_wants(c, ns["key"], did)                 # v0.25.1: 씬 묶음이 원하면 전 씬 변위를 남김(같은 풀이 — 추가 계산 없음)
        _, us = _ns_design(c, ns, did, mesh, sup, region, keep_u=list(order) if want else ents)
        loads = dict(_ns_loads(c, ns, mesh))
        names = {}
        for e in ents:
            nm = name_of(e)
            od = c.writer.fresh_dir(c.p("post", "view3d", nm), c.out)
            build_view(od, node_id=mesh["node_id"], x0=mesh["x0"], conn=mesh["conn"], elem_type=mesh["elem_type"],
                       f=loads[e], u_rel=us[e], supports=supd, key=f"doe/{nm}", esl_run_id=str(e))
            names[e] = nm
            if ref is not None and str(e) in ref["entry_ids"]:
                try:                                            # 재현 진단 실패 = 경고만(3D·보기 실패 아님)
                    _ns_recon_one(od, ns, nm, mesh, ref, str(e), us[e])
                    recon[str(e)] = nm
                except Exception as exc:                        # noqa: BLE001
                    warns.append(f"VIEW3D_FAILED: {nm} recon {getattr(exc, 'code', type(exc).__name__)}")
        if want:
            _scn_feed(c, ns["key"], did, _scn_nodal_p(c, t, did, ns, mesh, us))
        return names

    for did, e in pick.items():
        try:
            _write(did, [e], lambda _e, d=did: f"{d}_{pe}")
            out[kd][did] = f"{did}_{pe}"
            out[ke][did] = e
        except Exception as exc:                                # noqa: BLE001
            warns.append(f"VIEW3D_FAILED: {did}_{pe} {getattr(exc, 'code', type(exc).__name__)}")
    need = sorted(set(out[ke].values()), key=order.index)
    if need:
        out[kr] = _write(BASELINE, need, lambda e: f"{BASELINE}_{pe}_e{order.index(e):02d}", _ns_recon_ref(c))
    if recon:
        out[f"view3d_{pe}_recon"] = recon
    return out if out[kd] else {}


def _post_nodal(c: Ctx, ns: dict, echo=print) -> dict:
    """§6 기존 스터디 추가 계산(post_mode = 출처 키): 형상 생성 없이 design.npz 좌표로 풀이 → prep/<file>*·run/designs/<did>/
    <file>.json·post/<file>_view.json·post/view3d/*_<pe>* 만 쓴다(기존 결과 파일 바이트 불변)."""
    c.progress(0)
    rp = c.p("post", "result.json")
    if not os.path.isfile(rp):
        raise EslError("RESULT_NOT_READY", f"post/result.json 이 없습니다 — 실행이 끝난 스터디만 {ns['name']} 을 추가할 수 있습니다")
    if _lt_plan(c)[ns["plan"]] != "base":
        raise EslError(f"{ns['code']}_UNSUPPORTED", f"다른 메시 비교 방식은 {ns['name']} 을 지원하지 않습니다")
    res0 = U.read_json(rp)
    t, bmeta = sc.load_base(c.p("prep"))
    m = _matrix(c)
    results, _pv = _collect(c, m)
    shown = [str(d) for d in res0.get("view3d") or [] if d]
    c.progress(10)
    doc = _ns_post(c, ns, t, bmeta, m, results, res0.get("noise_floor"), _sm_post(c), shown=shown, source="add",
                   fresh_prep=True, echo=echo)
    c.progress(100)
    return {"files": [] if doc is None else ["post/" + _nf(ns, "view")], "warnings": list((doc or {}).get("warnings") or []),
            "result": None}


def _post_bforce(c: Ctx, echo=print) -> dict:
    return _post_nodal(c, NODAL_BY_KEY["bforce"], echo)
