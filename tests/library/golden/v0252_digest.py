"""v0.25.2(062dfd7c) 바이트 불변 골든 — 종합분석·버전 비교·보고서 산출물 지문 (계약 esl_library_analysis_v2.md §9, V-0253-21·22·23).

``digest(out_dir) -> {파일: sha256}``: 합성 라이브러리 항목으로 (1) 대상 있는 분석(덱 all·coarsen 없음) (2) 대상 없는 분석
(3) 버전 비교(coarsen 없음·half) 를 만들어 산출물 지문을 낸다. 시각(created_at)은 고정, npz 는 배열 내용(dtype·shape·바이트)
지문(zip 날짜 무관), json 은 created_at 뺀 정렬 직렬화, csv·html 은 파일 바이트.

골든 만들기(062dfd7c 코드로 — 한 번만):
    git worktree add /tmp/wt_0252 062dfd7c
    PYTHONPATH=/tmp/wt_0252:/tmp/wt_0252/packages/beadgraph/src python tests/library/golden/v0252_digest.py \
        tests/library/golden/v0252_digest.json
시험(새 코드): tests/library/test_xcompare_regress.py 가 같은 함수를 새 코드로 불러 비교한다.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))           # tests/library (synth_lib)

FIXED_TIME = "2026-12-15T00:00:00Z"


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha_file(p: str) -> str:
    with open(p, "rb") as fh:
        return _sha_bytes(fh.read())


def _sha_json(p: str) -> str:
    with open(p, encoding="utf-8") as fh:
        d = json.load(fh)
    d.pop("created_at", None)
    return _sha_bytes(json.dumps(d, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def _sha_npz(p: str) -> dict:
    out = {}
    with np.load(p, allow_pickle=False) as z:
        for k in sorted(z.files):
            a = np.ascontiguousarray(z[k])
            out[k] = _sha_bytes(str(a.dtype).encode() + str(a.shape).encode() + a.tobytes())
    return out


def _entry(eid, version, scene, mix, amp, mesh, grid, with_raw, product="50QX10A"):
    import synth_lib
    from esl.library import _util as U
    from esl.library import normalize as nz
    from esl.library.entry import LibraryEntry

    X0, conn, et, thk = synth_lib.plate_xz(mesh[0], mesh[1], 1.0)
    fr = nz.frame(X0, None, conn, et)
    p, q, w = mix
    f = amp * (synth_lib.pattern_load(X0, conn, et, p, fr) + w * synth_lib.pattern_load(X0, conn, et, q, fr))
    gs = nz.grid_summary(X0, f, grid[0], grid[1], fr)
    N, Ne = X0.shape[0], conn.shape[0]
    meta = {"entry_id": eid, "status": "active", "mesh_sha256": f"m{mesh}", "frame": fr,
            "grid": {"nx": grid[0], "ny": grid[1], "top_n": 10},
            "model": {"product": product, "inch": 50, "version": version, "mass": {"value": 10.0},
                      "n_nodes": N, "n_elems": Ne, "units_label": "mm"},
            "scene": {"scenario": "FREE", "seq": scene, "drop_type": "Corner" if scene < 4 else "Face",
                      "drop_class": "Corner" if scene < 4 else "Face", "orient": "3", "scene": scene, "round": None,
                      "suffix": "comp"},
            "quality": {"verdict": "PASS" if scene != 5 else "CONDITIONAL_PASS", "hotspot1_rel_err": 0.02,
                        "hotspots": [{"rank": 1, "elem_id": 1, "xi": 0.2 + 0.1 * scene, "eta": 0.5,
                                      "eps_rad": 0.01 * amp}],
                        "field": {"abs_err_pct": {"p90": 3.0}}},
            "tstar": {"frame_index": 6, "eps_max": 0.01 * amp},
            "summary": {"sum_abs_f": float(np.linalg.norm(f, axis=1).sum())}}
    raw = None
    if with_raw:
        raw = {"node_id": np.arange(1, N + 1), "x0": X0, "elem_id": np.arange(1, Ne + 1), "elem_type": et,
               "conn": conn, "elem_pid": np.ones(Ne, dtype=np.int64), "elem_mid": np.ones(Ne, dtype=np.int64),
               "thickness": thk, "E": np.full(Ne, 7e4), "nu": np.full(Ne, 0.3), "f": f, "u_rel": np.zeros((N, 3)),
               "is_bc": np.zeros(N, dtype=bool), "support_node_id": np.array([1, 2, 3]),
               "support_dof": np.array(["123", "23", "3"])}
    return LibraryEntry(meta=U.jsonable(meta), summary=gs, raw=raw)


SCENES = {1: ("A", "B", 0.0), 2: ("A", "B", 0.25), 3: ("A", "B", -0.25),
          4: ("B", "A", 0.0), 5: ("B", "A", 0.25), 6: ("B", "A", -0.25)}


def library(grid=(8, 6)):
    v1 = [_entry(f"v001_s{s}", "v001", s, m, 1.0 + 0.1 * s, (24, 16), grid, True) for s, m in SCENES.items()]
    v2 = [_entry(f"v002_s{s}", "v002", s, m, 1.05 * (1.0 + 0.1 * s), (30, 20), grid, False)
          for s, m in SCENES.items()]
    return v1, v2


def digest(out_dir: str) -> dict:
    from esl.library import _util as U
    from esl.library import analysis as an
    from esl.library import compare as cmp
    from esl.library import report_analysis as ra

    old_now = U.utcnow
    U.utcnow = lambda: FIXED_TIME                              # 시각 고정(지문 비교용) — 끝나면 되돌림
    try:
        return _digest(out_dir)
    finally:
        U.utcnow = old_now


def _digest(out_dir: str) -> dict:
    from esl.library import _util as U
    from esl.library import analysis as an
    from esl.library import compare as cmp
    from esl.library import report_analysis as ra

    os.makedirs(out_dir, exist_ok=True)
    v1, v2 = library()
    res = {}
    w = U.Writer(out_dir)
    # (1) 대상 있는 분석: 대상 = v001_s1(같은 메시 = 원본 F_eq), v002 = 셀 매핑
    for tag, target, opts in (("tgt", v1[0], {"n_representative": 2, "worst_case": True, "deck_cases": "all"}),
                              ("tgt_rep", v1[0], {"n_representative": 2, "deck_cases": "representative+worst"}),
                              ("notgt", None, {"n_representative": 3})):
        d = os.path.join(out_dir, tag)
        os.makedirs(d, exist_ok=True)
        r, arrays = an.run(v1 + v2, target, opts)
        r["analysis_id"] = f"A_{tag}"
        r["filters"] = {"product": "50QX10A"}
        files = an.save(r, arrays, d, w)
        for f in files:
            p = os.path.join(d, f)
            if f.endswith(".npz"):
                for k, v in _sha_npz(p).items():
                    res[f"{tag}/{f}:{k}"] = v
            elif f.endswith(".json"):
                res[f"{tag}/{f}"] = _sha_json(p)
            else:
                res[f"{tag}/{f}"] = _sha_file(p)
        html = os.path.join(d, "report.html")
        ra.write(U.read_json(os.path.join(d, "analysis.json")), html, None, None,
                 {"analysis_id": r["analysis_id"], "filters": r["filters"]})
        res[f"{tag}/report.html"] = _sha_file(html)
    # (3) 버전 비교
    for tag, crit in (("cmp", None), ("cmp_half", {"coarsen": "half"})):
        d = os.path.join(out_dir, tag)
        os.makedirs(d, exist_ok=True)
        r = cmp.compare(v1, v2, crit, {"n_representative": 2})
        r.update(comparison_id=f"C_{tag}", model="50QX10A", base_version="v001", new_version="v002", filters={},
                 library_root="/x")
        for f in cmp.save(r, d, w):
            p = os.path.join(d, f)
            res[f"{tag}/{f}"] = _sha_json(p) if f.endswith(".json") else _sha_file(p)
    return res


if __name__ == "__main__":
    import tempfile

    out = sys.argv[1]
    with tempfile.TemporaryDirectory() as td:
        dg = digest(td)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(dg, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(f"{len(dg)} 지문 → {out}")
