"""강성 스터디 단계 — 노드 힘 출처(경계력·내력 ESL): 출처 찾기·준비·안 평가, 재현 비교(출처 표 NODAL_SOURCES 는 stage_sources).
층: 아래(쓰는 것) = stage_common·stage_load·stage_stiffness·stage_region·stage_sources.
위(쓰는 곳) = stage_scene·stage_nodal_view·진입점 stages.
계약: esl_bforce.md §5·§6, esl_fint.md §5.
"""
from __future__ import annotations

import os

import numpy as np

from esl.doe import evaluate as ev
from esl.doe import load_transfer as ltm
from esl.doe.stage_common import BASELINE, Ctx, _is_step_base, _lt, _lt_plan, design_dir
from esl.doe.stage_load import _lt_h, _plan_loads
from esl.doe.stage_region import _ev_mask
from esl.doe.stage_sources import NODAL_BY_KEY, _nf, _ns_cfg, _ns_on, _pk
from esl.doe.stage_stiffness import SM_REF_NPZ
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.24.0 노드 힘 출처 — 경계력·내력 ESL (esl_bforce.md §5·§6, esl_fint.md §5)
BF_PREP_JSON = "bforce.json"                       # prep/ (엔트리별 출처·등급) — 경계력 행 파일 이름(아래 표 file 열과 같음)
BF_LOADS_NPZ = "bforce_loads.npz"                  # prep/ (기준 메시 노드 하중 K×N×3)
BF_DESIGN_JSON = "bforce.json"                     # run/designs/<did>/ (안 사이드카 — result.json 불변)
BF_PREP_SCHEMA = "esl/doe_bforce_prep/1"           # 스키마는 노드 힘 출처 공통(진단 스키마 1개 — 문서 source 키로 구분)
BF_DESIGN_SCHEMA = "esl/doe_bforce_design/1"


def _bf_cfg(c: Ctx) -> dict:
    return _ns_cfg(c, NODAL_BY_KEY["bforce"])


def _bf_on(c: Ctx) -> bool:
    """경계력 ESL 계산 여부(호환 — _ns_on(경계력 행))."""
    return _ns_on(c, NODAL_BY_KEY["bforce"])


def _ns_mac_min(c: Ctx, ns: dict, pdoc: dict | None = None) -> float:
    """재현 MAC 경고 기준 = 엔트리 Case 가 재현을 평가할 때 쓴 값(04_esl/<file>.json recon.mac_min — 가장 엄격한 쪽), 없으면 설정 기본."""
    vals = [r["recon_mac_min"] for r in (pdoc or {}).get("entries") or [] if r.get("recon_mac_min") is not None]
    if vals:
        return float(max(vals))
    from esl.config import bforce_settings
    return float(bforce_settings({})["recon_mac_min"])


def _bf_region(c: Ctx):
    if _is_step_base(c):
        from esl.doe import step_graph as sg
        return sg.load_region(c.p("prep"))
    return None


def _ns_find(ns: dict, meta: dict, raw: dict) -> tuple[str | None, dict | None, str]:
    """엔트리의 출처 하중 찾기(읽기만, esl_bforce.md §5.2): 엔트리 스냅샷 04_esl → 같은 Case 의 runs/*/04_esl(최근순)·현재 04_esl 중
    <file>.npz 가 있고 노드 ID·변형(u_rel)이 엔트리와 같은 것. 반환 (04_esl 폴더 | None, <file>.json | None, 사유).
    v0.24.4 P3(esl_jig_case.md §9): 탐색은 공용 ``esl.library.source_load.find``(비드 최적화와 같은 함수) — 같은 순서·조건·문구."""
    from esl.library import source_load as srcl
    d, jd, _f, _bc, why = srcl.find(ns["key"], meta, raw, code=ns["code"], name=ns["name"], load=False)
    return d, jd, why


def _bf_find(meta: dict, raw: dict) -> tuple[str | None, dict | None, str]:
    return _ns_find(NODAL_BY_KEY["bforce"], meta, raw)


def _ns_entry(jd: dict) -> dict:
    """Case 출처 json → 엔트리 진단 값(블록 공통 필드 — 없는 값 null)."""
    rc = jd.get("recon") or {}
    fi = jd.get("fint") if isinstance(jd.get("fint"), dict) else {}
    pl = jd.get("plastic") if isinstance(jd.get("plastic"), dict) else {}
    sh = fi.get("shared_nodes") if isinstance(fi.get("shared_nodes"), dict) else {}
    return {"grade": jd.get("grade") or "none", "frame_index": (jd.get("frame") or {}).get("frame_index"),
            "mass_source": jd.get("mass_source"), "limits": list(jd.get("limits") or []),
            "eq_force_rel": ((jd.get("eq_raw") or {}).get("ref") or {}).get("force_rel"),
            "eq_moment_rel": ((jd.get("eq_raw") or {}).get("ref") or {}).get("moment_rel"),
            "abar_g": jd.get("abar_g"), "corr_rel": jd.get("corr_rel"),
            "sign_suspect": None if not isinstance(jd.get("sign_check"), dict) else bool(jd["sign_check"].get("suspect")),
            "recon_mac": rc.get("mac"), "recon_mac_min": rc.get("mac_min"), "recon_umax_err": rc.get("umax_err"),
            "reaction_rel": rc.get("reaction_rel"),
            "res_force_rel": (fi.get("residual") or {}).get("force_rel"),
            "res_moment_rel": (fi.get("residual") or {}).get("moment_rel"),
            "unbalanced": fi.get("unbalanced") if fi else None,
            "n_shared": sh.get("n_shared") if sh.get("status") == "ok" else None,
            "plastic_frac": pl.get("frac") if pl.get("status") == "ok" else None,
            "plastic_max": pl.get("max") if pl.get("status") == "ok" else None}


def _ns_prep(c: Ctx, ns: dict, t, bmeta: dict, fresh: bool = False) -> dict:
    """§5.2 엔트리 하중 → 기준 메시(계획 그대로 run_transfer_plan · legacy = 같은 노드 ID) → prep/<file>_loads.npz + prep/<file>.json.
    이미 있으면 읽기(fresh = 다시 계산 — 추가 계산 경로). 반환 prep 문서(status ok | unavailable | unsupported)."""
    pj, pz = c.p("prep", _nf(ns, "prep")), c.p("prep", _nf(ns, "loads"))
    if not fresh and os.path.isfile(pj):
        return U.read_json(pj)
    cfg = _ns_cfg(c, ns)
    grades = list(cfg.get("grades") or [])
    ents = c.entries(raw=True)
    rows, srcs = [], []
    code = ns["code"]
    for e_d, e in zip(c.D["entries"], ents):
        eid = str(e_d["id"])
        d, jd, why = _ns_find(ns, e.meta, e.raw)
        rec = {"entry_id": eid, "label": e_d.get("label") or eid[:8], **_ns_entry(jd or {}), "source": d, "sha256": None,
               "reason": None if d else why}
        if d is not None:
            rec["sha256"] = U.sha256_file(os.path.join(d, _nf(ns, "case_npz")))
            if rec["grade"] not in grades:
                rec["reason"] = f"{code}_GRADE_EXCLUDED: 등급 {rec['grade']} 는 설정 bead_doe.{ns['cfg']}.grades {grades} 밖"
            else:
                z = U.load_npz(os.path.join(d, _nf(ns, "case_npz")))
                srcs.append((eid, e, np.asarray(z["f"], dtype=np.float64)))
        rows.append(rec)
    doc = {"schema": BF_PREP_SCHEMA, "source": ns["key"], "status": "ok", "code": None, "reason": None, "entries": rows,
           "grades": grades, "loads_sha": None}
    bad = [r for r in rows if r["reason"]]
    if bad:
        doc.update(status="unavailable", code=bad[0]["reason"].split(":")[0], reason=bad[0]["reason"])
    else:
        nb = np.asarray(t.mesh["node_id"], dtype=np.int64)
        L, plan = _lt(c), _lt_plan(c)
        try:
            if L is not None:
                h = _lt_h(c, bmeta, t.mesh)
                reg = _bf_region(c)
                dst = ltm.dst_mesh(t.mesh, t.frame, reg if plan["mask"] != "none" else None, h)
                lsrc = [ltm.src_load(eid, e.raw, f, e.meta.get("frame"), None) for eid, e, f in srcs]
                loads, _info = _plan_loads(c, plan, BASELINE, dst, None, {}, srcs=lsrc)   # 공용 전달 자리 1곳(계획 그대로)
                F = np.stack([np.asarray(f, dtype=np.float64) for _, f in loads])
            else:
                for eid, e, f in srcs:
                    if not np.array_equal(np.asarray(e.raw["node_id"], dtype=np.int64), nb):
                        raise EslError(f"{code}_UNSUPPORTED", f"엔트리 {eid} 메시가 기준 메시와 다름(하중 전달 설정 없는 옛 스터디)")
                F = np.stack([f for _, _, f in srcs])
        except EslError as exc:
            doc.update(status="unavailable", code=exc.code if exc.code.startswith(code + "_") else f"{code}_TRANSFER_FAILED",
                       reason=f"{exc.code}: {exc.message}"[:500])
            F = None
        if F is not None:
            c.writer.makedirs(c.p("prep"))
            np.savez_compressed(c.writer.guard(pz), node_id=nb, entry_ids=np.array([x[0] for x in srcs]), f=F)
            doc["loads_sha"] = U.sha256_file(pz)
    c.write_json(os.path.join("prep", _nf(ns, "prep")), U.jsonable(doc))
    return doc


def _ns_loads(c: Ctx, ns: dict, mesh: dict) -> list:
    """prep 하중을 이 메시 노드 순서로(같은 위상 — 노드 ID 로) → [(entry_id, F)]."""
    z = U.load_npz(c.p("prep", _nf(ns, "loads")))
    nb = np.asarray(z["node_id"], dtype=np.int64)
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    if np.array_equal(nb, nid):
        pos = np.arange(nid.size)
    else:
        o = np.argsort(nb)
        pos = o[np.searchsorted(nb, nid, sorter=o).clip(0, nb.size - 1)]
        if not np.array_equal(nb[pos], nid):
            raise EslError(f"{ns['code']}_UNSUPPORTED", f"안 메시 노드가 기준 메시와 다름({ns['name']} 은 같은 메시 비교만)")
    return [(str(e), np.asarray(z["f"][k], dtype=np.float64)[pos]) for k, e in enumerate(z["entry_ids"].tolist())]


def _bf_loads(c: Ctx, mesh: dict) -> list:
    return _ns_loads(c, NODAL_BY_KEY["bforce"], mesh)


def _ns_design(c: Ctx, ns: dict, did: str, mesh: dict, sup: list, region, keep_u=()) -> tuple[dict, dict]:
    """§5.3 같은 3-2-1 지지로 K_d u = F(분해 +1) → 사이드카 run/designs/<did>/<file>.json. 반환 (문서, {entry: u}).
    새 스냅샷(평가 영역)이면 per_esl 에 umax_<pe>_ev."""
    pdoc = U.read_json(c.p("prep", _nf(ns, "prep")))
    loads = _ns_loads(c, ns, mesh)
    rkw = {"region": region} if region is not None else {}
    evm = _ev_mask(c, mesh)
    if evm is not None:
        rkw["eval_nodes"] = evm
    r = ev.evaluate(mesh, sup, loads, c.solver_cfg(), reaction_warn=c.cfg["solve"]["reaction_warn"], keep_u=list(keep_u),
                    **rkw)
    per = []
    for p in r["per_esl"]:
        x = {"entry_id": p["entry_id"], _pk(ns, "C"): p["C"], _pk(ns, "umax"): p["umax"], _pk(ns, "epsmax"): p["epsmax"],
             "reaction_rel": p["reaction_rel"]}
        if "umax_ev" in p:
            x[_pk(ns, "umax_ev")] = p["umax_ev"]
        per.append(x)
    doc = {"schema": BF_DESIGN_SCHEMA, "source": ns["key"], "did": did, "status": "OK", "loads_sha": pdoc.get("loads_sha"),
           "per_esl": per, "warnings": [w["code"] for w in r["warnings"]], "solve": r["stats"]}
    dd = design_dir(c, did)
    c.writer.makedirs(dd)
    U.write_json(c.writer.guard(os.path.join(dd, _nf(ns, "design"))), U.jsonable(doc))
    return doc, r["u"]


def _ns_apply(c: Ctx, ns: dict, t, bmeta: dict, did: str, mesh: dict, sup: list, region) -> None:
    """BD_EVAL 훅: 베이스라인이면 prep 하중을 먼저 만들고, OK 안의 출처 사이드카를 쓴다. 예외는 삼킴(안 평가·result.json 무영향 —
    BD_POST 가 없는 사이드카를 다시 계산)."""
    try:
        doc = _ns_prep(c, ns, t, bmeta, fresh=did == BASELINE) \
            if did == BASELINE or os.path.isfile(c.p("prep", _nf(ns, "prep"))) else None
        if doc is not None and doc.get("status") == "ok":
            _ns_design(c, ns, did, mesh, sup, region)
    except Exception:                                           # noqa: BLE001 — 출처 때문에 안 평가 실패 금지(BD_POST 재시도)
        pass


BLOCK_ENTRY_KEYS = ("entry_id", "label", "grade", "mass_source", "source", "eq_force_rel", "eq_moment_rel", "abar_g", "corr_rel",
                    "sign_suspect", "recon_mac", "recon_umax_err", "reaction_rel", "limits", "reason", "plastic_frac",
                    "plastic_max", "n_shared", "unbalanced", "res_force_rel", "res_moment_rel")


def _ns_block(ns: dict, pdoc: dict, n_designs: int = 0, n_failed: int = 0, mac_min: float | None = None) -> dict:
    ents = [{k: r.get(k) for k in BLOCK_ENTRY_KEYS} for r in pdoc.get("entries") or []]
    rk_ = [bfm_rank(r.get("grade")) for r in ents]
    lim = sorted({x for r in ents for x in r.get("limits") or []})
    return {"source": ns["key"], "status": pdoc.get("status"), "code": pdoc.get("code"), "reason": pdoc.get("reason"),
            "grade_min": None if not ents else ents[rk_.index(min(rk_))]["grade"], "entries": ents, "limits": lim,
            "limit_text": bfm_limit_text(lim), "recon_mac_min": mac_min, "n_designs": int(n_designs), "n_failed": int(n_failed)}


def bfm_limit_text(codes) -> list[str]:
    from esl.mech.bforce import limit_text
    return limit_text(codes)


def bfm_rank(grade) -> int:
    from esl.mech.bforce import GRADE_RANK
    return int(GRADE_RANK.get(grade or "none", 0))


def _ns_recon_ref(c: Ctx) -> dict | None:
    """v0.24.1 재현 진단 목표(esl_view3d_sources.md §5.2): 설정 bead_doe.view3d.recon 이 켜져 있고 prep/sm_ref.npz 가 once 형식
    (u·node_id — per_target 형식 u_a_<k> 만 있으면 없음)일 때 {node_id, u, entry_ids}, 아니면 None(키 없음·경고 없음)."""
    if not c.cfg["view3d"].get("recon"):
        return None
    p = c.p("prep", SM_REF_NPZ)
    if not os.path.isfile(p):
        return None
    sr = U.load_npz(p)
    if "u" not in sr or "node_id" not in sr or "entry_ids" not in sr:
        return None
    return {"node_id": np.asarray(sr["node_id"], dtype=np.int64), "u": sr["u"],
            "entry_ids": [str(e) for e in sr["entry_ids"].tolist()]}


def _ns_recon_one(od: str, ns: dict, nm: str, mesh: dict, ref: dict, e: str, u_fit) -> None:
    """기준 폴더 od 에 재현 진단(recon.json·recon.bin): 목표 = sm_ref u[엔트리](노드 ID 정렬, [:, :3] — 지그 진단과 같은 읽기),
    응답 = 같은 폴더 응답 u, 둘 다 Kabsch 강체 제거(Case 재현과 같은 규칙). 공용 빌더 esl.view3d.build_recon."""
    from esl.mech import kabsch
    from esl.view3d import build_recon
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    X = np.asarray(mesh["x0"], dtype=np.float64)
    nr = ref["node_id"]
    ordn = np.argsort(nr, kind="stable")
    pos = ordn[np.searchsorted(nr, nid, sorter=ordn).clip(0, max(nr.size - 1, 0))]
    if nr.size == 0 or not np.array_equal(nr[pos], nid):
        raise EslError("OUTPUT_INCONSISTENT", "sm_ref 노드 ID 가 기준 메시와 다름")
    u_tgt = np.asarray(ref["u"][ref["entry_ids"].index(e)], dtype=np.float64)[pos][:, :3]
    build_recon(od, node_id=nid, u_tgt=kabsch.remove_rigid(X, u_tgt)[0],
                u_fit=kabsch.remove_rigid(X, np.asarray(u_fit, dtype=np.float64)[:, :3])[0], key=f"doe/{nm}",
                src=ns["key"], rigid="kabsch", esl_run_id=str(e))
