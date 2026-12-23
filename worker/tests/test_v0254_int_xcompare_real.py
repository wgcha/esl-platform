"""v0.25.4 통합 — V-0254-35 ★: 워커 실제 경로(코어 자식 프로세스 ``esl_worker.child.run_core`` → ``core_adapter.run_library_stage``
→ ``cli.xcompare_stage``)로 만든 분석 폴더·API 응답 = 프런트 fixture(``tests/library/fixtures/xcompare/make_fixture.py`` 가 같은 바이트로
``frontend/src/mock/fixtures`` 에 복사 — 프런트 V-0254-35 가 두 곳 바이트 같음 확인).

같은 세계(make_fixture ``_world`` + ``_with_cases`` — 하중 A·B 는 Case 지그 스프링 있음, C 는 없음)를 실제 항목 폴더(``entry.save``)로
쓰고 분석 결과(analysis.json)를 둔 뒤 자식 프로세스로 lib_xcompare · lib_report 를 돌린다. 문서 차이는 실행 시각(created_at)·걸린
시간(stats.seconds)·``inputs.cfg_sha256`` 뿐이어야 한다(해시 = env 전체 — 워커 env 는 코어 기본 ``cli.xcompare_env()`` 위에 params 를
덮으므로 스터디 키 load_transfer·mode·frame·memory_margin·jig·jig_grid 가 더 들어간다; 값은 같은 기본).
``loads[].jig.npz_sha256``(Case 지그 npz 파일의 지문)은 압축 바이트라 zlib 판이 다르면 배열이 같아도 달라진다 → 기록값 대신 이 실행이
실제로 읽은 Case 파일의 지문과 같은지로 본다(없는 하중은 기록과 같이 null). 그 밖의 값·배열은 기록과 정확히 같아야 한다.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys

import numpy as np
import pytest
import sqlalchemy as sa
from esl_test_support import REPO
from test_v0253_b1_xcompare_api import URL, case, settings_dict  # noqa: F401 - 고정물 재사용
from test_v0254_b1_xcompare_source_api import R, _seed

FX = REPO / "tests" / "library" / "fixtures" / "xcompare"
MOCK = REPO / "frontend" / "src" / "mock" / "fixtures"
sys.path.insert(0, str(REPO / "tests" / "library"))
sys.path.insert(0, str(FX))

VOLATILE = (("created_at",), ("stats", "seconds"), ("inputs", "cfg_sha256"))


def _norm(d: dict) -> dict:
    d = copy.deepcopy(d)
    for path in VOLATILE:
        cur = d
        for k in path[:-1]:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if isinstance(cur, dict):
            cur.pop(path[-1], None)
    for x in d.get("loads") or []:
        if (x.get("jig") or {}).get("npz_sha256"):
            x["jig"]["npz_sha256"] = "<Case npz 파일 지문>"          # null(자료 없음)은 그대로 비교
    return d


def _check_case_sha(doc: dict, cases_root) -> int:
    """지그 문서의 npz_sha256 = 실제로 읽은 Case 파일 바이트의 sha256. 반환 = 확인한 하중 수."""
    n = 0
    for x in doc["loads"]:
        p = cases_root / "cases" / x["id"] / "04_esl" / "jig_spring.npz"
        want = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
        assert x["jig"]["npz_sha256"] == want, x["id"]
        n += want is not None
    return n


def _child(spec: dict, tmp) -> None:
    sp = tmp / f"spec_{spec['stage']}.json"
    sp.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    code = "import json,sys; from esl_worker.child import run_core; run_core(json.load(open(sys.argv[1], encoding='utf-8')), print)"
    r = subprocess.run([sys.executable, "-c", code, str(sp)], capture_output=True, text=True, timeout=600, env=os.environ.copy())
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]


@pytest.fixture()
def real_analysis(client, engine, case, esl_root, tmp_path):  # noqa: F811
    import make_fixture as mf
    import xc_synth as xs
    from esl.library import _util as U
    from esl.library import analysis as an
    from esl.library import entry as en

    a, _, _ = _seed(client, engine, case, esl_root, base=False, jig=False, index=False)
    out = a["folder_path"]
    es, _ = mf._world()
    esj = mf._with_cases(es, str(tmp_path / "cases_root"))
    lib = tmp_path / "_library"
    lib.mkdir()
    items = []
    for e in esj:
        d = str(lib / e.entry_id)
        en.save(e, d)
        items.append({"id": e.entry_id, "dir": d, "overlay": None})
    res, arrays = an.run(es, None, {"n_representative": 2})                       # make_fixture 와 같은 분석 결과
    res["analysis_id"] = a["id"]
    os.makedirs(out, exist_ok=True)
    an.save(res, arrays, out, U.Writer(out, inputs=[("라이브러리", str(lib))]))
    L = {"cfg": {}, "lib_root": str(lib), "entries": items, "target": None, "options": {}, "analysis_id": a["id"],
         "title": "V-0254-35", "xcompare_env": xs.env()}
    for stage in ("lib_xcompare", "lib_report"):
        _child({"stage": stage, "out": out, "progress_path": str(tmp_path / f"{stage}.progress"), "lib": L}, tmp_path)
    return a, out, tmp_path


def test_v35_worker_real_path_equals_front_fixture(client, engine, real_analysis):
    from html import escape as html_escape

    from esl_worker import register

    a, out, tmp = real_analysis
    names = sorted(n for n in os.listdir(out) if n.startswith("xcompare"))
    assert names == ["xcompare.json", "xcompare.npz", "xcompare_jig_spring.json", "xcompare_jig_spring.npz",
                     "xcompare_sources.json"]
    # 문서 = 코어 fixture(실행 시각·시간·env 해시 제외) = 프런트 목 바이트
    for n in ("xcompare.json", "xcompare_jig_spring.json", "xcompare_sources.json"):
        assert (MOCK / n).read_bytes() == (FX / n).read_bytes(), n
        got = json.loads(open(os.path.join(out, n), encoding="utf-8").read())
        assert _norm(got) == _norm(json.loads((FX / n).read_text(encoding="utf-8"))), n
    assert _check_case_sha(json.loads(open(os.path.join(out, "xcompare_jig_spring.json"), encoding="utf-8").read()),
                           tmp / "cases_root") == 2
    for n in ("xcompare.npz", "xcompare_jig_spring.npz"):
        ga, fa = np.load(os.path.join(out, n)), np.load(FX / n)
        assert sorted(ga.files) == sorted(fa.files), n
        for k in fa.files:
            assert ga[k].dtype == fa[k].dtype and np.array_equal(ga[k], fa[k]), (n, k)

    # 등록(워커 register) → AnalysisOut.result.xcompare: 새 키 2개 + 대표 문장(D-0.25.4-23 = effective 출처 S-BEST)
    with engine.begin() as conn:
        job = dict(conn.execute(sa.text("select * from jobs where id=:i"), {"i": a["job"]["id"]}).mappings().one())
        register.register_lib_analyze(conn, job, None, out)
    brief = client.get(f"{URL}/{a['id']}", headers=R).json()["result"]["xcompare"]
    idx = json.loads((FX / "xcompare_sources.json").read_text(encoding="utf-8"))
    jd = json.loads((FX / "xcompare_jig_spring.json").read_text(encoding="utf-8"))
    assert brief["source"] == idx["effective"] == "jig_spring"
    assert brief["sources"] == [{"key": i["key"], "label": i["label"], "status": i["status"]} for i in idx["items"]]
    best = next(s for s in jd["summary"]["sentences"] if s["id"] == "S-BEST")
    assert brief["headline"] == best["text"]                                     # S-SRC(범위 문장 바로 다음)가 아님
    assert brief["n_loads"] == len(jd["loads"]) and brief["base_design"] == jd["base_design"]

    # API: 쿼리 없음 = xcompare.json 그대로(v0.25.3 경로) · source=full 같은 본문 · source=jig_spring = 지그 문서 · 색인
    u = f"{URL}/{a['id']}/xcompare"
    plain = client.get(u, headers=R)
    assert plain.status_code == 200
    assert plain.json() == json.loads(open(os.path.join(out, "xcompare.json"), encoding="utf-8").read())
    assert client.get(u, params={"source": "full"}, headers=R).content == plain.content
    jr = client.get(u, params={"source": "jig_spring"}, headers=R)
    assert jr.status_code == 200 and _norm(jr.json()) == _norm(jd)
    sr = client.get(f"{u}/sources", headers=R)
    assert sr.status_code == 200 and _norm(sr.json()) == _norm(idx)
    # fields: 지그 출처 모든 ok 칸 = 지그 fields fixture · 전 노드 예시 칸 = fields_example.json
    jf = json.loads((FX / "xcompare_jig_spring_fields.json").read_text(encoding="utf-8"))
    cells = ",".join(f"{c['load']}:{c['design']}" for c in jf["cells"])
    fr = client.get(f"{u}/fields", params={"cells": cells, "source": "jig_spring"}, headers=R)
    assert fr.status_code == 200, fr.text
    assert fr.json() == jf
    ex = json.loads((FX / "fields_example.json").read_text(encoding="utf-8"))
    fr = client.get(f"{u}/fields", params={"cells": ",".join(f"{c['load']}:{c['design']}" for c in ex["cells"])}, headers=R)
    assert fr.status_code == 200 and fr.json() == ex

    # 보고서(워커 lib_report → 코어 write(xc_sources=cli.sources_view)): 요약 = effective 출처 문장 글자 그대로 · 다른 출처 접힘
    html = open(os.path.join(out, "report.html"), encoding="utf-8").read()
    for s in jd["summary"]["sentences"]:
        assert html_escape(s["text"]) in html, s["id"]
    assert "<details" in html and "다른 하중 출처" in html and "<details open" not in html


def test_v35_full_only_analysis_is_v0253_shape(client, engine, case, esl_root, tmp_path):  # noqa: F811
    """설정 xcompare.sources = ["full"] → 출처 파일·색인 없음 · result.xcompare 새 키 없음(v0.25.3 꼴) · 보고서 접힘 없음."""
    import make_fixture as mf
    import xc_synth as xs
    from esl.library import _util as U
    from esl.library import analysis as an
    from esl.library import entry as en
    from esl_worker import register

    a, _, _ = _seed(client, engine, case, esl_root, base=False, jig=False, index=False)
    out = a["folder_path"]
    es, _ = mf._world()
    lib = tmp_path / "_library"
    lib.mkdir()
    items = []
    for e in es:
        d = str(lib / e.entry_id)
        en.save(e, d)
        items.append({"id": e.entry_id, "dir": d, "overlay": None})
    res, arrays = an.run(es, None, {"n_representative": 2})
    res["analysis_id"] = a["id"]
    os.makedirs(out, exist_ok=True)
    an.save(res, arrays, out, U.Writer(out, inputs=[("라이브러리", str(lib))]))
    L = {"cfg": {"xcompare": {"sources": ["full"]}}, "lib_root": str(lib), "entries": items, "target": None, "options": {},
         "analysis_id": a["id"], "title": "full", "xcompare_env": xs.env()}
    for stage in ("lib_xcompare", "lib_report"):
        _child({"stage": stage, "out": out, "progress_path": str(tmp_path / f"{stage}.progress"), "lib": L}, tmp_path)
    assert sorted(n for n in os.listdir(out) if n.startswith("xcompare")) == ["xcompare.json", "xcompare.npz"]
    got = json.loads(open(os.path.join(out, "xcompare.json"), encoding="utf-8").read())
    assert _norm(got) == _norm(json.loads((FX / "xcompare.json").read_text(encoding="utf-8")))
    with engine.begin() as conn:
        job = dict(conn.execute(sa.text("select * from jobs where id=:i"), {"i": a["job"]["id"]}).mappings().one())
        register.register_lib_analyze(conn, job, None, out)
    brief = client.get(f"{URL}/{a['id']}", headers=R).json()["result"]["xcompare"]
    assert set(brief) == {"status", "n_loads", "n_designs", "base_design", "headline"}
    assert client.get(f"{URL}/{a['id']}/xcompare/sources", headers=R).status_code == 404
    assert "다른 하중 출처" not in open(os.path.join(out, "report.html"), encoding="utf-8").read()


@pytest.mark.parametrize("effective,label", [("full", "전 노드"), ("jig_spring", "지그"), ("../jig_spring", None), ("없는출처", None)])
def test_register_effective_file_from_core_table(client, engine, case, esl_root, effective, label):  # noqa: F811
    """effective 출처 문서의 파일 이름 = 코어 출처 표(xcompare.file_names). 모르는 출처 = 색인 없음처럼(대표 문장 = 전 노드, 새 키 없음)."""
    from esl.library import xcompare as xc
    from esl_worker import register

    a, _, _ = _seed(client, engine, case, esl_root)
    d = a["folder_path"]
    with open(os.path.join(d, "analysis.json"), "w", encoding="utf-8") as fh:
        json.dump({"analysis_id": a["id"], "cases": []}, fh)
    docs = {k: json.load(open(os.path.join(d, xc.file_names(k)[0]), encoding="utf-8")) for k in ("full", "jig_spring")}
    for k, t in (("full", "전 노드 문장"), ("jig_spring", "지그 문장")):
        docs[k]["summary"]["sentences"] = [{"id": "S-BEST", "level": "good", "code": "BEST", "text": t, "refs": {}}]
        with open(os.path.join(d, xc.file_names(k)[0]), "w", encoding="utf-8") as fh:
            json.dump(docs[k], fh, ensure_ascii=False)
    ip = os.path.join(d, xc.SOURCES_JSON)
    idx = json.load(open(ip, encoding="utf-8"))
    with open(ip, "w", encoding="utf-8") as fh:
        json.dump({**idx, "effective": effective}, fh, ensure_ascii=False)
    with engine.begin() as conn:
        job = dict(conn.execute(sa.text("select * from jobs where id=:i"), {"i": a["job"]["id"]}).mappings().one())
        register.register_lib_analyze(conn, job, None, d)
    brief = client.get(f"{URL}/{a['id']}", headers=R).json()["result"]["xcompare"]
    assert brief["headline"] == f"{label or '전 노드'} 문장"
    assert brief.get("source") == (effective if label else None) and ("sources" in brief) == bool(label)
