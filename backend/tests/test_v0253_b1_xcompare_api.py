"""v0.25.3 B1 — 라이브러리 종합분석 v2 백엔드(계약 esl_library_analysis_v2.md §7.2·§7.3·§8.1·§9·§10.4, V-0253-27~31).

계산 없이 분석 폴더에 xcompare.json·xcompare.npz 를 직접 심어 API 만 시험한다(§7.1 모양의 합성 문서).
실제 코어 산출물로 만든 응답은 worker/tests/test_v0253_b1_xcompare_worker.py(V-30 의 fixture 절반).
"""

from __future__ import annotations

import copy
import json
import os

import numpy as np
import pytest
from esl_test_support import API, H, create_case, make_settings_dict
from p2_support import seed_entry, seed_run

W = H("tok-power", True)
R = H("tok-power")
URL = f"{API}/library/analyses"
NX, NY = 6, 4


@pytest.fixture()
def settings_dict(tmp_path):
    return make_settings_dict(tmp_path, ui={"max_preview_points": 500})


@pytest.fixture()
def case(client, mini_inputs, esl_root):
    r = create_case(client, mini_inputs)
    assert r.status_code == 201, r.text
    c = r.json()
    c["dir"] = os.path.join(str(esl_root), c["folder_name"])
    return c


def _code(r):
    return r.json()["detail"]["code"]


def _doc(loads=("L1", "L2"), designs=("D1", "D2"), **over):
    """§7.1 모양의 합성 xcompare.json."""
    cells = [{"load": k, "design": d, "relation": "self" if k[-1] == d[-1] else "topo", "kind": "own",
              "C": 1.0 + 0.1 * i + 0.01 * j, "umax": 2.0, "umax_at": {"xi": 0.25, "eta": 0.75, "zone": "ZONE_UL"},
              "mode": {"bend": 0.7, "twist": 0.2, "dent": 0.1, "name": "bend", "label": "굽힘"}, "rel_C": 0.0, "rel_u": 0.0,
              "reaction_rel": 1e-9} for i, k in enumerate(loads) for j, d in enumerate(designs)]
    cells[-1] = {**cells[-1], "skipped": {"code": "XC_SIZE_MISMATCH", "text": "크기가 다름"}}
    doc = {"schema": "esl/xcompare/1", "created_at": "2026-12-15T00:00:00+00:00", "status": "ok", "source": "full",
           "base_design": designs[0], "inputs": {"entry_ids": list(loads), "mesh_sha256": ["a", "b"], "cfg_sha256": "c"},
           "designs": [{"id": d, "label": f"제품 {d}", "mesh_sha256": d, "topo_sha256": "t", "entry_id": d,
                        "n_nodes": 10, "version": "v1", "product": "P"} for d in designs],
           "loads": [{"id": k, "label": k, "scene_key": "s", "design": designs[0], "verdict": "PASS", "cluster": 0,
                      "sum_abs_f": 1.0} for k in loads],
           "cells": cells, "rows": [{"load": k, "order": list(designs), "best": designs[0], "best_u": designs[0]}
                                    for k in loads],
           "cols": [{"design": d, "worst_load": loads[0], "worst_load_u": loads[0], "C_worst": 1.0, "umax_worst": 2.0,
                     "rel_C_worst": 0.0, "rel_u_worst": 0.0} for d in designs],
           "own": [], "pairs_load": [], "pairs_design": [],
           "summary": {"sentences": [{"id": "S-SCOPE", "level": "info", "code": "SCOPE", "text": "하중 2개를 설계안 2개에 비교했습니다.",
                                      "refs": {"cells": [], "pairs": []}},
                                     {"id": "S-BEST", "level": "good", "code": "BEST", "text": "D2 가 유리합니다.",
                                      "refs": {"cells": [[loads[0], designs[1]]], "pairs": []}}],
                       "limit": {"id": "S-LIMIT", "level": "muted", "code": "LIMIT_FULL",
                                 "text": "전 노드 등가하중 선형 정적 비교입니다.", "refs": {"cells": [], "pairs": []}}},
           "thresholds": {"sig_pct": 5.0, "pair_fields_max": 4}, "cut": {"loads": [], "designs": []},
           "stats": {"n_factorizations": 2, "n_solves": 4, "seconds": 1.0}, "warnings": []}
    doc.update(over)
    return doc


def _arrays(loads=("L1", "L2"), designs=("D1", "D2")):
    K, D = len(loads), len(designs)
    F = np.zeros((K, D, NX, NY, 3))
    U = np.zeros((K, D, NX, NY))
    for k in range(K):
        for d in range(D):
            F[k, d, ..., 0] = 1 + k             # ξ
            F[k, d, ..., 1] = -(1 + d)          # η
            F[k, d, ..., 2] = (k + 1) * 10.0 * (-1) ** d        # n (부호 섞임 — range 는 절대값 최대)
            U[k, d] = (k + 1) * (d + 1) * 0.5
    out = {"grid_F": F, "grid_u": U, "load_id": np.array(loads), "design_id": np.array(designs)}
    for d in designs:
        out[f"outline_{d}"] = np.array([[[0.0, 0.0], [1.0, 0.0]], [[1.0, 0.0], [1.0, 1.0]]])   # 코어 꼴: 선분 [[ξ0, η0], [ξ1, η1]]
    return out


def _seed(client, engine, case, esl_root, *, n=2, write=True, **doc_over):
    """분석 1개 생성(API) + (write 면) 분석 폴더에 xcompare.json·npz. 반환 (analysis, loads, designs)."""
    runs = [seed_run(engine, case["id"]) for _ in range(n)]
    ents = [seed_entry(engine, case["id"], r["run_id"], esl_root=str(esl_root), grid=(NX, NY), scene_no=i + 1)
            for i, r in enumerate(runs)]
    r = client.post(URL, json={"project_id": "p-1", "filters": {"entry_ids": ents}}, headers=W)
    assert r.status_code == 201, r.text
    a = r.json()
    designs = tuple(f"D{i + 1}" for i in range(2))
    if write:
        os.makedirs(a["folder_path"], exist_ok=True)
        with open(os.path.join(a["folder_path"], "xcompare.json"), "w", encoding="utf-8") as fh:
            json.dump(_doc(tuple(ents), designs, **doc_over), fh, ensure_ascii=False)
        np.savez(os.path.join(a["folder_path"], "xcompare.npz"), **_arrays(tuple(ents), designs))
    return a, tuple(ents), designs


# ---------------------------------------------------------------- V-0253-27 GET …/xcompare
def test_v27_xcompare_get(client, engine, case, esl_root):
    a, loads, designs = _seed(client, engine, case, esl_root)
    r = client.get(f"{URL}/{a['id']}/xcompare", headers=R)
    assert r.status_code == 200, r.text
    d = r.json()
    ref = _doc(loads, designs)
    assert d["schema"] == "esl/xcompare/1" and d["status"] == "ok" and d["base_design"] == designs[0]
    for k in ("designs", "loads", "cells", "rows", "cols", "own", "pairs_load", "pairs_design", "thresholds", "cut",
              "stats", "inputs"):
        assert d[k] == ref[k], k
    assert [s["code"] for s in d["summary"]["sentences"]] == ["SCOPE", "BEST"] and d["summary"]["limit"]
    assert d["summary"]["sentences"][1]["refs"]["cells"] == [[loads[0], designs[1]]]     # 코어 꼴 [[하중, 설계안]]
    # 일반 사용자(조회)는 같은 프로젝트 안이면 가능
    assert client.get(f"{URL}/{a['id']}/xcompare", headers=H("tok-general")).status_code == 200
    # 다른 프로젝트 사용자 403, 비인증 401
    r = client.get(f"{URL}/{a['id']}/xcompare", headers=H("tok-nonmember"))
    assert r.status_code == 403
    r = client.get(f"{URL}/{a['id']}/xcompare/fields", params={"cells": f"{loads[0]}:{designs[0]}"},
                   headers=H("tok-nonmember"))
    assert r.status_code == 403
    assert client.get(f"{URL}/{a['id']}/xcompare").status_code == 401
    # 건너뜀·실패 문서도 그대로(status·reason)
    sk = _doc(loads, designs, status="skipped", reason={"code": "XC_DISABLED", "text": "끔"})
    with open(os.path.join(a["folder_path"], "xcompare.json"), "w", encoding="utf-8") as fh:
        json.dump(sk, fh, ensure_ascii=False)
    d = client.get(f"{URL}/{a['id']}/xcompare", headers=R).json()
    assert d["status"] == "skipped" and d["reason"] == {"code": "XC_DISABLED", "text": "끔"}
    # 파일 목록에 분석 산출물로 보임
    files = {f["rel"]: f["kind"] for f in client.get(f"{URL}/{a['id']}/files", headers=R).json()}
    assert files["xcompare.json"] == "analysis" and files["xcompare.npz"] == "analysis"


def test_v27_old_analysis_404(client, engine, case, esl_root):
    a, _, _ = _seed(client, engine, case, esl_root, write=False)         # 옛 분석 = xcompare.json 없음
    r = client.get(f"{URL}/{a['id']}/xcompare", headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"
    r = client.get(f"{URL}/{a['id']}/xcompare/fields", params={"cells": "a:b"}, headers=R)
    assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE"
    r = client.get(f"{URL}/00000000-0000-0000-0000-000000000000/xcompare", headers=R)
    assert r.status_code == 404 and _code(r) == "ANALYSIS_NOT_FOUND"
    # 옛 분석 응답 불변: result 에 xcompare 키 없음
    assert "xcompare" not in (client.get(f"{URL}/{a['id']}", headers=R).json().get("result") or {})


# ---------------------------------------------------------------- V-0253-28 GET …/xcompare/fields
def test_v28_xcompare_fields(client, engine, case, esl_root):
    a, loads, designs = _seed(client, engine, case, esl_root)
    f = f"{URL}/{a['id']}/xcompare/fields"
    l1, l2 = loads
    d1, d2 = designs
    r = client.get(f, params={"cells": f"{l1}:{d1},{l2}:{d1},{l1}:{d2}"}, headers=R)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["grid"] == {"nx": NX, "ny": NY} and [(c["load"], c["design"]) for c in b["cells"]] == \
        [(l1, d1), (l2, d1), (l1, d2)]
    c0 = b["cells"][0]
    assert len(c0["F_n"]) == len(c0["F_xi"]) == len(c0["F_eta"]) == len(c0["u"]) == NX
    assert len(c0["F_n"][0]) == len(c0["u"][0]) == NY
    assert c0["F_n"][0][0] == 10.0 and c0["F_xi"][0][0] == 1.0 and c0["F_eta"][0][0] == -1.0
    assert c0["pin"] == {"xi": 0.25, "eta": 0.75} and c0["outline"] == [[[0.0, 0.0], [1.0, 0.0]], [[1.0, 0.0], [1.0, 1.0]]]
    # range = 요청 칸 공통 최대(|F_n| 최대·u 최대), 칸을 바꾸면 범위도 바뀜
    assert b["range"] == {"F": 20.0, "u": 1.0}
    one = client.get(f, params={"cells": f"{l1}:{d1}"}, headers=R).json()
    assert one["range"] == {"F": 10.0, "u": 0.5}
    # 같은 칸 중복은 1칸으로, 칸 4개 OK
    r = client.get(f, params={"cells": f"{l1}:{d1},{l1}:{d1},{l2}:{d1},{l1}:{d2}"}, headers=R)
    assert r.status_code == 200 and len(r.json()["cells"]) == 3
    # 5칸 = 422(상한 pair_fields_max 4 — 저장된 thresholds 값)
    five = ",".join(f"{k}:{d}" for k in (l1, l2) for d in (d1, d2)) + f",{l1}:D3"
    r = client.get(f, params={"cells": five}, headers=R)
    assert r.status_code == 422 and _code(r) == "INVALID_PARAMS"
    # 없는 칸 404, 비운 칸(skipped)도 404
    for bad in (f"{l1}:D9", f"nope:{d1}", f"{l2}:{d2}"):
        r = client.get(f, params={"cells": bad}, headers=R)
        assert r.status_code == 404 and _code(r) == "XC_NOT_AVAILABLE", bad
    # 형식 오류
    for bad in ("abc", ":x", "x:", ",,"):
        r = client.get(f, params={"cells": bad}, headers=R)
        assert r.status_code == 422, bad
    assert client.get(f, headers=R).status_code == 422                     # cells 필수


def test_v28_fields_limit_from_thresholds(client, engine, case, esl_root):
    """상한은 코드 상수가 아니라 분석에 저장된 thresholds.pair_fields_max(설정 xcompare.pair_fields_max)."""
    a, loads, designs = _seed(client, engine, case, esl_root, thresholds={"pair_fields_max": 2})
    f = f"{URL}/{a['id']}/xcompare/fields"
    ok = client.get(f, params={"cells": f"{loads[0]}:{designs[0]},{loads[1]}:{designs[0]}"}, headers=R)
    assert ok.status_code == 200
    r = client.get(f, params={"cells": f"{loads[0]}:{designs[0]},{loads[1]}:{designs[0]},{loads[0]}:{designs[1]}"},
                   headers=R)
    assert r.status_code == 422


def test_v28_fields_limit_fallback_from_settings_not_literal(client, engine, case, esl_root, app_ctx, monkeypatch):
    """저장된 thresholds 에 pair_fields_max 가 없으면(건너뜀·옛 문서) 라이브러리 설정 xcompare → 코어 기본값(리터럴 없음 —
    Verifier Minor 9)."""
    from esl_platform.api.services import library as svc
    from esl_worker import core_adapter

    a, loads, designs = _seed(client, engine, case, esl_root, thresholds={"sig_pct": 5.0})
    f = f"{URL}/{a['id']}/xcompare/fields"
    three = f"{loads[0]}:{designs[0]},{loads[1]}:{designs[0]},{loads[0]}:{designs[1]}"
    lib = app_ctx.config.library
    assert lib is not None and lib["xcompare"]["pair_fields_max"] == core_adapter.xcompare_defaults()["pair_fields_max"]
    monkeypatch.setitem(lib["xcompare"], "pair_fields_max", 2)               # 설정 값이 쓰임
    assert client.get(f, params={"cells": three}, headers=R).status_code == 422
    monkeypatch.setitem(lib["xcompare"], "pair_fields_max", 3)
    assert client.get(f, params={"cells": three}, headers=R).status_code == 200
    monkeypatch.delitem(lib["xcompare"], "pair_fields_max")                  # 설정에도 없으면 코어 기본값
    monkeypatch.setattr(core_adapter, "xcompare_defaults", lambda: {"pair_fields_max": 2})
    assert svc._xc_setting(app_ctx, {"thresholds": {}}, "pair_fields_max") == 2
    assert client.get(f, params={"cells": three}, headers=R).status_code == 422
    assert not hasattr(svc, "XC_FIELDS_MAX")


# ---------------------------------------------------------------- V-0253-29 만들기: base_design · xcompare
def test_v29_create_options(client, engine, case, esl_root):
    runs = [seed_run(engine, case["id"]) for _ in range(2)]
    e1, e2 = [seed_entry(engine, case["id"], r["run_id"], esl_root=str(esl_root), grid=(NX, NY), scene_no=i + 1)
              for i, r in enumerate(runs)]
    e3 = seed_entry(engine, case["id"], seed_run(engine, case["id"])["run_id"], esl_root=str(esl_root), grid=(NX, NY),
                    scene_no=3)                                       # 분석에 안 넣는 항목
    body = {"project_id": "p-1", "filters": {"entry_ids": [e1, e2]}}
    # 분석 항목이 아닌 ID = 422 BASE_DESIGN_INVALID
    for bad in (e3, "no-such-entry"):
        r = client.post(URL, json={**body, "options": {"base_design": bad}}, headers=W)
        assert r.status_code == 422 and _code(r) == "BASE_DESIGN_INVALID", bad
        assert r.json()["detail"]["base_design"] == bad
    # 형식 오류(65자)·타입 오류
    r = client.post(URL, json={**body, "options": {"base_design": "x" * 65}}, headers=W)
    assert r.status_code == 422 and _code(r) == "INVALID_PARAMS"
    r = client.post(URL, json={**body, "options": {"xcompare": "maybe"}}, headers=W)
    assert r.status_code == 422
    # 분석 항목 = OK, 옵션이 저장·작업 params 에 실림, 단계 목록에 XCOMPARE(분석 → 덱 → 비교 → 보고서)
    r = client.post(URL, json={**body, "options": {"base_design": e2, "xcompare": False}}, headers=W)
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["options"] == {"base_design": e2, "xcompare": False}
    assert a["job"]["params"]["options"] == {"base_design": e2, "xcompare": False}
    assert [s["step_key"] for s in a["job"]["steps"]] == ["ANALYZE", "OPTDECK", "XCOMPARE", "REPORT", "LIB_REGISTER"]
    assert [s["core_stage"] for s in a["job"]["steps"]] == ["lib_analyze", "lib_optdeck", "lib_xcompare", "lib_report",
                                                            None]
    # 대상 항목도 기준 설계안이 될 수 있음(대상 = 분석 항목이 아니어도)
    r = client.post(URL, json={**body, "target_entry_id": e3, "options": {"base_design": e3}}, headers=W)
    assert r.status_code == 201, r.text
    # 옵션을 안 주면 기존 요청 그대로(키 없음)
    r = client.post(URL, json=body, headers=W)
    assert r.status_code == 201 and r.json()["options"] == {}


# ---------------------------------------------------------------- V-0253-30 result.xcompare 요약(워커 _analysis_summary)
def _res():
    return {"n_cases": 2, "grid": {"nx": NX, "ny": NY}, "target": None, "svd": {"n_modes": 1, "cum_energy": [1.0]},
            "load_cases": [], "clusters": [], "cases": [], "stats": {}, "warnings": []}


def test_v30_analysis_summary_keys():
    from esl_worker import register

    base = register._analysis_summary(_res(), None)
    assert "xcompare" not in base                                          # 옛 분석: 키 없음
    keys = set(base)
    xc = _doc(("L1", "L2"), ("D1", "D2"))
    out = register._analysis_summary(_res(), None, xc)
    assert set(out) == keys | {"xcompare"}                                 # 기존 키 불변, 새 키 1개
    assert {k: v for k, v in out.items() if k != "xcompare"} == base
    assert out["xcompare"] == {"status": "ok", "n_loads": 2, "n_designs": 2, "base_design": "D1",
                               "headline": "D2 가 유리합니다."}            # 범위 문장 다음 첫 판정 문장
    # 판정 문장이 없으면 범위 문장, 문장이 없으면 null
    only = copy.deepcopy(xc)
    only["summary"]["sentences"] = only["summary"]["sentences"][:1]
    assert register._analysis_summary(_res(), None, only)["xcompare"]["headline"] == "하중 2개를 설계안 2개에 비교했습니다."
    none = {**xc, "summary": {"sentences": [], "limit": None}}
    assert register._analysis_summary(_res(), None, none)["xcompare"]["headline"] is None
    # 건너뜀·실패 = 사유 text 가 headline
    bad = {**xc, "status": "failed", "reason": {"code": "X", "text": "메모리 부족"}, "loads": [], "designs": []}
    assert register._analysis_summary(_res(), None, bad)["xcompare"] == {
        "status": "failed", "n_loads": 0, "n_designs": 0, "base_design": "D1", "headline": "메모리 부족"}


def test_v30_register_reads_file_and_api_exposes(client, engine, case, esl_root):
    """register_lib_analyze 가 분석 폴더 xcompare.json 을 읽어 result.xcompare 로 — 응답에 그대로(AnalysisOut.result)."""
    from esl_platform.core.repositories import library as lib_repo
    from esl_worker import register

    a, loads, designs = _seed(client, engine, case, esl_root)
    res = {**_res(), "analysis_id": a["id"]}
    with open(os.path.join(a["folder_path"], "analysis.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh)
    jid = a["job"]["id"]
    with engine.begin() as conn:
        job = dict(conn.execute(__import__("sqlalchemy").text("select * from jobs where id=:i"), {"i": jid}).mappings().one())
        register.register_lib_analyze(conn, job, None, a["folder_path"])
        assert lib_repo.get_analysis(conn, a["id"])["result"]["xcompare"]["n_designs"] == 2
    got = client.get(f"{URL}/{a['id']}", headers=R).json()
    assert got["result"]["xcompare"] == {"status": "ok", "n_loads": 2, "n_designs": 2, "base_design": "D1",
                                         "headline": "D2 가 유리합니다."}
    assert "xcompare" in {x["id"] and k for x in client.get(URL, params={"project_id": "p-1"}, headers=R).json()
                          for k in (x.get("result") or {})}


# ---------------------------------------------------------------- V-0253-31 작업 params xcompare_env = 강성 스터디 스냅샷의 같은 값
def test_v31_xcompare_env_matches_study_snapshot(client, engine, case, esl_root, app_ctx):
    import sqlalchemy as sa
    from esl_platform.api.services import doe
    from esl_platform.api.services import library as lib_svc

    a, _, _ = _seed(client, engine, case, esl_root, write=False)
    with engine.connect() as conn:
        params = conn.execute(sa.text("select params from jobs where id=:i"), {"i": a["job"]["id"]}).scalar_one()
    env = params["xcompare_env"]
    snap = doe._snapshot_cfg(app_ctx)                           # 강성 스터디 doe.cfg 스냅샷
    c = doe.cfg(app_ctx)
    j = lambda x: json.loads(json.dumps(x))
    assert env["solver"] == j(snap["opt_run"]["solver"]) and env["mode"] == j(snap["opt_run"]["mode"])
    assert env["reaction_warn"] == snap["bead_doe"]["solve"]["reaction_warn"]
    assert env["eval_region"] == doe.rank_snapshot(c)["eval_region"]
    body = type("B", (), {"load_transfer": None, "cell_size_mm": None, "scenario": "select", "model_fields_set": set()})()
    assert env["load_transfer"] == j(doe.resolve_load_transfer(c, body))
    ft = snap["bead_doe"]["select"]["step_graph"]["fixed_transfer"]
    assert env["frame"] == {"frame_min_holes": ft["frame_min_holes"], "frame_match_mm": ft["frame_match_mm"],
                            "frame_resid_mm": ft["frame_resid_mm"],
                            "hole_min_perimeter_mm": snap["opt_run"]["keepout"]["hole_min_perimeter_mm"]}
    assert env["memory_margin"] == snap["bead_doe"]["run"]["memory_margin"]
    # v0.25.4 §9.1: jig = 스터디 스냅샷 rank.jig 의 경계 3값, jig_grid = 스냅샷 rank.jig_grid 블록(스냅샷 표식 schema 만 뺀 전부)
    rs = doe.rank_snapshot(c)
    from esl.library import cli as lib_cli
    assert env["jig"] == {k: j(rs["jig"])[k] for k in lib_cli.XC_ENV_JIG_KEYS}
    assert env["jig_grid"] == {k: v for k, v in j(rs["jig_grid"]).items() if k != "schema"}
    assert env["jig_grid"]["tie_force"]["enabled"] is True                  # 새 스냅샷과 같은 채움(강제 부여 켬)
    assert env == j(lib_svc.xcompare_env(app_ctx))
    # 키 집합 = 코어 cli.xcompare_env(CLI 기본) 키 집합 — 워커는 코어 기본 위에 이 값을 덮는다(jig·jig_grid 안쪽 키 집합도 같음)
    core_env = lib_cli.xcompare_env()
    assert set(env) == set(core_env)
    assert set(env["jig"]) == set(core_env["jig"]) and set(env["jig_grid"]) == set(core_env["jig_grid"])
    assert set(env["jig_grid"]["tie_force"]) == set(core_env["jig_grid"]["tie_force"])
    # 같은 값을 xcompare 설정 블록에 복제하지 않는다(§8.1, V-0253-19)
    xc_cfg = (app_ctx.config.library or {}).get("xcompare") or {}
    for k in ("solver", "solve", "reaction_warn", "eval_region", "rank", "load_transfer", "mode", "opt_run", "frame",
              "jig_grid", "normal_kink_deg", "aux321_dup_deg", "aux_reaction_warn", "cell_mm", "tie_force"):
        assert k not in xc_cfg, k
    assert set((xc_cfg.get("jig") or {})) <= {"max_factorizations"}       # xcompare.jig = 분해 예산뿐(스터디 지그 값 복제 없음)
    # 설정에서 읽은 값(하드코딩 아님): 설정 드릴 계수와 같다
    assert env["solver"]["drill_factor"] == app_ctx.settings.opt_run.solver.drill_factor


# ---------------------------------------------------------------- V-0253-30(fixture 절반) 코어가 만든 예시 문서 = 응답·요약
def test_v30_core_fixture_roundtrip(client, engine, case, esl_root):
    from esl_platform.api.schemas import XcompareOut
    from esl_test_support import REPO
    from esl_worker import register

    fx = REPO / "tests" / "library" / "fixtures" / "xcompare"
    doc = json.loads((fx / "xcompare.json").read_text(encoding="utf-8"))
    XcompareOut.model_validate(doc)                                       # 코어 키 이름 = 응답 스키마
    a, _, _ = _seed(client, engine, case, esl_root, write=False)
    os.makedirs(a["folder_path"], exist_ok=True)
    for n in ("xcompare.json", "xcompare.npz"):
        with open(fx / n, "rb") as src, open(os.path.join(a["folder_path"], n), "wb") as dst:
            dst.write(src.read())
    got = client.get(f"{URL}/{a['id']}/xcompare", headers=R).json()
    for k in ("designs", "loads", "cells", "rows", "cols", "pairs_load", "pairs_design", "thresholds", "inputs"):
        assert got[k] == doc[k], k
    assert [s["id"] for s in got["summary"]["sentences"]] == [s["id"] for s in doc["summary"]["sentences"]]
    assert got["summary"]["limit"] == doc["summary"]["limit"]
    # fields: 코어가 쓴 npz 로 예시 응답(fields_example.json)과 같은 모양
    ex = json.loads((fx / "fields_example.json").read_text(encoding="utf-8"))
    cells = ",".join(f"{c['load']}:{c['design']}" for c in ex["cells"])
    r = client.get(f"{URL}/{a['id']}/xcompare/fields", params={"cells": cells}, headers=R)
    assert r.status_code == 200, r.text
    assert r.json() == ex
    summ = register._analysis_summary(_res(), None, doc)["xcompare"]
    assert summ["status"] == "ok" and summ["n_loads"] == len(doc["loads"]) and summ["n_designs"] == len(doc["designs"])
    assert summ["headline"] and summ["headline"] != doc["summary"]["sentences"][0]["text"] or len(doc["summary"]["sentences"]) == 1
