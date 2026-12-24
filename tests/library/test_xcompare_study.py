"""v0.25.3 종합분석 v2 ↔ 강성 스터디 — V-0253-1 나머지 절반(스터디 d000 per_esl 과 상대 1e-12)·V-0253-26 전용 시험
(계약 esl_library_analysis_v2.md §10.1·§10.3, §15.3 — Verifier Minor 7).

- V-1: 같은 라이브러리 항목 2개로 강성 스터디(같은 모델 ①, 순위 = 풀이, 평가 영역 = 자유 모서리 제외)를 d000 까지 실제로
  돌리고(bd_input → bd_loads → bd_matrix → bd_eval d000), 그 ``run/designs/d000/result.json`` per_esl 의 C · umax_ev 와
  종합분석 v2 ``self`` 칸(같은 솔버·반력 임계·평가 영역 = 스터디 Ctx 에서 그대로)을 비교.
- V-26: §3.2 로 스터디에서 꺼낸 배치 판정(``step_graph.placement_of``) = 062dfd7c ``stage_load._lt_decide_placement`` 기록 골든
  (``golden/v0252_placement.json`` — 판정·정보 문구 글자까지). 스터디 기존 골든 묶음(depth_section·jig_grid·pos_u·v0252·vbead·
  lt_modes·load_transfer·step_graph_fixed·transfer_plan)은 tests/doe 에서 그대로 돈다(공용 함수 무변경).
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOE_TESTS = os.path.join(os.path.dirname(HERE), "doe")
if DOE_TESTS not in sys.path:
    sys.path.insert(0, DOE_TESTS)

from esl.doe import stage_load  # noqa: E402
from esl.doe import stages as stg  # noqa: E402
from esl.doe import step_graph as sg  # noqa: E402
from esl.library import _util as U  # noqa: E402
from esl.library import entry as en  # noqa: E402
from esl.library import xcompare as xc  # noqa: E402

ER = {"mode": "exclude_free_edges", "free_edge_mm": 20.0, "boxes": []}


def test_v01_self_cell_equals_study_d000_per_esl(tmp_path):
    import synth_doe as sd
    import test_jig_stages as T
    mesh, doe = T.build_same(tmp_path, neighbors=False)
    doe = {k: v for k, v in doe.items() if k != "load_transfer"}
    doe["rank"] = {"schema": 2, "metric": "solve", "lin_form": "ritz", "lin_valid": 0.3, "imbalance_warn": 0.02,
                   "eval_region": ER}
    out = str(tmp_path / "_doe")

    def run(stage, **kw):
        return stg.run_stage({"stage": stage, "out": out, "doe": {**doe, **kw}}, lambda s: None)
    run("bd_input")
    sd.write_extract(os.path.join(out, "prep", "extract"), sd.features_doc(mesh, 1))
    run("bd_loads")
    run("bd_matrix", rev=1, spec=T.SP)
    assert run("bd_eval", rev=1, design="d000")["status"] == "OK"
    per = {p["entry_id"]: p for p in U.read_json(os.path.join(out, "run", "designs", "d000", "result.json"))["per_esl"]}
    c = stg.Ctx({"stage": "x", "out": out, "doe": doe})
    es = []
    for e in doe["entries"]:
        le = en.load(e["dir"], raw=True)
        r = le.raw                                         # 합성 항목 meta 에 없는 메시 지문만 채움(스터디는 안 씀)
        le.meta["mesh_sha256"] = U.sha256_arrays(r["node_id"], r["x0"], r["conn"], r["elem_type"], r["thickness"])
        le.meta["model"] = {**(le.meta.get("model") or {}), "version": "v001"}
        es.append(le)
    env = {"solver": c.solver_cfg(), "reaction_warn": c.cfg["solve"]["reaction_warn"], "eval_region": ER}
    doc, _ = xc.run(es, None, {"thresholds": None}, env)
    assert len(doc["designs"]) == 1 and {x["load"] for x in doc["cells"]} == set(per) == {"E0", "E1"}
    for cell in doc["cells"]:
        p = per[cell["load"]]
        assert cell["relation"] == "self"
        assert cell["C"] == pytest.approx(p["C"], rel=1e-12, abs=0)
        assert cell["umax"] == pytest.approx(p["umax_ev"], rel=1e-12, abs=0)
        assert p["umax_ev"] < p["umax"]                     # 평가 영역이 실제로 줄였는지


def test_v26_placement_same_as_v0252_study():
    g = json.load(open(os.path.join(HERE, "golden", "v0252_placement.json"), encoding="utf-8"))
    assert len(g["cases"]) >= 12
    for case in g["cases"]:
        pl, info = stage_load._lt_decide_placement(None, {"placement": case["placement"]}, None, None, 1.0, case["fc"])
        assert U.jsonable(pl) == case["pl"] and list(info) == case["info"], case
        if case["placement"] == "auto":
            assert U.jsonable(sg.placement_of(case["fc"])) == case["pl"]
