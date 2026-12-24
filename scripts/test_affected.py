#!/usr/bin/env python3
"""바뀐 파일에 관련된 시험만 실행한다(AGENTS.md "작업 절차").

바뀐 파일(기준 브랜치와 갈라진 뒤의 커밋 + 미커밋 + 새 파일) → 영역 표 ``tests/areas.yaml`` → pytest·vitest·확인 명령.
표의 경로에 더해, 제품 코드의 import 관계(함수 안 지연 import 포함)를 따라 자동으로 더한다:
- 바뀐 모듈을 직접·간접으로 쓰는 계산 코어 패키지(표의 packages)의 시험 폴더 전부,
- 바뀐 모듈을 직접 쓰는 서버 모듈(backend·worker)을 import 하는 시험,
- 바뀐 모듈을 직접, 또는 시험 도우미를 거쳐 import 하는 시험.
표에 없는 코드 파일이 하나라도 바뀌면 전체 시험(``bash scripts/test-all``)을 요구하고 실행하지 않는다.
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
        out = self.importers(path)
        for p in {path, *self.product.users(path)}:
            for pat, dirs in packages.items():
                if match(p, [pat]):
                    for d in dirs:
                        out.update(self.expand(d))
        for p in self.product.direct(path):
            if not match(p, packages):                       # 서버 모듈: 거의 모든 서버 시험이 모든 모듈에 닿으므로 직접 쓰는 것만
                out |= self.importers(p)
        return out

    def users(self, path: str) -> list[str]:
        """시험 폴더의 파일 하나가 바뀌었을 때: 시험이면 자신, conftest·자료면 그 폴더, 도우미면 쓰는 시험."""
        p = PurePosixPath(path)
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

    @property
    def full(self) -> bool:
        return bool(self.unknown or self.full_by)


def make_plan(files: list[str], table: dict, root: Path = ROOT, tests: Tests | None = None) -> Plan:
    p = Plan()
    tests = tests or Tests(root)
    for f in files:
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
                p.pytest.update(tests.users(f))
            for pat in a.get("pytest", []):
                p.pytest.update(tests.expand(pat))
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
            p.pytest.update(tests.auto(f, table["packages"]))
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
