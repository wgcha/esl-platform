#!/usr/bin/env python3
"""같은 환경에서 기준(기본 origin/main)과 현재 작업 트리를 각각 실행해 산출물을 비교한다(옛 결과 동일 확인 — AGENTS.md "작업 절차").

저장된 바이트 기록(골든)은 압축·수치 라이브러리 판에 따라 바이트가 달라 다른 컴퓨터에서 실패한다. 여기서는 기록 대신 두 코드를 지금 이
환경에서 돌려 파일끼리 비교하므로 남는 차이는 코드 차이다.

- 세계 = 저장소 골든 도구가 만드는 합성 스터디·Case(CASES 표). 기준 쪽은 기준 커밋의 도구, 현재 쪽은 현재 트리의 도구로 만든다.
- 기준 코드 = 임시 git worktree(끝나면 이 스크립트가 만든 것만 제거). 사례·쪽마다 새 파이썬 프로세스.
- npz·npy = 배열 이름·형·모양·내용, json = 값(시각·소요 시간 등 RULES 표의 키는 값만 빼고 있는지·null 인지는 비교), 글 파일 = 폴더 경로·시각을 바꾼 글자, 그 밖 = 바이트.
- 의도한 차이는 ``--expect <glob>``(또는 새 키만 ``--allow-new-keys``)로만 받고, 받은 차이도 출력에 적는다.

사용: python scripts/compare_runs.py [--base <ref>] [--area doe,case,graph,library,mesh,verify,io,view3d] [--case cmp_grid] [--jobs 3]
      (--area·--case 는 개발 중 확인용 — PR 판정에는 전체 실행)
      [--expect 'doe/*/post/result.json#summary.umax'] [--allow-new-keys] [--list]
종료코드: 0 = 같음, 1 = 다름, 2 = 실행 실패(산출물이 비었거나 한쪽이라도 실행하지 못함 — "같음"으로 보지 않는다).
"""
from __future__ import annotations

import argparse
import fnmatch
import importlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXIT_SAME, EXIT_DIFF, EXIT_FAILED = 0, 1, 2
SIDES = ("base", "work")                   # 글자 수가 같아야 한다 — 경로 길이가 산출물 크기에 섞이지 않게


# ---------------------------------------------------------------- 사례 표
@dataclass(frozen=True)
class Case:
    area: str
    name: str
    folder: str                            # 골든 도구 폴더(저장소 기준)
    module: str
    how: str                               # _RUNNERS 키
    arg: str = ""


G = "tests/doe/golden_"
CASES = (
    # 스터디(강성 스터디 ①③④) — 같은 세계가 여러 골든에 겹치므로 세계마다 한 번만
    Case("doe", "same_lt", G + "v0251_c1", "golden_vl", "compute"),
    Case("doe", "same_all6", G + "v0251_c1", "golden_vl", "compute"),
    Case("doe", "step_old", G + "v0251_c1", "golden_vl", "compute"),
    Case("doe", "cmp_lt", G + "v0251_c1", "golden_vl", "compute"),
    Case("doe", "cmp_norank", G + "v0248_c1", "golden_jg", "compute"),
    Case("doe", "cmp_grid", G + "v0254_c1", "golden_jgx", "compute"),
    Case("doe", "cmp_grid_force", G + "v0254_c1", "golden_jgx", "compute"),
    Case("doe", "cmp_grid_force_2g", G + "v0254_c1", "golden_jgx", "compute"),
    Case("doe", "step_grid_force", G + "v0254_c1", "golden_jgx", "compute"),
    Case("doe", "sel_case_jig", G + "v0250_c1", "golden_vb", "compute"),
    Case("doe", "sel_step_jig", G + "v0250_c1", "golden_vb", "compute"),
    Case("doe", "sel_step_jig_pu", G + "v0250_c1", "golden_vb", "compute"),
    Case("doe", "elems_legacy", G + "v0247_c1", "golden", "compute_plain"),
    Case("doe", "elems_rules", G + "v0247_c1", "golden", "compute_plain"),
    # Case 파이프라인(extract → … → report)
    Case("case", "pipe_auto", G + "v0252_c1", "golden_tm", "pipe"),
    Case("case", "pipe_cand", G + "v0252_c1", "golden_tm", "pipe", "CAND_FRAME"),
    Case("case", "vt_bf", "tests/pipeline", "vt_golden", "build_case", "bf"),
    Case("case", "vt_plain", "tests/pipeline", "vt_golden", "build_case", "plain"),
    Case("case", "vt_never", "tests/pipeline", "vt_golden", "build_case", "never"),
    Case("case", "vt_stress", "tests/pipeline", "vt_golden", "build_case", "stress"),
    Case("case", "vt_jig", "tests/pipeline", "vt_golden", "build_case", "jig"),
    # 라이브러리 종합분석·버전 비교·하중 × 설계안 비교
    Case("library", "analysis", "tests/library/golden", "v0252_digest", "digest"),
    Case("library", "xcompare", "tests/library/golden", "v0253_xc_digest", "values"),
    # H5 비드 그래프 스터디(선택 준비·변수 행렬)
    Case("graph", "graph_legacy", G + "v0247_c1", "golden", "compute_plain"),
    Case("graph", "graph_rules", G + "v0247_c1", "golden", "compute_plain"),
    # 비드 그래프 패키지의 기저·표(D·W·DF·W1)와 메시 모핑 기저
    Case("graph", "package_bases", G + "v0249_c1", "golden_pu", "call", "package_bases"),
    Case("graph", "morph_bases", G + "v0250_c1", "golden_vb", "call", "morph_shas"),
    # 재낙하 노드 좌표 패치(vd_patch 단계)
    Case("verify", "vd_patch", "tests/verify", "test_vd_patch", "vd_patch"),
    # CAD → 메시(④ 형상 비교 c4·③ 스터디 c3 설정), 메시에서 비드 고르기(기저·판정)
    Case("mesh", "cad_c4", "tests/geom", "test_defeature", "cad_mesh", "c4"),
    Case("mesh", "cad_c3", "tests/geom", "test_defeature", "cad_mesh", "c3"),
    Case("mesh", "select_basis", "tests/mesh", "test_features", "select_basis"),
    # h3d 추출 TCL(가짜 HyperView 로 전체·경계력·덤프 경로)
    Case("io", "tcl", "tests/io", "test_tcl_bforce_only", "tcl"),
    # 3D 자료 만들기(서버 API 가 부르는 함수 — API 응답 자체는 backend/tests/test_view3d_src_api.py)
    Case("view3d", "build_view", "tests", "test_view3d_golden", "build_view"),
)
AREAS = tuple(dict.fromkeys(c.area for c in CASES))


# ---------------------------------------------------------------- 비교에서 빼는 것(이 표 한 곳)
@dataclass(frozen=True)
class Rule:
    kind: str                              # file(파일 내용) · key(json 키의 값 — 있는지·null 인지·안쪽 키는 비교) · npz(배열 일부) · text(글자 바꾸기)
    match: str                             # file·key·npz = glob, text = 정규식
    reason: str
    where: str = "*"                       # 적용 파일 glob(<영역>/<사례>/<상대 경로>)
    repl: str = ""                         # text: 바꿀 글자
    keep: int | None = None                # npz: 앞에서 남길 원소 수


STAMP = r"\d{8}T\d{6}(?:_\d+)?Z?"               # 이름에 쓰는 실행 시각(20261223T130020_002931Z)
_SEC = "소요 시간(실행마다 다름)"
_MEM = "실행 때 메모리 상태"
RULES = (
    Rule("file", "*.log", "실행 기록 — 시각·소요 시간·프로세스 번호가 줄마다 들어감"),
    Rule("file", "*.lock", "잠금 파일 — 내용 없음"),
    Rule("text", r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?",
         "실행 시각(created_at·started_at·at 등 값, 내보내기 머리말, STEP 파일 머리) — 시각이라는 꼴은 비교함", repl="<시각>"),
    Rule("text", STAMP, "백업 폴더 이름의 실행 시각", repl="<시각>"),
    Rule("key", "mtime", "입력 파일을 쓴 시각"),
    Rule("key", "input_mtime", "입력 파일을 쓴 시각", where="io/*/done.json"),
    Rule("text", r"\besl_(page|win)_\d+_\d+_", "TCL 창 이름의 프로세스 번호·시각", where="io/*/done.json", repl=r"esl_\1_<번호>_"),
    Rule("key", "seconds", _SEC),
    Rule("key", "seconds_*", _SEC),
    Rule("key", "*_seconds", _SEC),
    Rule("key", "elapsed_s", _SEC),
    Rule("key", "assembly_s", _SEC),
    Rule("key", "tocsr_s", _SEC),
    Rule("key", "factor_s", _SEC),
    Rule("key", "solve_s", _SEC),
    Rule("key", "eval_s", _SEC),
    Rule("key", "rss_peak_mb", _MEM),
    Rule("key", "mem_avail_mb", _MEM),
    Rule("key", "mem_avail", _MEM),
    Rule("key", "input_sha256", "격자 지그 스터디는 Case 폴더 경로가 해시 재료에 들어감(prep/jig_grid.json 의 source) — 다른 스터디의 값은 비교함",
         where="doe/*_grid*/done.json"),
    Rule("npz", "*_meta", "가상일 전달 캐시의 셋째 값 = 소요 시간(앞 둘 = 최대 거리·보조 풀이 수는 비교함)", where="*/transfer.npz", keep=2),
    Rule("text", r'(?<=", )(\d+, )\d{19}(?=\])', "이웃 부품 표면 캐시 열쇠의 덱 쓴 시각(나노초)", where="*/jig_surf.npz", repl=r"\1<쓴 시각>"),
    Rule("text", r'(?<="seconds": )[0-9.e+-]+', _SEC, where="*/jig_surf.npz", repl="<초>"),
)


# ---------------------------------------------------------------- 비교
@dataclass
class Diff:
    file: str                              # <영역>/<사례>/<상대 경로>
    where: str                             # json 키 경로·배열 이름("" = 파일 전체)
    kind: str                              # value · new_key · missing_key · key_order · array · bytes · text · missing_file · extra_file
    detail: str
    allowed: str = ""                      # 받은 근거(--expect 패턴 · --allow-new-keys)

    @property
    def id(self) -> str:
        return f"{self.file}#{self.where}" if self.where else self.file


@dataclass
class Result:
    diffs: list = field(default_factory=list)
    compared: int = 0
    bytes: int = 0
    dropped: Counter = field(default_factory=Counter)


class Comparer:
    """두 산출물 폴더 비교. subst = 쪽마다 [(경로, 자리표)] — 글 파일·json 문자열의 폴더 경로를 같은 글자로 바꾼다."""

    def __init__(self, prefix="", rules=RULES, subst=((), ())):
        self.prefix = prefix
        self.rules = rules
        self.subst = subst
        self.res = Result()

    # ---- 규칙
    def _rules(self, kind, rel):
        return [r for r in self.rules if r.kind == kind and fnmatch.fnmatchcase(self.prefix + rel, r.where)]

    def _file_rule(self, rel):
        return next((r for r in self._rules("file", rel) if fnmatch.fnmatchcase(rel, r.match)), None)

    def _paths(self, s: str, side: int) -> str:
        for path, name in self.subst[side]:
            s = s.replace(path, name)
        return s

    def _text(self, s: str, side: int, rel: str) -> str:
        s = self._paths(s, side)
        for r in self._rules("text", rel):
            s, n = re.subn(r.match, r.repl, s)
            if n and side == 0:
                self.res.dropped[r] += n
        return s

    def add(self, rel, where, kind, detail):
        self.res.diffs.append(Diff(self.prefix + rel, where, kind, detail))

    # ---- 폴더
    def tree(self, a: str, b: str) -> Result:
        fa, fb = _files(a), _files(b)
        for rel in sorted(set(fa) | set(fb)):
            r = self._file_rule(rel)
            if rel not in fb:
                self.add(rel, "", "missing_file", "기준에 있던 파일이 없음")
            elif rel not in fa:
                self.add(rel, "", "extra_file", "기준에 없던 파일")
            elif r is not None:
                self.res.dropped[r] += 1
            else:
                self.res.compared += 1
                self.res.bytes += os.path.getsize(fa[rel])
                self.file(rel, fa[rel], fb[rel])
        return self.res

    def file(self, rel, pa, pb):
        ba, bb = _bytes(pa), _bytes(pb)
        if ba == bb:
            return
        n0 = len(self.res.diffs)
        ext = os.path.splitext(rel)[1].lower()
        if ext in (".npz", ".npy"):
            self.arrays(rel, pa, pb)
            return
        try:
            ta, tb = ba.decode("utf-8"), bb.decode("utf-8")
        except UnicodeDecodeError:
            self.add(rel, "", "bytes", f"바이트가 다름({len(ba)} → {len(bb)} B)")
            return
        if ext == ".json":
            try:
                ja, jb = json.loads(ta), json.loads(tb)
            except ValueError:
                pass                       # 깨진 json 은 글자로 비교
            else:
                self.json(rel, "", ja, jb)
                if len(self.res.diffs) == n0 and _layout(ta) != _layout(tb):
                    self.add(rel, "", "text", "값은 같지만 들여쓰기·줄바꿈 꼴이 다름")
                return
        ta, tb = self._text(ta, 0, rel), self._text(tb, 1, rel)
        if ta != tb:
            la, lb = ta.splitlines(), tb.splitlines()
            bad = [i for i, (x, y) in enumerate(zip(la, lb)) if x != y]
            i = bad[0] if bad else min(len(la), len(lb))
            x, y = _around(la[i] if i < len(la) else "(끝)", lb[i] if i < len(lb) else "(끝)")
            self.add(rel, "", "text", f"{len(bad) + abs(len(la) - len(lb)) or 1}줄 다름, 처음 {i + 1}번째 줄: {x!r} → {y!r}")

    # ---- json
    def json(self, rel, where, a, b):
        if isinstance(a, dict) and isinstance(b, dict):
            for k in a:
                w = f"{where}.{k}" if where else str(k)
                if k not in b:
                    self.add(rel, w, "missing_key", "기준에 있던 키가 없음")
                elif (r := self._key_rule(rel, k)) is None:
                    self.json(rel, w, a[k], b[k])
                else:
                    self.res.dropped[r] += 1
                    self._shape(rel, w, a[k], b[k])
            for k in b:
                if k not in a:
                    self.add(rel, f"{where}.{k}" if where else str(k), "new_key", f"기준에 없던 키 = {_short(b[k])}")
            if [k for k in a if k in b] != [k for k in b if k in a]:
                self.add(rel, where, "key_order", "키 순서가 다름")
        elif isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                self.add(rel, where, "value", f"목록 길이 {len(a)} → {len(b)}")
            for i, (x, y) in enumerate(zip(a, b)):
                self.json(rel, f"{where}.{i}" if where else str(i), x, y)
        else:
            if isinstance(a, str) and isinstance(b, str):
                a, b = self._text(a, 0, rel), self._text(b, 1, rel)
            if type(a) is not type(b) or repr(a) != repr(b):     # repr: nan = nan, 1 ≠ 1.0, 0.0 ≠ -0.0
                self.add(rel, where, "value", f"{_short(a)} → {_short(b)}")

    def _key_rule(self, rel, k):
        return next((r for r in self._rules("key", rel) if fnmatch.fnmatchcase(k, r.match)), None)

    def _shape(self, rel, where, a, b):
        """값을 빼는 키: 숫자·글자 값은 보지 않되 종류(숫자·글자·null …)와 안쪽 키·길이는 같아야 한다."""
        if isinstance(a, dict) and isinstance(b, dict):
            for k in [*a, *(k for k in b if k not in a)]:
                w = f"{where}.{k}"
                if k not in b:
                    self.add(rel, w, "missing_key", "기준에 있던 키가 없음")
                elif k not in a:
                    self.add(rel, w, "new_key", f"기준에 없던 키 = {_short(b[k])}")
                else:
                    self._shape(rel, w, a[k], b[k])
        elif isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                self.add(rel, where, "value", f"목록 길이 {len(a)} → {len(b)}")
            for i, (x, y) in enumerate(zip(a, b)):
                self._shape(rel, f"{where}.{i}", x, y)
        elif _kind(a) != _kind(b):
            self.add(rel, where, "value", f"{_short(a)} → {_short(b)}")

    # ---- 배열
    def arrays(self, rel, pa, pb):
        import numpy as np
        try:
            za, zb = _load_arrays(pa), _load_arrays(pb)
        except Exception as exc:           # noqa: BLE001 - 못 읽는 배열 파일은 다름으로
            self.add(rel, "", "bytes", f"배열 파일을 읽지 못함: {type(exc).__name__}: {exc}")
            return
        for k in za:
            if k not in zb:
                self.add(rel, k, "missing_key", "기준에 있던 배열이 없음")
        for k in zb:
            if k not in za:
                self.add(rel, k, "new_key", f"기준에 없던 배열 {zb[k].dtype}{list(zb[k].shape)}")
        for k in za:
            if k not in zb:
                continue
            x, y = za[k], zb[k]
            for r in self._rules("npz", rel):
                if fnmatch.fnmatchcase(k, r.match):
                    x, y = x[:r.keep], y[:r.keep]
                    self.res.dropped[r] += 1
            strs = x.dtype.kind == y.dtype.kind and x.dtype.kind in "US"      # 글 배열의 폭은 글 길이(시각·소요 시간 자릿수)로 정해짐
            if (x.dtype != y.dtype and not strs) or x.shape != y.shape:
                self.add(rel, k, "array", f"{x.dtype}{list(x.shape)} → {y.dtype}{list(y.shape)}")
            elif x.dtype != y.dtype or np.ascontiguousarray(x).tobytes() != np.ascontiguousarray(y).tobytes():
                if strs and [self._text(str(v), 0, rel) for v in x.ravel()] == \
                        [self._text(str(v), 1, rel) for v in y.ravel()]:
                    continue
                self.add(rel, k, "array", _array_diff(np, x, y))


def _files(root: str) -> dict:
    """상대 경로 → 실제 경로. 이름에 든 실행 시각은 나온 순서 번호로 바꿔 양쪽을 짝짓는다."""
    fs = {os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/"): os.path.join(dp, f)
          for dp, _dn, fns in os.walk(root) for f in fns}
    order = {t: i + 1 for i, t in enumerate(sorted({t for rel in fs for t in re.findall(STAMP, rel)}))}
    return {re.sub(STAMP, lambda m: f"<시각{order[m[0]]}>", rel): p for rel, p in fs.items()}


def _bytes(p: str) -> bytes:
    with open(p, "rb") as fh:
        return fh.read()


def _load_arrays(p: str) -> dict:
    import numpy as np
    z = np.load(p, allow_pickle=False)
    if isinstance(z, np.ndarray):
        return {"array": z}
    with z:
        return {k: z[k] for k in z.files}


def _array_diff(np, x, y) -> str:
    if x.dtype.kind in "fciub":
        bad = ~((x == y) | ((x != x) & (y != y)))
        n = int(bad.sum())
        if not n:
            return "값은 같지만 바이트가 다름(0 의 부호·nan 표현)"
        w = np.complex128 if x.dtype.kind == "c" else np.float64
        with np.errstate(all="ignore"):
            d = np.abs(x[bad].astype(w) - y[bad].astype(w))
            return f"{x.size}개 중 {n}개 다름, 최대 차이 {np.nanmax(d) if (d == d).any() else float('nan'):.3g}, " \
                   f"기준 최대 크기 {np.nanmax(np.abs(x.astype(w))):.3g}"
    return f"{x.size}개 중 {int((x != y).sum())}개 다름"


def _layout(s: str) -> tuple:
    """json 글의 꼴(빈칸 뺀 줄 수·들여쓰기) — 값·키와 무관한 형식 차이만 본다."""
    lines = s.split("\n")
    return len(lines), [len(x) - len(x.lstrip()) for x in lines[:50]]


def _kind(v) -> str:
    """값을 빼고 볼 때의 종류. 0 은 0.0 과 같은 숫자, nan 은 숫자가 아닌 것으로 본다."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return "number" if v == v else "nan"
    return type(v).__name__


def _short(v, n=80) -> str:
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


def _around(x: str, y: str, n=70) -> tuple[str, str]:
    i = next((k for k, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
    s = max(0, i - 20)
    return x[s:s + n], y[s:s + n]


def apply_expect(diffs, expect=(), allow_new_keys=False) -> list:
    """의도한 차이 표시. 반환 = 아무 차이와도 맞지 않은 --expect 패턴."""
    used = set()
    for d in diffs:
        for p in expect:
            if fnmatch.fnmatchcase(d.id, p) or fnmatch.fnmatchcase(d.file, p):
                d.allowed = f"--expect {p}"
                used.add(p)
                break
        if not d.allowed and allow_new_keys and d.kind == "new_key":
            d.allowed = "--allow-new-keys"
    return [p for p in expect if p not in used]


# ---------------------------------------------------------------- 실행(자식 프로세스)
def _run_compute(mod, c, out, mp):
    return mod.compute(c.name, out, mp)


def _run_compute_plain(mod, c, out, mp):
    return mod.compute(c.name, out)


def _run_pipe(mod, c, out, mp):
    return mod.run_pipe(out, getattr(mod, c.arg) if c.arg else None)


def _run_build_case(mod, c, out, mp):
    return mod.build_case(c.arg, out)


def _run_digest(mod, c, out, mp):
    return mod.digest(out)


def _run_values(mod, c, out, mp):
    v = mod.compute()                      # 파일을 쓰지 않는 도구 — 돌려준 값을 파일로 남겨 비교
    if v:
        with open(os.path.join(out, "values.json"), "w", encoding="utf-8") as fh:
            json.dump(v, fh, ensure_ascii=False, indent=1)
    return v


def _dump(out, name, v):
    with open(os.path.join(out, name), "w", encoding="utf-8") as fh:
        json.dump(v, fh, ensure_ascii=False, indent=1, default=str)


def _run_call(mod, c, out, mp):
    """파일을 쓰지 않고 이름 → 지문을 돌려주는 도구 함수(arg)."""
    v = getattr(mod, c.arg)()
    _dump(out, "values.json", v)
    return v


def _run_vd_patch(mod, c, out, mp):
    from pathlib import Path

    from esl.verify import stages
    return mod._golden_run(Path(out), stages.vd_patch)


def _run_cad_mesh(mod, c, out, mp):
    """실행마다 결과가 바뀌는 것으로 기록된 형상(mesh_nondeterministic)은 노드 수·구멍 처리 기록만 남긴다."""
    from pathlib import Path
    if not mod.mg.available()[0]:
        raise SystemExit("gmsh 없음 — CAD 메시를 비교할 수 없음")
    cfg = mod._c4() if c.arg == "c4" else mod._c3()
    loose, got = {}, {}
    for name, make in mod.STEPS.items():
        step = os.path.join(os.environ["TMPDIR"], f"{name}.step")
        make(step)
        flaky = f"{c.arg}/{name}" in mod.GOLD["mesh_nondeterministic"]
        got[name] = r = mod._mesh(step, cfg, Path(os.environ["TMPDIR"] if flaky else out) / name)
        loose[name] = {"err": r["err"], "defeature": r["defeature"], "n_nodes": (r["doc"] or {}).get("n_nodes")}
    _dump(out, "summary.json", loose)
    return got


def _run_select_basis(mod, c, out, mp):
    got = {}
    for name in mod.VARIANTS:
        r = mod.golden_values(name, mod.SKIP)
        got[name] = {**{k: r[k] for k in ("summary", "basis_npz", "basis_bin", "norm_sha", "states", "params")},
                     "summary_doc": r["D"].summary()}
    _dump(out, "values.json", got)
    return got


def _run_tcl(mod, c, out, mp):
    from pathlib import Path
    got = {}
    for name in sorted(mod.GOLD_V0241):
        d = Path(out) / name
        d.mkdir()
        _m, _ref, drv, o = mod.tm._setup(d, **mod._scenario(name))
        r = mod.tm._run(drv)
        if r.returncode:
            raise SystemExit(f"TCL {name}: {r.stderr[-400:]}")
        got[name] = sorted(os.listdir(o))
    return got


def _run_build_view(mod, c, out, mp):
    _dump(out, "pack_values.json", {name: mod._pack(name) for name in mod.CASES})
    return {name: mod._build(out, name) for name in mod.CASES}


_RUNNERS = {"call": _run_call, "vd_patch": _run_vd_patch, "cad_mesh": _run_cad_mesh, "select_basis": _run_select_basis, "tcl": _run_tcl,
            "build_view": _run_build_view, "compute": _run_compute, "compute_plain": _run_compute_plain, "pipe": _run_pipe, "build_case": _run_build_case,
            "digest": _run_digest, "values": _run_values}


def _child(tree: str, area: str, name: str, out: str) -> None:
    import pytest
    c = next(x for x in CASES if (x.area, x.name) == (area, name))
    sys.path[:0] = [os.path.join(tree, *p.split("/")) for p in
                    (c.folder, "tests/pipeline", "tests/doe", "tests/library", "packages/beadgraph/src", "")]
    for m in ("esl", "beadgraph"):         # 설치된 패키지·다른 트리가 섞이면 비교가 거짓이 된다
        f = os.path.realpath(importlib.import_module(m).__file__)
        if not f.startswith(os.path.realpath(tree) + os.sep):
            raise SystemExit(f"{m} 이 비교할 트리 밖에서 불러와짐: {f}")
    mod = importlib.import_module(c.module)
    with pytest.MonkeyPatch.context() as mp:
        got = _RUNNERS[c.how](mod, c, out, mp)
    if not got:
        raise SystemExit("도구가 아무 산출물도 돌려주지 않음")


def _env(tree: str, tmp: str) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ESL_")}
    env.update(PYTHONPATH=os.pathsep.join([os.path.join(tree, "packages", "beadgraph", "src"), tree]), TMPDIR=tmp, TEMP=tmp, TMP=tmp,
               PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):   # 스레드 수에 따라 끝자리가 달라지지 않게 + 병렬 실행
        env[k] = "1"
    return env


def run_side(side: str, tree: str, c: Case, work: str, timeout: float) -> tuple[str, float]:
    """한 사례를 한쪽 코드로 실행. 반환 (오류 글 — 빈 글 = 정상, 초)."""
    out, tmp = (os.path.join(work, side, d, c.area, c.name) for d in ("out", "tmp"))
    os.makedirs(out)
    os.makedirs(tmp)
    t0 = time.monotonic()
    log = os.path.join(work, side, f"{c.area}_{c.name}.txt")
    with open(log, "w", encoding="utf-8") as fh:
        try:
            rc = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", tree, c.area, c.name, out], cwd=tmp,
                                env=_env(tree, tmp), stdout=fh, stderr=subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            return f"{timeout:.0f}초 안에 끝나지 않음", time.monotonic() - t0
    dt = time.monotonic() - t0
    if rc:
        with open(log, encoding="utf-8", errors="replace") as fh:
            return f"종료코드 {rc}\n" + "\n".join("      " + x for x in fh.read().strip().splitlines()[-8:]), dt
    if not any(os.path.getsize(p) for p in _files(out).values()):
        return "산출물이 비어 있음", dt
    return "", dt


def compare_case(c: Case, trees: dict, work: str) -> Result:
    outs = [os.path.join(work, s, "out", c.area, c.name) for s in SIDES]
    subst = [((outs[i], "<OUT>"), (os.path.join(work, s, "tmp", c.area, c.name), "<TMP>"), (trees[s], "<TREE>"))
             for i, s in enumerate(SIDES)]
    return Comparer(f"{c.area}/{c.name}/", subst=subst).tree(*outs)


# ---------------------------------------------------------------- 기준 worktree
def _git(*args) -> str:
    r = subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def select(areas, names) -> list:
    bad = [a for a in areas if a not in AREAS] + [n for n in names if not any(fnmatch.fnmatchcase(c.name, n) for c in CASES)]
    if bad:
        raise ValueError(f"모르는 영역·사례: {', '.join(bad)} (--list 로 확인)")
    return [c for c in CASES if c.area in (areas or AREAS) and (not names or any(fnmatch.fnmatchcase(c.name, n) for n in names))]


def _split(vals) -> list:
    return [x for v in vals or [] for x in v.split(",") if x]


def report(results: dict, failed: dict, unused: list, max_show: int) -> int:
    dropped = Counter()
    n_bad = n_ok = 0
    for c, res in results.items():
        dropped.update(res.dropped)
        bad, ok = [d for d in res.diffs if not d.allowed], [d for d in res.diffs if d.allowed]
        n_bad, n_ok = n_bad + len(bad), n_ok + len(ok)
        print(f"{'다름' if bad else '같음'}  {c.area}/{c.name}: 파일 {res.compared}개 비교"
              + (f", 차이 {len(bad)}건" if bad else "") + (f", 의도한 차이 {len(ok)}건" if ok else ""))
        for tag, ds in (("  -", bad), ("  · 의도", ok)):
            for d in ds[:max_show]:
                print(f"{tag} [{d.kind}] {d.id}: {d.detail}" + (f"  ({d.allowed})" if d.allowed else ""))
            if len(ds) > max_show:
                print(f"{tag} … 그 밖 {len(ds) - max_show}건(--show 로 늘림)")
    for c, txt in failed.items():
        print(f"실패  {c.area}/{c.name}: {txt}")
    if dropped:
        print("비교에서 뺀 것(RULES 표):")
        for r, n in dropped.most_common():
            print(f"  {n:6d}회  {r.kind} {r.match}" + (f" @{r.where}" if r.where != "*" else "") + f" — {r.reason}")
    for p in unused:
        print(f"주의: --expect {p} 에 맞는 차이가 없음")
    if failed or not results:
        print(f"결과: 실행 실패 {len(failed)}건 — 같음으로 판정할 수 없음" + (f"(그 밖 차이 {n_bad}건)" if n_bad else ""))
        return EXIT_FAILED
    print("결과: " + (f"다름({n_bad}건)" if n_bad else "같음") + (f", 의도한 차이 {n_ok}건 허용" if n_ok else ""))
    return EXIT_DIFF if n_bad else EXIT_SAME


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--child"]:
        _child(*argv[1:])
        return 0
    ap = argparse.ArgumentParser(description="기준 코드와 현재 작업 트리를 같은 환경에서 실행해 산출물을 비교")
    ap.add_argument("--base", default="origin/main", help="기준 커밋·가지(기본 origin/main)")
    ap.add_argument("--area", action="append", help=f"영역(쉼표 구분: {','.join(AREAS)} — 기본 전부)")
    ap.add_argument("--case", action="append", help="사례 이름 glob(쉼표 구분)")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--expect", action="append", default=[], help="의도한 차이: <영역>/<사례>/<파일>[#키.경로] glob")
    ap.add_argument("--allow-new-keys", action="store_true", help="기준에 없던 json 키·배열을 허용(출력에는 표시)")
    ap.add_argument("--timeout", type=float, default=1200, help="사례 하나의 한도(초)")
    ap.add_argument("--show", type=int, default=20, help="사례마다 적을 차이 수")
    ap.add_argument("--keep", metavar="DIR", help="산출물을 이 새 폴더에 남김")
    ap.add_argument("--list", action="store_true", help="사례 목록만")
    a = ap.parse_args(argv)
    try:
        cases = select(_split(a.area), _split(a.case))
    except ValueError as exc:
        ap.error(str(exc))
    if not cases:
        ap.error("고른 영역에 그 사례가 없습니다(--list 로 확인)")
    if a.list:
        for c in cases:
            print(f"{c.area}/{c.name}  ({c.folder}/{c.module}.py)")
        return 0
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(EXIT_FAILED))         # finally 로 worktree 를 치우게
    if a.keep:
        if os.path.exists(a.keep):
            ap.error(f"--keep 폴더가 이미 있음: {a.keep}")
        os.makedirs(a.keep)
    work = os.path.realpath(a.keep) if a.keep else tempfile.mkdtemp(prefix="esl_cmp_")
    wt = os.path.join(work, "base", "tree")
    made = False
    t0 = time.monotonic()
    try:
        try:
            sha = _git("rev-parse", "--verify", a.base + "^{commit}")
            made = True
            _git("worktree", "add", "--detach", wt, sha)
        except RuntimeError as exc:
            print(f"결과: 실행 실패 — 기준 코드를 꺼내지 못함: {exc}")
            return EXIT_FAILED
        trees = {"base": wt, "work": ROOT}
        print(f"기준 {a.base} = {sha[:8]}, 현재 = {ROOT}(커밋 안 된 변경 포함), 사례 {len(cases)}개", flush=True)
        results, failed, errs, secs = {}, {}, {}, {}
        with ThreadPoolExecutor(max(1, a.jobs)) as ex:
            fut = {(c, s): ex.submit(run_side, s, trees[s], c, work, a.timeout) for c in cases for s in SIDES}
            for k, f in fut.items():
                errs[k], secs[k] = f.result()
        for c in cases:
            bad = [f"{'기준' if s == 'base' else '현재'} 쪽 {errs[c, s]}" for s in SIDES if errs[c, s]]
            if not bad:
                results[c] = compare_case(c, trees, work)
                if not results[c].bytes:
                    bad = ["비교한 파일이 없음"]
                    del results[c]
            if bad:
                failed[c] = "\n    ".join(bad)
        unused = apply_expect([d for r in results.values() for d in r.diffs], a.expect, a.allow_new_keys)
        rc = report(results, failed, unused, a.show)
        if len(cases) < len(CASES):
            print(f"일부 사례만 비교({len(cases)}/{len(CASES)}) — PR 판정에는 전체 실행")
        slow = max(secs, key=secs.get)
        print(f"걸린 시간 {time.monotonic() - t0:.0f}초(가장 긴 실행 {slow[0].area}/{slow[0].name} {secs[slow]:.0f}초)"
              + (f", 산출물 {work}" if a.keep else ""))
        return rc
    finally:
        if made:                           # 이 실행이 만든 worktree 만
            subprocess.run(["git", "-C", ROOT, "worktree", "remove", "--force", wt], capture_output=True)
        if not a.keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":                 # multiprocessing(spawn)이 이 파일을 다시 불러도 아무것도 실행하지 않게
    sys.exit(main())
