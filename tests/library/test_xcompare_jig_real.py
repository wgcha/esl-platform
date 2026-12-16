"""v0.25.4 ★ 실제 파이프라인 산출물 시험(계약 esl_library_xcompare_jig.md §12 ★ — V-0254-1·12·21·23·30·43 코어 부분).

코어 ``pipeline`` 으로 지그 포함 Case 를 만든다(synth_lib 판 · /BEGIN "Mg mm s" · 01_extract/jig_fixed tie 픽스처 — 워커 jig_prep 출력 형식) →
``python -m esl.library register`` → ``analyze`` → ``xcompare``(cli.xcompare_stage → 지그 출처 단계). 같은 모델 2버전(같은 크기 ·
다른 메시 = cross) + 같은 버전 다른 씬 1개. 단위계 "kg mm ms" 로 바꾼 실제 덱 1개(N2).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "pipeline"))

import synth_lib  # noqa: E402
from test_jig_case import write_fixed  # noqa: E402

from esl import pipeline  # noqa: E402
from esl.library import _util as U  # noqa: E402
from esl.library import cli as lcli  # noqa: E402
from esl.library import settings as st  # noqa: E402
from esl.library import store  # noqa: E402
from esl.library import xcompare as xc  # noqa: E402
from esl.mech import bforce, jig_bc, kabsch  # noqa: E402

LCFG = os.path.join(synth_lib.ROOT, "config", "library.example.yaml")
# (모델 버전, nx, ny, 패턴, 크기, 씬 이름)
SPECS = [("v001", 24, 16, "A", 1.0, "01_Corner_Drop_1st_Scene1_Corner146"),
         ("v001", 24, 16, "B", 1.0, "02_Edge_Drop_1st_Scene2_Edge34"),
         ("v002", 30, 20, "A", 0.95, "01_Corner_Drop_1st_Scene1_Corner146")]
BOLT_REL = [(f, g) for f in (0.15, 0.5, 0.85) for g in (0.2, 0.8)]
R_TIE = 13.0


def _lib(*args):
    lines = []
    rc = lcli.main(list(args), echo=lines.append)
    return rc, "\n".join(lines)


def _case(base, k, ver, nx, ny, pat, amp, scene, units=None):
    h3d = f"F:/Hyper_work/VD_26y/75QX10A/75QX10A_{ver}_261019/FREE/{scene}_comp.h3d"
    root = os.path.join(base, f"case{k}")
    c = synth_lib.build(root, h3d, 1.0, nx, ny, pat, amp)
    if units:                                     # 실제 덱의 /BEGIN 입력 단위 행을 바꾼다(N2 — 힘 단위)
        txt = open(c["rad"], encoding="utf-8").read()
        old = "Mg".rjust(20) + "mm".rjust(20) + "s".rjust(20)
        new = "".join(x.rjust(20) for x in units.split())
        assert old in txt
        open(c["rad"], "w", encoding="utf-8").write(txt.replace(old, new))
    cfg = synth_lib.config64(os.path.join(root, "esl64.yaml"))
    out = os.path.join(root, "out")
    kw = dict(config_path=cfg, rad=c["rad"], results=c["csv"], out=out, echo=lambda *a: None)
    pipeline.run(stage="extract", **kw)
    X = c["X0"]
    lo, hi = X.min(0), X.max(0)
    pts = [(lo[0] + f * (hi[0] - lo[0]), lo[2] + g * (hi[2] - lo[2])) for f, g in BOLT_REL]
    idx = np.unique(np.concatenate([np.flatnonzero(np.hypot(X[:, 0] - x, X[:, 2] - z) <= R_TIE) for x, z in pts]))
    write_fixed(out, c, idx)                      # 워커 jig_prep(paicad fixed-scan) 출력 형식
    for s in ("tstar", "esl", "validate"):
        pipeline.run(stage=s, **kw)
    assert U.read_json(os.path.join(out, "04_esl", "jig_spring.json"))["status"] == "ok"
    return {"out": out, "c": c}


def _tree(d):
    """폴더 전체 파일 → (크기, mtime_ns, sha256)."""
    res = {}
    for dp, _dn, fns in os.walk(d):
        for fn in fns:
            p = os.path.join(dp, fn)
            s = os.stat(p)
            res[p] = (s.st_size, s.st_mtime_ns, hashlib.sha256(open(p, "rb").read()).hexdigest())
    return res


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    base = str(tmp_path_factory.mktemp("xj_real"))
    cases = [_case(base, k, *sp) for k, sp in enumerate(SPECS)]
    root = os.path.join(base, "esl_root")
    ids = []
    for c in cases:
        rc, txt = _lib("register", "--root", root, "--case", c["out"], "--config", LCFG, "--by", "tester")
        assert rc == 0, txt
        ids.append(re.search(r"\[register\] (E[0-9a-f]{12})", txt).group(1))
    rc, txt = _lib("analyze", "--root", root, "--config", LCFG, "--id", "AXJ", "--n-representative", "2")
    assert rc == 0, txt
    d = store.analysis_dir(root, "AXJ")
    before = {"cases": {c["out"]: _tree(c["out"]) for c in cases}, "lib": _tree(os.path.join(root, "library"))}
    rc, txt = _lib("xcompare", "--root", root, "--config", LCFG, "--analysis", "AXJ")
    assert rc == 0, txt
    after = {"cases": {c["out"]: _tree(c["out"]) for c in cases}, "lib": _tree(os.path.join(root, "library"))}
    return {"base": base, "cases": cases, "root": root, "ids": ids, "dir": d, "before": before, "after": after, "log": txt}


def test_v23_files_and_no_writes_outside_analysis(world):
    """V-0254-23 ★: Case 폴더·항목 폴더 전체(목록·mtime·sha256) 같음, 쓰는 곳 = 분석 폴더(출처 파일·색인)."""
    assert world["before"] == world["after"]
    d = world["dir"]
    for n in ("xcompare.json", "xcompare.npz", "xcompare_jig_spring.json", "xcompare_jig_spring.npz", "xcompare_sources.json"):
        assert os.path.isfile(os.path.join(d, n)), n


def test_v1_self_cell_equals_case(world):
    """V-0254-1 ★: self 칸 jig.C_mix·E = Case jig_spring.json energy(상대 1e-9), 응답 u(파트 Kabsch 제거) = Case u_val MAC ≥ 1−1e-9 ·
    최대차 ≤ 1e-9·umax. u 는 같은 계산 경로(run_source 의 _jig_ids)를 다시 불러 받는다."""
    doc = U.read_json(os.path.join(world["dir"], "xcompare_jig_spring.json"))
    assert doc["status"] == "ok" and doc["source"] == "jig_spring"
    by_case = {e: c for e, c in zip(world["ids"], world["cases"])}
    n = 0
    for c in doc["cells"]:
        if c["relation"] != "self" or c.get("skipped"):
            continue
        jd = U.read_json(os.path.join(by_case[c["load"]]["out"], "04_esl", "jig_spring.json"))
        assert c["jig"]["via"] == "case"
        for k in ("C_mix", "E"):
            assert abs(c["jig"][k] - jd["energy"][k]) <= 1e-9 * abs(jd["energy"][k]), (k, c["jig"][k], jd["energy"][k])
        n += 1
    assert n == 3
    # u: 같은 함수로 다시(파일에는 격자 평균만 있음)
    e = store.load_entry(world["root"], world["ids"][0], raw=True)
    z = U.load_npz(os.path.join(world["cases"][0]["out"], "04_esl", "jig_spring.npz"))
    env = lcli.xcompare_env()
    ctx = xc._Ctx([e], None, env, xc.thresholds_of(None))
    ctx.designs = {"D1": {"id": "D1", "entry_id": e.entry_id, "frame": e.meta["frame"]}}
    msgs = xc._messages()
    _row, fd = xc._jig_find("jig_spring", e, ctx, msgs)
    stats = {"n_factorizations": 0, "n_solves": 0}
    r = xc._jig_ids(ctx, ctx.designs["D1"], None, [e.entry_id], {e.entry_id: fd}, xc._jig_env(env),
                    xc.SOURCES["jig_spring"], None, stats)[e.entry_id]
    X = np.asarray(e.raw["x0"], dtype=np.float64)
    u_val = kabsch.remove_rigid(X, r["u"])[0]
    ref = np.asarray(z["u_val"], dtype=np.float64)
    assert bforce.mac(u_val, ref) >= 1.0 - 1e-9
    assert float(np.abs(u_val - ref).max()) <= 1e-9 * float(np.linalg.norm(ref, axis=1).max())
    assert stats["n_factorizations"] == 1


def test_v12_sources_index_and_default(world):
    """V-0254-12 ★·§6.2: 색인 기본 = 지그 스프링(실제 = 지그 스프링), S-SRC 글자 = 지그 문서 안 S-SRC, 전 노드 문서에는 S-SRC·S-SRCMISS
    없음. cross 칸 = 격자 지그(grid)."""
    d = world["dir"]
    idx = xc.load_sources(d)
    assert idx["schema"] == xc.SOURCES_SCHEMA and idx["default"] == "jig_spring" and idx["effective"] == "jig_spring"
    assert [x["key"] for x in idx["items"]] == ["jig_spring", "full"] and all(x["status"] == "ok" for x in idx["items"])
    jd, ja = xc.load(d, "jig_spring")
    fd, _ = xc.load(d)
    assert "source_compare" not in fd and all(s["id"] not in ("S-SRC", "S-SRCMISS") for s in fd["summary"]["sentences"])
    if idx["sentence"] is not None:
        s_src = [s for s in jd["summary"]["sentences"] if s["id"] == "S-SRC"]
        assert s_src == [idx["sentence"]]
    assert {c["jig"]["via"] for c in jd["cells"] if c.get("jig")} == {"case", "grid"}
    for c in jd["cells"]:
        if c.get("jig") and c["jig"]["via"] == "grid":
            assert set(xc.JIG_MAP_KEYS) <= set(c["jig_map"]) and c["transfer"]["dF_rel"] is not None
    assert jd["summary"]["limit"]["code"] == "LIMIT_JIG_SPRING"
    assert ja["grid_F"].shape[:2] == (len(jd["loads"]), len(jd["designs"]))
    assert all(x["jig"]["status"] == "ok" and len(x["jig"]["npz_sha256"]) == 64 for x in jd["loads"])
    assert "case_dir" not in json.dumps(jd, ensure_ascii=False)                 # 경로는 적지 않음(§4.3)


def test_v21_full_doc_unchanged_by_jig_source(world, tmp_path):
    """V-0254-21 ★: 같은 입력을 sources [full] 로 다시 → xcompare.json(created_at·seconds 제외)·npz 바이트 같음, 지그 파일·색인 없음."""
    root, d = world["root"], world["dir"]
    cfg1 = copy.deepcopy(st.load(LCFG))
    cfg1["xcompare"]["sources"] = ["full"]
    out1 = os.path.join(str(tmp_path), "a1")
    os.makedirs(out1)
    for n in ("analysis.json", "mapped_loads.npz"):
        with open(os.path.join(d, n), "rb") as a, open(os.path.join(out1, n), "wb") as b:
            b.write(a.read())
    res = U.read_json(os.path.join(d, "analysis.json"))
    entries = [store.load_entry(root, c["entry_id"], raw=False) for c in res["cases"]]
    env = lcli.xcompare_env()
    env["raw_of"] = lambda eid: store.load_entry(root, eid, raw=True).raw
    lcli.xcompare_stage(out1, U.Writer(str(tmp_path)), entries, None, res, cfg1, env, echo=lambda *_: None)
    a, b = U.read_json(os.path.join(d, "xcompare.json")), U.read_json(os.path.join(out1, "xcompare.json"))
    for x in (a, b):
        x.pop("created_at")
        x["stats"].pop("seconds")
    assert a == b
    assert open(os.path.join(d, "xcompare.npz"), "rb").read() == open(os.path.join(out1, "xcompare.npz"), "rb").read()
    assert not any(n.startswith("xcompare_") for n in os.listdir(out1))
    assert a["inputs"]["force_unit"] == "N"


def test_v30_force_unit_real_decks(world, tmp_path):
    """V-0254-30 ★: 실제 파이프라인 항목(/BEGIN "Mg mm s") → inputs.force_unit "N"(두 출처), 단위계를 "kg mm ms" 로 바꾼 실제 덱 → "kN"."""
    for src in (None, "jig_spring"):
        doc, _ = xc.load(world["dir"], src)
        assert doc["inputs"]["units_label"] == "Mg mm s" and doc["inputs"]["force_unit"] == "N"
    c = _case(str(tmp_path), 9, "v001", 24, 16, "A", 1.0, "01_Corner_Drop_1st_Scene1_Corner146", units="kg mm ms")
    root = os.path.join(str(tmp_path), "root")
    rc, txt = _lib("register", "--root", root, "--case", c["out"], "--config", LCFG)
    assert rc == 0, txt
    rc, txt = _lib("analyze", "--root", root, "--config", LCFG, "--id", "AKG", "--n-representative", "1")
    assert rc == 0, txt
    rc, txt = _lib("xcompare", "--root", root, "--config", LCFG, "--analysis", "AKG")
    assert rc == 0, txt
    doc, _ = xc.load(store.analysis_dir(root, "AKG"))
    assert doc["inputs"]["units_label"] == "kg mm ms" and doc["inputs"]["force_unit"] == "kN"
