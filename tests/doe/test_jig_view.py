"""v0.23.3 지그 진단 뷰 · 하중 정의 보기 · 3D 다시 만들기(계약 esl_jig_view.md V-0233-1~4)."""
import glob
import hashlib
import json
import os

import numpy as np
import pytest
import test_jig_stages as T
import stage_patch

from esl.doe import jig as jg
from esl.doe import rank as rk
from esl.doe import scenario as sc
from esl.doe import stage_jig, stage_jig_view, stage_sources
from esl.doe import stages as stg
from esl.errors import EslError
from esl.library import _util as U
from esl.view3d import unpack_values


@pytest.fixture(scope="module")
def jrun(tmp_path_factory):
    t = tmp_path_factory.mktemp("jigview")
    mesh, doe = T.build_same(t)
    rad = doe["base"]["rad_path"]                                   # 상대 부품 /PART 제목(§1.6 — 영역·tie 그룹 제목)
    txt = open(rad).read()
    i = txt.rindex("/END") if "/END" in txt else len(txt)
    open(rad, "w").write(txt[:i] + "/PART/8\nNEIGHBOR_SHELL\n         1         1\n/PART/9\nNEIGHBOR_BLOCK\n         1         1\n" + txt[i:])
    out, post, ids = T.run(str(t / "o"), doe, mesh, rank=T.rank_snap())
    return out, post, ids, {**doe, "rank": T.rank_snap(), "rev": 1}


def _side(out):
    return U.read_json(os.path.join(out, "post", stage_jig_view.JIG_VIEW_JSON))


def _basis(out):
    z = U.load_npz(os.path.join(out, "prep", "jig.npz"))
    return z, stage_jig._jig_basis_of(z, int(z["a"].shape[1]))


def _mesh(out):
    return dict(sc.load_base(os.path.join(out, "prep"))[0].mesh)


# ---------------------------------------------------------------- V-0233-1 순수 함수
def test_kind_forces_and_response_superpose(jrun):
    out = jrun[0]
    z, basis = _basis(out)
    mesh = _mesh(out)
    N = z["node_id"].size
    jidx = np.asarray(z["jig_idx"], dtype=np.int64)
    fit = np.asarray(z["omega"], bool).copy()
    fit[jidx] = False
    h = jg.factor(mesh, jidx, {"backend": "superlu"})
    U_ = jg.basis_response(h, basis, fit)["U"]
    for a in np.asarray(z["a"], dtype=np.float64):
        parts = jg.kind_forces(basis, a, N)
        assert set(parts) == {"region", "body", "mode"}
        F = jg.forces(basis, a, N)
        np.testing.assert_allclose(sum(parts.values()), F, rtol=0, atol=1e-12 * max(1.0, np.abs(F).max()))
        kr = jg.kind_response(h, parts)
        want = np.einsum("k,kmi->mi", a, U_)
        np.testing.assert_allclose(kr["u"][fit], want, rtol=0, atol=1e-9 * np.abs(want).max())
        np.testing.assert_allclose(sum(kr["parts"].values()), kr["u"], rtol=0, atol=1e-14 * np.abs(want).max())


def test_diag_report_out_of_plane_fraction():
    n = 50
    rng = np.random.default_rng(1)
    nrm = np.tile([0.0, 1.0, 0.0], (n, 1))
    w = {"area": rng.uniform(1, 2, n), "normal": nrm}
    fm = np.ones(n, bool)
    s = rng.normal(size=n)
    u_out = nrm * s[:, None]
    u_in = np.stack([s, np.zeros(n), -s], axis=1)
    r1 = jg.diag_report(u_out, u_out, {"region": u_out, "body": 0 * u_out, "mode": 0 * u_out}, w, fm)
    assert r1["tgt_out_frac"] == pytest.approx(1.0) and r1["err_max"] == 0.0
    assert r1["contrib"] == {"region": pytest.approx(1.0), "body": 0.0, "mode": 0.0}
    r2 = jg.diag_report(u_in, 2 * u_in, {"region": u_in, "body": u_in, "mode": 0 * u_in}, w, fm)
    assert r2["tgt_out_frac"] == pytest.approx(0.0, abs=1e-15)
    assert r2["contrib"]["region"] == pytest.approx(0.5) and r2["umax_fit"] == pytest.approx(2 * r2["umax_tgt"])


# ---------------------------------------------------------------- V-0233-2 진단 산출
def test_diag_outputs_match_superposition(jrun):
    out, post, ids, _doe = jrun
    side = _side(out)
    assert side["schema"] == stage_jig_view.JIG_VIEW_SCHEMA and side["source"] == "bd_post" and side["warnings"] == []
    assert "view3d_jig" not in side                                           # BD_POST 는 result.json 에(불변)
    dg = side["jig_diag"]
    jd = U.read_json(os.path.join(out, "prep", "jig.json"))
    z, basis = _basis(out)
    mesh = _mesh(out)
    N = z["node_id"].size
    jidx = np.asarray(z["jig_idx"], dtype=np.int64)
    h = jg.factor(mesh, jidx, {"backend": "superlu"})
    zeids = [str(e) for e in z["entry_ids"].tolist()]
    assert [e["entry_id"] for e in dg["entries"]] == zeids and dg["n_jig"] == jd["fix"]["n_jig"]
    assert dg["n_contact"] == jd["n_contact"] and dg["n_patch"] == jd["n_patch"] and len(dg["regions"]) == len(jd["regions"])
    rv = jg.region_vertices(basis)
    for e in dg["entries"]:
        assert e["dirs"] == {k: f"d000_jigdiag_e{e['kk']:02d}_{k}" for k in ("tgt", "fit", "err")}
        a = np.asarray(z["a"][zeids.index(e["entry_id"])], dtype=np.float64)
        u_fit = jg.kind_response(h, jg.kind_forces(basis, a, N))["u"]
        je = next(x for x in jd["entries"] if x["entry_id"] == e["entry_id"])
        assert e["mac"] == je["mac"] and e["tie_rel"] == je["tie_rel"] and e["rot_deg"] == je["rot_deg"]
        assert set(e["contrib"]) == {"region", "body", "mode"} and 0.0 <= e["tgt_out_frac"] <= 1.0
        d = os.path.join(out, "post", "view3d", e["dirs"]["fit"])
        man = U.read_json(os.path.join(d, "manifest.json"))
        assert man["esl_run_id"] == e["entry_id"] and {s["dof"] for s in man["supports"]} == {"123"}
        assert man["ranges"]["u_max"] == pytest.approx(float(np.linalg.norm(u_fit, axis=1).max()), rel=1e-9)
        with open(os.path.join(d, "values.bin"), "rb") as fh:
            vals = unpack_values(fh.read(), man["values"]["arrays"], man["n_nodes"])
        uq = np.asarray(vals["u"], dtype=np.float64).reshape(-1, 3)
        sc = np.asarray(next(x for x in man["values"]["arrays"] if x["key"] == "u")["scale"], dtype=np.float64)
        assert np.abs(uq - u_fit).max() <= float(np.max(sc)) * 1.01                # 저장값 = Σ a_k U_k(양자화 안)
        F_reg = jg.kind_forces(basis, a, N)["region"].sum(axis=0)              # 화살표 합 = 영역 합력 합
        np.testing.assert_allclose(e["F_region_sum"], F_reg, rtol=1e-9, atol=1e-9 * max(1.0, np.abs(F_reg).max()))
        np.testing.assert_allclose(np.sum([f["F"] for f in e["forces"]], axis=0), e["F_region_sum"], rtol=1e-12, atol=1e-12)
        rg = U.read_json(os.path.join(d, stage_jig_view.JIG_REGIONS_JSON))
        assert [r["vertices"] for r in rg["regions"]] == [v.tolist() for v in rv]
        assert [r["kind"] for r in rg["regions"]] == [r["kind"] for r in jd["regions"]]
        tg = U.read_json(os.path.join(out, "post", "view3d", e["dirs"]["tgt"], "manifest.json"))
        er = U.read_json(os.path.join(out, "post", "view3d", e["dirs"]["err"], "manifest.json"))
        assert tg["ranges"]["u_max"] == pytest.approx(e["umax_tgt"], rel=1e-6) or tg["ranges"]["u_max"] >= e["umax_tgt"]
        assert er["ranges"]["u_max"] >= e["err_max"] * (1 - 1e-9)


def test_diag_off_and_legacy(tmp_path):
    mesh, doe = T.build_same(tmp_path / "a")
    doe["cfg"] = {**T.CFG_FULL, "bead_doe": {"enabled": True, "view3d": {"jig_diag": False}}}
    out, post, ids = T.run(str(tmp_path / "a" / "o"), doe, mesh, rank=T.rank_snap())
    assert not os.path.exists(os.path.join(out, "post", stage_jig_view.JIG_VIEW_JSON))
    assert not glob.glob(os.path.join(out, "post", "view3d", "*jigdiag*"))
    mesh, doe = T.build_same(tmp_path / "b")
    out, post, ids = T.run(str(tmp_path / "b" / "o"), doe, mesh)                     # 지그 없는 스냅샷 = 사이드카 없음
    assert not os.path.exists(os.path.join(out, "post", stage_jig_view.JIG_VIEW_JSON))


# ---------------------------------------------------------------- V-0233-3 하중 정의 보기
def test_rank_views_consistent_and_unmixed(jrun):
    out, post, ids, _doe = jrun
    rv = _side(out)["rank_views"]
    results = [U.read_json(p) for p in sorted(glob.glob(os.path.join(out, "run", "designs", "*", "result.json")))]
    for view, metric in (("jig", "jig"), ("full", "solve")):
        R = rk.rank(results, noise_floor=post.get("noise_floor"), metric=metric, lin_form="ritz", lin_valid=0.3)
        v = rv[view]
        assert v["metric"] == metric and v["C_ref"] == pytest.approx(R["C_ref"])
        assert [x["id"] for x in v["ranking"]] == [x["id"] for x in R["ranking"]]
        assert [x["score"] for x in v["ranking"]] == pytest.approx([x["score"] for x in R["ranking"]])
        assert [x["worst_entry_id"] for x in v["ranking"]] == [x["worst_entry_id"] for x in R["ranking"]]
        assert "sensitivity" in v and "sensitivity_reason" in v and v["per_esl_inline"] is True
    for x in rv["jig"]["ranking"] + [rv["jig"]["baseline"]]:
        assert not set(stage_sources.VIEW_DROP_JIG) & set(x) and x["epsmax"] is None
        for p in x.get("per_esl") or []:
            assert not {"C_solve", "rho", "imbalance_rel", "umax_def"} & set(p)
    by = {r["id"]: {p["entry_id"]: p for p in r["per_esl"]} for r in results}
    for x in rv["jig"]["ranking"]:
        assert x["umax"] == by[x["id"]][x["worst_entry_id"]]["umax_jig"]           # 지그 umax(mm)
    for x in rv["full"]["ranking"] + [rv["full"]["baseline"]]:
        assert not set(stage_sources.VIEW_DROP_FULL) & set(x)
    assert [x["id"] for x in rv["jig"]["ranking"]] == [x["id"] for x in post["ranking"]]   # metric jig 스터디 = 주 순위와 같음


# ---------------------------------------------------------------- V-0233-4 3D 다시 만들기 = 결과 파일 불변
def _hashes(out):
    pats = ["post/ranking.csv", "post/result.json", "post/per_esl.json", "post/designs.json", "report.html",
            "run/designs/*/result.json", "best/**/*"]
    h = {}
    for p in pats:
        for f in sorted(glob.glob(os.path.join(out, p), recursive=True)):
            if os.path.isfile(f):
                with open(f, "rb") as fh:
                    h[os.path.relpath(f, out)] = hashlib.sha256(fh.read()).hexdigest()
    return h


def test_regen_keeps_result_files(tmp_path):
    mesh, doe = T.build_same(tmp_path)
    out, post, ids = T.run(str(tmp_path / "o"), doe, mesh, rank=T.rank_snap())
    side0 = _side(out)
    # v0.23.1 형으로 되돌림: result.json 에 view3d_jig* 없음, 지그 3D·사이드카·진단 폴더 없음
    rp = os.path.join(out, "post", "result.json")
    res = U.read_json(rp)
    for k in ("view3d_jig", "view3d_jig_esl", "view3d_jig_ref"):
        res.pop(k)
    U.write_json(rp, res)
    import shutil
    for d in glob.glob(os.path.join(out, "post", "view3d", "*jig*")):
        shutil.rmtree(d)
    os.remove(os.path.join(out, "post", stage_jig_view.JIG_VIEW_JSON))
    before = _hashes(out)
    assert any(k.startswith("run/designs/") for k in before) and "report.html" in before
    spec = {"stage": "bd_post", "out": out, "doe": {**doe, "rank": T.rank_snap(), "rev": 1, "post_mode": "view3d"}}
    r = stg.run_stage(spec, lambda s: None)
    assert r["result"] is None and r["files"] == ["post/" + stage_jig_view.JIG_VIEW_JSON]
    assert _hashes(out) == before                                                  # 결과 파일 바이트 불변
    side = _side(out)
    assert side["source"] == "view3d_regen"
    assert {"view3d_jig", "view3d_jig_esl", "view3d_jig_ref"} <= set(side)
    assert side["view3d_jig"] == post["view3d_jig"] and side["view3d_jig_ref"] == post["view3d_jig_ref"]
    for d in side["view3d_jig"].values():
        assert os.path.isfile(os.path.join(out, "post", "view3d", d, "manifest.json"))
    assert json.dumps(side["rank_views"], sort_keys=True) == json.dumps(side0["rank_views"], sort_keys=True)
    assert [e["dirs"] for e in side["jig_diag"]["entries"]] == [e["dirs"] for e in side0["jig_diag"]["entries"]]
    # v0.23.2 형(result.json 에 view3d_jig 있음): 지그 응답 3D 는 다시 만들지 않음 → 사이드카에 키 없음
    res["view3d_jig"] = post["view3d_jig"]
    U.write_json(rp, res)
    stg.run_stage(spec, lambda s: None)
    assert "view3d_jig" not in _side(out)


def test_regen_backup_retention(tmp_path):
    """D-0.23.3-n: 다시 만들기가 옮긴 이전 진단 폴더 백업 = 최근 regen_keep_backups 개만(0 = 없음), 다른 단계 백업·링크는 건드리지 않음."""
    mesh, doe = T.build_same(tmp_path)
    out, _post, _ids = T.run(str(tmp_path / "o"), doe, mesh, rank=T.rank_snap())
    root = os.path.join(out, "_backup")
    os.makedirs(os.path.join(root, "20200101T000000_000000Z", "prep"))               # 다른 단계 백업 — 보존
    open(os.path.join(root, "20200101T000000_000000Z", "prep", "x.txt"), "w").write("keep")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "k.txt").write_text("keep")
    os.makedirs(os.path.join(root, "20200102T000000_000000Z", "post"))               # post/view3d 링크 = 따라가지 않음
    os.symlink(str(outside), os.path.join(root, "20200102T000000_000000Z", "post", "view3d"))

    def regen(keep):
        d = {**doe, "rank": T.rank_snap(), "rev": 1, "post_mode": "view3d", "cfg": {**T.CFG_FULL, "bead_doe": {"enabled": True, "view3d": {"regen_keep_backups": keep}}}}
        stg.run_stage({"stage": "bd_post", "out": out, "doe": d}, lambda s: None)

    def mine():
        return [t for t in sorted(os.listdir(root)) if os.listdir(os.path.join(root, t)) == ["post"] and not t.startswith("2020")]

    for _ in range(3):
        regen(1)
    assert len(mine()) == 1                                                         # 3번 다시 만들어도 최근 1개만
    assert os.path.isfile(os.path.join(root, "20200101T000000_000000Z", "prep", "x.txt"))
    assert (outside / "k.txt").read_text() == "keep" and os.path.islink(os.path.join(root, "20200102T000000_000000Z", "post", "view3d"))
    regen(2)
    regen(2)
    assert len(mine()) == 2
    regen(0)
    assert mine() == []                                                             # 0 = 백업 안 함


def test_regen_requires_result(tmp_path):
    mesh, doe = T.build_same(tmp_path)
    out = str(tmp_path / "o")
    os.makedirs(os.path.join(out, "post"))
    with pytest.raises(EslError) as ei:
        stg.run_stage({"stage": "bd_post", "out": out, "doe": {**doe, "rev": 1, "post_mode": "view3d"}}, lambda s: None)
    assert ei.value.code == "RESULT_NOT_READY"


# ---------------------------------------------------------------- V-0233-2b 상대 부품별 tie 요약(§1.6, 현장 2026-11-18 추가)
def test_tie_groups_pure():
    x = np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0], [10, 0, 0], [10, 3, 0], [50, 50, 0]], dtype=float)
    J = np.arange(6)
    tg = jg.tie_groups(x, J, [78, 78, 78, 12, 12, -1], cluster=[0, 0, 1, 2, 2, -1],
                       kinds=["SECONDARY", "SECONDARY", "MAIN", "SECONDARY", "SECONDARY", ""], titles={78: "PANEL", 12: "BRKT"})
    g = tg["groups"]
    assert [x_["other_part_id"] for x_ in g] == [78, 12, None] and tg["group_of"].tolist() == [0, 0, 0, 1, 1, 2]
    assert g[0] == {"other_part_id": 78, "other_part_title": "PANEL", "n_nodes": 3, "n_clusters": 2, "bbox_mm": [1.0, 2.0, 0.0],
                    "cluster_dmax_mm": 1.0, "kinds": ["MAIN", "SECONDARY"]}
    assert g[2]["other_part_title"] is None and g[2]["n_clusters"] == 0
    u = np.zeros((6, 3))
    u[4] = [0, 0, 2.0]
    assert jg.group_tie_rel(u, J, tg["group_of"], 3, 4.0) == [0.0, 0.5, 0.0]


def test_tie_groups_in_diag(jrun):
    out = jrun[0]
    dg = _side(out)["jig_diag"]
    jd = U.read_json(os.path.join(out, "prep", "jig.json"))
    assert dg["tie_partner_source"] == "deck" and sum(g["n_nodes"] for g in dg["tie_groups"]) == jd["fix"]["n_jig"]
    for g in dg["tie_groups"]:
        assert set(g) == {"other_part_id", "other_part_title", "n_nodes", "n_clusters", "bbox_mm", "cluster_dmax_mm", "kinds"}
        assert g["kinds"] and set(g["kinds"]) <= {"SECONDARY", "MAIN"}
    for e in dg["entries"]:
        je = next(x for x in jd["entries"] if x["entry_id"] == e["entry_id"])
        assert len(e["tie_rel_groups"]) == len(dg["tie_groups"])
        assert max(e["tie_rel_groups"]) == pytest.approx(je["tie_rel"], rel=1e-9)        # 그룹 최대 = 전체 tie_rel
    contact = [r for r in dg["regions"] if r["kind"] == "contact"]
    assert contact and {r["part"]: r["part_title"] for r in contact} == {8: "NEIGHBOR_SHELL", 9: "NEIGHBOR_BLOCK"}
    rg = U.read_json(os.path.join(out, "post", "view3d", dg["entries"][0]["dirs"]["fit"], stage_jig_view.JIG_REGIONS_JSON))
    assert len(rg["jig_groups"]) == len(rg["jig_vertices"]) and set(rg["jig_groups"]) == set(range(len(dg["tie_groups"])))
    assert [r["part_title"] for r in rg["regions"]] == [r["part_title"] for r in dg["regions"]]


def test_v0244_rank_sources_jig_method_rows_s2min():
    """v0.24.4 S2-min(esl_jig_case.md §6.1): jig_disp·jig_spring 행 = 사이드카 jig·need C_jd·C_js(P2c 가 채움)·drop 은 다른 지그
    방식 값 제외·drop_pe = jig 행과 같음, VIEW_METRICS jd·js(보기 전용 지표)."""
    from esl.doe import stiffness_metric as smm
    rows = {s["key"]: s for s in stage_sources.RANK_SOURCES}
    assert [s["key"] for s in stage_sources.RANK_SOURCES][:3] == ["jig", "jig_disp", "jig_spring"]
    assert all(set(r) == set(rows["jig"]) for r in rows.values())                # 모든 행 모든 열
    for k, pe, other in (("jig_disp", "jd", "js"), ("jig_spring", "js", "jd")):
        r = rows[k]
        assert (r["metric"], r["need"], r["sidecar"], r["umax_pe"], r["eps_pe"], r["uev_pe"]) == (
            pe, f"C_{pe}", "jig", f"umax_{pe}", None, f"umax_{pe}_ev")
        assert r["drop_pe"] == rows["jig"]["drop_pe"]
        assert set(r["drop"]) == set(stage_sources.VIEW_DROP_JIG) | {"C_jig", "umax_jig", f"C_{other}", f"umax_{other}"}
        assert smm.VIEW_METRICS[pe] == f"C_{pe}" and smm.metric_key(pe) == f"C_{pe}"
    assert rows["jig"]["drop"] == stage_sources.VIEW_DROP_JIG and rows["jig"]["need"] == "C_jig"           # jig 행 그대로


def test_rank_sources_table_drives_views(jrun, tmp_path, monkeypatch):
    """§2.1 출처 표: 행을 지우면 그 보기만 빠짐(호출부 분기 없음)."""
    import shutil
    out0, post, ids, doe = jrun
    out = str(tmp_path / "o")
    shutil.copytree(out0, out)
    stage_patch.patch(monkeypatch, "RANK_SOURCES", tuple(s for s in stage_sources.RANK_SOURCES if s["key"] != "full"))
    stg.run_stage({"stage": "bd_post", "out": out, "doe": {**doe, "post_mode": "view3d"}}, lambda s: None)
    assert set(_side(out)["rank_views"]) == {"jig"}       # v0.24.4 jig_disp·jig_spring 행 = need(C_jd·C_js) 없음 → 보기 없음
    assert {s["key"] for s in stage_sources.RANK_SOURCES} == {"jig", "jig_disp", "jig_spring", "bforce", "fint"}   # v0.24.0 경계력·내력 행(사이드카 bforce·fint — jig_view 무관)
