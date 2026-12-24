"""강성 스터디 단계 — 비드 선택 준비: 선택 입력(기준 메시·STEP), 하중·고정점 준비, 자동 제안·그래프, 선택 확정(BD_MATRIX 의 select 몫).
층: 아래(쓰는 것) = stage_common·stage_input·stage_load·stage_select·stage_pos_u.
위(쓰는 곳) = 진입점 stages.
계약: esl_bead_select.md §8, esl_bead_auto.md, esl_beadgraph.md, esl_step_graph.md, esl_bead_shape_v021.md.
"""
from __future__ import annotations

import hashlib
import os
import time

import numpy as np

from esl.doe import boundary as bnd
from esl.doe import paicad_io as pio
from esl.doe import scenario as sc
from esl.doe.stage_common import (
    Ctx, _bgr, _bs, _copy_verified, _ds, _is_mesh_base, _is_step_base, _lt, _lt_plan, _pos_u, _sel_dir, _sel_msg,
    _sel_text, _sel_warn_text, _shape, _vb, _vbm, bead_source, select_base, select_schema)
from esl.doe.stage_input import _mesh_base
from esl.doe.stage_load import _boundary, _lt_base_loads
from esl.doe.stage_pos_u import _pos_diag, _pos_u_tie_ids, _sec_diag, _u_reason_key
from esl.doe.stage_select import (
    _graph_or_none, _prep_rg_sha, _rg_info_texts, _sel_cfg_sha, _sel_guard_selection, _sel_rev, _sel_save_derived)
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.15.0 비드 직접 선택 select (esl_bead_select.md §8)
# 폴더: prep/{base_mesh.npz, base.json, input.json(STEP 없음), fixed/(워커 fixed-scan, 없을 수 있음), loads.npz, params.json(빈 표),
# plan.json, select/{part.glb, select.bin, select_manifest.json}} · select/<sel_sha12>/{derived.json, derived.npz, basis.npz,
# basis.json, params.json} · doe/<rev>/{matrix.json, …, selection.json, grid/{grid_manifest.json, cells/<id>/thumb.png}} ·
# run/designs/<did>/ · best/<did>/{values.json, selection.json, include/<rel>(/NODE 좌표만 교체), ch_r.rad, ch_r.fem}.
# 코어는 paicad 를 쓰지 않는다(BS-D-15). 선택(SelectionIn)은 spec doe.selection = {rev, sha256, input} 로 받는다.
SEL_VIEW_SCHEMA = "esl/bead_select_view/1"


def _sel_norm(c: Ctx, mesh: dict | None = None) -> tuple[dict, str]:
    from esl.doe import bead_select as bsel
    s = c.D.get("selection") or {}
    if not isinstance(s, dict) or not s.get("input"):
        raise EslError("SELECTION_MISSING", "비드 선택이 저장되지 않음")
    if isinstance(s["input"], dict) and s["input"].get("schema_version") == 2:   # v0.17.0 schema 2(그래프)
        from esl.doe import bead_graph as bgr
        if select_schema(c) != 2:
            raise EslError("SELECT_SCHEMA_MISMATCH", "schema 1 스터디에 schema 2 선택")
        graph, labels = _graph_or_none(c)                # GRAPH_FAILED: elems beads only
        norm, sha = bgr.normalize_v2(s["input"], graph, c.cfg, labels=labels, mesh=mesh, shape_rules=_shape(c),
                                     virtual_bead=_vb(c))      # v0.25.0 INT-2: 백엔드와 같은 블록 해석
        if mesh is not None:
            bsel.check_elems(mesh, {"fixed_user": norm["fixed_user"], "exclude": norm["exclude"],
                                    "beads": [b for b in norm["beads"] if b["src"] == "elems"]})
        if s.get("sha256") and s["sha256"] != sha:
            raise EslError("PREVIEW_STALE", f"선택 sha256 불일치(저장 {str(s['sha256'])[:12]}… ≠ 계산 {sha[:12]}…)")
        return norm, sha
    norm, sha = bsel.normalize(s["input"], c.cfg)
    if s.get("sha256") and s["sha256"] != sha:
        raise EslError("PREVIEW_STALE", f"선택 sha256 불일치(저장 {str(s['sha256'])[:12]}… ≠ 계산 {sha[:12]}…)")
    return norm, sha


def _sel_fixed_ids(c: Ctx) -> tuple[np.ndarray, str | None]:
    """paicad fixed-scan(prep/fixed — 워커 BD_GEOM, 있으면) 노드 ID. 없음/실패 → (빈, 경고 코드).
    v0.18.0 select_base step: B fixed-scan 없음 → (빈, None) — 고정은 A 이전 seed fixed_user(SG-D-14)."""
    if _is_step_base(c):
        return np.zeros(0, np.int64), None
    d = c.p("prep", "fixed")
    if not os.path.isfile(os.path.join(d, pio.SCAN_JSON)):
        return np.zeros(0, np.int64), "FIXED_INFO_MISSING"
    try:
        fx = pio.read_fixed(d, c.max_mb)
    except EslError:
        return np.zeros(0, np.int64), "FIXED_INFO_MISSING"
    return np.asarray(fx["node_id"], dtype=np.int64), None


def _sel_step(c: Ctx, inp: dict) -> None:
    """v0.16.2 auto(AD-D-2·14): STEP 이 주어지면 input/step 사본·sha(paicad extract 입력, 워커가 ``select_prep_info`` 로 읽음)
    + input.json ``bead_source: auto``. manual(STEP 없음)은 v0.16.1 input.json 그대로(키 추가 없음 — AD-D-22)."""
    st = c.D.get("step") or None
    if bead_source(c) == "auto":
        inp["bead_source"] = "auto"
    if isinstance(st, dict) and st.get("path"):
        rel = os.path.join("input", "step", os.path.basename(st.get("file_name") or st["path"]))
        sha = _copy_verified(st["path"], c.p(rel), c.writer, st.get("sha256"))
        inp["step"] = {"rel": rel.replace(os.sep, "/"), "sha256": sha}


def _sel_input(c: Ctx, echo) -> dict:
    """BD_INPUT select: ① 과 같은 기준 Case 제자리 읽기·동일성 | v0.16.2 select_base mesh = ② B 메시(``_mesh_base`` — AD-D-15)."""
    D = c.D
    inp = {"schema": "esl/doe_input/1", "scenario": "select", "step": None, "entries": [e["id"] for e in D["entries"]]}
    ents = c.entries(raw=True)
    c.progress(10)
    _sel_step(c, inp)
    if select_schema(c) == 2:                    # v0.17.0: schema 1 스터디는 키 없음(input.json 바이트 불변)
        inp["select_schema"] = 2
    if select_base(c) == "step":                 # v0.18.0 SG-D-1~3: STEP 사본(_sel_step)·물성 — 메시는 BD_MESH0
        return _sel_input_step(c, ents, inp, echo)
    if select_base(c) == "mesh":
        warns: list = []
        inp["select_base"] = "mesh"
        echo(f"[bd_input] select 기준 B 메시 사본 읽기 (파트 {D['mesh'].get('part_title') or c.cfg['part_title']})")
        meta = _mesh_base(c, ents, inp, warns, "select")
        c.progress(90)
        inp.update(warnings=warns, info=[])
        c.write_json(os.path.join("prep", "input.json"), inp)
        echo(f"[bd_input] 기준 메시 노드 {meta['n_nodes']} · 요소 {meta['n_elems']} · topo {str(meta['topo_sha256'])[:12]}…"
             " (B 메시 — 하중 셀 매핑, 지지 자동 3-2-1)")
        for w in warns:
            echo(f"  경고: {w}")
        c.progress(100)
        return {"files": ["prep/input.json", "prep/base_mesh.npz", "prep/base.json"], "warnings": warns, "info": [],
                "part_id": inp["part_id"]}
    b = D["base"]
    assem = sc.assem_dir_check(b.get("case_dir") or os.path.dirname(b["rad_path"]), c.cfg["same"]["max_assem_mb"])
    be = next((e for e in ents if e.meta["entry_id"] == b["entry_id"]), None)
    if be is None:
        raise EslError("INPUT_INVALID", "기준 ESL 이 선택 목록에 없음")
    echo(f"[bd_input] select 기준 Case 입력 rad 제자리 읽기 (파트 {b['part_title']}, 조립 {assem['n_files']}개 파일 "
         f"{assem['total_mb']:.1f} MB)")
    t, info = sc.same_base(b["rad_path"], b["part_title"], be, [e for e in ents if e is not be],
                           coord_tol_rel=c.coord_tol(), parse_kw=c.parse_kw())
    inp.update(assem="case", assem_info=assem, part_id=int(t.source["part_id"]), part_title=t.source["part_title"],
               base_entry_id=b["entry_id"])
    meta = sc.save_base(t, c.p("prep"), c.scn, c.writer)
    c.progress(90)
    inp.update(warnings=[], info=info)
    c.write_json(os.path.join("prep", "input.json"), inp)
    echo(f"[bd_input] 기준 메시 노드 {meta['n_nodes']} · 요소 {meta['n_elems']} · topo {str(meta['topo_sha256'])[:12]}…")
    c.progress(100)
    return {"files": ["prep/input.json", "prep/base_mesh.npz", "prep/base.json"], "warnings": [], "info": info,
            "part_id": inp["part_id"]}


def _sel_input_step(c: Ctx, ents, inp: dict, echo) -> dict:
    """BD_INPUT select_base step(SG-D-2·3): schema 2 고정, STEP 사본·sha(``_sel_step``), props(없으면 A Case 기본)·inch."""
    if select_schema(c) != 2:
        raise EslError("INVALID_PARAMS", "select_base step 은 select_schema 2 만(SG-D-2)")
    if not inp.get("step"):
        raise EslError("INPUT_INVALID", "③ STEP 입력(step)이 없음")
    props = c.D.get("props") or sc.props_default(ents[0].raw)
    props = {"t": float(props["t"]), "E": float(props["E"]), "nu": float(props["nu"])}
    inp.update(select_base="step", assem=None, part_id=None, part_title=None, props=props, inch=c.D.get("inch"),
               warnings=[], info=[])
    c.write_json(os.path.join("prep", "input.json"), inp)
    echo(f"[bd_input] select 기준 B STEP 사본 {inp['step']['rel']} · sha {inp['step']['sha256'][:12]}… · 물성 t {props['t']:g}"
         " — 기준 메시는 BD_MESH0(④ 사다리)")
    c.progress(100)
    return {"files": ["prep/input.json", inp["step"]["rel"]], "warnings": [], "info": [], "part_id": None}


def _sel_loads(c: Ctx, echo) -> dict:
    """BD_LOADS select: ① 하중(노드 직접)·지지 + 선택 보기 자료 prep/select/(part.glb·select.bin·manifest)."""
    from esl.doe import bead_select as bsel
    from esl import view3d as v3
    c.progress(0)
    t, bmeta = sc.load_base(c.p("prep"))
    ents = c.entries(raw=True)
    warns, info = [], []
    step = _is_step_base(c)
    region = None
    pre_sd = pre_xfer = None
    if step:
        from esl.doe import step_graph as sg
        region = sg.load_region(c.p("prep"))
    if _lt(c) is not None:                       # v0.20.0 하중 전달 계획(①②③ select — 베이스라인 1회, 공용 실행기)
        fc = None
        if step:                                 # ③ 배치 = fixed_transfer 의 frame 판정 재사용(추가 판정 0)
            pre_sd = c.fresh(os.path.join("prep", "select"))
            pre_xfer = _sel_fixed_transfer(c, t, bmeta, ents, region, pre_sd)
            fc = (pre_xfer[0] or {}).get("frame_check")
        loads, linfo = _lt_base_loads(c, t, bmeta, ents, region, fc)
    elif step:                                   # v0.18.0 SG-D-8·20b 하중 셀 매핑 1회, 대상 = 평가 영역 노드
        loads, linfo = sg.region_loads(t, ents, region, c.mapping_opts(), c.ocfg["check"]["min_nodes_per_cell"],
                                       (c.ocfg["grid"]["nx"], c.ocfg["grid"]["ny"]))
    else:
        loads, linfo = sc.entry_loads(t, ents, c.mapping_opts(), c.ocfg["check"]["min_nodes_per_cell"],
                                      (c.ocfg["grid"]["nx"], c.ocfg["grid"]["ny"]))
    warns += linfo["warnings"]
    loads_sha = sc.save_loads(c.p("prep"), t.mesh["node_id"], loads, c.writer)
    c.progress(50)
    params = {"beads": [], "params": [], "warnings": []}            # 변수 = 선택 저장 후(select/<sha>/params.json)
    c.write_json(os.path.join("prep", "params.json"), params)
    res = None
    if _is_mesh_base(c) or step:                 # v0.16.2 AD-D-18: ② B 메시 기준 = ② 경계 경고 그대로(BD-D-14), ③ 도
        res = _boundary(c, t, ents, info, region=region)
        warns += [f"{w['code']}: {w.get('label') or w.get('entry_id')} {w.get('d_mm')}" for w in res["warnings"]]
        c.write_json(os.path.join("prep", "boundary.json"), res)
    plan = bnd.plan(t.mesh, t.frame, c.ocfg["keepout"], int(c.ocfg["ui"]["max_preview_points"]), result=res)
    c.write_json(os.path.join("prep", "plan.json"), plan)
    fids, fw = _sel_fixed_ids(c)
    if fw:
        warns.append(fw)
    m = t.mesh
    nid = np.asarray(m["node_id"], dtype=np.int64)
    fixed = np.isin(nid, fids)
    sd = pre_sd if pre_sd is not None else c.fresh(os.path.join("prep", "select"))
    xfer, xinfo, gfids = None, [], fids
    if step:                                     # v0.18.0 SG-D-12~15 A 고정점 → B (seed fixed_user, 분류 fixed)
        xfer, xinfo = pre_xfer if pre_xfer is not None else _sel_fixed_transfer(c, t, bmeta, ents, region, sd)
        gfids = np.asarray((xfer or {}).get("node_id") or [], dtype=np.int64)
    X = np.asarray(m["x0"], dtype=np.float64)
    tris = v3.triangulate(np.asarray(m["conn"]), np.asarray(m["elem_type"]))
    lo, hi = X.min(axis=0), X.max(axis=0)
    center, half = (lo + hi) / 2.0, (hi - lo) / 2.0
    q = v3.quantize_positions(X, center, half)
    extras = {"units": "mm", "up": "Z", "generator": f"esl bead_select view {v3.BUILDER_VERSION}"}
    gbytes = v3.write_glb(c.writer.guard(os.path.join(sd, "part.glb")), q, center, half, "_NODE_ID",
                          nid.astype(np.uint32), tris, extras)
    blob, lay = bsel.view_files(m, fixed)
    with open(c.writer.guard(os.path.join(sd, "select.bin")), "wb") as fh:
        fh.write(blob)
    ix = bsel.mesh_index(m)
    man = {"schema": SEL_VIEW_SCHEMA, "n_nodes": t.n_nodes, "n_elems": t.n_elems, "n_tris": lay["n_tris"],
           "mesh_sha256": bmeta["mesh_sha256"], "h_med": float(ix.h_med), "plate_normal": v3.plate_normal(X).tolist(),
           "fixed": ({"scan_n": 0, "source": _xfer_source(xfer), "xfer_n": len((xfer or {}).get("node_id") or []),
                      "xfer_method": (xfer or {}).get("method") or "none"} if step else
                     {"scan_n": int(fixed.sum()), "source": "none" if fw else "scan"}),
           "glb": {"name": "part.glb", "bytes": int(gbytes)}, "bin": {"name": "select.bin", "bytes": len(blob),
                                                                      "layout": lay["layout"]}}
    c.write_json(os.path.join("prep", "select", "select_manifest.json"), man)
    files = ["prep/loads.npz", "prep/params.json", "prep/plan.json", "prep/select/part.glb", "prep/select/select.bin",
             "prep/select/select_manifest.json"]
    auto = None
    gst = None
    marks = None
    wall_isl = None
    rgrec = None                                 # v0.21.0 range guard 준비 기록(새 스냅샷만)
    rg_go = False                                # v0.21.0 SH-13: seed(③ = _sel_auto_step) 뒤에 점검
    if select_schema(c) == 2:                    # v0.17.0 BG-D-40: 분류 그래프(schema 2 만 — schema 1 은 건너뜀, 바이트 불변)
        gst = _sel_graph(c, m, gfids, sd, warns, echo, step=step)
        if gst["ok"]:
            files += [f"prep/select/{x}" for x in (bgr_files())]
            if _bs(c, "bs_guard") == "basis" and (_shape(c) or {}).get("range_guard"):
                rg_go = True                     # v0.21.0 SH-13: w_clamp.json 대신 range_guard.json(아래 — seed 가 정해진 뒤)
            else:
                wc = _sel_w_clamp(c, m, gfids, sd, echo)    # Verifier fix(§12 BG-X-1): 첫 행렬 전에 W 기본 범위 줄임표
                if wc:
                    files.append(wc)
            if step and region is not None:      # v0.18.0 SG-D-20d 영역 밖 세그먼트·섬 표지
                marks = _sel_region_marks(c, region, sd)
                files.append(f"prep/select/{sg.REGION_JSON}")
            if step:                             # v0.18.0 SG-X-2: 벽으로 분류된 걸침 보스(BG_OUTSIDE_MOVED 가 못 봄) = 경고
                wisl = _sel_wall_islands(c, m)
                if wisl:
                    wall_isl = {"code": "STEP_GRAPH_ISLAND_AS_WALL", "n": len(wisl),
                                "floors": [x["floor"] for x in wisl],
                                "segments": sorted({s for x in wisl for s in x["segments"]}),
                                "plan": [x["plan"] for x in wisl]}
                    warns.append(sg.text("STEP_GRAPH_ISLAND_AS_WALL", n=wall_isl["n"],
                                         segments=wall_isl["segments"]))
    if step:                                     # v0.18.0 SG-D-16 iii: auto·manual 모두 seed(fixed_user 포함)
        auto = _sel_auto_step(c, m, bmeta, gst, xfer, marks, warns, echo)
        if auto.get("file"):
            files.append(auto["file"])
        if xfer is not None:
            files.append(f"prep/select/{sg.XFER_JSON}")
    elif bead_source(c) == "auto":               # v0.16.2 AD-D-2·3·21: 자동 탐지 seed(실패해도 준비 계속)
        auto = _sel_auto_v2(c, m, bmeta, gst, warns, echo) if gst is not None else _sel_auto(c, m, bmeta, warns, echo)
        if auto.get("file"):
            files.append(auto["file"])
    if rg_go:                                    # 후보 seed: ③ = _sel_auto_step 파일(영역 밖 제외·fixed_user 포함), ①② = 코어 auto_seed
        seed = None
        if step and auto is not None and auto.get("file"):
            seed = U.read_json(c.p(*auto["file"].split("/"))).get("selection")
        rgrec = _sel_range_guard(c, m, fids, sd, echo, warns, info, seed=seed,
                                 exclude_segs=(marks or {}).get("segments") if step else None)
        if rgrec.get("file"):
            files.append(rgrec["file"])
    inp = U.read_json(c.p("prep", "input.json"))
    fixed_rec = {"source": "none" if fw else "scan", "n": int(fixed.sum())}
    if step:
        fixed_rec = {"source": _xfer_source(xfer), "n": len((xfer or {}).get("node_id") or []),
                     "xfer": sg.xfer_summary(xfer)}
        inp["info"] = [x for x in inp.get("info") or []          # 다시 돌려도 중복 없음
                       if not (isinstance(x, dict) and str(x.get("code", "")).startswith("FIXED_XFER"))] + xinfo
        info += [sg.text(x["code"], **{k: v for k, v in x.items() if k != "code"}) for x in xinfo]
    inp.update(loads={"sha256": loads_sha, **linfo}, n_beads=0, n_params=0, fixed=fixed_rec)
    if getattr(c, "_lt_inp_rec", None):          # v0.20.0 LT-19 계획 id·배치·fast_path
        inp["load_transfer"] = c._lt_inp_rec
    inp["warnings"] = list(inp.get("warnings") or []) + ([fw] if fw else [])
    if step:                                     # 다시 돌려도 중복 없음
        inp["warnings"] = [x for x in inp["warnings"] if not (isinstance(x, dict) and x.get("code") ==
                                                               "STEP_GRAPH_ISLAND_AS_WALL")] + ([wall_isl] if wall_isl else [])
    if auto is not None:
        inp["auto"] = {k: v for k, v in auto.items() if k != "file"}
    if gst is not None:
        inp["graph"] = {k: v for k, v in gst.items() if k != "warnings"}
        if not gst["ok"]:                        # GRAPH_FAILED{code, message, detail} 1개(워커 준비 요약 그대로)
            inp["warnings"] += [w for w in gst.get("warnings") or [] if w.get("code") == "GRAPH_FAILED"]
    if rgrec is not None:                        # v0.21.0 SH-18: 준비 요약(새 스냅샷만 — 키 없음 = 옛 input.json 바이트 그대로)
        inp["range_guard"] = {k: v for k, v in rgrec.items() if k not in ("file", "warnings", "info")}
    c.write_json(os.path.join("prep", "input.json"), inp)
    if step:
        echo(f"[bd_loads] ③ 고정 이전 {fixed_rec['xfer']['method']} · 노드 {fixed_rec['n']} · 맞춤 "
             f"{fixed_rec['xfer']['matched']} · 못 찾음 {fixed_rec['xfer']['unmatched']}")
    echo(f"[bd_loads] select ESL {len(loads)}개 하중({linfo['method']}), 고정 노드 {int(fixed.sum())}"
         + (" — 체결 정보 없음(FIXED_INFO_MISSING)" if fw else "")
         + (f", 경계 경고 {res['n_warn']} · 정보 {res['n_info']}" if res else ""))
    c.progress(100)
    return {"files": files + (["prep/boundary.json"] if res else []),
            "warnings": warns, "info": info,
            "boundary": None if res is None else {"n_warn": res["n_warn"], "n_info": res["n_info"]},
            "n_beads": 0, "n_params": 0, "fixed": fixed_rec,
            **({"auto": {k: v for k, v in auto.items() if k != "file"}} if auto is not None else {}),
            **({"graph": {k: v for k, v in gst.items() if k != "warnings"}} if gst is not None else {}),
            **({"range_guard": {k: v for k, v in rgrec.items() if k not in ("file", "warnings", "info")}}
               if rgrec is not None else {})}


def _xfer_source(xfer: dict | None) -> str:
    return "a_transfer" if xfer and xfer.get("method") not in (None, "none") else "none"


def _sel_fixed_transfer(c: Ctx, t, bmeta: dict, ents, region, sd: str) -> tuple[dict | None, list[dict]]:
    """v0.18.0 SG-D-12~15: prep/a_fixed(워커 A Case fixed-scan) → step_graph.fixed_transfer → prep/select/fixed_transfer.json.
    (문서 | None(꺼짐), 정보 dict 목록)."""
    from esl.doe import step_graph as sg
    sgc = sg.cfg_of(c.cfg)
    if not sgc["fixed_transfer"]["enabled"]:
        return None, sg.xfer_messages(None, disabled=True)
    ad = c.p("prep", "a_fixed")
    a_fx, why = None, None
    if not os.path.isfile(os.path.join(ad, pio.SCAN_JSON)):
        # 워커가 A Case fixed-scan 을 시도한 흔적(prep/a_fixed 폴더 — 실패해 보고 없음, 또는 paicad 없음) = A_SCAN_FAILED
        why = "A_SCAN_FAILED" if os.path.isdir(ad) else "A_CASE_MISSING"
    else:
        try:
            a_fx = pio.read_fixed(ad, c.max_mb)
        except EslError:
            why = "A_SCAN_FAILED"
    a = ents[0]
    a_mesh = None
    raw = getattr(a, "raw", None)
    if raw is not None and all(k in raw for k in ("x0", "conn", "elem_type")):
        a_mesh = {k: raw[k] for k in ("x0", "conn", "elem_type")}
    doc = sg.fixed_transfer(a_fx, a.meta["frame"], t, c.cfg, a_mesh=a_mesh, region=region, h=float(bmeta.get("h") or 3.0),
                            hole_min_perimeter=float(c.ocfg["keepout"]["hole_min_perimeter_mm"]),
                            snap_default=float(c.cfg["boundary"]["fastener_warn_mm"]), reason=why)
    sg.write_transfer(os.path.join(sd, sg.XFER_JSON), doc, guard=c.writer.guard)
    return doc, sg.xfer_messages(doc)


def _sel_wall_islands(c: Ctx, mesh: dict) -> list[dict]:
    """v0.18.0 SG-X-2: ``bead_graph.wall_islands`` on the saved graph (island.max_mm of the study's graph settings)."""
    from esl.doe import bead_graph as bgr
    graph, labels = bgr.load_graph(c.p("prep"))
    return bgr.wall_islands(graph, labels, mesh, float(bgr.select_cfg(c.cfg)["graph"]["island"]["max_mm"]))


def _sel_region_marks(c: Ctx, region, sd: str) -> dict:
    """v0.18.0 SG-D-20d prep/select/graph_region.json(영역 밖 > 50 % 세그먼트·섬)."""
    from esl.doe import bead_graph as bgr
    from esl.doe import step_graph as sg
    graph, labels = bgr.load_graph(c.p("prep"))
    mk = bgr.region_marks(graph, labels, region)
    doc = {"schema": sg.REGION_SCHEMA, **mk, "n_in": int(np.asarray(region).sum()),
           "n_out": int((~np.asarray(region, bool)).sum())}
    with open(c.writer.guard(os.path.join(sd, sg.REGION_JSON)), "wb") as fh:
        fh.write(sg.det_bytes(doc))
    return mk


def _sel_auto_step(c: Ctx, mesh: dict, bmeta: dict, gst: dict | None, xfer: dict | None, marks: dict | None, warns: list,
                   echo) -> dict:
    """v0.18.0 SG-D-14b·16: seed 파일은 auto·manual 모두. auto + 그래프 = 영역 안 그래프 seed + fixed_user(source graph);
    manual·그래프 실패·seed 비드 0 = 빈 비드 + fixed_user(source fixed_transfer)."""
    from esl.doe import bead_auto as ba
    from esl.doe import bead_graph as bgr
    fu = (xfer or {}).get("elems") or {"q": [], "t": []}
    frec = {"source": _xfer_source(xfer), "method": (xfer or {}).get("method") or "none",
            "n_nodes": len((xfer or {}).get("node_id") or [])}
    if bead_source(c) == "auto":
        out = _sel_auto_v2(c, mesh, bmeta, gst, warns, echo, fixed_user=fu,
                           exclude_segs=(marks or {}).get("segments"), fixed_rec=frec)
        if out.get("ok"):
            return out
    else:
        out = {"ok": False, "step": None, "code": None, "n_beads": 0, "selection_sha256": None, "warnings": []}
    graph = None
    if gst and gst.get("ok"):
        graph, _ = bgr.load_graph(c.p("prep"))
    sel, sha = bgr.fixed_seed_v2(graph, fu, c.cfg)
    doc = bgr.auto_doc_v2(sel, sha, [], [], list(out.get("warnings") or []), mesh_sha256=bmeta["mesh_sha256"],
                          graph_sha=(gst or {}).get("sha256") if gst and gst.get("ok") else None,
                          source="fixed_transfer", fixed=frec)
    bgr.write_auto_v2(c.p("prep", "select", ba.AUTO_SELECTION_JSON), doc, guard=c.writer.guard)
    out.update(ok=bead_source(c) != "auto" or out.get("ok", False), n_beads=0, selection_sha256=sha,
               source="fixed_transfer", file="prep/select/" + ba.AUTO_SELECTION_JSON)
    echo(f"[bd_loads] ③ seed(비드 없음 + 이전 고정 {frec['n_nodes']} 노드) sha {sha[:12]}…")
    return out


def bgr_files() -> tuple:
    from esl.doe import bead_graph as bgr
    return (bgr.GRAPH_JSON, bgr.GRAPH_LABELS, bgr.GRAPH_BIN)


def _sel_graph(c: Ctx, mesh: dict, fids, sd: str, warns: list, echo, step: bool = False) -> dict:
    """v0.17.0 BD_LOADS 분류(BG-D-40): ``bead_graph.prep_graph`` → prep/select/graph.json·graph_labels.npz·graph.bin.
    실패 = 준비 READY 유지 + 경고 GRAPH_FAILED{code}(수동은 src elems 비드로 계속)."""
    from esl.doe import bead_graph as bgr
    if step:                                     # v0.18.0 SG-D-16 i: step 상한 = max(graph.limits, step_graph)
        from esl.doe import step_graph as sg
        sgc = sg.cfg_of(c.cfg)
        st = bgr.prep_graph(mesh, fids, c.cfg, sd, guard=c.writer.guard,
                            limits={"max_elems": sgc["max_elems"], "timeout_s": sgc["timeout_s"]})
    else:
        st = bgr.prep_graph(mesh, fids, c.cfg, sd, guard=c.writer.guard)
    if not st["ok"]:                             # 구조화 경고 1개 {code, message, detail}(AUTO_DETECT_FAILED 와 같은 형식)
        gw = graph_failed_warning(st["code"])
        st["warnings"] = [gw]                    # inp.warnings 로(아래 bd_loads) — inp.graph 에는 code 만
        warns.append(_sel_warn_text({"code": gw["code"], "detail": gw["detail"]}))
        echo(f"[bd_loads] 자동 분류 실패({st['code']}) — 직접 칠하기(요소 비드)로 계속")
    else:
        for w in st.get("warnings") or []:
            if w.get("level") != "info":
                warns.append(_sel_warn_text(w))
        echo(f"[bd_loads] 분류 그래프 세그먼트 {st['n_segments']} · 접합 구역 {st['n_junction_zones']} · 섬 "
             f"{st['n_islands']} · {st['seconds']:.1f}s (beadgraph {st['beadgraph_version']} rules {st['rules']})")
    return st


def _sel_w_clamp(c: Ctx, mesh: dict, fids, sd: str, echo) -> str | None:
    """v0.17.0 Verifier fix(§12 BG-X-1): 그래프 W 후보(세그먼트별 + 자동 seed W 묶음)의 기본 범위 끝 뒤집힘을 BD_LOADS 에서 미리
    찾아 prep/select/w_clamp.json — derive(API·BD_MATRIX)가 이 표로 기본 범위·feasible 을 줄이므로 첫 행렬부터 뒤집히는 W 안이 없다.
    실패해도 준비는 계속(BD_MATRIX clamp_w_ranges 가 그대로 받침)."""
    from esl.doe import bead_graph as bgr
    try:
        graph, labels = bgr.load_graph(c.p("prep"))
        dsv, dsr = _ds(c)                                  # v0.24.7 DM: floor_fixed 만 키 전달(entry_fixed 호출 불변)
        doc = bgr.w_clamp_table(mesh, graph, labels, fids, c.cfg, shape_rules=_shape(c),   # v0.21.0: w_partial 이면 S_W 후보
                                **({"depth_section": dsv, "section_rules": dsr} if dsr is not None else {}))
    except EslError as exc:
        echo(f"[bd_loads] W 기본 범위 점검 건너뜀({exc.code})")
        return None
    bgr.write_w_clamp(os.path.join(sd, bgr.W_CLAMP_JSON), doc, guard=c.writer.guard)
    echo(f"[bd_loads] W 기본 범위 끝 뒤집힘 미리 점검: 줄일 변수 {len(doc['entries'])}")
    return f"prep/select/{bgr.W_CLAMP_JSON}"


def _sel_range_guard(c: Ctx, mesh: dict, fids, sd: str, echo, warns: list, info: list, *, seed: dict | None = None,
                     exclude_segs=None) -> dict:
    """v0.21.0 SH-13 BD_LOADS(계획 열 bs_guard = basis): 그래프 변수 후보의 기본 범위를 시험 모핑 + 요소 품질로 미리 점검해
    prep/select/range_guard.json(스키마 esl/range_guard/1, scope prep) — derive(API·BD_MATRIX)가 이 표로 기본 범위·feasible 을
    줄인다. 계산은 모드 무관 코어(``bead_graph.range_guard_table`` — esl.morph.range_guard 위). fids = derive 가 쓰는 고정 노드
    (``_sel_fixed_ids`` — 표 fixed_sha256 이 derive 와 같아야 적용), seed = ③ seed 정규화 선택(None = 코어 auto_seed).
    계산 중 예외가 나도 준비는 계속(경고 RG_FAILED{code} — 표 없음, derive 는 전부 unchecked, BD_MATRIX 가 받침).
    반환 = 코어 ``guard_result``{entries, limited, blocked, combos, evals, seconds, stopped} + file(| 실패 시 failed code)."""
    from esl.doe import bead_graph as bgr
    t0 = time.monotonic()
    try:
        graph, labels = bgr.load_graph(c.p("prep"))
        dsv, dsr = _ds(c)                                  # v0.24.7 DM §2.2: floor_fixed 만 키 전달(entry_fixed 표 바이트 불변)
        doc = bgr.range_guard_table(mesh, graph, labels, fids, c.cfg, _shape(c), seed=seed, exclude_segs=exclude_segs,
                                    **({"depth_section": dsv, "section_rules": dsr} if dsr is not None else {}))
    except Exception as exc:                      # noqa: BLE001 - 계산 실패가 준비를 막지 않음(SH-17)
        code = str(exc.code) if isinstance(exc, EslError) else type(exc).__name__
        echo(f"[bd_loads] 변수 범위 품질 점검 실패({code}: {str(exc)[:200]}) — 범위 축소 없이 진행")
        warns.append(_sel_text("RG_FAILED", code=code))
        return {"file": None, "failed": code, "seconds": round(time.monotonic() - t0, 3)}
    bgr.write_range_guard(os.path.join(sd, bgr.RANGE_GUARD_JSON), doc, guard=c.writer.guard)
    out = {"file": f"prep/select/{bgr.RANGE_GUARD_JSON}", **bgr.guard_result(doc, time.monotonic() - t0)}
    info += _rg_info_texts(bgr.guard_info(doc))
    echo(f"[bd_loads] 변수 범위 품질 점검: 점검 {out['entries']} · 줄임 {out['limited']} · 막힘 {out['blocked']} · 조합 "
         f"{out['combos']} · 시험 모핑 {out['evals']}회 · {out['seconds']:.1f}s" + (f" · 중단({out['stopped']})" if out["stopped"] else ""))
    return out


def graph_failed_warning(code: str | None) -> dict:
    """v0.17.0 GRAPH_FAILED 준비 경고(BG-D-40·§6.4) — 코어·워커·화면 공통 형식 {code: "GRAPH_FAILED", message, detail}
    (detail = 안쪽 사유 ERROR|TIMEOUT|TOO_LARGE|DISABLED|NO_FLOOR, AUTO_DETECT_FAILED{detail} 과 같은 규칙)."""
    detail = str(code or "ERROR")
    tmpl = _sel_msg("GRAPH_FAILED") or "GRAPH_FAILED"
    try:
        msg = tmpl.format(detail=detail, code=detail)
    except (KeyError, IndexError, ValueError):
        msg = tmpl
    return {"code": "GRAPH_FAILED", "message": msg[:300], "detail": detail}


def _sel_auto_v2(c: Ctx, mesh: dict, bmeta: dict, gst: dict | None, warns: list, echo, *, fixed_user: dict | None = None,
                 exclude_segs=None, fixed_rec: dict | None = None) -> dict:
    """v0.17.0 BG-D-20·42 자동 seed = 그래프(paicad 는 힌트만): prep/select/auto_selection.json(schema
    esl/doe_auto_selection/2, source graph). 그래프 실패 = 파일 없음 + AUTO_DETECT_FAILED{step graph, code}."""
    from esl.doe import bead_auto as ba
    from esl.doe import bead_graph as bgr
    out = {"ok": False, "step": "graph", "code": None, "n_beads": 0, "selection_sha256": None, "warnings": [],
           "source": "graph"}
    if not gst or not gst.get("ok"):
        out["code"] = (gst or {}).get("code") or "GRAPH_FAILED"
        out["warnings"].append({"code": "AUTO_DETECT_FAILED", "step": "graph", "detail": out["code"]})
        warns.append(f"AUTO_DETECT_FAILED: step=graph code={out['code']}")
        return out
    graph, labels = bgr.load_graph(c.p("prep"))
    if exclude_segs is not None or fixed_user is not None:     # v0.18.0 step: 영역 밖 제외 + 이전 고정(SG-D-14b·20d)
        sel, sym, aw = bgr.auto_seed(graph, labels, c.cfg, exclude_segs=exclude_segs)
        if fixed_user is not None:
            sel["fixed_user"] = fixed_user
    else:
        sel, sym, aw = bgr.auto_seed(graph, labels, c.cfg)
    hints = []
    ad = pio.read_auto_detect(c.p("prep"), c.max_mb)
    if ad and ad.get("ok"):
        try:
            hints = bgr.slope_hints(graph, pio.read_features(c.p("prep", "extract"), c.max_mb), mesh, labels)
        except EslError as exc:
            aw.append({"code": "AUTO_HINT_UNAVAILABLE", "level": "info", "step": "extract", "code_": exc.code})
    else:
        aw.append({"code": "AUTO_HINT_UNAVAILABLE", "level": "info", "step": (ad or {}).get("step"),
                   "detail": (ad or {}).get("code")})
    if not sel["beads"]:
        out.update(code="AUTO_BEAD_UNMAPPED")
        out["warnings"] += aw
        warns.append("AUTO_DETECT_FAILED: step=graph code=AUTO_BEAD_UNMAPPED")
        return out
    norm, sha = bgr.normalize_v2(sel, graph, c.cfg, labels=labels, mesh=mesh, shape_rules=_shape(c))   # v0.21.0 SH-4(None = 옛 규칙)
    doc = bgr.auto_doc_v2(norm, sha, sym, hints, aw, mesh_sha256=bmeta["mesh_sha256"], graph_sha=gst["sha256"],
                          **({"fixed": fixed_rec} if fixed_rec is not None else {}))
    bgr.write_auto_v2(c.p("prep", "select", ba.AUTO_SELECTION_JSON), doc, guard=c.writer.guard)
    for w in aw:
        if w.get("level") != "info":
            warns.append(_sel_warn_text(w))
    out.update(ok=True, step=None, n_beads=len(norm["beads"]), selection_sha256=sha, warnings=aw + hints,
               file="prep/select/" + ba.AUTO_SELECTION_JSON)
    echo(f"[bd_loads] 그래프 자동 seed 비드 {len(norm['beads'])} · 대칭 제안 {len(sym)} · sha {sha[:12]}…")
    return out


def _sel_auto(c: Ctx, mesh: dict, bmeta: dict, warns: list, echo) -> dict:
    """v0.16.2 자동 탐지 seed: prep/auto_detect.json(워커) 이 OK 면 prep/extract·prep/tag → ``bead_auto.auto_selection`` →
    prep/select/auto_selection.json(결정적 바이트). 실패·비드 0 = 파일 없음 + 경고 ``AUTO_DETECT_FAILED{step, code}``(문자열은
    warns 에, 원본 dict 는 반환 warnings 에). 반환 {ok, step, code, n_beads, selection_sha256, warnings[], file?}."""
    from esl.doe import bead_auto as ba
    ad = pio.read_auto_detect(c.p("prep"), c.max_mb) or {"ok": False, "step": "version", "code": "AUTO_DETECT_MISSING",
                                                         "paicad_version": None}
    out = {"ok": False, "step": ad.get("step"), "code": ad.get("code"), "n_beads": 0, "selection_sha256": None,
           "warnings": []}

    def fail(step, code):
        w = {"code": "AUTO_DETECT_FAILED", "step": step, "detail": code}
        out.update(ok=False, step=step, code=code)
        out["warnings"].append(w)
        warns.append(f"AUTO_DETECT_FAILED: step={step} code={code}")
        echo(f"[bd_loads] 자동 탐지 실패({step} {code}) — 빈 초기 선택, 수동 선택")
    if not ad.get("ok"):
        fail(ad.get("step") or "version", ad.get("code"))
        return out
    try:
        sel, mp, aw = ba.auto_from_prep(c.p("prep"), mesh, c.cfg, c.max_mb)
    except EslError as exc:
        fail(getattr(exc, "step", None) or "tag", exc.code)
        return out
    out["warnings"] += aw
    for w in aw:
        if w.get("level") != "info":
            warns.append(_sel_warn_text(w))
    if sel is None:
        fail("tag", "AUTO_BEAD_UNMAPPED")
        return out
    sha = ba.write_auto_selection(c.p("prep", "select", ba.AUTO_SELECTION_JSON), sel, mp, aw,
                                  mesh_sha256=bmeta["mesh_sha256"], paicad_version=ad.get("paicad_version"),
                                  guard=c.writer.guard)
    out.update(ok=True, step=None, code=None, n_beads=len(sel["beads"]), selection_sha256=sha,
               file="prep/select/" + ba.AUTO_SELECTION_JSON)
    echo(f"[bd_loads] 자동 탐지 초기 선택 비드 {len(sel['beads'])} · sha {sha[:12]}…")
    return out


def _sel_prepare(c: Ctx, t, echo) -> dict:
    """BD_MATRIX select: 선택 정규화·sha 확인 → derive → 기저 → select/<sha12>/ (같은 sha 면 재사용)."""
    from esl.doe import bead_select as bsel
    norm, sha = _sel_norm(c, t.mesh)
    v2 = norm.get("schema_version") == 2
    bmeta = U.read_json(c.p("prep", "base.json"))
    d = _sel_dir(c, sha)
    pb, pj, pp = os.path.join(d, "basis.npz"), os.path.join(d, "basis.json"), os.path.join(d, "params.json")
    if all(os.path.isfile(p) for p in (pb, pj, pp, os.path.join(d, "basis.bin"))):
        bj = U.read_json(pj)
        if bj.get("selection_sha256") == sha and bj.get("mesh_sha256") == bmeta["mesh_sha256"] and \
                bj.get("basis_sha256") == U.sha256_file(pb) and bj.get("cfg_sha256") == _sel_cfg_sha(c) and \
                bj.get("algo", 1) == bsel.ALGO and \
                (not v2 or (bj.get("graph_algo") == _bgr().GRAPH_ALGO and           # v0.17.0 BG-D-39 재사용 조건
                            bj.get("morph_rules") == _bgr()._bg().MORPH_RULES)) and \
                (_shape(c) is None or bj.get("range_guard_sha256") == _prep_rg_sha(c)) and \
                bj.get("depth_section", "entry_fixed") == _sec_mod().resolve(_ds(c)[0]) and \
                ("df_rules" not in bj or bj["df_rules"] == _bgr()._bg().DF_RULES) and \
                ("w1_rules" not in bj or bj["w1_rules"] == _bgr()._bg().W1_RULES) and \
                ("u_rules" not in bj or bj["u_rules"] == _bgr()._bg().U_RULES) and \
                ("vb_rules" not in bj or bj["vb_rules"] == _vbm().VB_RULES):         # v0.24.9 PU·v0.25.0 VB §7.2 재사용 조건
            echo(f"[bd_matrix] select 기저 재사용 {sha[:12]}…")
            return {"params": U.read_json(pp)["params"], "warnings": [],
                    "rev_doc": _sel_rev(c, sha, bj["basis_sha256"])}
    fids, _ = _sel_fixed_ids(c)
    ms = (c.D.get("selection") or {}).get("mesh_sha256")
    if ms and ms != bmeta["mesh_sha256"]:
        raise EslError("PREVIEW_STALE", "선택의 mesh_sha256 이 준비 기준 메시와 다름(SELECTION_DROPPED)")
    if v2:                                      # v0.17.0 schema 2: 그래프 비드(+ elems 비드는 schema 1 derive, 섬 60)
        graph, labels = _graph_or_none(c)
        sr = _shape(c)
        dskw = {}
        dsv, dsr = _ds(c)
        if dsr is not None:                     # v0.24.7 DM: floor_fixed 만 키 전달(entry_fixed·키 없음 = 호출 불변)
            dskw = {"depth_section": dsv, "section_rules": dsr}
        if _pos_u(c) is not None:               # v0.24.9 PU: pos_u 블록 있는 스냅샷만 키 전달(없음 = 호출 불변)
            dskw.update(pos_u=_pos_u(c), tie_node_ids=_pos_u_tie_ids(c, t.mesh))
        if norm.get("virtual_beads"):           # v0.25.0 VB: 가상 비드 있는 선택만(없음 = 호출 불변) — 계획 열 vbead·frame·지그 tie
            dskw.update(virtual_bead=_vb(c), vb_plan=str(_lt_plan(c)["vbead"]), frame=bmeta.get("frame"),
                        tie_node_ids=_pos_u_tie_ids(c, t.mesh))
        if sr is None:                          # v0.20.0 그대로(옛 스냅샷 — 호출·바이트 불변)
            D = _bgr().derive_obj_v2(t.mesh, norm, c.cfg, graph, labels, fixed_node_ids=fids,
                                     mesh_sha256=bmeta["mesh_sha256"],
                                     w_clamp=_bgr().load_w_clamp(c.p("prep")) if graph is not None else None, **dskw)
        else:                                   # v0.21.0 SH-13: 새 스냅샷 = range_guard 표(w_clamp.json 안 씀)
            D = _bgr().derive_obj_v2(t.mesh, norm, c.cfg, graph, labels, fixed_node_ids=fids,
                                     mesh_sha256=bmeta["mesh_sha256"], shape_rules=sr,
                                     range_guard=(_bgr().load_range_guard(c.p("prep"))
                                                  if graph is not None and _bs(c, "bs_guard") == "basis" else None),
                                     w_clamp=(_bgr().load_w_clamp(c.p("prep"))
                                              if graph is not None and not sr.get("range_guard") else None), **dskw)
    else:
        dsv, dsr = _ds(c)
        D = bsel.derive_obj(t.mesh, norm, c.cfg, fixed_node_ids=fids, mesh_sha256=bmeta["mesh_sha256"],
                            with_section=False,
                            **({"depth_section": dsv, "section_rules": dsr} if dsr is not None else {}))
    B = bsel.basis(t.mesh, D, c.cfg)
    sr_g = _shape(c) if v2 else None
    rgd = None                                  # v0.21.0 select/<sha12>/range_guard.json 문서(새 스냅샷·guard 켬일 때만)
    if sr_g is not None and sr_g.get("range_guard") and _bs(c, "bs_guard") == "basis":
        rgd = _sel_guard_selection(c, t, D, B, echo)                     # SH-13: 보충 점검 + elems 변수 range_check 만
        rc_w = rgd["rc_w"]
    else:
        rc_w = bsel.range_check(t.mesh, D, B, c.cfg)   # v0.16.1 SR-D-33: 기본 범위 끝 뒤집힘 → 비드 경고(범위·기저 불변)
        if v2:                                  # 통합 v0.17.0(BG-X-1): 그래프 W 기본 범위 = usable 로 줄임 + 정보 BG_RANGE_CLAMPED
            _bgr().clamp_w_ranges(D, rc_w)
    if rc_w:
        echo("[bd_matrix] 기본 범위 끝 뒤집힘: " + ", ".join(
            f"{w['var']} 기본 범위 {w['from']} → {w['to']}(뒤집힘 없는 범위로 줄임)" if w["code"] == "BG_RANGE_CLAMPED" else
            f"{w['var']} 쓸 수 있는 범위 ≈ {w['usable']}" if "var" in w else
            f"조합(표본 {w['corners']} 중 뒤집힘 {w['inverted_n']}) 함께 쓸 범위 ≈ 공칭 ± {w['scale']} 배" for w in rc_w))
    tab = bsel.params_table(D, c.cfg)
    c.writer.makedirs(d)
    bsel.save_basis(pb, B, guard=c.writer.guard)
    bsha = U.sha256_file(pb)
    blob = bsel.basis_bin(B)                    # 브라우저 3D 보기(§7.3, GET …/select/basis)
    with open(c.writer.guard(os.path.join(d, "basis.bin")), "wb") as fh:
        fh.write(blob)
    _sel_save_derived(c, os.path.join(d, "derived.npz"), D, B)
    c.write_json(os.path.relpath(os.path.join(d, "derived.json"), c.out), D.summary(with_figures=False))
    c.write_json(os.path.relpath(pp, c.out), {"beads": [{"id": b.id, "name": b.name, "kind": "select",
                                                         "n_tiers": len(b.tiers), "W_nom": b.W_nom,
                                                         "W_min": getattr(b, "W_min", None),
                                                         "W_max": getattr(b, "W_max", None), "blend_mm": b.blend_mm,
                                                         "warnings": b.warnings,
                                                         **({"w_reason": {"code": b.w_reason}}
                                                            if getattr(b, "w_reason", None) else {}),
                                                         **_u_reason_key(b)}
                                                        for b in D.beads] + _bgr().vb_bead_rows(D),
                                              "params": tab, "warnings": D.warnings})
    meta = bsel.basis_meta(B, bsha)
    import hashlib
    meta.update(sha256=hashlib.sha256(blob).hexdigest(), mesh_sha256=bmeta["mesh_sha256"], cfg_sha256=_sel_cfg_sha(c))
    if _shape(c) is not None:                   # v0.21.0: 새 스냅샷만(키 없음 = 옛 basis.json 바이트 그대로) — 준비 점검표 sha·규칙 판
        meta.update(shape_rules=1, range_guard_sha256=_prep_rg_sha(c))
    if v2:                                      # v0.17.0 BG-D-39: 그래프 경로 판·패키지 판 + 램프(BG_RAMP_SHORT 판단)
        bg = _bgr()._bg()
        meta.update(graph_algo=_bgr().GRAPH_ALGO, morph_rules=bg.MORPH_RULES, rules_graph=bg.RULES,
                    beadgraph_version=bg.OUTPUT_VERSION,
                    graph_vars=[{"name": v["name"], "kind": {"DF": "D"}.get(v["kind"], v["kind"]),
                                 "nominal": float(v["nominal"]), "ramp_mm": float(v["info"]["ramp_mm"]),
                                 **({"section": _sec_diag(v, getattr(D, "graph_basis", []))}
                                    if v["kind"] in ("DF", "W1") else {}),
                                 **({"pos": _pos_diag(v)} if v["kind"] == "U" else {})}
                                for v in getattr(D, "graph_basis", [])])
        if any(v["kind"] == "U" for v in getattr(D, "graph_basis", [])):     # v0.24.9 PU §3: U 기저가 있을 때만
            meta.update(u_rules=bg.U_RULES, beadgraph_package=bg.__version__)
    if getattr(D, "vbeads", None):              # v0.25.0 VB §7.2: 가상 비드 있을 때만(없음 = basis.json 바이트 그대로)
        meta.update(vb_rules=_vbm().VB_RULES,
                    virtual_beads=[{"id": vb.id, "n_fp": (vb.diag or {}).get("n_fp"),
                                    "h": None if vb.h is None else round(float(vb.h), 4),
                                    "n_wall": None if vb.n_wall is None else round(float(vb.n_wall), 2),
                                    "n_top": None if vb.n_top is None else round(float(vb.n_top), 2),
                                    "stretch_max": (vb.diag or {}).get("stretch_max"),
                                    "side": None if vb.side is None else ("+" if vb.side > 0 else "-"),
                                    "r": None if vb.r is None else round(float(vb.r), 4), "host": vb.host,
                                    "reasons": list(vb.reasons)} for vb in D.vbeads])
    dsv, dsr = _ds(c)
    if dsr is not None:                         # v0.24.7 DM §5: floor_fixed 만(entry_fixed basis.json 바이트 그대로)
        bg = _bgr()._bg()
        gk = {v["kind"] for v in getattr(D, "graph_basis", [])}
        meta.update(depth_section="floor_fixed", section_rules=dict(dsr), beadgraph_package=bg.__version__)
        if "DF" in gk:
            meta["df_rules"] = bg.DF_RULES
        if "W1" in gk:
            meta["w1_rules"] = bg.W1_RULES
    c.write_json(os.path.relpath(pj, c.out), meta)
    warns = [f"{w['code']}: {b.id}" for b in D.beads for w in b.warnings]
    echo(f"[bd_matrix] select {sha[:12]}… 비드 {len(D.beads)} · 변수 {len(B.vars)} · 기저 sha {bsha[:12]}…")
    out = {"params": tab, "warnings": warns, "rev_doc": _sel_rev(c, sha, bsha)}
    if rgd is not None and rgd.get("doc") is not None:       # v0.21.0 SH-13: select/<sha12>/range_guard.json(scope selection)
        _bgr().write_range_guard(os.path.join(d, _bgr().RANGE_GUARD_JSON), rgd["doc"], guard=c.writer.guard)
        out["range_guard"] = _bgr().guard_result(rgd["doc"], rgd["seconds"])
        if rgd.get("info"):
            out["info"] = list(rgd["info"])
    return out


def _sec_mod():
    from esl.morph import section as sec
    return sec
