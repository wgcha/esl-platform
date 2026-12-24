#!/usr/bin/env python3
"""바뀐 파일에 관련된 시험만 실행한다(AGENTS.md "작업 절차").

바뀐 파일(기준 브랜치와 갈라진 뒤의 커밋 + 미커밋 + 새 파일) → 영역 표 ``tests/areas.yaml`` → pytest·vitest·확인 명령.
표의 경로에 더해, 제품 코드의 import 관계(함수 안 지연 import 포함)를 따라 자동으로 더한다:
- 바뀐 모듈을 직접·간접으로 쓰는 계산 코어 패키지(표의 packages)의 시험 폴더 전부,
- 바뀐 모듈을 직접 쓰는 서버 모듈(backend·worker)을 import 하는 시험(esl/doe/stage_*.py 는 진입점 stages.py 를 쓰는 서버 모듈도),
- 바뀐 모듈을 직접, 또는 시험 도우미를 거쳐 import 하는 시험.
표에 없는 코드 파일이 하나라도 바뀌면 전체 시험(``bash scripts/test-all``)을 요구하고 실행하지 않는다.
스터디 코드(esl/doe/*.py)만 바뀌면 tests/doe 안에서는 그 모듈의 함수를 실제로 실행한 시험 파일만 고른다 — 실행 기록 표
``tests/doe_modules.json``(scripts/doe_test_map.py 가 만듦)이 없거나 읽지 못하면 폴더 전체. 다른 시험 폴더의 규칙은 그대로다.
저장된 바이트 기록 시험(``recorded_golden``)은 환경에 따라 실패하므로 기본 제외한다(``--with-recorded`` 로 포함).
옛 결과 동일 확인은 ``scripts/compare_runs.py`` 로 한다.

    python scripts/test_affected.py [--base origin/main] [--list] [--jobs 2] [--partial] [파일 ...]

종료 코드: 0 통과(또는 실행할 시험 없음) / 1 시험 실패 / 2 도구 실패 / 3 전체 시험 필요.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures as cf
import dataclasses
import functools
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
TABLE = "tests/areas.yaml"
DOE_SRC, DOE_TESTS, DOE_MAP = "esl/doe", "tests/doe", "tests/doe_modules.json"
DOE_ENTRY, DOE_STAGE = "esl/doe/stages.py", "esl/doe/stage_*.py"      # 단계 진입점(워커·백엔드가 부르는 곳)과 그 아래 기능별 파일
TEST_ROOTS = ("tests", "backend/tests", "worker/tests", "packages/beadgraph/tests")
PROD_ROOTS = ("esl", "packages/beadgraph/src", "backend/esl_platform", "worker/esl_worker")
SRC_ROOTS = ("packages/beadgraph/src", "backend", "worker", "scripts", "deploy", "")   # 앞이 우선(긴 접두)
CHUNK = 20                       # 한 pytest 실행에 담는 시험 파일 수(넘으면 나눠 병렬)
AREA_KEYS = {"why", "match", "pytest", "vitest", "run", "full", "self"}
EXIT_OK, EXIT_FAIL, EXIT_TOOL, EXIT_FULL = 0, 1, 2, 3


class ToolError(Exception):
    pass


# ---------------------------------------------------------------- 표
@functools.lru_cache(maxsize=None)
def _regex(pat: str) -> re.Pattern:
    out = ""
    i = 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pat.startswith("**", i):
            out += ".*"
            i += 2
        elif pat[i] == "*":
            out += "[^/]*"
            i += 1
        else:
            out += re.escape(pat[i])
            i += 1
    return re.compile(out)


def match(path: str, patterns) -> bool:
    return any(_regex(p).fullmatch(path) for p in patterns)


def load_table(root: Path = ROOT) -> dict:
    t = yaml.safe_load((root / TABLE).read_text(encoding="utf-8"))
    for name, a in t["areas"].items():
        bad = set(a) - AREA_KEYS
        if bad or not a.get("match") or not a.get("why"):
            raise ToolError(f"{TABLE} {name}: 모르는 항목 {sorted(bad)} 또는 match·why 없음")
        for c in a.get("run", []):
            if c not in t["commands"]:
                raise ToolError(f"{TABLE} {name}: commands 에 없는 이름 {c}")
    t.setdefault("packages", {})
    return t


# ---------------------------------------------------------------- 바뀐 파일
def _git(root: Path, *args: str) -> list[str]:
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if r.returncode:
        raise ToolError(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return [x for x in r.stdout.decode().split("\0") if x]


def changed_files(root: Path, base: str) -> list[str]:
    """갈라진 지점 이후 커밋 + 미커밋 + 추적 안 된 새 파일. 이름 바꾸기는 옛 이름도 센다."""
    fork = _git(root, "merge-base", base, "HEAD")[0].strip()
    out = set(_git(root, "diff", "--name-only", "--no-renames", "-z", fork))
    out |= set(_git(root, "ls-files", "--others", "--exclude-standard", "-z"))
    return sorted(out)


# ---------------------------------------------------------------- import 관계
def _module(path: str) -> str:
    p = path[:-3]
    for r in SRC_ROOTS:
        if r and p.startswith(r + "/"):
            p = p[len(r) + 1:]
            break
    return p.replace("/", ".").removesuffix(".__init__")


def _imports(file: Path, module: str = "") -> set[str]:
    """이 파일이 import 하는 점 이름(지연 import 포함). `from a import b` 는 a 와 a.b, 상대 import 는 module 기준으로 푼다.
    importlib·monkeypatch 용 문자열 'esl.x.y' 도 센다."""
    out: set[str] = set()
    pkg = module if file.name == "__init__.py" else module.rpartition(".")[0]
    for n in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level:
                up = pkg.split(".")
                base = ".".join(up[:len(up) - n.level + 1] + ([base] if base else []))
            out.add(base)
            out |= {f"{base}.{a.name}" for a in n.names}
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(r"[a-z]\w*(\.\w+)+", n.value):
            out.add(n.value)
            out.add(n.value.rpartition(".")[0])
    return out


class Product:
    """제품 코드의 import 관계."""

    def __init__(self, root: Path):
        self.imports: dict[str, set[str]] = {}                                  # 경로 → 점 이름
        for r in PROD_ROOTS:
            for f in sorted((root / r).rglob("*.py")):
                if "__pycache__" not in f.parts:
                    p = f.relative_to(root).as_posix()
                    self.imports[p] = _imports(f, _module(p))

    def direct(self, path: str) -> set[str]:
        """path 를 import 하는 파일. 패키지 __init__ 은 하위 모듈을 부를 때도 실행되므로 그 아래를 쓰는 파일도 센다."""
        m = _module(path)
        inner = path.endswith("/__init__.py")
        return {p for p, im in self.imports.items() if p != path and (m in im or (inner and any(x.startswith(m + ".") for x in im)))}

    def users(self, path: str) -> set[str]:
        """path 를 직접·간접으로 쓰는 파일. 거쳐 가는 패키지 __init__ 은 이름을 실제로 부르는 파일만 따라간다."""
        m0 = _module(path)
        seen = self.direct(path)
        todo = list(seen)
        while todo:
            m = _module(todo.pop())
            for p, im in self.imports.items():
                if p not in seen and _module(p) != m0 and m in im:
                    seen.add(p)
                    todo.append(p)
        return seen


class Tests:
    """시험 파일과 도우미의 import 관계."""

    def __init__(self, root: Path):
        self.root = root
        self.py: dict[str, set[str]] = {}
        for r in TEST_ROOTS:
            for f in sorted((root / r).rglob("*.py")):
                if "__pycache__" not in f.parts:
                    self.py[f.relative_to(root).as_posix()] = _imports(f)
        self.product = Product(root)
        for f in ("expand", "importers", "_via"):                                # 같은 폴더·모듈을 여러 번 물음
            setattr(self, f, functools.cache(getattr(self, f)))

    @staticmethod
    def is_test(p: str) -> bool:
        return PurePosixPath(p).name.startswith("test_") and p.endswith(".py")

    def expand(self, pat: str) -> list[str]:
        """표의 폴더·파일·패턴 → 시험 파일."""
        return [p for p in self.py if self.is_test(p) and (match(p, [pat]) or p.startswith(pat.rstrip("/") + "/"))]

    def importers(self, path: str) -> set[str]:
        """이 제품 모듈을 직접, 또는 시험 도우미(다른 시험 파일 포함)를 거쳐 import 하는 시험."""
        m = _module(path)
        out: set[str] = set()
        for p, im in self.py.items():
            if m in im:
                out.update(self.users(p) if not self.is_test(p) else [p, *self._via(p)])
        return out

    def auto(self, path: str, packages: dict[str, list[str]]) -> set[str]:
        """import 관계로 더하는 시험(머리말 참고)."""
        out = set(self.importers(path))                       # 저장해 둔 집합을 고치지 않게 복사
        for p in {path, *self.product.users(path)}:
            for pat, dirs in packages.items():
                if match(p, [pat]):
                    for d in dirs:
                        out.update(self.expand(d))
        direct = set(self.product.direct(path))
        if match(path, [DOE_STAGE]):                         # stage_* 는 진입점 stages 로만 불린다 → 진입점을 직접 쓰는 서버 모듈도
            direct |= set(self.product.direct(DOE_ENTRY))
            out |= {t for t in self.importers(DOE_ENTRY) if not t.startswith(DOE_TESTS + "/")}      # tests/doe 는 실행 기록으로 고름
        for p in direct:
            if not match(p, packages):                       # 서버 모듈: 거의 모든 서버 시험이 모든 모듈에 닿으므로 직접 쓰는 것만
                out |= self.importers(p)
        return out

    def users(self, path: str) -> list[str]:
        """시험 폴더의 파일 하나가 바뀌었을 때: 시험이면 자신, conftest·자료면 그 폴더, 도우미면 쓰는 시험."""
        p = PurePosixPath(path)
        if path == DOE_MAP:                                  # 시험 자료가 아니라 이 도구의 표(areas 의 dev_tools)
            return []
        if self.is_test(path):
            return [path] if path in self.py else []
        if p.suffix != ".py" or p.name == "conftest.py":
            d = p.parent
            while not (got := self.expand(d.as_posix())) and d.as_posix() not in TEST_ROOTS + (".",):
                d = d.parent
            return got
        return self._via(path)

    def _via(self, path: str) -> list[str]:
        """시험 폴더의 파이썬 파일 하나를 직접·간접으로 import 하는 시험."""
        seen, todo = {path}, [path]
        while todo:
            stem = PurePosixPath(todo.pop()).stem
            for q, im in self.py.items():
                if q not in seen and any(stem in x.split(".") for x in im):
                    seen.add(q)
                    todo.append(q)
        return [q for q in seen if q != path and self.is_test(q)]


# ---------------------------------------------------------------- 스터디 시험 좁히기(실행 기록 표)
def _doe_module(path: str) -> str:
    return path.removeprefix(DOE_SRC + "/").removesuffix(".py").replace("/", ".")


def test_digest(root: Path, test: str) -> str:
    """시험 파일 + 그것이 (직접·간접으로) 가져오는 같은 폴더 도우미의 내용 해시. 기록 뒤에 고친 시험을 알아본다."""
    return _digests(root)(test)


test_digest.__test__ = False                                 # pytest 가 시험으로 모으지 않게


def _digests(root: Path):
    py: dict[str, set[str]] = {}
    for f in sorted((root / DOE_TESTS).rglob("*.py")):
        if "__pycache__" not in f.parts:
            py[f.relative_to(root).as_posix()] = {x for m in _imports(f) for x in m.split(".")}

    def digest(test: str) -> str:
        seen, todo = {test}, [test]
        while todo:
            names = py[todo.pop()]
            for q in py:
                if q not in seen and PurePosixPath(q).stem in names:
                    seen.add(q)
                    todo.append(q)
        h = hashlib.sha256()
        for q in sorted(seen):
            h.update(q.encode() + b"\0" + (root / q).read_bytes().replace(b"\r\n", b"\n") + b"\0")
        return h.hexdigest()[:16]
    return digest


def doe_links(root: Path) -> dict[str, list[str]]:
    """esl/doe 모듈 → 그 모듈이 import 하는 esl/doe 모듈."""
    src = {_doe_module(f.relative_to(root).as_posix()): f for f in sorted((root / DOE_SRC).rglob("*.py")) if "__pycache__" not in f.parts}
    dot = DOE_SRC.replace("/", ".") + "."
    out = {}
    for m, f in src.items():
        im = _imports(f, dot + m)
        out[m] = sorted(x for x in src if x != m and dot + x in im)
    return out


def doe_sources(root: Path) -> dict[str, str]:
    """esl/doe 모듈 → 내용 해시."""
    return {_doe_module(f.relative_to(root).as_posix()): hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
            for f in sorted((root / DOE_SRC).rglob("*.py")) if "__pycache__" not in f.parts}


def _constants(tree: ast.Module) -> set[str]:
    """모듈 최상위에서 값을 주거나 가져와 다시 내놓는 이름(함수 정의 빼고). 이 모듈의 함수를 실행하지 않아도 다른 모듈의 동작을 바꾼다."""
    out: set[str] = set()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if isinstance(n, ast.ClassDef):
            out.add(n.name)
            continue
        out |= {x.id for x in ast.walk(n) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}
        out |= {(a.asname or a.name).split(".")[0] for x in ast.walk(n) if isinstance(x, (ast.Import, ast.ImportFrom)) for a in x.names}
    return out - {"annotations"}


def _reads_constant(tree: ast.Module, module: str, names: set[str]) -> bool:
    """tree 가 esl.doe.<module> 의 names 중 하나를 쓰는가(from … import 이름, 또는 모듈 별명.이름)."""
    dot = DOE_SRC.replace("/", ".")
    alias: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            if n.module == f"{dot}.{module}" and any(a.name in names or a.name == "*" for a in n.names):
                return True
            if n.module == dot:
                alias |= {a.asname or a.name for a in n.names if a.name == module}
        elif isinstance(n, ast.Import):
            if any(a.name == f"{dot}.{module}" for a in n.names):
                return True
    return any(isinstance(n, ast.Attribute) and n.attr in names and isinstance(n.value, ast.Name) and n.value.id in alias for n in ast.walk(tree))


def load_doe_map(root: Path) -> dict | None:
    """실행 기록 표. 없거나 모양이 다르면 None(= 폴더 전체)."""
    try:
        t = json.loads((root / DOE_MAP).read_text(encoding="utf-8"))
        ok = isinstance(t["links"], dict) and isinstance(t["sources"], dict) and t["tests"] and all(
            isinstance(r["digest"], str) and isinstance(r["modules"], list) for r in t["tests"].values())
        return t if ok else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


class DoeMap:
    """esl/doe 모듈 하나가 바뀌었을 때 실행할 tests/doe 시험 파일."""

    def __init__(self, root: Path, tests: Tests):
        self.root, self.tests, self.table = root, tests, load_doe_map(root)
        self.files = set(tests.expand(DOE_TESTS))
        self.links = doe_links(root) if self.table else {}
        self.trees = functools.cache(lambda m: ast.parse((root / DOE_SRC / (m.replace(".", "/") + ".py")).read_text(encoding="utf-8")))
        self.always: set[str] = set()
        if self.table:
            digest = _digests(root)
            for f in self.files:                             # 표에 없음 · 기록 뒤에 고침 · 기록 때 실패(끝까지 실행하지 못했을 수 있음)
                r = self.table["tests"].get(f)
                if r is None or r.get("failed") or r["digest"] != digest(f):
                    self.always.add(f)

    def watched(self, module: str) -> set[str]:
        """module 과, 실행 기록만으로는 module 의 영향을 알 수 없는 모듈: module 의 상수를 쓰는 모듈(상수로 다시 상수를 만들면 이어서),
        기록 뒤에 module 을 새로 쓰기 시작한 모듈."""
        seen, todo = {module}, [module]
        while todo:
            m = todo.pop()
            names = _constants(self.trees(m))
            for y, uses in self.links.items():
                if y in seen or m not in uses:
                    continue
                if m not in self.table["links"].get(y, []):
                    seen.add(y)
                elif _reads_constant(self.trees(y), m, names):
                    seen.add(y)
                    top = ast.Module([n for n in self.trees(y).body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))], [])
                    if any(isinstance(x, ast.Name) and x.id in names for x in ast.walk(top)):
                        todo.append(y)
        return seen

    def drift(self, changed: list[str]) -> list[str]:
        """기록 뒤에 (이번 변경 말고) 이미 고쳐진 모듈. 새로 생긴 호출 관계는 기록에 없으므로 많아지면 표를 다시 만든다."""
        now = doe_sources(self.root)
        old = self.table["sources"] if self.table else {}
        return sorted(m for m in now if m in old and now[m] != old[m] and m not in {_doe_module(f) for f in changed})

    def select(self, path: str) -> set[str] | None:
        """고를 시험 파일. None = 좁힐 수 없음(폴더 전체): 표 없음, 기본 설정(__init__), 새로 만들었거나 지운·이름 바꾼 모듈, 실행 기록이 없는 모듈."""
        m = _doe_module(path)
        if not self.table or m == "__init__" or m not in self.links or m not in self.table["links"]:
            return None
        w = self.watched(m)
        if not w <= set(self.table["links"]):
            return None
        if not any(m in r["modules"] for r in self.table["tests"].values()):
            return None                                      # 한 번도 실행되지 않은 모듈(다른 모듈을 내놓는 옛 경로 등): 좁힐 근거가 없다
        ran = {f for f in self.files if w & set((self.table["tests"].get(f) or {"modules": ()})["modules"])}
        return self.always | ran | (self.tests.importers(path) & self.files)


# ---------------------------------------------------------------- 계획
@dataclasses.dataclass
class Plan:
    areas: dict[str, list[str]] = dataclasses.field(default_factory=dict)      # 영역 → 바뀐 파일
    pytest: set[str] = dataclasses.field(default_factory=set)
    vitest_all: bool = False
    vitest: set[str] = dataclasses.field(default_factory=set)                  # frontend/ 기준 시험 파일
    related: set[str] = dataclasses.field(default_factory=set)                 # frontend/ 기준 바뀐 화면 파일
    commands: list[str] = dataclasses.field(default_factory=list)
    docs: list[str] = dataclasses.field(default_factory=list)
    unknown: list[str] = dataclasses.field(default_factory=list)
    full_by: list[str] = dataclasses.field(default_factory=list)
    doe: list[str] = dataclasses.field(default_factory=list)                   # 바뀐 스터디 코드
    doe_wide: list[str] = dataclasses.field(default_factory=list)              # 그중 실행 기록으로 좁히지 못한 것(tests/doe 전체)
    doe_drift: list[str] = dataclasses.field(default_factory=list)             # 실행 기록 뒤에 먼저 고쳐진 스터디 모듈

    @property
    def full(self) -> bool:
        return bool(self.unknown or self.full_by)


def make_plan(files: list[str], table: dict, root: Path = ROOT, tests: Tests | None = None) -> Plan:
    p = Plan()
    tests = tests or Tests(root)
    doe = functools.cache(lambda: DoeMap(root, tests))
    for f in files:
        picked: set[str] = set()
        hit = [(n, a) for n, a in table["areas"].items() if match(f, a["match"])]
        if not hit:
            (p.docs if match(f, table["docs"]) else p.unknown).append(f)
            continue
        for name, a in hit:
            if name == "tests" and match(f, table["docs"]):
                p.docs.append(f)
                continue
            p.areas.setdefault(name, []).append(f)
            if a.get("full"):
                p.full_by.append(f)
            if a.get("self"):
                picked.update(tests.users(f))
            for pat in a.get("pytest", []):
                picked.update(tests.expand(pat))
            v = a.get("vitest")
            if v == "all":
                p.vitest_all = True
            elif v == "related":
                if (root / f).exists() and f.startswith("frontend/src/"):
                    p.related.add(f.removeprefix("frontend/"))
                elif f.startswith("frontend/src/"):
                    p.vitest_all = True                       # 지운 파일은 이어진 시험을 찾을 수 없다
            elif v:
                p.vitest.update(v)
            p.commands += [c for c in a.get("run", []) if c not in p.commands]
        if f.endswith(".py"):
            picked |= tests.auto(f, table["packages"])
        if match(f, [DOE_SRC + "/**/*.py"]):
            p.doe.append(f)
            keep = doe().select(f)
            if keep is None:
                p.doe_wide.append(f)
            else:
                picked = {x for x in picked if not x.startswith(DOE_TESTS + "/")} | keep
        p.pytest |= picked
    if p.doe:
        p.doe_drift = doe().drift(p.doe)
    return p


@dataclasses.dataclass
class Job:
    name: str
    argv: list[str]
    cwd: str = "."
    size: int = 1


def _suite(path: str) -> str:
    """같은 pytest 실행에 담을 묶음. 이름이 같은 시험 파일이 다른 폴더에 있어 폴더 묶음을 섞지 않는다."""
    parts = path.split("/")
    if parts[0] == "tests":
        return "tests/" + parts[1] if len(parts) > 2 else "tests"
    return "/".join(parts[:parts.index("tests") + 1])


def make_jobs(p: Plan, table: dict, with_recorded: bool, extra: list[str]) -> list[Job]:
    jobs: list[Job] = []
    by: dict[str, list[str]] = {}
    for f in sorted(p.pytest):
        by.setdefault(_suite(f), []).append(f)
    mark = [] if with_recorded else ["-m", "not recorded_golden"]
    for suite, fs in sorted(by.items()):
        n = -(-len(fs) // CHUNK)
        for i in range(n):
            part = fs[i::n]
            jobs.append(Job(f"{suite}{f' ({i + 1}/{n})' if n > 1 else ''}",
                            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *mark, *extra, *part], size=len(part)))
    if p.vitest_all:
        jobs.append(Job("vitest 전체", ["npx", "vitest", "run"], "frontend"))
    else:
        if p.vitest:
            jobs.append(Job("vitest", ["npx", "vitest", "run", *sorted(p.vitest)], "frontend", len(p.vitest)))
        if p.related:
            jobs.append(Job("vitest 관련", ["npx", "vitest", "related", "--run", "--passWithNoTests", *sorted(p.related)], "frontend", len(p.related)))
    for c in p.commands:
        jobs.append(Job(c, [x.replace("{python}", sys.executable) for x in table["commands"][c]]))
    return jobs


# ---------------------------------------------------------------- 실행
def _env(root: Path) -> dict[str, str]:
    paths = [root / "packages/beadgraph/src", root / "backend", root / "worker", root]
    lock = root / "deploy/simdash_adapters.lock"
    if lock.is_file():                                      # scripts/test-all 과 같이 동봉 휠을 그대로 import 경로에
        m = re.search(r'"wheel"\s*:\s*"([^"]+)"', lock.read_text(encoding="utf-8"))
        if m and (root / "deploy/wheels" / m[1]).is_file():
            paths.insert(0, root / "deploy/wheels" / m[1])
    old = os.environ.get("PYTHONPATH")
    return {**os.environ, "PYTHONPATH": os.pathsep.join([*map(str, paths), *([old] if old else [])])}


def run_job(job: Job, root: Path, log: Path) -> tuple[Job, bool, float, str]:
    t0 = time.monotonic()
    argv = [shutil.which(job.argv[0]) or job.argv[0], *job.argv[1:]]
    try:
        with log.open("wb") as fh:
            rc = subprocess.run(argv, cwd=root / job.cwd, env=_env(root), stdout=fh, stderr=subprocess.STDOUT).returncode
    except OSError as e:
        log.write_text(str(e), encoding="utf-8")
        rc = 127
    text = log.read_text(encoding="utf-8", errors="replace").strip()
    lines = [x.strip() for x in re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines() if x.strip()]
    last = next((x for x in reversed(lines) if re.match(r"Tests\s+\d", x)), lines[-1] if lines else "")   # vitest 는 "Tests 3 passed" 줄
    ok = rc == 0
    if rc == 5 and "pytest" in job.argv and "-m" in job.argv[3:]:      # 고른 시험이 전부 기록 시험이라 제외됨
        ok, last = True, "실행 0개(모두 recorded_golden) — compare_runs.py 로 확인"
    return job, ok, time.monotonic() - t0, last


def print_plan(p: Plan, jobs: list[Job], verbose: bool) -> None:
    for name, fs in p.areas.items():
        print(f"  {name}: {', '.join(fs[:4])}{f' 외 {len(fs) - 4}개' if len(fs) > 4 else ''}")
    if p.docs:
        print(f"  문서(시험 없음): {len(p.docs)}개")
    for f in p.unknown:
        print(f"  ! 표에 없는 코드 파일: {f}")
    for f in p.full_by:
        print(f"  ! 전체 시험이 필요한 파일: {f}")
    if p.doe:
        n = sum(x.startswith(DOE_TESTS + "/") for x in p.pytest)
        print(f"  {DOE_TESTS}: {n}개 — " + (f"좁히지 못함(실행 기록 {DOE_MAP} 에 없음): {', '.join(p.doe_wide[:4])}{' 등' if len(p.doe_wide) > 4 else ''}"
                                     if p.doe_wide else f"실행 기록({DOE_MAP})으로 고름"))
        if p.doe_drift:
            print(f"  ! 실행 기록 뒤에 고쳐진 모듈 {len(p.doe_drift)}개 — 배포 전에 다시 만들기: python scripts/doe_test_map.py")
        print("  ! 스터디 코드가 바뀌었음 — 고른 시험과 따로 항상 실행: python scripts/compare_runs.py --area doe (main 과 산출물 직접 비교)")
    print(f"실행 묶음 {len(jobs)}개, pytest 파일 {len(p.pytest)}개")
    for j in jobs:
        print(f"  [{j.name}] " + (shlex.join(j.argv) if verbose else f"{j.size}개" if j.size > 1 else j.argv[-1]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="바뀐 파일에 관련된 시험만 실행")
    ap.add_argument("files", nargs="*", help="바뀐 파일을 직접 지정(없으면 git 으로 구한다)")
    ap.add_argument("--base", default="origin/main", help="비교 기준(기본 origin/main)")
    ap.add_argument("--jobs", type=int, default=2, help="동시에 실행할 묶음 수(기본 2)")
    ap.add_argument("--list", action="store_true", help="계획만 출력")
    ap.add_argument("-v", "--verbose", action="store_true", help="실행 명령 전체 출력")
    ap.add_argument("--partial", action="store_true", help="전체 시험이 필요해도 아는 영역만 먼저 실행(종료 코드는 그대로 3)")
    ap.add_argument("--with-recorded", action="store_true", help="저장된 바이트 기록 시험도 포함")
    ap.add_argument("--pytest-arg", action="append", default=[], help="pytest 에 넘길 인자(여러 번)")
    ap.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    try:
        table = load_table(a.root)
        files = [PurePosixPath(os.path.relpath(f, a.root) if os.path.isabs(f) else f).as_posix() for f in a.files] or changed_files(a.root, a.base)
        plan = make_plan(files, table, a.root)
    except (ToolError, OSError, SyntaxError, yaml.YAMLError) as e:
        print(f"도구 실패: {e}", file=sys.stderr)
        return EXIT_TOOL
    jobs = make_jobs(plan, table, a.with_recorded, a.pytest_arg)
    print(f"바뀐 파일 {len(files)}개" + ("" if a.files else f" (기준 {a.base})"))
    print_plan(plan, jobs, a.verbose)
    if plan.full:
        print("전체 시험 필요: bash scripts/test-all")
        if not a.partial:
            return EXIT_FULL
    if not jobs:
        print("실행할 시험 없음")
    if a.list or not jobs:
        return EXIT_FULL if plan.full else EXIT_OK
    failed = 0
    logs = Path(tempfile.mkdtemp(prefix="esl-affected-"))
    with cf.ThreadPoolExecutor(max(1, a.jobs)) as ex:
        order = sorted(jobs, key=lambda j: -j.size)
        futs = [ex.submit(run_job, j, a.root, logs / f"{i:02d}.log") for i, j in enumerate(order)]
        where = dict(zip(futs, range(len(order))))
        for fu in cf.as_completed(futs):
            j, ok, sec, last = fu.result()
            print(f"{'통과' if ok else '실패'} [{j.name}] {sec:.0f}초  {last[:160]}", flush=True)
            if not ok:
                failed += 1
                print(f"     기록: {logs / f'{where[fu]:02d}.log'}")
    if not failed:
        shutil.rmtree(logs, ignore_errors=True)
    print(f"{'실패 ' + str(failed) + '묶음' if failed else '관련 시험 통과'}")
    if failed:
        return EXIT_FAIL
    return EXIT_FULL if plan.full else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
