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


# ---------------------------------------------------------------- v0.25.4 접점(esl_library_xcompare_jig.md §13 접점 1~5)
def test_v0254_contact_signatures():
    from esl.library import cli, settings
    assert list(inspect.signature(xcompare.load).parameters) == ["out_dir", "source"]
    assert list(inspect.signature(xcompare.save).parameters) == ["doc", "arrays", "out_dir", "writer", "source"]
    assert list(inspect.signature(xcompare.load_sources).parameters) == ["out_dir"]
    assert list(inspect.signature(xcompare.save_sources).parameters) == ["idx", "out_dir", "writer"]
    assert list(inspect.signature(xcompare.fields).parameters) == ["doc", "arrays", "cells", "max_cells"]
    assert list(inspect.signature(cli.xcompare_stage).parameters) == ["out_dir", "writer", "entries", "target", "analysis_res",
                                                                       "cfg", "env", "base_design", "enabled", "echo"]
    assert {"jig", "jig_grid"} <= set(cli.xcompare_env())
    assert settings.xcompare_sources({}) == settings.XCOMPARE_SRC_DEFAULTS
    p = inspect.signature(report_analysis.write).parameters
    assert "xc_sources" in p and p["xc_sources"].default is None
    assert {"XC_JIG_NO_SOURCE", "XC_JIG_FAILED", "XC_JIG_BUDGET", "XC_SOURCE_UNAVAILABLE", "XC_NOT_AVAILABLE"} <= \
        set(xcompare.REASONS)
    assert xcompare.file_names(None) == ("xcompare.json", "xcompare.npz")
    assert xcompare.file_names("jig_spring") == ("xcompare_jig_spring.json", "xcompare_jig_spring.npz")
    assert xcompare.source_ok("jig_spring") and xcompare.source_ok("jig_disp") and not xcompare.source_ok("jig")


def test_v0254_fixture_matches_schema():
    j = U.read_json(os.path.join(FIX, "xcompare_jig_spring.json"))
    assert j["schema"] == xcompare.SCHEMA and tuple(j)[:len(xcompare.DOC_KEYS)] == xcompare.DOC_KEYS
    assert j["source"] == "jig_spring" and set(j["source_compare"]) == set(xcompare.AGREE_KEYS)
    assert set(xcompare.INPUTS_JIG_KEYS) <= set(j["inputs"]["jig"]) and "force_unit" in j["inputs"]
    for x in j["loads"]:
        assert set(xcompare.LOAD_JIG_KEYS) <= set(x["jig"]) and x["jig"]["status"] in xcompare.LOAD_JIG_STATUSES
    for c in j["cells"]:
        if c.get("jig"):
            assert set(xcompare.CELL_JIG_KEYS) <= set(c["jig"]) and c["jig"]["via"] in xcompare.CELL_JIG_VIA
        if c.get("jig_map"):
            assert set(xcompare.JIG_MAP_KEYS) <= set(c["jig_map"])
    assert any(c.get("jig_map") for c in j["cells"]) and any((c.get("jig") or {}).get("via") == "case" for c in j["cells"])
    assert any((c.get("skipped") or {}).get("code") == "XC_JIG_NO_SOURCE" for c in j["cells"])
    ids = [s["id"] for s in j["summary"]["sentences"]]
    assert "S-SRC" in ids and "S-SRCMISS" in ids
    idx = U.read_json(os.path.join(FIX, "xcompare_sources.json"))
    assert idx["schema"] == xcompare.SOURCES_SCHEMA and tuple(idx) == xcompare.SOURCES_DOC_KEYS
    for it in idx["items"]:
        assert tuple(it) == xcompare.SOURCE_ITEM_KEYS
    for a in idx["agree"]:
        assert tuple(a) == xcompare.AGREE_KEYS and a["verdict"] in xcompare.AGREE_VERDICTS
    s_src = next(s for s in j["summary"]["sentences"] if s["id"] == "S-SRC")
    assert idx["sentence"] == s_src                                   # 같은 글자 한 곳(§6.3)
    arr = U.load_npz(os.path.join(FIX, "xcompare_jig_spring.npz"))
    assert set(xcompare.NPZ_KEYS) <= set(arr)
    jf = U.read_json(os.path.join(FIX, "xcompare_jig_spring_fields.json"))
    assert len(jf["cells"]) == sum(1 for c in j["cells"] if not c.get("skipped"))
    full = U.read_json(os.path.join(FIX, "xcompare.json"))
    assert "source_compare" not in full
