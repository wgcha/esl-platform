"""강성 스터디 단계 — ④ 형상 비교의 메시 단계(BD_MESH0): 형상 전체를 병렬로 메시하고 방식 섞임·품질·두 겹 판 경고를 모은다.
층: 아래(쓰는 것) = stage_common·stage_design·stage_mesh_ladder.
위(쓰는 곳) = 진입점 stages.
계약: esl_compare_mesh_options.md, esl_step_compare.md §5.
"""
from __future__ import annotations

import os

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import mesh_gmsh as mg
from esl.doe import scenario as sc
from esl.doe.stage_common import (
    BASELINE, Ctx, _bs, _cmp_mesh_dir, _cmp_mode, _cmp_name, _cmp_props, _cmp_shapes, _cmp_text, _shape)
from esl.doe.stage_design import DEFEAT_NEW_KEYS_V0161
from esl.doe.stage_mesh_ladder import _cmp_mesh_shape, _cmp_quality, _ladder_fail_text, _patch_mesh_json, _remesh_ready
from esl.errors import EslError
from esl.library import _util as U
from esl.mesh import route as mroute


# ---------------------------------------------------------------- v0.16.0 메시 방식(esl_compare_mesh_options.md §4A·§7)
def _method_echo(r: dict, h: float) -> str:
    """준비 로그 머리(cad 는 v0.15.x 문구 그대로)."""
    m = r.get("mesh_method")
    if m == "refine":
        rf = r.get("refine") or {}
        return (f"mesh 세분화({'국부' if rf.get('kind') == 'local' else '전역'} h {float(rf.get('h_mm') or h):g} mm"
                + (f" · 면 {len(rf.get('faces') or [])}" if rf.get("kind") == "local" else "") + ")")
    if m in ("remesh", "fallback"):
        fd = r.get("fidelity") or {}
        return (f"mesh 재메시{'(폴백)' if m == 'fallback' else ''} {h:g} mm"
                + (f" · 최대 편차 {float(fd['hausdorff_mm']):.3f} mm" if fd.get("hausdorff_mm") is not None else ""))
    if m == "mesh_input":
        return f"메시 입력(파트 {r.get('part_id')} · 요소 크기 중앙값 {float(r.get('edge_median_mm') or 0):.2f} mm)"
    if m == "defeature":
        ds = r.get("defeature") or {}
        return f"mesh 형상 단순화 {h:g} mm(작은 형상 {ds.get('n', 0)}개 억제)"
    return f"mesh {h:g} mm"


def _cmp_mesh_notes(c: Ctx, shapes: list[dict], res: dict, ref_mesh: dict, h: float, warns: list) -> list[str]:
    """v0.16.0 형상 행 보강·경고(C2-D-1·8·10·13·22·23): edge_median_mm·n_components, elem_ratio_ref, 기준 대비 크기 차이,
    COMPARE_MESH_METHOD_MIXED·REMESH_USED·REMESH_FIDELITY_WARN·MESH_REFINED·MESH_INPUT_*. 반환 info 문구."""
    from esl.doe import mesh_input as mi
    infos: list[str] = []
    ref_e50 = None
    n_ref = (res.get(BASELINE) or {}).get("n_elems")
    r_warn = float(mi._mcfg(c.cfg)["size_warn_ratio"])
    for r in shapes:
        x = res[r["id"]]
        infos += list(x.pop("info", None) or [])
        wc = x.pop("warn_codes", None) or []
        if r.get("source") == "case":
            x["mesh_method"] = "mesh_input"
        if r.get("source") == "mesh":
            x["part_id"] = x.get("part_id", r.get("part_id"))
        if x.get("status") != "READY":
            continue
        if x.get("edge_median_mm") is None or x.get("n_components") is None:
            m = ref_mesh if r["id"] == BASELINE else mg.load_mesh(_cmp_mesh_dir(c, r["id"]))
            x["edge_median_mm"] = round(mi.edge_median(m), 6)
            x["n_components"] = mi.n_components(m)
        if r["id"] == BASELINE:
            ref_e50 = x["edge_median_mm"]
        for w in wc:
            warns.append(f"{w['code']}: {r['id']} {r['name']} {w.get('message') or ''}".rstrip())
    dsc = (c.cfg.get("compare") or {}).get("double_sheet") or {}
    for r in shapes:
        x = res[r["id"]]
        if x.get("status") != "READY":
            continue
        nm = f"{r['id']} {r['name']}"
        if dsc.get("enabled") and (r.get("source") or "step") != "case":      # v0.25.2 §4.4 판 앞뒷면 두 장(경고만 — 계속 실행)
            _cmp_double_sheet(c, r, x, ref_mesh, nm, dsc, warns)
        m = x.get("mesh_method")
        if m == "mesh_input" and r.get("source") == "mesh" and r["id"] != BASELINE and ref_e50 and x.get("edge_median_mm"):
            e50 = float(x["edge_median_mm"])
            if max(e50 / ref_e50, ref_e50 / e50) > r_warn and not any(
                    str(w).startswith("MESH_INPUT_SIZE_DIFF") and nm in str(w) for w in warns):
                warns.append(_cmp_text("MESH_INPUT_SIZE_DIFF", name=nm, e50=f"{e50:.2f}", ref=f"{ref_e50:.2f}",
                                       ratio=f"{r_warn:g}"))
        if m == "fallback":
            warns.append(_cmp_text("REMESH_USED", first=(x.get("cad_error") or {}).get("message") or "?") + f" — {nm}")
        fd = x.get("fidelity") or {}
        if fd.get("over_warn"):
            warns.append(_cmp_text("REMESH_FIDELITY_WARN", mm=f"{float(fd['hausdorff_mm']):.3f}",
                                   warn=f"{float(fd['warn_mm']):g}") + f" — {nm}")
        if m == "defeature":                     # v0.16.1 SR-D-20 MESH_DEFEATURED
            ds = x.get("defeature") or {}
            ce = (x.get("cad_error") or {}).get("message") or "?"
            cnt = ", ".join(f"{k} {v}" for k, v in (ds.get("counts") or {}).items())
            warns.append(_cmp_text("MESH_DEFEATURED", n=ds.get("n"), counts=cnt,
                                   suppressed_max_mm=f"{float(ds.get('suppressed_max_mm') or 0):.3f}",
                                   outside_mm=f"{float(ds.get('outside_hausdorff_mm') or 0):.3f}", first=ce)
                         + f" — {nm}")
        rf = x.get("refine")
        if m == "refine" and rf:
            if n_ref:
                rf["elem_ratio_ref"] = round(int(x["n_elems"]) / int(n_ref), 4)
                _patch_mesh_json(c, _cmp_mesh_dir(c, r["id"]), {"refine": rf})
            ratio = rf.get("elem_ratio_ref") or rf.get("elem_ratio_h")
            local = rf.get("kind") == "local"
            warns.append(_cmp_text("MESH_REFINED", name=nm, h0=f"{float(rf['base_h_mm']):g}", kind="국부" if local else "전역",
                                   h=f"{float(rf['h_mm']):g}", faces=f", 면 {len(rf.get('faces') or [])}개" if local else "",
                                   r="—" if ratio is None else f"{float(ratio):.2f}"))
    kinds = _method_kinds(shapes, res)
    if mixed_methods(kinds):
        warns.append(_cmp_text("COMPARE_MESH_METHOD_MIXED") + f" ({', '.join(sorted(kinds))})")
    return infos


def _cmp_double_sheet(c: Ctx, r: dict, x: dict, ref_mesh: dict, nm: str, dsc: dict, warns: list) -> None:
    """④ 형상 메시 판 앞뒷면 두 장 감지(esl.mesh.double_sheet — 설정 compare.double_sheet, 해시·스냅샷 밖): frac ≥ frac_warn 이면
    경고 SHAPE_DOUBLE_SHEET + 형상 행 double_sheet{frac, gap_mm}(경고 날 때만 — 안 걸린 형상 prep/compare.json 바이트 불변).
    두께 t = 형상 메시 두께 중앙값. 감지 오류는 무시(경고만이라 형상 실행을 막지 않음)."""
    from esl.mesh import double_sheet as dsh
    try:
        mesh = ref_mesh if r["id"] == BASELINE else mg.load_mesh(_cmp_mesh_dir(c, r["id"]))
        t = float(np.median(np.asarray(mesh["thickness"], dtype=np.float64)))
        d = dsh.detect(mesh, t, gap_min_t=float(dsc["gap_min_t"]), gap_max_t=float(dsc["gap_max_t"]),
                       normal_deg=float(dsc["normal_deg"]), sample_max=int(dsc["sample_max"]))
    except Exception:                                   # noqa: BLE001 — 경고용 검사가 형상 준비를 실패시키지 않음
        return
    if d["n_sample"] and d["frac"] >= float(dsc["frac_warn"]) and d["gap_mm"] is not None:
        x["double_sheet"] = {"frac": round(float(d["frac"]), 4), "gap_mm": round(float(d["gap_mm"]), 4)}
        warns.append(_cmp_text("SHAPE_DOUBLE_SHEET", name=nm, pct=f"{d['frac'] * 100:.0f}", gap=f"{d['gap_mm']:.3g}",
                               t=f"{t:g}", r=f"{d['gap_mm'] / t:.2g}"))


MIXED_TRIGGER = ("refine", "remesh", "fallback", "mesh_input", "defeature")   # C2-D-1: {cad, case} 만이면 COMPARE_REF_CASE_MESH 가 이미 알림


def _method_kinds(shapes: list[dict], res: dict) -> set:
    """READY 형상의 메시 방식 집합(Case 기준 메시 = 'case', 사용자 메시 입력 = 'mesh_input')."""
    out = set()
    for r in shapes:
        x = res[r["id"]]
        if x.get("status") != "READY":
            continue
        k = "case" if r.get("source") == "case" else x.get("mesh_method")
        if k:
            out.add(k)
    return out


def mixed_methods(kinds) -> bool:
    """C2-D-1 경고 조건: 방식이 둘 이상이고 refine·remesh·fallback·메시 입력(source mesh) 중 하나가 섞임."""
    ks = set(kinds)
    return len(ks) > 1 and bool(ks & set(MIXED_TRIGGER))


def _cmp_path_warn(r: dict, x: dict) -> str:
    """v0.17.4 C2-D-36 경고 1줄: cad_relaxed 채택(MESH_CAD_RELAXED) 또는 대형 모델 경로(MESH_LARGE_MODEL) + [단계별: …]."""
    from esl.doe import mesh_refine as mr
    nm = f"{r['id']} {r['name']}"
    st = f" [단계별: {mr.stage_times_text(x['stage_times'])}]" if x.get("stage_times") else ""
    lg = x.get("large") or {}
    lgt = (f" · 대형 모델(면 {lg.get('n_faces')}" + "".join(f", {k} {v}" for k, v in (lg.get("periodic") or {}).items())
           + ")") if lg else ""
    rx = x.get("cad_relaxed")
    if rx and x.get("status") == "READY" and rx.get("direct") and (x.get("route") or {}).get("path") == "cad_relaxed":
        fd = rx.get("fidelity") or {}               # v0.21.0 SH-21: 직행(cad 시도 없음)
        return (f"MESH_CAD_RELAXED: {nm} 큰 모델이라 cad 없이 모델 전체를 ③ 옵션(" + ", ".join(
            f"{k} {v}" for k, v in (rx.get("overrides") or {}).items()) + ")으로 바로 메시함(직행)"
                + (f" — 원 STEP 대비 최대 {float(fd['hausdorff_mm']):.3f} mm" if fd.get("hausdorff_mm") is not None else "")
                + lgt + st)
    if rx and x.get("status") == "READY":
        f = rx.get("face") or {}
        fd = rx.get("fidelity") or {}
        return (f"MESH_CAD_RELAXED: {nm} cad 메시가 " + (f"면 {f.get('id')}({f.get('type')})" if f else "면")
                + "에서 실패해 면 폴백 전에 모델 전체를 ③ 옵션(" + ", ".join(f"{k} {v}" for k, v in
                                                             (rx.get("overrides") or {}).items())
                + ")으로 다시 메시함" + (f" — 원 STEP 대비 최대 {float(fd['hausdorff_mm']):.3f} mm" if fd.get("hausdorff_mm")
                                       is not None else "") + lgt + st)
    path = x.get("fallback_stage") or x.get("mesh_method") or "실패"
    return f"MESH_LARGE_MODEL: {nm} 경로 {path}{lgt} — 면 폴백 세션 상한·cad 몫 줄임 적용{st}"


def _cmp_route_infos(c: Ctx, shapes: list[dict], res: dict) -> list[str]:
    """v0.21.0 SH-21 준비 정보 MESH_ROUTE_RELAXED{id, name, n_faces, min_faces} — 완화 직행으로 시작한 형상마다(경고 아님)."""
    out = []
    for r in shapes:
        rt = (res.get(r["id"]) or {}).get("route") or {}
        if rt.get("path") == "cad_relaxed":
            out.append(_cmp_text("MESH_ROUTE_RELAXED", id=r["id"], name=r["name"], n_faces=rt.get("n_faces"),
                                 min_faces=rt.get("min_faces")))
    return out


def _cmp_mq_flags(c: Ctx, shapes: list[dict], res: dict) -> None:
    """v0.21.0 SH-22: 계획 열 bs_mq = shapes — 형상 행 mq{fail_ratio, tria_pct, over}(걸린 형상만, 순위 경고 근거 — compare.json 에 기록)."""
    if _bs(c, "bs_mq") != "shapes":
        return
    rq = _shape(c)["mesh_route"]["rank_quality"]
    for r in shapes:
        x = res.get(r["id"]) or {}
        if x.get("status") == "READY" and x.get("quality"):
            fl = mroute.rank_flag(x["quality"], rq)
            if fl:
                x["mq"] = fl


def _cmp_mesh0(c: Ctx, echo) -> dict:
    """BD_MESH0 ④: 모든 STEP 같은 gmsh 프로필(SC-D-5)·형상별 병렬(run.parallel, SC-D-9). 기준 실패 → 작업 실패
    (MESH_FAILED·MESH_TOO_LARGE), 기준 크기(SC-D-7a) 불일치 → SIZE_MISMATCH. 그 밖 형상 실패 → FAILED_MESH(진행)."""
    from concurrent.futures import ThreadPoolExecutor
    c.progress(0)
    shapes = _cmp_shapes(c)
    steps = [r for r in shapes if r.get("rel")]                 # gmsh 또는 메시 입력으로 메시를 만들 형상(case 제외)
    ver, gm_ok = None, False
    if any(r.get("source", "step") == "step" for r in steps):  # gmsh 확인은 STEP 형상이 있을 때만(C2-D-16)
        gm_ok, ver = mg.available()
        if not gm_ok:
            raise EslError("GMSH_UNAVAILABLE", "gmsh 가 없어 ④ 형상 메시를 만들 수 없음")
    props = _cmp_props(c)
    prof = sc.compare_profile(c.cfg)
    ccfg = sc.compare_cfg(c.cfg)
    h = mg.check_h(float(prof["size_mm"]), prof)
    mode, lad = _cmp_mode(c)
    remesh_ok = gm_ok and bool({"remesh", "freeform"} & set(lad)) and _remesh_ready(c)   # v0.16.3 freeform 도 importStl
    avail = None
    if mode == "auto" and any(s.startswith("refine_") for s in lad):
        from esl.mech.shell import available_memory_bytes
        avail = available_memory_bytes()
    par = max(1, min(int(c.cfg["run"]["parallel"]), len(steps) or 1))
    echo(f"[bd_mesh0] ④ gmsh {ver or '-'} 프로필 h {h:g} mm · 최소 {h * float(prof['min_size_factor']):g} mm · 곡률 "
         f"{int(prof['curvature_n'])} · 경계 확장 {prof.get('extend_from_boundary')} · OCC 정리 {prof.get('occ_fix_small')} — "
         f"형상 {len(steps)}개 동시 {par}")
    if mode != "cad":
        echo(f"[bd_mesh0] 메시 방식 {mode}" + (f" · 사다리 {' → '.join(lad)}" if mode == "auto" else "")
             + ("" if remesh_ok or not ({"remesh", "freeform"} & set(lad)) else " (재메시 사용 불가 — 건너뜀)"))
    res: dict[str, dict] = {}
    done = [0]
    c._cmp_echo = echo                                  # v0.17.4 C2-D-39 사다리 단계·하위 프로세스 진행 줄
    if steps:
        with ThreadPoolExecutor(max_workers=par, thread_name_prefix="esl-cmp-mesh") as pool:
            futs = {pool.submit(_cmp_mesh_shape, c, r, h, ccfg, props, mode, lad, remesh_ok, avail): r["id"]
                    for r in steps}   # 기준이 먼저(id 순)
            for f, did in futs.items():
                r = f.result()
                res[did] = r
                done[0] += 1
                nm = _cmp_name(c, did)
                if r["status"] == "READY":
                    qy = r["quality"]
                    df = r.get("defeature") or {}
                    echo(f"[{did} {nm}] {_method_echo(r, h)} {float(r.get('seconds') or 0):.0f} s {r['n_elems']} 요소 · quad "
                         f"{r['quad_ratio']:.3f} · 품질 Fail {qy['fail_elems']}({qy['fail_ratio'] * 100:.2f} %) Warn "
                         f"{qy['warn_elems']} · 구멍 메움 {df.get('filled', 0)}·둘레 조정 {df.get('hole_sized', 0)}"
                         + (f" · 폴백 면 {qy['fallback_faces']}개(id {', '.join(map(str, qy['fallback_face_ids']))})"
                            if qy.get("fallback_faces") else ""))
                    for f in (r.get("mesh_fallback") or {}).get("faces") or []:
                        cc = f.get("center") or [0, 0, 0]
                        echo(f"[{did} {nm}]   면 {f['failed_id']}({f['type']}, 중심 {cc[0]:g},{cc[1]:g},{cc[2]:g} mm) → "
                             f"{mg.fallback_label(f)} · 처음 오류: {f['errors'][0]}")
                else:
                    echo(f"[{did} {nm}] {r['status']} {r['code']}: {_ladder_fail_text(r)}")
                if r.get("cad_error"):
                    for a in r.get("attempts") or []:
                        echo(f"[{did} {nm}]   사다리 {a['stage']}" + (f" ×{a['factor']:g}" if a.get("factor") else "")
                             + (f" h {a['h_mm']:g} mm" if a.get("h_mm") else "") + f" → {a['status']}"
                             + (f" {a['code']}" if a.get("code") else "") + (f" ({a['reason']})" if a.get("reason") else ""))
                if did == BASELINE and r["status"] != "READY":
                    for g in futs:
                        g.cancel()
                    raise EslError(r["code"], f"기준 형상 메시 실패: {_ladder_fail_text(r)}")
                c.progress(5 + 75 * done[0] / len(steps))
    ref = next(r for r in shapes if r["id"] == BASELINE)
    ref_src = "case" if ref["source"] == "case" else "step"     # 기준 출처 step|case(메시 입력 기준도 step — §3 불변)
    if ref["source"] == "case":
        mj = U.read_json(os.path.join(_cmp_mesh_dir(c, BASELINE), mg.MESH_JSON))
        res[BASELINE] = {"id": BASELINE, "status": "READY", "code": None, "message": None, "n_nodes": mj["n_nodes"],
                         "n_elems": mj["n_elems"], "quad_ratio": mj["quad_frac"], "seconds": None,
                         "quality": _cmp_quality(c, mg.load_mesh(_cmp_mesh_dir(c, BASELINE))), "defeature": None,
                         "warnings": []}
    ents = c.entries(raw=False)
    ref_mesh = mg.load_mesh(_cmp_mesh_dir(c, BASELINE))
    t, size_info = sc.template_base(ref_mesh, ents, c.ocfg["size"], inch=c.D.get("inch"),
                                    source={"reference": ref["source"], "name": ref["name"]})
    prof_rec = {k: prof.get(k) for k in ("size_mm", "curvature_n", "min_size_factor", "extend_from_boundary",
                                         "occ_fix_small", "feature_angle", "algorithm", "occ_sew_faces")}
    prof_rec["defeature"] = {k: v for k, v in (c.cfg["compare"].get("defeature") or {}).items()
                             if k not in DEFEAT_NEW_KEYS_V0161}   # v0.16.1 새 키 제외(SR-D-21b — base.json 바이트 불변)
    bm = sc.save_base(t, c.p("prep"), "compare", c.writer,
                      extra={"props": props, "h": h, "gmsh_version": ver, "reference_source": ref_src,
                             "profile": prof_rec, "profile_sha256": ev.config_hash(prof_rec)})
    warns = list(size_info.get("warnings") or [])
    infos = _cmp_mesh_notes(c, shapes, res, ref_mesh, h, warns)
    if _shape(c) is not None:                           # v0.21.0 SH-21·22: 완화 직행 정보 + 메시 품질 순위 표시(새 스냅샷만)
        infos += _cmp_route_infos(c, shapes, res)
        _cmp_mq_flags(c, shapes, res)
    for r in shapes:
        x = res[r["id"]]
        qy = x.get("quality")
        if qy and qy["over_limit"]:
            warns.append(f"SHAPE_QUALITY_FAIL: {r['id']} {r['name']} 품질 Fail 요소 {qy['fail_elems']}개 "
                         f"({qy['fail_ratio'] * 100:.2f} % > {qy['max_fail_ratio'] * 100:g} %) — 차단 아님")
        if x.get("cad_relaxed") or x.get("large"):        # v0.17.4 C2-D-32·33·36 고른 경로 + 단계별 초
            warns.append(_cmp_path_warn(r, x))
        if qy and qy.get("fallback_faces"):
            warns.append(f"MESH_FACE_FALLBACK: {r['id']} {r['name']} 면 {qy['fallback_faces']}개(gmsh 면 id "
                         f"{', '.join(map(str, qy['fallback_face_ids']))})를 면 폴백("
                         f"{', '.join(qy.get('fallback_stages') or []) or '다른 2D 알고리즘·제약 해제'})으로 메시 — "
                         "그 면 주변 요소 모양이 다른 형상과 다를 수 있음(mesh.json mesh_fallback)")
    doc = {"schema": "esl/doe_compare/1", "reference_source": ref_src, "profile": prof_rec, "h": h,
           "gmsh_version": ver, "frame_sha256": ev.config_hash(t.frame),
           "shapes": [{"id": r["id"], "name": r["name"], "file_name": r.get("file_name"), "reference": r["reference"],
                       "source": r["source"], **{k: v for k, v in res[r["id"]].items() if k != "id"}} for r in shapes]}
    bad = [r for r in shapes if r["id"] != BASELINE and res[r["id"]].get("status") != "READY"]
    if bad:                                             # v0.17.4 C2-D-41 형상 메시 실패 = 맨 앞 경고(차단 수준 표시)
        warns.insert(0, "COMPARE_SHAPES_FAILED: 비교 형상 " + f"{len(bad)}/{len(shapes) - 1}개 메시 실패 — 비교에서 빠짐: "
                     + "; ".join(f"{r['id']} {r['name']} {res[r['id']].get('code')}" for r in bad))
    doc["warnings"] = warns
    if mode != "cad":                                   # v0.16.0(cad = 키 없음 — v0.15.x 와 같은 문서)
        doc["mesh_mode"] = mode
        doc["mesh_ladder"] = lad
    c.write_json(os.path.join("prep", sc.COMPARE_JSON), doc)
    inp = U.read_json(c.p("prep", "input.json"))
    inp.update(size=size_info, props=props, mesh_size_mm=h, gmsh_version=ver)
    inp["warnings"] = list(inp.get("warnings") or []) + warns
    if infos:
        inp["info"] = list(inp.get("info") or []) + infos
    c.write_json(os.path.join("prep", "input.json"), inp)
    nf = sum(1 for r in doc["shapes"] if r["status"] != "READY")
    echo(f"[bd_mesh0] 기준 d000 노드 {bm['n_nodes']} · 요소 {bm['n_elems']}, 형상 메시 실패 {nf}개")
    n_cmp = len(shapes) - 1
    need = int((c.cfg.get("compare") or {}).get("min_ready_shapes", 1) or 0)
    if n_cmp > 0 and need > 0 and n_cmp - len(bad) < min(need, n_cmp):   # C2-D-41 비교할 형상이 없음 → 단계 실패
        raise EslError("COMPARE_NO_SHAPES", f"비교 형상 메시 성공 {n_cmp - len(bad)}/{n_cmp}개 < 필요 {min(need, n_cmp)}개"
                                            f"(bead_doe.compare.min_ready_shapes) — " + _ladder_fail_text(res[bad[0]['id']])[:300])
    c.progress(100)
    out = {"files": [f"prep/{sc.COMPARE_JSON}", "prep/base_mesh.npz", "prep/base.json"], "warnings": warns,
           "h": h, "n_failed": nf}
    if infos:
        out["info"] = infos
    return out
