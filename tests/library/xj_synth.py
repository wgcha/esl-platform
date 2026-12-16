"""v0.25.4 지그 출처 합성 세계(계약 esl_library_xcompare_jig.md §12) — 라이브러리 항목(LibraryEntry, 메모리) + 가짜 Case 지그 폴더.

Case 지그 = 실제 Case 와 같은 순수 함수(tests/doe/synth_jig_grid.case_jig — jig_bc.tie_rows·aux_rows·target·spring_k·build_bc·factorize·
respond)로 만든 04_esl(u_rel.npz · <src>.npz · <src>.json). 메타 꼴은 실제 파이프라인 항목을 따른다(units_label "Mg mm s" ·
source.case_dir · frame · grid · scene). 실제 파이프라인 산출물 시험(★)은 test_xcompare_jig_real.py.
"""
from __future__ import annotations

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DOE_T = os.path.join(os.path.dirname(HERE), "doe")
if DOE_T not in sys.path:
    sys.path.insert(0, DOE_T)

import synth_jig_grid as G  # noqa: E402

from esl.library import _util as U  # noqa: E402
from esl.opt import identity  # noqa: E402
from esl.library import normalize as nz  # noqa: E402
from esl.library.entry import LibraryEntry  # noqa: E402

GRID = (24, 14)


def plate(h: float = 5.0, **kw) -> dict:
    return G.plate(h, **kw)


def entry(eid: str, mesh: dict, k: int, root: str | None, *, version: str = "v001", product: str = "75X", scene: int = 1,
          drop: str = "Corner", orient: str = "146", case: bool = True, methods=("spring",), jig_kw: dict | None = None,
          u_scale: float = 1.0) -> LibraryEntry:
    """항목 1개: 낙하 변위 u_drop(mesh, k)·전 노드 ESL F = K u(자기평형) · 3-2-1 · (case) 가짜 Case 지그 폴더 root/cases/<eid>."""
    X = np.asarray(mesh["x0"], dtype=np.float64)
    u = G.u_drop(mesh, k) * float(u_scale)
    F = G.forces(mesh, u)
    cd = None
    if case and root is not None:
        cd = os.path.join(root, "cases", eid)
        G.write_case(cd, mesh, u, G.case_jig(mesh, u, F, methods=methods, **(jig_kw or {})))
    fr = nz.frame(X, None, mesh["conn"], mesh["elem_type"])
    sup = G.sd.so.supports_321(mesh)
    n = X.shape[0]
    raw = {**{kk: np.asarray(mesh[kk]) for kk in ("node_id", "x0", "elem_id", "elem_type", "conn", "elem_pid", "elem_mid",
                                                  "thickness", "E", "nu")},
           "f": np.asarray(F, dtype=float), "u_rel": np.asarray(u, dtype=float), "is_bc": np.zeros(n, dtype=bool),
           "support_node_id": np.array([s for s, _ in sup], dtype=np.int64), "support_dof": np.array([d for _, d in sup])}
    gs = nz.grid_summary(X, raw["f"], GRID[0], GRID[1], fr, top_n=5, node_id=raw["node_id"])
    mesh_sha = U.sha256_arrays(raw["node_id"], raw["x0"], raw["conn"], raw["elem_type"], raw["thickness"])
    meta = {"entry_id": eid, "status": "active", "mesh_sha256": mesh_sha, "topo_sha256": identity.topo_sha256(raw),
            "frame": fr, "grid": {"nx": GRID[0], "ny": GRID[1], "top_n": 5},
            "model": {"product": product, "inch": 75, "version": version, "mass": {"value": 10.0}, "n_nodes": n,
                      "n_elems": int(np.asarray(mesh["elem_type"]).size), "units_label": "Mg mm s"},
            "scene": {"scenario": "FREE", "seq": scene, "drop_type": drop, "drop_class": drop, "orient": orient,
                      "scene": scene, "round": None, "suffix": None},
            "quality": {"verdict": "PASS", "hotspot1_rel_err": 0.02},
            "summary": {"sum_abs_f": float(np.linalg.norm(raw["f"], axis=1).sum())},
            "source": {"case_dir": cd} if cd else {}}
    return LibraryEntry(meta=U.jsonable(meta), summary=gs, raw=raw)


def env(**kw) -> dict:
    """비교 env — 코어 기본값(cli.xcompare_env()) + 합성 솔버(superlu)·단위계."""
    from esl.library import cli
    e = cli.xcompare_env()
    e["solver"] = {**e["solver"], "backend": "superlu", "drill_factor": 1e-4}
    e["units_label"] = "Mg mm s"
    e.update(kw)
    return e
