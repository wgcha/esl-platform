"""강성 스터디 단계 — 평가 영역: 최대 변위를 재는 영역 마스크와 요약(계산은 esl.doe.eval_region).
층: 아래(쓰는 것) = stage_common·stage_stiffness.
위(쓰는 곳) = stage_jig·stage_jig_methods·stage_jig_grid·stage_nodal·stage_scene·stage_jig_post·stage_solve 등 10개.
계약: esl_fint.md §6.2.
"""
from __future__ import annotations

import numpy as np

from esl.doe import eval_region as evr
from esl.doe import scenario as sc
from esl.doe.stage_common import Ctx
from esl.doe.stage_stiffness import _sm
from esl.errors import EslError


# ---------------------------------------------------------------- v0.24.0 평가 영역 마스크 (esl_fint.md §6.2)
def _ev_cfg(c: Ctx) -> dict | None:
    """새 스냅샷 평가 영역 {mode, free_edge_mm, boxes} — 스냅샷 doe.rank 에 eval_region 이 없으면 None(옛 = 계산 안 함)."""
    S_ = _sm(c)
    return None if S_ is None else S_.get("eval")


def _ev_mask(c: Ctx, mesh: dict):
    """메시의 평가 영역 노드 bool(새 스냅샷만, 아니면 None). 같은 메시(기준 노드 ID 와 같음) = 기준 메시 마스크(캐시 — 노드 ID 순서),
    다른 메시 = 그 메시 좌표로 계산."""
    E = _ev_cfg(c)
    if E is None:
        return None
    nid = np.asarray(mesh["node_id"], dtype=np.int64)
    cache = getattr(c, "_ev_cache", None)
    if cache is None:
        cache = {}
        try:
            t, _bm = sc.load_base(c.p("prep"))
            bn = np.asarray(t.mesh["node_id"], dtype=np.int64)
            cache["base"] = (bn, evr.eval_mask(t.mesh["x0"], t.mesh["conn"], t.mesh["elem_type"], E["mode"],
                                               float(E["free_edge_mm"]), E["boxes"]))
        except (EslError, OSError, KeyError):
            cache["base"] = None
        c._ev_cache = cache
    base = cache.get("base")
    if base is not None and base[0].size == nid.size and np.array_equal(base[0], nid):
        return base[1]
    return evr.eval_mask(mesh["x0"], mesh["conn"], mesh["elem_type"], E["mode"], float(E["free_edge_mm"]), E["boxes"])


def _ev_summary(c: Ctx, t) -> dict | None:
    """result.json eval_region 요약(새 스냅샷만): {mode, free_edge_mm, boxes, n_nodes, n_total}."""
    E = _ev_cfg(c)
    if E is None:
        return None
    mk = _ev_mask(c, t.mesh)
    return {**E, "n_nodes": int(np.sum(mk)), "n_total": int(mk.size)}
