"""강성 스터디 단계 — 입력 준비: 기준 메시(① Case·② 업로드)와 물성, ④ 형상 비교 입력(STEP·메시 형상, 기준 Case).
층: 아래(쓰는 것) = stage_common.
위(쓰는 곳) = stage_select_prep·stage_compare_post·진입점 stages.
계약: esl_bead_doe.md §4·§9, esl_step_compare.md §5, esl_step_graph.md, esl_compare_mesh_options.md.
"""
from __future__ import annotations

import os

from esl.doe import mesh_gmsh as mg
from esl.doe import scenario as sc
from esl.doe.stage_common import BASELINE, Ctx, _cmp_mesh_dir, _cmp_props, _copy_verified
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- 1 BD_INPUT
def _mesh_base(c: Ctx, ents, inp: dict, warns: list, scenario: str) -> dict:
    """② B 메시 기준(BD-D-12·AD-D-15 — legacy ``mesh`` 와 select + select_base mesh 공통): 업로드 rad/inc → input/mesh 사본·sha
    → ``load_mesh``(B 파트, 원 노드 ID 유지) → ``sc.template_base``(frame = B, 법선 정렬, 자동 3-2-1, 크기 규칙 B = 템플릿)
    → prep/base_mesh.npz·base.json(scenario = ``scenario``). inp(input.json)·warns 를 채우고 base 메타를 돌려준다."""
    D = c.D
    m = D["mesh"]
    files = sc.copy_mesh_upload(m["path"], m["upload_root"], c.p("input", "mesh"), c.writer)
    main_rel = os.path.relpath(U.real_path(m["path"]), U.real_path(m["upload_root"]))
    from esl.opt.mesh_check import load_mesh
    mesh, minfo = load_mesh(c.p("input", "mesh", main_rel), m.get("part_title") or c.cfg["part_title"])
    warns += list(minfo.get("warnings") or [])
    if mesh.get("part_id") is None:
        raise EslError("MESH_INVALID", "B 메시에서 파트 id 를 얻지 못함(rad/inc 만 지원)")
    c.progress(60)
    t, size_info = sc.template_base(mesh, ents, c.ocfg["size"], inch=D.get("inch"),
                                    source={"file_name": os.path.basename(m["path"]), "files": files})
    warns += list(size_info.get("warnings") or [])
    inp.update(assem="input/mesh", mesh={"main": main_rel.replace(os.sep, "/"), "files": files},
               part_id=int(mesh.get("part_id")), part_title=mesh.get("part_title"), size=size_info)
    return sc.save_base(t, c.p("prep"), scenario, c.writer)


def select_prep_info(out_dir: str) -> dict:
    """(워커 BD_GEOM select 용, AD-D-17) 준비 폴더의 prep/input.json → {select_base, bead_source, assem("case" | "input/mesh"),
    part_id, part_title, step_rel | None}. BD_INPUT 뒤에만 의미."""
    inp = U.read_json(os.path.join(out_dir, "prep", "input.json"))
    st = inp.get("step") or None
    return {"select_base": inp.get("select_base") or "case", "bead_source": inp.get("bead_source") or "manual",
            "assem": inp.get("assem"), "part_id": inp.get("part_id"), "part_title": inp.get("part_title"),
            "step_rel": st.get("rel") if isinstance(st, dict) else None}


# ---------------------------------------------------------------- 2 BD_MESH0 (③)
def _step_props(c: Ctx, base_raw: dict | None) -> tuple[dict, float]:
    props = c.D.get("props") or (sc.props_default(base_raw) if base_raw is not None else None)
    if not props:
        raise EslError("INPUT_INVALID", "③ 쉘 물성(props)이 없음")
    props = {"t": float(props["t"]), "E": float(props["E"]), "nu": float(props["nu"])}
    h = c.D.get("mesh_size_mm")
    if h is None:
        if base_raw is None:
            raise EslError("INPUT_INVALID", "③ 요소 크기가 없음")
        h = sc.mesh_size_default(base_raw, c.cfg["mesh"])
    return props, float(h)


# ---------------------------------------------------------------- ④ 형상 직접 비교 (v0.14.0, esl_step_compare.md §5)
# 폴더: input/shapes/<did>.step · prep/{shapes.json, shapes/<did>/mesh/, base.json, base_mesh.npz, loads.npz, compare.json}
# · run/designs/<did>/ · post/ · best/<did>/(형상 메시 ch_r.rad·ch_r.fem) · report.html. paicad 단계 없음(BD_GEOM SKIPPED).
REF_CASE_MSG = "기준이 낙하 메시(다른 메싱 방식)라 개선율에 메시 차이가 섞입니다"


def _cmp_input(c: Ctx, echo) -> dict:
    """BD_INPUT ④: 형상 STEP → input/shapes/<did>.step(sha256 재확인) + prep/shapes.json. 기준 미지정 = 첫 ESL Case 메시 → d000."""
    D = c.D
    shapes = list(D.get("shapes") or [])
    src = D.get("reference_source") or ("step" if any(s.get("reference") for s in shapes) else "case")
    rows, warns, info = [], [], []
    for k, s in enumerate(shapes):
        did = str(s["id"])
        if not did.startswith("d") or not did[1:].isdigit() or len(did) != 4:
            raise EslError("INPUT_INVALID", f"형상 id 형식: {did}")
        if s.get("source") == "mesh":                   # v0.16.0 메시 입력(C2-D-2·3) — 주 + include 복사·sha 재확인
            rows.append(_cmp_input_mesh(c, did, s))
            c.progress(5 + 60 * (k + 1) / max(len(shapes), 1))
            continue
        rel = os.path.join("input", "shapes", f"{did}.step")
        sha = _copy_verified(s["path"], c.p(rel), c.writer, s.get("sha256"))
        rows.append({"id": did, "name": str(s["name"]), "file_name": s.get("file_name"), "sha256": sha,
                     "reference": bool(s.get("reference")), "rel": rel.replace(os.sep, "/"), "source": "step",
                     "size_mb": round(os.path.getsize(c.p(rel)) / (1024 * 1024), 3)})
        c.progress(5 + 60 * (k + 1) / max(len(shapes), 1))
    case_info = None
    if src == "case":
        b = D.get("base") or {}
        ents = c.entries(raw=True)
        be = next((e for e in ents if e.meta.get("entry_id") == b.get("entry_id")), ents[0])
        mesh, case_info = sc.case_ref_mesh(b["rad_path"], b["part_title"], be, _cmp_props(c), coord_tol_rel=c.coord_tol(),
                                           parse_kw=c.parse_kw())
        d = _cmp_mesh_dir(c, BASELINE)
        c.writer.makedirs(d)
        mg.save_npz_det(c.writer.guard(os.path.join(d, mg.MESH_NPZ)), {k: mesh[k] for k in mg.MESH_KEYS})
        U.write_json(c.writer.guard(os.path.join(d, mg.MESH_JSON)),
                     {"schema": "esl/doe_mesh/1", "source": "case", "case_id": b.get("case_id"),
                      "entry_id": b.get("entry_id"), **case_info, "errors": [], "options": None, "h": None})
        rows.insert(0, {"id": BASELINE, "name": "Case 메시", "file_name": None, "sha256": None, "reference": True,
                        "rel": None, "source": "case", "case_id": b.get("case_id"), "entry_id": b.get("entry_id")})
        warns.append(f"COMPARE_REF_CASE_MESH: {REF_CASE_MSG}")
        echo(f"[bd_input] ④ 기준 = 첫 ESL Case 메시(파트 {case_info.get('part_title')}, 노드 {case_info['n_nodes']} · 요소 "
             f"{case_info['n_elems']}) — {REF_CASE_MSG}")
    seen: dict = {}
    for r in rows:
        if r.get("sha256"):
            key = r["sha256"] if r.get("source") != "mesh" else (r["sha256"], r.get("part_id"))   # 메시 = (주 sha, 파트)
            if key in seen:
                warns.append(f"SHAPE_DUPLICATE_FILE: {r['id']} 와 {seen[key]} 가 같은 "
                             f"{'메시' if r.get('source') == 'mesh' else 'STEP'} 파일(sha256)")
            seen.setdefault(key, r["id"])
    if not any(r["id"] == BASELINE for r in rows):
        raise EslError("INPUT_INVALID", "④ 기준 형상(d000)이 없음")
    c.write_json(os.path.join("prep", sc.SHAPES_JSON), {"schema": "esl/doe_shapes/1", "reference_source": src,
                                                        "shapes": rows})
    inp = {"schema": "esl/doe_input/1", "scenario": "compare", "step": None, "assem": None, "reference_source": src,
           "entries": [e["id"] for e in D["entries"]], "shapes": [{k: r.get(k) for k in ("id", "rel", "sha256")}
                                                                 for r in rows],
           "case_mesh": case_info, "warnings": warns, "info": info}
    c.write_json(os.path.join("prep", "input.json"), inp)
    nm = sum(1 for r in rows if r.get("source") == "mesh")
    echo(f"[bd_input] ④ 형상 {len(rows)}개(기준 {'STEP' if src == 'step' else 'Case 메시'}"
         + (f", 메시 입력 {nm}개" if nm else "") + ") 복사·sha256 확인")
    for w in warns:
        echo(f"  경고: {w}")
    c.progress(100)
    return {"files": ["prep/input.json", f"prep/{sc.SHAPES_JSON}"], "warnings": warns, "info": info,
            "n_shapes": len(rows), "reference_source": src}


def _cmp_input_mesh(c: Ctx, did: str, s: dict) -> dict:
    """v0.16.0 메시 입력 형상(C2-D-2·3): 주 + include → input/shapes/<did>/<업로드 상대경로>(copy_mesh_upload — 업로드 폴더 안
    include 만, 링크 거부, 복사본 sha256 재확인). 스냅샷 files[].sha256 이 있으면 원본 sha 와 대조. 원본에는 쓰지 않는다."""
    root = s.get("upload_root")
    if not root or not s.get("path"):
        raise EslError("INPUT_INVALID", f"메시 형상 {did} 의 업로드 경로(upload_root·path)가 없음")
    from esl.doe import mesh_input as mi
    mcfg = mi._mcfg(c.cfg)
    rel_dir = os.path.join("input", "shapes", did)
    dest = c.p(rel_dir)
    c.writer.makedirs(dest)
    try:
        files = sc.copy_mesh_upload(s["path"], root, dest, c.writer,
                                    max_depth=int(mcfg["max_include_depth"]) if mcfg.get("include", True) else 0)
    except EslError as exc:
        code = "MESH_INPUT_INVALID" if exc.code == "MESH_INVALID" else exc.code
        raise EslError(code, f"메시 형상 {did}: {exc.message}") from None
    want = {str(f.get("rel")): f.get("sha256") for f in s.get("files") or [] if f.get("rel")}
    for f in files:
        if want.get(f["rel"]) and want[f["rel"]] != f["sha256"]:
            raise EslError("MESH_INPUT_INVALID", f"메시 형상 {did}: 업로드 파일 sha256 이 등록값과 다름({f['rel']})")
    main_rel = os.path.relpath(U.real_path(s["path"]), U.real_path(root)).replace(os.sep, "/")
    return {"id": did, "name": str(s["name"]), "file_name": s.get("file_name"), "sha256": files[0]["sha256"],
            "reference": bool(s.get("reference")), "rel": rel_dir.replace(os.sep, "/"), "source": "mesh",
            "main_rel": main_rel, "part_id": None if s.get("part_id") is None else int(s["part_id"]),
            "files": [{"rel": f["rel"], "sha256": f["sha256"], "size": f["size"]} for f in files],
            "size_mb": round(sum(f["size"] for f in files) / (1024 * 1024), 3)}
