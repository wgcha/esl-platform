"""하중 패턴 공용 모듈 — 정규화 격자 셀 특징 · cos · 하중 중심 · 집중도 · 위치 낱말 구역
(계약 esl_library_analysis_v2.md §3.1·§5.1·§6.2, D-0.25.3-9).

- 셀 특징 ``[F_loc, M_loc/L_c]``(L_c = 셀 크기 √(L_ξ L_η / (nx ny))) — 종합분석 SVD(``analysis.run``)·버전 비교
  (``compare``)·종합분석 v2(``xcompare``)가 같은 식 1개를 쓴다(옛 ``compare._feature`` 본문 + ``analysis.py:308`` 식을 옮김,
  결과 바이트 불변 — V-0253-7·21·23). 단위 노름 내적 = 하중 패턴 cos.
- 새 식 2개(§5.1): 하중 중심 (ξ,η) = Σ_c ‖F_c‖·중심_c / Σ_c ‖F_c‖, 집중도 = ‖F_c‖ 큰 셀 상위 ``frac`` 비율의 합 / 전체 합
  (상위 k = max(1, frac × 셀 수), 소수 부분은 다음 셀의 그 비율만 — 균일 = frac, 한 셀 = 1).
- 위치 낱말: 정규화 좌표 3 × 3 구역(ξ 좌·가운데·우 × η 아래·가운데·위, 경계 1/3·2/3) → 키 ``LB``…``RT``,
  이동 방향 8방위 → ``L``·``R``·``B``·``T``·``LB``…(문구는 resources/lib_summary_messages.json ZONE_*·DIR_*).

순수 모듈: numpy·``esl.library.normalize`` 만(파일 IO·설정 해석·esl.doe import 없음).
"""
from __future__ import annotations

import math

import numpy as np

from esl.library import normalize as nz

COARSEN_MIN_GRID = (12, 7)             # 이 이하(두 방향 모두) 격자에서는 coarsen 무시
ZONE_EDGES = (1.0 / 3.0, 2.0 / 3.0)
ZONE_COLS = ("L", "C", "R")            # ξ
ZONE_ROWS = ("B", "M", "T")            # η


# ---------------------------------------------------------------- 셀 특징
def cell_size(L_xi, L_eta, nx: int, ny: int) -> float:
    """셀 크기 L_c = √(L_ξ L_η / (nx ny))."""
    return float(np.sqrt(float(L_xi) * float(L_eta) / (nx * ny)))


def cell_feature(F, M, Lc) -> np.ndarray:
    """셀 합력·합모멘트 (…, nx, ny, 3) → 특징 (…, 6·nx·ny) = [F_loc, M_loc/L_c] (Lc 는 스칼라 또는 앞 차원에 맞춰 퍼지는 배열)."""
    F = np.asarray(F)
    M = np.asarray(M)
    lead = F.shape[:-3]
    return np.concatenate([F.reshape(lead + (-1,)), (M / Lc).reshape(lead + (-1,))], axis=-1)


def coarsen_half(F, M, C):
    """2×2 셀 묶음: 합력 합, 모멘트는 묶음 중심(소속 셀 중심 평균)으로 이동 M' = Σ(M + (c − c') × F).
    F, M, C: (nx, ny, 3) 같은 좌표계. 홀수 변의 마지막 묶음은 1열(행). 반환 (F2, M2, C2) (⌈nx/2⌉, ⌈ny/2⌉, 3)."""
    nx, ny = F.shape[:2]
    mx, my = (nx + 1) // 2, (ny + 1) // 2
    I, J = np.arange(nx) // 2, np.arange(ny) // 2

    def pool(G):
        out = np.zeros((mx, my) + G.shape[2:])
        np.add.at(out, (I[:, None], J[None, :]), G)
        return out

    cnt = pool(np.ones((nx, ny)))
    C2 = pool(C) / cnt[..., None]
    F2 = pool(F)
    M2 = pool(M + np.cross(C - C2[I][:, J], F))
    return F2, M2, C2


def coarse_on(coarsen, nx, ny) -> bool:
    return coarsen == "half" and not (nx <= COARSEN_MIN_GRID[0] and ny <= COARSEN_MIN_GRID[1])


def feature(e, coarsen=False) -> np.ndarray:
    """라이브러리 항목 정규화 격자 요약(cell_F_loc·cell_M_loc) → 셀 특징(단위 노름 아님)."""
    g = e.meta["grid"]
    nx, ny = int(g["nx"]), int(g["ny"])
    fr = e.meta["frame"]
    F = np.asarray(e.summary["cell_F_loc"], dtype=np.float64)
    M = np.asarray(e.summary["cell_M_loc"], dtype=np.float64)
    if coarse_on(coarsen, nx, ny):
        C = e.summary.get("cell_center") if hasattr(e.summary, "get") else None
        C = nz.cell_centers(fr, nx, ny) if C is None else np.asarray(C, dtype=np.float64)
        Cl = C.reshape(-1, 3) @ nz.rotation(fr).T            # 국부 좌표(F·M 과 같은 좌표계)
        F, M, _ = coarsen_half(F, M, Cl.reshape(nx, ny, 3))
        nx, ny = F.shape[:2]
    return cell_feature(F, M, cell_size(fr["L_xi"], fr["L_eta"], nx, ny))


def unit(x) -> np.ndarray | None:
    x = np.asarray(x, dtype=np.float64).reshape(-1)
    n = float(np.linalg.norm(x))
    return x / n if n > 0 else None


def cos(a, b) -> float | None:
    """하중 패턴 유사도 = 단위 특징 내적. 한쪽이 0 이면 None."""
    ua, ub = unit(a), unit(b)
    return None if ua is None or ub is None else float(ua @ ub)


# ---------------------------------------------------------------- 새 식 2개 (§5.1)
def _cell_mag(F) -> np.ndarray:
    F = np.asarray(F, dtype=np.float64)
    return np.linalg.norm(F, axis=-1) if F.ndim == 3 else np.abs(F)


def load_center(F) -> tuple[float, float] | None:
    """셀 합력 (nx, ny, 3) | 셀 크기 (nx, ny) → 하중 중심 (ξ, η) ∈ [0, 1]² (셀 중심 ((i+½)/nx, (j+½)/ny) 의 ‖F_c‖ 가중 평균).
    합이 0 이면 None."""
    m = _cell_mag(F)
    tot = float(m.sum())
    if tot <= 0:
        return None
    nx, ny = m.shape
    xi = (np.arange(nx) + 0.5) / nx
    eta = (np.arange(ny) + 0.5) / ny
    return float((m.sum(axis=1) * xi).sum() / tot), float((m.sum(axis=0) * eta).sum() / tot)


def concentration(F, frac: float) -> float | None:
    """집중도 = ‖F_c‖ 큰 셀 상위 frac 비율의 합 / 전체 합(상위 k = max(1, frac·셀 수), 소수 부분은 다음 셀 비율만). 합 0 = None."""
    m = np.sort(_cell_mag(F).reshape(-1))[::-1]
    tot = float(m.sum())
    if tot <= 0:
        return None
    k = max(1.0, float(frac) * m.size)
    n = min(int(math.floor(k)), m.size)
    s = float(m[:n].sum())
    if n < m.size:
        s += (k - n) * float(m[n])
    return min(1.0, s / tot)


# ---------------------------------------------------------------- 격자 값 (그림 자료)
def cell_mean(fr: dict, x, values, nx: int, ny: int) -> np.ndarray:
    """노드 값 (N,) → 정규화 격자 셀 평균 (nx, ny) (빈 셀 0)."""
    i, j, _ = nz.cell_index(fr, x, nx, ny)
    cid = i * ny + j
    v = np.asarray(values, dtype=np.float64).reshape(-1)
    s = np.bincount(cid, weights=v, minlength=nx * ny)
    n = np.bincount(cid, minlength=nx * ny)
    return np.where(n > 0, s / np.maximum(n, 1), 0.0).reshape(nx, ny)


# ---------------------------------------------------------------- 위치 낱말 (§6.2)
def zone(xi, eta) -> str:
    """정규화 좌표 → 3 × 3 구역 키(ξ L·C·R + η B·M·T). 경계 1/3·2/3 는 위 구역 쪽."""
    def k(v):
        v = float(v)
        return 0 if v < ZONE_EDGES[0] else (1 if v < ZONE_EDGES[1] else 2)
    return ZONE_COLS[k(xi)] + ZONE_ROWS[k(eta)]


def direction(dxi, deta) -> str:
    """이동 벡터 → 8방위 키(R·RT·T·LT·L·LB·B·RB, 각 45° 부채꼴 — 축 방향 ±22.5°)."""
    ang = math.degrees(math.atan2(float(deta), float(dxi))) % 360.0
    return ("R", "RT", "T", "LT", "L", "LB", "B", "RB")[int(((ang + 22.5) % 360.0) // 45.0)]
