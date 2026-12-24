"""v0.25.3 자연어 요약 규칙·자원·설정·import 시험 V-0253-15~20 (계약 esl_library_analysis_v2.md §10.2)."""
import copy
import os
import re
import string
import subprocess
import sys

import pytest
import yaml

from esl.errors import EslError
from esl.io import messages as mio
from esl.library import narrate as nr
from esl.library import settings as st
from esl.library import xcompare as xc

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MSG = mio.messages(nr.MESSAGES_PATH)
TH = {**xc.thresholds_of(None), "length_unit": "mm", "max_sentences": 20}


def mk(cvals, designs=("D1", "D2"), base="D1", verdicts=None, clusters=None, own=None, pairs_load=None,
       pairs_design=None, cut=None, modes=None, at=None, transfer=None, warnings=None):
    """셀 값 {(load, design): (C, umax) | None(비움)} → xcompare 문서(행·열 = xcompare 함수 그대로)."""
    loads = sorted({k for k, _ in cvals}, key=lambda x: list(dict.fromkeys(k for k, _ in cvals)).index(x))
    cells = {}
    for (k, d), v in cvals.items():
        c = {"load": k, "design": d, "relation": "self" if d == "D1" else "cross", "kind": "own" if d == "D1" else
             "same_load", "C": None, "umax": None, "umax_at": None, "mode": None, "rel_C": None, "rel_u": None,
             "transfer": (transfer or {}).get((k, d)), "reaction_rel": 0.0, "skipped": None}
        if v is None or isinstance(v, str):                 # 비움(None = 크기 다름, 문자열 = 그 사유 코드)
            c["skipped"] = {"code": v or "XC_SIZE_MISMATCH", "text": "x"}
        else:
            c.update(C=float(v[0]), umax=float(v[1]),
                     umax_at=(at or {}).get((k, d), {"xi": 0.8, "eta": 0.2, "zone": "ZONE_RB"}),
                     mode=(modes or {}).get((k, d), {"bend": 0.7, "twist": 0.2, "dent": 0.1, "name": "bend"}))
        cells[(k, d)] = c
    order = list(designs)
    xc._rel_to_base(cells, loads, order, base)
    doc = {"designs": [{"id": d, "label": f"모델 {d}"} for d in order], "base_design": base,
           "loads": [{"id": k, "label": f"하중 {k}", "scene_key": k, "design": "D1",
                      "verdict": (verdicts or {}).get(k, "PASS"), "cluster": (clusters or {}).get(k),
                      "sum_abs_f": 1.0, "drop_class": "Corner"} for k in loads],
           "cells": [cells[(k, d)] for k in loads for d in order], "rows": xc._rows(cells, loads, order),
           "cols": xc._cols(cells, loads, order, base), "own": own or [], "pairs_load": pairs_load or [],
           "pairs_design": pairs_design or [], "cut": cut or {"loads": [], "designs": []}, "warnings": warnings or []}
    return doc


def codes(doc, th=None):
    r = nr.build(doc, MSG, th or TH)
    return [s["code"] for s in r["sentences"]], r


def ids(doc, th=None):
    r = nr.build(doc, MSG, th or TH)
    return [s["id"] for s in r["sentences"]]


def pl(a, b, cos, mac, pat="diff", mode="diff", **kw):
    return {"a": a, "b": b, "cos": cos, "force_ratio": 1.0, "center_a": [0.2, 0.5], "center_b": [0.8, 0.5],
            "shift": [0.6, 0.0], "conc_a": 0.2, "conc_b": 0.2, "mac": mac, "cluster_same": False, "same_scene": False,
            "verdict": {"pattern": pat, "mode": mode}, **kw}


def all_true_doc():
    # D2 = 가장 유리(열 엇갈림 아님) + L2 칸 엇갈림, D3 = 불리, D4 = 메모리로 비운 열 → S-SAME 만 거짓(BEST 와 배타)
    cv = {("L1", "D1"): (100, 10), ("L1", "D2"): (80, 9.5), ("L1", "D3"): (130, 14), ("L1", "D4"): "XC_MEMORY",
          ("L2", "D1"): (50, 5), ("L2", "D2"): (60, 4), ("L2", "D3"): (70, 7), ("L2", "D4"): "XC_MEMORY",
          ("L3", "D1"): (90, 9), ("L3", "D2"): (85, 8), ("L3", "D3"): (120, 12), ("L3", "D4"): "XC_MEMORY"}
    own = [{"scene_key": "x", "label": "Corner3 S1", "cells": [{"design": "D1", "load": "L1", "umax": 10, "C": 100},
                                                               {"design": "D2", "load": "L3", "umax": 8, "C": 85}],
            "a": "D1", "b": "D2", "rel_u": -0.2, "rel_C": -0.15}]
    pls = [pl("L1", "L2", 0.4, 0.3), pl("L1", "L3", 0.97, 0.95, "same", "same"), pl("L2", "L3", 0.5, 0.4)]
    pds = [{"load": "L1", "a": "D1", "b": "D2", "mac": 0.5, "mode_delta": {}, "umax_shift": 0.2,
            "verdict": {"mode": "diff"}}]
    return mk(cv, designs=("D1", "D2", "D3", "D4"), verdicts={"L2": "CONDITIONAL"}, clusters={"L1": 0, "L2": 0, "L3": 1},
              own=own, pairs_load=pls, pairs_design=pds, cut={"loads": ["L9"], "designs": []})


# ---------------------------------------------------------------- V-15 규칙마다 참·거짓
def test_v15_scope():
    c, _ = codes(mk({("L1", "D1"): (1, 1), ("L1", "D2"): (1, 1)}))
    assert c[0] == "SCOPE"
    c, _ = codes(mk({("L1", "D1"): (1, 1)}, designs=("D1",)))
    assert c[0] == "SCOPE_1D"


@pytest.mark.parametrize("c2,want", [(95.0, True), (95.24, False), (80.0, True), (100.0, False)])
def test_v15_best_boundary(c2, want):
    # rel_C_worst = c2/100 − 1: −5 % 정확히 = 참(≤ −sig), 그보다 작은 차이 = 거짓
    doc = mk({("L1", "D1"): (100, 10), ("L1", "D2"): (c2, 9)})
    assert ("BEST" in codes(doc)[0]) is want


def test_v15_same_and_worse():
    doc = mk({("L1", "D1"): (100, 10), ("L1", "D2"): (104, 10.3)})
    c, _ = codes(doc)
    assert "DESIGN_SAME" in c and "WORSE" not in c and "BEST" not in c
    doc = mk({("L1", "D1"): (100, 10), ("L1", "D2"): (105, 10)})        # 정확히 +5 % = 비슷 아님 · 불리
    c, _ = codes(doc)
    assert "DESIGN_SAME" not in c and "WORSE" in c


def test_v15_own():
    base = {("L1", "D1"): (100, 10), ("L1", "D2"): (100, 10)}
    for rel, code in ((-0.2, "OWN_BETTER"), (0.2, "OWN_WORSE"), (0.01, "OWN_SAME")):
        own = [{"scene_key": "x", "label": "Corner3 S1", "cells": [], "a": "D1", "b": "D2", "rel_u": rel, "rel_C": 0}]
        c, r = codes(mk(base, own=own))
        assert code in c
        lv = next(s["level"] for s in r["sentences"] if s["code"] == code)
        assert lv == {"OWN_BETTER": "good", "OWN_WORSE": "warn", "OWN_SAME": "info"}[code]
    assert not any(x.startswith("OWN") for x in codes(mk(base))[0])


def test_v15_flip():
    cv = {("L1", "D1"): (100, 10), ("L1", "D2"): (80, 8), ("L2", "D1"): (50, 5), ("L2", "D2"): (60, 6)}
    assert "RANK_FLIP" in codes(mk(cv))[0]
    cv[("L2", "D2")] = (52, 5.2)                       # L2 의 1·2위 차이 4 % < sig → 거짓
    assert "RANK_FLIP" not in codes(mk(cv))[0]


def test_v15_split():
    # 열(최악 하중 기준) 엇갈림 → C_U_SPLIT_WORST 한 문장(BEST·WORSE 없음, V-0253-42)
    c = codes(mk({("L1", "D1"): (100, 10), ("L1", "D2"): (80, 11)}))[0]
    assert "C_U_SPLIT_WORST" in c and "BEST" not in c and "WORSE" not in c
    assert not any(x.startswith("C_U_SPLIT") for x in codes(mk({("L1", "D1"): (100, 10), ("L1", "D2"): (80, 10.4)}))[0])
    # 열은 엇갈리지 않고 칸(L2)만 엇갈림 → C_U_SPLIT(칸) + BEST
    c = codes(mk({("L1", "D1"): (100, 10), ("L1", "D2"): (80, 9), ("L2", "D1"): (50, 5), ("L2", "D2"): (60, 4)}))[0]
    assert "C_U_SPLIT" in c and "C_U_SPLIT_WORST" not in c and "BEST" in c


def test_v15_worst_load_and_tie():
    c, r = codes(mk({("L1", "D1"): (100, 10), ("L2", "D1"): (50, 5)}, designs=("D1",)))
    assert "WORST_LOAD" in c and "10.0 mm" in next(s["text"] for s in r["sentences"] if s["code"] == "WORST_LOAD")
    c, _ = codes(mk({("L1", "D1"): (100, 10), ("L2", "D1"): (50, 9.6)}, designs=("D1",)))
    assert "WORST_LOAD_TIE" in c
    c, _ = codes(mk({("L1", "D1"): None}, designs=("D1",)))
    assert not any(x.startswith("WORST_LOAD") for x in c)


@pytest.mark.parametrize("cos,mac,pat,mode,code", [
    (0.4, 0.3, "diff", "diff", "PAIR_diff_diff"), (0.97, 0.95, "same", "same", "PAIR_same_same"),
    (0.85, None, "similar", None, "PAIR_similar_none")])
def test_v15_pair(cos, mac, pat, mode, code):
    doc = mk({("L1", "D1"): (100, 10), ("L2", "D1"): (50, 5)}, designs=("D1",),
             pairs_load=[pl("L1", "L2", cos, mac, pat, mode)])
    c, r = codes(doc)
    assert code in c
    s = next(x for x in r["sentences"] if x["code"] == code)
    assert s["refs"]["pairs"] == [{"kind": "load", "a": "L1", "b": "L2"}]
    assert "PAIR" not in "".join(codes(mk({("L1", "D1"): (100, 10)}, designs=("D1",)))[0])


def test_v15_verdict_boundaries():
    th = xc.thresholds_of(None)
    assert xc._verdict3(th["cos_min"], th["cos_min"], th["cos_diff"]) == "same"
    assert xc._verdict3(th["cos_diff"], th["cos_min"], th["cos_diff"]) == "similar"
    assert xc._verdict3(th["mac_same"], th["mac_same"], th["mac_diff"]) == "same"
    assert xc._verdict3(th["mac_diff"] - 1e-12, th["mac_same"], th["mac_diff"]) == "diff"


@pytest.mark.parametrize("mac,want", [(0.5, True), (0.9, False)])
def test_v15_dmode(mac, want):
    doc = mk({("L1", "D1"): (100, 10), ("L1", "D2"): (100, 10)},
             pairs_design=[{"load": "L1", "a": "D1", "b": "D2", "mac": mac, "mode_delta": {}, "umax_shift": 0.0,
                            "verdict": {"mode": "diff"}}])
    assert ("DESIGN_MODE_CHANGED" in codes(doc)[0]) is want


def test_v15_group_trust_cut():
    cv = {(k, "D1"): (10.0 * (i + 1), 1.0 + i) for i, k in enumerate(("L1", "L2", "L3"))}
    assert "GROUPS" in codes(mk(cv, designs=("D1",), clusters={"L1": 0, "L2": 0, "L3": 1}))[0]
    assert "GROUPS" not in codes(mk(dict(list(cv.items())[:2]), designs=("D1",), clusters={"L1": 0, "L2": 1}))[0]
    assert "TRUST_VERDICT" in codes(mk(cv, designs=("D1",), verdicts={"L2": "CONDITIONAL"}))[0]
    tr = {("L1", "D1"): {"far_frac": 0.2, "warnings": []}}
    assert "TRUST_TRANSFER" in codes(mk(cv, designs=("D1",), transfer=tr))[0]
    assert not any(x.startswith("TRUST") for x in codes(mk(cv, designs=("D1",)))[0])
    assert "CUT_LOADS" in codes(mk(cv, designs=("D1",), cut={"loads": ["Lx"], "designs": []}))[0]
    assert "CUT_DESIGNS" in codes(mk(cv, designs=("D1",), cut={"loads": [], "designs": ["m"]}))[0]
    cv2 = {("L1", "D1"): (1, 1), ("L1", "D2"): None}
    assert "SKIP_SIZE" in codes(mk(cv2))[0]
    assert not any(x.startswith(("CUT", "SKIP")) for x in codes(mk(cv, designs=("D1",)))[0])


def test_v15_limit_always():
    _, r = codes(mk({("L1", "D1"): (1, 1)}, designs=("D1",)))
    assert r["limit"]["code"] == "LIMIT_FULL" and r["limit"]["level"] == "muted"
    assert all(s["id"] != "S-LIMIT" for s in r["sentences"])


# ---------------------------------------------------------------- V-16 우선순위·상한
def test_v16_priority_and_cap():
    doc = all_true_doc()
    full = ids(doc)
    table = [r["id"] for r in nr.RULES if r["id"] != "S-LIMIT"]
    assert full == [i for i in table if i in full]                            # 표 순서
    # S-SAME 만 거짓(BEST 와 배타) — v0.25.4 S-SRC·S-SRCMISS 는 지그 출처 문서 전용(전 노드 문서에는 source_compare·loads[].jig 없음)
    assert set(table) - set(full) == {"S-SAME", "S-SRC", "S-SRCMISS"}
    r = nr.build(doc, MSG, {**TH, "max_sentences": 8})
    assert [s["id"] for s in r["sentences"]] == full[:8] and r["limit"]["id"] == "S-LIMIT"


# ---------------------------------------------------------------- V-17 자원 검사
NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|mm)|\b\d+\.\d+\b")
FORBID = re.compile(r"SVD|medoid|k-medoids|entry|항목 ID|셀\s*\(|\(\s*\d+\s*,\s*\d+\s*\)", re.I)


def _fields(t):
    return {f for _, f, _, _ in string.Formatter().parse(t) if f}


def test_v17_resource():
    nr.check_rules(nr.RULES, MSG)
    for code, slots in nr.SLOTS.items():
        assert code in MSG, code
        assert _fields(MSG[code]) == set(slots), code
    for code in nr.WORD_CODES + tuple(f"REASON_{c}" for c in xc.REASONS):
        assert code in MSG and not _fields(MSG[code]), code
    rule_codes = {c for r in nr.RULES for c in r["code"]}
    assert len(rule_codes) == len([c for r in nr.RULES for c in r["code"]])
    docs = [all_true_doc()]
    import json
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "xcompare", "xcompare.json"),
              encoding="utf-8") as fh:
        docs.append(json.load(fh))
    for doc in docs:
        r = nr.build(doc, MSG, TH)
        for s in r["sentences"] + [r["limit"]]:
            t = s["text"]
            assert "{" not in t and "}" not in t, t
            assert not FORBID.search(t), t
            assert len(NUM_RE.findall(t)) <= 2, t
            for x in doc["loads"]:
                assert x["id"] not in t or x["id"] in x["label"], t
    # 규칙 표 빈 칸 = CONFIG_INVALID
    bad = copy.deepcopy(list(nr.RULES))
    bad[3]["when"] = ""
    with pytest.raises(EslError):
        nr.check_rules(bad)


# ---------------------------------------------------------------- V-18 숫자 꼴
def test_v18_number_forms():
    assert nr.pct_text(0.004, MSG) == "1 % 미만"
    t = nr.delta_text(-0.123, 5.0, MSG, end=True)
    assert "12 %" in t and "작" in t and "-" not in t and "−" not in t
    assert nr.delta_text(0.123, 5.0, MSG, end=False) == MSG["DELTA_MORE_MID"].format(pct="12 %")
    assert nr.delta_text(0.03, 5.0, MSG, end=True) == MSG["DELTA_SAME_END"]
    assert nr.num2(0.954) == "0.95"
    assert nr.len_text(3.8213, "mm", MSG) == "3.82 mm" and nr.len_text(1234.5, "mm", MSG) == "1234 mm"
    assert nr.len_text(0.012345, None, MSG) == "0.0123"


# ---------------------------------------------------------------- V-19 설정
def _example():
    with open(os.path.join(ROOT, "config", "library.example.yaml"), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def test_v19_settings(tmp_path):
    ex = _example()
    allx = {**st.XCOMPARE_DEFAULTS, **st.XCOMPARE_SRC_DEFAULTS}       # v0.25.4: 판정 임계 + 하중 출처 키(§9.1)
    assert ex["xcompare"] == allx                                       # 예시 yaml = settings 기본값(같은 이름·값)
    cfg = copy.deepcopy(ex)
    cfg.pop("xcompare")
    st.validate(cfg)
    assert cfg["xcompare"] == allx
    cfg = copy.deepcopy(ex)
    del cfg["xcompare"]["mac_same"]
    st.validate(cfg)
    assert cfg["xcompare"]["mac_same"] == 0.9
    cfg = copy.deepcopy(ex)
    cfg["xcompare"]["solver"] = {"backend": "auto"}
    with pytest.raises(EslError) as e:
        st.validate(cfg)
    assert e.value.code == "CONFIG_INVALID"
    for k in ("solver", "drill_factor", "backend", "reaction_warn", "eval_region", "eval_free_edge_mm", "eval_boxes",
              "load_transfer", "mode", "memory_margin"):
        assert k not in st.XCOMPARE_DEFAULTS
    th = st.xcompare_thresholds(ex)
    assert th["cos_min"] == ex["convergence"]["cos_min"] and th["sig_pct"] == 5.0
    with pytest.raises(EslError):
        xc.thresholds_of({"nope": 1})


# ---------------------------------------------------------------- V-20 import 그래프
def test_v20_import_graph():
    code = ("import sys; import esl.library.pattern, esl.library.narrate; "
            "bad=[m for m in sys.modules if m.startswith(('esl.doe','esl.pipeline','esl_platform','esl_worker'))]; "
            "assert not bad, bad; import esl.library.xcompare as x; x.check_plan(); "
            "assert not [m for m in sys.modules if m.startswith('esl.doe.stage')]")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([ROOT, os.path.join(ROOT, "packages", "beadgraph", "src")]))
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT, env=env)
    imp = re.compile(r"^\s*(?:from|import)\s+(esl\.[\w.]+)(?:\s+import\s+([\w, ]+))?", re.M)
    for name in ("pattern.py", "narrate.py", "xcompare.py"):
        src = open(os.path.join(ROOT, "esl", "library", name), encoding="utf-8").read()
        mods = [(m.group(1), m.group(2) or "") for m in imp.finditer(src)]
        assert not any(m.startswith("esl.doe.stage") or (m == "esl.doe" and re.search(r"\bstage(s\b|_)", n)) for m, n in mods), name
        if name != "xcompare.py":
            assert not any(m.startswith(("esl.doe", "esl.pipeline")) for m, _ in mods), (name, mods)
