"""V-0254-24(계약 esl_library_xcompare_jig.md §3.1·§12.2): 격자 지그 꺼내기(esl/doe/jig_grid.py) 뒤에도 스터디 산출물 전부가
d3cc5d9f(v0.25.3) 코드로 기록한 지문(tests/doe/golden_v0254_c1/golden.json — 다시 기록 금지)과 바이트 같음."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_v0254_c1"))
import golden_jgx as GX  # noqa: E402


@pytest.mark.recorded_golden
@pytest.mark.parametrize("case", GX.CASES)
def test_v0254_jig_grid_study_bytes(tmp_path, monkeypatch, case):
    gold = GX.load()
    exp = gold["cases"][case]
    got = GX.compute(case, str(tmp_path), monkeypatch)
    for k in gold["unstable"].get(case, []):
        got.pop(k, None)
    assert sorted(got) == sorted(exp)
    diff = [k for k in exp if got[k] != exp[k]]
    assert not diff, diff
