"""MCP 실행 도구(계약 esl_mcp.md §3.1·§5-5): 종류 표, 계획·확인 토큰(재사용·변조·만료·동시), 작업 출처·취소 범위, 토큰별 제한,
Case 생성 입력 출처, 사용 기록(값 미저장), 업로드 토큰·웹 흐름 불변."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from doe_support import doe_settings_dict
from esl_platform.api.services import mcp_audit, mcp_jobs, mcp_limits, mcp_tools
from esl_platform.core.config import McpCfg
from esl_platform.core.job_types import JOB_TYPES
from esl_platform.core.repositories import jobs as jobs_repo
from esl_test_support import API, H
from h3d_support import H3D_BYTES, write_fake_hw
from p2_support import seed_entry
from sqlalchemy import text
from test_mcp_api import _call, _rpc, _token, data, tok, tok2  # noqa: F401 - fixture 재사용
from test_p3_history import World
from test_p3_ux import mini_rad_text, send_all, spec

W = H("tok-power", True)


@pytest.fixture()
def settings_dict(tmp_path):
    d = doe_settings_dict(tmp_path)
    d["storage"]["upload_root"] = str(tmp_path / "esl-input")
    d["storage"]["browse_spdm"] = True
    (tmp_path / "spdm").mkdir(exist_ok=True)
    d["upload"] = {"chunk_mb": 1, "max_file_bytes": 3_000_000, "max_upload_bytes": 5_000_000, "min_free_gb": 0}
    d["altair"] = {"hw_exe_path": str(write_fake_hw(tmp_path))}
    return d


@pytest.fixture()
def limits(app_ctx):
    def set_(**kw):
        app_ctx.config.settings = app_ctx.config.settings.model_copy(update={"mcp": McpCfg(**kw)})
    return set_


def q(engine, sql, **kw):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(text(sql), kw).mappings()]


def ex(engine, sql, **kw):
    with engine.begin() as c:
        c.execute(text(sql), kw)


def jobs_of(engine, **where):
    cond = " AND ".join(f"{k} = :{k}" for k in where)
    return q(engine, f"SELECT id, state, client_token_id, params FROM jobs WHERE {cond}", **where)


def token_id(engine, prefix="esl_at_"):
    return q(engine, "SELECT id FROM client_tokens WHERE token_prefix LIKE :p ORDER BY created_at LIMIT 1", p=prefix + "%")[0]["id"]


def validate_args(data):
    return {"kind": "validate", "case_id": data["case"]["id"]}


def queue(engine):
    """시드 작업(SUCCEEDED·FAILED)을 뺀 대기 작업."""
    return q(engine, "SELECT id, job_type, client_token_id FROM jobs WHERE state = 'QUEUED'")


# ---------------------------------------------------------------- 종류 표
def test_every_job_type_is_listed_or_excluded(client, tok):
    kinds = {k.job_type for k in mcp_jobs.KINDS.values()}
    assert kinds | set(mcp_jobs.EXCLUDED_JOB_TYPES) == set(JOB_TYPES) and not kinds & set(mcp_jobs.EXCLUDED_JOB_TYPES)
    for k in mcp_jobs.KINDS.values():                       # 웹 요청의 부분집합, SLOT 레인 = 무거움
        assert set(k.params) <= set(k.model.model_fields), k.kind
        assert k.heavy == (JOB_TYPES[k.job_type].lane == "SLOT"), k.kind
    d = _call(client, tok, "list_job_kinds")
    by = {i["kind"]: i for i in d["items"]}
    assert set(by) == {"case_extract", "esl_solve", "validate", "export", "case_report", "lib_analyze", "lib_compare"}
    assert set(by["esl_solve"]["params"]) == {"frame_index", "support_set_id"}          # 재료 변경 없음
    assert by["case_extract"]["params"]["hot_k"]["maximum"] == 100000
    assert by["validate"]["params"]["esl_run_id"]["required"] is False and by["lib_compare"]["params"]["model"]["required"]
    assert by["lib_analyze"]["params"]["filters"]["properties"]["entry_ids"] == {"type": "array", "items": {"type": "string"}}
    dumped = json.dumps(d)
    assert not any(k in dumped for k in ("$ref", "anyOf", "material", "project_id"))


# ---------------------------------------------------------------- 계획 → 실행
def test_plan_then_run_heavy_job(client, engine, tok, data, tmp_path):
    a = validate_args(data)
    counts = q(engine, "SELECT count(*) AS n FROM jobs")
    pl = _call(client, tok, "plan_job", a, tmp=tmp_path)
    assert q(engine, "SELECT count(*) AS n FROM jobs") == counts                 # 만들지 않음
    assert pl["ready"] and pl["problems"] == [] and pl["confirm_required"] and pl["confirm_token"].startswith("esl_cf_")
    assert pl["params"] == {"esl_run_id": data["run"]} and pl["target"]["case_title"] == "55형 모서리"
    assert pl["queue_ahead"] == 0 and pl["estimate_samples"] >= 1 and pl["estimate_s"] > 0 and pl["confirm_expires_at"]
    row = q(engine, "SELECT * FROM mcp_plans")[0]
    assert pl["confirm_token"] not in str(row) and row["used_at"] is None
    assert _call(client, tok, "run_job", a, error=True)["code"] == "CONFIRM_REQUIRED"
    r = _call(client, tok, "run_job", {**a, "confirm_token": pl["confirm_token"]}, tmp=tmp_path)
    assert r["kind"] == "validate" and r["state"] == "QUEUED" and r["case_id"] == a["case_id"]
    job = q(engine, "SELECT * FROM jobs WHERE id = :i", i=r["job_id"])[0]
    assert job["client_token_id"] == token_id(engine) and job["created_by"] == "u-power"
    assert job["params"]["esl_run_id"] == data["run"]
    assert q(engine, "SELECT used_job_id FROM mcp_plans")[0]["used_job_id"] == r["job_id"]
    # 재사용: 끝난 뒤에도 새 작업이 생기지 않고, 이미 만든 작업을 알려 준다
    ex(engine, "UPDATE jobs SET state = 'CANCELED', queue_seq = NULL WHERE id = :i", i=r["job_id"])
    again = _call(client, tok, "run_job", {**a, "confirm_token": pl["confirm_token"]}, error=True)
    assert again["code"] == "CONFIRM_INVALID" and again["job_id"] == r["job_id"] and queue(engine) == []


def test_web_job_has_no_token_and_same_params(client, engine, tok, data):
    """MCP 와 웹이 같은 함수로 만든다: jobs.params 동일, 웹 작업의 client_token_id 는 NULL, 웹 응답에 새 키 없음."""
    a = validate_args(data)
    pl = _call(client, tok, "plan_job", a)
    m = _call(client, tok, "run_job", {**a, "confirm_token": pl["confirm_token"]})["job_id"]
    ex(engine, "UPDATE jobs SET state = 'CANCELED', queue_seq = NULL WHERE id = :i", i=m)
    r = client.post(f"{API}/cases/{a['case_id']}/jobs", json={"job_type": "VALIDATE", "params": {"esl_run_id": data["run"]}},
                    headers=W)
    assert r.status_code == 201 and "client_token_id" not in r.json()
    rows = {x["id"]: x for x in jobs_of(engine, job_type="VALIDATE")}
    web = rows[r.json()["id"]]
    assert web["client_token_id"] is None and web["params"] == rows[m]["params"]
    assert jobs_repo.job_origin.get() is None


def test_confirm_token_is_bound(client, engine, tok, tok2, data):
    """다른 토큰·종류·대상·인수·변조·만료·대상 변경 → CONFIRM_INVALID, 작업 없음. 원래 요청은 그 뒤에도 통과."""
    a = validate_args(data)
    ct = _call(client, tok, "plan_job", a)["confirm_token"]
    mate = _token(client)                                          # 같은 사용자·같은 프로젝트의 다른 연결
    other = data["w"].case("c9", title="다른 Case")["id"]

    def bad(t, args):
        assert _call(client, t, "run_job", args, error=True)["code"] == "CONFIRM_INVALID", args
    bad(mate, {**a, "confirm_token": ct})
    bad(tok, {**a, "confirm_token": ct + "x"})
    bad(tok, {"kind": "case_extract", "case_id": a["case_id"], "confirm_token": ct})
    bad(tok, {"kind": "validate", "case_id": other, "confirm_token": ct})
    bad(tok, {**a, "params": {"esl_run_id": str(uuid.uuid4())}, "confirm_token": ct})
    data["w"].set_case(a["case_id"], current_esl_run_id=None)      # 계획 뒤 대상이 바뀜
    bad(tok, {**a, "confirm_token": ct})
    data["w"].set_case(a["case_id"], current_esl_run_id=data["run"])
    ex(engine, "UPDATE mcp_plans SET expires_at = now() - interval '1 second'")
    bad(tok, {**a, "confirm_token": ct})
    assert queue(engine) == [] and _call(client, tok2, "run_job", {**a, "confirm_token": ct}, error=True)["code"] == "CASE_NOT_FOUND"
    ex(engine, "UPDATE mcp_plans SET expires_at = now() + interval '1 minute'")
    # 생략한 인수와 같은 값을 직접 적은 것은 같은 요청
    assert _call(client, tok, "run_job", {**a, "params": {"esl_run_id": data["run"]}, "confirm_token": ct})["job_id"]


def test_failed_creation_keeps_token(client, engine, tok, data, monkeypatch):
    """사전조건 실패·생성 도중 오류면 작업도 토큰 소비도 없다(같은 트랜잭션) → 그 토큰으로 다시 실행된다."""
    a = validate_args(data)
    ct = _call(client, tok, "plan_job", a)["confirm_token"]
    ex(engine, "UPDATE cases SET status = 'ARCHIVED' WHERE id = :i", i=a["case_id"])
    assert _call(client, tok, "run_job", {**a, "confirm_token": ct}, error=True)["code"] == "CASE_ARCHIVED"
    ex(engine, "UPDATE cases SET status = 'ACTIVE' WHERE id = :i", i=a["case_id"])
    from esl_platform.api.services import jobs as jobs_svc

    def boom(*_a, **_k):
        raise RuntimeError("커밋 직전 중단")
    with monkeypatch.context() as m:
        m.setattr(jobs_svc, "job_out", boom)                       # insert_job·토큰 소비 뒤, 커밋 전
        assert _call(client, tok, "run_job", {**a, "confirm_token": ct}, error=True)["code"] == "INTERNAL_ERROR"
    assert queue(engine) == [] and q(engine, "SELECT used_at FROM mcp_plans")[0]["used_at"] is None
    assert _call(client, tok, "run_job", {**a, "confirm_token": ct})["state"] == "QUEUED"


@pytest.mark.parametrize("kind", ["validate", "lib_analyze"])
def test_same_token_concurrently_makes_one_job(client, engine, tok, data, kind):
    """lib_analyze 는 Case 중복 방지 인덱스가 없어 확인 토큰만이 두 번째 작업을 막는다."""
    a = validate_args(data) if kind == "validate" else {"kind": kind, "params": {"title": "동시"}}
    before = q(engine, "SELECT count(*) AS n FROM analysis_runs")[0]["n"]
    ct = _call(client, tok, "plan_job", a)["confirm_token"]
    with ThreadPoolExecutor(4) as pool:
        rs = list(pool.map(lambda _: _rpc(client, tok, "tools/call", {"name": "run_job", "arguments": {**a, "confirm_token": ct}})
                           ["result"], range(4)))
    ok = [r for r in rs if not r["isError"]]
    codes = {json.loads(r["content"][0]["text"])["code"] for r in rs if r["isError"]}
    assert len(ok) == 1 and codes <= {"CONFIRM_INVALID", "CASE_JOB_BUSY"} and len(queue(engine)) == 1
    assert q(engine, "SELECT count(*) AS n FROM analysis_runs")[0]["n"] == before + (kind == "lib_analyze")


def test_consume_inside_insert_blocks_race(app_ctx, engine, client, tok, data):
    """확인을 둘 다 통과한 뒤(경쟁) 생성으로 들어가도 두 번째는 롤백된다."""
    from esl_platform.api.services import client_tokens

    p = client_tokens.authenticate(app_ctx, tok)
    pl = mcp_jobs.plan_job(app_ctx, p, "lib_analyze", None, {})
    k, canon = mcp_jobs._request(app_ctx, p, "lib_analyze", None, {})
    pid = mcp_jobs._plan_row(app_ctx, p, k, None, canon, pl["confirm_token"])
    n = q(engine, "SELECT count(*) AS n FROM analysis_runs")[0]["n"]
    codes = []
    for _ in range(2):
        var = jobs_repo.job_origin.set(mcp_jobs._origin(app_ctx, p, pid))
        try:
            k.create(app_ctx, p, None, canon)
            codes.append("OK")
        except Exception as exc:  # noqa: BLE001
            codes.append(exc.code)
        finally:
            jobs_repo.job_origin.reset(var)
    assert codes == ["OK", "CONFIRM_INVALID"] and q(engine, "SELECT count(*) AS n FROM analysis_runs")[0]["n"] == n + 1


def test_light_jobs_and_problems(client, engine, tok, data, tmp_path, limits):
    limits(plans_per_min=1000)
    cid = data["case"]["id"]
    for kind, params in (("export", {"targets": ["csv"]}), ("case_report", {"validation_id": data["val"]})):
        a = {"kind": kind, "case_id": cid, "params": params}
        pl = _call(client, tok, "plan_job", a, tmp=tmp_path)
        assert pl["ready"] and pl["confirm_token"] is None and not pl["confirm_required"], pl
        assert _call(client, tok, "run_job", a, tmp=tmp_path)["state"] == "QUEUED"
        busy = _call(client, tok, "plan_job", a)
        assert not busy["ready"] and busy["problems"][0]["code"] == "CASE_JOB_BUSY"
        assert _call(client, tok, "run_job", a, error=True)["code"] == "CASE_JOB_BUSY"
    empty = data["w"].case("c8", title="빈 Case")["id"]
    for kind in ("esl_solve", "validate"):
        pl = _call(client, tok, "plan_job", {"kind": kind, "case_id": empty}, tmp=tmp_path)
        assert not pl["ready"] and pl["confirm_token"] is None
        assert pl["problems"][0]["code"] == "PREREQUISITE_MISSING" and pl["problems"][0]["missing"]
    for args in ({"kind": "nope"}, {"kind": "validate"}, {"kind": "lib_analyze", "case_id": cid},
                 {"kind": "esl_solve", "case_id": cid, "params": {"material_override": {"1": {"E": 1.0}}}},
                 {"kind": "lib_analyze", "params": {"project_id": "p-2"}}, {"kind": "lib_analyze", "params": {"filters": {"x": 1}}},
                 {"kind": "validate", "case_id": cid, "params": {"esl_run_id": "a\u0000"}},
                 {"kind": "validate", "case_id": cid, "params": []}):
        for tool in ("plan_job", "run_job"):
            assert _call(client, tok, tool, args, error=True)["code"] == "INVALID_PARAMS", args


def test_library_kinds(client, engine, esl_root, tok, data):
    w = data["w"]
    s2 = w.support(data["case"]["id"])
    e2 = seed_entry(engine, data["case"]["id"], w.esl(data["case"], w.extract(data["case"]), s2, make_current=False)["run_id"],
                    esl_root=str(esl_root), version="B", drop_type="Edge")
    a = {"kind": "lib_analyze", "params": {"title": "MCP 분석", "filters": {"entry_ids": [data["entry"], e2]}}}
    pl = _call(client, tok, "plan_job", a)
    assert pl["ready"] and pl["target"]["n_entries"] == 2 and pl["confirm_token"]
    r = _call(client, tok, "run_job", {**a, "confirm_token": pl["confirm_token"]})
    assert _call(client, tok, "get_analysis", {"analysis_id": r["analysis_id"]})["title"] == "MCP 분석"
    assert jobs_of(engine, id=r["job_id"])[0]["client_token_id"] == token_id(engine)
    # 조건으로 고른 항목이 계획 뒤 바뀌면 다시 계획해야 한다
    b = {"kind": "lib_analyze"}
    ct = _call(client, tok, "plan_job", b)["confirm_token"]
    ex(engine, "UPDATE library_entries SET status = 'RETIRED', retired_at = now() WHERE id = :i", i=e2)
    assert _call(client, tok, "run_job", {**b, "confirm_token": ct}, error=True)["code"] == "CONFIRM_INVALID"
    ex(engine, "UPDATE library_entries SET status = 'ACTIVE', retired_at = NULL WHERE id = :i", i=e2)
    ex(engine, "UPDATE library_entries SET model = jsonb_set(model, '{version}', '\"A\"'), scene = "
               "(SELECT scene FROM library_entries WHERE id = :o) WHERE id = :i", i=data["entry"], o=e2)
    c = {"kind": "lib_compare", "params": {"model": "55QX10A", "new_version": "B"}}
    pl = _call(client, tok, "plan_job", c)
    assert pl["ready"] and pl["target"]["base_version"] == "A" and pl["target"]["n_paired"] == 1, pl
    assert _call(client, tok, "run_job", c)["comparison_id"]
    miss = _call(client, tok, "run_job", {"kind": "lib_compare", "params": {"model": "55QX10A", "new_version": "Z"}}, error=True)
    assert miss["code"] == "VERSION_NOT_FOUND" and miss["versions"] == ["A", "B"]


# ---------------------------------------------------------------- M-3 간접 ID 포함
def test_foreign_ids_look_missing(client, engine, tok, tok2, data, tmp_path):
    """p-2 토큰이 p-1 의 ID 를 대상·params 에 넣은 결과 = 없는 ID 를 넣은 결과."""
    w = data["w"]
    mine = w.case("c2", title="p2", project_id="p-2")
    e = w.extract(mine)
    w.set_case(mine["id"], current_support_set_id=w.support(mine["id"]))
    run = w.esl(mine, e, w.support(mine["id"]))["run_id"]
    entry = seed_entry(engine, mine["id"], run, project_id="p-2")
    sup = w.support(data["case"]["id"])
    none = str(uuid.uuid4())

    def out(tool, args, secret):
        res = _rpc(client, tok2, "tools/call", {"name": tool, "arguments": args})["result"]
        body = json.loads(res["content"][0]["text"].replace(secret, "ID"))
        for k in ("confirm_token", "confirm_expires_at"):
            body.pop(k, None)
        return res["isError"], body
    cid = mine["id"]
    for kind, case, params, real in (
            ("validate", None, {}, data["case"]["id"]), ("validate", cid, {"esl_run_id": "@"}, data["run"]),
            ("export", cid, {"esl_run_id": "@"}, data["run"]), ("esl_solve", cid, {"support_set_id": "@"}, sup),
            ("case_report", cid, {"validation_id": "@"}, data["val"]),
            ("lib_analyze", "-", {"filters": {"entry_ids": ["@"]}}, data["entry"]),
            ("lib_analyze", "-", {"filters": {"entry_ids": [entry]}, "target_entry_id": "@"}, data["entry"]),
            ("lib_analyze", "-", {"filters": {"entry_ids": [entry]}, "options": {"base_design": "@"}}, data["entry"])):
        def args(i):
            d = {"kind": kind, "params": json.loads(json.dumps(params).replace("@", i))}
            return d if case == "-" else {**d, "case_id": case or i}
        for tool in ("plan_job", "run_job"):
            a, b = out(tool, args(real), real), out(tool, args(none), none)
            assert a == b and (a[0] or not a[1]["ready"]), (kind, params, a, b)
    assert queue(engine) == []
    a = _call(client, tok2, "cancel_job", {"job_id": data["job"]}, error=True)
    assert a == _call(client, tok2, "cancel_job", {"job_id": none}, error=True) and a["code"] == "JOB_NOT_FOUND"


# ---------------------------------------------------------------- 취소
def test_cancel_only_own_mcp_jobs(client, engine, tok, data):
    cid = data["case"]["id"]
    j = _call(client, tok, "run_job", {"kind": "export", "case_id": cid})["job_id"]
    web = client.post(f"{API}/cases/{cid}/jobs", json={"job_type": "CASE_REPORT", "params": {}}, headers=W).json()["id"]
    mate = _token(client)
    assert _call(client, tok, "cancel_job", {"job_id": web}, error=True)["code"] == "FORBIDDEN"     # 같은 사람의 웹 작업
    assert _call(client, mate, "cancel_job", {"job_id": j}, error=True)["code"] == "FORBIDDEN"      # 다른 연결의 작업
    assert _call(client, tok, "cancel_job", {"job_id": j})["state"] == "CANCELED"
    assert _call(client, tok, "cancel_job", {"job_id": j}, error=True)["code"] == "JOB_TERMINAL"
    assert jobs_of(engine, id=web)[0]["state"] == "QUEUED"


# ---------------------------------------------------------------- 제한
def test_limits(client, engine, tok, data, limits, monkeypatch):
    now = [6000.0]
    monkeypatch.setattr(mcp_limits.time, "monotonic", lambda: now[0])
    cid = data["case"]["id"]
    limits(plans_per_min=2, case_creates_per_min=1, max_active_jobs=1)
    plan = {"kind": "export", "case_id": cid}
    for _ in range(2):
        _call(client, tok, "plan_job", plan)
    e = _call(client, tok, "plan_job", plan, error=True)
    assert e["code"] == "RATE_LIMITED" and 0 < e["retry_after_s"] <= 60
    mate = _token(client)
    _call(client, mate, "plan_job", plan)                                  # 토큰별
    c = {"title": "x", "folder_name": "x", "upload_id": "nope"}
    assert [_call(client, tok, "create_case", c, error=True)["code"] for _ in range(2)] == ["UPLOAD_NOT_FOUND", "RATE_LIMITED"]
    j = _call(client, tok, "run_job", plan)["job_id"]
    e = _call(client, tok, "run_job", {"kind": "case_report", "case_id": cid}, error=True)
    assert e["code"] == "TOKEN_ACTIVE_JOB_LIMIT" and e["active_job_ids"] == [j]
    assert _call(client, mate, "run_job", {"kind": "case_report", "case_id": cid})["job_id"]
    now[0] += 60
    limits(requests_per_min=2)
    _call(client, tok, "list_cases")
    assert _rpc(client, tok, "ping")["result"] == {}
    assert _call(client, tok, "list_cases", error=True)["code"] == "RATE_LIMITED"
    assert _rpc(client, tok, "ping")["error"]["code"] == -32000
    now[0] += 60
    _call(client, tok, "list_cases")
    assert q(engine, "SELECT count(*) AS n FROM api_audit WHERE tool = 'list_cases'")[0]["n"] == 1       # 조회는 거부만 기록


def test_active_limit_holds_under_concurrency(client, engine, tok, data, limits):
    limits(max_active_jobs=2)
    cases = [data["w"].case(f"k{i}", title=f"k{i}") for i in range(5)]
    for c in cases:
        data["w"].extract(c)
    with ThreadPoolExecutor(5) as pool:
        rs = list(pool.map(lambda c: _rpc(client, tok, "tools/call", {"name": "run_job", "arguments": {
            "kind": "case_report", "case_id": c["id"]}})["result"]["isError"], cases))
    assert sorted(rs) == [False, False, True, True, True] and len(queue(engine)) == 2


# ---------------------------------------------------------------- Case 생성
FILES = {"rad/m_0000.rad": mini_rad_text(), "h3d/run.h3d": H3D_BYTES}


def upload(client, engine, name="모델", *, user="tok-power", project="p-1", complete=True):
    up = client.post(f"{API}/uploads", json={"project_id": "p-1" if user != "tok-nonmember" else "p-2", "name": name,
                                             "files": spec(FILES)}, headers=H(user, True))
    assert up.status_code == 201, up.text
    up = up.json()
    if complete:
        if user == "tok-power":
            send_all(client, up, FILES)
            r = client.post(f"{API}/uploads/{up['upload_id']}/complete", headers=H(user, True))
            assert r.json()["ok"], r.text
    if project != up["project_id"]:
        ex(engine, "UPDATE uploads SET project_id = :p WHERE id = :i", p=project, i=up["upload_id"])
    return up


def part(client, up):
    return (client.get(f"{API}/uploads/{up['upload_id']}", headers=W).json()["result"]["parts"])[0]["title"]


def browse_path(settings_dict, up):
    return os.path.relpath(up["dir_path"], settings_dict["storage"]["upload_root"]).replace(os.sep, "/")


def roots_of(client, tok):
    return {r["kind"]: r["root"] for r in _call(client, tok, "list_case_inputs")["roots"]}


def test_create_case_from_upload(client, engine, tok, tmp_path, fake_dashboard, limits):
    limits(case_creates_per_min=1000)
    up = upload(client, engine)
    title = part(client, up)
    foreign = upload(client, engine, "다른 프로젝트", project="p-2")
    open_ = upload(client, engine, "미완료", complete=False)
    calls = len(fake_dashboard.calls)
    d = _call(client, tok, "list_case_inputs", {"part_title": title}, tmp=tmp_path)
    assert [u["upload_id"] for u in d["uploads"]] == [up["upload_id"]] and d["uploads"][0]["creatable"]
    assert d["uploads"][0]["files"] == {"rad": "rad/m_0000.rad", "h3d": "h3d/run.h3d", "results": None}
    assert {r["kind"] for r in d["roots"]} == {"input", "upload"}                 # SPDM 루트는 후보가 아님
    a = {"title": "MCP Case", "folder_name": "mcp1", "part_title": title}
    none = _call(client, tok, "create_case", {**a, "upload_id": str(uuid.uuid4())}, error=True)
    assert none["code"] == "UPLOAD_NOT_FOUND"
    assert _call(client, tok, "create_case", {**a, "upload_id": foreign["upload_id"]}, error=True) == none
    assert _call(client, tok, "create_case", {**a, "upload_id": open_["upload_id"]}, error=True)["code"] == "INPUT_NOT_READY"
    for bad in ({}, {"path": "x"}, {"upload_id": up["upload_id"], "root": 0}, {"upload_id": up["upload_id"], "path": "x"},
                {"upload_id": up["upload_id"], "folder_name": "../x"}, {"upload_id": up["upload_id"], "title": " "}):
        assert _call(client, tok, "create_case", {**a, **bad}, error=True)["code"] == "INVALID_PARAMS", bad
    for key in ("rad_path", "h3d_path", "results_dir", "run_all"):
        assert _call(client, tok, "create_case", {**a, "upload_id": up["upload_id"], key: "/x"}, error=True)["code"] == "INVALID_PARAMS"
    miss = _call(client, tok, "create_case", {**a, "upload_id": up["upload_id"], "part_title": "없는 파트"}, error=True)
    assert miss["code"] == "PART_NOT_FOUND" and q(engine, "SELECT id FROM cases") == []
    c = _call(client, tok, "create_case", {**a, "upload_id": up["upload_id"]}, tmp=tmp_path)
    assert c["input_kind"] == "H3D" and c["folder_name"] == "mcp1" and c["files"]["rad"] == "rad/m_0000.rad"
    assert len(fake_dashboard.calls) == calls                                    # esl_at_ 를 대시보드로 보내지 않음
    row = q(engine, "SELECT * FROM cases")[0]
    assert row["id"] == c["case_id"] and row["project_id"] == "p-1" and row["created_by"] == "u-power"
    assert row["rad_path"] == os.path.join(up["dir_path"], "rad", "m_0000.rad")
    # 같은 입력을 웹으로 만든 행과 같다
    w = client.post(f"{API}/cases", json={"project_id": "p-1", "folder_name": "web1", "title": "웹", "part_title": title,
                                          "rad_path": row["rad_path"], "h3d_path": row["h3d_path"]}, headers=W).json()
    web = q(engine, "SELECT * FROM cases WHERE id = :i", i=w["id"])[0]
    same = ("rad_path", "h3d_path", "input_kind", "input_fingerprint", "part_id", "part_title", "status")
    assert {k: web[k] for k in same} == {k: row[k] for k in same}
    # 이어서 추출 계획·실행
    x = {"kind": "case_extract", "case_id": c["case_id"], "params": {"hot_k": 50}}
    pl = _call(client, tok, "plan_job", x, tmp=tmp_path)
    assert pl["ready"] and pl["target"]["hot_k"] == 50 and pl["target"]["input_kind"] == "H3D" and pl["estimate_s"] is None
    j = _call(client, tok, "run_job", {**x, "confirm_token": pl["confirm_token"]}, tmp=tmp_path)
    assert jobs_of(engine, id=j["job_id"])[0]["params"]["h3d"]["hot_k"] == 50


def test_create_case_from_folder(client, engine, tok, mini_inputs, inputs_root, tmp_path):
    root = roots_of(client, tok)["input"]
    top = _call(client, tok, "list_case_inputs", {"root": root}, tmp=tmp_path)["folder"]
    assert top["subfolders"] == ["mini"] and not top["creatable"] and top["problems"][0]["code"] == "PATH_NOT_FOUND"
    f = _call(client, tok, "list_case_inputs", {"root": root, "path": "mini"}, tmp=tmp_path)["folder"]
    assert f["creatable"] and f["input_kind"] == "RESULTS" and f["files"] == {"rad": "mini_0000.rad", "h3d": None, "results": "csv"}
    assert f["part_check"]["target_part"]["title"] == "Chassis rear"
    a = {"title": "폴더", "folder_name": "f1", "root": root}
    assert _call(client, tok, "create_case", {**a, "path": "mini"}, tmp=tmp_path)["input_kind"] == "RESULTS"
    assert _call(client, tok, "create_case", {**a, "path": "mini"}, error=True)["code"] == "CASE_NAME_EXISTS"
    # 모호: rad 두 개(_0000 둘)·결과 폴더 두 개
    shutil.copytree(inputs_root / "mini", inputs_root / "two")
    shutil.copytree(inputs_root / "two" / "csv", inputs_root / "two" / "csv2")
    e = _call(client, tok, "create_case", {**a, "title": "2", "path": "two"}, error=True, tmp=tmp_path)
    assert e["code"] == "INPUT_AMBIGUOUS" and "csv2" in e["message"]
    assert len(q(engine, "SELECT id FROM cases")) == 1


def test_create_case_rejects_outside_symlink_and_foreign(client, engine, app_ctx, settings_dict, tok, mini_inputs, inputs_root,
                                                         tmp_path, limits):
    limits(case_creates_per_min=1000)
    r = roots_of(client, tok)
    outside = tmp_path / "outside"
    shutil.copytree(inputs_root / "mini", outside)
    (inputs_root / "link").symlink_to(outside, target_is_directory=True)
    (inputs_root / "lf").mkdir()
    (inputs_root / "lf" / "m_0000.rad").symlink_to(outside / "mini_0000.rad")
    shutil.copytree(outside / "csv", inputs_root / "lf" / "csv")
    (inputs_root / "inc").mkdir()
    shutil.copytree(outside / "csv", inputs_root / "inc" / "csv")
    (inputs_root / "inc" / "m_0000.rad").write_bytes(mini_rad_text(include=str(outside / "mini_0000.rad")))
    a = {"title": "x", "folder_name": "x", "part_title": "Chassis rear"}

    def code(root, path):
        n = _call(client, tok, "create_case", {**a, "root": root, "path": path}, error=True, tmp=tmp_path)["code"]
        f = _rpc(client, tok, "tools/call", {"name": "list_case_inputs", "arguments": {"root": root, "path": path}})["result"]
        body = json.loads(f["content"][0]["text"])
        assert f["isError"] or not body["folder"]["creatable"], body
        return n
    assert code(r["input"], "../outside") == "PATH_UNSAFE" and code(r["input"], str(outside)) == "PATH_UNSAFE"
    assert code(r["input"], "link") == "PATH_UNSAFE"
    assert code(r["input"], "lf") == "PATH_NOT_FOUND"                       # 심링크 rad 는 후보가 아님
    assert code(r["input"], "inc") == "PATH_OUTSIDE_ROOT"
    assert code(99, "") == code(2, "") == "BROWSE_ROOT_NOT_FOUND"           # 2 = SPDM 루트
    # 업로드 저장소: 남의 업로드·다른 프로젝트·등록되지 않은 폴더 = 없는 폴더, 미완료 = INPUT_NOT_READY, 완료 = 통과
    mine, foreign = upload(client, engine), upload(client, engine, "비밀이름", project="p-2")
    opened = upload(client, engine, "미완료", complete=False)
    others = upload(client, engine, user="tok-power2", complete=False)
    base = browse_path(settings_dict, mine).rsplit("/", 1)[0]
    (Path(settings_dict["storage"]["upload_root"]) / base / "stray").mkdir()
    missing = _call(client, tok, "create_case", {**a, "root": r["upload"], "path": base + "/none"}, error=True)
    for up in (foreign, others, {"dir_path": os.path.join(os.path.dirname(mine["dir_path"]), "stray")}):
        for sub in ("", "/rad"):
            path = browse_path(settings_dict, up) + (sub if "upload_id" in up else "")
            assert _call(client, tok, "create_case", {**a, "root": r["upload"], "path": path}, error=True) == missing, path
            assert _call(client, tok, "list_case_inputs", {"root": r["upload"], "path": path}, error=True) == missing, path
    assert _call(client, tok, "create_case", {**a, "root": r["upload"], "path": browse_path(settings_dict, opened)},
                 error=True)["code"] == "INPUT_NOT_READY"
    ls = _call(client, tok, "list_case_inputs", {"root": r["upload"], "path": base}, tmp=tmp_path)["folder"]
    assert ls["subfolders"] == [os.path.basename(mine["dir_path"])] and not ls["creatable"]      # 다른 프로젝트 이름 미노출
    # 허용 폴더의 rad 가 다른 프로젝트 업로드를 include 해도 거부
    (inputs_root / "inc" / "m_0000.rad").write_bytes(mini_rad_text(include=os.path.join(foreign["dir_path"], "rad", "m_0000.rad")))
    assert code(r["input"], "inc") == "PATH_NOT_FOUND"
    assert q(engine, "SELECT id FROM cases") == []
    ok = _call(client, tok, "create_case", {**a, "part_title": part(client, mine), "root": r["upload"],
                                            "path": browse_path(settings_dict, mine)}, tmp=tmp_path)
    assert ok["input_kind"] == "H3D"


# ---------------------------------------------------------------- 사용 기록
def test_audit_rows_hold_no_values(client, engine, tok, data, tmp_path):
    cid = data["case"]["id"]
    _rpc(client, tok, "initialize", {"clientInfo": {"name": "claude-code/<b>한글", "version": "1"}})
    secret = "비밀제목-/srv/x"
    _call(client, tok, "create_case", {"title": secret, "folder_name": "zz", "upload_id": "esl_cf_" + "s" * 43}, error=True)
    a = validate_args(data)
    ct = _call(client, tok, "plan_job", a)["confirm_token"]
    _call(client, tok, "run_job", a, error=True)
    job = _call(client, tok, "run_job", {**a, "confirm_token": ct})["job_id"]
    _call(client, tok, "cancel_job", {"job_id": job})
    _call(client, tok, "run_job", {"kind": secret, "case_id": "../" + secret}, error=True)
    _call(client, tok, "list_cases")
    rows = q(engine, "SELECT * FROM api_audit ORDER BY occurred_at")
    got = [(r["tool"], r["result_code"]) for r in rows]
    assert got == [("token_issue", "OK"), ("create_case", "UPLOAD_NOT_FOUND"), ("plan_job", "OK"), ("run_job", "CONFIRM_REQUIRED"),
                   ("run_job", "OK"), ("cancel_job", "OK"), ("run_job", "INVALID_PARAMS")]
    tid = token_id(engine)
    assert {r["client_token_id"] for r in rows} == {tid} and {r["project_id"] for r in rows} == {"p-1"}
    assert {r["user_id"] for r in rows} == {"u-power"} and rows[1]["client_name"] == "claude-code__b___"
    assert rows[4]["kind"] == "validate" and rows[4]["target_id"] == cid and rows[4]["job_id"] == job == rows[5]["job_id"]
    assert rows[2]["params_sha256"] == rows[4]["params_sha256"] and rows[4]["duration_ms"] >= 0
    dump = str(rows) + str(q(engine, "SELECT * FROM mcp_plans"))
    for s in (secret, "비밀", "/srv", "esl_cf_", "esl_at_", tok, ct, str(tmp_path), data["run"]):
        assert s not in dump, s
    # 폐기도 기록, 폐기한 연결은 401
    assert client.delete(f"{API}/client-tokens/{tid}", headers=W).json()["kind"] == "mcp"
    client.delete(f"{API}/client-tokens/{tid}", headers=W)
    assert q(engine, "SELECT count(*) AS n FROM api_audit WHERE tool = 'token_revoke'")[0]["n"] == 1
    # 업로드 토큰의 발급·폐기는 기록하지 않음(지금과 같음)
    _token(client, purpose="upload")
    client.delete(f"{API}/client-tokens/{token_id(engine, 'esl_ct_')}", headers=W)
    assert q(engine, "SELECT count(*) AS n FROM api_audit")[0]["n"] == len(rows) + 1


def test_audit_query_retention_and_failure(client, engine, tok, data, monkeypatch):
    A = H("tok-admin")
    for t in ("tok-power", "tok-general"):
        assert client.get(f"{API}/mcp/audit", headers=H(t)).status_code == 403
    assert client.get(f"{API}/mcp/audit").status_code == 401
    ex(engine, "INSERT INTO api_audit (id, occurred_at, user_id, username, tool, result_code) VALUES "
               "('old', now() - interval '181 days', 'u', 'u', 'run_job', 'OK'), ('new', now() - interval '179 days', 'u', 'u', "
               "'run_job', 'OK')")
    ex(engine, "INSERT INTO mcp_plans (id, confirm_hash, client_token_id, project_id, kind, params_sha256, expires_at) VALUES "
               "('p', 'h', 't', 'p-1', 'validate', 's', now() - interval '1 second')")
    _call(client, tok, "plan_job", {"kind": "export", "case_id": data["case"]["id"]})
    assert q(engine, "SELECT id FROM mcp_plans") == [] and "old" not in [r["id"] for r in q(engine, "SELECT id FROM api_audit")]
    seen, cur = [], None
    while True:
        r = client.get(f"{API}/mcp/audit", params={"limit": 2, **({"cursor": cur} if cur else {})}, headers=A).json()
        seen += r["items"]
        cur = r["next_cursor"]
        if not cur:
            break
    assert [s["tool"] for s in seen] == ["plan_job", "token_issue", "run_job"] and seen[-1]["id"] == "new"
    assert client.get(f"{API}/mcp/audit", params={"limit": 201}, headers=A).status_code == 422
    assert client.get(f"{API}/mcp/audit", params={"cursor": "zz"}, headers=A).status_code == 422
    # 기록 실패는 도구 결과를 바꾸지 않는다
    monkeypatch.setattr(mcp_audit, "insert", lambda *_: (_ for _ in ()).throw(RuntimeError("x")))
    assert _call(client, tok, "run_job", {"kind": "export", "case_id": data["case"]["id"]})["job_id"]


def test_token_kinds_and_list(client, engine):
    assert client.post(f"{API}/client-tokens/exchange", json={"code": "000000", "device_name": "PC", "purpose": "admin"}
                       ).status_code == 422
    up, mc = _token(client, purpose=None), _token(client)
    ls = client.get(f"{API}/client-tokens", headers=W).json()
    assert {(t["kind"], t["token_prefix"][:7]) for t in ls} == {("upload", "esl_ct_"), ("mcp", "esl_at_")}
    assert up not in str(ls) and mc not in str(ls)


def test_tool_descriptions_ask_for_consent():
    for n in ("plan_job", "run_job"):
        d = mcp_tools.TOOLS[n].description
        assert "사용자에게 보여 주고 동의" in d and "run_job" in d + n
