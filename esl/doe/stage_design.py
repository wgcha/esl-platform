"""강성 스터디 단계 — 안 1개의 메시와 입력 해시: 안·형상 메시 얻기, 이어하기 판정용 input_sha256(design_sha), 3D 입력.
층: 아래(쓰는 것) = stage_common·stage_load·stage_stiffness·stage_jig·stage_sources·stage_select·stage_jig_grid.
위(쓰는 곳) = stage_scene·stage_jig_view·stage_mesh·stage_post·stage_compare_post·진입점 stages.
계약: esl_bead_doe.md §4(BD-D-16), esl_compare_mesh_options.md, esl_step_graph.md, esl_jig_grid_map.md.
"""
from __future__ import annotations

import os

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import mesh_gmsh as mg
from esl.doe import nodes as nd
from esl.doe import paicad_io as pio
from esl.doe import scenario as sc
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import (
    BASELINE, Ctx, _cmp_by, _cmp_doc, _cmp_mesh_dir, _cmp_mode, _design_values, _is_step_base, _lf, _lf_mode, _lt,
    _lt_plan, _sel_rev_doc, design_dir)
from esl.doe.stage_jig import _jig
from esl.doe.stage_jig_grid import _jg_cfg_hash
from esl.doe.stage_load import _lt_design, _lt_h, _lt_target_loads
from esl.doe.stage_select import _sel_design
from esl.doe.stage_sources import _jg_kind
from esl.doe.stage_stiffness import SM_SCHEMA, _sm
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- BD_EVAL (안 1개)
def _cfg_hash(c: Ctx) -> str:
    keep = {"solver": c.solver_cfg(), "mesh": c.cfg["mesh"], "solve": c.cfg["solve"], "grid": c.ocfg["grid"],
            "mapping": c.mapping_opts(), "paicad_options": c.cfg["paicad"].get("options") or {}}
    if c.scn != "compare" and _lt(c) is not None:   # v0.20.0 하중 전달 스냅샷만(legacy 해시 불변 — ①②③ select 포함)
        keep["load_transfer"] = ev.config_hash(tp.hash_view(_lt(c)))
    if c.scn != "compare" and _sm(c) is not None:   # v0.20.0 SM-6 강성 지표 스키마(스냅샷에 키 있을 때만, metric 은 해시 밖)
        keep["stiffness"] = SM_SCHEMA
    if c.scn != "compare" and _jig(c) is not None:   # v0.23.0 JIG-11: 스냅샷에 rank.jig 가 있을 때만(legacy 해시 불변, 임계값 3개 제외)
        from esl.doe import jig as jg
        keep["jig"] = ev.config_hash(jg.hash_view(_jig(c)))
    if _jg_kind(c) == "grid":                    # v0.24.8 JG §7.2: 격자 지그 스냅샷만(compare 포함 — _cmp_sha 의 cfg; 옛·base = 키 없음)
        keep["jig_grid"] = _jg_cfg_hash(c)
    if _lf_mode(c) == "spatial":                 # v0.24.9 PU §2.2: 하중 공간 고정 스터디만(node = 키 없음 — 해시 불변)
        keep["load_follow"] = {"schema": 1, "cell_mm": _lf(c)["cell_mm"]}
    if c.scn == "select":                       # 판정 설정도 이어하기 키에(select 만 — ①②③④ 해시 불변)
        from esl.doe import bead_select as bsel  # v0.16.1 새 키는 기본값이면 빠짐(SR-D-13b — v0.16.0 해시 그대로)
        keep.update(select=bsel.select_hash_view(c.cfg["select"], step=_is_step_base(c)),
                    quality=c.cfg["compare"]["quality"])
    return ev.config_hash(keep)


def design_sha(c: Ctx, did: str) -> str:
    """BD-D-16 안 input_sha256(bd_eval 이 done.json 에 쓰는 값 — 워커 이어하기도 같은 함수). ④ = 형상 기준
    (STEP sha, 형상 메시 sha, 기준 frame sha, 물성·프로필·설정 해시)."""
    if c.scn == "compare":
        return _cmp_sha(c, did)
    bmeta = U.read_json(c.p("prep", "base.json"))
    inp = U.read_json(c.p("prep", "input.json"))
    if c.scn == "select":                       # BS-D-13: paicad 자리 = 선택 sha + 기저 sha
        r = _sel_rev_doc(c)
        return ev.input_sha256(_design_values(c, did), bmeta["mesh_sha256"], (inp.get("loads") or {}).get("sha256"),
                               _cfg_hash(c), f"select:{r['selection_sha256']}:{r['basis_sha256']}")
    return ev.input_sha256(_design_values(c, did), bmeta["mesh_sha256"], (inp.get("loads") or {}).get("sha256"),
                           _cfg_hash(c), c.D.get("paicad_version"))


def _design_mesh(c: Ctx, t, did: str, inp: dict, bmeta: dict, *, fresh: bool) -> tuple[dict, list, list, dict]:
    """(안 mesh(x0 = 안 좌표), supports, loads, mesh 정보)."""
    dd = design_dir(c, did)
    if did == BASELINE:
        _, loads = sc.load_loads(c.p("prep"))
        return dict(t.mesh), list(t.supports), loads, {"n_nodes": t.n_nodes, "n_elems": t.n_elems}
    if c.scn == "select":
        x, st = _sel_design(c, t, did)
        m = dict(t.mesh)
        m["x0"] = x
        _, loads = sc.load_loads(c.p("prep"))
        return m, list(t.supports), loads, {"n_nodes": t.n_nodes, "n_elems": t.n_elems, "quality": st["quality"],
                                            "fixed_max_mm": st["fixed"]["max_mm"]}
    if c.scn in ("same", "mesh"):
        pd = os.path.join(dd, "paicad")
        rels, _ = pio.run_out_files(os.path.join(pd, "check"), c.max_mb)
        moved = pio.morph_moved(os.path.join(pd, "morph"), c.max_mb)
        x, ninfo = nd.morphed_coords(os.path.join(pd, "out_files"), rels, t.mesh["node_id"], t.mesh["x0"],
                                     expected_moved=moved, max_line=c.max_line())
        m = dict(t.mesh)
        m["x0"] = x
        _, loads = sc.load_loads(c.p("prep"))
        info = {"n_nodes": t.n_nodes, "n_elems": t.n_elems, **ninfo}
        from esl.morph import core as mcore           # SR-D-44 자동 탐지 기본 모핑(paicad 안 좌표)도 공통 모핑 코어 사후 점검
        sq = c.cfg["select"]["quality"]                # (극단 요소 — 해당 없으면 키 없음: 기존 결과 바이트 불변)
        mw = mcore.post_morph_warnings(t.mesh, t.mesh["x0"], x, sq, flip_deg=float(sq["flip_deg"]))
        if mw:
            info["morph_warnings"] = mw
        return m, list(t.supports), loads, info
    # SR-D-44·BG-D-45(③ STEP 모핑): 새 ③ = select_base step 으로 해소(v0.18.0 esl_step_graph.md — 위 select 분기, 기준 메시
    # 기저 모핑). 아래는 legacy scenario step(paicad update → 안 BREP 재메시) 그대로.
    # ③: 안 BREP → gmsh(베이스라인과 같은 h·옵션) → frame 고정 매핑
    brep = os.path.join(dd, "update", pio.SAMPLE_BREP)
    if not os.path.isfile(brep):
        raise EslError("FAILED_MESH", "안 sample.brep 가 없음(paicad update 결과)")
    md = os.path.join(dd, "mesh")
    if fresh:
        c.writer.fresh_dir(md, c.out)
    mesh, meta = mg.run_isolated(brep, md, float(bmeta["h"]), c.cfg, bmeta["props"], opt_cfg=c.ocfg,
                                 normal_ref=t.frame["n"])
    dt = sc.design_target(mesh, t.frame)
    if _lt(c) is not None:                       # v0.20.0 ③ 계획 per_target: A → 안 메시
        loads = _lt_target_loads(c, did, dt, None, _lt_h(c, bmeta, dt.mesh))
    else:
        loads, _ = sc.entry_loads(dt, c.entries(raw=False), c.mapping_opts())
    return dt.mesh, list(dt.supports), loads, {"n_nodes": meta["n_nodes"], "n_elems": meta["n_elems"],
                                                "quad_frac": meta["quad_frac"], "quality": meta["quality"],
                                                "seconds": meta.get("seconds")}


# ---------------------------------------------------------------- BD_POST
def _view3d_input(c: Ctx, t, bmeta, did: str, inp: dict) -> tuple[dict, list, list]:
    """전 노드 3D 의 (안 mesh, 지지, 하중 [(entry_id, F)]) — 실행과 같은 함수(모드 분기는 v0.25.0 ``_view3d`` 그대로)."""
    dd = design_dir(c, did)
    if did == BASELINE and c.scn != "compare":
        mesh, sup = dict(t.mesh), list(t.supports)
        _, loads = sc.load_loads(c.p("prep"))
    else:
        dz = ev.load_design(dd) if not (c.scn == "compare" and _lt(c) is not None) else None
        if dz is None:                           # v0.20.0 LT-1: 실행과 같은 함수(하중·지지 바이트 같음)
            mesh, sup, loads, _ = _cmp_design_mesh(c, t, did)
        elif c.scn in ("step", "compare"):
            mesh = {"node_id": dz["node_id"], "x0": dz["x"], "conn": dz["conn"], "elem_type": dz["type"],
                    "elem_pid": dz["pid"], "elem_id": np.arange(1, dz["conn"].shape[0] + 1, dtype=np.int64)}
            ne = mesh["conn"].shape[0]
            pr = bmeta["props"]
            mesh.update(thickness=np.full(ne, float(pr["t"])), E=np.full(ne, float(pr["E"])),
                        nu=np.full(ne, float(pr["nu"])))
            dt = sc.design_target(mesh, t.frame)
            mesh, sup = dt.mesh, list(dt.supports)
            if _lt(c) is not None:               # v0.20.0 ③ 실행과 같은 공용 실행기
                loads = _lt_target_loads(c, did, dt, None, _lt_h(c, bmeta, dt.mesh))
            else:
                loads, _ = sc.entry_loads(dt, c.entries(raw=False), c.mapping_opts())
        else:
            mesh = dict(t.mesh)
            mesh["x0"] = dz["x"]
            sup = list(t.supports)
            _, loads = sc.load_loads(c.p("prep"))
    return mesh, sup, loads


# ---------------------------------------------------------------- v0.16.0 메시 방식(esl_compare_mesh_options.md §4A·§7)
# v0.16.1 compare.defeature 새 키(defeature 단계에서만 읽음) — base.json profile·profile_sha256 에서 값과 무관하게 뺌(SR-D-21b)
DEFEAT_NEW_KEYS_V0161 = ("kinds", "hole_max_d_mm", "slot_max_w_mm", "slot_max_l_mm", "flange_max_h_mm", "fillet_max_r_mm",
                         "narrow_w_factor", "feature_max_mm", "plane_tol_mm", "compound", "region_pad_factor",
                         "max_features", "list_max")
REFINE_NEW_KEYS_V0163 = ("stage_share", "min_attempt_s")   # C2-D-29 — 이어하기 해시에서 뺌(시간 배분만 바꿈)


def _cmp_sha(c: Ctx, did: str) -> str:
    """④ input_sha256 = (STEP sha, 형상 메시 sha, 기준 frame sha, 물성·메시 프로필·설정 해시) — 같으면 재사용."""
    bmeta = U.read_json(c.p("prep", "base.json"))
    sh = _cmp_by(c).get(did) or {}
    mesh_sha = bmeta["mesh_sha256"] if did == BASELINE else U.sha256_file(os.path.join(_cmp_mesh_dir(c, did), mg.MESH_NPZ))
    keep = {"cfg": _cfg_hash(c), "props": bmeta.get("props"), "profile": bmeta.get("profile"),
            "step": sh.get("sha256"), "source": sh.get("source")}
    mode = str(c.D.get("mesh_mode") or "cad")
    if mode != "cad":                       # C2-D-15·25: mode ≠ cad 일 때만(v0.15.x·cad 스터디 해시 불변)
        cc = c.cfg.get("compare") or {}
        keep["mesh_mode"] = mode
        keep["remesh"] = ev.config_hash(_remesh_hash_view(cc.get("remesh") or {}))
        keep["ladder"] = list(_cmp_mode(c)[1])
        keep["refine"] = ev.config_hash({k: v for k, v in (cc.get("refine") or {}).items()
                                         if k not in REFINE_NEW_KEYS_V0163})   # v0.16.3 시간 몫 키 제외(메시 결과와 무관)
    if sh.get("source") == "mesh":          # 메시 형상 = (주·include sha256 목록, part_id, mesh_input 설정 해시)
        from esl.doe import mesh_input as mi
        keep["mesh_files"] = [f.get("sha256") for f in sh.get("files") or []]
        keep["part_id"] = sh.get("part_id")
        keep["mesh_input"] = ev.config_hash(mi.hash_view(c.cfg))      # v0.16.1: diag 절 제외(SR-D-24)
    L = _lt(c)
    if L is not None:                       # v0.20.0 LT-12: 스냅샷에 load_transfer 가 있을 때만(diag 제외 — legacy 해시 불변)
        keep["load_transfer"] = ev.config_hash(tp.hash_view(L))
    if _sm(c) is not None:                  # v0.20.0 SM-6(스냅샷 doe.rank 있을 때만 — metric 은 해시 밖)
        keep["stiffness"] = SM_SCHEMA
    if _cmp_row_method(c, did) == "defeature":   # v0.16.1 SR-D-21b: defeature 형상만 설정 해시(기준 d000 포함)
        df = (c.cfg.get("compare") or {}).get("defeature") or {}
        keep["defeature_cfg"] = ev.config_hash({k: df.get(k) for k in DEFEAT_NEW_KEYS_V0161 + ("min_bead_height_mm",)})
    cfg = ev.config_hash(keep)
    return ev.input_sha256({}, mesh_sha, ev.config_hash(bmeta["frame"]), cfg, None)


REMESH_HASH_SKIP_V0161 = ("warn_rel_cad",)    # remesh.fidelity 의 경고 전용 새 키(SR-D-27) — 메시와 무관해 해시에서 항상 제외


def _remesh_hash_view(rm: dict) -> dict:
    """keep["remesh"] 해시용 사본: fidelity 의 경고 전용 v0.16.1 키를 뺌 → v0.16.0 스냅샷·cad 형상 해시 불변(SR-D-27)."""
    out = dict(rm)
    if isinstance(out.get("fidelity"), dict):
        out["fidelity"] = {k: v for k, v in out["fidelity"].items() if k not in REMESH_HASH_SKIP_V0161}
    return out


def _cmp_row_method(c: Ctx, did: str) -> str | None:
    """prep/compare.json 형상 행의 mesh_method(없으면 None)."""
    try:
        return next((x.get("mesh_method") for x in _cmp_doc(c)["shapes"] if x.get("id") == did), None)
    except (OSError, ValueError, KeyError):
        return None


def _cmp_design_mesh(c: Ctx, t, did: str) -> tuple[dict, list, list, dict]:
    """④ 형상(기준 d000 포함 같은 규칙): 메시 → compare_target(frame 고정·auto_supports) → 셀 매핑 하중.
    v0.20.0 load_transfer 스냅샷 = 영역·이전 지지·``load_transfer.shape_loads``(실행·view3d·이어하기 같은 함수)."""
    if _lt(c) is not None:
        tgt, _reg, loads, _info = _lt_design(c, t, did)
        et = np.asarray(tgt.mesh["elem_type"]).astype(int)
        return tgt.mesh, list(tgt.supports), loads, {"n_nodes": tgt.n_nodes, "n_elems": tgt.n_elems,
                                                     "quad_frac": float(np.sum(et == 4)) / max(et.size, 1)}
    mesh = dict(t.mesh) if did == BASELINE else mg.load_mesh(_cmp_mesh_dir(c, did))
    dt = sc.compare_target(mesh, t.frame)
    loads, _ = sc.entry_loads(dt, c.entries(raw=False), c.mapping_opts())
    et = np.asarray(dt.mesh["elem_type"]).astype(int)
    return dt.mesh, list(dt.supports), loads, {"n_nodes": dt.n_nodes, "n_elems": dt.n_elems,
                                               "quad_frac": float(np.sum(et == 4)) / max(et.size, 1)}


# ---------------------------------------------------------------- v0.24.8 격자 지그(esl_jig_grid_map.md — 순수 모듈 esl.mech.grid_map,
# 계획 열 jig_fix grid·jig_ctx shape). 다른 메시 계획(④·옛 ③)에서 Case 지그(04_esl 맞춤 하중·tie·g·스프링 k)를 cell_mm 공통 격자로 형상마다
# 사상해 지그 변위·스프링 방식으로 푼다. 호출부는 지그 종류 값(_jg_kind = tp.jig_kind)만 읽는다 — 시나리오 이름 분기 없음.
def _jg_mesh_of(c: Ctx, t, did: str) -> tuple[dict, list, object]:
    """3D·다시 만들기의 형상 메시·지지·영역 = 그 모드 실행 함수(_view3d 선례 — 계획 열 dst): shape(④) = _cmp_design_mesh(+ LT-8 영역),
    design(옛 ③) = 저장 안 메시(d000 = 기준 메시)."""
    if _lt_plan(c)["dst"] == "shape":
        mesh, sup, _l, _i = _cmp_design_mesh(c, t, did)
        reg = (getattr(c, "_lt_last", None) or {}).get("region") if _lt_plan(c)["mask"] == "compare_region" else None
        return mesh, sup, reg
    if did == BASELINE:
        return dict(t.mesh), list(t.supports), None
    dz = ev.load_design(design_dir(c, did))
    pr = U.read_json(c.p("prep", "base.json"))["props"]
    ne = dz["conn"].shape[0]
    mesh = {"node_id": dz["node_id"], "x0": dz["x"], "conn": dz["conn"], "elem_type": dz["type"], "elem_pid": dz["pid"],
            "elem_id": np.arange(1, ne + 1, dtype=np.int64), "thickness": np.full(ne, float(pr["t"])),
            "E": np.full(ne, float(pr["E"])), "nu": np.full(ne, float(pr["nu"]))}
    dt = sc.design_target(mesh, t.frame)
    return dt.mesh, list(dt.supports), None
