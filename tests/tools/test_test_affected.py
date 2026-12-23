"""scripts/test_affected.py 와 영역 표 tests/areas.yaml."""
from __future__ import annotations

import functools
import importlib.util
import subprocess
import sys
from pathlib import Path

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
    p = _plan(table, "docs/decisions.md", "CHANGELOG.md", "work/x.png", "tests/doe/vbead_accuracy.md")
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
    leaf = _plan(table, "esl/verify/redrop.py").pytest
    assert "tests/verify/test_redrop.py" in leaf and not any(x.startswith("tests/pipeline/") for x in leaf)


def test_direct_importers_are_added(table):
    """표에 없는 경로라도 바뀐 모듈을 직접 import 하는 시험은 들어간다."""
    p = _plan(table, "esl/geom/defeature.py")
    assert "tests/geom/test_defeature.py" in p.pytest
    assert "tests/pipeline/test_source_exclusion.py" in _plan(table, "worker/esl_worker/bf_ondemand.py").pytest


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
