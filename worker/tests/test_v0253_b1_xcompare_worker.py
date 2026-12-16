"""v0.25.3 B1 — 워커 lib_xcompare 단계(계약 esl_library_analysis_v2.md §7.2, V-0253-24 의 워커 몫·V-0253-29).

코어 자식 없이 executor._run_xcompare · core_adapter 를 직접 시험한다(전체 흐름은 test_p2_e2e.py).
"""

from __future__ import annotations

import json
import os
import sys
import types

import pytest
from esl_worker import core_adapter, executor


class _Tx:
    def __enter__(self):
        return object()

    def __exit__(self, *a):
        return False


class _Jobs:
    def __init__(self):
        self.warns = []
        self.labels = []

    def add_warnings(self, conn, jid, tok, items):
        self.warns += items

    def set_progress(self, conn, jid, tok, pct, label):
        self.labels.append(label)


def _ex(tmp_path, monkeypatch, *, options=None, cfg=None, run_core=None):
    ex = executor.Executor.__new__(executor.Executor)
    ex.job = {"id": "j1", "job_type": "LIB_ANALYZE"}
    ex.token = "t"
    ex.cdir = str(tmp_path)
    ex.lib = {"options": options or {}, "cfg": cfg or {}}
    ex._tx = lambda: _Tx()
    ex._run_core = run_core or (lambda st, lp: None)
    jobs = _Jobs()
    monkeypatch.setattr(executor, "jobs_repo", jobs)
    return ex, jobs


def _doc(tmp_path):
    with open(tmp_path / "xcompare.json", encoding="utf-8") as fh:
        return json.load(fh)


def test_disabled_by_request_writes_skipped(tmp_path, monkeypatch):
    called = []
    ex, jobs = _ex(tmp_path, monkeypatch, options={"xcompare": False}, run_core=lambda *a: called.append(1))
    state, out = ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))
    assert state == "SKIPPED" and out["status"] == "skipped" and not called and not jobs.warns
    d = _doc(tmp_path)
    assert d["status"] == "skipped" and d["reason"]["code"] == "XC_DISABLED" and d["schema"] == "esl/xcompare/1"
    for k in ("designs", "loads", "cells", "rows", "cols", "own", "pairs_load", "pairs_design", "warnings"):
        assert d[k] == [], k
    assert d["summary"] == {"sentences": [], "limit": None}


def test_disabled_by_setting_and_request_overrides(tmp_path, monkeypatch):
    ex, _ = _ex(tmp_path, monkeypatch, cfg={"xcompare": {"enabled": False}})
    assert ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))[0] == "SKIPPED"
    assert _doc(tmp_path)["reason"]["text"] == core_adapter.xcompare_reason_text("XC_DISABLED")   # 문구 = 코어 자원
    called = []
    ex, _ = _ex(tmp_path, monkeypatch, options={"xcompare": True}, cfg={"xcompare": {"enabled": False}},
                run_core=lambda *a: called.append(1))
    ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))             # 요청이 설정보다 우선 → 코어 실행
    assert called == [1]


def test_enabled_default_from_core_settings_not_literal(tmp_path, monkeypatch):
    """설정 블록에 enabled 가 없으면 코어 기본값(esl.library.settings.XCOMPARE_DEFAULTS) — 리터럴 True 없음(Verifier Minor 9)."""
    assert core_adapter.xcompare_defaults()["enabled"] is True
    called = []
    monkeypatch.setattr(core_adapter, "xcompare_defaults", lambda: {"enabled": False})
    ex, _ = _ex(tmp_path, monkeypatch, cfg={"xcompare": {}}, run_core=lambda *a: called.append(1))
    assert ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))[0] == "SKIPPED" and not called
    ex, _ = _ex(tmp_path, monkeypatch, cfg={"xcompare": {"enabled": True}}, run_core=lambda *a: called.append(1))
    ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))
    assert called                                                           # 설정 값이 있으면 그 값


def test_core_process_failure_is_warning_not_failure(tmp_path, monkeypatch):
    def boom(st, lp):
        raise executor._StepFailed("CORE_PROCESS_DIED", "코어 프로세스가 비정상 종료했습니다(exit -9)", -9)

    ex, jobs = _ex(tmp_path, monkeypatch, run_core=boom)
    state, out = ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))      # 예외 없이 반환 = 분석 계속
    assert state == "SKIPPED" and out["status"] == "failed" and out["failed"] == "CORE_PROCESS_DIED"
    d = _doc(tmp_path)
    assert d["status"] == "failed" and d["reason"]["code"] == "CORE_PROCESS_DIED" and "exit -9" in d["reason"]["text"]
    assert len(jobs.warns) == 1 and "분석은 성공" in jobs.warns[0]
    assert jobs.labels[-1] is None                                         # 진행 문구 정리


def test_cancel_propagates(tmp_path, monkeypatch):
    def cancel(st, lp):
        raise executor._Canceled()

    ex, _ = _ex(tmp_path, monkeypatch, run_core=cancel)
    with pytest.raises(executor._Canceled):
        ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))
    assert not (tmp_path / "xcompare.json").exists()


def test_child_wrote_failed_doc_adds_warning(tmp_path, monkeypatch):
    def child(st, lp):
        core_adapter.write_xcompare_stub(str(tmp_path), "failed", "XC_MEMORY", "메모리 부족")

    ex, jobs = _ex(tmp_path, monkeypatch, run_core=child)
    state, out = ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))
    assert state == "SKIPPED" and out["status"] == "failed" and "XC_MEMORY" in jobs.warns[0]


def test_ok_doc_succeeds_and_missing_file_warns(tmp_path, monkeypatch):
    def ok(st, lp):
        d = core_adapter.xcompare_stub("ok", "", "")
        d.pop("reason")
        (tmp_path / "xcompare.json").write_text(json.dumps(d), encoding="utf-8")

    ex, jobs = _ex(tmp_path, monkeypatch, run_core=ok)
    assert ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))[0] == "SUCCEEDED" and not jobs.warns
    os.remove(tmp_path / "xcompare.json")
    ex, jobs = _ex(tmp_path, monkeypatch)                                  # 코어가 파일을 안 남김
    assert ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))[0] == "SKIPPED" and len(jobs.warns) == 1


def test_progress_label_file_parsed(tmp_path, monkeypatch):
    ex, jobs = _ex(tmp_path, monkeypatch)
    steps = []
    monkeypatch.setattr(executor.jobs_repo, "step_update", lambda *a, **k: steps.append(k), raising=False)
    p = tmp_path / "x.progress"
    p.write_text("50|설계안 1/2", encoding="utf-8")
    shown = [-1]
    ex._core_progress({"step_no": 3}, str(p), shown)
    assert shown == [50] and jobs.labels == ["설계안 1/2"] and steps[0]["progress_pct"] == 50.0
    p.write_text("70", encoding="ascii")                                   # 옛 꼴(정수만)도 동작
    ex._core_progress({"step_no": 3}, str(p), shown)
    assert shown == [70] and jobs.labels == ["설계안 1/2"]


def test_lib_xcompare_child_failure_writes_stub(tmp_path):
    """코어 비교 모듈이 없거나 예외여도 자식 함수는 정상 반환 + failed 문서(분석 전체는 성공)."""
    spec = {"stage": "lib_xcompare", "out": str(tmp_path), "progress_path": None,
            "lib": {"cfg": {}, "lib_root": str(tmp_path / "lib"), "entries": [], "target": None, "options": {},
                    "analysis_id": "a1"}}
    echoes = []
    out = core_adapter.run_library_stage(spec, echoes.append)
    assert out["status"] == "failed"
    d = _doc(tmp_path)
    assert d["status"] == "failed" and d["reason"]["code"] and d["reason"]["text"]
    assert any("실패" in e for e in echoes)


def test_lib_xcompare_child_success_path(tmp_path, monkeypatch):
    """정상 경로 = 코어 진입점 cli.xcompare_stage 한 곳(코어 run 만 가짜): 코어 save 로 json·npz, env = 코어 기본(cli.xcompare_env)
    위에 작업 params xcompare_env + raw_of·progress·units_label, opts = 임계·기준 설계안·분석 격자."""
    import numpy as np
    from esl.library import cli
    from esl.library import xcompare as real

    seen = {}

    def run(entries, target, opts, env):
        seen.update(entries=entries, target=target, opts=opts, env=env)
        env["progress"]("설계안 1/2")
        assert env["raw_of"]("e1") == "raw-e1"
        doc = real.empty_doc("ok")
        return doc, {"grid_u": np.zeros((1, 1, 2, 2)), "load_id": np.array(["L"]), "design_id": np.array(["D"])}

    monkeypatch.setattr(real, "run", run)
    monkeypatch.setattr(core_adapter, "_lib_cfg", lambda c: c)
    monkeypatch.setattr(core_adapter, "_load_entry",
                        lambda d, ov, raw: types.SimpleNamespace(entry_id=os.path.basename(d), raw="raw-" + os.path.basename(d),
                                                                 meta={"model": {"units_label": "mm"}}))
    monkeypatch.setattr(core_adapter, "_read_analysis", lambda out: ({"cases": [], "grid": {"nx": 6, "ny": 4}}, {}))
    prog = tmp_path / "p.progress"
    (tmp_path / "out").mkdir()
    (tmp_path / "lib").mkdir()
    out_dir = tmp_path / "out"
    spec = {"stage": "lib_xcompare", "out": str(out_dir), "progress_path": str(prog),
            "lib": {"cfg": {"xcompare": {"sig_pct": 7.0}}, "lib_root": str(tmp_path / "lib"),
                    "entries": [{"id": "e1", "dir": "/x/e1", "overlay": None}], "target": None,
                    "options": {"base_design": "e1"}, "analysis_id": "a1", "xcompare_env": {"solver": {"x": 1}}}}
    out = core_adapter.run_library_stage(spec, lambda m: None)
    # v0.25.4: 전 노드 파일 2개가 먼저, 그 뒤 출처 문서·색인(기본 설정 sources = full + jig_spring — 가짜 항목이라 지그는 건너뜀 문서)
    assert out["status"] == "ok" and out["files"][:2] == ["xcompare.json", "xcompare.npz"]
    assert all(f.startswith("xcompare_") for f in out["files"][2:]) and "xcompare_sources.json" in out["files"]
    assert seen["env"]["solver"] == {"x": 1} and seen["env"]["units_label"] == "mm"
    dflt = cli.xcompare_env()
    assert seen["env"]["memory_margin"] == dflt["memory_margin"] and seen["env"]["mode"] == dflt["mode"]   # params 에 없는 키 = 코어 기본
    assert seen["opts"]["base_design"] == "e1" and seen["opts"]["source"] == "full" and seen["opts"]["grid"] == {"nx": 6, "ny": 4}
    assert seen["opts"]["thresholds"]["sig_pct"] == 7.0 and "cos_min" in seen["opts"]["thresholds"]    # 설정 + convergence.cos_min
    # v0.25.4 §8.1: 출처 2개 = "출처 i/n · 설계안 j/D"(전 노드 1/2 → 지그 2/2 — 마지막 문구 = 지그 출처 시작)
    assert prog.read_text(encoding="utf-8").startswith("50|출처 2/2")
    # 출처 = 전 노드뿐(["full"]) = v0.25.3 그대로: 파일 2개 · 문구 "설계안 j/D"
    for n in os.listdir(out_dir):
        os.remove(out_dir / n)
    spec["lib"]["cfg"] = {"xcompare": {"sig_pct": 7.0, "sources": ["full"]}}
    out = core_adapter.run_library_stage(spec, lambda m: None)
    assert out["status"] == "ok" and out["files"] == ["xcompare.json", "xcompare.npz"]
    assert sorted(os.listdir(out_dir)) == ["xcompare.json", "xcompare.npz"]
    assert prog.read_text(encoding="utf-8") == "50|설계안 1/2"
    assert json.loads((out_dir / "xcompare.json").read_text(encoding="utf-8"))["status"] == "ok"
    assert (out_dir / "xcompare.npz").is_file()
    # 요청이 끄면(코어 자식까지 온 경우에도) 코어가 skipped 문서 — 사유 문구 = 코어 자원
    spec["lib"]["options"] = {"xcompare": False}
    out = core_adapter.run_library_stage(spec, lambda m: None)
    d = json.loads((out_dir / "xcompare.json").read_text(encoding="utf-8"))
    assert out == {"files": ["xcompare.json"], "status": "skipped"} and d["reason"]["code"] == "XC_DISABLED"
    assert d["reason"]["text"] == core_adapter.xcompare_reason_text("XC_DISABLED")


def test_fields_adapter_delegates_to_core():
    """API 그림 자료 = 코어 fields(같은 함수). 없는 칸 = CoreError XC_NOT_AVAILABLE."""
    import numpy as np

    doc = {"thresholds": {"pair_fields_max": 4}, "cells": [{"load": "L", "design": "D", "umax_at": {"xi": 0.5, "eta": 0.5}}]}
    arr = {"grid_F": np.ones((1, 1, 3, 2, 3)), "grid_u": np.full((1, 1, 3, 2), 2.0), "load_id": np.array(["L"]),
           "design_id": np.array(["D"])}
    out = core_adapter.xcompare_fields(doc, arr, [("L", "D")], 4)
    assert out["grid"] == {"nx": 3, "ny": 2} and out["range"] == {"F": 1.0, "u": 2.0}
    with pytest.raises(core_adapter.CoreError) as ei:
        core_adapter.xcompare_fields(doc, arr, [("L", "X")], 4)
    assert ei.value.code == "XC_NOT_AVAILABLE"
