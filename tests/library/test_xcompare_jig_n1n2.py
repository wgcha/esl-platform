"""v0.25.4 N1·N2 + 전 노드 회귀(계약 esl_library_xcompare_jig.md §11·§12.3 V-0254-27·28·29, §12.2 V-0254-21 골든 차이 목록)."""
from __future__ import annotations

import difflib
import json
import os
import re
import sys

import pytest

from esl.errors import EslError
from esl.library import narrate as nr
from esl.library import xcompare as xc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "golden"))
import v0253_xc_digest as G  # noqa: E402

MSG = xc._messages()


def _j(word, pair):
    return nr.josa(word, pair)


@pytest.mark.parametrize("word,pair,want", [
    ("Corner", "이/가", "가"), ("Corner", "은/는", "는"), ("Corner", "을/를", "를"), ("Corner", "과/와", "와"),
    ("Corner", "으로/로", "로"), ("Edge", "이/가", "가"), ("Face", "이/가", "가"), ("Scene", "이/가", "이"),
    ("Panel", "으로/로", "로"), ("Panel", "이/가", "이"), ("S", "이/가", "가"), ("LED", "이/가", "가"), ("v2r", "이/가", "이"),
    ("Corner (v001)", "이/가", "가"), ("꼭지점 S2 · Top", "와/과", "과"), ("Neo", "이/가", "가"), ("Rear", "은/는", "는"),
    ("Back", "을/를", "을"), ("Long", "이/가", "이"), ("Frame", "이/가", "이"), ("XL", "으로/로", "로"),
])
def test_v27_josa_latin(word, pair, want):
    assert _j(word, pair) == want


def test_v27_v0253_table_unchanged():
    """숫자·한글 끝 라벨 불변(V-0253-44): v001 → 일(L), v002 → 이(없음), 146 → 육(Y), 한글 종성."""
    for w, f in (("v001", "L"), ("v002", ""), ("146", "Y"), ("꼭지점 S2 · 146 (v001)", "Y"), ("모서리", ""), ("면", "Y"),
                 ("12 %", ""), ("v010", "Y")):
        assert nr.final_sound(w) == f, w


def test_v28_resource_and_no_code_table():
    with open(nr.MESSAGES_PATH, encoding="utf-8") as fh:
        t = json.load(fh)["josa_latin"]
    nr.check_latin(t)
    for bad in ({**t, "words": {"Corner": ""}}, {**t, "letters": {"l": "X"}}, {k: v for k, v in t.items() if k != "endings"}):
        with pytest.raises(EslError):
            nr.check_latin(bad)
    src = open(os.path.join(ROOT, "esl", "library", "narrate.py"), encoding="utf-8").read()
    assert "_LATIN_FINAL" not in src and not re.search(r"\{\s*\"l\"\s*:\s*\"L\"", src)


def test_v29_force_unit():
    tab = xc._force_units()
    for ul, want in (("Mg mm s", "N"), ("kg mm ms", "kN"), ("g mm ms", "N"), ("kg m s", "N"), ("kg mm s", "mN"),
                     ("1e3 1e-3 1", "N"), ("ton mm s", "N"), ("Mg mm s", "N")):
        assert nr.force_unit(ul, tab) == want, ul
    for ul in ("mm s", "Mg mm", "parsec mm s", "Mg furlong s", "", None, "MG mm s"):
        assert nr.force_unit(ul, tab) is None, ul


def _walk(a, b, path=""):
    """두 JSON 값의 차이 경로 목록(사전 키 추가·삭제·값 다름)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            p = f"{path}.{k}" if path else k
            if k not in a:
                out.append(("add", p, None, b[k]))
            elif k not in b:
                out.append(("del", p, a[k], None))
            else:
                out += _walk(a[k], b[k], p)
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [x for i, (u, v) in enumerate(zip(a, b)) for x in _walk(u, v, f"{path}[{i}]")]
    return [] if a == b else [("chg", path, a, b)]


JOSA_CHARS = set("이가은는을를과와으로")


def _josa_only(a: str, b: str) -> bool:
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "equal" and not (set(a[i1:i2]) | set(b[j1:j2])) <= JOSA_CHARS:
            return False
    return True


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


@pytest.fixture(scope="module")
def v21():
    """(기록, 지금 값, 문서 차이 목록)"""
    with open(G.GOLDEN, encoding="utf-8") as fh:
        gold = json.load(fh)
    now = G.compute()
    return gold, now, _walk(gold["doc"], json.loads(json.dumps(now["doc"], ensure_ascii=False)))


@pytest.mark.recorded_golden
def test_v21_numbers_equal_recorded(v21):
    """V-0254-21: npz 배열·문서의 숫자가 d3cc5d9f 기록과 바이트까지 같음."""
    gold, now, diffs = v21
    assert now["npz"] == gold["npz"]
    assert not [d for d in diffs if d[0] == "chg" and _is_num(d[2]) and _is_num(d[3])]


def test_v21_full_doc_vs_v0253_golden(v21):
    """V-0254-21: 전 노드 xcompare.json = d3cc5d9f 기록과 같고 차이는 두 가지뿐 — 새 키 inputs.force_unit(N2) · 로마자 끝 라벨 뒤 조사
    글자(N1). 차이 목록을 열거한다. 숫자는 상대 1e-9 안(끝자리까지 같은지는 위 기록 시험)."""
    gold, now, diffs = v21
    assert set(now["npz"]) == set(gold["npz"])
    num = [d for d in diffs if d[0] == "chg" and _is_num(d[2]) and _is_num(d[3])]
    assert not [d for d in num if type(d[2]) is not type(d[3]) or d[3] != pytest.approx(d[2], rel=1e-9, abs=1e-12)]
    diffs = [d for d in diffs if d not in num]
    adds = [p for k, p, _a, _b in diffs if k == "add"]
    assert adds == ["inputs.force_unit"] and now["doc"]["inputs"]["force_unit"] == "N"
    assert not [d for d in diffs if d[0] == "del"]
    chg = [(p, a, b) for k, p, a, b in diffs if k == "chg"]
    assert chg, "N1 차이가 보이는 세계여야 함(Top·Rear 라벨)"
    for p, a, b in chg:
        assert re.fullmatch(r"(summary\.sentences\[\d+\]|summary\.limit|warnings\[\d+\])\.text", p), p
        assert _josa_only(a, b), (p, a, b)
    print("V-0254-21 차이:", [p for p, _a, _b in chg])
