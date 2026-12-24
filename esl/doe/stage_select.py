"""강성 스터디 단계 — 비드 선택 결과의 사용: 선택 문서 읽기·해시, 안 설계 벡터, 격자 미리보기(BD_GRID), 최적안 rad 파일, 보고서 자료.
층: 아래(쓰는 것) = stage_common.
위(쓰는 곳) = stage_select_prep·stage_design·stage_post·진입점 stages.
계약: esl_bead_select.md §8, esl_beadgraph.md, esl_virtual_bead.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import nodes as nd
from esl.doe import paicad_io as pio
from esl.doe import scenario as sc
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import (
    BASELINE, Ctx, _bgr, _bs, _design_values, _ds, _has_vb, _is_step_base, _matrix, _pos_u, _sel_dir, _sel_rev_doc,
    _sel_text, _shape, _vb, _vbm, design_dir, select_base)
from esl.errors import EslError
from esl.fsutil import atomic_replace
from esl.library import _util as U


# ---------------------------------------------------------------- v0.15.0 비드 직접 선택 select (esl_bead_select.md §8)
# 폴더: prep/{base_mesh.npz, base.json, input.json(STEP 없음), fixed/(워커 fixed-scan, 없을 수 있음), loads.npz, params.json(빈 표),
# plan.json, select/{part.glb, select.bin, select_manifest.json}} · select/<sel_sha12>/{derived.json, derived.npz, basis.npz,
# basis.json, params.json} · doe/<rev>/{matrix.json, …, selection.json, grid/{grid_manifest.json, cells/<id>/thumb.png}} ·
# run/designs/<did>/ · best/<did>/{values.json, selection.json, include/<rel>(/NODE 좌표만 교체), ch_r.rad, ch_r.fem}.
# 코어는 paicad 를 쓰지 않는다(BS-D-15). 선택(SelectionIn)은 spec doe.selection = {rev, sha256, input} 로 받는다.
def _rg_info_texts(ws: list) -> list[str]:
    """코어 정보(``bead_graph.guard_info``·guard_selection 의 D.warnings — RG_BUDGET·RG_COMBO_SKIPPED) → 'CODE: 문구'."""
    return [_sel_text(w["code"], **{k: v for k, v in w.items() if k not in ("code", "level")}) for w in ws]


# ====================================================================== v0.24.9 PU — 위치 변수 U(esl_bead_pos_u.md)
def _prep_rg_sha(c: Ctx) -> str | None:
    """prep/select/range_guard.json 바이트 sha256(없으면 None) — select 기저 재사용 판정(v0.21.0)."""
    p = c.p("prep", "select", _bgr().RANGE_GUARD_JSON)
    return U.sha256_file(p) if os.path.isfile(p) else None


def _sel_guard_selection(c: Ctx, t, D, B, echo) -> dict:
    """v0.21.0 SH-13 BD_MATRIX 보충: (1) 그래프 변수 중 준비 표에 없는 것(guard.state unchecked)만 + 선택 전체 조합을 같은 코어 함수
    (``bead_graph.guard_selection`` — 규칙 = derive 가 D 에 둔 shape_rules)로 점검 → D 의 기본 범위에 반영(다음 행렬부터 보임 —
    이번 행렬은 sha 고정), (2) elems 변수는 ``range_check(only=elems)``(SR-D-33 경고만, 범위 불변). 점검 중 예외가 나면 정보
    RG_FAILED{code} 로 남기고 전부 unchecked 로 진행. 반환 {rc_w, doc|None, info[], seconds}."""
    from esl.doe import bead_select as bsel
    rows = bsel.params_table(D, c.cfg)
    graph_names = [r["name"] for r in rows if "guard" in r]
    elem_names = [r["name"] for r in rows if "guard" not in r]
    unchecked = sorted(r["name"] for r in rows if (r.get("guard") or {}).get("state") == "unchecked")
    doc, info = None, []
    t0 = time.monotonic()
    if graph_names:
        n0 = len(D.warnings)
        try:
            doc = _bgr().guard_selection(t.mesh, D, B, c.cfg, only=unchecked)
        except Exception as exc:                  # noqa: BLE001 - 계산 실패가 행렬을 막지 않음(SH-17)
            code = str(exc.code) if isinstance(exc, EslError) else type(exc).__name__
            echo(f"[bd_matrix] 변수 범위 품질 점검 실패({code}: {str(exc)[:200]}) — 범위 축소 없이 진행")
            info.append(_sel_text("RG_FAILED", code=code))
        info += _rg_info_texts([w for w in D.warnings[n0:] if isinstance(w, dict) and
                                w.get("code") in ("RG_BUDGET", "RG_COMBO_SKIPPED")])
    if doc is not None:
        k = _bgr().guard_result(doc)
        echo(f"[bd_matrix] 변수 범위 품질 점검(보충 {len(unchecked)}개): 줄임 {k['limited']} · 막힘 {k['blocked']} · 조합 "
             f"{k['combos']} · 시험 모핑 {k['evals']}회")
    rc_w = bsel.range_check(t.mesh, D, B, c.cfg, only=elem_names)   # elems 변수만(SR-D-33 경고 — 범위 불변)
    return {"rc_w": rc_w, "doc": doc, "info": info, "seconds": round(time.monotonic() - t0, 3)}


def _graph_or_none(c: Ctx):
    """(graph, labels) of prep/select or (None, None) after GRAPH_FAILED (schema 2 continues with elems beads)."""
    try:
        return _bgr().load_graph(c.p("prep"))
    except EslError:
        return None, None


def _has_elems(c: Ctx) -> bool:
    """선택에 elems 비드(schema 1 비드 = src 없음 포함)가 있나 — section.hash_view 의 theta 키 조건(§5)."""
    sel = ((getattr(c, "D", None) or {}).get("selection") or {}).get("input") or {}
    return any((b.get("src") or "elems") == "elems" for b in (sel.get("beads") or []) if isinstance(b, dict))


def _sel_cfg_sha(c: Ctx) -> str:
    import hashlib
    import json

    from esl.doe import bead_select as bsel
    h = {"select": bsel.select_hash_view(c.cfg["select"], step=_is_step_base(c)),
         "quality": c.cfg["compare"]["quality"]}
    sr = _shape(c)
    if sr is not None:                           # v0.21.0 SH-26: 새 스냅샷만(budget 제외) — 옛 스터디 해시 불변
        h["shape"] = tp.shape_hash_view(sr)
    from esl.morph import section as sec
    dsv, dsr = _ds(c)
    hv = sec.hash_view(dsv, dsr, has_elems=_has_elems(c))
    if hv is not None:                           # v0.24.7 DM §5: floor_fixed 만(entry_fixed·키 없음 = 해시 불변)
        h["section"] = hv
    pv = sec.pos_u_hash_view(_pos_u(c))
    if pv is not None:                           # v0.24.9 PU §3: pos_u 블록 있을 때만(없음 = 해시 불변)
        h["pos_u"] = pv
    if _has_vb(c):                               # v0.25.0 VB §7.2: 선택에 virtual_beads 가 있을 때만(블록만 = 해시 불변)
        h["virtual_bead"] = _vbm().hash_view(_bgr().vb_block(_vb(c), c.cfg))
    s = json.dumps(h, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _sel_rev(c: Ctx, sha: str, bsha: str) -> dict:
    return {"schema": "esl/doe_selection_rev/1", "selection_sha256": sha, "basis_sha256": bsha,
            "selection_rev": (c.D.get("selection") or {}).get("rev"), "dir": f"select/{sha[:12]}"}


def _sel_save_derived(c: Ctx, path: str, D, B=None) -> None:
    from esl.doe import bead_select as bsel
    from esl.doe.mesh_gmsh import save_npz_det
    arr = {"fixed": np.asarray(D.fixed_mask, dtype=np.uint8)}
    if B is not None:                    # v0.16.1 SR-D-37·38 안 판정 보조(피처·다른 비드 침범) — 없으면 키 없음(바이트 불변)
        arr.update(bsel.checks_arrays(bsel.design_checks(D, B)))
    for b in D.beads:
        lp = [lp["nodes"] for lp in b.loops]
        arr[f"{b.id}_loops"] = np.concatenate(lp).astype(np.int64) if lp else np.zeros(0, np.int64)
        arr[f"{b.id}_ptr"] = np.concatenate([[0], np.cumsum([x.size for x in lp])]).astype(np.int64)
        arr[f"{b.id}_nodes"] = b.bead_nodes.astype(np.int64)
        arr[f"{b.id}_nhat"] = np.asarray(b.n_hat, dtype=np.float64)
    save_npz_det(c.writer.guard(path), arr)


def _sel_loaded(c: Ctx) -> dict:
    """(기저, 고정 마스크, 고리) — 안 반복에서 1회만 읽음."""
    if not hasattr(c, "_sel_cache"):
        from esl.doe import bead_select as bsel
        r = _sel_rev_doc(c)
        d = c.p(*r["dir"].split("/"))
        pb = os.path.join(d, "basis.npz")
        if U.sha256_file(pb) != r["basis_sha256"]:
            raise EslError("PREVIEW_STALE", "basis.npz sha256 이 미리보기 기록과 다름")
        z = U.load_npz(os.path.join(d, "derived.npz"))
        loops, nh = [], []
        for k in sorted(z):
            if k.endswith("_ptr") and not k.startswith("chk_"):
                bid = k[:-4]
                L, P = z[f"{bid}_loops"], z[k]
                loops += [L[P[i]:P[i + 1]] for i in range(P.size - 1)]
                nh.append(z[f"{bid}_nhat"])
        c._sel_cache = {"B": bsel.load_basis(pb), "fixed": z["fixed"].astype(bool), "loops": loops, "rev": r,
                        "n_hats": nh, "checks": bsel.checks_from_arrays(z)}
    return c._sel_cache


def _sel_design(c: Ctx, t, did: str) -> tuple[np.ndarray, dict]:
    from esl.doe import bead_select as bsel
    L = _sel_loaded(c)
    x0 = np.asarray(t.mesh["x0"], dtype=np.float64)
    vals = _design_values(c, did)
    x = bsel.morph(x0, L["B"], vals)
    return x, bsel.design_state(t.mesh, x0, x, L["fixed"], c.cfg, checks=L.get("checks"), values=vals)


def bd_select_grid(spec: dict, echo=print) -> dict:
    """BS-D-11 미리보기(select): 안마다 기저 모핑 → 고정·뒤집힘·품질 → 3D 썸네일 → doe/<rev>/grid/(paicad grid 와 같은 형식).

    grid_manifest.json = {schema_version 1, kind 'select', cells[{id, status OK|FAIL, code, thumb, quality, fixed_max_mm, fixed_viol?}],
    nominal{thumb}, color{v_max, unit, map}, selection_sha256, basis_sha256}. 셀 FAIL 코드 = SELECT_*(→ paicad_io.cell_state)."""
    from esl import view3d as v3
    from esl.doe import bead_select as bsel
    from esl.doe import select_render as sr
    c = Ctx(spec)
    rev = int(c.D["rev"])
    c.progress(0)
    t, _ = sc.load_base(c.p("prep"))
    L = _sel_loaded(c)
    m = _matrix(c)
    x0 = np.asarray(t.mesh["x0"], dtype=np.float64)
    gd_rel = os.path.join("doe", str(rev), "grid")
    gd = c.fresh(gd_rel)
    tcfg = c.cfg["select"]["thumb"]
    designs = [x for x in m["designs"] if x["id"] != BASELINE]
    direction, has = bsel.node_direction(L["B"])
    states, vmax = {}, 0.0
    for k, x in enumerate(designs):
        xd = bsel.morph(x0, L["B"], x["values"])
        st = bsel.design_state(t.mesh, x0, xd, L["fixed"], c.cfg, checks=L.get("checks"), values=x["values"])
        states[x["id"]] = st
        if st["state"] == "READY":
            cv = sr.color_values(x0, xd, direction, has)
            vmax = max(vmax, float(np.abs(cv).max()) if cv.size else 0.0)
        c.progress(5 + 30 * (k + 1) / max(len(designs), 1))
    V = vmax if vmax > 0 else float(c.cfg["limits"]["min_disp_range_mm"])
    view = sr.view(x0, has, sr.view_normal(x0, L["n_hats"]), t.frame, tcfg)
    tris = v3.triangulate(np.asarray(t.mesh["conn"]), np.asarray(t.mesh["elem_type"]))
    os.makedirs(c.writer.guard(os.path.join(gd, "cells", "nominal")), exist_ok=True)
    with open(c.writer.guard(os.path.join(gd, "cells", "nominal", "thumb.png")), "wb") as fh:
        fh.write(sr.render(x0, tris, None, None, view, V, tcfg, loops=L["loops"]))
    cells = []
    grows = _guard_rows(c)                       # v0.21.0 SH-13 셀 경고용 변수 행 guard(새 스냅샷만 — 없으면 [])
    for k, x in enumerate(designs):
        xd = bsel.morph(x0, L["B"], x["values"])
        cv = sr.color_values(x0, xd, direction, has)
        rel = f"cells/{x['id']}/thumb.png"
        c.writer.makedirs(os.path.join(gd, "cells", x["id"]))
        with open(c.writer.guard(os.path.join(gd, *rel.split("/"))), "wb") as fh:
            fh.write(sr.render(xd, tris, cv, has, view, V, tcfg, loops=L["loops"]))
        st = states[x["id"]]
        q = st["quality"]
        cell = {"id": x["id"], "status": "OK" if st["state"] == "READY" else "FAIL", "code": st["code"],
                "thumb": rel, "fixed_max_mm": st["fixed"]["max_mm"],
                "quality": {kk: q[kk] for kk in ("n_affected", "new_fail", "new_fail_ratio", "inverted",
                                                 "max_flip_deg", "fail_by")}}
        if st.get("warnings"):                   # v0.16.1 경고 안(READY — 실행·순위 대상, SR-D-1·11)
            cell["warnings"] = st["warnings"]
        og = _bgr().outside_guard(grows, x["values"]) if grows else None
        if og:                                   # v0.21.0 SH-13: 점검된 안전 범위 밖 값(경고만 — 상태·판정 불변)
            cell["warnings"] = list(cell.get("warnings") or []) + [og]
        if st["fixed"]["violated"]:              # v0.16.1 SR-D-3: 침범 원인 = 침범이 있는 모든 칸(상태 무관)
            cell["fixed_viol"] = bsel.fixed_violation_detail(x0, xd, L["fixed"], L["B"], x["values"],
                                                             float(bsel._cfg(c.cfg)["fixed_tol_mm"]))
        cells.append(cell)
        c.progress(35 + 60 * (k + 1) / max(len(designs), 1))
    man = {"schema_version": 1, "kind": "select", "cells": cells, "nominal": {"thumb": "cells/nominal/thumb.png"},
           "color": {"v_max": V, "unit": "mm", **sr.color_meta()}, "selection_sha256": L["rev"]["selection_sha256"],
           "basis_sha256": L["rev"]["basis_sha256"], "rules": bsel.RULES,
           **({"graph_rules": _bgr().GRAPH_RULES} if L["checks"].get("outside") else {})}
    c.write_json(os.path.join(gd_rel, pio.GRID_MANIFEST), U.jsonable(man))
    cnt = {"ok": sum(x["status"] == "OK" for x in cells),
           "fixed": sum(x["code"] == "SELECT_FIXED_VIOLATION" for x in cells),
           "mesh": sum(x["code"] in ("SELECT_QUALITY_FAIL", "SELECT_MORPH_INVERTED", "SELECT_FEATURE_DISTORTED",
                                     "BG_OUTSIDE_MOVED") for x in cells),
           "warn": sum(x["status"] == "OK" and bool(x.get("warnings")) for x in cells)}
    echo(f"[bd_select_grid] rev {rev} 안 {len(cells)} · OK {cnt['ok']}(경고 {cnt['warn']}) · 고정 침범 {cnt['fixed']} · "
         f"품질 실패 {cnt['mesh']} · V {V:.3g} mm")
    c.progress(100)
    return {"files": [f"{gd_rel}/{pio.GRID_MANIFEST}".replace(os.sep, "/")], "counts": cnt,
            "selection_sha256": L["rev"]["selection_sha256"], "warnings": []}


def _guard_rows(c: Ctx) -> list[dict]:
    """v0.21.0: 선택 기저 폴더 params.json 의 변수 행(guard 가 있는 행만 — 셀 경고 ``bead_graph.outside_guard`` 입력). 새 스냅샷·
    guard 켬이 아니거나 읽을 수 없으면 []."""
    if _bs(c, "bs_guard") != "basis" or not (_shape(c) or {}).get("range_guard"):
        return []
    try:
        pj = U.read_json(os.path.join(_sel_dir(c, _sel_rev_doc(c)["selection_sha256"]), "params.json"))
    except (OSError, ValueError, EslError):
        return []
    return [r for r in pj.get("params") or [] if isinstance(r, dict) and isinstance(r.get("guard"), dict)]


def _sel_rad_files(c: Ctx, nid: np.ndarray) -> list[tuple[str, str]]:
    """BS-D-14·§8.3: 모델 파일 중 대상 파트 노드(/NODE)를 가진 rad/include [(사본 rel, 원본 경로)] (rel 정렬).

    파일 집합 = ``prep/assem_full.json`` 매니페스트(paicad 준비분, 있으면 — rel 은 매니페스트 배치 그대로, 원본은 매니페스트
    sha256 과 같아야 함) | 없으면 기준 rad 의 include 트리(``include_path_map`` 반영, ``assem_full.layout`` 배치: Case 폴더 안 =
    Case 기준 상대경로, 밖 = ``_ext/…``). Case 폴더의 관계없는 rad 는 보지 않고, Case 밖 include 도 원본을 읽는다(읽기만)."""
    if hasattr(c, "_sel_rad"):
        return c._sel_rad
    if _is_step_base(c):                         # v0.18.0 SG-D-17: 원 rad 없음(받기 = export_mesh 만)
        c._sel_rad, c._sel_rad_source = [], "step"
        return []
    if select_base(c) == "mesh":                 # v0.16.2 AD-D-20: ② B 메시 기준 = input/mesh 사본(rel = 업로드 상대경로)
        return _sel_rad_files_mesh(c, nid)
    from esl.doe import assem_full as af
    from esl.rad.parser import scan_include_refs
    b = c.D.get("base") or {}
    rad = os.path.normpath(os.path.abspath(b["rad_path"]))
    root = b.get("case_dir") or os.path.dirname(rad)
    man = U.read_json(c.p("prep", af.DIR + ".json")) if os.path.isfile(c.p("prep", af.DIR + ".json")) else None
    cands: list[tuple[str, str, str | None]] = []
    if isinstance(man, dict) and isinstance(man.get("files"), list) and os.path.isdir(c.p("prep", af.DIR)):
        for r in man["files"]:
            cands.append((str(r["rel"]).replace(os.sep, "/"), str(r["src"]), r.get("sha256")))
        source = "assem_full"
    else:
        kw = c.parse_kw()
        files = [rad]
        for ref in scan_include_refs(rad, kw["include_path_map"], kw["max_include_depth"], max_line_bytes=c.max_line()):
            if not ref["found"]:
                raise EslError("RAD_PARSE_ERROR", f"인클루드 파일을 찾을 수 없음: {ref['spec']}")
            if all(os.path.normcase(U.real_path(ref["path"])) != os.path.normcase(U.real_path(f)) for f in files):
                files.append(ref["path"])
        lay = af.layout(files, root)
        cands = [(lay[f].replace(os.sep, "/"), f, None) for f in files]
        source = "include"
    want = set(int(v) for v in nid.tolist())
    out = []
    for rel, src, sha in cands:
        if os.path.islink(src) or os.path.splitext(src)[1].lower() not in sc.MESH_EXT or not os.path.isfile(src):
            continue
        if nd.read_nodes(src, want, c.max_line()):
            if sha and U.sha256_file(src) != sha:
                raise EslError("INPUT_CHANGED", f"모델 파일이 준비 뒤 바뀜(sha256 불일치): {os.path.basename(src)}")
            out.append((rel, src))
    out.sort()
    c._sel_rad = out
    c._sel_rad_source = source
    return out


def _sel_rad_files_mesh(c: Ctx, nid: np.ndarray) -> list[tuple[str, str]]:
    """AD-D-20: prep/input.json ``mesh.files``(BD_INPUT 이 복사·sha 기록한 input/mesh 사본) 중 B 파트 /NODE 를 가진 파일
    [(rel, 사본 경로)] (rel 정렬). 사본 sha 가 기록과 다르면 INPUT_CHANGED."""
    inp = U.read_json(c.p("prep", "input.json"))
    want = set(int(v) for v in nid.tolist())
    out = []
    for f in (inp.get("mesh") or {}).get("files") or []:
        rel = str(f["rel"]).replace(os.sep, "/")
        src = c.p("input", "mesh", *rel.split("/"))
        if os.path.islink(src) or os.path.splitext(src)[1].lower() not in sc.MESH_EXT or not os.path.isfile(src):
            continue
        if nd.read_nodes(src, want, c.max_line()):
            if f.get("sha256") and U.sha256_file(src) != f["sha256"]:
                raise EslError("INPUT_CHANGED", f"B 메시 사본이 준비 뒤 바뀜(sha256 불일치): {os.path.basename(src)}")
            out.append((rel, src))
    out.sort()
    c._sel_rad = out
    c._sel_rad_source = "input/mesh"
    return out


def _sel_part_title(c: Ctx) -> str:
    """받기 ch_r.rad 파트 제목: ① = 기준 Case 파트, ② select_base mesh = B 파트(AD-D-20 — inputs.part_title, 없으면 B 메시에서
    읽은 제목·설정 기본)."""
    if _is_step_base(c):                         # v0.18.0 SG-D-17: STEP 파일 이름 줄기
        inp = U.read_json(c.p("prep", "input.json"))
        return os.path.splitext(os.path.basename(inp["step"]["rel"]))[0]
    if select_base(c) == "mesh":
        inp = U.read_json(c.p("prep", "input.json"))
        return str((c.D.get("mesh") or {}).get("part_title") or c.D.get("part_title") or inp.get("part_title")
                   or c.cfg["part_title"])
    return str(c.D.get("base", {}).get("part_title") or "ch_r")


SEL_WARN_NODES_PER_LINE, SEL_WARN_NODES_MAX = 10, 50       # SR-D-12 주석 줄의 고정 노드 ID(줄당·전체 상한)
SEL_WARN_LINE_MAX = 100                                     # SR-D-43 주석 줄 길이 상한(자, Radioss 입력 줄 한도)


def _sel_fixed_comment(c: Ctx, t, did: str, x: np.ndarray) -> tuple[list[str], list[dict]]:
    """v0.16.1 SR-D-12 받기 경고: 고정 침범 안이면 ASCII 주석 줄(#ESL WARNING FIXED_MOVED … + FIXED_NODES), 그리고
    values.json warnings(고정·품질 경고 dict). 경고 없는 안 = ([], [])."""
    from esl.doe import bead_select as bsel
    L = _sel_loaded(c)
    x0 = np.asarray(t.mesh["x0"], dtype=np.float64)
    st = bsel.design_state(t.mesh, x0, x, L["fixed"], c.cfg, checks=L.get("checks"), values=_design_values(c, did))
    sw = list(st.get("warnings") or [])
    fm = next((w for w in sw if w["code"] == "SELECT_FIXED_MOVED"), None)
    if fm is None:
        return [], sw
    det = bsel.fixed_violation_detail(x0, x, L["fixed"], L["B"], _design_values(c, did),
                                      float(bsel._cfg(c.cfg)["fixed_tol_mm"]), cap=SEL_WARN_NODES_MAX)
    ids = [int(t.mesh["node_id"][i]) for i in det["node_idx"]]
    return sel_warn_lines(fm, ids), sw


def sel_warn_lines(fm: dict, ids: list[int]) -> list[str]:
    """SR-D-12·43 받기 rad 주석 줄: FIXED_MOVED 머리 + FIXED_NODES(줄당 ≤ SEL_WARN_NODES_PER_LINE 개 ∧ ≤ SEL_WARN_LINE_MAX 자 —
    머리도 넘으면 설명을 다음 줄로). 짧은 ID 면 v0.16.1 첫 판과 같은 줄."""
    head = f"#ESL WARNING FIXED_MOVED n={fm['n']} max_mm={fm['max_mm']} : fastener positions moved, check RBE2/TIE"
    if len(head) > SEL_WARN_LINE_MAX:
        lines = [f"#ESL WARNING FIXED_MOVED n={fm['n']} max_mm={fm['max_mm']}",
                 "#ESL WARNING FIXED_MOVED : fastener positions moved, check RBE2/TIE"]
    else:
        lines = [head]
    pre = "#ESL WARNING FIXED_NODES"
    cur: list[str] = []
    for v in ids:
        if cur and (len(cur) >= SEL_WARN_NODES_PER_LINE or len(pre) + sum(len(x) + 1 for x in cur) + len(str(v)) + 1
                    > SEL_WARN_LINE_MAX):
            lines.append(pre + " " + " ".join(cur))
            cur = []
        cur.append(str(v))
    if cur:
        lines.append(pre + " " + " ".join(cur))
    return lines


def _insert_after_first_line(c: Ctx, path: str, lines: list[str]) -> None:
    """파일 첫 줄 뒤에 주석 줄(첫 줄 줄바꿈 바이트 따름) — ch_r.rad 머리 주석(SR-D-12)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    k = raw.find(b"\n")
    head, rest = (raw[:k + 1], raw[k + 1:]) if k >= 0 else (raw + b"\n", b"")
    eol = b"\r\n" if head.endswith(b"\r\n") else b"\n"
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(c.writer.guard(tmp), "wb") as fh:
        fh.write(head + b"".join(x.encode("ascii") + eol for x in lines) + rest)
    atomic_replace(tmp, c.writer.guard(path))


def _sel_best(c: Ctx, did: str, bd: str) -> list[str]:
    """BS-D-14: rad/include 사본(/NODE 좌표만) + ch_r.rad·ch_r.fem + selection.json (best/<did> 상대경로).
    v0.16.1 SR-D-12: 고정 침범 경고 안은 사본 첫 /NODE 앞·ch_r.rad 머리에 ASCII 주석, values.json 에 warnings."""
    from esl.doe import export_mesh
    t, _ = sc.load_base(c.p("prep"))
    dz = ev.load_design(design_dir(c, did))
    nid = np.asarray(t.mesh["node_id"], dtype=np.int64)
    cl, sw = _sel_fixed_comment(c, t, did, np.asarray(dz["x"], dtype=np.float64))
    files = []
    for rel, src in _sel_rad_files(c, nid):
        dst = os.path.join(bd, "include", *rel.split("/"))
        c.writer.makedirs(os.path.dirname(dst))
        nd.write_morphed(src, dst, nid, dz["x"], t.mesh["x0"], max_line=c.max_line(), guard=c.writer.guard,
                         comment_lines=cl or None)
        files.append("include/" + rel)
    mesh = {k: t.mesh[k] for k in ("node_id", "elem_id", "elem_type", "conn", "elem_pid", "thickness", "E", "nu")}
    mesh["x0"] = dz["x"]
    files += export_mesh.write(bd, mesh, part_title=_sel_part_title(c),
                               header=["esl bead DOE (scenario select, base step)" if _is_step_base(c)
                                       else "esl bead DOE (scenario select)"], guard=c.writer.guard)
    if cl:
        _insert_after_first_line(c, os.path.join(bd, export_mesh.RAD_NAME), cl)
    if sw:
        vp = os.path.join(bd, "values.json")
        vd = U.read_json(vp)
        vd["warnings"] = sw
        U.write_json(c.writer.guard(vp), vd)
    s = c.D.get("selection") or {}
    r = _sel_rev_doc(c)
    U.write_json(c.writer.guard(os.path.join(bd, "selection.json")),
                 {"schema": "esl/doe_selection/1", "rev": s.get("rev"), "sha256": r["selection_sha256"],
                  "basis_sha256": r["basis_sha256"], "input": s.get("input")})
    files.append("selection.json")
    return files


def _sel_report(c: Ctx, results: list) -> dict:
    r = _sel_rev_doc(c)
    dj = c.p(*r["dir"].split("/"), "derived.json")
    der = U.read_json(dj) if os.path.isfile(dj) else {}
    q = []
    for x in results:
        mi = x.get("mesh") or {}
        qq = mi.get("quality") or {}
        if x["id"] != BASELINE and qq:
            row = {"id": x["id"], "state": x["status"], "new_fail": qq.get("new_fail"),
                   "n_affected": qq.get("n_affected"), "fixed_max_mm": mi.get("fixed_max_mm")}
            if x.get("select_warnings"):         # v0.16.1 경고 열
                row["warn"] = [str(w["code"]).replace("SELECT_", "", 1) for w in x["select_warnings"]]
            q.append(row)
    moved = [{"id": x["id"], **x["select_fixed_viol"]} for x in results if x.get("select_fixed_viol")]
    out = {"sha256": r["selection_sha256"], "beads": der.get("beads") or [], "fixed": der.get("fixed") or {},
           "quality": q}
    if moved:                                    # v0.16.1 '체결 위치 어긋남' 절(SR-D-11·§6)
        out["fixed_moved"] = moved
    return out
