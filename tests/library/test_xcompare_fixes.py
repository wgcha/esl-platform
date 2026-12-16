"""v0.25.3 Verifier 지적 수정 시험 V-0253-42~47 (계약 esl_library_analysis_v2.md §15.3, decisions D-0.25.3-25~).

V-42 같은 설계안에 "가장 유리"·"불리" 가 함께 나오지 않음(열 엇갈림 = 엇갈림 한 문장 — narr_probe.py 고정 + 무작위 문서),
V-43 변위 단위 = 모델 단위계에서 길이만(표 = 자원 length_units — 실제 파이프라인 꼴 "Mg mm s"), V-44 조사·띄어쓰기·이중 괄호,
V-45 메모리로 비운 열 문장·변형 비교 제외 사유(mem_probe.py 고정 — 코어 XC_MEMORY 경로), V-46 완전히 같은 하중 라벨 순번
(label_probe.py 6번), V-47 경고·빈 칸 글자에 원시 코드 없음(코드 = code·detail 키).
"""
import json
import os
import re

import numpy as np
import pytest

import xc_synth as xs
from esl.doe import evaluate as ev
from esl.library import narrate as nr
from esl.library import report_analysis as ra
from esl.library import xcompare as xc
from esl.library.entry import LibraryEntry

from test_narrate import MSG, TH, all_true_doc, mk, pl

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "fixtures", "xcompare", "xcompare.json")
PROBE = {("L1", "D1"): (100, 10), ("L1", "D2"): (81, 11), ("L2", "D1"): (50, 5), ("L2", "D2"): (45, 4)}
RAW_CODE = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b")


def _sent(doc, th=TH):
    r = nr.build(doc, MSG, th)
    return r["sentences"], r["limit"]


# ---------------------------------------------------------------- V-0253-42 모순 판정 없음
def _verdict_designs(doc):
    v = nr._View(doc, MSG, TH)
    out = {}
    for fn, tag in ((nr.w_best, "best"), (nr.w_worse, "worse"), (nr.w_split, "split")):
        r = fn(v)
        if r is not None and r["code"] != "C_U_SPLIT":
            out[tag] = r["slots"]["design"]
    return v, out


def test_v42_probe_split_instead_of_best_and_worse():
    """narr_probe.py: D2 = 컴플라이언스 19 % 작음 · 최대 변위 10 % 큼 → "엇갈림" 한 문장(S-BEST·S-WORSE 없음)."""
    ss, _ = _sent(mk(PROBE))
    cs = [s["code"] for s in ss]
    assert "BEST" not in cs and "WORSE" not in cs
    sp = [s for s in ss if s["code"] == "C_U_SPLIT_WORST"]
    assert len(sp) == 1 and sp[0]["id"] == "S-SPLIT" and sp[0]["level"] == "warn"
    t = sp[0]["text"]
    assert t.startswith("모델 D2는 기준과 비교해 강성과 변형이 엇갈립니다") and "19 % 작고" in t and t.endswith("10 % 큽니다.")
    assert sum("모델 D2" in s["text"] for s in ss) == 1               # 그 설계안의 판정 문장은 하나
    assert sp[0]["refs"]["cells"][:2] == [["L1", "D2"], ["L1", "D1"]]


def test_v42_random_docs_never_contradict():
    rng = np.random.default_rng(253)
    n_split = 0
    for _ in range(400):
        ds = tuple(f"D{i + 1}" for i in range(int(rng.integers(2, 5))))
        ls = [f"L{k + 1}" for k in range(int(rng.integers(1, 4)))]
        cv = {(k, d): (float(100 * rng.uniform(0.7, 1.3)), float(10 * rng.uniform(0.7, 1.3))) for k in ls for d in ds}
        doc = mk(cv, designs=ds)
        v, vd = _verdict_designs(doc)
        if "best" in vd:
            assert vd["best"] not in (vd.get("worse"), vd.get("split")), (cv, vd)
        for c in doc["cols"]:
            if c["design"] != v.base and nr._col_split(v, c):
                n_split += 1
                assert v.dlab[c["design"]] not in (vd.get("best"), vd.get("worse")), (cv, vd)
        ss, _ = _sent(doc)
        labs = sorted(v.dlab.values(), key=len, reverse=True)
        who = lambda t: next(x for x in labs if t.startswith(x))          # noqa: E731 — 문장 첫 낱말 = 설계안 라벨
        good = {who(s["text"]) for s in ss if s["code"] == "BEST"}
        bad = {who(s["text"]) for s in ss if s["code"] in ("WORSE", "C_U_SPLIT_WORST")}
        assert not good & bad, (cv, good, bad)
    assert n_split > 20                                                  # 엇갈린 열이 실제로 시험됨


# ---------------------------------------------------------------- V-0253-43 길이 단위
@pytest.mark.parametrize("label,want", [
    ("Mg mm s", "mm"), ("kg m s", "m"), ("g cm s", "cm"), ("ton mm ms", "mm"), ("lbf in s", "in"),
    ("1 0.001 1", "mm"), ("1.0 1.0E-03 1.0", "mm"), ("1000 1 1", "m"),
    ("mm-ton-s", "mm"), ("mm", "mm"), ("Mg s", None), ("Mg xx s", None), ("", None), (None, None)])
def test_v43_length_unit_from_unit_system(label, want):
    assert nr.length_unit(label, xc._length_units()) == want


def test_v43_sentence_legend_report_use_length_unit():
    """합성 항목도 실제 파이프라인 꼴(model.units_label = rad /BEGIN "Mg mm s") — 문장·보고서 표 = 길이 단위만."""
    es = [xs.entry("a1", "v001", 1, ("A", "B", 0.0), 1.0), xs.entry("a2", "v001", 2, ("B", "A", 0.3), 1.2)]
    doc, _ = xc.run(es, None, {"thresholds": None}, {k: v for k, v in xs.env().items() if k != "units_label"})
    assert doc["inputs"]["units_label"] == "Mg mm s" and doc["inputs"]["length_unit"] == "mm"
    wl = next(s["text"] for s in doc["summary"]["sentences"] if s["id"] == "S-WLOAD")
    assert re.search(r"최대 변위\(\d[\d.]* mm\)는", wl) and "Mg" not in wl, wl
    tab = ra._xc_matrix(doc, "umax")
    assert " mm</div>" in tab and "Mg mm s" not in tab
    doc["inputs"]["units_label"] = "Mg xx s"                             # 모르는 단위계 → 단위 없이 숫자만(단위계 문자열 금지)
    doc["inputs"]["length_unit"] = nr.length_unit("Mg xx s", xc._length_units())
    r = nr.build(doc, MSG, {**doc["thresholds"], "length_unit": doc["inputs"]["length_unit"]})
    wl = next(s["text"] for s in r["sentences"] if s["id"] == "S-WLOAD")
    assert "xx" not in wl and re.search(r"최대 변위\(\d[\d.]*\)는", wl), wl


# ---------------------------------------------------------------- V-0253-44 조사·띄어쓰기·이중 괄호
@pytest.mark.parametrize("word,pair,want", [
    ("v002", "이/가", "가"), ("v001", "이/가", "이"), ("v002", "은/는", "는"), ("v001", "은/는", "은"),
    ("꼭지점 S2 · 146 (v001)", "이/가", "이"), ("면 S5 · 3", "와/과", "과"), ("v002", "와/과", "와"),
    ("모델 D1", "이/가", "이"), ("모델 D2", "이/가", "가"), ("S10", "이/가", "이"), ("Lm", "을/를", "을"),
    ("FREE #3 Corner146 S3 (v001) [2]", "은/는", "는"), ("12 %", "이/가", "가"),
    ("왼쪽 아래", "으로/로", "로"), ("왼쪽", "으로/로", "으로"), ("가운데", "으로/로", "로"), ("서울", "으로/로", "로"),
    ("v007", "으로/로", "로"), ("v003", "으로/로", "으로"), ("v001, v002", "이/가", "가")])
def test_v44_josa(word, pair, want):
    assert nr.josa(word, pair) == want


PARTICLE_SPACE = re.compile(r"[0-9A-Za-z가-힣)’\]] (?:이|가|은|는|을|를|와|과|으로|로|에서|에|의|보다|입니다|이고|도)(?=[\s.,)—]|$)")


def _docs():
    out = [all_true_doc(), mk(PROBE), json.load(open(FX, encoding="utf-8"))]
    # 위치 낱말 덧붙임이 다 나오게: 하중 쌍(집중·중심 이동·모드), 설계안 쌍(umax 이동), 낙하 그대로 엇갈림
    d = mk({("L1", "D1"): (100, 10), ("L2", "D1"): (90, 8), ("L1", "D2"): (100, 10), ("L2", "D2"): (90, 8)},
           pairs_load=[pl("L1", "L2", 0.5, 0.4, conc_a=0.1, conc_b=0.5)],
           pairs_design=[{"load": "L1", "a": "D1", "b": "D2", "mac": 0.5, "mode_delta": {}, "umax_shift": 0.3,
                          "verdict": {"mode": "diff"}}],
           own=[{"scene_key": "x", "label": "꼭지점 S1 · 146", "cells": [], "a": "D1", "b": "D2", "rel_u": -0.2, "rel_C": 0},
                {"scene_key": "y", "label": "면 S5 · 3", "cells": [], "a": "D1", "b": "D2", "rel_u": 0.12, "rel_C": 0}],
           modes={("L2", "D1"): {"bend": 0.2, "twist": 0.7, "dent": 0.1, "name": "twist"}})
    d["loads"][0]["label"] = "꼭지점 S1 · 146 (v001)"                   # 괄호 있는 라벨 → PAREN_ALT
    d["designs"][0]["versions"] = ["v001", "v002"]
    out.append(d)
    return out


def test_v44_no_detached_particles_or_double_parens():
    seen = set()
    for doc in _docs():
        ss, lim = _sent(doc)
        for s in ss + [lim]:
            t = s["text"]
            seen.add(s["code"])
            assert not PARTICLE_SPACE.search(t), t
            assert "((" not in t and "))" not in t and ") (" not in t, t
            assert "{" not in t and "}" not in t, t
    assert {"OWN_MIXED", "DESIGN_MODE_CHANGED", "PAIR_diff_diff", "BEST", "WORST_LOAD", "C_U_SPLIT", "RANK_FLIP",
            "TRUST_VERDICT", "SKIP_MEMORY"} <= seen
    # 자원 틀: 자리 표시자 뒤 띄어 쓴 조사 없음(조사 = {이름:이/가} 꼴), 꼴은 JOSA·paren 만
    for code in nr.SLOTS:
        t = MSG[code]
        assert not re.search(r"\} (?:이|가|은|는|을|를|와|과|으로|로|에서|에|의|보다|입니다|이고)(?=[\s.,)]|$)", t), code
        assert nr.template_specs(t) <= set(nr.SPECS), code


def test_v44_verifier_examples_fixed():
    doc = json.load(open(FX, encoding="utf-8"))
    txt = " ".join(s["text"] for s in doc["summary"]["sentences"])
    for bad in ("왼쪽 아래 에서", "가운데 에", " 으로", "v002 이", "v002 은", ") 와", ") 가", " 입니다", "mm 가", "))"):
        assert bad not in txt, bad
    assert "v002가 가장 유리합니다" in txt and "최대 변위(39.7 mm)는 왼쪽 아래에서" in txt
    assert "하중 ‘꼭지점 S2 · 146 (v001)’ 기준으로" in txt                # 괄호 있는 라벨 = 바깥 따옴표(이중 괄호 없음)
    d = _docs()[-1]
    ss, _ = _sent(d)
    by = {s["code"]: s["text"] for s in ss}
    assert "최대 변위 위치가 오른쪽 아래로 옮겨 갑니다" in by["DESIGN_MODE_CHANGED"]
    assert "하중 중심이 오른쪽으로 옮겨 갑니다" in by["PAIR_diff_diff"]
    assert "모델 D2의 최대 변위가 모델 D1보다 꼭지점 S1 · 146에서는 20 % 작고 면 S5 · 3에서는 12 % 큽니다" in by["OWN_MIXED"]


# ---------------------------------------------------------------- V-0253-45 메모리
def _mem_run(monkeypatch, which):
    from esl.mech import shell
    monkeypatch.setattr(shell, "available_memory_bytes", lambda: 8 * 1024 ** 3)
    a1 = xs.entry("a1", "v001", 1, ("A", "B", 0.0), 1.0)
    a2 = xs.entry("a2", "v001", 2, ("B", "A", 0.3), 1.2)
    b1 = xs.entry("b1", "v002", 1, ("A", "B", 0.1), 0.9, nx=60, ny=40)
    ps = ev.parallel_limit(a1.raw["node_id"].size, 1, 1.0, "auto")
    pb = ev.parallel_limit(b1.raw["node_id"].size, 1, 1.0, "auto")
    mm = (ps["estimate_bytes"] + pb["estimate_bytes"]) / 2 / ps["available_bytes"] if which == "partial" else 1e-15
    return xc.run([a1, a2, b1], None, {"thresholds": None}, xs.env(memory_margin=mm))[0]


def test_v45_memory_partial(monkeypatch):
    doc = _mem_run(monkeypatch, "partial")
    d2 = [c for c in doc["cells"] if c["design"] == "D2"]
    assert d2 and all(c["skipped"]["code"] == "XC_MEMORY" and c["skipped"]["text"] == MSG["REASON_XC_MEMORY"]
                      and "estimate" in c["skipped"]["detail"] for c in d2)
    assert all(c["C"] is not None for c in doc["cells"] if c["design"] == "D1")
    assert [w["code"] for w in doc["warnings"]] == ["XC_MEMORY"] and doc["warnings"][0]["text"].startswith("v002: 메모리가")
    ss = doc["summary"]["sentences"]
    assert ss[1]["id"] == "S-MEM" and ss[1]["level"] == "warn"
    assert ss[1]["text"] == nr.fill(MSG, "SKIP_MEMORY", n=1, names="v002")
    pair = next(s for s in ss if s["id"] == "S-PAIR")
    assert "MAC" in pair["text"]                                        # 기준 설계안은 풀었음 → 변형 비교 그대로


def test_v45_memory_all(monkeypatch):
    doc = _mem_run(monkeypatch, "all")
    assert all((c["skipped"] or {}).get("code") == "XC_MEMORY" for c in doc["cells"])
    ss = doc["summary"]["sentences"]
    assert ss[1]["text"] == nr.fill(MSG, "SKIP_MEMORY", n=2, names="v001, v002")
    pair = next(s for s in ss if s["id"] == "S-PAIR")
    assert MSG["PAIR_WHY_XC_MEMORY"] in pair["text"] and "크기가 다른" not in pair["text"]
    assert not any(s["id"] in ("S-BEST", "S-WORSE", "S-WLOAD") for s in ss)


def test_v45_pair_why_by_skip_code():
    for code, why in (("XC_SIZE_MISMATCH", "PAIR_WHY_XC_SIZE_MISMATCH"), ("XC_MEMORY", "PAIR_WHY_XC_MEMORY"),
                      ("XC_SOLVE_FAILED", "PAIR_WHY_OTHER")):
        doc = mk({("L1", "D1"): (100, 10), ("L2", "D1"): code}, designs=("D1",),
                 pairs_load=[pl("L1", "L2", 0.4, None, "diff", None)])
        t = next(s["text"] for s in _sent(doc)[0] if s["code"] == "PAIR_diff_none")
        assert ("— " + MSG[why]) in t, (code, t)


# ---------------------------------------------------------------- V-0253-46 완전히 같은 하중 라벨
def _le(eid, v, s, rnd=None, mesh=None):
    return LibraryEntry(meta={"entry_id": eid, "mesh_sha256": mesh or f"m-55X-{v}", "model": {"version": v, "product": "55X"},
                              "scene": {"scenario": "FREE", "seq": s, "drop_type": "Corner", "drop_class": "Corner",
                                        "orient": "146", "scene": s, "round": rnd, "suffix": None}}, summary={}, raw=None)


def test_v46_full_duplicate_labels_get_ordinal():
    ds = [{"mesh_sha256": "m-55X-v001", "label": "v001", "product": "55X"}]
    labs = xc.load_labels([_le("E1", "v001", 3), _le("E2", "v001", 3)], ds, MSG)       # label_probe.py 6번
    assert len(set(labs)) == 2
    base = MSG["LABEL_SRC"].format(label="FREE #3 Corner146 S3", src="v001")
    assert labs == [MSG["LABEL_SEQ"].format(label=base, n=1), MSG["LABEL_SEQ"].format(label=base, n=2)]
    labs = xc.load_labels([_le("E1", "v001", 3), _le("E2", "v001", 3), _le("E3", "v001", 4)], ds, MSG)
    assert labs[2] == "꼭지점 S4 · 146" and labs[0] != labs[1]                         # 순번은 겹치는 라벨에만
    # 앞 단계에서 이미 갈린 라벨은 그대로(라운드가 다르면 scene_label 로 구분)
    labs = xc.load_labels([_le("E1", "v001", 3, rnd="1st"), _le("E2", "v001", 3, rnd="2nd")], ds, MSG)
    assert not any("[" in x for x in labs) and len(set(labs)) == 2


# ---------------------------------------------------------------- V-0253-47 경고·빈 칸 글자 = 사용자 문구
def test_v47_warning_texts_have_no_raw_codes():
    warns = [{"code": "REACTION_RESIDUAL", "design": "D1", "load": "L1", "_v": 0.0123},
             {"code": "MAPPING_CONSERVATION", "load": "L1", "_v": 0.00123},
             {"code": "XC_DISP_FAILED", "design": "D2", "detail": "TRANSFER_FAILED: boom"},
             {"code": "XC_MEMORY", "design": "D2", "_v": 1.654},
             {"code": "SOMETHING_NEW", "design": "D1", "load": "L1"}]
    cells = {("L1", "D1"): {"label": "꼭지점 S1 · 146 × v001"}}
    xc._warning_texts(warns, cells, [{"id": "L1", "label": "꼭지점 S1 · 146"}],
                      [{"id": "D1", "label": "v001"}, {"id": "D2", "label": "v002"}], MSG)
    for w in warns:
        assert "_v" not in w and w["text"] and not RAW_CODE.search(w["text"]), w
    assert warns[0]["text"] == nr.fill(MSG, "WARN_REACTION_RESIDUAL", cell="꼭지점 S1 · 146 × v001", v="0.0123")
    assert warns[1]["text"] == nr.fill(MSG, "WARN_MAPPING_CONSERVATION", load="꼭지점 S1 · 146", v="0.00123")
    assert warns[2]["detail"] == "TRANSFER_FAILED: boom" and warns[2]["text"].startswith("v002: ")
    assert warns[3]["text"] == nr.fill(MSG, "WARN_XC_MEMORY", design="v002", gb="1.65")
    assert warns[4]["text"] == nr.fill(MSG, "WARN_OTHER", cell="꼭지점 S1 · 146 × v001") and warns[4]["detail"] == "SOMETHING_NEW"
    sk = xc._skip("XC_FAILED", MSG, "TRANSFER_FAILED: boom")
    assert sk == {"code": "XC_FAILED", "text": MSG["REASON_XC_FAILED"], "detail": "TRANSFER_FAILED: boom"}
    assert xc._skip("XC_SIZE_MISMATCH", MSG) == {"code": "XC_SIZE_MISMATCH", "text": MSG["REASON_XC_SIZE_MISMATCH"]}


def test_v47_run_reaction_warning_text():
    """실제 풀이 경고(반력 잔차 — 임계를 음수로 해 반드시 남김) → warnings[].text 에 코드 없음, code 키에만."""
    es = [xs.entry("a1", "v001", 1, ("A", "B", 0.0), 1.0)]
    doc, _ = xc.run(es, None, {"thresholds": None}, xs.env(reaction_warn=-1.0))
    rw = [w for w in doc["warnings"] if w["code"] == "REACTION_RESIDUAL"]
    assert rw and all(not RAW_CODE.search(w["text"]) and w["text"].startswith(doc["cells"][0]["label"]) for w in rw)
    for c in doc["cells"]:
        if c.get("skipped"):
            assert not RAW_CODE.search(c["skipped"]["text"])
