"""설정 기본값·예시 yaml 한 곳(D-0.26.1-2): 코어 DEFAULTS → pydantic → 예시 2개(틀에서 생성). 새 키·값 변경은 코드 기본값에만 적는다."""

from __future__ import annotations

import copy
import importlib.util
import os
import re
import shutil
import subprocess
import sys

import pytest
import yaml
from esl_test_support import REPO

EXAMPLES = {"dev": "config/esl_platform.example.yaml", "prod": "config/esl_platform.prod.example.yaml"}


def _gen():
    spec = importlib.util.spec_from_file_location("gen_config_examples", REPO / "scripts" / "gen_config_examples.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load(root, name):
    return yaml.safe_load((root / EXAMPLES[name]).read_text(encoding="utf-8"))


def test_examples_are_generated():
    for name, text in _gen().render_all().items():
        assert (REPO / EXAMPLES[name]).read_text(encoding="utf-8") == text, f"{name}: python scripts/gen_config_examples.py"


def test_pydantic_defaults_are_core_values_with_same_types():
    """repr 비교 = 60 과 60.0 도 구분(스냅샷 JSON·해시가 달라지지 않게)."""
    import esl.doe
    import esl.fsutil
    import esl.opt
    from esl_platform.core.config import PAICAD_DEFAULTS, BeadDoeCfg, FsRetryCfg, OptRunCfg

    def norm(v):
        return {k: norm(v[k]) for k in sorted(v)} if isinstance(v, dict) else repr(v)

    assert norm(BeadDoeCfg().model_dump()) == norm(esl.doe.DEFAULTS)
    assert norm(OptRunCfg().model_dump()) == norm(esl.opt.DEFAULTS)
    assert norm(FsRetryCfg().model_dump()) == norm(esl.fsutil.DEFAULTS)
    assert PAICAD_DEFAULTS == esl.doe.DEFAULT_COMMANDS and PAICAD_DEFAULTS is not esl.doe.DEFAULT_COMMANDS
    a = BeadDoeCfg()
    a.rank.jig.methods.append("x")                       # 목록 기본값은 사본 — 코어 DEFAULTS 를 바꾸지 않음
    assert "x" not in esl.doe.DEFAULTS["rank"]["jig"]["methods"] and "x" not in BeadDoeCfg().rank.jig.methods


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_snapshot_from_example_equals_code_defaults(name):
    """예시 설정으로 만든 작업 스냅샷용 설정 = 코드 기본값 + enabled."""
    import esl.doe
    import esl.opt
    from esl_platform.core.config import bead_doe_settings, load_config_dict, opt_settings

    d = _load(REPO, name)
    d["core"]["config_path"], d["library"]["config_path"] = "esl.example.yaml", "library.example.yaml"
    lc = load_config_dict(d, environ={}, base_dir=str(REPO / "config"))
    assert lc.ok, lc.errors()
    assert bead_doe_settings(lc.settings) == {**esl.doe.settings(None), "enabled": True}
    assert opt_settings(lc.settings) == {**esl.opt.settings(None), "enabled": True}


def test_new_default_key_reaches_both_examples_in_place():
    g = _gen()
    d = copy.deepcopy(g.code_defaults())
    before = {k: yaml.safe_load(v) for k, v in g.render_all(d).items()}
    d["bead_doe"]["rank"]["jig"]["new_tol"] = 1e-7       # 깊은 절, 뒤에 다른 절이 이어짐
    d["bead_doe"]["new_block"] = {"on": True, "names": ["a b", "c"]}
    d["bead_doe"]["run"]["new_n"] = 3                    # 한 줄 묶음(run: @)
    d["new_top"] = None
    for name, text in g.render_all(d).items():
        want = copy.deepcopy(before[name])
        want["bead_doe"]["rank"]["jig"]["new_tol"] = 1e-7
        want["bead_doe"]["new_block"] = {"on": True, "names": ["a b", "c"]}
        want["bead_doe"]["run"]["new_n"] = 3
        want["new_top"] = None
        assert yaml.safe_load(text) == want, name


def test_new_core_key_end_to_end(tmp_path):
    """저장소 사본에서: 값은 코어 DEFAULTS 한 곳, pydantic 에는 형·범위 선언(값 없음) → 생성기 실행 → 예시 2개·로더에 반영."""
    skip = shutil.ignore_patterns("__pycache__", "tests")
    for p in ("esl", "backend/esl_platform", "worker/esl_worker", "config", "packages/beadgraph/src", "resources"):
        shutil.copytree(REPO / p, tmp_path / p, ignore=skip)
    (tmp_path / "scripts").mkdir()
    shutil.copy(REPO / "scripts" / "gen_config_examples.py", tmp_path / "scripts")
    shutil.copy(REPO / "VERSION", tmp_path)

    def edit(rel, old, new):
        p = tmp_path / rel
        t = p.read_text(encoding="utf-8")
        assert t.count(old) == 1, (rel, old)
        p.write_text(t.replace(old, new), encoding="utf-8")

    edit("esl/doe/__init__.py", '"rank": {"ratio_tol": 1e-6,', '"rank": {"zz_new": 0.25, "ratio_tol": 1e-6,')
    edit("backend/esl_platform/core/config.py", '    ratio_tol: float = _doe("rank.ratio_tol"',
         '    zz_new: float = _doe("rank.zz_new", ge=0)\n    ratio_tol: float = _doe("rank.ratio_tol"')
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(tmp_path / p) for p in
                                                       ("packages/beadgraph/src", "backend", "worker", "."))}

    def run(*a):
        return subprocess.run([sys.executable, str(tmp_path / "scripts" / "gen_config_examples.py"), *a],
                              capture_output=True, text=True, env=env, cwd=tmp_path)

    r = run("--check")
    assert r.returncode == 1 and "최신이 아닙니다" in r.stderr, r.stderr
    r = run()
    assert r.returncode == 0, r.stderr
    assert run("--check").returncode == 0
    for name in EXAMPLES:
        want = _load(REPO, name)
        want["bead_doe"]["rank"]["zz_new"] = 0.25
        assert _load(tmp_path, name) == want, name
    r = subprocess.run([sys.executable, "-c", "from esl_platform.core.config import *; import esl_platform\n"
                        "c = load_config('config/esl_platform.example.yaml', environ={}); assert c.ok, c.errors()\n"
                        "print(bead_doe_settings(c.settings)['rank']['zz_new'], esl_platform.__file__)"],
                       capture_output=True, text=True, env=env, cwd=tmp_path)
    assert r.returncode == 0 and r.stdout.startswith(f"0.25 {tmp_path}"), r.stdout + r.stderr


def test_template_rejects_duplicate_values_and_unknown_keys():
    g = _gen()
    d = {"a": {"x": 1, "y": 2.0}}
    assert yaml.safe_load(g.render("a:\n  x: 5\n  #- y\n", "dev", d)) == {"a": {"x": 5}}
    for bad in ("a:\n  x: 1\n", "a:\n  z: @\n", "a:\n  x: @\n  x: 3\n", "a:\n  #- z\n", "#@test\na: @\n"):
        with pytest.raises(g.TemplateError):
            g.render(bad, "dev", d)
    t = "a:\n#@dev\n  x: 7\n#@prod\n  x: @\n#@all\n  # y: @  # 선택\n"
    assert yaml.safe_load(g.render(t, "dev", d)) == {"a": {"x": 7}}
    assert yaml.safe_load(g.render(t, "prod", d)) == {"a": {"x": 1}} and "# y: 2.0" in g.render(t, "prod", d)


@pytest.mark.parametrize("v", [1e-6, 7.85e-9, 1e20, 0.1, 3, True, None, "null", "1", "yes", "a: b", 'q"x', "it's \\d", "", [], {},
                               [None, 1.0, "x y"], {"k": [["a/b", "c"]], "on": False}])
def test_flow_values_round_trip(v):
    got = yaml.safe_load("k: " + _gen().flow(v))["k"]
    assert got == v and type(got) is type(v)


def test_template_is_not_deployed():
    """설치·묶음은 예시 파일 이름을 직접 적어 쓴다 — 틀은 배포 대상이 아니고 찾는 규칙에도 걸리지 않는다."""
    for p in ("collect-offline.sh", "collect-offline.ps1", "install-common.ps1", "install.ps1", "setup.ps1", "setup_config.py"):
        t = (REPO / "deploy" / p).read_text(encoding="utf-8-sig")
        assert ".tmpl" not in t and not re.search(r"config[/\\]\*", t.replace("config/*.example.yaml 이 있는", "")), p
