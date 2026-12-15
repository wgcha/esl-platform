"""종합분석 v2 자연어 요약 — 규칙 기반 한국어 문장 (계약 esl_library_analysis_v2.md §6, D-0.25.3-10·11).

``build(doc, messages, cfg) -> {"sentences": [...], "limit": {...}}``

LLM 없음. **지표 → 판정(§4.2·§5.3) → 규칙 표 ``RULES`` → 문구 자원** 순서로만 만든다. 코드에는 문구 코드(키)만 있고
문장은 ``resources/lib_summary_messages.json``(읽기 = ``esl.io.messages.messages(MESSAGES_PATH)``)에만 있다.
문장 = {id, level, code, text, refs{cells[[load, design]], pairs[{kind, a, b, load?}]}}. 위에서 아래 = 우선순위,
상한 ``max_sentences``(S-LIMIT 는 상한에 안 셈 — ``limit`` 에 따로).

순수 모듈: numpy·표준 라이브러리·``esl.errors`` 만 — esl.doe·esl.pipeline·플랫폼을 import 하지 않는다(V-0253-20).
"""
from __future__ import annotations

import os

from esl.errors import EslError

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "resources")
MESSAGES_PATH = os.path.join(RESOURCES, "lib_summary_messages.json")
LEVELS = ("good", "info", "warn", "muted")

# 문구 코드 → 자리 표시자 집합(V-0253-17: 자원 문구의 {이름} 집합과 같아야 함).
SLOTS = {
    "SCOPE": ("n_loads", "n_designs", "base"), "SCOPE_1D": ("n_loads", "base"),
    "BEST": ("design", "load", "d_c", "d_u"), "DESIGN_SAME": ("sig",), "WORSE": ("design", "load", "d_c", "d_u"),
    "OWN_BETTER": ("scene", "design_a", "design_b", "pct"), "OWN_WORSE": ("scene", "design_a", "design_b", "pct"),
    "OWN_SAME": ("scene", "design_a", "design_b", "pct"),
    "RANK_FLIP": ("load_a", "design_a", "load_b", "design_b"),
    "C_U_SPLIT": ("design", "load", "zone", "d_c", "d_u"),
    "WORST_LOAD": ("load", "umax", "zone", "mode"), "WORST_LOAD_TIE": ("load", "load2", "umax", "zone", "mode"),
    **{f"PAIR_{p}_{m}": ("a", "b", "cos", "mac") for p in ("same", "similar", "diff") for m in ("same", "similar", "diff")},
    **{f"PAIR_{p}_none": ("a", "b", "cos") for p in ("same", "similar", "diff")},
    "DESIGN_MODE_CHANGED": ("load", "a", "b", "mac"),
    "GROUPS": ("n_groups", "kind"), "TRUST_VERDICT": ("n", "names"), "TRUST_TRANSFER": ("n", "names"),
    "CUT_LOADS": ("n_kept", "n_cut"), "CUT_DESIGNS": ("n_kept", "n_cut"), "SKIP_SIZE": ("n",),
    "LIMIT_FULL": (),
    # 덧붙임(문장 끝에 이어 붙는 조각)
    "ADD_WORST_C": ("load_c",), "ADD_CONC": ("b", "zone"), "ADD_SHIFT": ("dir",), "ADD_MODE": ("b", "mode"),
    "ADD_SAME_N": ("n_same",), "ADD_UMOVE": ("zone",),
    # 낱말·숫자 꼴
    "DELTA_LESS_MID": ("pct",), "DELTA_MORE_MID": ("pct",), "DELTA_SAME_MID": (), "DELTA_LESS_END": ("pct",),
    "DELTA_MORE_END": ("pct",), "DELTA_SAME_END": (), "PCT": ("v",), "PCT_LT1": (), "LEN": ("v", "unit"),
    "REPORT_NO_XC": ("reason",),
}
ZONES = ("LB", "CB", "RB", "LM", "CM", "RM", "LT", "CT", "RT")
DIRS = ("L", "R", "B", "T", "LB", "RB", "LT", "RT")
MODE_KEYS = ("bend", "twist", "dent", "none")
WORD_CODES = tuple(f"ZONE_{z}" for z in ZONES) + tuple(f"DIR_{d}" for d in DIRS) + tuple(f"MODE_{m}" for m in MODE_KEYS)

# 규칙 표(§6.1) — 열: id · when(판정 함수 이름, 이 모듈 안 순수 함수) · level · code(가능한 문구 코드) · slots · refs.
# level "auto" = 판정 함수가 정함(S-OWN good/warn/info). 같은 판정이 여러 개면 차이가 가장 큰 1개만.
RULES = (
    {"id": "S-SCOPE", "when": "w_scope", "level": "info", "code": ("SCOPE", "SCOPE_1D"), "refs": "none"},
    {"id": "S-BEST", "when": "w_best", "level": "good", "code": ("BEST",), "refs": "col_worst"},
    {"id": "S-SAME", "when": "w_same", "level": "info", "code": ("DESIGN_SAME",), "refs": "none"},
    {"id": "S-WORSE", "when": "w_worse", "level": "warn", "code": ("WORSE",), "refs": "col_worst"},
    {"id": "S-OWN", "when": "w_own", "level": "auto", "code": ("OWN_BETTER", "OWN_WORSE", "OWN_SAME"), "refs": "own"},
    {"id": "S-FLIP", "when": "w_flip", "level": "warn", "code": ("RANK_FLIP",), "refs": "rows"},
    {"id": "S-SPLIT", "when": "w_split", "level": "warn", "code": ("C_U_SPLIT",), "refs": "cell"},
    {"id": "S-WLOAD", "when": "w_wload", "level": "info", "code": ("WORST_LOAD", "WORST_LOAD_TIE"), "refs": "cell"},
    {"id": "S-PAIR", "when": "w_pair", "level": "info",
     "code": tuple(k for k in SLOTS if k.startswith("PAIR_")), "refs": "pair_load"},
    {"id": "S-DMODE", "when": "w_dmode", "level": "warn", "code": ("DESIGN_MODE_CHANGED",), "refs": "pair_design"},
    {"id": "S-GROUP", "when": "w_group", "level": "info", "code": ("GROUPS",), "refs": "none"},
    {"id": "S-TRUST", "when": "w_trust", "level": "warn", "code": ("TRUST_VERDICT", "TRUST_TRANSFER"), "refs": "cells"},
    {"id": "S-CUT", "when": "w_cut", "level": "info", "code": ("CUT_LOADS", "CUT_DESIGNS", "SKIP_SIZE"), "refs": "none"},
    {"id": "S-LIMIT", "when": "w_limit", "level": "muted", "code": ("LIMIT_FULL",), "refs": "none"},
)
RULE_COLS = ("id", "when", "level", "code", "refs")


def check_rules(rules=RULES, messages: dict | None = None) -> None:
    """규칙 표 검사: 모든 열 채움, 판정 함수 있음, 코드가 SLOTS 에 있음(messages 가 있으면 자원에도)."""
    g = globals()
    for i, r in enumerate(rules):
        for c in RULE_COLS:
            if not r.get(c):
                raise EslError("CONFIG_INVALID", f"narrate.RULES[{i}].{c} 빈 칸")
        if not callable(g.get(r["when"])):
            raise EslError("CONFIG_INVALID", f"narrate.RULES[{i}].when {r['when']} 함수 없음")
        if r["level"] not in LEVELS + ("auto",):
            raise EslError("CONFIG_INVALID", f"narrate.RULES[{i}].level {r['level']!r}")
        for code in r["code"]:
            if code not in SLOTS:
                raise EslError("CONFIG_INVALID", f"narrate.RULES[{i}] 코드 {code} 의 slots 없음")
            if messages is not None and code not in messages:
                raise EslError("CONFIG_INVALID", f"lib_summary_messages: 코드 {code} 없음")


def build(doc: dict, messages: dict, cfg: dict) -> dict:
    """xcompare 문서(cells·rows·cols·own·pairs·loads·designs·cut) → {"sentences": [...], "limit": 문장}.
    cfg = thresholds(§8.1 + cos_min) + {"units_label"}. 순수·결정적."""
    return {"sentences": [], "limit": None}


# ---------------------------------------------------------------- 판정 함수 (껍데기 — 구현은 다음 커밋)
def w_scope(doc, cfg): return None          # noqa: E704
def w_best(doc, cfg): return None           # noqa: E704
def w_same(doc, cfg): return None           # noqa: E704
def w_worse(doc, cfg): return None          # noqa: E704
def w_own(doc, cfg): return None            # noqa: E704
def w_flip(doc, cfg): return None           # noqa: E704
def w_split(doc, cfg): return None          # noqa: E704
def w_wload(doc, cfg): return None          # noqa: E704
def w_pair(doc, cfg): return None           # noqa: E704
def w_dmode(doc, cfg): return None          # noqa: E704
def w_group(doc, cfg): return None          # noqa: E704
def w_trust(doc, cfg): return None          # noqa: E704
def w_cut(doc, cfg): return None            # noqa: E704
def w_limit(doc, cfg): return None          # noqa: E704
