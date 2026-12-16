"""§7.1 예시 fixture 를 실제 코어 산출물로 다시 만든다(B1·F1 시험용 — 하중 3 × 설계안 2, 시각 고정).

    PYTHONPATH=.:packages/beadgraph/src python tests/library/fixtures/xcompare/make_fixture.py [--mock] [--full] [--jig-shell]

- xcompare.json · xcompare.npz · fields_example.json · xcompare_fields.json(모든 칸 fields) — v0.25.3 바이트 그대로 둔다(``--full`` 일
  때만 다시 씀 — 새 코드는 inputs.force_unit 키가 생김. 통합 때 함께).
- v0.25.4(esl_library_xcompare_jig.md §6.1·§13 접점 1): xcompare_jig_spring.json · xcompare_jig_spring.npz · xcompare_sources.json ·
  xcompare_jig_spring_fields.json(지그 출처 모든 칸 fields) = **실제 코어 산출물**(xcompare.run_source · finish_sources) — 같은 세계의
  하중에 가짜 Case 지그 폴더(실제 Case 와 같은 순수 함수 tests/doe/synth_jig_grid.case_jig)를 붙임: 하중 A·B 는 지그 스프링 있음,
  하중 C(v002) 는 Case 없음(지그 행 비움 · S-SRCMISS). ``--jig-shell`` = 첫 커밋 껍데기(키 꼴만 — 기록용).
- ``--mock`` 일 때만 프런트 목(frontend/src/mock/fixtures/)에 같은 바이트로 복사(F1 소유 — 프런트 시험 V-0253-30 이 두 곳 바이트 같음 확인).
"""
import copy
import os
import shutil
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))       # tests/library (xc_synth·synth_lib)

import xc_synth as xs  # noqa: E402
from esl.library import _util as U  # noqa: E402
from esl.library import analysis as an  # noqa: E402
from esl.library import settings as st  # noqa: E402
from esl.library import xcompare as xc  # noqa: E402

CREATED = "2026-12-15T00:00:00Z"
MOCK_FILES = ("xcompare.json", "xcompare_fields.json", "xcompare_jig_spring.json", "xcompare_sources.json",
              "xcompare_jig_spring_fields.json")


def _world():
    es = [xs.entry("E20261201A", "v001", 2, ("A", "B", 0.1), 1.0, orient="146"),
          xs.entry("E20261201B", "v001", 5, ("B", "A", 0.3), 0.6, drop="Face", orient="3", verdict="CONDITIONAL"),
          xs.entry("E20261202C", "v002", 2, ("A", "B", 0.15), 0.95, nx=30, ny=20, thk=2.8, orient="146")]
    res, _ = an.run(es, None, {"n_representative": 2})
    return es, res


def _with_cases(es, root):
    """하중 A·B 에 가짜 Case 지그 폴더(root/cases/<eid>/04_esl — u_rel·jig_spring npz/json)를 붙인다(C 는 없음). 메타 source.case_dir 만
    바뀜(문서에는 경로를 적지 않음 — §4.3)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "doe"))
    import synth_jig_grid as G
    out = []
    for e in es:
        e = copy.copy(e)
        e.meta = copy.deepcopy(e.meta)
        if e.entry_id != "E20261202C":
            r = e.raw
            X = np.asarray(r["x0"], dtype=float)
            lo, hi = X.min(0), X.max(0)
            pts = [(lo[0] + f * (hi[0] - lo[0]), lo[2] + g * (hi[2] - lo[2])) for f in (0.15, 0.5, 0.85) for g in (0.2, 0.8)]
            J = np.unique(np.concatenate([np.flatnonzero(np.hypot(X[:, 0] - x, X[:, 2] - z) <= 13.0) for x, z in pts]))
            nid = np.asarray(r["node_id"], dtype=np.int64)
            sup = [(int(np.searchsorted(nid, n)), str(d)) for n, d in zip(r["support_node_id"].tolist(),
                                                                           r["support_dof"].tolist())]
            mesh = {k: r[k] for k in ("node_id", "x0", "conn", "elem_type", "thickness", "E", "nu")}
            cd = os.path.join(root, "cases", e.entry_id)
            G.write_case(cd, mesh, r["u_rel"], G.case_jig(mesh, r["u_rel"], r["f"], methods=("spring",), J=J, sup=sup))
            e.meta["source"] = {"case_dir": cd}
        out.append(e)
    return out


def jig_shell(doc: dict, arr: dict) -> tuple[dict, dict]:
    """접점 껍데기: 전 노드 문서 → 지그 스프링 문서 꼴(§4.3 새 키 전부). 값은 자리 값(뜻 없음)."""
    msgs = xc._messages()
    j = copy.deepcopy(doc)
    j["source"] = "jig_spring"
    j["inputs"]["jig"] = {"cell_mm": 3.0, "tie_force": {"enabled": True, "max_dist_mm": None, "normal_deg": 90.0},
                          "methods": ["spring"]}
    miss = j["loads"][-1]["id"]
    for x in j["loads"]:
        x["jig"] = ({"status": "missing", "code": "JIG_NOT_FOUND",
                     "reason": msgs["REASON_JIG_NOT_FOUND"].format(src=msgs["SRC_jig_spring"]), "fit_mac": None,
                     "recon_mac": None, "umax_err": None, "warnings": [], "npz_sha256": None} if x["id"] == miss else
                    {"status": "ok", "code": None, "reason": None, "fit_mac": 0.996, "recon_mac": 0.994, "umax_err": -0.057,
                     "warnings": [], "npz_sha256": "0" * 64})
    via = {r["relation"]: r["jig"] for r in xc.XPLAN}
    ref_done = False
    for c in j["cells"]:
        c["jig"] = None
        if c["load"] == miss:
            c.update(C=None, umax=None, umax_at=None, mode=None, rel_C=None, rel_u=None, transfer=None, reaction_rel=None,
                     skipped={"code": "XC_JIG_NO_SOURCE", "text": msgs["REASON_XC_JIG_NO_SOURCE"]})
            continue
        if not xc._ok(c):
            continue
        C = float(c["C"])
        c["jig"] = {"C_mix": 0.8 * C, "E": C, "W_F": C, "W_g": 0.2 * C, "R_sum": 1.0, "ref": j["base_design"],
                    "pattern_sha": "0" * 64, "via": via[c["relation"]]}
        if via[c["relation"]] == "grid":
            c["jig_map"] = {"n_clusters": 6, "n_band": 4, "n_snap": 1, "n_force": 1, "n_miss": 0, "n_far": 0 if ref_done else 1,
                            "dist_max_mm": 12.5, "area_ratio_min": 0.8, "area_ratio_max": 1.3, "load_dF_rel": 1e-12,
                            "load_dM_rel": 2e-12, "shift_mm": None, "ref": not ref_done,
                            "codes": ["JIG_GRID_TIE_FORCED"] + ([] if ref_done else ["JIG_GRID_TIE_FAR"])}
            c["transfer"] = {"dF_rel": 1e-12, "dM_rel": 2e-12, "small_frac": 0.0, "placement": "identity"}
            ref_done = True
        else:
            c["transfer"] = None
    lid = [x["id"] for x in j["loads"]]
    order = [d["id"] for d in j["designs"]]
    cells = {(c["load"], c["design"]): c for c in j["cells"]}
    xc._rel_to_base(cells, lid, order, j["base_design"])
    j["rows"] = xc._rows(cells, lid, order)
    j["cols"] = xc._cols(cells, lid, order, j["base_design"])
    j["pairs_load"] = [p for p in j["pairs_load"] if miss not in (p["a"], p["b"])]
    j["pairs_design"] = [p for p in j["pairs_design"] if p["load"] != miss]
    j["stats"] = {"n_factorizations": 4, "n_solves": 4, "seconds": 0.0, "n_groups": 2}
    a = {k: np.array(v, copy=True) for k, v in arr.items()}
    k = lid.index(miss)
    a["grid_F"][k] = 0.0
    a["grid_u"][k] = 0.0
    return j, a


def main(argv):
    import tempfile
    es, res = _world()
    doc, arr = xc.run(es, None, {"thresholds": None, "analysis": res}, xs.env())
    doc["created_at"] = CREATED
    doc["stats"]["seconds"] = 212.4
    if "--full" in argv:                                # 전 노드 fixture 는 v0.25.3 바이트를 지금 바꾸지 않음(통합 때 함께)
        U.write_json(os.path.join(HERE, "xcompare.json"), doc)
        xc._save_npz(os.path.join(HERE, "xcompare.npz"), arr)
        first = doc["cells"][0]
        other = next(c for c in doc["cells"] if c["load"] == first["load"] and c["design"] != first["design"])
        U.write_json(os.path.join(HERE, "fields_example.json"),
                     xc.fields(doc, arr, [(first["load"], first["design"]), (other["load"], other["design"])]))
        allc = [(c["load"], c["design"]) for c in doc["cells"] if not c.get("skipped")]
        U.write_json(os.path.join(HERE, "xcompare_fields.json"), xc.fields(doc, arr, allc, max_cells=len(allc)))
    th = st.xcompare_thresholds({})
    sc = st.xcompare_sources({})
    order = [sc["default_source"]] + [k for k in sc["sources"] if k != sc["default_source"]]
    if "--jig-shell" in argv:
        jd, ja = jig_shell(doc, arr)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            esj = _with_cases(es, tmp)
            env = xs.env()
            env["solver"] = {"drill_factor": 1.0e-4, "backend": "superlu"}
            jd, ja = xc.run_source("jig_spring", doc, esj, None, {"thresholds": None, "analysis": res}, env)
    idx = xc.finish_sources({"full": copy.deepcopy(doc), "jig_spring": jd}, order, sc["default_source"], xc._messages(), th)
    jd["created_at"] = idx["created_at"] = CREATED
    jd["stats"]["seconds"] = 188.9
    idx["stats"] = {"seconds": 401.7, "n_factorizations": int(doc["stats"]["n_factorizations"])
                    + int(jd["stats"]["n_factorizations"])}
    U.write_json(os.path.join(HERE, "xcompare_jig_spring.json"), jd)
    xc._save_npz(os.path.join(HERE, "xcompare_jig_spring.npz"), ja)
    U.write_json(os.path.join(HERE, "xcompare_sources.json"), idx)
    allj = [(c["load"], c["design"]) for c in jd["cells"] if not c.get("skipped")]
    U.write_json(os.path.join(HERE, "xcompare_jig_spring_fields.json"), xc.fields(jd, ja, allj, max_cells=len(allj)))
    if "--mock" in argv:
        mock = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE)))), "frontend", "src",
                            "mock", "fixtures")
        os.makedirs(mock, exist_ok=True)
        for n in MOCK_FILES:
            shutil.copyfile(os.path.join(HERE, n), os.path.join(mock, n))
    print([s["code"] for s in jd["summary"]["sentences"]], idx["effective"], idx["sentence"] and idx["sentence"]["code"])


if __name__ == "__main__":
    main(sys.argv[1:])
