"""v0.25.3 접점 고정(계약 esl_library_analysis_v2.md §7.1·§11): xcompare.json 스키마·npz 키·run/build/write 서명 +
예시 fixture(tests/library/fixtures/xcompare — B1·F1 이 씀)가 스키마와 맞는지."""
import inspect
import os

import numpy as np

from esl.library import _util as U
from esl.library import narrate, report_analysis, xcompare

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "xcompare")


def test_signatures():
    assert list(inspect.signature(xcompare.run).parameters) == ["entries", "target", "opts", "env"]
    assert list(inspect.signature(narrate.build).parameters) == ["doc", "messages", "cfg"]
    p = inspect.signature(report_analysis.write).parameters
    assert "xc" in p and p["xc"].default is None


def test_fixture_matches_schema():
    doc = U.read_json(os.path.join(FIX, "xcompare.json"))
    assert doc["schema"] == xcompare.SCHEMA and tuple(doc) == xcompare.DOC_KEYS and doc["status"] in xcompare.STATUSES
    for d in doc["designs"]:
        assert set(xcompare.DESIGN_KEYS) <= set(d)
    for x in doc["loads"]:
        assert set(xcompare.LOAD_KEYS) <= set(x)
    for c in doc["cells"]:
        assert set(xcompare.CELL_KEYS) <= set(c) and c["kind"] in xcompare.KINDS
    for r in doc["rows"]:
        assert set(xcompare.ROW_KEYS) <= set(r)
    for r in doc["cols"]:
        assert set(xcompare.COL_KEYS) <= set(r)
    for r in doc["pairs_load"]:
        assert set(xcompare.PAIR_LOAD_KEYS) <= set(r)
    for r in doc["pairs_design"]:
        assert set(xcompare.PAIR_DESIGN_KEYS) <= set(r)
    for s in doc["summary"]["sentences"] + [doc["summary"]["limit"]]:
        assert set(xcompare.SENTENCE_KEYS) <= set(s)
    arr = U.load_npz(os.path.join(FIX, "xcompare.npz"))
    assert set(xcompare.NPZ_KEYS) <= set(arr)
    K, D = len(doc["loads"]), len(doc["designs"])
    assert arr["grid_F"].shape[:2] == (K, D) and arr["grid_F"].shape[-1] == 3 and arr["grid_u"].shape[:2] == (K, D)
    for d in doc["designs"]:
        assert xcompare.OUTLINE_PREFIX + d["id"] in arr
    f = xcompare.fields(doc, arr, [(doc["cells"][0]["load"], doc["cells"][0]["design"])])
    assert f["grid"]["nx"] == arr["grid_F"].shape[2] and len(f["cells"]) == 1
    assert np.isclose(f["range"]["u"], arr["grid_u"][0, 0].max())


def test_plan_tables_valid():
    xcompare.check_plan()
