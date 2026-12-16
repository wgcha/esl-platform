"""v0.25.4 B1 — 워커: 출처 진행 문구 · 실패 격리 · 보고서 입력 · 설정 기본값(계약 esl_library_xcompare_jig.md §5·§8.1·§9, V-0254-35·36)."""

from __future__ import annotations

import json
import os
import time

import pytest
from esl_worker import core_adapter, executor
from test_v0253_b1_xcompare_worker import _doc, _ex


def _prog(tmp_path):
    p = tmp_path / "p.progress"
    return core_adapter._xcompare_progress({"progress_path": str(p)}), p


def test_progress_source_and_design(tmp_path):
    put, p = _prog(tmp_path)
    put("출처 1/2 · 설계안 1/2")
    assert p.read_text(encoding="utf-8") == "25|출처 1/2 · 설계안 1/2"          # (0 + 1/2) / 2
    put("출처 2/2 · 설계안 1/2")
    assert p.read_text(encoding="utf-8") == "75|출처 2/2 · 설계안 1/2"
    put("출처 2/2 · 설계안 2/2")
    assert p.read_text(encoding="utf-8") == "99|출처 2/2 · 설계안 2/2"          # 99 상한
    put("출처 2/2")                                                           # 설계안 없음 = 그 출처 시작
    assert p.read_text(encoding="utf-8").startswith("50|")
    put("설계안 1/4")                                                         # 옛 문구(v0.25.3) 그대로
    assert p.read_text(encoding="utf-8") == "25|설계안 1/4"


def test_progress_label_with_source_parsed(tmp_path, monkeypatch):
    ex, jobs = _ex(tmp_path, monkeypatch)
    monkeypatch.setattr(executor.jobs_repo, "step_update", lambda *a, **k: None, raising=False)
    p = tmp_path / "x.progress"
    p.write_text("25|출처 1/2 · 설계안 1/2", encoding="utf-8")
    ex._core_progress({"step_no": 3}, str(p), [-1])
    assert jobs.labels == ["출처 1/2 · 설계안 1/2"]


def test_core_death_after_full_saved_keeps_full_doc(tmp_path, monkeypatch):
    """전 노드 문서가 먼저 저장된 뒤(지그 출처 단계) 코어가 죽어도 xcompare.json 은 덮어쓰지 않는다 — 분석·전 노드 비교는 성공."""
    def child(st, lp):
        d = core_adapter.xcompare_stub("ok", "", "")
        d.pop("reason")
        (tmp_path / "xcompare.json").write_text(json.dumps(d), encoding="utf-8")
        raise executor._StepFailed("CORE_PROCESS_DIED", "코어 프로세스가 비정상 종료했습니다(exit -9)", -9)

    ex, jobs = _ex(tmp_path, monkeypatch, run_core=child)
    state, out = ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))
    assert state == "SUCCEEDED" and out["status"] == "ok" and out["source_failed"] == "CORE_PROCESS_DIED"
    assert _doc(tmp_path)["status"] == "ok"
    assert len(jobs.warns) == 1 and "전 노드 비교는 완료" in jobs.warns[0]


def test_core_death_with_stale_old_doc_still_fails(tmp_path, monkeypatch):
    """이전 시도가 남긴 ok 문서(이번 실행이 쓴 것이 아님)는 보존 대상이 아니다 → failed 문서."""
    old = core_adapter.xcompare_stub("ok", "", "")
    old.pop("reason")
    p = tmp_path / "xcompare.json"
    p.write_text(json.dumps(old), encoding="utf-8")
    t = time.time() - 3600
    os.utime(p, (t, t))

    def boom(st, lp):
        raise executor._StepFailed("CORE_PROCESS_DIED", "죽음", -9)

    ex, jobs = _ex(tmp_path, monkeypatch, run_core=boom)
    state, out = ex._run_xcompare({"step_no": 3}, str(tmp_path / "s.log"))
    assert state == "SKIPPED" and out["status"] == "failed" and _doc(tmp_path)["status"] == "failed"


def test_stub_clears_stale_source_files(tmp_path):
    for n in ("xcompare_jig_spring.json", "xcompare_jig_spring.npz", "xcompare_sources.json", "xcompare.npz", "analysis.json"):
        (tmp_path / n).write_bytes(b"x")
    core_adapter.write_xcompare_stub(str(tmp_path), "failed", "XC_FAILED", "실패")
    left = sorted(os.listdir(tmp_path))
    assert left == ["analysis.json", "xcompare.json", "xcompare.npz"]          # 전 노드 npz·다른 파일은 그대로, 출처 문서·색인만 치움


def test_child_files_include_source_files_and_source_stage_error_keeps_full(tmp_path, monkeypatch):
    """코어 진입점(cli.xcompare_stage) 이 전 노드를 저장한 뒤 예외를 내도 failed 문서로 덮지 않고 파일 목록을 돌려준다."""
    import types

    import numpy as np
    from esl.library import cli
    from esl.library import xcompare as real

    monkeypatch.setattr(core_adapter, "_lib_cfg", lambda c: c)
    monkeypatch.setattr(core_adapter, "_load_entry",
                        lambda d, ov, raw: types.SimpleNamespace(entry_id=os.path.basename(d), raw=None, meta={"model": {}}))
    monkeypatch.setattr(core_adapter, "_read_analysis", lambda out: ({"cases": [], "grid": {"nx": 6, "ny": 4}}, {}))
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (tmp_path / "lib").mkdir()

    def stage(out, w, entries, target, res, cfg, env, base_design=None, enabled=None, echo=print):
        doc = real.empty_doc("ok")
        real.save(doc, {"grid_u": np.zeros((1, 1, 2, 2)), "load_id": np.array(["L"]), "design_id": np.array(["D"])}, out, w)
        (out_dir / "xcompare_jig_spring.json").write_text("{}", encoding="utf-8")
        raise RuntimeError("지그 단계 예외")

    monkeypatch.setattr(cli, "xcompare_stage", stage)
    spec = {"stage": "lib_xcompare", "out": str(out_dir), "progress_path": None,
            "lib": {"cfg": {}, "lib_root": str(tmp_path / "lib"), "entries": [{"id": "e1", "dir": "/x/e1", "overlay": None}],
                    "target": None, "options": {}, "analysis_id": "a1"}}
    msgs = []
    out = core_adapter.run_library_stage(spec, msgs.append)
    assert out["status"] == "ok" and "xcompare.json" in out["files"] and "xcompare_jig_spring.json" in out["files"]
    assert out["source_failed"].endswith("지그 단계 예외")
    assert json.loads((out_dir / "xcompare.json").read_text(encoding="utf-8"))["status"] == "ok"


def test_source_keys_from_core_table():
    keys = core_adapter.xcompare_source_keys()
    assert "full" in keys and "later" not in keys
    from esl.library import xcompare as real
    assert set(keys) == {k for k, v in real.SOURCES.items() if v["state"] != "later"}


def test_source_defaults_from_core_not_literal():
    """설정 xcompare 새 키(sources·default_source·jig.max_factorizations)의 대체값은 코어 상수 읽기 — 워커 리터럴 없음(§9.1).
    코어가 아직 키를 갖지 않으면(C1 병합 전) 이 시험은 건너뛴다."""
    d = core_adapter.xcompare_defaults()
    if "sources" not in d:
        pytest.skip("코어 XCOMPARE_SRC_DEFAULTS 아직 없음(C1 껍데기 병합 전)")
    from esl.library import settings as st
    assert d["sources"] == list(st.XCOMPARE_SRC_DEFAULTS["sources"])
