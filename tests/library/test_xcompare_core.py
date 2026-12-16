"""v0.25.3 종합분석 v2 코어·물리 시험 V-0253-1~14 (계약 esl_library_analysis_v2.md §10.1)."""
import copy
import os

import numpy as np
import pytest

import xc_synth as xs
from esl import view3d_src
from esl.doe import eval_region as evr
from esl.doe import evaluate as ev
from esl.doe import stiffness_metric as smm
from esl.errors import EslError
from esl.library import _util as U
from esl.library import analysis as an
from esl.library import pattern as pat
from esl.library import xcompare as xc
from esl.library.entry import LibraryEntry
from esl.mech import bforce
from esl.opt import DEFAULTS as OD
from esl.opt import modes as om


def _run(entries, target=None, opts=None, env=None):
    o = {"thresholds": None}
    o.update(opts or {})
    return xc.run(entries, target, o, env or xs.env())


def _cell(doc, load, design):
    return next(c for c in doc["cells"] if c["load"] == load and c["design"] == design)


def _did(doc, entry_id):
    return next(d["id"] for d in doc["designs"] if d["entry_id"] == entry_id)


# ---------------------------------------------------------------- V-1·2
def test_v01_self_cell_equals_evaluate():
    e = xs.entry("a1", "v001", 1, ("A", "B", 0.3), 1.0)
    doc, _ = _run([e], env=xs.env(eval_region={"mode": "exclude_free_edges", "free_edge_mm": 20.0, "boxes": []}))
    c = _cell(doc, "a1", "D1")
    assert c["relation"] == "self" and c["kind"] == "own"
    r = e.raw
    mesh = {k: r[k] for k in ("node_id", "x0", "conn", "elem_type", "thickness", "E", "nu")}
    sup = [(int(n), str(d)) for n, d in zip(r["support_node_id"], r["support_dof"])]
    mk = evr.eval_mask(r["x0"], r["conn"], r["elem_type"], "exclude_free_edges", 20.0, ())
    ref = ev.evaluate(mesh, sup, [("a1", r["f"])], xs.env()["solver"], reaction_warn=0.01, eval_nodes=mk)
    p = ref["per_esl"][0]
    assert c["C"] == p["C"] and c["umax"] == p["umax_ev"] and c["reaction_rel"] == p["reaction_rel"]
    assert p["umax_ev"] < p["umax"]                 # 평가 영역이 실제로 줄였는지(정의 확인)


def test_v02_self_C_equals_work_of_u_rel():
    e = xs.entry("a1", "v001", 1, ("A", "B", 0.2), 1.0)
    r = e.raw
    mesh = {k: r[k] for k in ("node_id", "x0", "conn", "elem_type", "thickness", "E", "nu")}
    sup = [(int(n), str(d)) for n, d in zip(r["support_node_id"], r["support_dof"])]
    u = ev.evaluate(mesh, sup, [("a1", r["f"])], xs.env()["solver"], reaction_warn=0.01, keep_u=["a1"])["u"]["a1"]
    r["u_rel"] = smm.remove_rigid(r["x0"], u)[:, :3]           # 낙하 변형(강체 제거) — 자기평형 하중과 강체 성분은 일 0
    doc, _ = _run([e])
    C = _cell(doc, "a1", "D1")["C"]
    assert C == pytest.approx(float(np.sum(r["f"] * r["u_rel"])), rel=1e-6)


# ---------------------------------------------------------------- V-3·4·5
def test_v03_topo_double_thickness_bending():
    a = xs.entry("t1", "v001", 1, ("A", "B", 0.0), 1.0, flat=True, thk=2.5)
    b = xs.entry("t2", "v002", 2, ("A", "B", 0.0), 1.0, flat=True, thk=5.0)
    doc, _ = _run([a, b])
    c = _cell(doc, "t1", _did(doc, "t2"))
    assert c["relation"] == "topo" and c["kind"] == "same_load"
    ratio = 1.0 + c["rel_C"]
    assert 0.11 <= ratio <= 0.14                    # 굽힘 지배 C ∝ t⁻³ → 1/8
    assert c["rel_C"] <= -doc["thresholds"]["sig_pct"] / 100.0      # 판정 "유리"


def test_v04_cross_refined_mesh():
    a = xs.entry("c1", "v001", 1, ("A", "B", 0.2), 1.0, nx=24, ny=16)
    b = xs.entry("c2", "v002", 2, ("A", "B", 0.2), 1.0, nx=48, ny=32)
    doc, _ = _run([a, b])
    d2 = _did(doc, "c2")
    c = _cell(doc, "c1", d2)
    assert c["relation"] == "cross" and c["transfer"] is not None
    assert abs(c["rel_C"]) <= 0.02
    assert c["transfer"]["dF_rel"] <= 1e-6 and c["transfer"]["dM_rel"] <= 1e-6
    p = next(x for x in doc["pairs_design"] if x["load"] == "c1")
    assert p["mac"] >= 0.99


def test_v05_size_mismatch_skipped():
    a = xs.entry("s1", "v001", 1, ("A", "B", 0.0), 1.0)
    b = xs.entry("s2", "v002", 2, ("B", "A", 0.2), 1.0, scale=1.3, nx=30, ny=20)   # 다른 인치(다른 메시)
    c = xs.entry("s3", "v001", 3, ("A", "B", 0.4), 1.2)
    doc, _ = _run([a, b, c])
    d2 = _did(doc, "s2")
    for lid in ("s1", "s3"):
        cc = _cell(doc, lid, d2)
        assert cc["relation"] == "size" and cc["skipped"]["code"] == "XC_SIZE_MISMATCH" and cc["C"] is None
    assert _cell(doc, "s2", d2)["C"] is not None and _cell(doc, "s1", "D1")["C"] is not None
    pl = next(p for p in doc["pairs_load"] if {p["a"], p["b"]} == {"s1", "s2"})
    assert pl["mac"] is None and pl["cos"] is not None and pl["verdict"]["mode"] is None
    codes = [s["code"] for s in doc["summary"]["sentences"]]
    assert "SCOPE" in codes and doc["summary"]["limit"]["code"] == "LIMIT_FULL"


# ---------------------------------------------------------------- V-6·7·8·9
def test_v06_mac_is_bforce_mac():
    a = xs.entry("m1", "v001", 1, ("A", "B", 0.0), 1.0)
    b = xs.entry("m2", "v001", 2, ("B", "A", 0.3), 1.0)
    doc, _ = _run([a, b])
    r = a.raw
    mesh = {k: r[k] for k in ("node_id", "x0", "conn", "elem_type", "thickness", "E", "nu")}
    sup = [(int(n), str(d)) for n, d in zip(r["support_node_id"], r["support_dof"])]
    res = ev.evaluate(mesh, sup, [("m1", a.raw["f"]), ("m2", b.raw["f"])], xs.env()["solver"], reaction_warn=0.01,
                      keep_u=["m1", "m2"], eval_nodes=np.ones(r["x0"].shape[0], bool))
    ua = smm.remove_rigid(r["x0"], res["u"]["m1"])[:, :3]
    ub = smm.remove_rigid(r["x0"], res["u"]["m2"])[:, :3]
    p = doc["pairs_load"][0]
    assert p["mac"] == bforce.mac(ua, ub)
    assert bforce.mac(ua, ua) == pytest.approx(1.0) and bforce.mac(ua, -3.0 * ua) == pytest.approx(1.0)
    x = np.zeros((4, 3))
    y = np.zeros((4, 3))
    x[0, 0], y[1, 1] = 1.0, 2.0
    assert bforce.mac(x, y) == 0.0


def _old_feature(e, coarsen=False):
    """062dfd7c compare._feature 본문 그대로(비트 비교용)."""
    from esl.library import normalize as nz
    g = e.meta["grid"]
    nx, ny = int(g["nx"]), int(g["ny"])
    fr = e.meta["frame"]
    F = np.asarray(e.summary["cell_F_loc"], dtype=np.float64)
    M = np.asarray(e.summary["cell_M_loc"], dtype=np.float64)
    if coarsen == "half" and not (nx <= 12 and ny <= 7):
        C = e.summary.get("cell_center")
        C = nz.cell_centers(fr, nx, ny) if C is None else np.asarray(C, dtype=np.float64)
        Cl = C.reshape(-1, 3) @ nz.rotation(fr).T
        F, M, _ = pat.coarsen_half(F, M, Cl.reshape(nx, ny, 3))
        nx, ny = F.shape[:2]
    Lc = float(np.sqrt(float(fr["L_xi"]) * float(fr["L_eta"]) / (nx * ny)))
    return np.concatenate([F.reshape(-1), (M / Lc).reshape(-1)])


def test_v07_cos_feature_bit_identical():
    from esl.library import compare as cmp
    es = [xs.entry("f1", "v001", 1, ("A", "B", 0.0), 1.0, grid=(24, 14)),
          xs.entry("f2", "v002", 1, ("B", "A", 0.3), 2.0, nx=30, ny=20, grid=(24, 14))]
    for e in es:
        for co in (False, "half"):
            assert np.array_equal(pat.feature(e, co), _old_feature(e, co))
            assert np.array_equal(cmp._feature(e, co), _old_feature(e, co))
    f = pat.feature(es[0])
    assert pat.cos(f, 2.0 * f) == pytest.approx(1.0, abs=1e-15)
    a = float(pat.unit(pat.feature(es[0])) @ pat.unit(pat.feature(es[1])))
    assert pat.cos(pat.feature(es[0]), pat.feature(es[1])) == a


def test_v08_center_and_concentration():
    F = np.zeros((8, 6, 3))
    F[6, 1] = [0.0, 0.0, 5.0]
    c = pat.load_center(F)
    assert c == pytest.approx(((6 + 0.5) / 8, (1 + 0.5) / 6))
    G = np.zeros((8, 6, 3))
    G[1, 2, 2], G[6, 2, 2] = 3.0, -3.0                         # 좌우 대칭
    assert pat.load_center(G)[0] == pytest.approx(0.5)
    assert pat.load_center(7.0 * F) == pytest.approx(c)
    U_ = np.ones((10, 10, 3))
    assert pat.concentration(U_, 0.1) == pytest.approx(0.1)
    assert pat.concentration(F, 0.1) == pytest.approx(1.0)
    assert pat.load_center(np.zeros((4, 4, 3))) is None and pat.concentration(np.zeros((4, 4, 3)), 0.1) is None
    assert pat.zone(0.9, 0.1) == "RB" and pat.zone(0.5, 0.5) == "CM" and pat.zone(0.1, 0.9) == "LT"
    assert pat.direction(1, 0) == "R" and pat.direction(-1, -1) == "LB" and pat.direction(0, 1) == "T"


def test_v09_mode_ratio_is_classify():
    e = xs.entry("k1", "v001", 1, ("A", "B", 0.0), 1.0)
    doc, _ = _run([e])
    r = e.raw
    mesh = {k: r[k] for k in ("node_id", "x0", "conn", "elem_type", "thickness", "E", "nu")}
    sup = [(int(n), str(d)) for n, d in zip(r["support_node_id"], r["support_dof"])]
    u = ev.evaluate(mesh, sup, [("k1", r["f"])], xs.env()["solver"], reaction_warn=0.01, keep_u=["k1"])["u"]["k1"]
    ud = smm.remove_rigid(r["x0"], u)[:, :3]
    ref = om.classify(r["x0"], r["conn"], r["elem_type"], ud, e.meta["frame"], OD["mode"])
    m = _cell(doc, "k1", "D1")["mode"]
    assert (m["bend"], m["twist"], m["dent"], m["name"]) == (ref["metrics"]["bend"], ref["metrics"]["twist"],
                                                                ref["metrics"]["resid"], ref["mode"])
    # 순수 굽힘(P2(s)) · 순수 뒤틀림(s·t) 변위
    fr = e.meta["frame"]
    from esl.library import normalize as nz
    loc = nz.local_coords(fr, r["x0"])
    s, t = 2 * loc[:, 0] - 1, 2 * loc[:, 1] - 1
    n = np.asarray(fr["n"])
    for w, key in ((0.5 * (3 * s * s - 1), "bend"), (s * t, "twist")):
        res = om.classify(r["x0"], r["conn"], r["elem_type"], w[:, None] * n[None, :], fr, OD["mode"])
        assert res["metrics"][key] >= 0.9


# ---------------------------------------------------------------- V-10·11·12
def test_v10_rank_flip():
    lf = xs.mesh(flat=True)
    from esl.library import normalize as nz
    fr = nz.frame(lf[0], None, lf[1], lf[2])
    loc = nz.local_coords(fr, lf[0])
    import synth_lib
    A = nz.node_areas(lf[0], lf[1], lf[2])

    def side_load(left):
        q = np.zeros_like(lf[0])
        w = np.exp(-((loc[:, 0] - (0.2 if left else 0.8)) ** 2 + (loc[:, 1] - 0.5) ** 2) / 0.02)
        q[:, :] = -np.asarray(fr["n"])[None, :] * (w * A)[:, None]
        return synth_lib.equilibrate_inertial(lf[0], q, A)
    thick_left = lambda xi: np.where(xi < 0.5, 4.0, 2.0)       # noqa: E731
    thick_right = lambda xi: np.where(xi < 0.5, 2.0, 4.0)      # noqa: E731
    a = xs.entry("L", "v001", 1, flat=True, thk=thick_left, f=side_load(True))
    b = xs.entry("R", "v002", 2, flat=True, thk=thick_right, f=side_load(False), drop="Face")
    doc, _ = _run([a, b])
    rows = {r["load"]: r for r in doc["rows"]}
    da, db = _did(doc, "L"), _did(doc, "R")
    assert rows["L"]["best"] == da and rows["R"]["best"] == db
    assert "RANK_FLIP" in [s["code"] for s in doc["summary"]["sentences"]]
    cc = {(c["load"], c["design"]): c["C"] for c in doc["cells"]}
    m = min(cc[("L", db)] / cc[("L", da)] - 1.0, cc[("R", da)] / cc[("R", db)] - 1.0)
    for sig, want in ((100.0 * m * 0.999, True), (100.0 * m * 1.001, False)):     # 경계: 차이 ≥ sig 이면 참
        doc2, _ = _run([a, b], opts={"thresholds": {"sig_pct": sig}})
        assert ("RANK_FLIP" in [s["code"] for s in doc2["summary"]["sentences"]]) is want


def test_v11_own_same_scene_key():
    a = xs.entry("o1", "v001", 3, ("A", "B", 0.0), 1.0)
    b = xs.entry("o2", "v002", 3, ("A", "B", 0.1), 0.9, nx=30, ny=20)
    doc, _ = _run([a, b])
    assert len(doc["own"]) == 1 and {c["load"] for c in doc["own"][0]["cells"]} == {"o1", "o2"}
    assert all(c["kind"] == "own" for c in doc["cells"] if c["relation"] == "self")
    b2 = xs.entry("o3", "v002", 4, ("A", "B", 0.1), 0.9, nx=30, ny=20)
    doc2, _ = _run([a, b2])
    assert doc2["own"] == []


def _meta_entry(eid, sab):
    return LibraryEntry(meta={"entry_id": eid, "mesh_sha256": "m", "summary": {"sum_abs_f": sab}}, summary={})


def test_v12_load_cap_representatives_first():
    es = [_meta_entry(f"e{i:02d}", float(100 - i)) for i in range(13)]
    an_res = {"clusters": [{"medoid_entry": "e12", "worst_entry": "e11"}, {"medoid_entry": "e05", "worst_entry": "e05"}]}
    k1, cut1 = xc._pick_loads(es, an_res, 12)
    k2, cut2 = xc._pick_loads(es, an_res, 12)
    assert [e.entry_id for e in k1] == [e.entry_id for e in k2] and cut1 == cut2
    assert len(k1) == 12 and cut1 == ["e10"]                   # 대표 e12·e05, 최악 e11 먼저 → Σ|f| 가장 작은 비대표 e10 제외
    assert {"e12", "e11", "e05"} <= {e.entry_id for e in k1}
    assert [e.entry_id for e in k1] == [e.entry_id for e in es if e.entry_id != "e10"]   # 행 순서 = 입력 순서


# ---------------------------------------------------------------- V-13·14
def test_v13_deterministic(tmp_path):
    es = [xs.entry("d1", "v001", 1, ("A", "B", 0.1), 1.0), xs.entry("d2", "v002", 2, ("B", "A", 0.2), 1.0, nx=30, ny=20),
          xs.entry("d3", "v001", 2, ("B", "A", 0.2), 1.0)]
    res, _ = an.run(es, None, {"n_representative": 2})
    outs = []
    for k in range(2):
        doc, arr = _run(es, opts={"analysis": res})
        d = tmp_path / f"r{k}"
        d.mkdir()
        xc.save(doc, arr, str(d), U.Writer(str(tmp_path)))
        j = U.read_json(str(d / "xcompare.json"))
        j.pop("created_at")
        j["stats"].pop("seconds")
        outs.append((j, (d / "xcompare.npz").read_bytes()))
    assert outs[0][0] == outs[1][0] and outs[0][1] == outs[1][1]


def test_v14_plan_tables():
    xc.check_plan()
    assert set(xc.SOURCES) == set(view3d_src.KEYS)
    # v0.25.4(esl_library_xcompare_jig.md §3.2): 지그 스프링도 on, 지그 변위 = opt(설정에 넣을 때만)
    assert [k for k, v in xc.SOURCES.items() if v["state"] == "on"] == ["jig_spring", "full"]
    assert [k for k, v in xc.SOURCES.items() if v["state"] == "opt"] == ["jig_disp"]
    bad = copy.deepcopy(list(xc.XPLAN))
    bad[1]["disp"] = ""
    with pytest.raises(EslError) as e:
        xc.check_plan(bad)
    assert e.value.code == "CONFIG_INVALID"
    bad = copy.deepcopy(list(xc.XPLAN))
    bad[2]["load"] = "teleport"
    with pytest.raises(EslError):
        xc.check_plan(bad)
    with pytest.raises(EslError):
        xc.check_plan(xc.XPLAN, {**xc.SOURCES, "extra": {"state": "later"}})
    with pytest.raises(EslError):
        xc.check_plan(xc.XPLAN, {**xc.SOURCES, "jig": {"state": "maybe"}})
    with pytest.raises(EslError) as e:
        xc.run([xs.entry("z", "v001", 1)], None, {"source": "jig_spring"}, xs.env())
    assert e.value.code == "XC_SOURCE_UNAVAILABLE"


def test_base_design_option_and_invalid():
    a = xs.entry("b1", "v001", 1, ("A", "B", 0.0), 1.0)
    b = xs.entry("b2", "v002", 2, ("A", "B", 0.0), 1.0, nx=30, ny=20)
    doc, _ = _run([a, b], opts={"base_design": "b2"})
    assert doc["base_design"] == _did(doc, "b2")
    with pytest.raises(EslError) as e:
        _run([a, b], opts={"base_design": "nope"})
    assert e.value.code == "BASE_DESIGN_INVALID"


def test_raw_of_loader_and_fields():
    a = xs.entry("r1", "v001", 1, ("A", "B", 0.0), 1.0)
    b = xs.entry("r2", "v002", 2, ("B", "A", 0.0), 1.0, nx=30, ny=20)
    raws = {e.entry_id: e.raw for e in (a, b)}
    lite = [LibraryEntry(meta=e.meta, summary=e.summary, raw=None) for e in (a, b)]
    doc, arr = _run(lite, env=xs.env(raw_of=lambda eid: raws[eid]))
    assert all(c["C"] is not None for c in doc["cells"])
    f = xc.fields(doc, arr, [("r1", "D1"), ("r1", "D2")])
    assert f["range"]["u"] == max(float(arr["grid_u"][0, 0].max()), float(arr["grid_u"][0, 1].max()))
    with pytest.raises(EslError) as e:
        xc.fields(doc, arr, [("r1", "D9")])
    assert e.value.code == "XC_NOT_AVAILABLE"
    with pytest.raises(EslError):
        xc.fields(doc, arr, [("r1", "D1")] * 5)
    assert os.path.basename(xc.JSON_NAME) == "xcompare.json"
