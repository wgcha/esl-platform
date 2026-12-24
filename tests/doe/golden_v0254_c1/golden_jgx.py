"""V-0254-24 골든(계약 esl_library_xcompare_jig.md §3.1·§12.2 — d3cc5d9f(v0.25.3) 코드, 코드 변경 전에 기록 — 다시 기록 금지).

격자 지그 꺼내기(stage_jig_grid._jg_prep·_jg_shape·_jg_merge_map·_jg_U·강제 경고 자리 값 → esl/doe/jig_grid.py)가 스터디 산출물을 바꾸지 않음:
세계 4개를 끝까지(bd_input → bd_mesh0 → bd_loads → bd_eval → bd_post) → 스터디 출력 전부(golden_pu.tree_sha — prep/jig_grid.json·
prep/jig_grid/g*.npz·run/designs/*/jig_grid.json·result.json·ranking.csv·사이드카·3D·report.html, 씬 포함)가 기록과 같음.

- cmp_grid          : ④ 형상 직접 비교 · 격자 지그(강제 부여 키 없음 — v0.25.1 스냅샷)
- cmp_grid_force    : ④ · 격자 지그 + 강제 부여(v0.25.2 스냅샷 — 지금 기본)
- cmp_grid_force_2g : 위 + 엔트리 E1 의 Case 스프링 α 가 달라 원천 묶음 2개(_jg_merge_map 여러 묶음 합치기)
- step_grid_force   : 옛 ③(scenario step — gmsh 가짜) · 격자 지그 + 강제 부여

기록: ESL_GOLDEN_RECORD=1 python tests/doe/golden_v0254_c1/golden_jgx.py [사례…] (d3cc5d9f 코드에서만 — git archive 로 푼 트리).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN = os.path.join(HERE, "golden.json")
DOE_T = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(DOE_T))
for p in (DOE_T, os.path.join(DOE_T, "golden_v0251_c1"), os.path.join(DOE_T, "golden_v0249_c1"),
          os.path.join(DOE_T, "golden_v0248_c1"), os.path.join(ROOT, "packages", "beadgraph", "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

CASES = ("cmp_grid", "cmp_grid_force", "cmp_grid_force_2g", "step_grid_force")


def compute_out(case: str, tmp: str, mp) -> str:
    import synth_jig_grid as G
    if case.startswith("cmp_"):
        doe, out, A = G.cmp_world(tmp, rank=G.rank_snap(grid=True, force=case != "cmp_grid"))
        if case.endswith("_2g"):                                 # E1 Case 스프링 α 다름 → 원천 묶음 2개
            u = G.u_drop(A, 1)
            F = G.forces(A, u)
            G.write_case(os.path.join(tmp, "cases", "c1"), A, u, G.case_jig(A, u, F, alpha=0.02))
        G.run_cmp(doe, out)
        return out
    if case == "step_grid_force":
        doe, out, A = G.step_world(tmp, rank=G.rank_snap(grid=True, force=True))
        with G.fake_gmsh(mp):
            G.run_step(doe, out, A)
        return out
    raise KeyError(case)


def compute(case: str, tmp: str, mp) -> dict:
    from golden_pu import tree_sha
    return tree_sha(compute_out(case, tmp, mp), tmp, scene=True)


def load() -> dict:
    with open(GOLDEN, encoding="utf-8") as fh:
        return json.load(fh)


def _record():
    import pytest
    only = [c for c in sys.argv[1:] if c in CASES] or list(CASES)
    doc = load() if os.path.isfile(GOLDEN) else {"cases": {}, "unstable": {}}
    for case in only:
        runs = []
        for _ in range(2):                                       # 같은 코드 두 번 = 결정적인 파일만 골든에
            tmp = tempfile.mkdtemp(prefix=f"g0254_{case}_")
            with pytest.MonkeyPatch.context() as mp:
                runs.append(compute(case, tmp, mp))
        a, b = runs
        unstable = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        doc["cases"][case] = {k: v for k, v in a.items() if k not in unstable}
        doc["unstable"][case] = unstable
        print(case, len(a), "files,", len(unstable), "unstable", flush=True)
    with open(GOLDEN, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)


if __name__ == "__main__":
    if os.environ.get("ESL_GOLDEN_RECORD") != "1":
        raise SystemExit("ESL_GOLDEN_RECORD=1 로만 기록(d3cc5d9f 코드)")
    _record()
