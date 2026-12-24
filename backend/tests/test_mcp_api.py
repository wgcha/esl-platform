"""MCP 연결 ``POST /mcp/stream`` 전송·조회 도구(계약 esl_mcp.md §2·§3·§5-1): 전송 규칙, 도구마다 정상 1건(DB 행·산출물 파일을 심어),
다른 프로젝트 ID = 없음과 같은 오류, 서버 절대경로 미노출, ``mcp.enabled``, 토큰 범위. 실행 도구는 test_mcp_actions.py."""

from __future__ import annotations

import json
import os
import uuid

import numpy as np
import pytest
from doe_support import (
    api,
    doe_settings_dict,
    record_paicad,
    simulate_prep,
    simulate_preview,
    simulate_run,
)
from esl_platform.core.config import McpCfg
from esl_platform.core.db.tables import jobs as jobs_t
from esl_platform.core.db.tables import library_entries
from esl_platform.core.repositories import library as lib_repo
from esl_test_support import API, H
from opt_support import make_case, plate, seed_opt_entry
from p2_support import seed_entry
from sqlalchemy import text, update
from test_doe_api import SPEC, _create
from test_p3_history import World
from test_val_src_api import rows_full_bf_fint_unavail, seed_sources, src_doc

MCP = f"{API}/mcp/stream"
ID_TOOLS = ("get_case", "list_jobs", "get_job", "get_job_log", "get_esl_forces", "get_analysis", "get_study")
WRITE_TOOLS = {"create_case", "run_job", "cancel_job"}
ALL_TOOLS = {"list_cases", "list_library", "list_analyses", "list_studies", "list_job_kinds", "list_case_inputs", "plan_job",
             *WRITE_TOOLS, *ID_TOOLS}


@pytest.fixture()
def settings_dict(tmp_path):
    return doe_settings_dict(tmp_path)


@pytest.fixture(autouse=True)
def _fresh_cache():
    from esl_platform.api.services import doe as svc

    svc.reset_status_cache()
    yield
    svc.reset_status_cache()


def _token(client, user="tok-power", project="p-1", purpose="mcp") -> str:
    r = client.post(f"{API}/client-tokens/codes", json={"project_id": project}, headers=H(user, True))
    assert r.status_code == 201, r.text
    r = client.post(f"{API}/client-tokens/exchange", json={"code": r.json()["code"], "device_name": "PC",
                                                              **({"purpose": purpose} if purpose else {})})
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture()
def tok(client):
    return _token(client)


@pytest.fixture()
def tok2(client):
    return _token(client, "tok-nonmember", "p-2")      # p-2 의 power


def _post(client, token, body, **headers):
    h = {"Authorization": f"Bearer {token}", **headers} if token else headers
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return client.post(MCP, content=content, headers={"Content-Type": "application/json", **h})


def _rpc(client, token, method, params=None, mid=1):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    r = _post(client, token, msg)
    assert r.status_code == 200 and r.json()["id"] == mid, r.text
    return r.json()


def _call(client, token, name, args=None, *, error=False, tmp=None):
    res = _rpc(client, token, "tools/call", {"name": name, "arguments": args or {}})["result"]
    body = res["content"][0]["text"]
    assert res["isError"] is error, body
    assert res["content"][0]["type"] == "text" and len(body) <= 60_000
    if tmp is not None:
        for p in (str(tmp), str(tmp).replace("/", "\\\\"), "/srv/", "D:\\\\", "nas01"):
            assert p not in body, (name, p, body)
    return json.loads(body)


# ---------------------------------------------------------------- 시드(DB 행 + 산출물 파일)
@pytest.fixture()
def data(client, engine, esl_root, tmp_path):
    w = World(engine, esl_root)
    c = w.case("c1", title="55형 모서리")
    sid = w.support(c["id"])
    w.set_case(c["id"], current_support_set_id=sid)
    e1 = w.extract(c)
    esl = w.esl(c, e1, sid)
    val = w.validate(c, esl["run_id"])
    w.set_case(c["id"], current_esl_run_id=esl["run_id"])
    seed_sources(str(c["dir"] / "05_val"), rows_full_bf_fint_unavail(), bforce_doc=src_doc())
    # ESL 산출물: 스냅샷 04_esl + 모델
    d = c["dir"] / "runs" / esl["run_id"] / "04_esl"
    d.mkdir(parents=True)
    (d / "esl_summary.json").write_text(json.dumps({"tag": esl["job_id"]}))
    nid = np.arange(1, 31, dtype=np.int64)
    f = np.zeros((30, 3))
    f[:, 1] = np.arange(30)
    np.savez(d / "f_eq.npz", node_id=nid, f=f)
    (c["dir"] / "01_extract").mkdir(exist_ok=True)
    np.savez(c["dir"] / "01_extract" / "model.npz", node_id=nid, x0=np.ones((30, 3)))
    # 실패 작업 + 경로가 섞인 오류·경고·로그
    secret = f"{esl_root}/c1/secret/input.rad"
    (c["dir"] / "logs").mkdir()
    lines = [f"line {i}" for i in range(150)] + [f"read {secret} ok", "open:/srv/data/hidden/a.h3d",
                                                 "D:\\work\\deck\\m_0000.rad", "\\\\nas01\\share\\x.h3d", "한글 끝"]
    (c["dir"] / "logs" / "s1.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    failed = w.job(case_id=c["id"], job_type="VALIDATE", state="FAILED", created=100, queued=100, started=101,
                   finished=102, failure_code="INPUT_INVALID", failure_message=f"입력 없음: {secret}",
                   params={"settings": {"x": str(tmp_path)}},
                   warnings=[{"code": "W1", "message": f"경고 {secret}", "path": secret}, f"문자 경고 {secret}"],
                   steps=[{"state": "FAILED", "log_rel": "logs/s1.log", "failure_code": "INPUT_INVALID",
                           "failure_message": secret,
                           "command": [secret]}])
    # 라이브러리 항목·종합분석
    with engine.begin() as conn:
        job_id = esl["job_id"]
        conn.execute(update(jobs_t).where(jobs_t.c.id == job_id).values(project_id="p-1"))
    entry = seed_entry(engine, c["id"], esl["run_id"], esl_root=str(esl_root))
    with engine.begin() as conn:
        conn.execute(update(library_entries).where(library_entries.c.id == entry).values(note=f"메모 {secret}"))
    aid = str(uuid.uuid4())
    with engine.begin() as conn:
        lib_repo.insert_analysis(
            conn, id=aid, project_id="p-1", title="종합 1", filters={}, options={}, entry_ids=[entry],
            dir_rel=f"_analysis/{aid}", created_by="u-power", created_by_name="파워",
            result={"n_cases": 1, "load_cases": [{"label": "LC1", "entry_id": entry}], "warnings": [f"w {secret}"],
                    "xcompare": {"status": "ok", "n_loads": 1, "n_designs": 1, "headline": "대표 문장"}})
    ad = esl_root / "_analysis" / aid
    ad.mkdir(parents=True)
    (ad / "xcompare.json").write_text(json.dumps(
        {"status": "ok", "summary": {"sentences": [{"id": "S-BEST", "text": f"설계안 A 가 낫다 {secret}"}],
                                     "limit": {"text": "한계 문장"}}}), encoding="utf-8")
    return {"w": w, "case": c, "run": esl["run_id"], "val": val["validation_id"], "job": failed, "entry": entry,
            "analysis": aid}


@pytest.fixture()
def study(client, engine, esl_root, inputs_root):
    make_case(engine, inputs_root, "s1")
    m = plate()
    world = {"a": seed_opt_entry(engine, esl_root, "s1", m, "bend", scene_no=1),
             "b": seed_opt_entry(engine, esl_root, "s1", m, "twist", scene_no=2)}
    record_paicad(engine)
    s = _create(client, world)
    sid = s["id"]
    simulate_prep(engine, esl_root, sid, s["job"]["id"])
    s = api(client, "GET", f"/doe/studies/{sid}").json()
    p = api(client, "POST", f"/doe/studies/{sid}/preview", json={"version": s["version"], "spec": SPEC}).json()
    mx = api(client, "POST", f"/doe/studies/{sid}/matrix", json={"version": 1, "spec": SPEC}).json()
    simulate_preview(engine, esl_root, sid, p["job"]["id"], mx)
    v = api(client, "GET", f"/doe/studies/{sid}").json()["version"]
    r = api(client, "POST", f"/doe/studies/{sid}/run", json={"version": v, "matrix_sha256": mx["matrix_sha256"]})
    assert r.status_code == 202, r.text
    out = simulate_run(engine, esl_root, sid, r.json()["job"]["id"], mx)
    return {"id": sid, "best": out["best"]}


# ---------------------------------------------------------------- §2 전송
def test_initialize_ping_and_tool_list(client, tok):
    for want, got in (("2024-11-05", "2024-11-05"), ("2025-03-26", "2025-03-26"), ("2025-06-18", "2025-06-18"),
                      ("2025-11-25", "2025-11-25"), ("1999-01-01", "2025-11-25"), (None, "2025-11-25")):
        r = _rpc(client, tok, "initialize", {"protocolVersion": want} if want else {})["result"]
        assert r["protocolVersion"] == got and r["capabilities"] == {"tools": {}}
    from esl_platform import __version__

    assert r["serverInfo"] == {"name": "esl-platform", "version": __version__}
    assert "포장 낙하" in r["instructions"] and "list_cases" in r["instructions"] and "동의" in r["instructions"]
    assert _rpc(client, tok, "ping", mid="a")["result"] == {}
    tools = _rpc(client, tok, "tools/list", {})["result"]["tools"]
    assert {t["name"] for t in tools} == ALL_TOOLS
    for t in tools:
        s = t["inputSchema"]
        assert s["type"] == "object" and t["description"]
        assert t["annotations"] == ({"readOnlyHint": False, "destructiveHint": t["name"] == "cancel_job"}
                                    if t["name"] in WRITE_TOOLS else {"readOnlyHint": True})
        dumped = json.dumps(s)
        assert not any(k in dumped for k in ("$ref", "anyOf", "oneOf", "$defs"))
        assert all(isinstance(p["type"], str) for p in s["properties"].values())
    assert not any(client.get(f"{API}/openapi.json").json()["paths"].get(f"{API}/mcp/stream") or [])


def test_protocol_errors(client, tok):
    r = _post(client, tok, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r.status_code == 202 and r.content == b""
    assert _rpc(client, tok, "resources/list")["error"]["code"] == -32601
    r = _post(client, tok, b"{not json")
    assert r.status_code == 400 and r.json()["error"]["code"] == -32700 and r.json()["id"] is None
    assert _post(client, tok, b"\xff\xfe").status_code == 400
    for bad in ([{"jsonrpc": "2.0", "id": 1, "method": "ping"}], {"id": 1, "method": "ping"},
                {"jsonrpc": "2.0", "id": {}, "method": "ping"}, {"jsonrpc": "2.0", "id": 1}):
        assert _post(client, tok, bad).json()["error"]["code"] == -32600, bad
    assert _rpc(client, tok, "ping", [1])["error"]["code"] == -32602
    for params in ({}, {"name": 3}, {"name": "list_cases", "arguments": []}, {"name": "delete_case"}):
        assert _rpc(client, tok, "tools/call", params)["error"]["code"] == -32602, params
    for name, args in (("list_cases", {"nope": 1}), ("list_cases", {"limit": 51}), ("list_cases", {"limit": "3"}),
                       ("list_cases", {"status": "X"}), ("get_case", {}), ("get_job_log", {"job_id": 1})):
        assert _call(client, tok, name, args, error=True)["code"] == "INVALID_PARAMS", (name, args)
    for method in ("GET", "DELETE"):
        assert client.request(method, MCP, headers={"Authorization": f"Bearer {tok}"}).status_code == 405
    assert _post(client, tok, b" " * (256 * 1024 + 1)).status_code == 413

    def chunks():
        for _ in range(5):
            yield b" " * (64 * 1024)

    r = client.post(MCP, content=chunks(), headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 413


def test_auth_origin_disabled_scope(client, engine, fake_dashboard, app_ctx, tok):
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    calls = len(fake_dashboard.calls)

    def code(r):
        return r.status_code, r.json()["detail"]["code"]

    assert code(_post(client, None, ping)) == (401, "AUTHENTICATION_REQUIRED")
    assert code(_post(client, "tok-power", ping)) == (403, "CLIENT_TOKEN_REQUIRED")
    cookie = f"{app_ctx.settings.auth.cookie_name}=tok-power"
    assert code(_post(client, None, ping, Cookie=cookie)) == (403, "CLIENT_TOKEN_REQUIRED")
    assert len(fake_dashboard.calls) == calls          # 대시보드에 묻지 않음
    assert code(_post(client, tok, ping, Origin="http://evil.example")) == (403, "MCP_ORIGIN_FORBIDDEN")
    assert code(_post(client, "esl_at_" + "x" * 40, ping)) == (401, "CLIENT_TOKEN_INVALID")
    upload_tok = _token(client, purpose=None)                    # 생략 = 업로드용
    assert upload_tok.startswith("esl_ct_") and tok.startswith("esl_at_")
    calls = len(fake_dashboard.calls)
    assert code(_post(client, upload_tok, ping)) == (403, "CLIENT_TOKEN_REQUIRED")
    for t, url in ((tok, "/cases"), (tok, "/history"), (tok, "/library/entries"), (tok, "/uploads"), (tok, "/version"),
                   (tok, "/mcp/audit"), (tok, "/client-tokens"), (tok, "/me"), (upload_tok, "/cases"), (upload_tok, "/mcp/audit")):
        assert code(client.get(API + url, headers={"Authorization": f"Bearer {t}"})) == (403, "CLIENT_TOKEN_SCOPE"), url
    for url in ("/uploads", "/version"):
        assert client.get(API + url, headers={"Authorization": f"Bearer {upload_tok}"}).status_code == 200
    # 확인 토큰을 Bearer 로 잘못 써도 대시보드로 보내지 않는다
    assert code(client.get(API + "/cases", headers={"Authorization": "Bearer esl_cf_x"})) == (401, "AUTHENTICATION_REQUIRED")
    assert len(fake_dashboard.calls) == calls
    on = app_ctx.config.settings
    app_ctx.config.settings = on.model_copy(update={"mcp": McpCfg(enabled=False)})
    try:
        assert code(_post(client, tok, ping)) == (404, "MCP_DISABLED")
    finally:
        app_ctx.config.settings = on
    with engine.begin() as c:
        c.execute(text("UPDATE client_tokens SET revoked_at = now()"))
    assert code(_post(client, tok, ping)) == (401, "CLIENT_TOKEN_INVALID")


# ---------------------------------------------------------------- §3 도구: 정상
def test_case_tools(client, tok, data, tmp_path):
    d = _call(client, tok, "list_cases", tmp=tmp_path)
    assert d["total"] == 1 and d["truncated"] is False and d["items"][0]["case_id"] == data["case"]["id"]
    assert d["items"][0]["step_status"]["input"] and d["items"][0]["library"]["count"] == 1
    assert _call(client, tok, "list_cases", {"query": "없는말"})["total"] == 0
    assert _call(client, tok, "list_cases", {"query": "모서리", "status": "ACTIVE"})["total"] == 1
    g = _call(client, tok, "get_case", {"case_id": data["case"]["id"]}, tmp=tmp_path)
    assert g["tstar"]["frame_index"] == 5 and g["esl_run"]["esl_run_id"] == data["run"] and g["esl_run"]["is_current"]
    v = g["validation"]
    assert v["validation_id"] == data["val"] and v["status"]
    src = {s["key"]: s for s in v["sources"]}
    assert src["bforce"]["available"] and src["bforce"]["status"] == "FAIL" and src["bforce"]["disp_max_rel"] == 0.03
    assert src["fint"]["available"] is False and src["fint"]["code"] == "FINT_NO_DATA"


def test_job_tools(client, tok, data, tmp_path):
    cid, jid = data["case"]["id"], data["job"]
    h = _call(client, tok, "list_jobs", {"case_id": cid, "limit": 2}, tmp=tmp_path)
    assert h["truncated"] is True and len(h["items"]) == 2 and h["items"][0]["job_id"] == jid
    nxt = _call(client, tok, "list_jobs", {"limit": 100, "cursor": h["next_cursor"]}, tmp=tmp_path)
    assert nxt["items"] and jid not in [i["job_id"] for i in nxt["items"]]
    assert [i["job_id"] for i in _call(client, tok, "list_jobs", {"state": "FAILED"}, tmp=tmp_path)["items"]] == [jid]
    assert _call(client, tok, "list_jobs", {"cursor": "zz"}, error=True)["code"] == "INVALID_CURSOR"
    j = _call(client, tok, "get_job", {"job_id": jid}, tmp=tmp_path)
    assert j["state"] == "FAILED" and j["failure_code"] == "INPUT_INVALID" and "‹ESL_ROOT›" in j["failure_message"]
    assert j["steps"][0]["state"] == "FAILED" and "command" not in j["steps"][0] and "params" not in j
    assert j["warnings"][0]["code"] == "W1" and "path" not in j["warnings"][0]
    lg = _call(client, tok, "get_job_log", {"job_id": jid}, tmp=tmp_path)
    assert len(lg["lines"]) == 100 and lg["truncated"] and lg["total"] == 155 and lg["lines"][-1] == "한글 끝"
    assert any("‹ESL_ROOT›" in x for x in lg["lines"])
    assert len(_call(client, tok, "get_job_log", {"job_id": jid, "lines": 3, "step": 1})["lines"]) == 3
    assert _call(client, tok, "get_job_log", {"job_id": jid, "step": 9}, error=True)["code"] == "STEP_NOT_FOUND"


def test_forces_library_analysis_tools(client, tok, data, tmp_path):
    f = _call(client, tok, "get_esl_forces", {"esl_run_id": data["run"], "top": 3}, tmp=tmp_path)
    assert f["total"] == 30 and f["truncated"] and [r["node_id"] for r in f["rows"]] == [30, 29, 28]
    assert f["rows"][0]["fy"] == 29.0 and f["units"]["fx,fy,fz,mag"] == "N"
    lib = _call(client, tok, "list_library", tmp=tmp_path)
    assert lib["total"] == 1 and lib["items"][0]["entry_id"] == data["entry"] and lib["items"][0]["eligible"]
    assert "‹ESL_ROOT›" in lib["items"][0]["note"] and "dir_rel" not in lib["items"][0]
    assert _call(client, tok, "list_library", {"query": "없는말"})["total"] == 0
    al = _call(client, tok, "list_analyses", tmp=tmp_path)
    assert al["total"] == 1 and al["items"][0]["headline"] == "대표 문장"
    a = _call(client, tok, "get_analysis", {"analysis_id": data["analysis"]}, tmp=tmp_path)
    assert a["result"]["headline"] == "대표 문장" and a["result"]["limit_text"] == "한계 문장"
    assert a["result"]["sentences"][0].startswith("설계안 A 가 낫다") and "folder_path" not in a


def test_study_tools(client, tok, study, tmp_path):
    ls = _call(client, tok, "list_studies", tmp=tmp_path)
    assert ls["total"] == 1 and ls["items"][0]["study_id"] == study["id"] and ls["items"][0]["phase"] == "DONE"
    g = _call(client, tok, "get_study", {"study_id": study["id"]}, tmp=tmp_path)
    assert g["phase"] == "DONE" and g["ranking"][0]["id"] == study["best"] and g["ranking"][0]["score"] == 0.81
    assert g["total"] == 1 and g["truncated"] is False and g["C_ref"] == 120.0 and g["units"]["umax,umax_def"] == "mm"


# ---------------------------------------------------------------- M-3 다른 프로젝트 = 없음
def test_other_project_is_not_found(client, tok, tok2, data, study, tmp_path):
    cid = data["case"]["id"]
    targets = [("get_case", "case_id", cid, "CASE_NOT_FOUND"), ("list_jobs", "case_id", cid, "CASE_NOT_FOUND"),
               ("get_job", "job_id", data["job"], "JOB_NOT_FOUND"),
               ("get_job_log", "job_id", data["job"], "JOB_NOT_FOUND"),
               ("get_esl_forces", "esl_run_id", data["run"], "ESL_RUN_NOT_FOUND"),
               ("get_analysis", "analysis_id", data["analysis"], "ANALYSIS_NOT_FOUND"),
               ("get_study", "study_id", study["id"], "DOE_NOT_FOUND")]
    assert {t[0] for t in targets} == set(ID_TOOLS)
    for name, key, oid, code in targets:
        foreign = _call(client, tok2, name, {key: oid}, error=True, tmp=tmp_path)
        assert foreign["code"] == code
        for missing in (str(uuid.uuid4()), "x\u0000y", "../etc", "a" * 500, ""):
            assert _call(client, tok, name, {key: missing}, error=True) == foreign, (name, missing)
    for name in ("list_cases", "list_library", "list_analyses", "list_studies", "list_jobs"):
        assert _call(client, tok2, name, tmp=tmp_path)["items"] == [], name


# ---------------------------------------------------------------- 상한·예기치 않은 오류
def test_result_cap_and_internal_error(client, tok, data, monkeypatch, tmp_path):
    from esl_platform.api.services import mcp_tools

    out = mcp_tools.fit({"items": [{"i": i, "t": "가" * 100} for i in range(2000)], "total": 2000})
    d = json.loads(out)
    assert len(out) <= 60_000 and d["truncated"] and d["items"][0]["i"] == 0 and d["total"] == 2000
    front = json.loads(mcp_tools.fit({"lines": [f"{i} " + "x" * 100 for i in range(2000)]}, front=True))
    assert front["lines"][-1].startswith("1999 ")

    def boom(*a, **kw):
        raise RuntimeError(os.path.join(str(tmp_path), "비밀"))

    monkeypatch.setattr(mcp_tools.cases_svc, "list_cases", boom)
    assert _call(client, tok, "list_cases", error=True, tmp=tmp_path)["code"] == "INTERNAL_ERROR"


# ---------------------------------------------------------------- 짝 없는 서로게이트·경로 가리기
def test_surrogates_are_rpc_errors_not_500(client, tok, caplog):
    bad = "\ud800"
    call = lambda **p: {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": p}
    for msg, code in (({"jsonrpc": "2.0", "id": bad, "method": "ping"}, -32600),
                      ({"jsonrpc": "2.0", "id": 1, "method": bad}, -32600),
                      (call(name=bad), -32602),
                      (call(name="list_cases", arguments={bad: 1}), -32602),
                      (call(name="plan_job", arguments={"kind": "export", "params": {bad: 1}}), -32602)):
        r = _post(client, tok, msg)          # json.dumps 는 \ud800 이스케이프로 보낸다
        assert r.status_code == 200 and r.json()["error"]["code"] == code, (msg, r.text)
    assert _call(client, tok, "list_cases", {"query": bad}, error=True)["code"] == "INVALID_PARAMS"
    assert not [x for x in caplog.records if x.exc_info]


def test_surrogate_in_tool_result(client, tok, monkeypatch):
    from esl_platform.api.services import mcp_tools

    monkeypatch.setattr(mcp_tools.cases_svc, "list_cases", lambda *a, **kw: [])
    monkeypatch.setattr(mcp_tools, "_page", lambda *a: {"items": [{"name": "a\udcff.h3d", "k\udcfe": 1}], "total": 1})
    out = _call(client, tok, "list_cases")
    assert out["items"][0] == {"name": "a\ufffd.h3d", "k\ufffd": 1}


@pytest.mark.parametrize("text,want", [
    ("읽기 //nas01/share/x.h3d 실패", "읽기 ‹…› 실패"),
    ("file:///srv/x/y 없음", "‹…› 없음"),
    (r"입력 \\srv\공유 폴더\a b.h3d 없음", "입력 ‹…› 없음"),
    (r"'\\srv\공유 폴더'", "'‹…›'"),
    (r"\\nas01\share\x.h3d", "‹…›"),
])
def test_scrub_paths(text, want):
    from esl_platform.api.services import mcp_tools

    assert mcp_tools._scrub(text, lambda s: s) == want


@pytest.mark.parametrize("text", ["http://host/esl/a", "https://host:8/x//y", "12 N/mm, 1/2, a//b, // 주석", "profile://x"])
def test_scrub_keeps_urls_and_units(text):
    from esl_platform.api.services import mcp_tools

    assert mcp_tools._scrub(text, lambda s: s) == text
