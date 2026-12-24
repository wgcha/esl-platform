"""v0.25.3 회귀 V-0253-21~25 (계약 esl_library_analysis_v2.md §9·§10.3): v0.25.2(062dfd7c) 골든 지문 · 보고서 xc=None 바이트 ·
비교 단계 실패가 분석을 막지 않음 · 보고서 문장 = xcompare.json 문장."""
import html as H
import json
import os
import re
import sys

import pytest

import xc_synth as xs
from esl.library import _util as U
from esl.library import analysis as an
from esl.library import cli
from esl.library import report_analysis as ra
from esl.library import settings as st
from esl.library import xcompare as xc

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "golden"))
import v0252_digest  # noqa: E402

CFG = os.path.join(os.path.dirname(os.path.dirname(HERE)), "config", "library.example.yaml")


@pytest.fixture(scope="module")
def v0252(tmp_path_factory):
    with open(os.path.join(HERE, "golden", "v0252_digest.json"), encoding="utf-8") as fh:
        gold = json.load(fh)
    return gold, v0252_digest.digest(str(tmp_path_factory.mktemp("v0252")))


def test_v21_22_23_v0252_outputs_complete(v0252):
    """산출물·배열 이름 목록 = 062dfd7c 기록."""
    gold, now = v0252
    assert set(now) == set(gold)


@pytest.mark.recorded_golden
def test_v21_22_23_v0252_golden(v0252):
    """compare.json·버전 비교 보고서(V-21) · report_analysis.write(xc=None)(V-22) · analysis.json(created_at 제외)·
    mapped_loads.npz 배열·envelope.csv·representatives.csv(V-23) = 062dfd7c 코드로 만든 지문."""
    gold, now = v0252
    diff = sorted(k for k in gold if gold[k] != now[k])
    assert not diff, diff


@pytest.fixture(scope="module")
def analysed(tmp_path_factory):
    root = str(tmp_path_factory.mktemp("xc_reg"))
    es = [xs.entry("g1", "v001", 1, ("A", "B", 0.0), 1.0), xs.entry("g2", "v001", 2, ("B", "A", 0.3), 1.2, drop="Face"),
          xs.entry("g3", "v002", 1, ("A", "B", 0.1), 0.9, nx=30, ny=20),
          xs.entry("g4", "v002", 2, ("B", "A", 0.2), 1.1, nx=30, ny=20, drop="Face", verdict="CONDITIONAL")]
    res, arrays = an.run(es, es[0], {"n_representative": 2})
    res["analysis_id"] = "AXC"
    d = os.path.join(root, "_analysis", "AXC")
    w = U.Writer(root)
    w.makedirs(d)
    an.save(res, arrays, d, w)
    return {"root": root, "dir": d, "entries": es, "res": res, "w": w}


def _report(a, name, xcv):
    out = os.path.join(a["dir"], name)
    res = U.read_json(os.path.join(a["dir"], "analysis.json"))
    ra.write(res, out, None, None, {"analysis_id": "AXC"}, xc=xcv)
    return open(out, encoding="utf-8").read()


def test_v24_stage_failure_does_not_fail_analysis(analysed, monkeypatch):
    a = analysed
    cfg = st.load(CFG)
    before = {n: open(os.path.join(a["dir"], n), "rb").read() for n in ("analysis.json", "envelope.csv")}

    def boom(*_a, **_k):
        raise RuntimeError("가짜 실패")
    monkeypatch.setattr(xc, "run", boom)
    doc = cli.xcompare_stage(a["dir"], a["w"], a["entries"], a["entries"][0], a["res"], cfg, xs.env(), echo=lambda s: None)
    assert doc["status"] == "failed" and doc["reason"]["code"] == "XC_FAILED" and "가짜 실패" in doc["reason"]["text"]
    saved, arr = xc.load(a["dir"])
    assert saved["status"] == "failed" and arr is None and tuple(saved) == xc.DOC_KEYS
    for n, b in before.items():
        assert open(os.path.join(a["dir"], n), "rb").read() == b
    old = _report(a, "r_none.html", None)
    bad = _report(a, "r_failed.html", {"doc": saved, "arrays": None})
    i = old.index("</header>") + len("</header>")
    assert bad.startswith(old[:i]) and bad.endswith(old[i:])
    line = bad[i:len(bad) - len(old) + i]
    assert line.startswith("<p class='muted xc-reason'>") and "비교 요약 없음" in line and line.count("<p") == 1
    # 끔 = skipped
    doc = cli.xcompare_stage(a["dir"], a["w"], a["entries"], None, a["res"], cfg, xs.env(), enabled=False,
                             echo=lambda s: None)
    assert doc["status"] == "skipped" and doc["reason"]["code"] == "XC_DISABLED"


def test_v25_report_sentences_from_json(analysed):
    a = analysed
    cfg = st.load(CFG)
    doc = cli.xcompare_stage(a["dir"], a["w"], a["entries"], a["entries"][0], a["res"], cfg, xs.env(),
                             echo=lambda s: None)
    assert doc["status"] == "ok", doc.get("reason")
    saved, arr = xc.load(a["dir"])
    page = _report(a, "report.html", {"doc": saved, "arrays": arr})
    uls = re.findall(r"<ul class='sent'>(.*?)</ul>", page, re.S)
    got = [H.unescape(x) for x in re.findall(r"<li class='[a-z]+'(?: data-id='[^']*')?>(.*?)</li>", uls[0], re.S)]
    assert got == [s["text"] for s in saved["summary"]["sentences"]]
    lim = re.findall(r"<li class='muted'>(.*?)</li>", uls[-1], re.S)
    assert [H.unescape(x) for x in lim] == [saved["summary"]["limit"]["text"]]
    # 구성: 요약 → 1 → 2 → 상세(닫힘, 옛 절 1~7) → 한계, 새 구성에서 옛 "변형 모드" 이름·셀 번호 툴팁 없음
    pos = [page.index(t) for t in ("<h2>요약</h2>", "<h2>1. 하중 × 설계안 비교</h2>", "<h2>2. 등가하중 · 변형 모드 비교</h2>",
                                   "<details class='detail'>", "<h2>1. 대상 · 필터 · 설정</h2>", "<h2>7. 한계</h2>",
                                   "</details>", "<h2>한계</h2>")]
    assert pos == sorted(pos)
    assert "<details class='detail' open" not in page
    assert ">변형 모드<" not in page and "변형 모드 전체" not in page and "셀 (" not in page
    assert page.count("<table class='xm'>") == 2 and "●" in page and "class=\"pin\"" in page
    data = json.loads(re.search(r"<script type='application/json' id='esl-data'>(.*?)</script>", page, re.S).group(1))
    assert data["xcompare"]["sentences"] == got
