"""v0.25.4 B1 — 라이브러리 비교 출처 API(계약 esl_library_xcompare_jig.md §8.2·§10, V-0254-31~34·36).

계산 없이 분석 폴더에 xcompare.json·xcompare_jig_spring.json·xcompare_sources.json 을 직접 심어 API 만 시험한다.
"""

from __future__ import annotations

import copy
import json
import os

import numpy as np
import pytest
from esl_test_support import H
from p2_support import seed_entry, seed_run
from test_v0253_b1_xcompare_api import (  # noqa: F401 - 같은 합성 문서·고정물(fixture 포함) 재사용
    NX, NY, R, URL, W, _arrays, _code, _doc, _res, case, settings_dict)

JIG_SENT = {"id": "S-SRC", "level": "warn", "code": "SRC_DIFF", "text": "하중 출처에 따라 판정이 다릅니다.",
            "refs": {"cells": [], "pairs": []}}


def _index(loads, **over):
    doc = {"schema": "esl/xcompare_sources/1", "created_at": "2026-12-16T00:00:00+00:00", "default": "jig_spring",
           "effective": "jig_spring", "order": ["jig_spring", "full"],
           "items": [{"key": "full", "label": "전 노드 ESL", "short": "전 노드", "status": "ok", "file": "xcompare.json",
                      "npz": "xcompare.npz", "n_loads": len(loads), "n_loads_ok": len(loads), "n_cells_ok": 3, "n_cells_ref": 0},
                     {"key": "jig_spring", "label": "지그 스프링", "short": "지그", "status": "ok",
                      "file": "xcompare_jig_spring.json", "npz": "xcompare_jig_spring.npz", "n_loads": len(loads),
                      "n_loads_ok": len(loads), "n_cells_ok": 3, "n_cells_ref": 1},
                     {"key": "jig_disp", "label": "지그 변위", "short": "지그 변위", "status": "skipped",
                      "reason": {"code": "XC_JIG_NO_SOURCE", "text": "자료 없음"}, "file": "xcompare_jig_disp.json", "npz": None,
                      "n_loads": len(loads), "n_loads_ok": 0, "n_cells_ok": 0, "n_cells_ref": 0}],     # 코어 꼴(파일 = 건너뜀 문서)
           "agree": [{"a": "jig_spring", "b": "full", "verdict": "diff", "best_a": "D2", "best_b": "D1", "rows_n": 2,
                      "rows_flip": []}],
           "sentence": JIG_SENT, "stats": {"seconds": 1.0, "n_factorizations": 6}}
    doc.update(over)
    return doc


def _jig_doc(loads, designs):
    d = _doc(loads, designs, source="jig_spring")
    d["summary"]["sentences"].insert(1, JIG_SENT)
    d["source_compare"] = {"a": "jig_spring", "b": "full", "verdict": "diff"}
    d["inputs"] = {**d["inputs"], "force_unit": "N", "jig": {"cell_mm": 3.0, "tie_force": True, "methods": ["spring"]}}
    d["cells"] = [{**c, "C": c["C"] * 10, "jig": {"relation": "case"}} for c in d["cells"]]
    d["summary"]["limit"] = {**d["summary"]["limit"], "code": "LIMIT_JIG_SPRING"}
    return d


def _seed(client, engine, case, esl_root, *, base=True, jig=True, index=True):
    runs = [seed_run(engine, case["id"]) for _ in range(2)]
    ents = [seed_entry(engine, case["id"], r["run_id"], esl_root=str(esl_root), grid=(NX, NY), scene_no=i + 1)
            for i, r in enumerate(runs)]
    r = client.post(URL, json={"project_id": "p-1", "filters": {"entry_ids": ents}}, headers=W)
    assert r.status_code == 201, r.text
    a = r.json()
    loads, designs = tuple(ents), ("D1", "D2")
    d = a["folder_path"]
    os.makedirs(d, exist_ok=True)
    if base:
        json.dump(_doc(loads, designs), open(os.path.join(d, "xcompare.json"), "w", encoding="utf-8"), ensure_ascii=False)
        np.savez(os.path.join(d, "xcompare.npz"), **_arrays(loads, designs))
    if jig:
        json.dump(_jig_doc(loads, designs), open(os.path.join(d, "xcompare_jig_spring.json"), "w", encoding="utf-8"),
                  ensure_ascii=False)
        arr = _arrays(loads, designs)
        arr["grid_u"] = arr["grid_u"] * 3.0                       # 출처별로 다른 배열
        np.savez(os.path.join(d, "xcompare_jig_spring.npz"), **arr)
    if index:
        json.dump(_index(loads), open(os.path.join(d, "xcompare_sources.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return a, loads, designs


# ---------------------------------------------------------------- V-0254-31
def test_v31_xcompare_source_query(client, engine, case, esl_root, monkeypatch):
    a, loads, designs = _seed(client, engine, case, esl_root)
    u = f"{URL}/{a['id']}/xcompare"
    plain = client.get(u, headers=R)
    assert plain.status_code == 200
    body = plain.json()
    assert "source_compare" not in body and body["source"] == "full"        # 쿼리 없음 = v0.25.3 응답과 같은 본문(새 키 없음)
    assert client.get(u, params={"source": "full"}, headers=R).json() == body
    r = client.get(u, params={"source": "jig_spring"}, headers=R)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["source"] == "jig_spring" and j["source_compare"]["verdict"] == "diff"
    assert j["inputs"]["force_unit"] == "N" and j["cells"][0]["jig"] == {"relation": "case"}      # 새 키 그대로
    assert any(s["id"] == "S-SRC" for s in j["summary"]["sentences"])
    # 모르는 키 · later · 형식 오류 = 422 XC_SOURCE_UNAVAILABLE
    for bad in ("jig", "later", "bforce", "JIG_SPRING", "../x", "a b"):
        r = client.get(u, params={"source": bad}, headers=R)
        assert r.status_code == 422 and _code(r) == "XC_SOURCE_UNAVAILABLE", bad
    # 색인에 있으나 파일이 없음 = 404 XC_NOT_AVAILABLE(status skipped 출처 — 파일 없음)
    r = client.get(u, params={"source": "jig_disp"}, headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"
    os.remove(os.path.join(a["folder_path"], "xcompare_jig_spring.json"))
    r = client.get(u, params={"source": "jig_spring"}, headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"
    # 권한
    assert client.get(u, params={"source": "full"}, headers=H("tok-nonmember")).status_code == 403
    assert client.get(u, params={"source": "full"}).status_code == 401
    assert client.get(u, params={"source": "full"}, headers=H("tok-general")).status_code == 200


def test_v31_v0253_analysis_source_query(client, engine, case, esl_root, monkeypatch):
    """색인 없는(v0.25.3·전 노드만) 분석: 쿼리 없음 = 지금 그대로, 코어가 켠 출처 키 + 파일 없음 = 404, 그 밖 = 422."""
    from esl_worker import core_adapter

    a, _, _ = _seed(client, engine, case, esl_root, jig=False, index=False)
    u = f"{URL}/{a['id']}/xcompare"
    assert client.get(u, headers=R).status_code == 200
    monkeypatch.setattr(core_adapter, "xcompare_source_keys", lambda: ["full", "jig_spring", "jig_disp"])
    r = client.get(u, params={"source": "jig_spring"}, headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"
    r = client.get(u, params={"source": "jig"}, headers=R)
    assert r.status_code == 422 and _code(r) == "XC_SOURCE_UNAVAILABLE"
    # 옛 분석(xcompare.json 도 없음) + full = 404
    b, _, _ = _seed(client, engine, case, esl_root, base=False, jig=False, index=False)
    r = client.get(f"{URL}/{b['id']}/xcompare", params={"source": "full"}, headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"


# ---------------------------------------------------------------- V-0254-32
def test_v32_sources_index(client, engine, case, esl_root):
    a, loads, _ = _seed(client, engine, case, esl_root)
    r = client.get(f"{URL}/{a['id']}/xcompare/sources", headers=R)
    assert r.status_code == 200, r.text
    d = r.json()
    ref = _index(loads)
    assert d["schema"] == "esl/xcompare_sources/1" and d["default"] == "jig_spring" and d["effective"] == "jig_spring"
    assert d["order"] == ref["order"]
    assert [i["key"] for i in d["items"]] == ["full", "jig_spring", "jig_disp"]
    assert d["items"][2]["status"] == "skipped" and d["items"][2]["reason"]["code"] == "XC_JIG_NO_SOURCE"
    assert d["agree"] == ref["agree"] and d["sentence"]["id"] == "S-SRC" and d["stats"] == ref["stats"]
    assert client.get(f"{URL}/{a['id']}/xcompare/sources", headers=H("tok-nonmember")).status_code == 403
    # v0.25.3 분석(색인 없음) = 404 XC_NOT_AVAILABLE
    b, _, _ = _seed(client, engine, case, esl_root, jig=False, index=False)
    r = client.get(f"{URL}/{b['id']}/xcompare/sources", headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"


# ---------------------------------------------------------------- V-0254-33
def test_v33_fields_source(client, engine, case, esl_root):
    a, loads, designs = _seed(client, engine, case, esl_root)
    f = f"{URL}/{a['id']}/xcompare/fields"
    cells = f"{loads[0]}:{designs[0]},{loads[1]}:{designs[0]}"
    full = client.get(f, params={"cells": cells}, headers=R)
    jig = client.get(f, params={"cells": cells, "source": "jig_spring"}, headers=R)
    assert full.status_code == jig.status_code == 200, jig.text
    assert client.get(f, params={"cells": cells, "source": "full"}, headers=R).json() == full.json()
    assert jig.json()["cells"][0]["u"] != full.json()["cells"][0]["u"]          # 출처별 다른 배열
    assert jig.json()["range"]["u"] == 3 * full.json()["range"]["u"]
    # 그 출처에서 빈 칸 = 404(전 노드에선 있는 칸이어도)
    d = json.load(open(os.path.join(a["folder_path"], "xcompare_jig_spring.json"), encoding="utf-8"))
    d["cells"][0] = {**d["cells"][0], "skipped": {"code": "XC_JIG_NO_SOURCE", "text": "자료 없음"}}
    json.dump(d, open(os.path.join(a["folder_path"], "xcompare_jig_spring.json"), "w", encoding="utf-8"), ensure_ascii=False)
    first = f"{d['cells'][0]['load']}:{d['cells'][0]['design']}"
    assert client.get(f, params={"cells": first}, headers=R).status_code == 200
    r = client.get(f, params={"cells": first, "source": "jig_spring"}, headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"
    r = client.get(f, params={"cells": cells, "source": "jig"}, headers=R)
    assert r.status_code == 422 and _code(r) == "XC_SOURCE_UNAVAILABLE"
    os.remove(os.path.join(a["folder_path"], "xcompare_jig_spring.npz"))        # npz 없음 = 404
    r = client.get(f, params={"cells": f"{loads[1]}:{designs[0]}", "source": "jig_spring"}, headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"


# ---------------------------------------------------------------- V-0254-34
def test_v34_result_xcompare_source_keys():
    from esl_worker import register

    loads, designs = ("L1", "L2"), ("D1", "D2")
    base = register._analysis_summary(_res(), None, _doc(loads, designs))
    assert set(base["xcompare"]) == {"status", "n_loads", "n_designs", "base_design", "headline"}   # 색인 없음 = 새 키 없음
    idx, jd = _index(loads), _jig_doc(loads, designs)
    out = register._analysis_summary(_res(), None, _doc(loads, designs), idx, jd)["xcompare"]
    assert out["source"] == "jig_spring"
    assert out["sources"] == [{"key": "full", "label": "전 노드 ESL", "status": "ok"},
                              {"key": "jig_spring", "label": "지그 스프링", "status": "ok"},
                              {"key": "jig_disp", "label": "지그 변위", "status": "skipped"}]
    # D-0.25.4-23 대표 문장: 설계안 판정(S-BEST) 이 S-SRC(범위 문장 바로 다음)보다 앞선다
    assert [x["id"] for x in jd["summary"]["sentences"]][:3] == ["S-SCOPE", "S-SRC", "S-BEST"]
    assert out["headline"] == "D2 가 유리합니다." and out["status"] == "ok"
    # headline = effective 출처 문서의 대표 문장 — 전 노드 문서와 다르게
    jd2 = copy.deepcopy(jd)
    jd2["summary"]["sentences"][2:] = [{"id": "S-BEST", "level": "good", "code": "BEST", "text": "지그 기준으로 D1 이 유리합니다.", "refs": {}}]
    assert register._analysis_summary(_res(), None, _doc(loads, designs), idx, jd2)["xcompare"]["headline"] == \
        "지그 기준으로 D1 이 유리합니다."
    # 판정 문장이 없으면 범위·출처 문장(S-SCOPE·S-SRC·S-SRCMISS)을 뺀 첫 문장, 그것도 없으면 첫 문장
    jd3 = copy.deepcopy(jd)
    miss = {"id": "S-SRCMISS", "level": "warn", "code": "SRC_MISSING_LOADS", "text": "자료 없는 하중 1개.", "refs": {}}
    wl = {"id": "S-WLOAD", "level": "info", "code": "WORST_LOAD", "text": "최대 변위가 가장 큰 하중은 L1 입니다.", "refs": {}}
    jd3["summary"]["sentences"][2:] = [miss, wl]
    assert register._analysis_summary(_res(), None, _doc(loads, designs), idx, jd3)["xcompare"]["headline"] == wl["text"]
    jd3["summary"]["sentences"][2:] = [miss]
    assert register._analysis_summary(_res(), None, _doc(loads, designs), idx, jd3)["xcompare"]["headline"] == \
        jd3["summary"]["sentences"][0]["text"]
    # effective = full 이면 전 노드 문서 그대로
    idx_full = _index(loads, effective="full")
    o2 = register._analysis_summary(_res(), None, _doc(loads, designs), idx_full, _doc(loads, designs))["xcompare"]
    assert o2["source"] == "full" and o2["headline"] == "D2 가 유리합니다."


def test_v34_register_reads_index_and_api(client, engine, case, esl_root):
    import sqlalchemy as sa
    from esl_platform.core.repositories import library as lib_repo
    from esl_worker import register

    a, loads, designs = _seed(client, engine, case, esl_root)
    json.dump({**_res(), "analysis_id": a["id"]}, open(os.path.join(a["folder_path"], "analysis.json"), "w", encoding="utf-8"))
    with engine.begin() as conn:
        job = dict(conn.execute(sa.text("select * from jobs where id=:i"), {"i": a["job"]["id"]}).mappings().one())
        register.register_lib_analyze(conn, job, None, a["folder_path"])
        assert lib_repo.get_analysis(conn, a["id"])["result"]["xcompare"]["source"] == "jig_spring"
    got = client.get(f"{URL}/{a['id']}", headers=R).json()["result"]["xcompare"]
    assert got["source"] == "jig_spring" and [s["key"] for s in got["sources"]] == ["full", "jig_spring", "jig_disp"]
    # 색인 없는 분석 응답에는 새 키 없음
    b, _, _ = _seed(client, engine, case, esl_root, jig=False, index=False)
    json.dump({**_res(), "analysis_id": b["id"]}, open(os.path.join(b["folder_path"], "analysis.json"), "w", encoding="utf-8"))
    with engine.begin() as conn:
        job = dict(conn.execute(sa.text("select * from jobs where id=:i"), {"i": b["job"]["id"]}).mappings().one())
        register.register_lib_analyze(conn, job, None, b["folder_path"])
    gb = client.get(f"{URL}/{b['id']}", headers=R).json()["result"]["xcompare"]
    assert "source" not in gb and "sources" not in gb


# ---------------------------------------------------------------- V-0254-36 묶음 zip 목록 · 파일 종류
def test_v36_bundle_lists(client, engine, case, esl_root, tmp_path):
    from esl_platform.api.services import bundle

    a, loads, _ = _seed(client, engine, case, esl_root)
    d = a["folder_path"]
    csv = {rel for _, rel in bundle.analysis_files(d, ["csv"])}
    assert {"xcompare.json", "xcompare_jig_spring.json", "xcompare_sources.json"} <= csv
    assert not any(r.endswith(".npz") for r in csv)
    raw = {rel for _, rel in bundle.analysis_files(d, ["raw"])}
    assert {"xcompare.npz", "xcompare_jig_spring.npz"} <= raw
    assert "xcompare_jig_spring.json" not in {rel for _, rel in bundle.analysis_files(d, ["report"])}
    # ["full"] 만 계산한 분석(출처 파일 없음) = 목록 불변
    b, _, _ = _seed(client, engine, case, esl_root, jig=False, index=False)
    assert {rel for _, rel in bundle.analysis_files(b["folder_path"], ["csv"])} == {"xcompare.json"}
    assert {rel for _, rel in bundle.analysis_files(b["folder_path"], ["raw"])} == {"xcompare.npz"}
    kinds = {f["rel"]: f["kind"] for f in client.get(f"{URL}/{a['id']}/files", headers=R).json()}
    assert kinds["xcompare_jig_spring.json"] == kinds["xcompare_sources.json"] == kinds["xcompare_jig_spring.npz"] == "analysis"


def test_xcompare_env_has_jig_blocks_from_settings(app_ctx):
    """작업 params xcompare_env 새 키 2개 — 스터디 설정(rank.jig · rank.jig_grid)을 그대로(복제·리터럴 없음)."""
    from esl_platform.api.services import doe
    from esl_platform.api.services import library as lib_svc

    env = lib_svc.xcompare_env(app_ctx)
    c = doe.cfg(app_ctx)
    rk = c["rank"]
    assert env["jig"] == {k: rk["jig"][k] for k in ("normal_kink_deg", "aux321_dup_deg", "aux_reaction_warn")}
    assert env["jig_grid"] == json.loads(json.dumps(rk["jig_grid"]))
    assert env["jig_grid"]["tie_force"]["enabled"] is True and env["jig_grid"]["cell_mm"] > 0
