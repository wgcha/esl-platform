"""v0.25.4 지그 출처 코어 시험(계약 esl_library_xcompare_jig.md §12.1 V-0254-2·3·6·7·8·9·10·11·13·14·15·16·17·18·19·20, §12.2 V-22·26).

합성 세계 = tests/library/xj_synth(판 메시 + 실제 Case 와 같은 순수 함수로 만든 가짜 Case 지그 폴더 · 메타 꼴은 실제 항목). 실제 파이프라인
산출물 시험(★)은 test_xcompare_jig_real.py.
"""
from __future__ import annotations

import ast
import copy
import os
import re

import numpy as np
import pytest
import xj_synth as xj

from esl.errors import EslError
from esl.library import _util as U
from esl.library import cli, narrate
from esl.library import report_analysis as ra
from esl.library import settings as st
from esl.library import xcompare as xc
from esl.mech import jig_bc

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TH = st.xcompare_thresholds({})
MSG = xc._messages()
RAW_CODE = re.compile(r"[A-Z]+_[A-Z_]+")


def _thick(mesh, k=2.0):
    m = dict(mesh)
    m["thickness"] = np.asarray(mesh["thickness"], dtype=float) * k
    return m


@pytest.fixture(scope="module")
def w1(tmp_path_factory):
    """설계안 3: D1 = A(v001 — 하중 2), D2 = B(v002 다른 메시 — 하중 1, cross), D3 = A 두께 2배(v003 대상 — topo)."""
    root = str(tmp_path_factory.mktemp("xj1"))
    A = xj.plate(5.0)
    B = xj.plate(4.0, tri_cols=6, node_base=100001)
    es = [xj.entry("EA0", A, 0, root, scene=1), xj.entry("EA1", A, 1, root, scene=2, drop="Edge", orient="34"),
          xj.entry("EB0", B, 0, root, version="v002", scene=1)]
    tgt = xj.entry("ET", _thick(A), 0, root, version="v003", case=False)
    env = xj.env()
    opts = {"thresholds": None, "base_design": "EA0"}
    full, _ = xc.run(es, tgt, opts, env)
    jd, ja = xc.run_source("jig_spring", full, es, tgt, opts, env)
    return {"root": root, "es": es, "tgt": tgt, "env": env, "opts": opts, "full": full, "jd": jd, "ja": ja, "A": A, "B": B}


def _cell(doc, load, design):
    return next(c for c in doc["cells"] if c["load"] == load and c["design"] == design)


def _did(doc, eid):
    return next(d["id"] for d in doc["designs"] if d["entry_id"] == eid)


def test_v2_ref_and_score(w1):
    jd = w1["jd"]
    base = jd["base_design"]
    assert base == _did(jd, "EA0")
    for c in jd["cells"]:
        if not xc._ok(c):
            continue
        b = _cell(jd, c["load"], base)
        assert c["jig"]["ref"] == base
        if c["design"] == base:
            assert c["C"] == pytest.approx(c["jig"]["E"], rel=1e-12) and c["rel_C"] == 0.0
        else:
            want = jig_bc.score(c["jig"]["C_mix"], b["jig"]["C_mix"], b["jig"]["E"]) - 1.0
            assert c["rel_C"] == pytest.approx(want, rel=1e-12, abs=1e-15)
    assert {(c["relation"], c["jig"]["via"]) for c in jd["cells"] if c.get("jig")} == \
        {("self", "case"), ("cross", "grid"), ("topo", "node")}


def test_v3_topo_thicker_is_better(w1):
    jd = w1["jd"]
    dt = _did(jd, "ET")
    for eid in ("EA0", "EA1"):
        c = _cell(jd, eid, dt)
        assert c["relation"] == "topo" and c["rel_C"] < -TH["sig_pct"] / 100.0
    col = next(x for x in jd["cols"] if x["design"] == dt)
    assert col["rel_C_worst"] < -TH["sig_pct"] / 100.0


def test_v6_identity_cross_matches_self(w1, tmp_path):
    """V-0254-6: 하중 항목 메시를 다른 mesh_sha 로(같은 좌표 — 노드 ID 만 바꿈) 다시 저장해 cross 로 풀면 self 와
    |ΔC_mix|/E ≤ 1e-2 · MAC ≥ 0.999."""
    A = w1["A"]
    A2 = dict(A)
    A2["node_id"] = np.asarray(A["node_id"], dtype=np.int64) + 700000
    e = xj.entry("EI0", A, 0, str(tmp_path), scene=1)
    t = xj.entry("EI2", A2, 0, str(tmp_path), version="v009", case=False)
    full, _ = xc.run([e], t, {"thresholds": None, "base_design": "EI0"}, w1["env"])
    jd, _ = xc.run_source("jig_spring", full, [e], t, {"thresholds": None, "base_design": "EI0"}, w1["env"])
    cs = _cell(jd, "EI0", _did(jd, "EI0"))
    cc = _cell(jd, "EI0", _did(jd, "EI2"))
    assert cs["relation"] == "self" and cc["relation"] == "cross" and cc["jig"]["via"] == "grid"
    assert abs(cc["jig"]["C_mix"] - cs["jig"]["C_mix"]) / cs["jig"]["E"] <= 1e-2
    pd = next(p for p in jd["pairs_design"] if p["load"] == "EI0")
    assert pd["mac"] >= 0.999
    assert cc["jig_map"]["n_force"] == 0 and cc["jig_map"]["ref"] is False


def test_v7_other_mesh_no_force(w1):
    """V-0254-7: 다른 메시(요소 크기·삼각 분할 다름) cross 칸: 강제 부여 0 · 참고 아님 · 하중 전달 합력·모멘트 오차 ≤ 1e-6."""
    jd = w1["jd"]
    cc = [c for c in jd["cells"] if c.get("jig") and c["jig"]["via"] == "grid"]
    assert cc
    for c in cc:
        jm = c["jig_map"]
        assert jm["n_force"] == 0 and jm["ref"] is False and jm["n_miss"] == 0
        assert jm["load_dF_rel"] <= 1e-6 and jm["load_dM_rel"] <= 1e-6


def test_v8_filled_holes_forced_far_ref(tmp_path):
    """V-0254-8: 체결부 자리가 없는 설계안(설계안 판 전체를 옮겨 체결부와 멀게) → 강제 부여 ≥ 1 · 먼 강제 → JIG_GRID_TIE_FAR · 참고 칸 ·
    TRUST_JIG_MAP · 가장 유리 판정이 BEST_REF."""
    import synth_jig_grid as G
    A = xj.plate(5.0)
    Fh = G.holes(xj.plate(4.0, tri_cols=6, node_base=100001), range(len(G.BOLTS)), r=25.0)
    es = [xj.entry("EF0", A, 0, str(tmp_path), scene=1)]
    tgt = xj.entry("EFT", Fh, 0, str(tmp_path), version="v002", case=False)
    env = xj.env()
    full, _ = xc.run(es, tgt, {"thresholds": None, "base_design": "EF0"}, env)
    jd, _ = xc.run_source("jig_spring", full, es, tgt, {"thresholds": None, "base_design": "EF0"}, env)
    c = _cell(jd, "EF0", _did(jd, "EFT"))
    assert c["relation"] == "cross" and xc._ok(c), c.get("skipped")
    jm = c["jig_map"]
    assert jm["n_force"] >= 1 and jm["n_far"] >= 1 and jm["ref"] is True
    assert "JIG_GRID_TIE_FORCED" in jm["codes"] and "JIG_GRID_TIE_FAR" in jm["codes"]
    codes = [w["code"] for w in jd["warnings"] if w.get("design") == c["design"]]
    assert "JIG_GRID_TIE_FAR" in codes and all(w["text"] for w in jd["warnings"])
    ids = {s["id"]: s for s in jd["summary"]["sentences"]}
    assert ids["S-TRUST"]["code"] == "TRUST_JIG_MAP"
    if "S-BEST" in ids:
        assert ids["S-BEST"]["code"] == "BEST_REF" and ids["S-BEST"]["level"] == "warn"


def test_v9_missing_sources(w1, tmp_path):
    """V-0254-9: 지그 자료 없는 하중 1개씩(npz 없음 · status != ok · u_rel 다름) → 지그 행 비움 XC_JIG_NO_SOURCE, 전 노드 행 그대로,
    S-SRCMISS 수·이름."""
    A = w1["A"]
    root = str(tmp_path)
    es = [xj.entry("EM0", A, 0, root, scene=1), xj.entry("EM1", A, 1, root, scene=2, drop="Edge", orient="34"),
          xj.entry("EM2", A, 2, root, scene=3, drop="Face", orient="3"), xj.entry("EM3", A, 0, root, scene=4, u_scale=2.0)]
    os.remove(os.path.join(root, "cases", "EM1", "04_esl", "jig_spring.npz"))
    jp = os.path.join(root, "cases", "EM2", "04_esl", "jig_spring.json")
    j = U.read_json(jp)
    j.update(status="unavailable", code="JIG_NO_TIE", reason="tie 없음")
    U.write_json(jp, j)
    z = dict(np.load(os.path.join(root, "cases", "EM3", "04_esl", "u_rel.npz")))
    np.savez(os.path.join(root, "cases", "EM3", "04_esl", "u_rel.npz"), node_id=z["node_id"], u_rel=z["u_rel"] * 1.5)
    env = w1["env"]
    full, _ = xc.run(es, None, {"thresholds": None}, env)
    jd, _ = xc.run_source("jig_spring", full, es, None, {"thresholds": None}, env)
    st_ = {x["id"]: x["jig"] for x in jd["loads"]}
    assert st_["EM0"]["status"] == "ok"
    assert [st_[k]["status"] for k in ("EM1", "EM2", "EM3")] == ["missing"] * 3
    assert st_["EM1"]["code"] == "JIG_NO_DATA" and st_["EM2"]["code"] == "JIG_NO_TIE"     # find 사유 코드 그대로
    for x in jd["loads"] + [c["skipped"] for c in jd["cells"] if c.get("skipped")]:       # 문구에는 코드 없음(v0.26.0)
        text = x["jig"]["reason"] if "jig" in x else x["text"]
        assert text is None or not RAW_CODE.search(text), text
    for k in ("EM1", "EM2", "EM3"):
        c = [c for c in jd["cells"] if c["load"] == k]
        assert all(x["skipped"]["code"] == "XC_JIG_NO_SOURCE" for x in c)
        assert all(xc._ok(x) for x in full["cells"] if x["load"] == k)
        assert all(k not in (p["a"], p["b"]) for p in jd["pairs_load"])
    s = next(x for x in jd["summary"]["sentences"] if x["id"] == "S-SRCMISS")
    assert s["level"] == "warn" and "3개" in s["text"] and MSG["SRC_jig_spring"] in s["text"]


def test_v10_all_missing_fallback(w1, tmp_path):
    """V-0254-10: 모든 하중 지그 자료 없음 → 지그 문서 skipped(XC_JIG_NO_SOURCE) → effective = full, 색인 SRC_FALLBACK."""
    es = [xj.entry("EN0", w1["A"], 0, str(tmp_path), case=False)]
    env = w1["env"]
    full, _ = xc.run(es, None, {"thresholds": None}, env)
    jd, ja = xc.run_source("jig_spring", full, es, None, {"thresholds": None}, env)
    assert jd["status"] == "skipped" and jd["reason"]["code"] == "XC_JIG_NO_SOURCE" and ja is None
    assert MSG["REASON_JIG_NOT_FOUND"].format(src=MSG["SRC_jig_spring"]) in jd["reason"]["text"]
    idx = xc.finish_sources({"full": full, "jig_spring": jd}, ["jig_spring", "full"], "jig_spring", MSG, TH)
    assert idx["effective"] == "full" and idx["sentence"]["code"] == "SRC_FALLBACK" and idx["sentence"]["level"] == "warn"
    assert idx["sentence"]["text"] == "지그 스프링 자료가 없어 전 노드 ESL 출처로 보여 줍니다."
    it = next(x for x in idx["items"] if x["key"] == "jig_spring")
    assert it["reason"]["text"] == MSG["REASON_JIG_NOT_FOUND"].format(src=MSG["SRC_jig_spring"])     # 사유 1번만
    assert "source_compare" not in full


def test_jig_messages_have_no_raw_code():
    """v0.26.0: 지그 사유·출처 문구 자원에 원시 코드·설정 키가 없음."""
    for k, t in MSG.items():
        if k.startswith(("REASON_JIG", "REASON_XC_JIG", "SRC_")):
            assert not RAW_CODE.search(re.sub(r"\{[^}]*\}", "", t)) and "." not in t.rstrip("."), (k, t)


def _agree_doc(src, cw, rows=None):
    designs = [{"id": f"D{i + 1}", "label": f"v00{i + 1}"} for i in range(len(cw))]
    cols = [{"design": d["id"], "C_worst": c, "rel_C_worst": c / cw[0] - 1.0, "rel_u_worst": 0.0, "worst_load": "L1"}
            for d, c in zip(designs, cw)]
    cells = [{"load": "L1", "design": d["id"], "C": c, "skipped": None} for d, c in zip(designs, cw)]
    return {"source": src, "designs": designs, "cols": cols, "cells": cells, "base_design": "D1",
            "rows": rows or [{"load": "L1", "order": [d["id"] for d in designs], "best": "D1"}]}


def test_v11_agree_verdicts():
    """V-0254-11: 일치 판정 same · partial · diff · na + ADD_SRC_ROWS, 경계(정확히 sig)."""
    sig = 5.0
    a = _agree_doc("jig_spring", [100.0, 90.0])                  # D2 가 10 % 유리
    b = _agree_doc("full", [100.0, 92.0])
    assert narrate.agree(a, b, sig)["verdict"] == "same" and narrate.agree(a, b, sig)["best_a"] == "D2"
    b2 = _agree_doc("full", [100.0, 98.0])                       # 차이 작음
    assert narrate.agree(a, b2, sig)["verdict"] == "partial"
    b3 = _agree_doc("full", [100.0, 108.0])                      # 반대 판정 → diff
    r = narrate.agree(a, b3, sig)
    assert r["verdict"] == "diff" and r["best_a"] == "D2" and r["best_b"] == "D1"
    assert narrate.agree(_agree_doc("jig_spring", [100.0]), _agree_doc("full", [100.0]), sig)["verdict"] == "na"
    edge = _agree_doc("jig_spring", [100.0, 100.0 / 1.05])      # 2위 차이 정확히 sig → "비슷 아님"(유리 판정)
    assert narrate.best_design(edge, sig) == "D2"
    ra_ = [{"load": "L1", "order": ["D2", "D1"], "best": "D2"}]
    rb_ = [{"load": "L1", "order": ["D1", "D2"], "best": "D1"}]
    ad = _agree_doc("jig_spring", [100.0, 90.0], ra_)
    bd = _agree_doc("full", [100.0, 92.0], rb_)
    for d, cs in ((ad, (100.0, 90.0)), (bd, (92.0, 100.0))):
        d["cells"] = [{"load": "L1", "design": "D1", "C": cs[0], "skipped": None},
                      {"load": "L1", "design": "D2", "C": cs[1], "skipped": None}]
    r = narrate.agree(ad, bd, sig)
    assert r["rows_n"] == 1 and r["rows_flip"] == [{"load": "L1", "best_a": "D2", "best_b": "D1"}]
    s = narrate.src_sentence(r, ad["designs"], MSG)
    assert s["id"] == "S-SRC" and "하중 1개" in s["text"]


def test_v12_13_sentence_one_place_and_cap(w1):
    """V-0254-12·13: 색인 sentence == 실제 기본 문서 S-SRC(같은 객체), 문장 순서 = 규칙 표 순서 · 상한 8."""
    full, jd = copy.deepcopy(w1["full"]), copy.deepcopy(w1["jd"])
    docs = {"full": full, "jig_spring": jd}
    idx = xc.finish_sources(docs, ["jig_spring", "full"], "jig_spring", MSG, TH)
    assert idx["effective"] == "jig_spring"
    ss = [s for s in jd["summary"]["sentences"] if s["id"] == "S-SRC"]
    assert (ss == [idx["sentence"]]) if idx["sentence"] else not ss
    assert full == w1["full"]
    order = [r["id"] for r in narrate.RULES]
    got = [s["id"] for s in jd["summary"]["sentences"]]
    assert got == sorted(got, key=order.index) and len(got) <= TH["max_sentences"]
    assert order.index("S-SRC") == order.index("S-MEM") + 1 and order.index("S-SRCMISS") == order.index("S-SRC") + 1


def test_v14_budget(tmp_path):
    """V-0254-14: max_factorizations 2 · 설계안 2 · 원천 묶음 2 → ① 기준 × 묶음(하중 많은 순) ② 자기 묶음 순으로 2쌍, 나머지 XC_JIG_BUDGET +
    CUT_JIG_BUDGET, 두 번 실행 같은 목록."""
    root = str(tmp_path)
    A = xj.plate(5.0)
    B = xj.plate(4.0, tri_cols=6, node_base=100001)
    es = [xj.entry("EP0", A, 0, root, scene=1), xj.entry("EP1", A, 1, root, scene=2, drop="Edge", orient="34"),
          xj.entry("EQ0", B, 0, root, version="v002", scene=1)]
    env = xj.env()
    o = {"thresholds": None, "base_design": "EP0", "jig": {"max_factorizations": 2}}
    full, _ = xc.run(es, None, o, env)
    outs = [xc.run_source("jig_spring", full, es, None, o, env)[0] for _ in range(2)]
    jd = outs[0]
    cut = sorted((c["load"], c["design"]) for c in jd["cells"] if (c["skipped"] or {}).get("code") == "XC_JIG_BUDGET")
    d1, d2 = _did(jd, "EP0"), _did(jd, "EQ0")
    # ① (D1, 묶음 A — 하중 2) ② (D1, 묶음 B) … 상한 2 → D2 의 두 쌍이 넘침
    assert cut == sorted([("EP0", d2), ("EP1", d2), ("EQ0", d2)])
    assert cut == sorted((c["load"], c["design"]) for c in outs[1]["cells"] if (c["skipped"] or {}).get("code") == "XC_JIG_BUDGET")
    assert jd["stats"]["n_factorizations"] == 2 and d1 != d2
    s = next(x for x in jd["summary"]["sentences"] if x["id"] == "S-CUT")
    assert s["code"] == "CUT_JIG_BUDGET" and "3칸" in s["text"]


def test_v15_memory_follows_full(w1, monkeypatch):
    """V-0254-15: 전 노드가 XC_MEMORY 로 비운 설계안 → 지그 문서도 같은 열 XC_MEMORY, 분해 시도 0."""
    full = copy.deepcopy(w1["full"])
    dx = _did(full, "EB0")
    for c in full["cells"]:
        if c["design"] == dx and c["relation"] != "size":
            c.update(C=None, skipped={"code": "XC_MEMORY", "text": MSG["REASON_XC_MEMORY"]})
    calls = []
    real = xc._jig_grid
    monkeypatch.setitem(xc._JIG_FN, "grid", lambda ctx, d, *a, **k: calls.append(d["id"]) or real(ctx, d, *a, **k))
    jd, _ = xc.run_source("jig_spring", full, w1["es"], w1["tgt"], w1["opts"], w1["env"])
    assert all((c["skipped"] or {}).get("code") == "XC_MEMORY" for c in jd["cells"] if c["design"] == dx)
    assert dx not in calls
    assert any(s["id"] == "S-MEM" for s in jd["summary"]["sentences"])


def test_v16_jig_disp_opt_and_config(w1):
    """V-0254-16: jig_disp = opt(설정에 넣으면 계산 — 문서 한계 LIMIT_JIG_DISP), later 출처 = CONFIG_INVALID."""
    root = w1["root"]
    A = w1["A"]
    es = [xj.entry("ED0", A, 0, root, scene=1, methods=("prescribed", "spring"))]
    full, _ = xc.run(es, None, {"thresholds": None}, w1["env"])
    jd, _ = xc.run_source("jig_disp", full, es, None, {"thresholds": None}, w1["env"])
    assert jd["source"] == "jig_disp" and jd["summary"]["limit"]["code"] == "LIMIT_JIG_DISP" and xc._ok(jd["cells"][0])
    cfg = {"xcompare": {"sources": ["full", "jig_spring", "jig_disp"]}}
    assert st.xcompare_sources(cfg)["sources"] == ["full", "jig_spring", "jig_disp"]
    for bad in (["full", "jig"], ["full", "bforce"], ["jig_spring"], ["full", "full"], ["full", "nope"]):
        with pytest.raises(EslError) as e:
            st.xcompare_sources({"xcompare": {"sources": bad}})
        assert e.value.code == "CONFIG_INVALID"
    assert st.xcompare_sources({"xcompare": {"sources": ["full"], "default_source": "jig_spring"}})["default_source"] == "full"
    with pytest.raises(EslError):
        xc.run_source("jig", full, es, None, {"thresholds": None}, w1["env"])


def test_v17_deterministic(w1):
    a, aa = xc.run_source("jig_spring", w1["full"], w1["es"], w1["tgt"], w1["opts"], w1["env"])
    b, bb = w1["jd"], w1["ja"]
    a, b = copy.deepcopy(a), copy.deepcopy(b)
    for x in (a, b):
        x.pop("created_at")
        x["stats"].pop("seconds")
    assert a == b
    assert all(np.array_equal(aa[k], bb[k]) for k in aa) and set(aa) == set(bb)


def test_v18_tables_and_resources():
    xc.check_plan()
    assert xc.XPLAN_VALUES["jig"] == ("case", "node", "grid", "none")
    bad = {**xc.SOURCES, "jig_spring": {**xc.SOURCES["jig_spring"], "method": "prescribed"}}
    with pytest.raises(EslError):
        xc.check_plan(xc.XPLAN, bad)
    bad = {**xc.SOURCES, "full": {**xc.SOURCES["full"], "load": "case"}}
    with pytest.raises(EslError):
        xc.check_plan(xc.XPLAN, bad)
    bad = {**xc.SOURCES, "jig_disp": {k: v for k, v in xc.SOURCES["jig_disp"].items() if k != "limit"}}
    with pytest.raises(EslError):
        xc.check_plan(xc.XPLAN, bad)
    narrate.check_rules(narrate.RULES, MSG)
    for code in ("SRC_AGREE", "SRC_AGREE_SAME", "SRC_PARTIAL", "SRC_DIFF", "SRC_NA", "SRC_FALLBACK", "ADD_SRC_ROWS",
                 "SRC_MISSING_LOADS", "LIMIT_JIG_SPRING", "LIMIT_JIG_DISP", "LIMIT_JIG", "ADD_LIMIT_GRID", "TRUST_JIG_MAP",
                 "BEST_REF", "CUT_JIG_BUDGET", "REASON_XC_JIG_NO_SOURCE", "REASON_XC_JIG_FAILED", "REASON_XC_JIG_BUDGET",
                 "REASON_JIG_NOT_FOUND", "REASON_JIG_OTHER") + tuple(k for k in narrate.SLOTS if k.startswith("WARN_JIG")):
        got = {f for _, f, _, _ in __import__("string").Formatter().parse(MSG[code]) if f}
        assert got == set(narrate.SLOTS.get(code, ())), code
    for k, row in xc.SOURCES.items():
        assert row["limit"] in MSG
    from esl.val_src import LABEL
    for k in narrate.SRC_KEYS:
        assert MSG[f"SRC_{k}"] == LABEL[k]


def test_v19_settings_and_env():
    ex = st.load(os.path.join(ROOT, "config", "library.example.yaml"))
    assert {k: ex["xcompare"][k] for k in st.XCOMPARE_SRC_DEFAULTS} == st.XCOMPARE_SRC_DEFAULTS
    th = st.xcompare_thresholds(ex)
    assert not set(st.XCOMPARE_SRC_DEFAULTS) & set(th)
    cfg = {k: v for k, v in copy.deepcopy(ex).items() if not k.startswith("_")}
    for k in st.XCOMPARE_SRC_DEFAULTS:
        cfg["xcompare"].pop(k)
    st.validate(cfg)
    assert {k: cfg["xcompare"][k] for k in st.XCOMPARE_SRC_DEFAULTS} == st.XCOMPARE_SRC_DEFAULTS
    for k in ("normal_kink_deg", "aux321_dup_deg", "cell_mm", "tie_force", "tie_miss_frac_max", "jig_grid"):
        assert k not in ex["xcompare"] and k not in st.XCOMPARE_SRC_DEFAULTS
    env = cli.xcompare_env()
    assert set(env) == {"solver", "reaction_warn", "eval_region", "load_transfer", "mode", "frame", "memory_margin", "jig",
                        "jig_grid"}
    from esl.doe import DEFAULTS as DD
    assert env["jig_grid"] == DD["rank"]["jig_grid"] and env["jig_grid"]["tie_force"]["enabled"] is True
    assert set(env["jig"]) == set(cli.XC_ENV_JIG_KEYS)


def _imports(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            out |= {f"{n.module}.{a.name}" if n.module else a.name for a in n.names} | {n.module or ""}
    return out


def test_v20_imports_and_no_name_branch():
    jg = _imports(os.path.join(ROOT, "esl", "doe", "jig_grid.py"))
    bad = {"esl.doe.stages", "esl.doe.scenario", "esl.library.source_load", "esl.library.xcompare", "esl.pipeline",
           "esl.doe.DEFAULTS", "esl.doe.settings"}
    assert not (jg & bad), jg & bad
    assert not any(x.startswith("esl.doe.stage") for x in jg)              # 진입점 stages 와 기능별 stage_*
    assert not any(x.startswith(("esl_platform", "esl_worker")) for x in jg)
    assert not any(x.startswith("esl.doe.stage") for x in _imports(os.path.join(ROOT, "esl", "library", "xcompare.py")))
    src_keys = "|".join(re.escape(k) for k in xc.SOURCES)
    pat = re.compile(rf"(==|!=|\bin)\s*\(?\s*[\"'](?:{src_keys})[\"']|[\"'](?:{src_keys})[\"']\s*(==|!=)")
    for p in (os.path.join(ROOT, "esl", "library", "xcompare.py"), os.path.join(ROOT, "esl", "doe", "jig_grid.py")):
        for i, ln in enumerate(open(p, encoding="utf-8"), 1):
            if "solve" in ln:                                    # 계획 열 값 비교(SOURCES.solve ∈ sup321·jig) — 출처 이름 아님
                continue
            assert not pat.search(ln), f"{os.path.basename(p)}:{i}: {ln.strip()}"


def test_v22_jig_stage_failure_isolated(w1, tmp_path, monkeypatch):
    """V-0254-22: 지그 단계 가짜 예외 → xcompare_stage 정상 반환 · xcompare.json 정상 · 지그 문서 failed · effective = full."""
    out = str(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("가짜 예외")
    monkeypatch.setattr(xc, "run_source", boom)
    cfg = {"xcompare": {}, "convergence": {"cos_min": 0.95}}
    doc = cli.xcompare_stage(out, U.Writer(out), w1["es"], w1["tgt"], None, cfg, w1["env"], base_design="EA0",
                             echo=lambda *_: None)
    assert doc["status"] == "ok" and xc.load(out)[0]["status"] == "ok"
    jd = xc.load(out, "jig_spring")[0]
    assert jd["status"] == "failed" and jd["reason"]["code"] == "XC_JIG_FAILED"
    assert jd["reason"]["text"] == MSG["REASON_XC_JIG_FAILED"]                  # 예외 원문은 작업 로그에만
    idx = xc.load_sources(out)
    assert idx["effective"] == "full" and idx["sentence"]["code"] == "SRC_FALLBACK"


def test_v26_report_sources(w1, tmp_path):
    """V-0254-26: xc_sources 있음 = 요약 문장 글자 == 파일, "다른 하중 출처" <details> 닫힘, 참고 칸 꼬리표 자리."""
    from esl.library import analysis as an
    es = w1["es"]
    res, arr = an.run(es, None, {"n_representative": 2})
    full, jd = copy.deepcopy(w1["full"]), copy.deepcopy(w1["jd"])
    idx = xc.finish_sources({"full": full, "jig_spring": jd}, ["jig_spring", "full"], "jig_spring", MSG, TH)
    x = {"index": idx, "docs": {"full": {"doc": full, "arrays": None}, "jig_spring": {"doc": jd, "arrays": w1["ja"]}}}
    out = os.path.join(str(tmp_path), "r.html")
    ra.write(res, out, arr, None, {"analysis_id": "T"}, xc={"doc": full, "arrays": None}, xc_sources=x)
    html = open(out, encoding="utf-8").read()
    for s in jd["summary"]["sentences"]:
        assert __import__("html").escape(s["text"], quote=True).replace("&#x27;", "&#x27;") in html or s["text"] in html
    assert "<details class='src-other'><summary>다른 하중 출처 — 전 노드 ESL</summary>" in html
    assert "<details class='src-other' open" not in html
    out2 = os.path.join(str(tmp_path), "r2.html")
    ra.write(res, out2, arr, None, {"analysis_id": "T"}, xc={"doc": full, "arrays": None})
    h2 = open(out2, encoding="utf-8").read()
    assert "src-other" not in h2 and "xref" not in h2


def test_v5_cross_equals_study_grid(tmp_path, monkeypatch):
    """V-0254-5 ★(합성 Case): cross 칸 = 같은 입력의 강성 스터디 ④(격자 지그 · 강제 부여) run/designs/d001/jig_grid.json 행
    C_mix·E·umax_ev 와 상대 1e-9(같은 jig_grid.run_group). "같은 입력" = 같은 배치 — 스터디 ④ 계획 배치(prep/jig_grid.json placement)를
    비교 배치로 준다(라이브러리 기본 auto 배치는 frame 판정이라 이 합성 판에서 ≤ 3e-8, 다른 모델에서는 C 가 5e-3 까지 다름 — 계약 §17 메모)."""
    import synth_jig_grid as G
    root = str(tmp_path)
    doe, out, A = G.cmp_world(root, rank=G.rank_snap(grid=True, force=True))
    G.run_cmp(doe, out)
    rows = {e["entry_id"]: e for e in
            U.read_json(os.path.join(out, "run", "designs", "d001", "jig_grid.json"))["methods"]["jig_spring"]["entries"]}
    pl = U.read_json(os.path.join(out, "prep", "jig_grid.json"))["placement"]
    es = []
    for k in range(2):
        e = xj.entry(f"E{k}", A, k, None, case=False, scene=k + 1)
        e.meta["source"] = {"case_dir": os.path.join(root, "cases", f"c{k}")}
        es.append(e)
    t = xj.entry("ES1", G.plate(**dict(G.SHAPES_DEFAULT)["d001"]), 0, None, case=False, version="v002")
    monkeypatch.setattr(xc._Ctx, "placement", lambda self, *a: dict(pl))
    env = xj.env()
    o = {"thresholds": None, "base_design": "E0"}
    full, _ = xc.run(es, t, o, env)
    jd, _ = xc.run_source("jig_spring", full, es, t, o, env)
    ds = _did(jd, "ES1")
    n = 0
    for c in jd["cells"]:
        if c["design"] != ds:
            continue
        r = rows[c["load"]]
        assert c["relation"] == "cross" and c["jig"]["via"] == "grid"
        for a, b in ((c["jig"]["C_mix"], r["C_mix"]), (c["jig"]["E"], r["E"]), (c["umax"], r["umax_ev"])):
            assert abs(a - b) <= 1e-9 * abs(b), (c["load"], a, b)
        n += 1
    assert n == 2


def test_v13_all_true_jig_doc_cap():
    """V-0254-13: 조건 전부 참인 지그 문서(S-SRC · S-SRCMISS 포함) → 8문장 + 한계, 순서 = 규칙 표 순서(S-SCOPE · S-MEM · S-SRC ·
    S-SRCMISS · …), 한계 = LIMIT_JIG_SPRING(+ 격자 칸 있으면 ADD_LIMIT_GRID)."""
    from test_narrate import all_true_doc
    doc = all_true_doc()
    doc["source"] = "jig_spring"
    doc["source_compare"] = {"a": "jig_spring", "b": "full", "verdict": "diff", "best_a": "D2", "best_b": "D1", "rows_n": 1,
                             "rows_flip": [{"load": "L1", "best_a": "D2", "best_b": "D1"}]}
    doc["loads"][-1]["jig"] = {"status": "missing", "code": "JIG_NOT_FOUND", "reason": "x"}
    doc["cells"][0]["jig"] = {"via": "grid"}
    cfg = {**TH, "length_unit": "mm", "limit_code": "LIMIT_JIG_SPRING", "full_source": "full"}
    r = narrate.build(doc, MSG, cfg)
    got = [s["id"] for s in r["sentences"]]
    assert len(got) == 8 and got[:4] == ["S-SCOPE", "S-MEM", "S-SRC", "S-SRCMISS"]
    order = [x["id"] for x in narrate.RULES]
    assert got == sorted(got, key=order.index)
    s_src = r["sentences"][2]
    assert s_src["code"] == "SRC_DIFF" and s_src["level"] == "warn" and "하중 1개" in s_src["text"]
    assert r["limit"]["code"] == "LIMIT_JIG_SPRING" and r["limit"]["text"].endswith(MSG["ADD_LIMIT_GRID"].strip())
