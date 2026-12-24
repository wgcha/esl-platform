"""강성 스터디 단계 — 하중 출처 표와 켜짐 판정: 이 스터디에 어떤 지그 방식·격자 지그·노드 힘 출처가 켜져 있고 준비됐는지, 순위에 쓸 출처.
출처를 더하거나 뺄 때는 RANK_SOURCES·NODAL_SOURCES 의 행만 고친다(호출부는 열만 읽음).
층: 아래(쓰는 것) = stage_common·stage_stiffness·stage_jig.
위(쓰는 곳) = stage_jig_methods·stage_jig_grid·stage_nodal·stage_rank·stage_design·stage_scene·stage_jig_view 등 13개.
계약: esl_jig_view.md §2.1, esl_jig_case.md §7, esl_viewer_hv.md §8.1, esl_bforce.md §5, esl_fint.md §5, esl_jig_grid_map.md.
"""
from __future__ import annotations

import os

from esl.doe import rank as rk
from esl.doe import stiffness_metric as smm
from esl.doe import transfer_plan as tp
from esl.doe.stage_common import BASELINE, Ctx, _lt, _lt_plan, design_dir
from esl.doe.stage_jig import JIG_NPZ, _jig, _jig_doc, _jig_legacy
from esl.doe.stage_stiffness import _sm
from esl.errors import EslError
from esl.library import _util as U


# ---------------------------------------------------------------- v0.24.4 P2c 지그 3방식(esl_jig_case.md §7 — 새 스냅샷만)
def _jig_plan(c: Ctx) -> tuple[str, tuple]:
    """스냅샷 rank.jig **원본**(설정 기본 병합 전)의 tie_dofs·methods — 키 없음 = jig_bc.LEGACY_ABSENT(옛 = translation·fixed,
    바이트 동일). 스냅샷 load_source 가 지그 계열(METHODS.src 열)이면 그 방식을 목록 끝에 보장(§9 — 이미 있으면 그대로)."""
    from esl.mech import jig_bc
    raw = (c.D.get("rank") or {}).get("jig")
    raw = raw if isinstance(raw, dict) else {}
    jig_bc.check_cfg(raw)
    td = jig_bc.tie_dofs_of(raw)
    ms = list(jig_bc.methods_of(raw))
    ls = c.D.get("load_source")
    for m, row in jig_bc.METHODS.items():
        if ls is not None and row["src"] == ls and m not in ms:
            ms.append(m)
    return td, tuple(ms)


def _jig_rank_src(c: Ctx) -> str:
    """rank.metric = jig 의 순위 출처(v0.24.5 esl_validate_tiers.md §12): 스냅샷 방식 목록(_jig_plan — 설정 순서)의 **첫 방식**의
    출처 키(METHODS.src 열). 옛 스냅샷(키 없음 = fixed)·v0.24.4 스냅샷(fixed 가 첫째) = jig(C_jig — 바이트 동일), v0.24.5 기본
    ([prescribed, spring] — 지그 고정 계산 제외) = jig_disp(C_jd). 이름 분기 없음."""
    from esl.mech import jig_bc
    ms = _jig_plan(c)[1]
    return str(jig_bc.METHODS[ms[0]]["src"]) if ms else jig_bc.METHODS[jig_bc.basis_method()]["src"]


def _jig_single_legacy(td: str, ms: tuple) -> bool:
    """방식 1개 ∧ 옛 산술 경로 = v0.23.0 흐름 그대로(_jig_baseline·_jig_design — 옛 스냅샷·translation+fixed 새 스냅샷 바이트 동일)."""
    return len(ms) == 1 and _jig_legacy(td, ms[0])


def _jig_src_row(src: str) -> dict:
    return next(s_ for s_ in RANK_SOURCES if s_["key"] == src)


def _jig_files(src: str) -> tuple[str, str]:
    return f"{src}.json", f"{src}.npz"


def _jig_src_doc(c: Ctx, src: str) -> dict | None:
    p = c.p("prep", _jig_files(src)[0])
    return U.read_json(p) if os.path.isfile(p) else None


def _jig_src_ready(c: Ctx, src: str) -> tuple[dict, dict] | None:
    """방식 산출물 준비됨(prep/<src>.json ok ∧ npz) → (json, npz)."""
    jd = _jig_src_doc(c, src)
    pz = c.p("prep", _jig_files(src)[1])
    if _jig(c) is None or jd is None or jd.get("status") != "ok" or not os.path.isfile(pz):
        return None
    return jd, U.load_npz(pz)


def _jig_fallback_src(c: Ctx, src: str, m: str, td: str, code: str, detail: str | None, warns: list) -> None:
    """새 경로 방식 실패 = prep/<src>.json status fallback + code(그 방식만 — 다른 방식·출처 무영향). 낡은 npz 는 지우지 않음(status 우선)."""
    from esl.doe import jig as jg
    c.writer.makedirs(c.p("prep"))
    c.write_json(os.path.join("prep", _jig_files(src)[0]), {"schema": jg.SCHEMA, "status": "fallback", "code": code,
                                                            "detail": detail, "method": m, "tie_dofs": td,
                                                            "warnings": list(warns)})


def _jig_any_ready(c: Ctx) -> bool:
    """새 스냅샷에서 지그 사이드카 행(방식) 중 하나라도 준비됨(옛 단일 경로 = 거짓 — 옛 조건 그대로)."""
    from esl.mech import jig_bc
    try:
        td, ms = _jig_plan(c)
    except EslError:
        return False
    if _jig_single_legacy(td, ms):
        return False
    return any(_jig_src_ready(c, jig_bc.METHODS[m]["src"]) is not None for m in ms)


# ---------------------------------------------------------------- v0.23.3 지그 진단 뷰 · 하중 정의 탭 · 3D 다시 만들기 (esl_jig_view.md)
# 하중 정의 보기에서 다른 쪽 값(섞임 금지 — §2): 지그 보기에서 뺄 키 / 전 노드 보기에서 뺄 키
VIEW_DROP_JIG = ("C", "C_solve", "C_jig", "score_solve", "score_jig", "score_lin", "imbalance_max", "rho_min", "rho_max",
                 "umax_def", "basis", "sm_warn")
VIEW_DROP_FULL = ("C", "C_jig", "score_jig", "umax_jig")
VIEW_KEYS = ("metric", "C_ref", "baseline", "n_ok", "n_skipped", "n_failed", "ranking", "per_esl_inline", "sensitivity",
             "sensitivity_reason", "best_clean")
# 하중 출처 표(esl_jig_view.md §2.1 — 사용자 2026-11-18 16:26 "출처별 독립 비교, 나중에 맞는 것만 남기더라도"): 행 = 출처 1개 = rank_views
# 키 1개. 출처를 빼거나 더할 때 이 표의 행만 바꾼다(호출부는 열만 읽음 — 출처 이름 분기 없음). 열: key·metric(순위 지표 — "effective" =
# 스터디 metric_effective, 단 jig 이면 solve)·drop(행에서 뺄 다른 출처 키)·drop_pe(per_esl 에서 뺄 키)·umax_pe(umax·εmax 를 바꿀
# per_esl 키 — None = 그대로). 보기는 베이스라인 C_jig 가 모두 있을 때만 만든다(출처 공통). 화면 거울 = F/pages/doe/doeTabs.ts LOAD_SOURCES
# v0.24.0(esl_bforce.md §5.4): 열 eps_pe(εmax 를 바꿀 per_esl 키 — None = umax_pe 가 있으면 εmax 없음)·need(베이스라인 per_esl 에 모두 있어야
# 보기를 만드는 키)·sidecar(보기를 쓰는 사이드카 — jig = post/jig_view.json(_jig_extras), bforce = post/bforce_view.json(_bf_post)).
VIEW_DROP_BF = ("C", "C_solve", "C_jig", "C_bf", "score_solve", "score_jig", "score_lin", "imbalance_max", "rho_min", "rho_max",
                "umax_def", "umax_jig", "basis", "sm_warn")
# v0.24.0 보완(esl_fint.md §5.1·§6.2): 행 fint(내력 ESL — 사이드카 post/fint_view.json(_ns_post)), 열 uev_pe(umax(평가 영역)을 바꿀
# per_esl 키 — 새 스냅샷만 값이 있음, 없으면 행에서 umax_ev 를 뺌 — 다른 출처 값 섞임 금지).
VIEW_DROP_NODAL = VIEW_DROP_BF
# v0.24.4(esl_jig_case.md §6.1 — S2-min): 지그 강제 변위(jd)·스프링(js) 행. 사이드카 jig(post/jig_view.json rank_views 키), need 가
# 베이스라인 per_esl 에 없으면(옛 스냅샷·P2c 전 — 스터디가 그 방식을 계산하지 않음) 보기를 만들지 않음(화면 비활성 JIG_METHOD_NOT_RUN).
_JIG_DROP_PE = ("C_solve", "rho", "imbalance_rel", "umax_def")
VIEW_DROP_JD = tuple(dict.fromkeys(VIEW_DROP_JIG + ("C_jig", "umax_jig", "C_js", "umax_js")))
VIEW_DROP_JS = tuple(dict.fromkeys(VIEW_DROP_JIG + ("C_jig", "umax_jig", "C_jd", "umax_jd")))
# v0.24.5 #88 후속(모든 모드 감사): 열 need_rank — 참 = need 를 스터디 지그 순위 출처(_jig_rank_src — 스냅샷 첫 방식)의 need 로 읽음(전 노드
# 행: 옛 스냅샷·v0.24.4 기본 = 첫 방식 fixed → C_jig 그대로, v0.24.5 기본 [prescribed, spring] = C_jd — fixed 를 끄면 전 노드 보기가 안 생기던 것).
# v0.24.6(esl_viewer_hv.md §8.1 — D-0.24.6-VW-13): 열 v3d(지그 응답 3D 응답 키 3개 (안 폴더, 안 worst 엔트리, 기준 엔트리 폴더) | None)·
# v3d_tag(폴더 꼬리표 post/view3d/<did>_<tag>·d000_<tag>_e<kk>)·v3d_store(누가 저장 — result = result.json(_jig_view3d — v0.23.2 그대로),
# sidecar = post/jig_view.json(_jig_view3d_src — result.json 바이트 불변), None = 이 표가 만들지 않음(경계력·내력 = 노드 힘 경로 _ns_view3d
# 가 만듦 — 정보 열)). 백엔드 거울 RANK_V3D = 열 v3d.
# v0.25.2(esl_tstar_manual_jig_force.md §4.2): 열 label = 보고서 "다른 하중 출처 순위: {label}" 표시 이름(화면 거울 view3d/sources.ts label).
RANK_SOURCES = (
    {"key": "jig", "metric": "jig", "label": "지그 고정", "drop": VIEW_DROP_JIG, "drop_pe": _JIG_DROP_PE,
     "umax_pe": "umax_jig", "eps_pe": None, "need": "C_jig", "need_rank": False, "sidecar": "jig", "uev_pe": "umax_jig_ev",
     "v3d": ("view3d_jig", "view3d_jig_esl", "view3d_jig_ref"), "v3d_tag": "jig", "v3d_store": "result"},
    {"key": "jig_disp", "metric": "jd", "label": "지그 변위", "drop": VIEW_DROP_JD, "drop_pe": _JIG_DROP_PE,
     "umax_pe": "umax_jd", "eps_pe": None, "need": "C_jd", "need_rank": False, "sidecar": "jig", "uev_pe": "umax_jd_ev",
     "v3d": ("view3d_jd", "view3d_jd_esl", "view3d_jd_ref"), "v3d_tag": "jd", "v3d_store": "sidecar"},
    {"key": "jig_spring", "metric": "js", "label": "지그 스프링", "drop": VIEW_DROP_JS, "drop_pe": _JIG_DROP_PE,
     "umax_pe": "umax_js", "eps_pe": None, "need": "C_js", "need_rank": False, "sidecar": "jig", "uev_pe": "umax_js_ev",
     "v3d": ("view3d_js", "view3d_js_esl", "view3d_js_ref"), "v3d_tag": "js", "v3d_store": "sidecar"},
    {"key": "full", "metric": "effective", "label": "전 노드", "drop": VIEW_DROP_FULL, "drop_pe": (), "umax_pe": None, "eps_pe": None,
     "need": "C_jig", "need_rank": True, "sidecar": "jig", "uev_pe": "umax_ev", "v3d": None, "v3d_tag": None, "v3d_store": None},
    {"key": "bforce", "metric": "bf", "label": "경계력", "drop": VIEW_DROP_NODAL,
     "drop_pe": ("C_solve", "rho", "imbalance_rel", "umax_def", "C_jig", "umax_jig"), "umax_pe": "umax_bf",
     "eps_pe": "epsmax_bf", "need": "C_bf", "need_rank": False, "sidecar": "bforce", "uev_pe": "umax_bf_ev",
     "v3d": ("view3d_bf", "view3d_bf_esl", "view3d_bf_ref"), "v3d_tag": "bf", "v3d_store": None},
    {"key": "fint", "metric": "fi", "label": "내력", "drop": VIEW_DROP_NODAL,
     "drop_pe": ("C_solve", "rho", "imbalance_rel", "umax_def", "C_jig", "umax_jig"), "umax_pe": "umax_fi",
     "eps_pe": "epsmax_fi", "need": "C_fi", "need_rank": False, "sidecar": "fint", "uev_pe": "umax_fi_ev",
     "v3d": ("view3d_fi", "view3d_fi_esl", "view3d_fi_ref"), "v3d_tag": "fi", "v3d_store": None},
)


def _jig_ready(c: Ctx) -> tuple[dict, dict] | None:
    """지그 계산됨(_jig ∧ jig.json ok ∧ jig.npz) → (jig.json, jig.npz), 아니면 None."""
    jd = _jig_doc(c)
    pz = c.p("prep", JIG_NPZ)
    if _jig(c) is None or jd is None or jd.get("status") != "ok" or not os.path.isfile(pz):
        return None
    return jd, U.load_npz(pz)


def _src_need(c: Ctx, src: dict) -> str:
    """출처 행 need 열 — need_rank 열이 참이면 스터디 지그 순위 출처(_jig_rank_src)의 need(옛 스냅샷·v0.24.4 기본 = fixed 첫째 → C_jig,
    v0.24.5 기본 = C_jd). 스냅샷 지그 설정 오류 = need 열 그대로(옛 조건)."""
    if not src["need_rank"]:
        return str(src["need"])
    try:
        if _jg_kind(c) == "grid":                # v0.24.8 JG §3: 격자 = ok 인 첫 방식(없으면 스냅샷 첫 방식 — 보기 없음)
            js_ = _jg_rank_src(c)
            if js_ is not None:
                return str(_jig_src_row(js_)["need"])
        return str(_jig_src_row(_jig_rank_src(c))["need"])
    except EslError:
        return str(src["need"])


def _src_ready(b: dict | None, src: dict) -> bool:
    """출처 행 열 need: 베이스라인 OK 이고 per_esl 의 need 값이 모두 있고 최대 > 0."""
    if b is None or b.get("status") != "OK":
        return False
    per = b.get("per_esl") or []
    return bool(per) and all(p.get(src["need"]) is not None for p in per) and max(float(p[src["need"]]) for p in per) > 0


# ---------------------------------------------------------------- v0.24.0 노드 힘 출처 — 경계력·내력 ESL (esl_bforce.md §5·§6, esl_fint.md §5)
# 노드 힘 출처 표(esl_fint.md §5.1 — D-0.24.0-BF-15): 행 = 출처 1개. 호출부(_ns_*)는 열만 읽고 출처 이름으로 분기하지 않는다.
# file = Case 04_esl/<file>.{json,npz}·prep/<file>.json·prep/<file>_loads.npz·run/designs/<did>/<file>.json·post/<file>_view.json,
# pe = per_esl 키 C_<pe>·umax_<pe>·epsmax_<pe>·umax_<pe>_ev·rank metric·3D <did>_<pe>·응답 view3d_<pe>*, cfg = bead_doe.<cfg>·작업
# doe.<cfg>_cfg, code = 코드 접두, kind = 추가 계산 작업 params.kind, plan = 계획 표 열(base = 같은 메시 비교만), name = 문구.
NODAL_SOURCES = (
    {"key": "bforce", "file": "bforce", "pe": "bf", "cfg": "bforce", "code": "BF", "kind": "BFORCE", "plan": "bf",
     "name": "경계력 ESL"},
    {"key": "fint", "file": "fint", "pe": "fi", "cfg": "fint", "code": "FINT", "kind": "FINT", "plan": "bf",
     "name": "내력 ESL"},
)
NODAL_BY_KEY = {ns["key"]: ns for ns in NODAL_SOURCES}


def _nf(ns: dict, what: str) -> str:
    """출처 행의 파일 이름: prep·design·case_json = <file>.json, loads = <file>_loads.npz, view = <file>_view.json, case_npz = <file>.npz."""
    f = ns["file"]
    return {"prep": f"{f}.json", "design": f"{f}.json", "case_json": f"{f}.json", "case_npz": f"{f}.npz",
            "loads": f"{f}_loads.npz", "view": f"{f}_view.json"}[what]


def _pk(ns: dict, k: str) -> str:
    """per_esl 키: C → C_<pe>, umax → umax_<pe>, epsmax → epsmax_<pe>, umax_ev → umax_<pe>_ev."""
    return f"umax_{ns['pe']}_ev" if k == "umax_ev" else f"{k}_{ns['pe']}"


def _ns_cfg(c: Ctx, ns: dict) -> dict:
    """bead_doe.<cfg>(스펙 cfg 기본값 위) + 추가 계산 작업의 지금 설정 doe.<cfg>_cfg."""
    from esl.doe import DEFAULTS
    return {**(c.cfg.get(ns["cfg"]) or DEFAULTS[ns["cfg"]]), **(c.D.get(f"{ns['cfg']}_cfg") or {})}


def _ns_on(c: Ctx, ns: dict) -> bool:
    """노드 힘 출처 계산 여부: 설정 enabled ∧ 계획 열(plan) = base(같은 메시 비교 — 시나리오 이름 분기 없음)."""
    return bool(_ns_cfg(c, ns).get("enabled")) and _lt_plan(c)[ns["plan"]] == "base"


# ---------------------------------------------------------------- v0.24.8 격자 지그(esl_jig_grid_map.md — 순수 모듈 esl.mech.grid_map,
# 계획 열 jig_fix grid·jig_ctx shape). 다른 메시 계획(④·옛 ③)에서 Case 지그(04_esl 맞춤 하중·tie·g·스프링 k)를 cell_mm 공통 격자로 형상마다
# 사상해 지그 변위·스프링 방식으로 푼다. 호출부는 지그 종류 값(_jg_kind = tp.jig_kind)만 읽는다 — 시나리오 이름 분기 없음.
JG_JSON = "jig_grid.json"                          # prep/·run/designs/<did>/


def _jg_raw(c: Ctx) -> dict | None:
    """스냅샷 doe.rank.jig_grid 원본(설정 병합 전) — 없으면 None(옛 스냅샷)."""
    d = getattr(c, "D", None)
    r = d.get("rank") if isinstance(d, dict) else None
    g = r.get("jig_grid") if isinstance(r, dict) else None
    return g if isinstance(g, dict) else None


def _jg_kind(c: Ctx) -> str:
    """지그 종류(tp.jig_kind 한 곳): grid_snap = 스냅샷 rank.jig enabled ∧ rank.jig_grid enabled(∧ 하중 전달 스냅샷 — 격자 지그 하중은
    공용 실행기 셀 전달)."""
    S_ = _sm(c)
    raw = _jg_raw(c)
    snap = bool(S_ is not None and S_.get("jig") is not None and S_["jig"].get("enabled") and raw is not None
                and raw.get("enabled", True) and _lt(c) is not None)
    return tp.jig_kind(_lt_plan(c), snap)


def _jg_rank_marks(c: Ctx, R: dict, metric: str, lin_form: str | None = None) -> dict:
    """v0.25.2(§4.1·§6.3 — 강제 부여 스냅샷만, 옛 결과 바이트 불변): 지그 출처 순위의 참고용 형상 행 jig_ref·n_ref(rank.mark_ref — 격자
    지그만), 결과 개수 counts(= rank.count_items). R 을 바꾸고 돌려준다."""
    if not _jg_force_on(c) or _jg_kind(c) != "grid":      # TM-C1-2: 새 결과 표식 = 격자 지그 ∧ tie_force 스냅샷(base 모드는 jig_grid
        return R                                            # 블록을 무시 — v0.24.8 불변), 그 밖은 화면이 n_failed 로 같은 표시를 계산
    refs = {did for did, rd in _jg_runs(c).items() if ((rd.get("map") or {}).get("tie") or {}).get("ref")}
    rk.mark_ref(R, smm.metric_key(metric, lin_form or smm.LIN_FORM_DEFAULT), refs)
    R["counts"] = rk.count_items(R)
    return R


def _jg_out_counts(R: dict) -> dict:
    """결과·보기 최상위 새 키(있을 때만): n_ref, counts."""
    return {k: R[k] for k in ("n_ref", "counts") if k in R}


def _jg_force_on(c: Ctx) -> bool:
    """v0.25.2 스냅샷(rank.jig_grid 원본에 tie_force 키) — 강제 부여 진단·참고용·결과 개수(counts) 키를 쓰는 새 결과 표식(§6.3·§8.2)."""
    from esl.mech import grid_map as gm
    raw = _jg_raw(c) or {}
    return all(k in raw for k in gm.LEGACY_ABSENT)


def _jg_methods(c: Ctx) -> list:
    return list(_jig_plan(c)[1])


def _jg_doc(c: Ctx) -> dict | None:
    p = c.p("prep", JG_JSON)
    return U.read_json(p) if os.path.isfile(p) else None


def _jg_run_doc(c: Ctx, did: str) -> dict | None:
    p = os.path.join(design_dir(c, did), JG_JSON)
    return U.read_json(p) if os.path.isfile(p) else None


def _jg_runs(c: Ctx) -> dict:
    """run/designs/<did>/jig_grid.json 모두(안 id 순)."""
    runs = {}
    dd = c.p("run", "designs")
    for did in sorted(os.listdir(dd)) if os.path.isdir(dd) else []:
        rd = _jg_run_doc(c, did)
        if rd is not None:
            runs[did] = rd
    return runs


def _jg_ready(c: Ctx, src: str) -> bool:
    """준비 판정: prep 방식 ok ∧ d000 jig_grid.json 그 방식 ok ∧ prep 의 모든 엔트리 행이 d000 에 있음."""
    if _jg_kind(c) != "grid":
        return False
    doc = _jg_doc(c)
    pm = ((doc or {}).get("methods") or {}).get(src) or {}
    if (doc or {}).get("status") != "ok" or pm.get("status") != "ok":
        return False
    d0 = ((_jg_run_doc(c, BASELINE) or {}).get("methods") or {}).get(src) or {}
    if d0.get("status") != "ok":
        return False
    have = {e["entry_id"] for e in d0.get("entries") or []}
    need = {str(e["id"]) for e in c.D["entries"]}
    return need <= have


def _jg_rank_src(c: Ctx) -> str | None:
    """격자 순위 출처 = 스냅샷 방식 순서에서 _jg_ready 가 참인 첫 방식(D-0.24.8-JG-15), 없으면 None(solve)."""
    from esl.mech import jig_bc
    for m in _jg_methods(c):
        src = str(jig_bc.METHODS[m]["src"])
        if _jg_ready(c, src):
            return src
    return None


def _jg_any_ready(c: Ctx) -> bool:
    try:
        return _jg_rank_src(c) is not None
    except EslError:
        return False
