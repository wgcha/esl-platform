"""v0.25.4 통합 — 대표 문장(AnalysisOut.result.xcompare.headline) 고르기 규칙 ``narrate.headline``(D-0.25.4-23).

지그 출처 문서는 S-SRC 가 범위 문장 바로 다음에 오므로 v0.25.3 규칙(범위 문장 다음 첫 문장)이면 대표 문장이 출처 비교 문장이 된다 →
설계안 판정 문장(S-BEST · S-SAME · S-WORSE) 을 먼저, 없으면 범위·출처 문장을 뺀 첫 문장, 없으면 첫 문장.
"""
from __future__ import annotations

import copy
import json
import os

from esl.library import narrate

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "xcompare")


def _doc(name):
    with open(os.path.join(FX, name), encoding="utf-8") as fh:
        return json.load(fh)


def _s(sid, code="X"):
    return {"id": sid, "level": "info", "code": code, "text": f"{sid} 문장", "refs": {"cells": [], "pairs": []}}


def test_headline_ids_are_rule_ids():
    ids = [r["id"] for r in narrate.RULES]
    assert set(narrate.HEADLINE_IDS) <= set(ids) and set(narrate.HEADLINE_SKIP) <= set(ids)
    assert not set(narrate.HEADLINE_IDS) & set(narrate.HEADLINE_SKIP)
    assert "S-LIMIT" not in narrate.HEADLINE_IDS + narrate.HEADLINE_SKIP


def test_headline_real_fixture_jig_is_best_not_src():
    jd = _doc("xcompare_jig_spring.json")
    ss = jd["summary"]["sentences"]
    assert [x["id"] for x in ss[:3]] == ["S-SCOPE", "S-SRC", "S-SRCMISS"]
    assert narrate.headline(ss) is next(x for x in ss if x["id"] == "S-BEST")
    fd = _doc("xcompare.json")
    assert narrate.headline(fd["summary"]["sentences"])["id"] == "S-BEST"


def test_headline_order_and_fallbacks():
    h = lambda xs: (narrate.headline(xs) or {}).get("id")   # noqa: E731
    assert h([_s("S-SCOPE"), _s("S-SRC"), _s("S-WORSE"), _s("S-SAME")]) == "S-SAME"      # 표 순서(문장 순서 아님)
    assert h([_s("S-SCOPE"), _s("S-MEM"), _s("S-BEST", "BEST_REF")]) == "S-BEST"         # 참고 값 판정도 판정 문장
    assert h([_s("S-SCOPE"), _s("S-MEM"), _s("S-OWN")]) == "S-MEM"                         # 판정 없음 = v0.25.3 규칙(범위 다음 첫 문장)
    assert h([_s("S-SCOPE"), _s("S-SRC"), _s("S-SRCMISS"), _s("S-WLOAD")]) == "S-WLOAD"     # 출처 문장 건너뜀
    assert h([_s("S-SCOPE"), _s("S-SRC")]) == "S-SCOPE"                                    # 남는 게 없으면 첫 문장
    assert narrate.headline([]) is None and narrate.headline(None) is None
    assert h([{"id": "S-BEST", "text": ""}, _s("S-WLOAD")]) == "S-WLOAD"                    # 빈 글자 문장 무시


def test_headline_v0253_docs_unchanged_without_mem():
    """출처 문장·S-MEM 이 없는 v0.25.3 문서는 옛 규칙(범위 다음 첫 문장)과 같은 문장(판정 문장이 범위 바로 다음이므로)."""
    fd = _doc("xcompare.json")
    ss = fd["summary"]["sentences"]
    old = [x for x in ss if not str(x.get("code") or "").startswith("SCOPE")][0]
    assert narrate.headline(ss) is old
    one = copy.deepcopy(ss)
    one = [x for x in one if x["id"] not in narrate.HEADLINE_IDS]
    old1 = [x for x in one if not str(x.get("code") or "").startswith("SCOPE")][0]
    assert narrate.headline(one) == old1
