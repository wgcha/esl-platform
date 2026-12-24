"""격자 지그 풀이 틀 — 준비(Case 지그 → 원천 묶음 → 격자 값) · 형상 1개 실행 어댑터 · 묶음 합치기 · 강제 경고 자리 값
(계약 docs/contracts/esl_library_xcompare_jig.md §3.1, 결정 D-0.25.4-5 — 모드 무관 독립 모듈, AGENTS.md D-0.20.0-CODE).

호출자 둘: 강성 스터디(``esl.doe.stages`` 의 ``_jg_prep``·``_jg_shape`` — 파일 쓰기·설정 검증·d000 재현·순위·문구는 그쪽)와
라이브러리 비교(``esl.library.xcompare`` 지그 출처 cross 칸). 이 모듈은 **본문 이동 + 인수화만**(식·순서·합 순서·동률 규칙 불변 —
스터디 산출물 바이트 불변은 tests/doe/golden_v0254_c1 지문 골든·기존 골든으로 확인).

- 파일 IO·설정 해석·``Ctx``·시나리오/계획 이름 없음: 찾기(``source_load.find``)와 하중 전달(``load_fn``)은 호출자가 준다.
- import = numpy · 표준 라이브러리 · ``esl.errors`` · ``esl.mech.{grid_map, jig, jig_bc}`` · ``esl.doe.load_transfer`` ·
  ``esl.library.normalize`` 만(``esl.doe`` DEFAULTS·stages·scenario·``esl.library.{source_load, xcompare}``·pipeline·플랫폼 금지 —
  V-0254-20 정적 검사).
"""
from __future__ import annotations

import hashlib
import json

import numpy as np

from esl.doe import load_transfer as ltm
from esl.errors import EslError

# 형상 하중 진단 행 키(셀 전달 info per_esl 에서 그대로) — 스터디 run/designs/<did>/jig_grid.json methods[].entries[].load
LOAD_KEYS = ("dF_rel_before", "dM_rel_before", "dF_rel", "dM_rel", "corr_rel", "small_frac", "n_cells_loaded")
BC_ID_KEYS = ("bc_node", "sp_node")


# ---------------------------------------------------------------- 준비 (stage_jig_grid._jg_prep 본문)
def mesh_of_raw(raw: dict) -> dict:
    """엔트리 raw → 격자 지그 메시 사전(노드·좌표·연결·두께·재료)."""
    return {k: raw[k] for k in ("node_id", "x0", "conn", "elem_type", "thickness", "E", "nu")}


def sup_x(raw: dict) -> np.ndarray | None:
    """엔트리 3-2-1(dof 길이 3·2·1 순) A 좌표 — 진단 sup_shift_mm."""
    ids = np.asarray(raw.get("support_node_id", []), dtype=np.int64)
    dofs = [str(d) for d in np.asarray(raw.get("support_dof", [])).tolist()]
    if ids.size != 3:
        return None
    nid = np.asarray(raw["node_id"], dtype=np.int64)
    o = sorted(range(3), key=lambda i: -len(dofs[i]))
    return np.asarray(raw["x0"], dtype=np.float64)[np.searchsorted(nid, ids[o])]


def index_bc(bc_ids: dict, node_id, what: str = "Case") -> dict:
    """구속 사전(``source_load.find`` 의 bc — bc_node·sp_node = 노드 ID) → 같은 사전, 두 키만 엔트리 노드 인덱스로.
    메시 밖 노드 = MODEL_MISMATCH."""
    nid = np.asarray(node_id, dtype=np.int64)
    bci = dict(bc_ids)
    for k in BC_ID_KEYS:
        ids = np.asarray(bc_ids[k], dtype=np.int64)
        pos = np.searchsorted(nid, ids)
        if ids.size and (np.any(pos >= nid.size) or np.any(nid[pos.clip(0, nid.size - 1)] != ids)):
            raise EslError("MODEL_MISMATCH", f"{what} 구속 노드가 엔트리 메시 밖")
        bci[k] = pos.astype(np.int64)
    return bci


def frame_disp(raw: dict, P, frames) -> dict:
    """엔트리 1개의 프레임 열 변위(METHODS.frame): part = u_rel(파트 Kabsch — Case 목표), jig_kabsch = jig.target_disp."""
    from esl.mech import jig as mj
    u = np.asarray(raw["u_rel"], dtype=np.float64)[:, :3]
    out = {}
    for fr in frames:
        if fr == "part":
            out[fr] = u
        else:
            out[fr] = np.asarray(mj.target_disp(raw["x0"], u, np.asarray(P, dtype=np.int64),
                                                np.ones(u.shape[0], bool))["u_tgt"], dtype=np.float64)
    return out


def source_groups(items: list, methods) -> tuple[list, list]:
    """원천 묶음(esl_jig_grid_map §1.2): (메시 sha, tie 집합 sha, tie_dofs, 스프링 파라미터)가 같은 엔트리끼리. 같은 묶음 안 스프링
    방식 sp_k 가 다르면(1e-9 상대) 그 엔트리·그 방식만 뺀다.

    items = [{"entry_id", "raw", "frame", "found": {src: {"doc", "f", "bc"(index_bc 결과)}}}] — 찾기는 호출자 몫(입력 순서 = 묶음 순서).
    methods = 쓸 방식(jig_bc.METHODS 키 — 호출자가 고른 ok 방식). ``found`` 는 뺀 (엔트리, 방식) 만큼 줄어든다(호출자 사전 그대로).
    반환 (groups[{key, eids, items, P, td, tr, tie_dofs, spring, spring_rows{src: (sp_node, sp_k)}}], dropped[(eid, method, why)])."""
    from esl.mech import grid_map as gm
    from esl.mech import jig_bc
    groups: list = []
    gkey: dict = {}
    for it in items:
        eid = str(it["entry_id"])
        found = it["found"]
        srcs_e = [jig_bc.METHODS[m]["src"] for m in methods if jig_bc.METHODS[m]["src"] in found]
        if not srcs_e:
            continue
        sp_src = [s_ for s_ in srcs_e if jig_bc.METHODS[next(m for m in methods if jig_bc.METHODS[m]["src"] == s_)]
                  ["tie_stiff"] != "hard"]
        tsrc = sp_src[0] if sp_src else srcs_e[0]
        P, td_, tr_ = gm.case_tie(found[tsrc]["bc"])
        jd0 = found[tsrc]["doc"]
        spj = found[sp_src[0]]["doc"].get("spring") if sp_src else None
        spk = None if spj is None else {k: spj.get(k) for k in ("k_mode", "alpha", "k_value")}
        key = (ltm.mesh_sha(mesh_of_raw(it["raw"])), hashlib.sha256(np.ascontiguousarray(P).tobytes()).hexdigest(),
               str(jd0.get("tie_dofs")), json.dumps(spk, sort_keys=True))
        if key not in gkey:
            gkey[key] = len(groups)
            groups.append({"key": key, "eids": [], "items": [], "P": P, "td": td_, "tr": tr_,
                           "tie_dofs": str(jd0.get("tie_dofs")), "spring": spk, "spring_rows": {}})
        groups[gkey[key]]["eids"].append(eid)
        groups[gkey[key]]["items"].append(it)
    dropped: list = []
    for g in groups:
        fd = {str(it["entry_id"]): it["found"] for it in g["items"]}
        for m in methods:
            row = jig_bc.METHODS[m]
            src = str(row["src"])
            if row["tie_stiff"] == "hard":
                continue
            rep = next((eid for eid in g["eids"] if src in fd[eid]), None)
            if rep is None:
                continue
            b0 = fd[rep][src]["bc"]
            g["spring_rows"][src] = (np.asarray(b0["sp_node"], dtype=np.int64), np.asarray(b0["sp_k"], dtype=np.float64))
            for eid in g["eids"]:
                if eid == rep or src not in fd[eid]:
                    continue
                b1 = fd[eid][src]["bc"]
                same = (np.array_equal(np.asarray(b1["sp_node"]), np.asarray(b0["sp_node"]))
                        and np.allclose(np.asarray(b1["sp_dir"]), np.asarray(b0["sp_dir"]), rtol=0, atol=1e-12))
                k0, k1 = np.asarray(b0["sp_k"], dtype=np.float64), np.asarray(b1["sp_k"], dtype=np.float64)
                dmax = float(np.max(np.abs(k1 - k0) / np.maximum(np.abs(k0), 1e-300))) if same else float("inf")
                if dmax > 1e-9:                                  # 같은 묶음 sp_k 불일치 = 그 엔트리만 그 방식 빠짐(§1.2)
                    fd[eid].pop(src)
                    dropped.append((eid, m, f"같은 묶음인데 Case 스프링 k 가 다름(최대 상대차 {dmax:.2e})"))
    return groups, dropped


def build(group: dict, cell_mm: float, methods) -> tuple[dict, dict, dict]:
    """묶음 1개 → 격자 값(``grid_map.build_group``) + 저장 배열(``group_arrays`` + 방식마다 f_<src>·cellF_<src>·cellM_<src>·ok_<src>) +
    묶음 문서 조각(mesh_sha·tie_sha·tie_dofs·spring·entry_ids·n_tie·n_clusters·h_T·n_vox — npz 경로·sha256 는 호출자가 씀).
    methods = 쓸 방식(프레임 열 = 그 방식들의 METHODS.frame 합집합)."""
    from esl.library import normalize as nz
    from esl.mech import grid_map as gm
    from esl.mech import jig_bc
    s = float(cell_mm)
    frames = sorted({str(jig_bc.METHODS[m]["frame"]) for m in methods})
    its = group["items"]
    raw0 = its[0]["raw"]
    mesh_A = mesh_of_raw(raw0)
    fr_A = its[0]["frame"]
    K = len(group["eids"])
    Ufr = {fr: np.stack([frame_disp(it["raw"], group["P"], [fr])[fr] for it in its], axis=0) for fr in frames}
    G = gm.build_group(mesh_A, fr_A, s, group["P"], group["td"], group["tr"], Ufr, group["spring_rows"], sup_x=sup_x(raw0))
    arr = gm.group_arrays(G)
    XA = np.asarray(raw0["x0"], dtype=np.float64)
    nxy = (G["GF"]["nx"], G["GF"]["ny"])
    for m in methods:
        src = str(jig_bc.METHODS[m]["src"])
        F = np.zeros((K, XA.shape[0], 3))
        cF = np.zeros((K, nxy[0], nxy[1], 3))
        cM = np.zeros((K, nxy[0], nxy[1], 3))
        for k, it in enumerate(its):
            if src in it["found"]:
                F[k] = it["found"][src]["f"]
                gs = nz.grid_summary(XA, F[k], nxy[0], nxy[1], fr=fr_A, top_n=0)
                cF[k] = np.asarray(gs["cell_F_loc"]).reshape(nxy[0], nxy[1], 3)
                cM[k] = np.asarray(gs["cell_M_loc"]).reshape(nxy[0], nxy[1], 3)
        arr[f"f_{src}"], arr[f"cellF_{src}"], arr[f"cellM_{src}"] = F, cF, cM
        arr[f"ok_{src}"] = np.asarray([src in it["found"] for it in its], dtype=bool)
    gdoc = {"mesh_sha": group["key"][0], "tie_sha": group["key"][1], "tie_dofs": group["tie_dofs"],
            "spring": group["spring"], "entry_ids": list(group["eids"]), "n_tie": int(group["P"].size),
            "n_clusters": int(G["skel"]["n_q"]), "h_T": float(G["skel"]["h_T"]), "n_vox": int(G["field"]["key"].shape[0])}
    return G, arr, gdoc


# ---------------------------------------------------------------- 형상 1개 실행 (stage_jig_grid._jg_shape 묶음 몸통)
def run_group(mesh_S, sup_idx, G: dict, arrays, eids, *, raws: dict, methods, cell_mm: float, placement: dict, frame_A,
              frame_dst, load_fn, tie_dofs: str, jig_params: dict, cfg: dict, solver_cfg, omega=None, ev_mask=None, keep_u: bool = False,
              values: list | None = None, marks_max: int | None = None) -> dict:
    """묶음 1개를 형상 1개에: 배치(ŷ·R — frame 배치는 원본 frame_A·형상 frame_dst 를 붙임) · 방식마다 하중 = ``load_fn(src_loads,
    ("cell", cell_mm))``(셀 전달 — 스터디 = ``_plan_loads``, 라이브러리 = ``load_transfer.run_transfer_plan``) · 강제 부여 구멍
    가장자리(cfg.tie_force 가 있을 때) · ``grid_map.run_shape``.

    arrays = 묶음 저장 배열(f_<src>·ok_<src>), raws = {eid: 엔트리 raw}(src_load·구멍 가장자리), tie_dofs = 묶음 Case tie 성분,
    jig_params = {normal_kink_deg, aux321_dup_deg}. values = run_shape values 목록 | 그 목록을 돌려주는 함수(하중 전달 뒤 호출) | None. 반환 {res(run_shape 결과), loads{src: [(eid, F)]}, load{src: {eid: LOAD_KEYS 행}}, Xs_A, R}."""
    from esl.mech import grid_map as gm
    from esl.mech import jig_bc
    srcs = [str(jig_bc.METHODS[m]["src"]) for m in methods]
    e0 = str(eids[0])
    plc = placement if placement.get("kind") != "frame" else {**placement, "src_frame": frame_A, "dst_frame": frame_dst}
    Xs_A = ltm.unplace_points(np.asarray(mesh_S["x0"], dtype=np.float64), plc)
    R = ltm.placement_rotation(plc)
    R = np.eye(3) if R is None else np.asarray(R, dtype=np.float64)
    loads: dict = {}
    lrows: dict = {}
    for src in srcs:
        okv = np.asarray(arrays[f"ok_{src}"], bool) if f"ok_{src}" in arrays else np.ones(len(eids), bool)
        sl = [ltm.src_load(eid, raws[eid], np.asarray(arrays[f"f_{src}"][k], dtype=np.float64), frame_A)
              for k, eid in enumerate(eids) if okv[k]]
        if not sl:
            continue
        L, info = load_fn(sl, ("cell", float(cell_mm)))
        loads[src] = L
        for p in info["per_esl"]:
            lrows.setdefault(src, {})[str(p["entry_id"])] = {k: p.get(k) for k in LOAD_KEYS}
    params = {"tie_dofs": tie_dofs, "kink_deg": float(jig_params["normal_kink_deg"]), "dup_deg": float(jig_params["aux321_dup_deg"]),
              "frame_A": frame_A, "frame_dst": frame_dst, "sup_x": G.get("sup_x")}
    if callable(values):                                  # 수렴 진단 값 목록을 하중 뒤에 만들게(스터디 — 전달 캐시 순서 그대로)
        values = values()
    rim = None
    if cfg.get("tie_force") is not None:                  # 통합 INT-11: Case 체결부 구멍 가장자리(골격 점 ∩ A 자유 변) — 강제 부여 설정만
        rim = np.isin(np.asarray(G["skel"]["idx"], dtype=np.int64), gm.free_edge_nodes(mesh_of_raw(raws[e0])))
    res = gm.run_shape(mesh_S, sup_idx, loads, G["skel"], G["field"], G["GF"], R, Xs_A, methods=methods, entries=list(eids),
                       params=params, cfg=cfg, solver_cfg=solver_cfg, spring=G["spring"], omega=omega, ev_mask=ev_mask,
                       keep_u=keep_u, values=values, marks_max=marks_max if cfg.get("tie_force") is not None else None,
                       rim_A=rim)
    return {"res": res, "loads": loads, "load": lrows, "Xs_A": Xs_A, "R": R, "eids": [str(e) for e in eids]}


def merge(results: list, cfg: dict | None, srcs, *, keep_u: bool = False, recon: list | None = None) -> dict:
    """묶음 결과(``run_group`` 반환 목록 — 묶음 순서) → 형상 결과 {methods{src: {status, code, err, rows{eid}, pattern_sha, shared}},
    maps, map(``merge_map``), factor{n, seconds}, load{src: {eid: 행}}, bc{src: {eid: BC}}, u{src: {eid}}, loads?{src: {eid: F}}
    (keep_u), recon{src: {eid}}(호출자가 묶음마다 만든 값 — recon[i] = 묶음 i 의 {src: {eid: 값}}), values{key: {src: {eid}}},
    rcfs?(keep_u), force_nodes?}. 한 방식이 어느 묶음에서든 실패하면 그 방식 status = failed(첫 실패 코드)."""
    out: dict = {"methods": {}, "maps": [], "factor": {"n": 0, "seconds": 0.0}, "load": {}, "bc": {}, "u": {}, "loads": {},
                 "recon": {}, "values": {}}
    for src in srcs:
        out["methods"][src] = {"status": "ok", "code": None, "err": None, "rows": {}, "pattern_sha": None, "shared": False}
    for gi, gr in enumerate(results):
        res, eids = gr["res"], gr["eids"]
        for src in srcs:
            for eid, row in (gr["load"].get(src) or {}).items():
                out["load"].setdefault(src, {})[eid] = row
            if keep_u and src in gr["loads"]:
                out["loads"].setdefault(src, {}).update({str(k_): F for k_, F in gr["loads"][src]})
        out["maps"].append(res["map"])
        if res.get("force_nodes") is not None:                # v0.25.2 강제로 붙인 형상 노드(3D 지지 표식 via force)
            out["force_nodes"] = np.union1d(out.get("force_nodes", np.zeros(0, np.int64)), res["force_nodes"])
        out["factor"]["n"] += res["factor"]["n"]
        out["factor"]["seconds"] += res["factor"]["seconds"]
        rc = (recon[gi] if recon is not None and gi < len(recon) else None) or {}
        for src in srcs:
            rm = res["methods"][src]
            om = out["methods"][src]
            if rm["status"] != "ok" and om["status"] == "ok":
                om.update(status="failed", code=rm["code"], err=rm["err"])
            om["rows"].update(rm["rows"])
            om["pattern_sha"] = om["pattern_sha"] or rm.get("pattern_sha")
            om["shared"] = bool(om["shared"] or rm.get("shared"))
            if src in res["bc"]:
                out["bc"].setdefault(src, {}).update({eid: res["bc"][src] for eid in eids})
            if keep_u:                                            # v0.25.1 씬 C 기여도: 엔트리 BC·반력·스프링 힘(보관만)
                out.setdefault("rcfs", {}).setdefault(src, {}).update(((res.get("rcfs") or {}).get(src) or {}))
            for eid, u in ((res.get("u") or {}).get(src) or {}).items():
                out["u"].setdefault(src, {})[eid] = u
                if eid in (rc.get(src) or {}):
                    out["recon"].setdefault(src, {})[eid] = rc[src][eid]
            for key, vv in (res.get("values") or {}).items():
                for eid, rv in (vv.get(src) or {}).items():
                    out["values"].setdefault(key, {}).setdefault(src, {})[eid] = rv
    out["map"] = merge_map(out["maps"], cfg) if out["maps"] else None
    out["factor"]["seconds"] = round(out["factor"]["seconds"], 3)
    return out


def merge_map(maps: list, cfg: dict | None = None) -> dict:
    """묶음별 map → 형상 map(합·최악). v0.25.2 강제 진단 키(n_force·n_far·force·ref·marks — 있을 때만)도 합침."""
    if len(maps) == 1:
        return maps[0]
    tie = [m_["tie"] for m_ in maps]
    smp = [m_["sample"] for m_ in maps]
    fk = None
    if all("n_force" in x for x in tie):
        marks = sorted([mk for x in tie for mk in x.get("marks") or []], key=lambda mk: mk["q"])
        dd = sorted(float(mk["dist"]) for mk in marks if mk.get("dist") is not None)
        fs = [x.get("force") or {} for x in tie]
        n_cl = sum(int(x.get("n_clusters") or 0) for x in tie)
        n_f = sum(int(x["n_force"]) for x in tie)
        n_m = sum(int(x.get("n_miss") or 0) for x in tie)
        n_far = sum(int(x.get("n_far") or 0) for x in tie)
        frac = float((cfg or {}).get("tie_miss_frac_max", 0.1))

        def pick(k, f):
            v = [x.get(k) for x in fs if x.get(k) is not None]
            return f(v) if v else None
        fk = {"n_force": n_f, "n_far": n_far,
              "force": {"dist_min_mm": pick("dist_min_mm", min), "dist_med_mm": float(np.median(dd)) if dd else None,
                        "dist_max_mm": pick("dist_max_mm", max), "shift_max_mm": pick("shift_max_mm", max),
                        "far_mm": fs[0].get("far_mm"), "limit_mm": fs[0].get("limit_mm")},
              "ref": bool(any(x.get("ref") for x in tie) or (n_cl and (n_f + n_m) / n_cl > frac) or n_far >= 1),
              "marks": marks}
        if any(x.get("marks_truncated") for x in tie):
            fk["marks_truncated"] = True
        shs = [x["shift"] for x in tie if x.get("shift")]
        if shs:                                             # 통합 INT-11: 묶음별 구멍 위치 어긋남 중 가장 큰 것
            fk["shift"] = max(shs, key=lambda d: float(d["mm"]))

    def mn(xs):
        xs = [x for x in xs if x is not None]
        return min(xs) if xs else None

    def mx_(xs):
        xs = [x for x in xs if x is not None]
        return max(xs) if xs else None
    t_ = {k: sum(int(x.get(k) or 0) for x in tie) for k in ("n_clusters", "n_miss", "n_snap", "n_reject_normal", "n_captured")}
    t_.update(r_cap_mm=mx_([x.get("r_cap_mm") for x in tie]), h_S=mx_([x.get("h_S") for x in tie]),
              area_ratio_min=mn([x.get("area_ratio_min") for x in tie]), area_ratio_max=mx_([x.get("area_ratio_max") for x in tie]),
              k_scale_min=mn([x.get("k_scale_min") for x in tie]), k_scale_max=mx_([x.get("k_scale_max") for x in tie]))
    if fk is not None:
        t_.update(fk)
    s_ = {k: sum(int(x.get(k) or 0) for x in smp) for k in ("n_pts", "n_const", "n_expand", "n_outside", "n_normal_relax")}
    s_["max_dist"] = mx_([x.get("max_dist") for x in smp]) or 0.0
    return {"tie": t_, "sample": s_, "frame_shift_mm": mx_([m_.get("frame_shift_mm") for m_ in maps]),
            "sup_shift_mm": mx_([m_.get("sup_shift_mm") for m_ in maps])}


# ---------------------------------------------------------------- 강제 경고 문구 자리 값 (stage_jig_grid._jg_force_fields·_jg_shift_fields·_jg_fmt)
def fmt(v, f: str = ".3g") -> str:
    return "–" if v is None else format(float(v), f)


def force_slots(tt: dict, far_default) -> dict:
    """§3.5 강제 경고 문구 자리 값(형상 경고·스터디 요약·라이브러리 칸 경고 공용 — 같은 숫자). far_default = 진단에 far_mm 가
    없을 때의 먼 강제 임계(설정 tie_force_far_warn_mm)."""
    fd = tt.get("force") or {}
    n_cl = int(tt.get("n_clusters") or 0)
    n_f = int(tt.get("n_force") or 0)
    ks = ""
    if tt.get("k_scale_min") is not None:
        ks = f" · 스프링 배율 {fmt(tt.get('k_scale_min'))}~{fmt(tt.get('k_scale_max'))}"
    far = fd.get("far_mm") if fd.get("far_mm") is not None else far_default
    return {"n_force": n_f, "n_clusters": n_cl, "pct": f"{(n_f / n_cl * 100.0) if n_cl else 0.0:.0f}",
            "dmin": fmt(fd.get("dist_min_mm")), "dmed": fmt(fd.get("dist_med_mm")),
            "dmax": fmt(fd.get("dist_max_mm")), "far": f"{float(far):g}", "n_far": int(tt.get("n_far") or 0),
            "lo": fmt(tt.get("area_ratio_min")), "hi": fmt(tt.get("area_ratio_max")), "kscale": ks,
            "ref": " — 지그 순위는 참고용입니다" if tt.get("ref") else ""}


def shift_slots(sh: dict) -> dict:
    v = [float(x) for x in sh.get("vec") or (0.0, 0.0, 0.0)]
    return {"mm": fmt(sh.get("mm")), "n": int(sh.get("n") or 0), "n_rim": int(sh.get("n_rim") or 0),
            "tol": fmt(sh.get("tol_mm")), "vec": ", ".join(f"{x:+.3g}" for x in v)}
