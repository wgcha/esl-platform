"""종합분석 v2(xcompare) 시험용 합성 라이브러리 항목 — raw(메시·물성·전 노드 ESL·3-2-1) 를 다 가진 LibraryEntry.

판(plate_xz, 가로 X · 세로 Z) + 자기평형 분포 하중(synth_lib 패턴 A·B 섞음) + PCA 꼭지점 3-2-1. 메시 밀도·두께·크기 배율을
바꿔 설계안(서로 다른 mesh_sha256)을 만든다. 좌표를 같게 두고 두께만 바꾸면 topo 같음(모핑 설계안 — ``topo``), 메시 밀도를
바꾸면 ``cross``, 크기 배율을 바꾸면 ``size``.
"""
from __future__ import annotations

import numpy as np

import synth_lib
from esl.library import _util as U
from esl.library import normalize as nz
from esl.library.entry import LibraryEntry
from esl.mech import supports as msup
from esl.opt import identity

GRID = (8, 6)


def mesh(nx=24, ny=16, scale=1.0, thk=2.5, flat=False):
    """thk = 스칼라 | callable(요소 중심 정규화 ξ (Ne,)) -> 두께 (Ne,)."""
    X0, conn, et, t = synth_lib.plate_xz(nx, ny, scale)
    if flat:
        X0 = X0.copy()
        X0[:, 1] = 800.0
    if callable(thk):
        fr = nz.frame(X0, None, conn, et)
        cen = np.stack([X0[np.where(c >= 0, c, c[0])].mean(axis=0) for c in conn])
        t = np.asarray(thk(nz.local_coords(fr, cen)[:, 0]), dtype=np.float64)
    else:
        t = np.full(conn.shape[0], float(thk))
    return X0, conn, et, t


def entry(eid, version, scene, mix=("A", "B", 0.0), amp=1.0, nx=24, ny=16, scale=1.0, thk=2.5, product="55X",
          drop="Corner", orient="3", verdict="PASS", flat=False, f=None, grid=GRID, u_rel=None):
    X0, conn, et, t = mesh(nx, ny, scale, thk, flat)
    N, Ne = X0.shape[0], conn.shape[0]
    fr = nz.frame(X0, None, conn, et)
    if f is None:
        p, q, w = mix
        f = amp * (synth_lib.pattern_load(X0, conn, et, p, fr) + w * synth_lib.pattern_load(X0, conn, et, q, fr))
    node_id = 1001 + np.arange(N, dtype=np.int64)
    pc = msup.pca_corners(X0)
    sup = msup.pick_321(X0, pc["idx"])
    raw = {"node_id": node_id, "x0": X0, "elem_id": 5001 + np.arange(Ne, dtype=np.int64), "elem_type": et,
           "conn": conn, "elem_pid": np.ones(Ne, dtype=np.int64), "elem_mid": np.ones(Ne, dtype=np.int64),
           "thickness": t, "E": np.full(Ne, 7.0e4), "nu": np.full(Ne, 0.35), "f": np.asarray(f, dtype=np.float64),
           "u_rel": np.zeros((N, 3)) if u_rel is None else np.asarray(u_rel), "is_bc": np.zeros(N, dtype=bool),
           "support_node_id": np.array([int(node_id[i]) for i, _ in sup], dtype=np.int64),
           "support_dof": np.array([str(d) for _, d in sup])}
    gs = nz.grid_summary(X0, raw["f"], grid[0], grid[1], fr)
    mesh_sha = U.sha256_arrays(raw["node_id"], raw["x0"], raw["conn"], raw["elem_type"], raw["thickness"])
    meta = {"entry_id": eid, "status": "active", "mesh_sha256": mesh_sha, "topo_sha256": identity.topo_sha256(raw),
            "frame": fr, "grid": {"nx": grid[0], "ny": grid[1], "top_n": 10},
            "model": {"product": product, "inch": 55, "version": version, "mass": {"value": 10.0}, "n_nodes": N,
                      "n_elems": Ne, "units_label": "Mg mm s"},   # rad /BEGIN 그대로(실제 파이프라인 꼴)
            "scene": {"scenario": "FREE", "seq": scene, "drop_type": drop, "drop_class": drop, "orient": orient,
                      "scene": scene, "round": None, "suffix": None},
            "quality": {"verdict": verdict, "hotspot1_rel_err": 0.02},
            "summary": {"sum_abs_f": float(np.linalg.norm(raw["f"], axis=1).sum())}}
    return LibraryEntry(meta=U.jsonable(meta), summary=gs, raw=raw)


def env(**kw):
    e = {"solver": {"drill_factor": 1.0e-4, "backend": "auto"}, "reaction_warn": 0.01,
         "eval_region": {"mode": "part", "free_edge_mm": 10.0, "boxes": []}, "units_label": "Mg mm s"}
    e.update(kw)
    return e
