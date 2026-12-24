"""v0.25.4 ★ 실제 Case 파이프라인 산출물로 잰 다른 설계안 칸(계약 esl_library_xcompare_jig.md §12 — V-0254-4 · V-0254-5, §17.2 보정).

Case 는 test_xcompare_jig_real 과 같은 길(코어 ``pipeline`` extract → tstar → esl → validate + 워커 형식 tie 픽스처 → ``esl.library register``).

- V-0254-4(topo — 같은 메시 배치 · 비드만 다른 버전): 스터디 같은 메시 지그는 자기 d000 에 다시 맞춘 하중을 써서 값이 같을 수 없다(§17.2)
  → 비교 문서의 칸을 Case 파일(04_esl/jig_spring.npz 의 하중·경계)과 설계안 Case 의 추출 모델(01_extract/model.npz)만으로 다시 푼 값과 비교.
- V-0254-5(cross — 다른 메시): 같은 라이브러리 항목·같은 형상 덱으로 실제 돌린 강성 스터디 ④(격자 지그 · 강제 부여) 행과 비교.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in ("doe", "pipeline"):
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), _d))

import synth_case  # noqa: E402
import synth_jig_grid as G  # noqa: E402
import synth_lib  # noqa: E402
from test_xcompare_jig_real import LCFG, SPECS, _case, _lib  # noqa: E402

from esl.doe import eval_region  # noqa: E402
from esl.doe import jig as jg  # noqa: E402
from esl.library import _util as U  # noqa: E402
from esl.library import cli as lcli  # noqa: E402
from esl.library import store  # noqa: E402
from esl.library import xcompare as xc  # noqa: E402
from esl.mech import jig_bc  # noqa: E402

# 두 값은 같은 메시·같은 하중·같은 함수로 푼 것이라 부동소수 반올림만 다를 수 있다(계약 §12.1 의 상대 1e-9 그대로, 이 판에서 잰 값 = 0).
REL = 1e-9
BEAD_W, BEAD_L, BEAD_D = 30.0, 60.0, 8.0   # v002 비드 반폭 · 반길이 · 깊이(mm)


def _register(root, cases):
    ids = []
    for c in cases:
        rc, txt = _lib("register", "--root", root, "--case", c["out"], "--config", LCFG, "--by", "tester")
        assert rc == 0, txt
        ids.append(re.search(r"\[register\] (E[0-9a-f]{12})", txt).group(1))
    return ids


def _close(a, b, what):
    assert b and abs(a - b) <= REL * abs(b), (what, a, b)


def test_v4_topo_cell_from_real_case_files(tmp_path, monkeypatch):
    """V-0254-4 ★: 비드만 더한 버전(v002 — 같은 노드·요소 ID)에 v001 낙하의 지그 하중·경계를 준 칸 = Case 파일만으로 다시 푼 C_mix · E · umax."""
    base = str(tmp_path)
    real_plate = synth_lib.plate_xz

    def beaded(*a, **k):                          # 노드·요소 ID 그대로, 가운데 세로 띠만 면외로 올림(모서리·tie 자리 밖)
        P, conn, et, thk = real_plate(*a, **k)
        s = np.clip(1.0 - np.abs(P[:, 0] - P[:, 0].mean()) / BEAD_W, 0.0, None)
        t = np.clip(1.0 - np.abs(P[:, 2] - P[:, 2].mean()) / BEAD_L, 0.0, None)
        P = P.copy()
        P[:, 1] += BEAD_D * s * np.minimum(1.0, 2.0 * t)
        return P, conn, et, thk
    ver, nx, ny, pat, amp, scene = SPECS[0]
    cA = _case(base, 0, ver, nx, ny, pat, amp, scene)
    monkeypatch.setattr(synth_lib, "plate_xz", beaded)
    cB = _case(base, 1, "v002", nx, ny, pat, amp, scene)
    monkeypatch.undo()
    root = os.path.join(base, "esl_root")
    ids = _register(root, [cA, cB])
    for cmd in (("analyze", "--id", "AT4", "--n-representative", "1"), ("xcompare", "--analysis", "AT4")):
        rc, txt = _lib(cmd[0], "--root", root, "--config", LCFG, *cmd[1:])
        assert rc == 0, txt
    doc, _ = xc.load(store.analysis_dir(root, "AT4"), "jig_spring")
    assert doc["status"] == "ok"
    env = lcli.xcompare_env()
    er, sv = env["eval_region"], env["solver"]
    case_of = dict(zip(ids, (cA, cB)))
    entry_of = {d["id"]: d["entry_id"] for d in doc["designs"]}
    n = 0
    for c in doc["cells"]:
        src, dst = case_of[c["load"]], case_of[entry_of[c["design"]]]
        if c["relation"] == "self":
            assert src is dst
            continue
        assert c["relation"] == "topo" and c["jig"]["via"] == "node" and not c.get("skipped")
        m = U.load_npz(os.path.join(dst["out"], "01_extract", "model.npz"))
        z = U.load_npz(os.path.join(src["out"], "04_esl", "jig_spring.npz"))
        nid = np.asarray(m["node_id"])
        assert np.array_equal(nid, U.load_npz(os.path.join(src["out"], "01_extract", "model.npz"))["node_id"])
        X, conn, et = np.asarray(m["x0"], dtype=float), m["conn"], m["elem_type"]
        BC = jig_bc.load_bc(z)                                                    # Case 파일의 노드 번호 = 같은 순서의 인덱스
        sm = jg.ShellModel(X, conn, et, m["thickness"], m["E"], m["nu"], drill_factor=float(sv["drill_factor"]),
                           backend=str(sv["backend"]), **jg.solver_check_kwargs(sv))
        r = jig_bc.respond(jig_bc.factorize(sm, BC), np.asarray(z["f"], dtype=float), BC)
        ev = eval_region.eval_mask(X, conn, et, er["mode"], float(er["free_edge_mm"]), er.get("boxes") or [])
        _close(c["jig"]["C_mix"], r["energy"]["C_mix"], "C_mix")
        _close(c["jig"]["E"], r["energy"]["E"], "E")
        _close(c["umax"], float(np.linalg.norm(np.asarray(r["u"])[ev, :3], axis=1).max()), "umax")
        own = U.read_json(os.path.join(src["out"], "04_esl", "jig_spring.json"))["energy"]["E"]
        assert abs(c["jig"]["E"] / own - 1) > 1e-3                                # 형상 차이가 실제로 들어간 칸
        n += 1
    assert n == 2


def test_v5_cross_cell_equals_real_compare_study(tmp_path, monkeypatch):
    """V-0254-5 ★: 실제 항목 2개(v001 두 씬) × 다른 메시 버전(v002) 칸 = 같은 항목·같은 덱의 강성 스터디 ④ 행(C_mix · E · umax_ev).
    스터디 ④ 배치(global)를 비교 배치로 준다 — 라이브러리 기본 배치(frame)는 다른 배치라 값이 다르다(§17.2)."""
    base = str(tmp_path)
    cases = [_case(base, k, *sp) for k, sp in enumerate(SPECS)]
    root = os.path.join(base, "esl_root")
    ids = _register(root, cases)
    es = [store.load_entry(root, i, raw=True) for i in ids]
    up = os.path.join(base, "up")
    os.makedirs(up)
    deck = shutil.copy(cases[2]["c"]["rad"], os.path.join(up, "v002.rad"))
    raw = es[2].raw
    props = {"t": float(raw["thickness"][0]), "E": float(raw["E"][0]), "nu": float(raw["nu"][0])}
    rad = cases[0]["c"]["rad"]
    doe = {"id": "J5", "scenario": "compare", "title": "real", "cfg": copy.deepcopy(G.CFG_FULL),
           "entries": [{"id": i, "dir": store.entry_dir(root, i), "label": i} for i in ids[:2]],
           "shapes": [{"id": "d001", "name": "v002", "file_name": "v002.rad", "path": deck, "upload_root": up, "source": "mesh",
                       "part_id": synth_case.PART_ID, "reference": False}],
           "reference_source": "case", "inch": 75, "props": props,
           "base": {"entry_id": ids[0], "case_id": "c0", "rad_path": rad, "part_title": synth_case.PART_TITLE,
                    "case_dir": os.path.dirname(rad)},
           "load_transfer": copy.deepcopy(G.LT), "rank": G.rank_snap(grid=True, force=True)}
    out = os.path.join(base, "run")
    G.run_cmp(doe, out)
    rows = {e["entry_id"]: e for e in
            U.read_json(os.path.join(out, "run", "designs", "d001", "jig_grid.json"))["methods"]["jig_spring"]["entries"]}
    assert set(rows) == set(ids[:2])
    pl = U.read_json(os.path.join(out, "prep", "jig_grid.json"))["placement"]
    monkeypatch.setattr(xc._Ctx, "placement", lambda self, *a: dict(pl))
    env = lcli.xcompare_env()
    env["solver"] = {**env["solver"], **G.SOLVER}                                 # 스터디 설정(CFG_FULL)과 같은 솔버
    env["eval_region"] = doe["rank"]["eval_region"]
    opts = {"thresholds": None, "base_design": ids[0]}
    full, _ = xc.run(es, None, opts, env)
    jd, _ = xc.run_source("jig_spring", full, es, None, opts, env)
    ds = next(d["id"] for d in jd["designs"] if d["entry_id"] == ids[2])
    n = 0
    for c in jd["cells"]:
        if c["design"] != ds or c["load"] not in rows:
            continue
        r = rows[c["load"]]
        assert c["relation"] == "cross" and c["jig"]["via"] == "grid" and c["transfer"]["placement"] == pl["kind"]
        for k, a, b in (("C_mix", c["jig"]["C_mix"], r["C_mix"]), ("E", c["jig"]["E"], r["E"]), ("umax", c["umax"], r["umax_ev"])):
            _close(a, b, (c["load"], k))
        n += 1
    assert n == 2
