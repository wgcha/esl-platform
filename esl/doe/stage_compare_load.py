"""강성 스터디 단계 — ④ 형상 비교의 하중 준비(BD_LOADS): 형상마다 하중·지지점 옮기기와 격자 지그 준비.
층: 아래(쓰는 것) = stage_common·stage_load·stage_sources·stage_jig_grid.
위(쓰는 곳) = stage_compare_post·진입점 stages.
계약: esl_step_compare.md §5, esl_load_transfer.md §13.3, esl_compare_mesh_options.md.
"""
from __future__ import annotations

import os
import time

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import compare_lt as clt
from esl.doe import mesh_gmsh as mg
from esl.doe import scenario as sc
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import BASELINE, Ctx, LT_JSON, _cmp_doc, _cmp_mesh_dir, _cmp_text, _lt, _lt_plan
from esl.doe.stage_jig_grid import _jg_prep_safe
from esl.doe.stage_load import (
    _lt_dst, _lt_ents, _lt_far_text, _lt_file_cache, _lt_h, _lt_ldoc, _lt_prep_doc, _lt_row, _lt_save_cache,
    _lt_save_region, _lt_supports, _lt_warn_text, _plan_loads)
from esl.doe.stage_sources import _jg_kind
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.16.0 메시 방식(esl_compare_mesh_options.md §4A·§7)
def _cmp_loads(c: Ctx, echo) -> dict:
    """BD_LOADS ④: 기준 frame 고정(prep/base.json), d000 하중(셀 매핑) → loads.npz, 형상별 크기·정렬(SC-D-7b) →
    FAILED_SIZE(그 형상만), 셀당 노드 경고 → prep/compare.json. v0.20.0 스냅샷 load_transfer 있음 = ``_cmp_loads_lt``."""
    L = _lt(c)
    if L is not None:
        return _cmp_loads_lt(c, echo, L)
    c.progress(0)
    t, bmeta = sc.load_base(c.p("prep"))
    ents = c.entries(raw=True)
    loads, linfo = sc.entry_loads(t, ents, c.mapping_opts(), c.ocfg["check"]["min_nodes_per_cell"],
                                  (c.ocfg["grid"]["nx"], c.ocfg["grid"]["ny"]))
    loads_sha = sc.save_loads(c.p("prep"), t.mesh["node_id"], loads, c.writer)
    warns = list(linfo["warnings"])
    doc = _cmp_doc(c)
    ccfg = c.cfg["compare"]
    grid = (c.ocfg["grid"]["nx"], c.ocfg["grid"]["ny"])
    n = len(doc["shapes"])
    for k, r in enumerate(doc["shapes"]):
        if r["id"] == BASELINE or r["status"] != "READY":
            continue
        mesh = mg.load_mesh(_cmp_mesh_dir(c, r["id"]))
        chk = sc.shape_check(mesh, t.frame, ents, c.ocfg["size"], ccfg, inch=c.D.get("inch"))
        r.update(size=chk["size"], align=chk["align"])
        if not chk["ok"]:
            r.update(status="FAILED_SIZE", code=chk["code"], message=chk["message"])
            echo(f"[{r['id']} {r['name']}] FAILED_SIZE {chk['code']}: {chk['message']}")
            continue
        w = sc.mapping_resolution(mesh, t.frame, grid, c.ocfg["check"]["min_nodes_per_cell"])
        if w:
            r.setdefault("warnings", []).append(w)
            warns.append(f"{w} — {r['id']}")
        c.progress(10 + 80 * (k + 1) / n)
    doc["loads"] = {"sha256": loads_sha, **linfo}
    c.write_json(os.path.join("prep", sc.COMPARE_JSON), doc)
    inp = U.read_json(c.p("prep", "input.json"))
    inp.update(loads={"sha256": loads_sha, **linfo}, n_beads=0, n_params=0)
    c.write_json(os.path.join("prep", "input.json"), inp)
    ready = [r["id"] for r in doc["shapes"] if r["status"] == "READY"]
    echo(f"[bd_loads] ④ 기준 frame 고정 · ESL {len(loads)}개 셀 매핑 · 실행 대상 형상 {len(ready)}/{n}")
    c.progress(100)
    return {"files": ["prep/loads.npz", f"prep/{sc.COMPARE_JSON}"], "warnings": warns, "info": [],
            "n_ready": len(ready), "n_shapes": n}


# ---------------------------------------------------------------- ④ 전용(지지 이전·영역 — compare_lt)
def _lt_mesh_loads(c: Ctx, t, mesh: dict) -> tuple:
    """수렴 점검(C2-D-24) d000_h<h> 다시 메시: 같은 규칙(영역·d000 지지 이전·같은 계획) → (Target, 영역, loads)."""
    L = _lt(c)
    bmeta = U.read_json(c.p("prep", "base.json"))
    h = _lt_h(c, bmeta)
    ents = _lt_ents(c)
    reg, _ = clt.region_of(mesh, np.asarray(ents[0].raw["x0"], dtype=np.float64), L["region"], h)
    ref = next((x for x in _lt_prep_doc(c).get("shapes") or [] if x.get("id") == BASELINE), None)
    tgt, _ = _lt_supports(c, t, mesh, "refine", reg, h, ((ref or {}).get("supports") or {}).get("nodes"))
    loads, _ = _plan_loads(c, _lt_plan(c), "refine", _lt_dst(c, tgt, reg, h))
    return tgt, reg, loads


def _cmp_loads_lt(c: Ctx, echo, L: dict) -> dict:
    """BD_LOADS ④ v0.20.0(§2 ①~⑥): 형상마다 영역(region.npz) → 기준 frame(d000 영역) → 지지(d000 auto / 형상 이전) →
    W 연산자(transfer.npz) → 하중 지표(prep/load_transfer.json, 먼 노드 과다 → FAILED_SIZE LT_TRANSFER_FAILED) →
    d000 하중(prep/loads.npz, 스터디 방식)."""
    c.progress(0)
    t, bmeta = sc.load_base(c.p("prep"))
    ents = _lt_ents(c)
    plan = _lt_plan(c)
    h = _lt_h(c, bmeta)
    rc = L["region"]
    a_xyz = np.asarray(ents[0].raw["x0"], dtype=np.float64)
    doc = _cmp_doc(c)
    ccfg = c.cfg["compare"]
    warns, infos = [], []
    ref_mesh = mg.load_mesh(_cmp_mesh_dir(c, BASELINE))
    reg0, ri0 = clt.region_of(ref_mesh, a_xyz, rc, h)
    if reg0 is not None:                         # LT-8 ② 기준 frame·크기 = d000 영역 요소(영역 = 전체면 base 그대로)
        base_keys = {"schema", "scenario", "target", "frame", "supports", "normals", "source", "warnings",
                     "topo_sha256", "n_nodes", "n_elems", "mesh_sha256"}
        t2, _ = sc.template_base(ref_mesh, c.entries(raw=False), c.ocfg["size"], inch=c.D.get("inch"),
                                 source=t.source, region=reg0)
        sc.save_base(t2, c.p("prep"), "compare", c.writer, extra={k: v for k, v in bmeta.items() if k not in base_keys})
        t, bmeta = sc.load_base(c.p("prep"))
        doc["frame_sha256"] = ev.config_hash(t.frame)
    pl = {"kind": "global"}
    ldoc = _lt_ldoc(c, plan, pl)
    order = [r for r in doc["shapes"] if r["id"] == BASELINE] + [r for r in doc["shapes"] if r["id"] != BASELINE]
    n = len(order)
    ref_sup = None
    d0_loads, d0_info = None, None
    t_start = time.monotonic()
    for k, r in enumerate(order):
        did = r["id"]
        if did != BASELINE and r["status"] != "READY":
            continue
        mesh = dict(t.mesh) if did == BASELINE else mg.load_mesh(_cmp_mesh_dir(c, did))
        reg, ri = (reg0, ri0) if did == BASELINE else clt.region_of(mesh, a_xyz, rc, h)
        _lt_save_region(c, did, reg)
        rw, rinf = clt.region_messages(ri, rc)
        lrow = {"id": did, "status": "READY", "region": {k_: ri.get(k_) for k_ in ("mode", "rule", "n_in", "n_out")},
                "warnings": []}
        for x in rinf:
            infos.append(f"{_lt_warn_text(x)} — {did}")
            lrow["warnings"].append(infos[-1])
        for x in rw:
            warns.append(f"{_lt_warn_text(x)} — {did}")
            lrow["warnings"].append(warns[-1])
            r.setdefault("warnings", []).append(x["code"])
        if did != BASELINE:
            chk = sc.shape_check(mesh, t.frame, ents, c.ocfg["size"], ccfg, inch=c.D.get("inch"), region=reg)
            r.update(size=chk["size"], align=chk["align"])
            if not chk["ok"]:
                r.update(status="FAILED_SIZE", code=chk["code"], message=chk["message"])
                lrow.update(status="FAILED_SIZE", code=chk["code"])
                ldoc["shapes"].append(lrow)
                echo(f"[{did} {r['name']}] FAILED_SIZE {chk['code']}: {chk['message']}")
                continue
        try:
            tgt, sinfo = _lt_supports(c, t, mesh, did, reg, h, ref_sup)
            dst = _lt_dst(c, tgt, reg, h)
            cache, path, key = _lt_file_cache(c, dst, did)
            loads, info = _plan_loads(c, plan, did, dst, None, cache)
        except EslError as exc:
            if did == BASELINE:
                raise EslError("BASELINE_FAILED", f"기준 형상 하중 전달 실패 {exc.code}: {exc.message}") from None
            lrow.update(status="ERROR", code=exc.code, message=exc.message)      # 실행에서 같은 오류 → FAILED_SOLVE
            ldoc["shapes"].append(lrow)
            echo(f"[{did} {r['name']}] 하중 전달 준비 오류 {exc.code}: {exc.message}")
            continue
        _lt_save_cache(c, cache, path, key)
        sup_rec = {**sinfo, "nodes": clt.support_xyz(tgt.mesh, tgt.supports)}
        if did == BASELINE:
            ref_sup = sup_rec["nodes"]
        if sinfo["mode"] == "fallback":
            w = _cmp_text("LT_SUPPORT_FALLBACK", reason=sinfo.get("reason"))
            warns.append(f"{w} — {did}")
            lrow["warnings"].append(warns[-1])
            r.setdefault("warnings", []).append("LT_SUPPORT_FALLBACK")
        for x in info["warnings"]:
            if did == BASELINE:                  # ESL 자체 불평형 = 형상 무관(준비 전체 경고 1회)
                ldoc["warnings"].append(_lt_warn_text(x))
                warns.append(ldoc["warnings"][-1])
        row = _lt_row(c, did, info)
        lrow.update(supports=sup_rec, transfer=row["transfer"], fast_path=row["fast_path"], per_esl=row["per_esl"])
        state, msg = _lt_far_text(L, info)
        if state == "LT_TRANSFER_FAILED":
            if did == BASELINE:
                raise EslError("BASELINE_FAILED", f"기준 형상 {msg}")
            r.update(status="FAILED_SIZE", code=state, message=msg.split(": ", 1)[-1])
            lrow.update(status="FAILED_SIZE", code=state)
            lrow["warnings"].append(f"{msg} — {did}")
            echo(f"[{did} {r['name']}] FAILED_SIZE {msg}")
        elif state == "LT_FAR_NODES":
            warns.append(f"{msg} — {did}")
            lrow["warnings"].append(warns[-1])
            r.setdefault("warnings", []).append(state)
        if L["method"] == "cell" and L.get("cell_size_mm") is None and did != BASELINE:
            gw = sc.mapping_resolution(mesh, t.frame, (c.ocfg["grid"]["nx"], c.ocfg["grid"]["ny"]),
                                       c.ocfg["check"]["min_nodes_per_cell"])
            if gw:
                r.setdefault("warnings", []).append(gw)
                warns.append(f"{gw} — {did}")
        ldoc["shapes"].append(lrow)
        if did == BASELINE:
            d0_loads, d0_info = loads, info
        c.progress(5 + 85 * (k + 1) / max(n, 1))
    loads_sha = sc.save_loads(c.p("prep"), t.mesh["node_id"], d0_loads, c.writer)
    linfo = {"method": d0_info["variant"], "fast_path": d0_info["fast_path"],
             "per_entry": U.jsonable([{"entry_id": p["entry_id"], "dF_rel": p.get("dF_rel"), "dM_rel": p.get("dM_rel")}
                                      for p in d0_info["per_esl"]]), "warnings": []}
    ldoc["seconds"] = round(time.monotonic() - t_start, 3)
    c.write_json(os.path.join("prep", LT_JSON), U.jsonable(ldoc))
    doc["loads"] = {"sha256": loads_sha, **linfo}
    c.write_json(os.path.join("prep", sc.COMPARE_JSON), doc)
    inp = U.read_json(c.p("prep", "input.json"))
    inp.update(loads={"sha256": loads_sha, **linfo}, n_beads=0, n_params=0,
               load_transfer={**tp.public(L), "plan": plan["id"], "placement": pl, "fast_path": d0_info["fast_path"]})
    c.write_json(os.path.join("prep", "input.json"), inp)
    if _jg_kind(c) == "grid":                    # v0.24.8 JG §2.3: Case 지그 → 공통 격자(1회, 실패 = 방식 fallback)
        warns += _jg_prep_safe(c, t, echo)
    ready = [r["id"] for r in doc["shapes"] if r["status"] == "READY"]
    echo(f"[bd_loads] ④ 기준 frame 고정 · ESL {len(d0_loads)}개 하중 전달 {d0_info['variant']}"
         + (" (기준 = ESL 메시 — ① 과 같은 하중)" if d0_info["fast_path"] else "")
         + f" · 지지 {L['support']} · 영역 {rc['mode']} · 실행 대상 형상 {len(ready)}/{n}")
    c.progress(100)
    return {"files": ["prep/loads.npz", f"prep/{sc.COMPARE_JSON}", f"prep/{LT_JSON}"], "warnings": warns,
            "info": infos, "n_ready": len(ready), "n_shapes": n}
