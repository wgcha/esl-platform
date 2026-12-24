"""워커 진입점 (계약 esl_bead_doe.md §4·§9): ``run_stage(spec, echo)`` → bd_input·bd_mesh0·bd_loads·bd_matrix·bd_eval·bd_post.

워커(D3 core_adapter)가 자식 프로세스에서 부른다. paicad 는 실행하지 않는다(LOCAL step 은 워커, 여기서는 결과 읽기만).
쓰기는 ``spec["out"]`` (= ``<esl_root>/_doe/<id>/``) 아래만 — Writer 입력 목록(라이브러리 항목·① Case 입력 폴더·
업로드 폴더)에는 쓰지 않는다. 반환 dict 의 ``warnings``·``info`` 를 워커가 작업 경고로 올린다.

이 파일에는 진입점과 단계(bd_*) 조립만 둔다. 기능별 코드는 stage_*.py 에 있다(파일 → 기능 표: AGENTS.md "코드 구조 원칙").
stage_* 는 이 파일을 import 하지 않고 정해진 층의 아래쪽만 import 한다(순서 = tests/doe/test_stage_modules.py).
backend·worker 가 이 모듈에서 읽는 이름(Ctx·design_dir·design_sha·_design_values·select_prep_info·jig_tie_ids_at)은 여기서 안 쓰여도 import 를 남긴다.

spec
- ``stage``, ``out``, ``progress_path?``(진행률 0..100 정수 파일)
- ``doe``: {id, scenario, title?, created_at?, cfg(전체 설정: bead_doe·opt_run·commands …), core?(코어 설정: case·coord_check),
  mapping?(라이브러리 셀 매핑 옵션), entries[{id, dir, label?, case?}], base?{entry_id, rad_path, part_title, case_dir}(①),
  step{path, file_name, sha256?}, mesh?{path, upload_root, part_title?}(②), inch?, props?{t,E,nu}(③), mesh_size_mm?(③),
  rev?(bd_matrix·bd_eval·bd_post), spec?(DoeSpec, bd_matrix), matrix_sha256?(bd_matrix 대조), paicad_version?,
  design?(bd_eval 안 id 또는 "noise"), paicad?{ok, code, status, message, seconds}(bd_eval: 워커 paicad 판정),
  input_roots?[(이름, 경로)](추가 입력 보호)}

폴더(§4): input/{step/, mesh/} · prep/{base_mesh.npz, base.json, input.json, mesh0/, loads.npz, params.json, plan.json,
boundary.json, extract/, fixed/, a_fixed/, tag/ (paicad 출력은 워커)} · doe/<rev>/{matrix.json, cells.json,
thumb_options.json, values/<did>.json, grid/} · run/designs/<did>/{paicad/{update,morph,check,out_files} | update/,
mesh/, design.npz, result.json, done.json} · post/ · best/<did>/ · report.html · doe.json.
"""
from __future__ import annotations

import os

import numpy as np

from esl.doe import FAILED, SKIPPED, load_method_sources
from esl.doe import boundary as bnd
from esl.doe import evaluate as ev
from esl.doe import matrix as mx
from esl.doe import mesh_gmsh as mg
from esl.doe import rank as rk
from esl.doe import scenario as sc
from esl.doe import stiffness_metric as smm
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import (
    BASELINE, Ctx, FAILED_MORPH_CODES, LT_DIAG_JSON, NOISE, SEL_REV_JSON, _annotate, _bgr, _cmp_name, _cmp_text,
    _collect, _copy_verified, _design_values, _is_step_base, _lf, _lf_mode, _lt, _lt_plan, _matrix, _msg_fmt, _pos_u,
    _sel_dir, _sel_msg, _sel_warn_text, _sens, design_dir, params_table)
from esl.doe.stage_compare_load import _cmp_loads
from esl.doe.stage_compare_post import _cmp_post, _sel_mq_base
from esl.doe.stage_design import _cmp_design_mesh, _design_mesh, design_sha
from esl.doe.stage_input import _cmp_input, _mesh_base, _step_props, select_prep_info
from esl.doe.stage_jig import _jig
from esl.doe.stage_jig_grid import _jg_apply, _jg_nf, _jg_nf_shapes, _jg_prep_safe, _jg_warn_rows
from esl.doe.stage_jig_post import _jig_apply, _jig_csv_arg, _jig_post
from esl.doe.stage_jig_view import _jig_extras, _jig_view3d, _other_view, _post_view3d
from esl.doe.stage_load import _boundary, _features, _lt_base_loads, _lt_h, _params_out
from esl.doe.stage_mesh import _cmp_mesh0
from esl.doe.stage_nodal import _ns_apply
from esl.doe.stage_nodal_view import _ns_post, _post_nodal
from esl.doe.stage_pos_u import _lf_prepare, _lf_sm, jig_tie_ids_at
from esl.doe.stage_pos_u_eval import _lf_baseline
from esl.doe.stage_post import _best, _cleanup, _lf_post, _ranking_csv, _view3d
from esl.doe.stage_rank import _ls_rank_input, _sm_post, _sm_post_warn
from esl.doe.stage_region import _ev_summary
from esl.doe.stage_scene import _post_scene, _scn_begin, _scn_finish
from esl.doe.stage_select import _sel_design, _sel_loaded, _sel_report, bd_select_grid
from esl.doe.stage_select_prep import _sel_input, _sel_loads, _sel_prepare
from esl.doe.stage_solve import _ev, _lt_eval, _lt_post
from esl.doe.stage_sources import NODAL_BY_KEY, NODAL_SOURCES, _jg_kind, _jg_out_counts, _jg_rank_marks, _ns_on
from esl.doe.stage_stiffness import _sm, _sm_apply
from esl.errors import EslError
from esl.library import _util as U


STAGES = ("bd_input", "bd_mesh0", "bd_loads", "bd_matrix", "bd_eval", "bd_post", "bd_select_grid")


# ---------------------------------------------------------------- 공통
def run_stage(spec: dict, echo=print) -> dict:
    fn = {"bd_input": bd_input, "bd_mesh0": bd_mesh0, "bd_loads": bd_loads, "bd_matrix": bd_matrix,
          "bd_eval": bd_eval, "bd_post": bd_post, "bd_select_grid": bd_select_grid}.get(spec.get("stage"))
    if fn is None:
        raise EslError("INPUT_INVALID", f"알 수 없는 강성 평가 스터디 단계: {spec.get('stage')}")
    return fn(spec, echo)


# ---------------------------------------------------------------- 1 BD_INPUT
def bd_input(spec: dict, echo=print) -> dict:
    c = Ctx(spec)
    D = c.D
    c.progress(0)
    c.fresh("input")
    from esl.doe.assem_full import drop_derived
    drop_derived(c.out, c.writer.guard)          # prep/assem_full·a_assem_full = 재생성 파생물(_backup 제외)
    c.fresh("prep")
    if c.scn == "compare":
        return _cmp_input(c, echo)
    if c.scn == "select":
        return _sel_input(c, echo)
    st = D["step"]
    step_rel = os.path.join("input", "step", os.path.basename(st.get("file_name") or st["path"]))
    step_sha = _copy_verified(st["path"], c.p(step_rel), c.writer, st.get("sha256"))
    warns, info = [], []
    inp = {"schema": "esl/doe_input/1", "scenario": c.scn, "step": {"rel": step_rel.replace(os.sep, "/"),
                                                                    "sha256": step_sha}, "entries": [e["id"] for e in D["entries"]]}
    ents = c.entries(raw=c.scn == "same")
    c.progress(10)
    if c.scn == "same":
        b = D["base"]
        assem = sc.assem_dir_check(b.get("case_dir") or os.path.dirname(b["rad_path"]),
                                   c.cfg["same"]["max_assem_mb"])
        be = next((e for e in ents if e.meta["entry_id"] == b["entry_id"]), None)
        if be is None:
            raise EslError("INPUT_INVALID", "기준 ESL 이 선택 목록에 없음")
        echo(f"[bd_input] ① 기준 Case 입력 rad 제자리 읽기 (파트 {b['part_title']}, 조립 {assem['n_files']}개 파일 "
             f"{assem['total_mb']:.1f} MB)")
        t, inf = sc.same_base(b["rad_path"], b["part_title"], be, [e for e in ents if e is not be],
                              coord_tol_rel=c.coord_tol(), parse_kw=c.parse_kw())
        info += inf
        inp.update(assem="case", assem_info=assem, part_id=int(t.source["part_id"]), part_title=t.source["part_title"],
                   base_entry_id=b["entry_id"])
        meta = sc.save_base(t, c.p("prep"), c.scn, c.writer)
    elif c.scn == "mesh":
        meta = _mesh_base(c, ents, inp, warns, c.scn)
    else:
        inp.update(assem=None)
        meta = None
    c.progress(90)
    inp.update(warnings=warns, info=info)
    c.write_json(os.path.join("prep", "input.json"), inp)
    if meta:
        echo(f"[bd_input] 기준 메시 노드 {meta['n_nodes']} · 요소 {meta['n_elems']} · topo {str(meta['topo_sha256'])[:12]}…")
    for w in warns:
        echo(f"  경고: {w}")
    c.progress(100)
    return {"files": ["prep/input.json"] + (["prep/base_mesh.npz", "prep/base.json"] if meta else []),
            "warnings": warns, "info": info, "part_id": inp.get("part_id")}


# ---------------------------------------------------------------- 2 BD_MESH0 (③)
def bd_mesh0(spec: dict, echo=print) -> dict:
    c = Ctx(spec)
    if c.scn == "compare":
        return _cmp_mesh0(c, echo)
    if _is_step_base(c):                         # v0.18.0 SG-D-4 새 ③ = ④ 사다리 기준 메시
        from esl.doe import step_graph as sg
        return sg.mesh0(c, echo)
    if c.scn != "step":
        return {"skipped": True, "files": [], "warnings": []}
    c.progress(0)
    ok, ver = mg.available()
    if not ok:
        raise EslError("GMSH_UNAVAILABLE", "gmsh 가 없어 ③ 베이스라인 메시를 만들 수 없음")
    inp = U.read_json(c.p("prep", "input.json"))
    ents = c.entries(raw=True)
    props, h = _step_props(c, ents[0].raw)
    d = c.fresh(os.path.join("prep", "mesh0"))
    try:
        mesh, meta = mg.run_isolated(c.p(inp["step"]["rel"]), d, h, c.cfg, props, opt_cfg=c.ocfg)
    except EslError as exc:
        if exc.code == "GMSH_UNAVAILABLE":
            raise
        mj = os.path.join(d, mg.MESH_JSON)
        errs = U.read_json(mj).get("errors") if os.path.isfile(mj) else []
        if any(e.get("code") == "MESH_TOO_LARGE" for e in errs or []):
            raise EslError("MESH_TOO_LARGE", exc.message) from None
        raise EslError("MESH_FAILED", exc.message) from None
    c.progress(80)
    t, size_info = sc.template_base(mesh, ents, c.ocfg["size"], inch=c.D.get("inch"),
                                    source={"file_name": os.path.basename(inp["step"]["rel"]), "gmsh": meta})
    bm = sc.save_base(t, c.p("prep"), c.scn, c.writer, extra={"props": props, "h": h, "gmsh_version": ver})
    warns = list(size_info.get("warnings") or []) + [w["message"] for w in meta.get("warnings") or []]
    inp.update(size=size_info, props=props, mesh_size_mm=h, gmsh_version=ver)
    c.write_json(os.path.join("prep", "input.json"), inp)
    c.write_json(os.path.join("prep", "mesh0.json"), meta)
    echo(f"[bd_mesh0] gmsh {ver} h {h:g} mm → 노드 {bm['n_nodes']} · 요소 {bm['n_elems']} · quad {meta['quad_frac']:.3f}")
    c.progress(100)
    return {"files": ["prep/mesh0/mesh.npz", "prep/mesh0.json", "prep/base_mesh.npz", "prep/base.json"],
            "warnings": warns, "props": props, "h": h}


# ---------------------------------------------------------------- 4 BD_LOADS
def bd_loads(spec: dict, echo=print) -> dict:
    c = Ctx(spec)
    if c.scn == "compare":
        return _cmp_loads(c, echo)
    if c.scn == "select":
        return _sel_loads(c, echo)
    c.progress(0)
    t, bmeta = sc.load_base(c.p("prep"))
    ents = c.entries(raw=True)
    warns, info = [], []
    if _lt(c) is not None:                       # v0.20.0 하중 전달 계획(①②③ 베이스라인 — 공용 실행기)
        loads, linfo = _lt_base_loads(c, t, bmeta, ents)
    else:
        loads, linfo = sc.entry_loads(t, ents, c.mapping_opts(), c.ocfg["check"]["min_nodes_per_cell"],
                                      (c.ocfg["grid"]["nx"], c.ocfg["grid"]["ny"]))
    warns += linfo["warnings"]
    loads_sha = sc.save_loads(c.p("prep"), t.mesh["node_id"], loads, c.writer)
    c.progress(80)
    doc = _features(c)
    params = _params_out(c, doc, t.frame)
    c.write_json(os.path.join("prep", "params.json"), params)
    res = None
    if c.scn in ("mesh", "step"):
        res = _boundary(c, t, ents, info)
        warns += [f"{w['code']}: {w.get('label') or w.get('entry_id')} {w.get('d_mm')}" for w in res["warnings"]]
        c.write_json(os.path.join("prep", "boundary.json"), res)
    plan = bnd.plan(t.mesh, t.frame, c.ocfg["keepout"], int(c.ocfg["ui"]["max_preview_points"]), features_doc=doc,
                    result=res)
    c.write_json(os.path.join("prep", "plan.json"), plan)
    inp = U.read_json(c.p("prep", "input.json"))
    inp.update(loads={"sha256": loads_sha, **linfo}, n_beads=len(params["beads"]), n_params=len(params["params"]))
    if getattr(c, "_lt_inp_rec", None):          # v0.20.0 LT-19 계획 id·배치·fast_path
        inp["load_transfer"] = c._lt_inp_rec
    c.write_json(os.path.join("prep", "input.json"), inp)
    if _jg_kind(c) == "grid":                    # v0.24.8 JG §2.3: 옛 ③ — Case 지그 → 공통 격자(배치 = prep/input.json)
        warns += _jg_prep_safe(c, t, echo)
    echo(f"[bd_loads] ESL {len(loads)}개 하중({linfo['method']}), 비드 {len(params['beads'])} · 변수 {len(params['params'])}"
         + (f", 경계 경고 {res['n_warn']} · 정보 {res['n_info']}" if res else ""))
    c.progress(100)
    return {"files": ["prep/loads.npz", "prep/params.json", "prep/plan.json"] + (["prep/boundary.json"] if res else []),
            "warnings": warns, "info": info, "boundary": None if res is None else {"n_warn": res["n_warn"],
                                                                                 "n_info": res["n_info"]},
            "n_beads": len(params["beads"]), "n_params": len(params["params"])}


# ---------------------------------------------------------------- BD_MATRIX
def bd_matrix(spec: dict, echo=print) -> dict:
    c = Ctx(spec)
    rev = int(c.D["rev"])
    c.progress(0)
    t, _ = sc.load_base(c.p("prep"))
    sel_doc = _sel_prepare(c, t, echo) if c.scn == "select" else None
    tab = sel_doc["params"] if sel_doc else params_table(c)
    m = mx.generate(c.D["spec"], tab, c.cfg)
    want = c.D.get("matrix_sha256")
    if want and want != m["matrix_sha256"]:
        raise EslError("MATRIX_MISMATCH", f"워커 행렬 sha256 {m['matrix_sha256'][:12]}… ≠ API {str(want)[:12]}…")
    if _pos_u(c) is not None:                    # v0.24.9 PU §2.2: pos_u 블록 있는 스냅샷만(키 없음 = 옛 바이트) — sha 계산 뒤 키
        tt = {r["name"]: r.get("type") for r in tab}
        m["load_follow"] = tp.load_follow_effective(_lt_plan(c), any(tt.get(p["name"]) == "U"
                                                                     for p in m["spec"]["params"]))
    d = os.path.join("doe", str(rev))
    c.fresh(d)
    c.write_json(os.path.join(d, "matrix.json"), m)
    c.write_json(os.path.join(d, "cells.json"), mx.cells_doc(m))
    c.write_json(os.path.join(d, "thumb_options.json"), mx.thumb_options(c.cfg, t.frame, m["spec"], tab))
    for x in m["designs"]:
        c.write_json(os.path.join(d, "values", f"{x['id']}.json"), mx.values_doc(x["values"] if x["id"] != BASELINE
                                                                                 else {}))
    if sel_doc:
        c.write_json(os.path.join(d, SEL_REV_JSON), sel_doc["rev_doc"])
    opts = c.cfg["paicad"].get("options") or {}
    if opts:
        c.write_json(os.path.join("prep", "paicad_options.json"), opts)
    echo(f"[bd_matrix] rev {rev} {m['spec']['method']} 안 {m['n_designs']}(공칭 포함, 중복 제거 {m['dropped_duplicates']}) "
         f"sha {m['matrix_sha256'][:12]}…")
    c.progress(100)
    out = {"files": [f"{d}/matrix.json", f"{d}/cells.json", f"{d}/thumb_options.json"],
           "matrix_sha256": m["matrix_sha256"], "n_designs": m["n_designs"],
           "warnings": [f"{w['code']}: {w['name']}" for w in m["warnings"]]}
    if sel_doc:
        out.update(selection_sha256=sel_doc["rev_doc"]["selection_sha256"],
                   basis_sha256=sel_doc["rev_doc"]["basis_sha256"])
        out["files"].append(f"{d}/{SEL_REV_JSON}")
        out["warnings"] += sel_doc["warnings"]
        if sel_doc.get("range_guard"):           # v0.21.0 SH-18: 작업 결과 range_guard{…}(새 스냅샷만)
            out["range_guard"] = sel_doc["range_guard"]
        if sel_doc.get("info"):
            out["info"] = list(sel_doc["info"])
        bj = U.read_json(os.path.join(_sel_dir(c, sel_doc["rev_doc"]["selection_sha256"]), "basis.json"))
        if bj.get("graph_vars"):                 # v0.17.0 BG-D-24 사용자 범위 > 기본 범위 → BG_RAMP_SHORT(경고, 실행 계속)
            rs = _bgr().ramp_short(bj["graph_vars"], m["spec"]["params"], c.cfg)
            out["warnings"] += [_sel_warn_text(w) for w in rs]
    return out


# ---------------------------------------------------------------- BD_EVAL (안 1개)
def bd_eval(spec: dict, echo=print) -> dict:
    """안 1개 평가 → run/designs/<did>/{design.npz, result.json, done.json}. 베이스라인 실패 → BASELINE_FAILED."""
    c = Ctx(spec)
    did = str(c.D["design"])
    c.progress(0)
    t, bmeta = sc.load_base(c.p("prep"))
    inp = U.read_json(c.p("prep", "input.json"))
    values = _design_values(c, did)
    sha = design_sha(c, did)
    dd = design_dir(c, did)
    c.writer.makedirs(dd)
    prev = ev.reusable(dd, sha)
    st = xs = None
    if c.scn == "select" and did != BASELINE:    # v0.16.1 SR-D-13d: 재사용 전에 판정을 다시(규칙이 바뀌었을 수 있음)
        xs, st = _sel_design(c, t, did)
        if prev is not None and (st["state"] != "READY" or prev.get("status") not in ("OK", "FAILED_SOLVE")):
            prev = None                          # 지금 스킵 = 스킵 문서 새로, v0.16.0 SKIPPED_FIXED → 지금 READY(경고) = 해석
    if prev is not None:
        echo(f"[{did}] 이전 결과 재사용({prev['status']})")
        c.progress(100)
        return {"design": did, "status": prev["status"], "reused": True}
    if st is not None:
        if st["state"] != "READY":              # 뒤집힘·skip 정책 고정 침범·품질(미리보기와 같은 함수)
            doc = ev.result_doc(did, st["state"], values, mesh={"n_nodes": t.n_nodes, "n_elems": t.n_elems,
                                                                "quality": st["quality"],
                                                                "fixed_max_mm": st["fixed"]["max_mm"]},
                                code=st["code"], message=_sel_msg(st["code"]))
            U.write_json(c.writer.guard(os.path.join(dd, ev.RESULT_JSON)), doc)
            ev.write_done(dd, sha, st["state"], c.writer)
            echo(f"[{did}] {st['state']} {st['code']}")
            c.progress(100)
            return {"design": did, "status": st["state"], "reused": False, "code": st["code"]}
    pa = c.D.get("paicad")
    if pa is not None and not pa.get("ok", False) and did not in (BASELINE,):
        status = pa.get("status") or "FAILED_MORPH"
        doc = ev.result_doc(did, status, values, paicad={"code": pa.get("code"), "seconds": pa.get("seconds"),
                                                         "paicad_code": pa.get("paicad_code")},
                            code=pa.get("code"), message=pa.get("message"))
        U.write_json(c.writer.guard(os.path.join(dd, ev.RESULT_JSON)), doc)
        ev.write_done(dd, sha, status, c.writer)
        echo(f"[{did}] paicad {status} {pa.get('code') or ''}")
        return {"design": did, "status": status, "reused": False}
    status, code, msg, per, warns, mesh_info, solve = "OK", None, None, None, [], None, None
    try:
        if c.scn == "compare":
            mesh, sup, loads, mesh_info = _cmp_design_mesh(c, t, did)
        else:
            mesh, sup, loads, mesh_info = _design_mesh(c, t, did, inp, bmeta, fresh=True)
        c.progress(40)
        rkw = {}
        if _is_step_base(c):                     # v0.18.0 SG-D-20e umax·epsmax = 평가 영역(영역 = 전체면 인자 없음)
            from esl.doe import step_graph as sg
            reg = sg.load_region(c.p("prep"))
            if reg is not None:
                rkw["region"] = reg
        reg_e = (getattr(c, "_lt_last", None) or {}).get("region") if _lt_plan(c)["mask"] == "compare_region" \
            else rkw.get("region")                # 평가 영역: 계획 열 mask(④ = LT-8 영역, 그 밖 = ③ 영역 또는 없음)
        lf_on = _lf_mode(c) == "spatial"         # v0.24.9 PU §2: 하중 공간 고정(계획 열 load_follow 판정 값만 읽음)
        if lf_on:
            c._lf_ctx = _lf_prepare(c, t, bmeta, did, mesh, loads, reg_e)
            if did != BASELINE:
                loads = c._lf_ctx["loads"]
        if lf_on and did == BASELINE:            # PU-16: d000 = node 경로 1회(sm_ref·지그 맞춤 = 지금 그대로) → spatial 평가
            r = _lf_baseline(c, t, bmeta, did, mesh, sup, loads, reg_e, rkw, dd)
        elif _lt(c) is not None:                   # v0.20.0 LT-10·20: 주 방식 + 진단 풀이(인수분해 1회, 모든 모드)
            r = _lt_eval(c, t, did, mesh, sup, loads, reg_e, dd, _lt_h(c, bmeta, mesh))
        elif _sm(c) is not None:
            r = _ev(c, mesh, sup, loads, rkw.get("region"), six=did == BASELINE)
        else:
            r = ev.evaluate(mesh, sup, loads, c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"], **rkw)
        if lf_on and did == BASELINE:
            pass                                 # _lf_baseline 이 지표·지그까지 채움
        elif _sm(c) is not None:                 # v0.20.0 SM-1·6: 강성 지표(재풀이 없음) — per_esl 키 추가
            sm_w = (_lf_sm(c, mesh, reg_e, r) if lf_on      # PU §2.2 A0-2: spatial = 선형 보조 열 null·umax_def 만
                    else _sm_apply(c, t, did, mesh, loads, reg_e, _lt_h(c, bmeta, mesh), r))
            r["warnings"] = list(r["warnings"]) + sm_w
            if _jig(c) is not None:              # v0.23.0 지그 순위(esl_jig_rank.md §2): metric 과 무관하게 항상(Q-JIG-1)
                r["warnings"] = list(r["warnings"]) + _jig_apply(c, t, did, mesh, loads, reg_e, r)
            elif _jg_kind(c) == "grid":          # v0.24.8 JG §2.3: 다른 메시 계획 — 형상마다 격자 지그(지그 종류 값만 읽음)
                r["warnings"] = list(r["warnings"]) + _jg_apply(c, t, did, mesh, sup, loads, reg_e, r)
        for ns in NODAL_SOURCES:                  # v0.24.0 노드 힘 출처(경계력·내력) 사이드카(result.json 무영향 — esl_fint.md §5)
            if _ns_on(c, ns):                     # 계산 여부 = 설정 enabled ∧ 계획 열(_bf_on(c) 과 같은 규칙 — 출처 행마다)
                _ns_apply(c, ns, t, bmeta, did, mesh, sup, rkw.get("region"))
        per, warns, solve = r["per_esl"], r["warnings"], r["stats"]
        keep_mesh = (c.scn == "step" and did != BASELINE) or c.scn == "compare"
        ev.save_design(dd, mesh["node_id"], mesh["x0"], mesh if keep_mesh else None, c.writer)
    except EslError as exc:
        code, msg = exc.code, exc.message
        if exc.code in ("FAILED_MESH", "GMSH_UNAVAILABLE"):
            status = "FAILED_MESH"
        elif exc.code in FAILED_MORPH_CODES or exc.code in ("PAICAD_FAILED",):
            status = "FAILED_MORPH"
        else:
            status = "FAILED_SOLVE"
        if did == BASELINE:
            raise EslError("BASELINE_FAILED", f"베이스라인 평가 실패 {exc.code}: {exc.message}") from None
    paicad = None if pa is None else {"code": pa.get("code"), "seconds": pa.get("seconds")}
    mw = list((mesh_info or {}).get("morph_warnings") or [])
    if mw:                                       # v0.16.2 AD-D-8: 공통 코어 극단 요소(MORPH_EXTREME_ELEMENTS)도 result.json warnings
        warns = list(warns) + [_sel_warn_text(w) for w in mw]
    sw = list((st or {}).get("warnings") or [])
    if sw:                                       # v0.16.1 select 경고 안(SR-D-11): 문자열은 warnings, 원본 dict 는 select_warnings
        warns = list(warns) + [_sel_warn_text(w) for w in sw]
    doc = ev.result_doc(did, status, values, paicad=paicad, mesh=mesh_info, solve=solve, per_esl=per, warnings=warns,
                        code=code, message=msg)
    S_ = _sm(c)
    if S_ is not None and status == "OK":       # v0.20.0 §6 행 밖 sm{metric, lin_form, ref, disp, C_ref}
        p_ = _lt_plan(c)
        doc["sm"] = {"metric": S_["metric"], "lin_form": S_["lin_form"], "ref": p_["sm_ref"],
                     "disp": p_["sm_disp"][0 if did == BASELINE else 1], "C_ref": getattr(c, "_sm_cref", None)}
        if did == BASELINE and getattr(c, "_jig_status", None) is not None:   # v0.23.0 베이스라인만
            doc["sm"]["jig"] = dict(c._jig_status)
    if mw:
        doc["morph_warnings"] = mw
    if sw:
        doc["select_warnings"] = sw
        if any(w["code"] == "SELECT_FIXED_MOVED" for w in sw):  # 보고서 '체결 위치 어긋남' 원인 변수(상위 3)
            from esl.doe import bead_select as bsel
            L = _sel_loaded(c)
            det = bsel.fixed_violation_detail(np.asarray(t.mesh["x0"], dtype=np.float64), xs, L["fixed"], L["B"],
                                              values, float(bsel._cfg(c.cfg)["fixed_tol_mm"]), cap=0)
            doc["select_fixed_viol"] = {"n": det["n"], "max_mm": det["max_mm"], "bead_vars": det["bead_vars"][:3]}
    U.write_json(c.writer.guard(os.path.join(dd, ev.RESULT_JSON)), doc)
    ev.write_done(dd, sha, status, c.writer)
    tag = f"[{did} {_cmp_name(c, did)}]" if c.scn == "compare" else f"[{did}]"      # 이름은 로그 표시만
    if status == "OK":
        echo(f"{tag} solve {len(per)} ESL {solve['seconds']:.1f} s · C_max {doc['C_max']:.4g}")
    else:
        echo(f"{tag} {status} {code}: {msg}")
    c.progress(100)
    return {"design": did, "status": status, "reused": False, "code": code, "warnings": warns}


# ---------------------------------------------------------------- BD_POST
def bd_post(spec: dict, echo=print) -> dict:
    """순위·민감도 → post/, view3d(베이스라인 + 상위 k), 산출물 best/, report.html, 파일 정리 → post/result.json.
    v0.23.3: 스펙 doe.post_mode == "view3d" = 3D 다시 만들기(_post_view3d — 지그 3D·진단·하중 정의 보기만, 결과 파일 불변)."""
    c = Ctx(spec)
    if c.D.get("post_mode") == "view3d":
        return _post_view3d(c, echo)
    if c.D.get("post_mode") == "scene":                 # v0.25.1 씬 3D 보충(esl_view3d_scene_legend.md §2.5 — 새 파일만)
        return _post_scene(c, echo)
    if c.D.get("post_mode") in NODAL_BY_KEY:            # v0.24.0 노드 힘 출처 추가 계산(esl_bforce.md §6·esl_fint.md §5.2)
        return _post_nodal(c, NODAL_BY_KEY[c.D["post_mode"]], echo)
    if c.scn == "compare":
        return _cmp_post(c, echo)
    c.progress(0)
    t, bmeta = sc.load_base(c.p("prep"))
    inp = U.read_json(c.p("prep", "input.json"))
    m = _matrix(c)
    results, pv = _collect(c, m)
    noise = None
    npth = os.path.join(design_dir(c, NOISE), ev.RESULT_JSON)
    if c.scn == "step" and os.path.isfile(npth):
        nr = U.read_json(npth)
        b = next(r for r in results if r["id"] == BASELINE)
        if nr.get("status") == "OK" and b.get("status") == "OK":
            noise = abs(float(nr["C_max"]) / float(b["C_max"]) - 1.0)
    S_ = _sm_post(c)
    noise_r, nf_kw = noise, {}
    if S_ is not None and S_.get("grid_rank"):               # v0.24.8 JG §3: 격자 순위 noise_floor = max(ΔΠ_5, 하한, 메시 잡음 바닥)
        noise_r = c._jg_nf = _jg_nf(c, noise)
        nf_kw = _jg_nf_shapes(c, results)                    # fix JG-26: 기준과 메시가 다른 형상만 nf_d(형상 행 정보 경고 포함)
    lfp = _lf_post(c, m)                                     # v0.24.9 PU §2.3: spatial 스터디만(node = None — 바이트 불변)
    if lfp is not None:                                      # noise_floor = max(d000_shift_rel, noise_floor_min) (JG-15 장치)
        noise_r = max([float(x) for x in (noise_r, lfp["d000_shift_rel"], _lf(c)["noise_floor_min"]) if x is not None])
    res_rank, ls_w = _ls_rank_input(c, S_, results)          # v0.24.4 P3 load_source(없음 = results 그대로)
    R = rk.rank(res_rank, noise_floor=noise_r, tol=float(c.cfg["rank"]["ratio_tol"]), **nf_kw,
                **({"metric": S_["metric_effective"], "lin_form": S_["lin_form"],
                    "lin_valid": float(S_["lin_valid"])} if S_ else {}))
    labels = {e["id"]: e.get("label") or e["id"][:8] for e in c.D["entries"]}
    best_clean = _annotate(c, R, results, labels)
    _jg_rank_marks(c, R, S_["metric_effective"] if S_ else "solve", S_["lin_form"] if S_ else None)   # v0.25.2(새 스냅샷만)
    by = {x["id"]: x for x in R["ranking"]}
    for r in results:
        if r["id"] == BASELINE:
            r["score"] = 1.0
        elif r["id"] in by:
            r["score"] = by[r["id"]]["score"]
        p = os.path.join(design_dir(c, r["id"]), ev.RESULT_JSON)
        if os.path.isfile(p):
            U.write_json(c.writer.guard(p), r)
    sp = m["spec"]
    sens = _sens(c, m, results, {r["id"]: r.get("score") for r in results})
    c.progress(20)
    c.writer.makedirs(c.p("post"))
    names = [p["name"] for p in sp["params"]]
    L = _lt(c)
    lt_res = lt_cols = lt_diag = None
    lt_w: list = []
    if L is not None:                            # v0.20.0 LT-13·20 진단 모음·요약·CSV 끝 열(모든 모드)
        try:
            lt_res, lt_cols, lt_diag, lt_w = _lt_post(c, R, results)
        except (EslError, OSError, ValueError, KeyError) as exc:
            lt_w = [_cmp_text("LT_DIAG_SKIPPED", stage="post", err=getattr(exc, "code", type(exc).__name__))]
            lt_res, lt_cols = {**tp.public(L), "summary": [], "warnings_n": 1}, {}
    jblk, jig_w = _jig_post(c, S_, labels)       # v0.23.0 지그 블록·경고(스냅샷에 rank.jig 있을 때만)
    with open(c.writer.guard(c.p("post", "ranking.csv")), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_ranking_csv(R, res_rank, names, [e["id"] for e in c.D["entries"]], lt_cols,
                              smm.metric_key(S_["metric_effective"], S_["lin_form"]) if S_ else None,
                              _jig_csv_arg(c, jblk), ref_col="counts" in R))
    c.write_json(os.path.join("post", "designs.json"), {"designs": [{"id": r["id"], "status": r["status"],
                                                                    "code": r.get("code"), "score": r.get("score")}
                                                                   for r in results]})
    warns = [w["code"] for w in R["warnings"]] + lt_w + _sm_post_warn(S_) + jig_w + ls_w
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
    v3_jig, vjw = _jig_view3d(c, t, results, [BASELINE] + top)     # v0.23.2 지그 응답 3D(지그 계산된 스냅샷만 — 그 밖 바이트 동일)
    warns += vjw
    _jig_extras(c, t, m, results, noise, S_, shown=[BASELINE] + top, v3_jig=None, source="bd_post",
                echo=echo)                       # v0.23.3 사이드카(새 파일만) · v0.24.6 지그 변위·스프링 3D 도 사이드카에만(result.json 불변)
    for ns in NODAL_SOURCES:                     # v0.24.0 노드 힘 출처 사이드카(새 파일만 — 결과·순위 무영향)
        try:
            _ns_post(c, ns, t, bmeta, m, results, noise, S_, shown=[BASELINE] + top, source="bd_post", echo=echo)
        except Exception as exc:                 # noqa: BLE001
            echo(f"[bd_post] {ns['name']} 생략: {getattr(exc, 'code', type(exc).__name__)}")
    _scn_finish(c)                               # v0.25.1 씬 3D 묶음 마무리(새 파일만 — 결과·순위 무영향)
    c.progress(60)
    keep_k = int(c.cfg["paicad"]["keep_files_top"])
    order_, best_ref = rk.best_order(R["ranking"])         # 통합 INT-10: 최적 = 참고(jig_ref) 아닌 최상위(jig_ref 없으면 순위 순 그대로)
    best_ids = order_[:max(1, min(k, keep_k))]
    if best_ref:
        warns.append("BEST_IS_REF: " + _msg_fmt("BEST_IS_REF", did=best_ids[0]))
    best_files = {}
    for did in best_ids:
        best_files[did] = _best(c, did, by[did]["values"], warns)
    c.progress(85)
    bfile = c.p("prep", "boundary.json")
    boundary = U.read_json(bfile) if os.path.isfile(bfile) else None
    inline = len(R["ranking"]) * len(R["esl_order"]) <= int(c.cfg["rank"]["per_esl_inline_max"])
    c.write_json(os.path.join("post", "per_esl.json"),
                 {"esl": [{"entry_id": e, "label": labels.get(e, e[:8])} for e in R["esl_order"]],
                  "ratio_tol": R["ratio_tol"], "designs": {x["id"]: x["per_esl"] for x in R["ranking"]}})
    out = {"C_ref": R["C_ref"], "baseline": R["baseline"], "n_ok": R["n_ok"], "n_skipped": R["n_skipped"],
           "n_failed": R["n_failed"],
           # ESL별 개선 지표(§11.4): per_esl 은 안 수 × ESL 수 ≤ rank.per_esl_inline_max 일 때만 행에, 전부는 post/per_esl.json
           "ranking": [{kk: v for kk, v in x.items() if kk != "C" and (kk != "per_esl" or inline)} for x in R["ranking"]],
           "per_esl_inline": inline, "ratio_tol": R["ratio_tol"],
           "esl": [{"entry_id": e, "label": labels.get(e, e[:8])} for e in R["esl_order"]],
           "sensitivity": None if sens.get("null") else sens, "sensitivity_reason": sens.get("reason"),
           "boundary_warnings_n": 0 if boundary is None else int(boundary.get("n_warn") or 0),
           "view3d": v3, "best": None if not best_ids else {"id": best_ids[0], "files": best_files[best_ids[0]]},
           "best_all": [{"id": i, "files": best_files[i]} for i in best_ids], "noise_floor": noise_r,
           "matrix_sha256": m["matrix_sha256"], "warnings": warns, **_jg_out_counts(R)}
    if lfp is not None:                          # v0.24.9 PU §2.3 결과 load_follow{…} + 정보 2줄(LOAD_FOLLOW_SPATIAL·PU_LIN_SKIPPED)
        out["load_follow"] = lfp
        warns.append("LOAD_FOLLOW_SPATIAL: " + _msg_fmt("LOAD_FOLLOW_SPATIAL", cell_mm=f"{lfp['cell_mm']:g}"))
        warns.append("PU_LIN_SKIPPED: " + _msg_fmt("PU_LIN_SKIPPED"))
    if any(_bgr().VB_NAME_RE.match(str(p_.get("name", ""))) for p_ in ((m.get("spec") or {}).get("params") or [])):
        warns.append("VB_VERIFY_HINT: " + _msg_fmt("VB_VERIFY_HINT"))   # v0.25.0 VB §10: 가상 비드 변수(A<n>_A)가 있는 행렬만
    evs = _ev_summary(c, t)                      # v0.24.0 평가 영역 요약(새 스냅샷만 — 옛 결과 키 없음)
    if evs is not None:
        out["eval_region"] = evs
        if evs["n_nodes"] == 0:                  # 빈 영역 = 전 노드로 계산(umax_in) + 경고 1개
            warns.append("RANK_EVAL_EMPTY: 평가 영역(rank.eval_region)에 노드가 없어 대상 파트 전체로 umax(평가 영역)을 계산")
    if v3_jig:
        out.update(v3_jig)
    mqb = None
    if c.scn == "select":
        out["summary"] = {"best_clean": best_clean}
        mqb = _sel_mq_base(c, inp)               # v0.21.0 SH-23(계획 열 bs_mq = base, ③ 새 스냅샷만): 모든 안이 같은 메시 → 결과 경고 1건
        if mqb is not None:
            out["summary"]["mesh_quality"] = mqb["summary"]
            if mqb["warning"] is not None:
                warns.append(mqb["warning"]["message"])
                out["warnings"] = [mqb["warning"] if w is mqb["warning"]["message"] else w for w in warns]
    ms = load_method_sources()
    pjson = c.p("prep", "plan.json")
    cnt = {"ok": 0, "collision": 0, "fixed": 0, "geom": 0}
    if c.scn == "select":
        cnt["mesh"] = 0                          # v0.15.0 select: 품질 실패(FAILED_MESH) 셀
    for r in pv.values():
        key = {"READY": "ok", "SKIPPED_COLLISION": "collision", "SKIPPED_FIXED": "fixed", "SKIPPED_GEOM": "geom",
               "FAILED_MESH": "mesh" if c.scn == "select" else None}.get(r["state"])
        if key:
            cnt[key] += 1
    ctx = {"study": {"id": c.D.get("id"), "title": c.D.get("title"), "scenario": c.scn,
                     "created_at": c.D.get("created_at"), "entry_ids": [e["id"] for e in c.D["entries"]]},
           "inputs": {"step": None if inp.get("step") is None else {"file_name": os.path.basename(inp["step"]["rel"]),
                                                                    "sha256": inp["step"]["sha256"]},
                      "mesh": inp.get("mesh"), "part_title": inp.get("part_title"), "inch": c.D.get("inch"),
                      **({"select_base": inp["select_base"]} if inp.get("select_base") in ("mesh", "step") else {}),
                      "props": bmeta.get("props"), "mesh_size_mm": bmeta.get("h"),
                      "entries": [{"entry_id": e["id"], "label": e.get("label"), "case": e.get("case")}
                                  for e in c.D["entries"]]},
           "versions": {"paicad": c.D.get("paicad_version"), "gmsh": bmeta.get("gmsh_version")},
           "params": params_table(c), "spec": sp, "matrix_sha256": m["matrix_sha256"], "n_designs": m["n_designs"],
           "dropped_duplicates": m.get("dropped_duplicates"), "preview": {"counts": cnt, "cells": list(pv.values())},
           "result": {**R, "sensitivity": sens}, "boundary": boundary,
           "plan": U.read_json(pjson) if os.path.isfile(pjson) else None,
           "best": None if not best_ids else {"id": best_ids[0], "values": by[best_ids[0]]["values"],
                                              "files": best_files[best_ids[0]]},
           "sources": ms, "ranking_rows": c.cfg["limits"]["ranking_report_rows"], "esl": out["esl"]}
    if c.scn == "select":
        ctx["selection"] = _sel_report(c, results)
        ctx["selection"]["best_clean"] = best_clean
        if mqb is not None:                      # v0.21.0 SH-24 보고서 한계 절 1줄 자료(③ 새 스냅샷만)
            ctx["mesh_quality"] = {"scope": "base", **mqb["summary"]}
    if S_ is not None:                           # v0.20.0 SM-7 보고서 강성 지표 절·한계 안내, §6 최상위 metric·lin_form
        ctx["stiffness"] = dict(S_)
        out.update(metric=R.get("metric"), lin_form=R.get("lin_form"), C_ref_solve=R.get("C_ref_solve"),
                   metric_effective=S_["metric_effective"], cross_mesh=S_["cross_mesh"],
                   **({"n_fallback": R["n_fallback"]} if "n_fallback" in R else {}))
        if S_.get("load_source") is not None:    # v0.24.4 P3(새 스냅샷만): 고른 출처·기본 지표
            out.update(load_source=S_["load_source"], metric_default=S_["metric_default"])
    if L is not None:
        out["load_transfer"] = lt_res
        ctx["load_transfer"] = {"result": lt_res, "diag": lt_diag}
        if lt_diag is not None:
            c.write_json(os.path.join("post", LT_DIAG_JSON), U.jsonable(lt_diag))
    if jblk is not None:                         # v0.23.0 D-JIG-12: result.json 최상위 jig{DoeJigOut}, 보고서 1줄 자료
        out["jig"] = jblk
        ctx["jig"] = jblk
    ov = _other_view(c, R, S_["metric_effective"] if S_ else "solve")    # v0.25.2 §4.2(주 순위 빈 때만 — 그 밖 보고서 불변)
    if ov is not None:
        ctx["other_view"] = ov
    from esl.doe import report_doe
    report_doe.write(c.writer.guard(c.p("report.html")), ctx)
    freed = _cleanup(c, {BASELINE, NOISE} | set(x["id"] for x in R["ranking"][:keep_k]))
    out["cleanup_bytes"] = freed
    if _jg_kind(c) == "grid":                    # v0.24.8: JIG_GRID_* 결과 경고 = {code, message(+ 필드)}
        out["warnings"] = _jg_warn_rows(c, out["warnings"])
    c.write_json(os.path.join("post", "result.json"), out)
    echo(f"[bd_post] 성공 {R['n_ok']} · 최적 {best_ids[0] if best_ids else '-'}"
         + (f" score {R['ranking'][0]['score']:.4f}" if R["ranking"] else "") + f" · 정리 {freed} B")
    c.progress(100)
    return {"files": ["post/result.json", "post/ranking.csv", "post/designs.json", "post/per_esl.json", "report.html"],
            "warnings": warns,
            "result": out}


__all__ = ["STAGES", "run_stage", "bd_input", "bd_mesh0", "bd_loads", "bd_matrix", "bd_eval", "bd_post",
           "bd_select_grid", "SKIPPED", "FAILED"]
