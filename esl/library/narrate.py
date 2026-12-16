"""종합분석 v2 자연어 요약 — 규칙 기반 한국어 문장 (계약 esl_library_analysis_v2.md §6, D-0.25.3-10·11).

``build(doc, messages, cfg) -> {"sentences": [...], "limit": {...}}``

LLM 없음. **지표 → 판정(§4.2·§5.3) → 규칙 표 ``RULES`` → 문구 자원** 순서로만 만든다. 코드에는 문구 코드(키)만 있고
문장은 ``resources/lib_summary_messages.json``(읽기 = ``esl.io.messages.messages(MESSAGES_PATH)``)에만 있다.
문장 = {id, level, code, text, refs{cells[[load, design]], pairs[{kind, a, b, load?}]}}. 위에서 아래 = 우선순위,
상한 ``max_sentences``(S-LIMIT 는 상한에 안 셈 — ``limit`` 에 따로).

순수 모듈: numpy·표준 라이브러리·``esl.errors`` 만 — esl.doe·esl.pipeline·플랫폼을 import 하지 않는다(V-0253-20).
"""
from __future__ import annotations

import math
import os
import re
import string

from esl.errors import EslError

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "resources")
MESSAGES_PATH = os.path.join(RESOURCES, "lib_summary_messages.json")
LEVELS = ("good", "info", "warn", "muted")

# 문구 코드 → 자리 표시자 집합(V-0253-17: 자원 문구의 {이름} 집합과 같아야 함).
SLOTS = {
    "SCOPE": ("n_loads", "n_designs", "base"), "SCOPE_1D": ("n_loads", "base"),
    "SKIP_MEMORY": ("n", "names"),
    # v0.25.4 출처 비교(esl_library_xcompare_jig.md §6.3) — S-SRC·S-SRCMISS
    "SRC_AGREE": ("a", "b", "design"), "SRC_AGREE_SAME": ("a", "b"), "SRC_PARTIAL": ("a", "b", "design"), "SRC_DIFF": ("a", "b", "design_a", "design_b"),
    "SRC_NA": ("a", "b"), "SRC_FALLBACK": ("src", "eff", "why"), "ADD_SRC_ROWS": ("n",),
    "SRC_MISSING_LOADS": ("src", "n", "names", "full"),
    "BEST": ("design", "load", "d_c", "d_u"), "BEST_REF": ("design", "load", "d_c", "d_u"), "DESIGN_SAME": ("sig",), "WORSE": ("design", "load", "d_c", "d_u"),
    "OWN_BETTER": ("scene", "design_a", "design_b", "pct"), "OWN_WORSE": ("scene", "design_a", "design_b", "pct"),
    "OWN_SAME": ("scene", "design_a", "design_b", "pct"),
    "OWN_MIXED": ("design_a", "design_b", "scene_a", "pct_a", "scene_b", "pct_b"),
    "RANK_FLIP": ("load_a", "design_a", "load_b", "design_b"),
    "C_U_SPLIT_WORST": ("design", "load", "d_c", "d_u"),
    "C_U_SPLIT": ("design", "load", "zone", "d_c", "d_u"),
    "WORST_LOAD": ("load", "umax", "zone", "mode"), "WORST_LOAD_TIE": ("load", "load2", "umax", "zone", "mode"),
    **{f"PAIR_{p}_{m}": ("a", "b", "cos", "mac") for p in ("same", "similar", "diff") for m in ("same", "similar", "diff")},
    **{f"PAIR_{p}_none": ("a", "b", "cos", "why") for p in ("same", "similar", "diff")},
    "DESIGN_MODE_CHANGED": ("load", "a", "b", "mac"),
    "GROUPS": ("n_groups", "kind"), "TRUST_VERDICT": ("n", "names"), "TRUST_TRANSFER": ("n", "names"),
    "TRUST_JIG_MAP": ("n", "dist"),
    "CUT_LOADS": ("n_kept", "n_cut"), "CUT_DESIGNS": ("n_kept", "n_cut"), "SKIP_SIZE": ("n",), "CUT_JIG_BUDGET": ("n",),
    "LIMIT_FULL": (), "LIMIT_JIG_SPRING": (), "LIMIT_JIG_DISP": (), "LIMIT_JIG": (),
    "ADD_LIMIT_MERGED": ("design", "versions"), "ADD_LIMIT_GRID": (),
    # 덧붙임(문장 끝에 이어 붙는 조각)
    "ADD_WORST_C": ("load_c",), "ADD_CONC": ("b", "zone"), "ADD_SHIFT": ("dir",), "ADD_MODE": ("b", "mode"),
    "ADD_SAME_N": ("n_same",), "ADD_UMOVE": ("zone",),
    # 낱말·숫자 꼴
    "DELTA_LESS_MID": ("pct",), "DELTA_MORE_MID": ("pct",), "DELTA_SAME_MID": (), "DELTA_LESS_END": ("pct",),
    "DELTA_MORE_END": ("pct",), "DELTA_SAME_END": (), "PCT": ("v",), "PCT_LT1": (), "LEN": ("v", "unit"),
    "REPORT_NO_XC": ("reason",),
    # 표시 이름(xcompare.design_label·load_label·load_labels — 문장·행렬·그림 제목·보고서가 같은 라벨)
    "LOAD_LABEL": ("drop", "scene"), "LOAD_LABEL_ORIENT": ("drop", "scene", "orient"), "DESIGN_LABEL": ("version",),
    "DESIGN_LABEL_MODEL": ("product", "version"), "LABEL_SRC": ("label", "src"), "CELL_LABEL": ("load", "design"),
    "LABEL_SEQ": ("label", "n"),
    # 괄호 덧말 꼴(자리 표시자 꼴 {이름:paren}) — 값에 괄호가 있으면 PAREN_ALT(이중 괄호 방지)
    "PAREN": ("x",), "PAREN_ALT": ("x",),
    # 경고 목록 문구(xcompare warnings[].text — 화면·보고서에 코드 대신 이 글자, 코드는 warnings[].code)
    "WARN_REACTION_RESIDUAL": ("cell", "v"), "WARN_MAPPING_CONSERVATION": ("load", "v"),
    "WARN_XC_DISP_FAILED": ("design",), "WARN_XC_MEMORY": ("design", "gb"), "WARN_OTHER": ("cell",),
    # v0.25.4 격자 지그 매핑 경고(§7 — 스터디와 같은 코드·같은 숫자: jig_grid.force_slots·shift_slots) · Case 지그 진단 경고
    "WARN_JIG_GRID_TIE_FORCED": ("cell", "n_force", "n_clusters", "pct", "dmin", "dmed", "dmax", "ref"),
    "WARN_JIG_GRID_TIE_FAR": ("cell", "n_far", "far"), "WARN_JIG_GRID_TIE_UNPLACED": ("cell", "n_miss", "n_clusters"),
    "WARN_JIG_GRID_TIE_SHIFT": ("cell", "mm", "tol"), "WARN_JIG_GRID_TIE_SNAP": ("cell", "n"),
    "WARN_JIG_GRID_LOAD_RESID": ("cell", "dF", "dM"), "WARN_JIG_GRID_AREA_RATIO": ("cell", "lo", "hi"),
    "WARN_JIG_GRID_FRAME_SHIFT": ("cell", "mm"), "WARN_JIG_GRID_OUTSIDE": ("cell", "n"),
    "WARN_JIG_AUX_REACTION": ("cell", "v"), "WARN_JIG_FIT_POOR": ("load",), "WARN_JIG_LOAD_CANCEL": ("load",),
    "REASON_JIG_NOT_FOUND": ("src",), "REASON_JIG_OTHER": ("src", "why"),
}
# 변형 비교를 뺀 까닭(PAIR_*_none 의 {why}) — 기준 설계안 칸의 skipped 코드별, 없으면 PAIR_WHY_OTHER
PAIR_WHY_CODES = ("XC_SIZE_MISMATCH", "XC_MEMORY")
ZONES = ("LB", "CB", "RB", "LM", "CM", "RM", "LT", "CT", "RT")
DIRS = ("L", "R", "B", "T", "LB", "RB", "LT", "RT")
MODE_KEYS = ("bend", "twist", "dent", "none")
DROP_KEYS = ("Corner", "Edge", "Face")            # esl.library.scene_meta.DROP_CLASS 값
# 출처 낱말(SRC_<키> — 값 = esl.val_src.LABEL 과 같은 글자, 시험 대조) · 지그 칸 표시 낱말 · 강성 토글 툴팁(SOURCES.solve 값별)
SRC_KEYS = ("jig", "jig_disp", "jig_spring", "full", "bforce", "fint")
SOLVE_KEYS = ("sup321", "jig")
WORD_CODES = (tuple(f"ZONE_{z}" for z in ZONES) + tuple(f"DIR_{d}" for d in DIRS) + tuple(f"MODE_{m}" for m in MODE_KEYS)
              + tuple(f"DROP_{k}" for k in DROP_KEYS) + ("LIST_SEP",)
              + tuple(f"PAIR_WHY_{c}" for c in PAIR_WHY_CODES) + ("PAIR_WHY_OTHER",)
              + tuple(f"SRC_{k}" for k in SRC_KEYS) + ("REF_TAG",) + tuple(f"STIFF_TIP_{k}" for k in SOLVE_KEYS))

# 규칙 표(§6.1) — 열: id · when(판정 함수 이름, 이 모듈 안 순수 함수) · level · code(가능한 문구 코드) · slots · refs.
# level "auto" = 판정 함수가 정함(S-OWN good/warn/info). 같은 판정이 여러 개면 차이가 가장 큰 1개만.
RULES = (
    {"id": "S-SCOPE", "when": "w_scope", "level": "info", "code": ("SCOPE", "SCOPE_1D"), "refs": "none"},
    {"id": "S-MEM", "when": "w_mem", "level": "warn", "code": ("SKIP_MEMORY",), "refs": "none"},
    {"id": "S-SRC", "when": "w_src", "level": "auto", "code": ("SRC_AGREE", "SRC_AGREE_SAME", "SRC_PARTIAL", "SRC_DIFF",
                                                              "SRC_FALLBACK"),
     "refs": "none"},
    {"id": "S-SRCMISS", "when": "w_srcmiss", "level": "warn", "code": ("SRC_MISSING_LOADS",), "refs": "none"},
    {"id": "S-BEST", "when": "w_best", "level": "auto", "code": ("BEST", "BEST_REF"), "refs": "col_worst"},
    {"id": "S-SAME", "when": "w_same", "level": "info", "code": ("DESIGN_SAME",), "refs": "none"},
    {"id": "S-WORSE", "when": "w_worse", "level": "warn", "code": ("WORSE",), "refs": "col_worst"},
    {"id": "S-OWN", "when": "w_own", "level": "auto", "code": ("OWN_BETTER", "OWN_WORSE", "OWN_SAME", "OWN_MIXED"),
     "refs": "own"},
    {"id": "S-FLIP", "when": "w_flip", "level": "warn", "code": ("RANK_FLIP",), "refs": "rows"},
    {"id": "S-SPLIT", "when": "w_split", "level": "warn", "code": ("C_U_SPLIT_WORST", "C_U_SPLIT"), "refs": "cell"},
    {"id": "S-WLOAD", "when": "w_wload", "level": "info", "code": ("WORST_LOAD", "WORST_LOAD_TIE"), "refs": "cell"},
    {"id": "S-PAIR", "when": "w_pair", "level": "info",
     "code": tuple(k for k in SLOTS if k.startswith("PAIR_")), "refs": "pair_load"},
    {"id": "S-DMODE", "when": "w_dmode", "level": "warn", "code": ("DESIGN_MODE_CHANGED",), "refs": "pair_design"},
    {"id": "S-GROUP", "when": "w_group", "level": "info", "code": ("GROUPS",), "refs": "none"},
    {"id": "S-TRUST", "when": "w_trust", "level": "warn", "code": ("TRUST_VERDICT", "TRUST_JIG_MAP", "TRUST_TRANSFER"),
     "refs": "cells"},
    {"id": "S-CUT", "when": "w_cut", "level": "info", "code": ("CUT_LOADS", "CUT_DESIGNS", "CUT_JIG_BUDGET", "SKIP_SIZE"),
     "refs": "none"},
    {"id": "S-LIMIT", "when": "w_limit", "level": "muted", "code": ("LIMIT_FULL", "LIMIT_JIG_SPRING", "LIMIT_JIG_DISP",
                                                                    "LIMIT_JIG"), "refs": "none"},
)
RULE_COLS = ("id", "when", "level", "code", "refs")
# S-TRUST 가 "조심" 하중으로 세는 경고 코드(xcompare warnings[].code): 반력 잔차(evaluate) · 분석 매핑 보존 오차(mapping_cons_warn)
TRUST_WARN_CODES = ("REACTION_RESIDUAL", "MAPPING_CONSERVATION", "JIG_GRID_LOAD_RESID")
# S-TRUST 가 "조심" 하중으로 세는 Case 지그 진단 경고(loads[].jig.warnings — §6.3)
TRUST_JIG_CODES = ("JIG_FIT_POOR", "JIG_LOAD_CANCEL", "JIG_TIE_RELATIVE")
# 출처 일치 판정 → (문구 코드, 수준) — §6.3 표(na = 문장 없음, 색인 기록용 SRC_NA)
SRC_VERDICT_CODES = {"same": ("SRC_AGREE", "info"), "partial": ("SRC_PARTIAL", "info"), "diff": ("SRC_DIFF", "warn"),
                     "na": ("SRC_NA", None)}
# 대표 문장(AnalysisOut.result.xcompare.headline — D-0.25.4-23): 설계안 판정 문장을 이 순서로 먼저 찾고, 없으면 범위·출처 문장
# (HEADLINE_SKIP)을 뺀 첫 문장, 그것도 없으면 첫 문장. 출처 문장(S-SRC·S-SRCMISS)은 출처 토글·색인 문장이 따로 보여 준다.
HEADLINE_IDS = ("S-BEST", "S-SAME", "S-WORSE")
HEADLINE_SKIP = ("S-SCOPE", "S-SRC", "S-SRCMISS")


# ---------------------------------------------------------------- 조사(받침) · 괄호 덧말 — 자원 문구의 자리 표시자 꼴
# 문구 틀에서 ``{이름:이/가}`` = 값 + 받침에 맞는 조사(앞 = 받침 있음, 뒤 = 없음), ``{이름:paren}`` = 괄호 덧말(값에 괄호가 있으면
# PAREN_ALT — 이중 괄호 방지). 그 밖의 꼴은 자원 검사에서 CONFIG_INVALID.
JOSA = {"이/가": ("이", "가"), "은/는": ("은", "는"), "을/를": ("을", "를"), "과/와": ("과", "와"), "와/과": ("과", "와"),
        "으로/로": ("으로", "로")}
SPEC_PAREN = "paren"
SPECS = tuple(JOSA) + (SPEC_PAREN,)
# 영숫자 끝 글자 읽기(받침): 숫자 = 영·일·이·삼·사·오·육·칠·팔·구(0 은 자릿수로 읽어도 십·백·천·만 — 모두 받침).
# 로마자 = 자원 josa_latin(v0.25.4 §11.1 — words → 글자 이름(길이 1·전부 대문자·숫자 뒤) → 낱말 끝 endings). "L" = ㄹ 받침(으로/로
# 에서 로), "Y" = 그 밖 받침, "" = 받침 없음.
_DIGIT_FINAL = {"0": "Y", "1": "L", "2": "", "3": "Y", "4": "", "5": "", "6": "Y", "7": "L", "8": "L", "9": ""}
FINALS = ("", "L", "Y")
LATIN_TABLES = ("letters", "endings", "words")
_LATIN: dict = {}


def latin_table(path: str | None = None) -> dict:
    """자원 ``josa_latin`` 표(letters·endings·words — 키 소문자 로마자, 값 ∈ FINALS) — 1회 읽기·캐시(표준 json)."""
    p = path or MESSAGES_PATH
    if p not in _LATIN:
        import json
        try:
            with open(p, encoding="utf-8") as fh:
                t = json.load(fh).get("josa_latin")
        except (OSError, ValueError) as exc:
            raise EslError("CONFIG_INVALID", f"자원을 읽을 수 없음: {p}: {exc}") from None
        check_latin(t)
        _LATIN[p] = {k: {str(a): str(b) for a, b in t[k].items()} for k in LATIN_TABLES}
    return _LATIN[p]


def check_latin(t) -> None:
    """josa_latin 자원 검사(§11.1): 세 표 모두 있음 · 값 ∈ ("", "L", "Y") · 키 = 소문자 로마자."""
    if not isinstance(t, dict) or any(not isinstance(t.get(k), dict) for k in LATIN_TABLES):
        raise EslError("CONFIG_INVALID", f"lib_summary_messages: josa_latin 표 {list(LATIN_TABLES)} 없음")
    for k in LATIN_TABLES:
        for a, b in t[k].items():
            if b not in FINALS or not (isinstance(a, str) and a and a.isascii() and a.isalpha() and a == a.lower()):
                raise EslError("CONFIG_INVALID", f"lib_summary_messages: josa_latin.{k}[{a!r}] = {b!r}")


def _latin_final(s: str, i: int, tab: dict) -> str:
    """s[i] 로 끝나는 연속 로마자 토큰의 끝소리(§11.1 순서: words → 글자 이름 → endings 긴 접미사 우선 → 받침 없음)."""
    j = i
    while j > 0 and s[j - 1].isascii() and s[j - 1].isalpha():
        j -= 1
    tok = s[j:i + 1]
    low = tok.lower()
    if low in tab["words"]:
        return tab["words"][low]
    if len(tok) == 1 or tok.isupper() or (j > 0 and s[j - 1].isdigit()):
        return tab["letters"].get(low[-1], "")
    for n in range(len(low), 0, -1):
        if low[-n:] in tab["endings"]:
            return tab["endings"][low[-n:]]
    return ""


def _strip_paren_tail(s: str) -> str:
    """끝의 괄호 덧말 "(…)" 을 떼어 낸 앞말(겹괄호 포함, 짝이 안 맞으면 그대로)."""
    s = s.rstrip()
    while s.endswith(")"):
        depth = 0
        for j in range(len(s) - 1, -1, -1):
            if s[j] == ")":
                depth += 1
            elif s[j] == "(":
                depth -= 1
                if depth == 0:
                    break
        else:
            return s
        if depth != 0 or not s[:j].strip():
            return s
        s = s[:j].rstrip()
    return s


def final_sound(word, table: dict | None = None) -> str:
    """조사를 고를 끝소리: "L"(ㄹ 받침) · "Y"(그 밖 받침) · ""(받침 없음). 끝 괄호 덧말·공백·기호는 건너뛰고(조사는 덧말 앞 낱말에
    붙음 — 예 "꼭지점 S2 · 146 (v001)" 은 146), 한글 = 종성, 숫자 = 읽는 소리(v001 → 일 → L, v002 → 이 → ""), 로마자 = 끝 토큰을
    자원 josa_latin 으로(Corner → 코너 → "", Scene → 씬 → Y, "LED" → 디 → "", "v2r" → 알 → L). table = 그 표(None = 자원)."""
    s = _strip_paren_tail(str(word))
    tab = None
    for i in range(len(s) - 1, -1, -1):
        ch = s[i]
        if "\uac00" <= ch <= "\ud7a3":
            j = (ord(ch) - 0xAC00) % 28
            return "" if j == 0 else ("L" if j == 8 else "Y")
        if ch in _DIGIT_FINAL:
            return _DIGIT_FINAL[ch]
        if ch.isascii() and ch.isalpha():
            tab = tab or table or latin_table()
            return _latin_final(s, i, tab)
        if ch == "%":                       # 퍼센트
            return ""
    return ""


def josa(word, pair: str) -> str:
    """받침에 맞는 조사 하나(pair = JOSA 키 — "이/가" 등). 으로/로 는 ㄹ 받침이면 "로"."""
    if pair not in JOSA:
        raise EslError("CONFIG_INVALID", f"조사 꼴 {pair!r} — {list(JOSA)}")
    with_f, without = JOSA[pair]
    f = final_sound(word)
    if pair == "으로/로" and f == "L":
        return without
    return with_f if f else without


class _Fmt(string.Formatter):
    """문구 틀 채우기: {이름} 그대로, {이름:이/가} 값 + 조사, {이름:paren} 괄호 덧말(자원 PAREN·PAREN_ALT)."""

    def __init__(self, messages):
        super().__init__()
        self.m = messages

    def format_field(self, value, format_spec):
        if format_spec in JOSA:
            return f"{value}{josa(value, format_spec)}"
        if format_spec == SPEC_PAREN:
            v = str(value)
            return self.m["PAREN_ALT" if ("(" in v or ")" in v) else "PAREN"].format(x=v)
        if format_spec:
            raise EslError("CONFIG_INVALID", f"문구 자리 표시자 꼴 {format_spec!r} — {list(SPECS)}")
        return super().format_field(value, format_spec)


def fill(messages: dict, code: str, **slots) -> str:
    """자원 문구 ``code`` 를 slots 로 채움(조사·괄호 덧말 꼴 포함)."""
    return _Fmt(messages).format(messages[code], **slots)


def template_specs(template: str) -> set:
    """문구 틀의 자리 표시자 꼴 집합(자원 검사용)."""
    return {spec for _, f, spec, _ in string.Formatter().parse(template) if f and spec}


# ---------------------------------------------------------------- 길이 단위(§6.3)
def length_unit(units_label, table: dict | None) -> str | None:
    """모델 단위계 문자열(``units_label`` — rad /BEGIN 입력 단위 행 "질량 길이 시간", 예 "Mg mm s") → 변위에 붙일 길이 단위
    (표 ``table`` = 자원 ``lib_summary_messages.json`` 의 ``length_units``: names{낱말: 표시} · scales_m{표시: m 배율} ·
    scale_rtol). 공백으로 나뉜 3칸이면 가운데 칸(``esl.rad`` 파서·``mesh_input.length_unit`` 과 같은 자리 — 숫자면 m 배율로),
    아니면 [공백 - _ / ,] 로 나눈 낱말 중 표에 있는 길이 단위가 하나일 때 그것. 모르면 None(단위 없이 숫자만)."""
    if not units_label or not table:
        return None
    names = {str(k).lower(): str(v) for k, v in (table.get("names") or {}).items()}
    scales = {str(k): float(v) for k, v in (table.get("scales_m") or {}).items()}
    rtol = float(table.get("scale_rtol") or 0.0)

    def by_name(tok):
        return names.get(tok.strip().lower())

    def by_scale(tok):
        try:
            v = float(tok.strip().lower().replace("d", "e"))
        except ValueError:
            return None
        for disp, sc in scales.items():
            if abs(v - sc) <= rtol * abs(sc):
                return disp
        return None
    toks = str(units_label).split()
    if len(toks) == 3:
        return by_name(toks[1]) or by_scale(toks[1])
    hits = {u for u in (by_name(t) for t in re.split(r"[\s\-_/,]+", str(units_label)) if t) if u}
    return hits.pop() if len(hits) == 1 else None


def force_unit(units_label, table: dict | None) -> str | None:
    """모델 단위계 "질량 길이 시간"(공백 3칸일 때만 — §11.2) → 힘 단위. 칸 = 낱말 표 또는 숫자(SI 배율): 질량 = table
    ``mass_scales_kg``(대소문자 구분), 길이 = ``length_names``(낱말 → 표시) + ``scales_m``(자원 length_units), 시간 = ``time_scales_s``.
    힘 배율 = 질량 × 길이 / 시간² 을 ``scales_N`` 에서 ``scale_rtol`` 안으로 찾는다. 못 정하면 None(단위 없이 숫자만)."""
    if not units_label or not table:
        return None
    toks = str(units_label).split()
    if len(toks) != 3:
        return None
    rtol = float(table.get("scale_rtol") or 0.0)

    def num(tok):
        try:
            v = float(tok.strip().lower().replace("d", "e"))
        except ValueError:
            return None
        return v if math.isfinite(v) and v > 0 else None
    ms = {str(k): float(v) for k, v in (table.get("mass_scales_kg") or {}).items()}
    ts = {str(k): float(v) for k, v in (table.get("time_scales_s") or {}).items()}
    lm = {str(k): float(v) for k, v in (table.get("scales_m") or {}).items()}
    ln = {str(k).lower(): str(v) for k, v in (table.get("length_names") or {}).items()}
    m = ms.get(toks[0]) if toks[0] in ms else num(toks[0])
    disp = ln.get(toks[1].lower())
    L = lm.get(disp) if disp is not None else num(toks[1])
    t = ts.get(toks[2]) if toks[2] in ts else num(toks[2])
    if m is None or L is None or t is None:
        return None
    f = m * L / (t * t)
    for name, sc in (table.get("scales_N") or {}).items():
        if abs(f - float(sc)) <= rtol * abs(float(sc)):
            return str(name)
    return None


def headline(sentences) -> dict | None:
    """요약 문장 목록(문서 ``summary.sentences``) → 대표 문장 1개(HEADLINE_IDS 순 → HEADLINE_SKIP 을 뺀 첫 문장 → 첫 문장) | None.
    순수 — 문장을 만들지 않고 고르기만 한다(글자 = 파일 그대로). v0.25.3 문서(출처 문장 없음)는 판정 문장이 S-MEM 보다 앞선다."""
    ss = [x for x in sentences or () if isinstance(x, dict) and x.get("text")]
    for sid in HEADLINE_IDS:
        for x in ss:
            if x.get("id") == sid:
                return x
    rest = [x for x in ss if x.get("id") not in HEADLINE_SKIP]
    return (rest or ss or [None])[0]


def check_rules(rules=RULES, messages: dict | None = None) -> None:
    """규칙 표 검사: 모든 열 채움, 판정 함수 있음, 코드가 SLOTS 에 있음(messages 가 있으면 자원에도 + 자리 표시자 꼴이
    SPECS 안)."""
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
    if messages is not None:
        for code in SLOTS:
            bad = template_specs(messages.get(code) or "") - set(SPECS)
            if bad:
                raise EslError("CONFIG_INVALID", f"lib_summary_messages: {code} 자리 표시자 꼴 {sorted(bad)} — {list(SPECS)}")


def build(doc: dict, messages: dict, cfg: dict) -> dict:
    """xcompare 문서(cells·rows·cols·own·pairs·loads·designs·cut) → {"sentences": [...], "limit": 문장}.
    cfg = thresholds(§8.1 + cos_min) + {"length_unit"}(변위 단위 — ``length_unit(units_label, 표)``). 순수·결정적.
    위 규칙부터 ``max_sentences`` 개."""
    check_rules(RULES, messages)
    v = _View(doc, messages, cfg)
    out, limit = [], None
    for r in RULES:
        res = globals()[r["when"]](v)
        if res is None:
            continue
        sent = v.sentence(r, res)
        if r["id"] == "S-LIMIT":
            limit = sent
        else:
            out.append(sent)
    return {"sentences": out[:int(cfg["max_sentences"])], "limit": limit}


# ---------------------------------------------------------------- 숫자·낱말 꼴 (§6.3)
def pct_text(rel, messages) -> str:
    """상대값(0.123 = 12.3 %) → 절대값 정수 % 문구("12 %", 1 % 미만 = PCT_LT1). 부호는 낱말(DELTA_*)이 맡는다."""
    p = abs(float(rel)) * 100.0
    if p < 1.0:
        return messages["PCT_LT1"]
    return messages["PCT"].format(v=int(p + 0.5))


def pct_of(pct_value, messages) -> str:
    """이미 % 단위인 값(sig_pct 5.0) → 문구."""
    return pct_text(float(pct_value) / 100.0, messages)


def delta_text(rel, sig_pct, messages, end: bool) -> str:
    """증감 낱말: |rel| < sig = DELTA_SAME_*, 음수 = DELTA_LESS_*, 양수 = DELTA_MORE_* (MID = 이어짐, END = 끝)."""
    suf = "END" if end else "MID"
    if rel is None or abs(float(rel)) * 100.0 < float(sig_pct):
        return messages[f"DELTA_SAME_{suf}"]
    key = "LESS" if float(rel) < 0 else "MORE"
    return messages[f"DELTA_{key}_{suf}"].format(pct=pct_text(rel, messages))


def num2(v) -> str:
    """cos·MAC: 소수 2자리."""
    return f"{float(v):.2f}"


def len_text(v, unit, messages) -> str:
    """길이: 유효 3자리 + 단위(지수 꼴 없음)."""
    v = float(v)
    a = abs(v)
    if a == 0:
        t = "0"
    elif a >= 100:
        t = f"{v:.0f}"
    else:
        d = max(0, 2 - int(math.floor(math.log10(a))))
        t = f"{v:.{d}f}"
    return messages["LEN"].format(v=t, unit=unit or "").strip()


# ---------------------------------------------------------------- 문서 보기
class _View:
    def __init__(self, doc, messages, cfg):
        self.doc = doc
        self.m = messages
        self.cfg = cfg
        self.sig = float(cfg["sig_pct"])
        self.designs = doc.get("designs") or []
        self.order = [d["id"] for d in self.designs]
        self.dlab = {d["id"]: d["label"] for d in self.designs}
        self.loads = doc.get("loads") or []
        self.lid = [x["id"] for x in self.loads]
        self.llab = {x["id"]: x["label"] for x in self.loads}
        self.base = doc.get("base_design")
        self.cells = {(c["load"], c["design"]): c for c in doc.get("cells") or []}
        self.cols = {c["design"]: c for c in doc.get("cols") or []}
        self.unit = cfg.get("length_unit")

    def ok(self, c) -> bool:
        return c is not None and c.get("skipped") is None and c.get("C") is not None

    def sigf(self) -> float:
        return self.sig / 100.0

    def zone(self, at) -> str:
        return self.m["ZONE_" + _zkey(at)] if at else self.m["ZONE_CM"]

    def mode(self, name) -> str:
        return self.m[f"MODE_{name if name in ('bend', 'twist', 'dent') else 'none'}"]

    def sentence(self, rule, res) -> dict:
        code = res["code"]
        slots = res.get("slots") or {}
        need = set(SLOTS[code])
        if set(slots) != need:
            raise EslError("CONFIG_INVALID", f"narrate {rule['id']}/{code}: 자리 {sorted(slots)} ≠ {sorted(need)}")
        text = fill(self.m, code, **slots)
        for add_code, add_slots in res.get("add") or ():
            if set(add_slots) != set(SLOTS[add_code]):
                raise EslError("CONFIG_INVALID", f"narrate {add_code}: 자리 {sorted(add_slots)}")
            text += fill(self.m, add_code, **add_slots)
        lvl = res.get("level") or rule["level"]
        return {"id": rule["id"], "level": lvl, "code": code, "text": text,
                "refs": {"cells": [list(x) for x in res.get("cells") or []], "pairs": list(res.get("pairs") or [])}}


def _zkey(at) -> str:
    z = at.get("zone") if isinstance(at, dict) else None
    if isinstance(z, str) and z.startswith("ZONE_"):
        return z[5:]
    from esl.library import pattern
    return pattern.zone(at["xi"], at["eta"])


def _dkey(shift) -> str:
    from esl.library import pattern
    return pattern.direction(shift[0], shift[1])


# ---------------------------------------------------------------- 판정 함수 (규칙 표 when 열 — 순수)
def w_scope(v):
    nd = len(v.designs)
    if nd >= 2:
        return {"code": "SCOPE", "slots": {"n_loads": len(v.loads), "n_designs": nd, "base": v.dlab.get(v.base, "")}}
    return {"code": "SCOPE_1D", "slots": {"n_loads": len(v.loads), "base": v.dlab.get(v.base, "")}}


def w_mem(v):
    """메모리가 모자라 풀지 않은 설계안(칸 skipped XC_MEMORY)이 있으면 그 수·이름 — 비운 열을 문장으로 알림."""
    ds = [d for d in v.order if any((c.get("skipped") or {}).get("code") == "XC_MEMORY"
                                    for (k, dd), c in v.cells.items() if dd == d)]
    if not ds:
        return None
    lab = [v.dlab[d] for d in ds]
    return {"code": "SKIP_MEMORY", "slots": {"n": len(ds), "names": v.m["LIST_SEP"].join(lab)}}


def w_src(v):
    """S-SRC(§6.3): 문서에 source_compare 가 있으면(출처 ≥ 2 계산) 그 판정 문장 — 글자 = ``src_sentence``(색인과 같은 함수)."""
    sc = v.doc.get("source_compare")
    if not sc:
        return None
    return src_result(sc, v.dlab, v.m)


def w_srcmiss(v):
    """S-SRCMISS(§5): 지그 자료 없는 하중(loads[].jig.status missing) ≥ 1 → 수·이름."""
    miss = [x["id"] for x in v.loads if (x.get("jig") or {}).get("status") == "missing"]
    if not miss:
        return None
    src = v.doc.get("source") or ""
    return {"code": "SRC_MISSING_LOADS", "slots": {"src": v.m.get(f"SRC_{src}", src), "n": len(miss),
                                                   "names": _names(v, miss),
                                                   "full": v.m.get(f"SRC_{v.cfg.get('full_source')}", "")}}


def src_result(sc: dict, dlab: dict, m: dict) -> dict | None:
    """출처 일치 판정(§6.3 — ``agree`` 결과 또는 FALLBACK) → 규칙 결과 {code, level, slots, add} | None(na)."""
    a, b = sc.get("a"), sc.get("b")
    la, lb = m.get(f"SRC_{a}", str(a)), m.get(f"SRC_{b}", str(b))
    vd = sc.get("verdict")
    if vd == "fallback":
        return {"code": "SRC_FALLBACK", "level": "warn", "slots": {"src": la, "eff": lb, "why": sc.get("why") or ""}}
    code, lvl = SRC_VERDICT_CODES.get(vd, (None, None))
    if lvl is None:
        return None
    if vd == "same" and not sc.get("best_a"):            # 둘 다 "비슷"(같은 판정) — 유리한 설계안 없음
        code, slots = "SRC_AGREE_SAME", {"a": la, "b": lb}
    elif vd == "same":
        slots = {"a": la, "b": lb, "design": dlab.get(sc["best_a"], str(sc["best_a"]))}
    elif vd == "partial":
        one = sc.get("best_a") or sc.get("best_b")
        x, y = (la, lb) if sc.get("best_a") else (lb, la)
        slots = {"a": x, "b": y, "design": dlab.get(one, str(one))}
    else:
        slots = {"a": la, "b": lb, "design_a": dlab.get(sc.get("best_a"), "–") if sc.get("best_a") else "–",
                 "design_b": dlab.get(sc.get("best_b"), "–") if sc.get("best_b") else "–"}
    add = [("ADD_SRC_ROWS", {"n": int(sc["rows_n"])})] if int(sc.get("rows_n") or 0) > 0 else []
    return {"code": code, "level": lvl, "slots": slots, "add": add}


def src_sentence(sc: dict | None, designs, messages: dict) -> dict | None:
    """색인 ``sentence``(§6.1·§6.3): S-SRC 문장 객체 — ``build`` 가 문서 안에 넣는 것과 같은 함수·같은 글자. 없음 = None."""
    if not sc:
        return None
    res = src_result(sc, {d["id"]: d["label"] for d in designs or []}, messages)
    if res is None:
        return None
    rule = next(r for r in RULES if r["id"] == "S-SRC")
    return _View({"designs": designs or []}, messages, {"sig_pct": 0.0}).sentence(rule, res)


def best_design(doc: dict, sig_pct: float) -> str | None:
    """§LA2 4.2 "가장 유리한 설계안": C_worst 최소 · 2위와 차이 < sig 면 None("비슷") · 열 엇갈림이면 None. 설계안 < 2 = None."""
    v = _View(doc, {}, {"sig_pct": sig_pct})
    cs = _ranked_cols(v)
    if len(v.designs) < 2 or len(cs) < 2:
        return None
    b, s2 = cs[0], cs[1]
    if _col_split(v, b) or not b["C_worst"] or s2["C_worst"] / b["C_worst"] - 1.0 < v.sigf():
        return None
    return b["design"]


def _row_margin_ok(v, r) -> bool:
    m_ = _margin(v, r)
    return m_ is not None and m_ >= v.sigf()


def agree(doc_a: dict, doc_b: dict, sig_pct: float) -> dict:
    """출처 일치 판정(§6.3 표 — 순수): a·b = 두 출처 문서(같은 설계안·하중 id). 반환 {a, b, verdict, best_a, best_b, rows_n,
    rows_flip[{load, best_a, best_b}]}. 경계: 정확히 sig = "유리"(≤ −sig)·"비슷 아님"(2위 차이 ≥ sig) 쪽."""
    va, vb = _View(doc_a, {}, {"sig_pct": sig_pct}), _View(doc_b, {}, {"sig_pct": sig_pct})
    out = {"a": doc_a.get("source"), "b": doc_b.get("source"), "verdict": "na", "best_a": None, "best_b": None,
           "rows_n": 0, "rows_flip": []}
    if len(va.designs) < 2 or not _ranked_cols(va) or not _ranked_cols(vb):
        return out
    ba, bb = best_design(doc_a, sig_pct), best_design(doc_b, sig_pct)
    out.update(best_a=ba, best_b=bb)
    s = va.sigf()
    opp = False                                    # 같은 설계안을 한쪽은 유리(≤ −sig) 다른 쪽은 불리(≥ +sig)
    for d in va.order:
        ra, rb = (va.cols.get(d) or {}).get("rel_C_worst"), (vb.cols.get(d) or {}).get("rel_C_worst")
        if ra is not None and rb is not None and ((ra <= -s and rb >= s) or (ra >= s and rb <= -s)):
            opp = True
    if (ba and bb and ba != bb) or opp:
        out["verdict"] = "diff"
    elif ba == bb:
        out["verdict"] = "same"
    else:
        out["verdict"] = "partial"
    rb_ = {r["load"]: r for r in vb.doc.get("rows") or []}
    for r in va.doc.get("rows") or []:
        q = rb_.get(r["load"])
        if q is None or not r.get("best") or not q.get("best") or r["best"] == q["best"]:
            continue
        if _row_margin_ok(va, r) and _row_margin_ok(vb, q):
            out["rows_flip"].append({"load": r["load"], "best_a": r["best"], "best_b": q["best"]})
    out["rows_n"] = len(out["rows_flip"])
    return out


def _ranked_cols(v):
    cs = [v.cols[d] for d in v.order if d in v.cols and v.cols[d].get("C_worst") is not None]
    return sorted(cs, key=lambda c: (c["C_worst"], v.order.index(c["design"])))


def _col_split(v, c) -> bool:
    """§4.2 C·umax 엇갈림을 열(최악 하중 기준)에 적용: rel_C_worst ≤ −sig 인데 rel_u_worst ≥ +sig(또는 반대).
    엇갈린 설계안은 "가장 유리"·"불리" 판정을 내지 않고 S-SPLIT 한 문장으로만 말한다(같은 설계안에 모순 판정 0)."""
    rc, ru, s = c.get("rel_C_worst"), c.get("rel_u_worst"), v.sigf()
    if rc is None or ru is None:
        return False
    return (rc <= -s and ru >= s) or (rc >= s and ru <= -s)


def w_best(v):
    if len(v.designs) < 2:
        return None
    cs = _ranked_cols(v)
    if len(cs) < 2:
        return None
    b, s2 = cs[0], cs[1]
    rc = b.get("rel_C_worst")
    if b["design"] == v.base or rc is None or rc > -v.sigf() or _col_split(v, b):
        return None
    if s2["C_worst"] / b["C_worst"] - 1.0 < v.sigf():         # 2위와 비슷 → 가장 유리 판정 안 함
        return None
    wl = b["worst_load"]
    bw = v.cols.get(v.base, {}).get("worst_load")
    ref = bool(((v.cells.get((wl, b["design"])) or {}).get("jig_map") or {}).get("ref"))   # §7: 최악 하중 칸이 참고 칸
    return {"code": "BEST_REF" if ref else "BEST", "level": "warn" if ref else "good",
            "slots": {"design": v.dlab[b["design"]], "load": v.llab.get(wl, ""),
                                      "d_c": delta_text(rc, v.sig, v.m, False),
                                      "d_u": delta_text(b.get("rel_u_worst"), v.sig, v.m, True)},
            "cells": [(x, d) for x, d in ((bw, v.base), (wl, b["design"])) if x]}


def w_same(v):
    if len(v.designs) < 2:
        return None
    cs = [c for c in v.cols.values() if c["design"] != v.base and c.get("rel_C_worst") is not None]
    if not cs:
        return None
    if all(abs(c["rel_C_worst"]) < v.sigf() and abs(c.get("rel_u_worst") or 0.0) < v.sigf() for c in cs):
        return {"code": "DESIGN_SAME", "slots": {"sig": pct_of(v.sig, v.m)}}
    return None


def w_worse(v):
    best, bv = None, None
    for d in v.order:
        c = v.cols.get(d)
        if d == v.base or not c or c.get("rel_C_worst") is None or _col_split(v, c):
            continue
        r = max(c["rel_C_worst"], c.get("rel_u_worst") or -math.inf)
        if r >= v.sigf() and (bv is None or r > bv):
            best, bv = c, r
    if best is None:
        return None
    wl = best["worst_load"]
    return {"code": "WORSE", "slots": {"design": v.dlab[best["design"]], "load": v.llab.get(wl, ""),
                                       "d_c": delta_text(best["rel_C_worst"], v.sig, v.m, False),
                                       "d_u": delta_text(best.get("rel_u_worst"), v.sig, v.m, True)},
            "cells": [(wl, best["design"]), (v.cols.get(v.base, {}).get("worst_load"), v.base)]}


def w_own(v):
    """낙하 그대로(§4.3): |rel_u| 최대 씬 1개. 같은 두 설계안의 다른 씬이 반대 방향(±sig 넘음)이면 숨기지 않고 엇갈림 한 문장
    (OWN_MIXED — 가장 작아진 씬 · 가장 커진 씬)."""
    rows = [r for r in v.doc.get("own") or [] if r.get("rel_u") is not None]
    if not rows:
        return None
    r = max(rows, key=lambda x: abs(x["rel_u"]))          # 동률 = 앞
    a, b = r["a"], r["b"]
    s = v.sigf()
    same = [x for x in rows if x["a"] == a and x["b"] == b]
    lo = min(same, key=lambda x: x["rel_u"])
    hi = max(same, key=lambda x: x["rel_u"])
    if lo["rel_u"] <= -s and hi["rel_u"] >= s:
        return {"code": "OWN_MIXED", "level": "warn",
                "slots": {"design_a": v.dlab[a], "design_b": v.dlab[b], "scene_a": lo["label"],
                          "pct_a": pct_text(lo["rel_u"], v.m), "scene_b": hi["label"], "pct_b": pct_text(hi["rel_u"], v.m)},
                "cells": [(c["load"], c["design"]) for x in (lo, hi) for c in x["cells"] if c["design"] in (a, b)]}
    if r["rel_u"] <= -s:
        code, lvl, pct = "OWN_BETTER", "good", pct_text(r["rel_u"], v.m)
    elif r["rel_u"] >= s:
        code, lvl, pct = "OWN_WORSE", "warn", pct_text(r["rel_u"], v.m)
    else:
        code, lvl, pct = "OWN_SAME", "info", pct_of(v.sig, v.m)
    return {"code": code, "level": lvl, "slots": {"scene": r["label"], "design_a": v.dlab[a], "design_b": v.dlab[b],
                                                  "pct": pct},
            "cells": [(c["load"], c["design"]) for c in r["cells"] if c["design"] in (a, b)]}


def _margin(v, row):
    o = row.get("order") or []
    if len(o) < 2:
        return None
    c1, c2 = v.cells[(row["load"], o[0])], v.cells[(row["load"], o[1])]
    return c2["C"] / c1["C"] - 1.0 if c1["C"] else None


def w_flip(v):
    if len(v.designs) < 2:
        return None
    rows = [(r, _margin(v, r)) for r in v.doc.get("rows") or []]
    rows = [(r, m) for r, m in rows if m is not None and m >= v.sigf()]
    best, bm = None, None
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            ra, rb = rows[i][0], rows[j][0]
            if ra["best"] != rb["best"]:
                m = min(rows[i][1], rows[j][1])
                if bm is None or m > bm:
                    best, bm = (ra, rb), m
    if best is None:
        return None
    ra, rb = best
    return {"code": "RANK_FLIP", "slots": {"load_a": v.llab[ra["load"]], "design_a": v.dlab[ra["best"]],
                                           "load_b": v.llab[rb["load"]], "design_b": v.dlab[rb["best"]]},
            "cells": [(ra["load"], ra["best"]), (rb["load"], rb["best"])]}


def w_split(v):
    """C·umax 엇갈림(§4.2): 먼저 열(최악 하중 기준 — BEST·WORSE 와 같은 눈)에서, 없으면 칸에서. 차이 합이 가장 큰 1개."""
    s = v.sigf()
    best, bv = None, None
    for d in v.order:
        c = v.cols.get(d)
        if d == v.base or not c or not _col_split(v, c):
            continue
        x = abs(c["rel_C_worst"]) + abs(c["rel_u_worst"])
        if bv is None or x > bv:
            best, bv = c, x
    if best is not None:
        wl, wu = best["worst_load"], best.get("worst_load_u")
        bc = v.cols.get(v.base) or {}
        cells = [(wl, best["design"]), (bc.get("worst_load"), v.base)]
        cells += [x for x in ((wu, best["design"]), (bc.get("worst_load_u"), v.base)) if x not in cells]
        return {"code": "C_U_SPLIT_WORST",
                "slots": {"design": v.dlab[best["design"]], "load": v.llab.get(wl, ""),
                          "d_c": delta_text(best["rel_C_worst"], v.sig, v.m, False),
                          "d_u": delta_text(best["rel_u_worst"], v.sig, v.m, True)},
                "cells": [x for x in cells if x[0]]}
    for k in v.lid:
        for d in v.order:
            c = v.cells.get((k, d))
            if not v.ok(c) or c.get("rel_C") is None or c.get("rel_u") is None:
                continue
            rc, ru = c["rel_C"], c["rel_u"]
            if (rc <= -s and ru >= s) or (rc >= s and ru <= -s):
                x = abs(rc) + abs(ru)
                if bv is None or x > bv:
                    best, bv = c, x
    if best is None:
        return None
    return {"code": "C_U_SPLIT", "slots": {"design": v.dlab[best["design"]], "load": v.llab[best["load"]],
                                           "zone": v.zone(best.get("umax_at")),
                                           "d_c": delta_text(best["rel_C"], v.sig, v.m, False),
                                           "d_u": delta_text(best["rel_u"], v.sig, v.m, True)},
            "cells": [(best["load"], best["design"]), (best["load"], v.base)]}


def w_wload(v):
    d = v.base
    cs = [v.cells[(k, d)] for k in v.lid if v.ok(v.cells.get((k, d)))]
    if not cs:
        return None
    order = sorted(cs, key=lambda c: (-c["umax"], v.lid.index(c["load"])))
    w = order[0]
    mode = v.mode((w.get("mode") or {}).get("name"))
    slots = {"load": v.llab[w["load"]], "umax": len_text(w["umax"], v.unit, v.m), "zone": v.zone(w.get("umax_at")),
             "mode": mode}
    code = "WORST_LOAD"
    cells = [(w["load"], d)]
    if len(order) > 1 and w["umax"] > 0 and 1.0 - order[1]["umax"] / w["umax"] < v.sigf():
        code = "WORST_LOAD_TIE"
        slots["load2"] = v.llab[order[1]["load"]]
        cells.append((order[1]["load"], d))
    add = []
    wc = (v.cols.get(d) or {}).get("worst_load")
    if wc and wc != w["load"]:
        add.append(("ADD_WORST_C", {"load_c": v.llab[wc]}))
        cells.append((wc, d))
    return {"code": code, "slots": slots, "add": add, "cells": cells}


def _mode_up(ma, mb, dmin):
    """b − a 비율 차가 가장 큰 성분(≥ dmin) → (성분, 늘어난 쪽 'a'|'b') | None."""
    best, bv, side = None, None, None
    for x in ("bend", "twist", "dent"):
        if ma.get(x) is None or mb.get(x) is None:
            continue
        dlt = float(mb[x]) - float(ma[x])
        if abs(dlt) >= float(dmin) and (bv is None or abs(dlt) > bv):
            best, bv, side = x, abs(dlt), ("b" if dlt > 0 else "a")
    return None if best is None else (best, side)


def w_pair(v):
    ps = [p for p in v.doc.get("pairs_load") or [] if p.get("cos") is not None]
    if len(v.loads) < 2 or not ps:
        return None
    p = min(ps, key=lambda x: x["cos"])                    # 동률 = 앞
    vp = (p.get("verdict") or {}).get("pattern") or "diff"
    vm = (p.get("verdict") or {}).get("mode")
    a, b = p["a"], p["b"]
    slots = {"a": v.llab[a], "b": v.llab[b], "cos": num2(p["cos"])}
    if vm is None or p.get("mac") is None:
        code = f"PAIR_{vp}_none"
        why = None                          # 뺀 까닭 = 기준 설계안 칸의 비운 사유(크기 다름 · 메모리), 그 밖 = 일반 문구
        for k in (a, b):
            sk = ((v.cells.get((k, v.base)) or {}).get("skipped") or {}).get("code")
            if sk in PAIR_WHY_CODES:
                why = sk
                break
        slots["why"] = v.m[f"PAIR_WHY_{why}" if why else "PAIR_WHY_OTHER"]
    else:
        code = f"PAIR_{vp}_{vm}"
        slots["mac"] = num2(p["mac"])
    add = []
    ca, cb = p.get("conc_a"), p.get("conc_b")
    if ca is not None and cb is not None and abs(cb - ca) >= float(v.cfg["conc_delta_min"]):
        who, cen = (b, p.get("center_b")) if cb > ca else (a, p.get("center_a"))
        if cen is not None:
            add.append(("ADD_CONC", {"b": v.llab[who], "zone": v.zone({"xi": cen[0], "eta": cen[1]})}))
    sh = p.get("shift")
    if sh is not None and math.hypot(sh[0], sh[1]) >= float(v.cfg["center_shift_min"]):
        add.append(("ADD_SHIFT", {"dir": v.m["DIR_" + _dkey(sh)]}))
    if p.get("mac") is not None:
        cA, cB = v.cells.get((a, v.base)) or {}, v.cells.get((b, v.base)) or {}
        mu = _mode_up(cA.get("mode") or {}, cB.get("mode") or {}, v.cfg["mode_delta_min"])
        if mu is not None:
            add.append(("ADD_MODE", {"b": v.llab[b if mu[1] == "b" else a], "mode": v.mode(mu[0])}))
    n_same = sum(1 for x in ps if (x.get("verdict") or {}).get("pattern") == "same")
    if n_same and vp != "same":
        add.append(("ADD_SAME_N", {"n_same": n_same}))
    return {"code": code, "slots": slots, "add": add, "cells": [(a, v.base), (b, v.base)],
            "pairs": [{"kind": "load", "a": a, "b": b}]}


def w_dmode(v):
    if len(v.designs) < 2:
        return None
    wl = (v.cols.get(v.base) or {}).get("worst_load")
    if not wl:
        return None
    ps = [p for p in v.doc.get("pairs_design") or []
          if p["load"] == wl and p.get("mac") is not None and p["mac"] < float(v.cfg["mac_same"])]
    if not ps:
        return None
    p = min(ps, key=lambda x: x["mac"])
    a, b = p["a"], p["b"]
    add = []
    ca, cb = v.cells.get((wl, a)) or {}, v.cells.get((wl, b)) or {}
    mu = _mode_up(ca.get("mode") or {}, cb.get("mode") or {}, v.cfg["mode_delta_min"])
    if mu is not None:
        add.append(("ADD_MODE", {"b": v.dlab[b if mu[1] == "b" else a], "mode": v.mode(mu[0])}))
    if p.get("umax_shift") is not None and p["umax_shift"] >= float(v.cfg["center_shift_min"]) and cb.get("umax_at"):
        add.append(("ADD_UMOVE", {"zone": v.zone(cb["umax_at"])}))
    return {"code": "DESIGN_MODE_CHANGED", "slots": {"load": v.llab[wl], "a": v.dlab[a], "b": v.dlab[b],
                                                     "mac": num2(p["mac"])},
            "add": add, "cells": [(wl, a), (wl, b)], "pairs": [{"kind": "design", "load": wl, "a": a, "b": b}]}


def w_group(v):
    if len(v.loads) < 3:
        return None
    cl = [x.get("cluster") for x in v.loads if x.get("cluster") is not None]
    if not cl:
        return None
    sizes: dict = {}
    for c in cl:
        sizes[c] = sizes.get(c, 0) + 1
    big = sorted(sizes, key=lambda c: (-sizes[c], c))[0]
    kinds: dict = {}
    for x in v.loads:
        if x.get("cluster") == big:
            k = str(x.get("drop_class") or "?")
            kinds[k] = kinds.get(k, 0) + 1
    kind = sorted(kinds, key=lambda k: (-kinds[k], k))[0]
    return {"code": "GROUPS", "slots": {"n_groups": len(sizes), "kind": v.m.get(f"DROP_{kind}", kind)}}


def _names(v, ids) -> str:
    lab = [v.llab[i] for i in ids]
    return v.m["LIST_SEP"].join(lab[:3]) + (" …" if len(lab) > 3 else "")


def w_trust(v):
    bad = [x["id"] for x in v.loads if x.get("verdict") != "PASS"]
    if bad:
        return {"code": "TRUST_VERDICT", "slots": {"n": len(bad), "names": _names(v, bad)},
                "cells": [(i, v.base) for i in bad]}
    lim = float(v.cfg["transfer_far_warn"])
    warn = []
    for k in v.lid:
        for d in v.order:
            c = v.cells.get((k, d)) or {}
            t = c.get("transfer") or {}
            if t and ((t.get("far_frac") or 0.0) > lim or t.get("warnings") or t.get("support") == "fallback"):
                if k not in warn:
                    warn.append(k)
    for w in v.doc.get("warnings") or []:
        if isinstance(w, dict) and w.get("code") in TRUST_WARN_CODES and w.get("load") in v.llab \
                and w["load"] not in warn:
            warn.append(w["load"])
    for x in v.loads:                                     # v0.25.4: Case 지그 진단 경고(loads[].jig.warnings)
        if set((x.get("jig") or {}).get("warnings") or ()) & set(TRUST_JIG_CODES) and x["id"] not in warn:
            warn.append(x["id"])
    refs = [c for c in v.cells.values() if (c.get("jig_map") or {}).get("ref") and v.ok(c)]
    if refs:                                              # v0.25.4 §7: 참고 칸(체결부 강제 부여) — 수 · 가장 먼 강제 거리
        dd = [float(c["jig_map"]["dist_max_mm"]) for c in refs if c["jig_map"].get("dist_max_mm") is not None]
        return {"code": "TRUST_JIG_MAP", "slots": {"n": len(refs),
                                                   "dist": len_text(max(dd), "mm", v.m) if dd else "–"},
                "cells": [(c["load"], c["design"]) for c in refs]}
    if warn:
        return {"code": "TRUST_TRANSFER", "slots": {"n": len(warn), "names": _names(v, warn)}}
    return None


def w_cut(v):
    cut = v.doc.get("cut") or {}
    if cut.get("loads"):
        return {"code": "CUT_LOADS", "slots": {"n_kept": len(v.loads), "n_cut": len(cut["loads"])}}
    if cut.get("designs"):
        return {"code": "CUT_DESIGNS", "slots": {"n_kept": len(v.designs), "n_cut": len(cut["designs"])}}
    nb = sum(1 for c in v.cells.values() if (c.get("skipped") or {}).get("code") == "XC_JIG_BUDGET")
    if nb:                                                # v0.25.4 §9.3: 분해 예산으로 비운 칸
        return {"code": "CUT_JIG_BUDGET", "slots": {"n": nb}}
    n = sum(1 for c in v.cells.values() if (c.get("skipped") or {}).get("code") == "XC_SIZE_MISMATCH")
    if n:
        return {"code": "SKIP_SIZE", "slots": {"n": n}}
    return None


def w_limit(v):
    """한계(항상). 한 설계안에 버전이 여럿 묶였으면(메시가 같음 — 두께만 다른 버전 포함) 그 설계안·버전을 덧붙인다."""
    add = []
    if any(((c.get("jig") or {}).get("via")) == "grid" for c in v.cells.values()):   # v0.25.4 §7: 격자로 옮겨 붙인 칸
        add.append(("ADD_LIMIT_GRID", {}))
    for d in v.designs:
        vs = [str(x) for x in d.get("versions") or []]
        if len(vs) > 1:
            add.append(("ADD_LIMIT_MERGED", {"design": d["label"], "versions": v.m["LIST_SEP"].join(vs)}))
            break
    return {"code": v.cfg.get("limit_code") or "LIMIT_FULL", "slots": {}, "add": add}
