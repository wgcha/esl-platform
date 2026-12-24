"""scripts/test_affected.py 와 영역 표 tests/areas.yaml."""
from __future__ import annotations

import functools
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("test_affected_tool", ROOT / "scripts" / "test_affected.py")
ta = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ta
_spec.loader.exec_module(ta)


@pytest.fixture(scope="module")
def table():
    return ta.load_table(ROOT)


_tests = functools.lru_cache(maxsize=1)(lambda: ta.Tests(ROOT))


def _plan(table, *files):
    return ta.make_plan(list(files), table, ROOT, _tests())


# ---------------------------------------------------------------- 표 자체
def test_every_tracked_code_file_is_in_table(table):
    if not (ROOT / ".git").exists():
        pytest.skip("git 작업 폴더가 아님")
    pats = [p for a in table["areas"].values() for p in a["match"]] + table["docs"]
    miss = [f for f in ta._git(ROOT, "ls-files", "-z") if not ta.match(f, pats)]
    assert miss == [], "tests/areas.yaml 에 이 파일들의 영역을 더하세요"


def test_table_paths_exist(table):
    """표의 시험 경로가 실제 시험을 가리킨다(이름을 바꾸면 조용히 빠지는 것을 막는다)."""
    tests = _tests()
    for name, a in table["areas"].items():
        for pat in a.get("pytest", []):
            assert tests.expand(pat), f"{name}: {pat} 에 해당하는 시험 없음"
        if isinstance(a.get("vitest"), list):
            for v in a["vitest"]:
                assert (ROOT / "frontend" / v).is_file(), f"{name}: {v}"


def test_every_area_selects_something_or_says_why(table):
    for name, a in table["areas"].items():
        assert set(a) - {"why", "match"}, f"{name}: pytest·vitest·run·full·self 중 하나는 있어야 한다"


# ---------------------------------------------------------------- 고르기
@pytest.mark.parametrize("pat, path, want", [
    ("esl/doe/**", "esl/doe/a/b.py", True), ("esl/*.py", "esl/doe/a.py", False), ("**/*.md", "README.md", True),
    ("**/*.md", "a/b/c.md", True), ("tests/test_*.py", "tests/test_a.py", True), ("esl/cli.py", "esl/clixpy", False),
])
def test_match(pat, path, want):
    assert ta.match(path, [pat]) is want


def test_docs_only_runs_nothing(table):
    p = _plan(table, "docs/decisions.md", "AGENTS.md", "work/x.png", "tests/doe/vbead_accuracy.md")
    assert not p.full and ta.make_jobs(p, table, False, []) == [] and len(p.docs) == 4


def test_unknown_code_requires_full(table):
    p = _plan(table, "docs/decisions.md", "newdir/tool.py")
    assert p.full and p.unknown == ["newdir/tool.py"]


def test_dependency_change_requires_full(table):
    assert _plan(table, "pyproject.toml").full


def test_shared_core_is_broad_and_leaf_is_narrow(table):
    wide = _plan(table, "esl/pipeline.py").pytest
    for d in ("tests/pipeline/", "tests/doe/", "tests/library/", "worker/tests/", "backend/tests/"):
        assert any(x.startswith(d) for x in wide), d
    leaf = _plan(table, "esl/verify/patch.py").pytest
    assert "tests/verify/test_redrop.py" in leaf and not any(x.startswith(("tests/pipeline/", "tests/doe/")) for x in leaf)


def test_direct_importers_are_added(table):
    """표에 없는 경로라도 바뀐 모듈을 직접 import 하는 시험은 들어간다."""
    p = _plan(table, "esl/geom/defeature.py")
    assert "tests/geom/test_defeature.py" in p.pytest
    assert "tests/pipeline/test_source_exclusion.py" in _plan(table, "worker/esl_worker/bf_ondemand.py").pytest


def test_every_core_file_has_a_test_folder(table):
    """packages 에 빠진 코어 파일이 없다 — 새 폴더를 만들면 여기서 걸린다."""
    src = [p for p in _tests().product.imports if p.startswith(("esl/", "packages/"))]
    assert src and [p for p in src if not ta.match(p, table["packages"])] == []
    for pat, dirs in table["packages"].items():
        assert ta.match(pat.replace("**", "x.py"), [pat]) and all(_tests().expand(d) for d in dirs), pat
        assert any(ta.match(p, [pat]) for p in src), f"{pat}: 해당하는 코드 없음"


def test_folders_of_every_using_package_are_selected(table):
    """모든 코어 모듈: 그 모듈을 직접·간접으로 쓰는 패키지의 시험 폴더가 계획에 통째로 있다. 관계는 도구와 따로(역방향이 아니라
    각 모듈이 닿는 모듈을 앞으로 따라가서) 구한다. 스터디 코드(esl/doe)의 tests/doe 만 예외 — 실행 기록으로 고른다(아래 시험)."""
    imports = _tests().product.imports
    mod = {ta._module(p): p for p in imports}
    reach: dict[str, set[str]] = {}
    for p in imports:
        seen, todo = set(), [p]
        while todo:
            for m in imports[todo.pop()]:
                if (q := mod.get(m)) and q not in seen:
                    seen.add(q)
                    todo.append(q)
        reach[p] = seen
    expand = functools.lru_cache(maxsize=None)(lambda d: frozenset(_tests().expand(d)))
    folders = {p: [d for pat, ds in table["packages"].items() if ta.match(p, [pat]) for d in ds] for p in imports}
    miss = []
    for f in imports:
        if not f.startswith(("esl/", "packages/")):
            continue
        plan = _plan(table, f).pytest
        need = {d for user, got in reach.items() if f in got or user == f for d in folders[user]}
        if f.startswith(ta.DOE_SRC + "/"):
            need.discard(ta.DOE_TESTS)
        miss += [(f, d) for d in sorted(need) if not expand(d) <= plan]
        if any(f in imports_of for user, imports_of in reach.items() if user.startswith("worker/")):
            miss += [(f, "worker/tests")] if not any(t.startswith("worker/tests/") for t in plan) else []
    assert miss == []


def test_import_graph_covers_what_python_really_loads():
    """정적 관계가 실제 import 를 빠뜨리지 않는다: 새 프로세스에서 모듈을 불러 올라온 esl 모듈이 모두 관계 안에 있다."""
    pr = _tests().product
    mod = {ta._module(p): p for p in pr.imports}
    for m in ("esl.doe.stages", "esl.library.cli", "esl.opt.report_opt", "esl.verify.stages", "esl.pipeline"):
        r = subprocess.run([sys.executable, "-c", f"import sys, {m}; print(*[x for x in sys.modules if x.startswith(('esl.', 'beadgraph'))])"],
                           env=ta._env(ROOT), capture_output=True, text=True, check=True)
        loaded = [x for x in r.stdout.split() if x in mod and x != m]
        assert len(loaded) > 3 and [x for x in loaded if mod[m] not in pr.users(mod[x])] == [], m


# ---------------------------------------------------------------- 스터디 시험 좁히기(실행 기록 표)
def test_doe_table_covers_real_modules(table):
    """저장된 표: 모든 스터디 모듈에서 그 모듈을 실행한 시험이 전부 골라지고, 그 밖의 폴더 선택은 표와 무관하다."""
    t = ta.load_doe_map(ROOT)
    assert t is not None, "tests/doe_modules.json 없음: python scripts/doe_test_map.py"
    here = set(_tests().expand(ta.DOE_TESTS))
    for m in t["links"]:
        got = _plan(table, f"esl/doe/{m}.py").pytest
        assert {f for f, x in t["tests"].items() if m in x["modules"]} & here <= got, m
        assert "tests/library/test_xcompare_study.py" in got and "worker/tests/test_doe_jobs.py" in got, m      # 다른 폴더는 그대로
    full = lambda f: here <= _plan(table, f).pytest                                                           # noqa: E731
    assert full("esl/doe/__init__.py") and full("esl/doe/no_such.py") and full("esl/mech/shell.py")
    assert not full("esl/doe/stage_jig_grid.py")


DOE_REPO = {
    "tests/areas.yaml": """
docs: ["**/*.md"]
commands: {}
packages: {"esl/doe/**": [tests/doe], "esl/lib/**": [tests/lib]}
areas:
  doe: {why: x, match: ["esl/**"], pytest: [tests/doe]}
  tool: {why: x, match: [tests/doe_modules.json], pytest: []}
  tests: {why: x, match: ["tests/**"], self: true}
""",
    "esl/__init__.py": "", "esl/doe/__init__.py": "D = 1\n", "esl/lib/__init__.py": "", "esl/lib/up.py": "from esl.doe import low\n",
    "esl/doe/low.py": "K = 3\n\n\ndef f():\n    return 1\n\n\ndef at_import():\n    return 2\n",
    "esl/doe/entry.py": "from esl.doe import child, low, uses_k\nX = low.at_import()\n\n\ndef run():\n    return low.f()\n",
    "esl/doe/uses_k.py": "from esl.doe import low\n\n\ndef g():\n    return low.K\n",
    "esl/doe/child.py": "def h():\n    return 5\n\n\ndef spawn():\n    import multiprocessing as mp\n    p = mp.get_context('spawn').Process(target=h)\n"
                        "    p.start()\n    p.join()\n    return p.exitcode\n",
    "tests/doe/helper.py": "V = 1\n", "tests/lib/test_up.py": "from esl.lib import up\ndef test_x():\n    assert up\n",
    "tests/doe/test_run.py": "import helper\nfrom esl.doe import entry\ndef test_x():\n    assert entry.run() == helper.V\n",
    "tests/doe/test_const.py": "from esl.doe import entry\ndef test_x():\n    assert entry.uses_k.g() == 3\n",
    "tests/doe/test_spawn.py": "from esl.doe import entry\ndef test_x():\n    assert entry.child.spawn() == 0\n",
    "tests/doe/test_sub.py": "import subprocess, sys\ndef test_x():\n    subprocess.run([sys.executable, '-c', 'from esl.doe import child; child.h()'], check=True)\n",
    "tests/doe/test_top.py": "from esl.doe import entry\nR = entry.run()\ndef test_x():\n    assert R == 1\n",
    "tests/doe/test_none.py": "from esl.doe import entry\ndef test_x():\n    assert entry.X == 2\n",
}


@pytest.fixture(scope="module")
def doe_repo(tmp_path_factory):
    """작은 저장소에서 표 만들기 도구를 실제로 실행."""
    root = tmp_path_factory.mktemp("doe_repo")
    for f, s in DOE_REPO.items():
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text(s)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "doe_test_map.py"), "--root", str(root), "--keep", str(root / "log")],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    return root


@pytest.fixture
def doe_copy(doe_repo, tmp_path):
    shutil.copytree(doe_repo, tmp_path / "r")
    return tmp_path / "r"


def _doe_pick(root, path):
    p = ta.make_plan([path], ta.load_table(root), root)
    return {PurePosixPath(x).stem for x in p.pytest if x.startswith("tests/doe/")}, p


ALL = {"test_run", "test_const", "test_spawn", "test_sub", "test_top", "test_none"}


def test_doe_map_records_what_ran(doe_repo):
    """import 때 불린 함수는 빼고, 시험 파일 최상위·spawn 자식·subprocess 자식에서 불린 함수는 센다."""
    got = {PurePosixPath(k).stem: v["modules"] for k, v in ta.load_doe_map(doe_repo)["tests"].items()}
    assert got == {"test_run": ["entry", "low"], "test_const": ["uses_k"], "test_spawn": ["child"], "test_sub": ["child"],
                   "test_top": ["entry", "low"], "test_none": []}


def test_doe_selection_by_execution(doe_repo, capsys):
    assert _doe_pick(doe_repo, "esl/doe/child.py")[0] == {"test_spawn", "test_sub"}
    got, plan = _doe_pick(doe_repo, "esl/doe/low.py")
    assert got == {"test_run", "test_top", "test_const"}                          # test_const = low 의 상수를 읽는 uses_k 를 실행
    assert "tests/lib/test_up.py" in plan.pytest                                 # 다른 시험 폴더의 규칙은 그대로
    assert _doe_pick(doe_repo, "esl/doe/__init__.py")[0] == ALL                 # 기본 설정
    assert _doe_pick(doe_repo, "tests/doe_modules.json")[1].pytest == set()
    ta.print_plan(plan, [], False)
    assert "compare_runs.py --area doe" in capsys.readouterr().out


def test_doe_selection_is_wide_when_record_is_unsure(doe_copy):
    root, m = doe_copy, doe_copy / ta.DOE_MAP
    text = m.read_text()
    (root / "tests/doe/test_new.py").write_text("def test_x():\n    pass\n")          # 표에 없는 시험
    (root / "tests/doe/test_none.py").write_text("def test_x():\n    pass\n")         # 기록 뒤에 고친 시험
    assert _doe_pick(root, "esl/doe/child.py")[0] == {"test_spawn", "test_sub", "test_new", "test_none"}
    (root / "tests/doe/helper.py").write_text("V = 1  # 고침\n")                       # 도우미를 고쳐도 그것을 쓰는 시험은 기록이 낡음
    assert "test_run" in _doe_pick(root, "esl/doe/child.py")[0]
    (root / "esl/doe/added.py").write_text("")                                      # 표에 없는(새·이름 바꾼) 모듈
    now = ALL | {"test_new"}
    assert _doe_pick(root, "esl/doe/added.py")[0] == now == _doe_pick(root, "esl/doe/gone.py")[0]
    (root / "esl/doe/uses_k.py").write_text("def g():\n    from esl.doe import child\n    return child.h()\n")   # 기록 뒤에 생긴 관계
    got, plan = _doe_pick(root, "esl/doe/child.py")
    assert "test_const" in got and plan.doe_drift == ["uses_k"]
    t = json.loads(text)
    t["tests"]["tests/doe/test_top.py"]["failed"] = True                           # 기록 때 실패한 시험
    m.write_text(json.dumps(t))
    assert "test_top" in _doe_pick(root, "esl/doe/child.py")[0]
    for bad in ("{", "[]", "{}", '{"links": {}, "sources": {}, "tests": {"a": 1}}'):   # 읽을 수 없는 표
        m.write_text(bad)
        assert _doe_pick(root, "esl/doe/child.py")[0] == now, bad
    m.unlink()
    assert _doe_pick(root, "esl/doe/child.py")[0] == now


@pytest.mark.parametrize("path, dirs", [
    ("esl/opt/identity.py", ["tests/opt", "tests/doe", "tests/library"]),
    ("esl/opt/size.py", ["tests/opt", "tests/doe"]),
    ("esl/opt/target.py", ["tests/opt", "tests/doe"]),
    ("esl/opt/keepout.py", ["tests/opt", "tests/doe"]),
    ("esl/opt/mesh_check.py", ["tests/opt", "tests/doe"]),
    ("esl/library/normalize.py", ["tests/library", "tests/doe", "tests/opt", "tests/mech"]),
    ("esl/library/mapping.py", ["tests/library", "tests/doe", "tests/opt"]),
    ("esl/report/html.py", ["tests/report", "tests/doe", "tests/library", "tests/pipeline"]),
])
def test_known_cross_package_uses(table, path, dirs):
    plan = _plan(table, path).pytest
    assert [d for d in dirs if not set(_tests().expand(d)) <= plan] == []


def test_import_graph_lazy_relative_and_through_helper(tmp_path):
    """함수 안 import · 상대 import · 패키지 __init__ · 시험 도우미를 거친 관계."""
    for f, s in {"esl/a/__init__.py": "", "esl/a/low.py": "", "esl/a/near.py": "def f():\n    from . import low\n",
                 "esl/b/__init__.py": "", "esl/b/up.py": "def f():\n    from esl.a.near import f\n", "esl/c/__init__.py": "", "esl/c/other.py": "",
                 "tests/a/test_a.py": "", "tests/b/test_b.py": "", "tests/c/test_c.py": "", "tests/d/helper.py": "from esl.a import low\n",
                 "tests/d/test_d.py": "import helper\n", "tests/e/test_e.py": "import test_d\n",
                 "worker/esl_worker/srv.py": "from esl.a.low import X\n", "worker/tests/test_srv.py": "from esl_worker import srv\n",
                 "worker/tests/test_rest.py": ""}.items():
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text(s)
    t = ta.Tests(tmp_path)
    pk = {f"esl/{x}/**": [f"tests/{x}"] for x in "abc"}
    assert t.product.users("esl/a/low.py") == {"esl/a/near.py", "esl/b/up.py", "worker/esl_worker/srv.py"}
    assert t.auto("esl/a/low.py", pk) == {"tests/a/test_a.py", "tests/b/test_b.py", "tests/d/test_d.py", "tests/e/test_e.py", "worker/tests/test_srv.py"}
    assert t.auto("esl/a/__init__.py", pk) >= {"tests/a/test_a.py", "tests/b/test_b.py"}
    assert t.auto("esl/c/other.py", pk) == {"tests/c/test_c.py"}
    (tmp_path / "esl/a/low.py").unlink()                                      # 지운 모듈을 아직 쓰는 곳도 찾는다
    assert "tests/b/test_b.py" in ta.Tests(tmp_path).auto("esl/a/low.py", pk)


def test_version_files_run_version_match_tests(table):
    """VERSION 이나 CHANGELOG 만 바뀌어도 두 파일의 버전 일치 시험(backend·배포·화면)을 한다."""
    for f in ("VERSION", "CHANGELOG.md"):
        p = _plan(table, f)
        assert {"backend/tests/test_p3_ux.py", "tests/deploy/test_menu_deploy.py"} <= p.pytest and "src/__tests__/p3.test.tsx" in p.vitest, f
        assert not p.docs


def test_changed_test_helper_conftest_and_data(table):
    assert _plan(table, "tests/opt/test_deck.py").pytest == {"tests/opt/test_deck.py"}
    assert "tests/library/test_xcompare_jig_core.py" in _plan(table, "tests/library/xj_synth.py").pytest
    conf = _plan(table, "tests/deploy/conftest.py").pytest
    assert conf and all(x.startswith("tests/deploy/") for x in conf)
    data = _plan(table, "tests/opt/golden/opt_run_esl_bead.fem").pytest
    assert "tests/opt/test_deck.py" in data
    assert _plan(table, "tests/opt/test_removed.py").pytest == set()          # 지운 시험


def test_frontend(table):
    p = _plan(table, "frontend/src/pages/library/xcompare/XcompareView.tsx")
    jobs = {j.name: j for j in ta.make_jobs(p, table, False, [])}
    assert jobs["vitest 관련"].argv[-1] == "src/pages/library/xcompare/XcompareView.tsx" and "typecheck" in jobs
    assert _plan(table, "frontend/src/pages/removed.tsx").vitest_all
    assert _plan(table, "frontend/package.json").vitest_all


def test_jobs_split_keep_every_file_once_and_exclude_recorded(table):
    p = _plan(table, "esl/config.py")
    jobs = [j for j in ta.make_jobs(p, table, False, []) if "pytest" in j.argv]
    got = [x for j in jobs for x in j.argv if x.endswith(".py")]
    assert sorted(got) == sorted(p.pytest)
    assert max(j.size for j in jobs) <= ta.CHUNK
    assert all("not recorded_golden" in j.argv for j in jobs)
    assert not any("not recorded_golden" in j.argv for j in ta.make_jobs(p, table, True, []))


# ---------------------------------------------------------------- 명령 전체(작은 임시 저장소)
AREAS = """
docs: ["**/*.md"]
commands: {}
areas:
  lib: {why: x, match: ["lib/**"], pytest: [tests/a]}
  tests: {why: x, match: ["tests/**"], self: true}
"""


@pytest.fixture
def repo(tmp_path):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)
    for f, s in {"tests/areas.yaml": AREAS, "lib/m.py": "X = 1\n", "a.md": "a\n",
                 "tests/a/test_m.py": "import pytest\nfrom lib import m\ndef test_x():\n    assert m.X == 1\n"
                                      "@pytest.mark.recorded_golden\ndef test_rec():\n    assert 0\n"}.items():
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text(s)
    git("init", "-b", "main"), git("add", "."), git("commit", "-m", "0"), git("switch", "-c", "w")
    return tmp_path


def _run(repo, *a):
    return ta.main(["--root", str(repo), "--base", "main", *a])


def test_cli_exit_codes(repo, capsys, tmp_path_factory, monkeypatch):
    monkeypatch.setattr(ta.tempfile, "tempdir", str(tmp_path_factory.mktemp("logs")))      # 실패 기록을 /tmp 에 남기지 않게
    assert _run(repo) == 0
    assert "실행할 시험 없음" in capsys.readouterr().out
    (repo / "a.md").write_text("b\n")
    assert _run(repo) == 0
    assert "실행할 시험 없음" in capsys.readouterr().out
    (repo / "lib/m.py").write_text("X = 1  # 바뀜\n")
    assert _run(repo) == 0                                                    # 기록 시험은 제외되어 통과
    assert "1 passed, 1 deselected" in capsys.readouterr().out
    assert _run(repo, "--with-recorded") == 1
    (repo / "lib/m.py").write_text("X = 2\n")
    assert _run(repo, "--list") == 0
    assert _run(repo) == 1
    assert "실패 [tests/a]" in capsys.readouterr().out
    (repo / "other.py").write_text("")                                        # 추적 안 된 새 파일도 본다
    assert _run(repo) == 3
    out = capsys.readouterr().out
    assert "표에 없는 코드 파일: other.py" in out and "실패 [" not in out
    assert _run(repo, "--base", "no-such") == 2


def test_doe_stage_files_select_server_tests_of_entry():
    """stage_* 는 진입점 stages.py 로만 불리므로, 진입점이 바뀔 때 고르는 서버 시험을 모두 고른다."""
    t = _tests()
    server = lambda f: {x for x in t.auto(f, {}) if x.startswith(("backend/", "worker/"))}      # noqa: E731
    entry = server(ta.DOE_ENTRY)
    assert "worker/tests/test_doe_select_jobs.py" in entry
    stages = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "esl/doe").glob("stage_*.py"))
    assert len(stages) > 20
    for f in stages:
        assert entry - {f} <= server(f), f
