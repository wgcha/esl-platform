"""v0.26.0 지그 변위·지그 스프링의 대표 지수 판정(MAC + |최대 변위 오차|) — 계약 docs/contracts/esl_simple_screens.md §6 J1~J5(코어).

J4 의 API 쪽은 backend/tests/test_val_src_api.py(test_v0260_j4_*). J2 는 계획 열 judge 를 전부 "full"(= v0.25.4 판정)로 돌린 실행과 파일 단위 비교.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil

import pytest
import vt_compat as VC
import vt_golden as G

from esl import config as cfgm
from esl import pipeline
from esl import val_metrics as vm
from esl import val_src as vs
from esl.errors import EslError
from esl.report import case_report

INDEX_KEYS = ("jig_disp", "jig_spring")
CCFG = {"max_err_pct_max": 10.0, "p90_err_max": 20.0}
CRIT = {"disp_rms_rel_max": 0.05, "disp_rms_rel_cond_max": 0.10, "disp_max_rel_max": 0.05, "mac_min": 0.95,
        "mac_cond_min": 0.90, "reaction_rel_max": 1e-6, "disp_noise_rel_max": 1e-3, "hotspot_strain_rel_err_max": 0.1,
        "noise_strain_rel_max": 0.05, "umax_err_max": 0.10, "umax_err_cond_max": 0.20}
VALS = {"disp_rms_rel": 0.01, "disp_max_rel": 0.02, "mac": 0.99, "reaction_rel": 0.5, "disp_noise_rel": 1e-6,
        "hotspot1_strain_rel_err": 0.01, "field_max_err_pct": 1.0, "field_p90_err_pct": 2.0,
        "noise_hotspot_strain_rel": 1e-4, "reaction_sum_rel": 1e-9, "u_rel_linear_rigid_rel": 1e-9,
        "noise_force_rel": None, "umax_err": -0.05}


def _judge(und=None, **vals):
    rows = vm.metric_rows({**VALS, **vals}, CRIT, CCFG, reaction_role="info", judge="index")
    return {m["metric"]: m for m in rows}, vm.verdict_of(rows, und)


def _j(*p):
    with open(os.path.join(*p), encoding="utf-8") as fh:
        return json.load(fh)


# ====================================================================== J1 경계값
UP = lambda x: math.nextafter(x, math.inf)       # noqa: E731
DN = lambda x: math.nextafter(x, -math.inf)      # noqa: E731


@pytest.mark.parametrize("sign", [1.0, -1.0])
@pytest.mark.parametrize("mag,grade", [(0.0, "PASS"), (DN(0.10), "PASS"), (0.10, "PASS"), (UP(0.10), "CONDITIONAL"),
                                       (DN(0.20), "CONDITIONAL"), (0.20, "CONDITIONAL"), (UP(0.20), "FAIL"),
                                       (math.inf, "FAIL")])
def test_j1_umax_boundaries(sign, mag, grade):
    m, (v, fail, cond) = _judge(umax_err=sign * mag)
    r = m["umax_err"]
    assert r["value"] == sign * mag and math.copysign(1.0, r["value"]) == sign       # 부호 있는 값 그대로
    assert (r["grade"], r["criterion"], r["criterion_cond"], r["sense"], r["role"], r["abs"]) == (grade, 0.10, 0.20, "max",
                                                                                                "judge", True)
    assert r["pass"] is (grade == "PASS") and v == grade
    assert (fail, cond) == ((["UMAX_ERR"] if grade == "FAIL" else []), (["UMAX_ERR"] if grade == "CONDITIONAL" else []))


@pytest.mark.parametrize("mac,grade", [(0.95, "PASS"), (DN(0.95), "CONDITIONAL"), (0.90, "CONDITIONAL"), (DN(0.90), "FAIL")])
def test_j1_mac_boundaries(mac, grade):
    m, (v, fail, cond) = _judge(mac=mac)
    assert m["mac"]["grade"] == v == grade and "abs" not in m["mac"]
    assert (fail, cond) == ((["MAC"] if grade == "FAIL" else []), (["MAC"] if grade == "CONDITIONAL" else []))


def test_j1_null_undetermined_and_worst_of():
    m, (v, fail, _c) = _judge(umax_err=None)
    assert m["umax_err"]["status"] == "skipped" and m["umax_err"]["grade"] is None and (v, fail) == ("FAIL", ["UMAX_ERR"])
    assert _judge(umax_err=float("nan"))[1][0] == "FAIL"
    assert _judge("NO_FULL_SOLVE", umax_err=None, mac=None)[1] == ("UNDETERMINED", [], [])
    assert _judge(umax_err=0.15, mac=0.92)[1] == ("CONDITIONAL", [], ["MAC", "UMAX_ERR"])
    assert _judge(umax_err=-0.30, mac=0.92)[1] == ("FAIL", ["UMAX_ERR"], ["MAC"])


# ====================================================================== J3 판정 제외 지표
def test_j3_other_metrics_are_info_only():
    m, (v, fail, cond) = _judge(disp_rms_rel=0.3, disp_max_rel=0.9, reaction_rel=5.0, disp_noise_rel=1.0)
    assert (v, fail, cond) == ("PASS", [], [])
    for k, x in (("disp_rms_rel", 0.3), ("disp_max_rel", 0.9), ("reaction_rel", 5.0), ("disp_noise_rel", 1.0)):
        assert m[k] == {"metric": k, "value": x, "criterion": None, "pass": None, "role": "info"}
    assert list(m)[:6] == ["disp_rms_rel", "disp_max_rel", "mac", "reaction_rel", "disp_noise_rel", "umax_err"]
    full = vm.metric_rows(VALS, CRIT, CCFG, reaction_role="info")                    # full 묶음 = 지금 행 그대로(기본값)
    assert not any(r["metric"] == "umax_err" for r in full)
    assert [r["metric"] for r in full if r["role"] == "judge"] == ["disp_rms_rel", "disp_max_rel", "mac", "disp_noise_rel"]


def test_plan_column_and_judge_sets():
    assert {r["key"]: r["judge"] for r in vs.VAL_PLAN} == {
        "jig": "full", "jig_disp": "index", "jig_spring": "index", "full": "full", "bforce": "full", "fint": "full"}
    assert set(vs.JUDGE_METRICS) == set(vm.JUDGE_SETS)
    base = [r["metric"] for r in vm.JUDGE_ROWS]
    for k, rows in vm.JUDGE_SETS.items():
        assert tuple(r["metric"] for r in rows if r["metric"] not in base) == vs.JUDGE_METRICS[k]
    assert vm.criteria_keys("index") == ("mac_min", "mac_cond_min", "umax_err_max", "umax_err_cond_max")
    with pytest.raises(EslError) as ei:
        vm.judge_set("jig_spring")
    assert ei.value.code == "CONFIG_INVALID"


# ====================================================================== J5 설정
def _with(extra):
    c = cfgm.load_config(os.path.join(G.ROOT, "tests", "fixtures", "cumulative", "esl_v072.yaml"))
    c["validation"].update(extra)
    return cfgm.validate_settings(c)


def test_j5_settings_defaults_hash_and_errors():
    c = _with({})
    assert not set(cfgm.VALIDATION_INDEX_DEFAULTS) & set(c["validation"])            # 주입 없음
    sha = hashlib.sha256(json.dumps(cfgm.redacted_settings(c), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    assert sha == "c254572d56829ed1e713be096bec394a4b4092c8a247a2b0e62e886d92e1f1ef"  # v0.24.4 부터 같은 값
    S = cfgm.validation_index_settings
    assert S(c) == S(None) == {"umax_err_max": 0.10, "umax_err_cond_max": 0.20}
    assert S(_with({"umax_err_max": 0.3})) == {"umax_err_max": 0.3, "umax_err_cond_max": 0.3}      # 조건부만 없음 = max
    assert S(_with({"umax_err_max": 0.05})) == {"umax_err_max": 0.05, "umax_err_cond_max": 0.20}
    assert S(_with({"umax_err_max": 0.1, "umax_err_cond_max": 0.1})) == {"umax_err_max": 0.1, "umax_err_cond_max": 0.1}
    for extra, key in [({"umax_err_max": 0.2, "umax_err_cond_max": 0.1}, "validation.umax_err_cond_max"),
                       ({"umax_err_cond_max": 0.05}, "validation.umax_err_cond_max"),               # 기본 0.10 보다 작음
                       ({"umax_err_max": 0.0}, "validation.umax_err_max"), ({"umax_err_max": -0.1}, "validation.umax_err_max"),
                       ({"umax_err_max": "x"}, "validation.umax_err_max"),
                       ({"umax_err_cond_max": 0.0}, "validation.umax_err_cond_max")]:
        with pytest.raises(EslError) as ei:
            _with(extra)
        assert ei.value.code == "CONFIG_INVALID" and key in str(ei.value), extra


def test_j5_example_yaml_documents_defaults():
    p = os.path.join(G.ROOT, "config", "esl.example.yaml")
    txt = G._read(p)
    assert not set(cfgm.VALIDATION_INDEX_DEFAULTS) & set(cfgm.load_config(p)["validation"])
    for k, v in cfgm.VALIDATION_INDEX_DEFAULTS.items():
        assert f"\n  # {k}: {v:.2f} " in txt
        for name in ("esl_platform.example.yaml", "esl_platform.prod.example.yaml"):
            assert k in G._read(os.path.join(G.ROOT, "config", name))


# ====================================================================== J2·J4 실제 파이프라인
def _files(out, root):
    h = {}
    for sub in (pipeline.D_VAL, pipeline.D_EXPORT, pipeline.D_REPORT):
        for dp, _d, fns in os.walk(os.path.join(out, sub)):
            for f in fns:
                p = os.path.join(dp, f)
                h[os.path.relpath(p, out).replace(os.sep, "/")] = G.file_hash(p, root)
    return h


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    """지그 3방식 + 경계력·내력 Case 를 새 계획(new)과 judge 전부 full 인 계획(old = 옛 판정)으로 ④ 검증·보고서."""
    root = str(tmp_path_factory.mktemp("vidx"))
    r = G.build_case("jig", root)
    old = os.path.join(root, "old")
    shutil.copytree(r["out"], old)
    lines: dict[str, list[str]] = {"new": [], "old": []}

    def rerun(out, sink):
        for st in ("validate", "export", "report"):
            pipeline.run(stage=st, **{**r["kw"], "out": out, "echo": sink.append})
    rerun(r["out"], lines["new"])
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(vs, "VAL_PLAN", tuple({**x, "judge": "full"} for x in vs.VAL_PLAN))
        rerun(old, lines["old"])
    return {"new": r["out"], "old": old, "root": root, "lines": lines, "rec": r}


def test_j2_only_index_sources_change(pair):
    a, b = _files(pair["old"], pair["old"]), _files(pair["new"], pair["new"])
    assert set(a) == set(b)
    assert {k for k in a if a[k] != b[k]} == {f"05_val/{k}/{f}" for k in INDEX_KEYS for f in ("validation.json", "validation.csv")} | {
        "05_val/sources.json", "07_report/report.html"}
    for k in INDEX_KEYS:                                                             # 문서 안에서도 판정·metrics·criteria 만
        x, y = (_j(pair[w], "05_val", k, "validation.json") for w in ("old", "new"))
        assert list(x) == list(y)
        assert {q for q in x if G.strip(x[q]) != G.strip(y[q])} - {"created_at"} <= {"verdict", "fail_reasons", "cond_reasons",
                                                                                     "metrics", "criteria"}
        assert y["criteria"]["umax_err_max"] == 0.10 and y["criteria"]["umax_err_cond_max"] == 0.20
        assert {q: v for q, v in y["criteria"].items() if not q.startswith("umax_err")} == x["criteria"]
        m = {q["metric"]: q for q in y["metrics"]}
        assert m["umax_err"]["value"] == y["disp"]["umax_err"] and m["umax_err"]["abs"] is True
        assert [q["value"] for q in y["metrics"] if q["metric"] != "umax_err"] == [q["value"] for q in x["metrics"]]
    rows = [{r["key"]: r for r in _j(pair[w], "05_val", vs.SOURCES_JSON)["rows"]} for w in ("old", "new")]
    for k in vs.KEYS:
        if k in INDEX_KEYS:
            assert "umax_err" in rows[1][k]["metrics"] and rows[1][k]["verdict_scheme"] == vm.VERDICT_SCHEME
        else:
            assert rows[0][k] == rows[1][k]
    # echo: 다른 출처 줄은 바이트 불변(시간 없음), 지그 두 줄만 다름
    pick = lambda w: [x for x in pair["lines"][w] if x.startswith("[validate]")]     # noqa: E731
    la, lb = pick("old"), pick("new")
    assert len(la) == len(lb)
    changed = [q for p, q in zip(la, lb) if p != q]
    assert [q.split(":")[0] for q in changed] == [f"[validate] {k}" for k in INDEX_KEYS]
    assert all("최대 변위 오차=" in q and "(|값| PASS ≤0.1 · 조건부 ≤0.2)" in q for q in changed)
    # run.json 요약: 두 출처만 umax_err
    ss = _j(pair["new"], "run.json")["stages"]["validate"]["summary"]["sources"]
    assert {k for k, x in ss.items() if "umax_err" in x} == set(INDEX_KEYS)


def test_j2_vt_compat_back_equals_old(pair):
    """옛 골든 되돌림 도구가 새 문서를 옛 판정 문서와 같은 v0.24.4 형식으로 되돌린다(골든 비교의 근거)."""
    for k in INDEX_KEYS:
        x, y = (VC.back_validation(_j(pair[w], "05_val", k, "validation.json")) for w in ("old", "new"))
        assert G.json_hash(x) == G.json_hash(y), k
    x, y = (VC.back_sources(_j(pair[w], "05_val", vs.SOURCES_JSON), os.path.join(pair[w], "05_val")) for w in ("old", "new"))
    assert G.json_hash(x) == G.json_hash(y)


def _revalidate(pair, tmp_path, extra):
    """새 Case 사본을 validation 에 extra(yaml 줄)를 더한 설정으로 다시 검증 → (out, sources.json 행)."""
    out = os.path.join(str(tmp_path), "out")
    shutil.copytree(pair["new"], out)
    txt = G._read(pair["rec"]["cfg"])
    i = txt.index("\n  disp_max_rel_max:")
    cfg = os.path.join(str(tmp_path), "cfg.yaml")
    with open(cfg, "w", encoding="utf-8") as fh:
        fh.write(txt[:i] + "".join(f"\n  {k}: {v:.9e}" for k, v in extra.items()) + txt[i:])
    pipeline.run(stage="validate", **{**pair["rec"]["kw"], "out": out, "config_path": cfg})
    return out, {r["key"]: r for r in _j(out, "05_val", vs.SOURCES_JSON)["rows"]}


def test_j3_pipeline_pass_when_rms_and_max_exceed(pair, tmp_path):
    """이 합성 Case 는 절점별 최댓값이 5 % 를 넘어 옛 판정 FAIL — 새 판정은 MAC·umax 등급만 따르고, umax 기준 안이면 PASS."""
    old, new = ({r["key"]: r for r in _j(pair[w], "05_val", vs.SOURCES_JSON)["rows"]} for w in ("old", "new"))
    _out, wide = _revalidate(pair, tmp_path, {"umax_err_max": 0.15})
    for k in INDEX_KEYS:
        assert old[k]["verdict"] == "FAIL" and "DISP_MAX" in old[k]["fail_reasons"] and new[k]["metrics"]["disp_max_rel"] > 0.05
        g = vm.tier(abs(new[k]["metrics"]["umax_err"]), 0.10, 0.20)
        assert new[k]["metrics"]["mac"] >= 0.95 and new[k]["verdict"] == g and new[k]["fail_reasons"] == []
        assert (wide[k]["verdict"], wide[k]["fail_reasons"], wide[k]["cond_reasons"]) == ("PASS", [], [])


def test_j4_old_results_report_unchanged(pair, tmp_path):
    """저장된 옛 결과(umax 기준 없음)를 새 코드로 그리면 옛 판정·옛 문구 그대로."""
    cp = os.path.join(str(tmp_path), "case")
    shutil.copytree(pair["old"], cp)
    rec = _j(cp, "run.json")
    kw = {k: rec["config"]["snapshot"]["report"][k] for k in ("max_points", "top_forces")}
    html = case_report.build_case_report(cp, record=rec, **kw)[0]
    assert G.norm_text(html, cp) == G.norm_text(G._read(os.path.join(pair["old"], "07_report", "report.html")), pair["old"])
    blk = html[html.index("<!--val-src-->"):html.index("<!--/val-src-->")]
    assert "DISP_MAX" in blk and "최대 변위 오차" not in blk and "UMAX_ERR" not in blk


def test_report_new_rule_text(pair):
    a, b = (G._read(os.path.join(pair[w], "07_report", "report.html")) for w in ("old", "new"))
    cut = lambda s: s[s.index("<!--val-src-->"):s.index("<!--/val-src-->")]          # noqa: E731
    ta, tb = cut(a), cut(b)
    note = [x for x in tb.split("<p ") if "지그 변위·지그 스프링: 판정 = " in x]
    assert len(note) == 1 and "PASS ≥0.95 · 조건부 ≥0.9" in note[0] and "PASS ≤10 · 조건부 ≤20" in note[0]
    ra, rb = (t.split("<tr>") for t in (ta, tb))
    assert len(ra) == len(rb)
    diff = [y for x, y in zip(ra[1:], rb[1:]) if x != y]
    assert len(diff) == 2 and all(any(vs.LABEL[k] in d for k in INDEX_KEYS) for d in diff)   # 다른 행은 바이트 그대로
    # 표 밖도 그대로(조건부 배지가 생기면 붙는 기존 .cond CSS 1줄만 예외)
    rest = lambda s: "".join(x for x in s.splitlines(True) if not x.startswith(".cond{"))    # noqa: E731
    assert rest(G.norm_text(a.replace(ta, ""), pair["old"])) == rest(G.norm_text(b.replace(tb, ""), pair["new"]))


def test_settings_reach_index_sources_only(pair, tmp_path):
    """설정값이 지그 두 출처 criteria·판정에만 들어간다(좁힌 기준 → 조건부/FAIL)."""
    um = {k: abs(_j(pair["new"], "05_val", k, "validation.json")["disp"]["umax_err"]) for k in INDEX_KEYS}
    assert min(um.values()) > 0
    out, rows = _revalidate(pair, tmp_path, {"umax_err_max": min(um.values()) / 2})
    for k in INDEX_KEYS:
        assert (rows[k]["verdict"], rows[k]["cond_reasons"]) == ("CONDITIONAL", ["UMAX_ERR"])
    for k in ("full", "bforce", "fint", "jig"):
        assert not any(q.startswith("umax_err") for q in _j(out, "05_val", vs.plan(k)["dir"], "validation.json")["criteria"])
