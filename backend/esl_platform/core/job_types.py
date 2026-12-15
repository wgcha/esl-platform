"""작업 유형(계약 esl_platform_p1b.md §2 + esl_p2_library.md §11). 전부 INTERNAL: 코어 단계 step(자식 프로세스) +
등록 step(DB).

- CASE_REPORT(LIGHT): 코어 ``report`` 단계 → ``<case>/07_report/report.html``. VALIDATE 성공 시 자동 큐(``report.auto``).
- LIB_ANALYZE(SLOT): 라이브러리 종합분석 → 덱(대상 있을 때) → 보고서 → DB 요약. Case 가 없다(case_id NULL,
  analysis_id 필수). 산출물 ``<esl_root>/_analysis/<analysis_id>/``.
- LIB_COMPARE(LIGHT, §12.2): 설계 버전 비교 → DB 요약. Case·분석이 없다(comparison_id 필수).
  산출물 ``<esl_root>/_compare/<comparison_id>/``(compare.json, report.html).
- OPT_RUN(SLOT, stage 10, 계약 esl_opt_run.md §6.1): 비드 최적화 서버 실행. 대상 = jobs.opt_run_id(case·분석·비교 NULL).
  산출물 ``<esl_root>/_opt/<opt_run_id>/``. OS_SOLVE(LOCAL, OptiStruct)·OPT_POST(LOCAL+코어, hw TCL 후처리) 는 워커가 실행.
- DOE_PREP·DOE_PREVIEW·DOE_RUN(SLOT, stage 11, 계약 esl_bead_doe.md §9.1): 비드 형상 DOE 준비·미리보기·실행.
  대상 = jobs.bead_doe_id(case·분석·비교·최적화 NULL). 산출물 ``<esl_root>/_doe/<bead_doe_id>/``. BD_GEOM·BD_GRID·
  BD_DESIGNS(LOCAL — paicad 외부 명령) 는 워커가 실행, 나머지 코어 단계는 ``esl.doe.stages.run_stage``.
- SCX_FETCH(XFER, stage 12, 계약 esl_scx_relay.md §8): SCX 드라이브에서 rad(+include·엔진 rad)·h3d 를 기존 업로드 세션
  폴더로 내려받기. 대상 = jobs.upload_id. step 은 전부 워커 프로세스 안(INTERNAL, 코어·외부 명령 없음, HTTP 만).
- v0.12.0 VERIFY_DROP(XFER, stage 13, 계약 esl_scx_relay.md §8·§9.2): 검증 낙하 — 원 Case 입력 사본 패치·SCX 올리기·Radioss
  제출·대기·결과 회수. 대상 = jobs.verify_drop_id. step 은 워커 프로세스 안(VD_PREP 의 노드 패치만 코어 자식 vd_patch).
  VERIFY_POST(SLOT, stage 13): H3D_EXTRACT(LOCAL, 기존 hw) → VD_EXTRACT(코어 extract) → VD_COMPARE(코어 vd_compare) → VD_REGISTER.
- P3-UX §6: CASE_EXTRACT 첫 step ``H3D_EXTRACT``(LOCAL — 워커가 hw 실행)는 Case 입력이 h3d(input_kind H3D)일 때만 만든다
  (결과 폴더 입력이면 생략 → 기존 step 번호 그대로).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StepDef:
    key: str
    core_stage: str | None  # None = 플랫폼 등록 step(워커 프로세스 안)
    kind: str = "INTERNAL"  # INTERNAL | LOCAL(외부 프로그램)
    h3d_only: bool = False  # Case 입력이 h3d 일 때만


@dataclass(frozen=True)
class JobTypeDef:
    job_type: str
    stage: int  # UI 단계 1~6, 7 = Case 보고서, 8 = 라이브러리 분석, 9 = 설계 버전 비교, 10 = 비드 최적화, 11 = 비드 DOE,
    #            12 = SCX 내려받기, 13 = 검증 낙하
    lane: str  # SLOT | LIGHT | XFER(v0.11.0 — HTTP 전송·원격 대기, 슬롯 없음)
    steps: tuple[StepDef, ...]


JOB_TYPES: dict[str, JobTypeDef] = {
    "CASE_EXTRACT": JobTypeDef("CASE_EXTRACT", 1, "SLOT", (
        StepDef("H3D_EXTRACT", None, kind="LOCAL", h3d_only=True), StepDef("EXTRACT", "extract"), StepDef("TSTAR_SCAN", "tstar"), StepDef("EXTRACT_REGISTER", None))),
    "ESL_SOLVE": JobTypeDef("ESL_SOLVE", 4, "SLOT", (StepDef("ESL", "esl"), StepDef("ESL_REGISTER", None))),
    "VALIDATE": JobTypeDef("VALIDATE", 5, "SLOT", (StepDef("VALIDATE", "validate"), StepDef("VAL_REGISTER", None))),
    "EXPORT": JobTypeDef("EXPORT", 6, "LIGHT", (StepDef("EXPORT", "export"), StepDef("EXP_REGISTER", None))),
    "CASE_REPORT": JobTypeDef("CASE_REPORT", 7, "LIGHT", (StepDef("REPORT", "report"),
                                                          StepDef("REPORT_REGISTER", None))),
    "LIB_ANALYZE": JobTypeDef("LIB_ANALYZE", 8, "SLOT", (
        StepDef("ANALYZE", "lib_analyze"), StepDef("OPTDECK", "lib_optdeck"),
        StepDef("XCOMPARE", "lib_xcompare"),     # v0.25.3 하중 × 설계안 비교(분석 → 덱 → 비교 → 보고서). 실패·건너뜀 = 경고(분석은 성공)
        StepDef("REPORT", "lib_report"), StepDef("LIB_REGISTER", None))),
    "LIB_COMPARE": JobTypeDef("LIB_COMPARE", 9, "LIGHT", (
        StepDef("COMPARE", "lib_compare"), StepDef("COMPARE_REGISTER", None))),
    "OPT_RUN": JobTypeDef("OPT_RUN", 10, "SLOT", (
        StepDef("OPT_PREP", "opt_prep"), StepDef("OPT_LOAD", "opt_load"), StepDef("OPT_DECK", "opt_deck"),
        StepDef("OS_SOLVE", None, kind="LOCAL"), StepDef("OPT_POST", "opt_post", kind="LOCAL"),
        StepDef("OPT_REGISTER", None))),
    "DOE_PREP": JobTypeDef("DOE_PREP", 11, "SLOT", (
        StepDef("BD_INPUT", "bd_input"), StepDef("BD_MESH0", "bd_mesh0"), StepDef("BD_GEOM", None, kind="LOCAL"),
        StepDef("BD_LOADS", "bd_loads"), StepDef("BD_PREP_REGISTER", None))),
    "DOE_PREVIEW": JobTypeDef("DOE_PREVIEW", 11, "SLOT", (
        StepDef("BD_MATRIX", "bd_matrix"), StepDef("BD_GRID", None, kind="LOCAL"), StepDef("BD_PREVIEW_REGISTER", None))),
    "DOE_RUN": JobTypeDef("DOE_RUN", 11, "SLOT", (
        StepDef("BD_BASELINE", "bd_eval"), StepDef("BD_DESIGNS", None, kind="LOCAL"),
        StepDef("BD_POST", "bd_post"), StepDef("BD_REGISTER", None))),
    # v0.11.0 SCX 드라이브에서 고르기(esl_scx_relay.md §8·§9.1)
    "SCX_FETCH": JobTypeDef("SCX_FETCH", 12, "XFER", (
        StepDef("SF_RAD", None), StepDef("SF_H3D", None), StepDef("SF_REGISTER", None))),
    # v0.12.0 Radioss 검증 낙하(esl_scx_relay.md §8·§9.2·§9.3)
    "VERIFY_DROP": JobTypeDef("VERIFY_DROP", 13, "XFER", (
        StepDef("VD_PREP", None), StepDef("VD_STAGE", None), StepDef("VD_SUBMIT", None), StepDef("VD_WAIT", None),
        StepDef("VD_FETCH", None))),
    "VERIFY_POST": JobTypeDef("VERIFY_POST", 13, "SLOT", (
        StepDef("H3D_EXTRACT", None, kind="LOCAL"), StepDef("VD_EXTRACT", "extract"), StepDef("VD_COMPARE", "vd_compare"),
        StepDef("VD_REGISTER", None))),
}
CASE_JOB_TYPES = ("CASE_EXTRACT", "ESL_SOLVE", "VALIDATE", "EXPORT", "CASE_REPORT")
LIB_STAGES = ("lib_analyze", "lib_optdeck", "lib_xcompare", "lib_report", "lib_compare")
LIB_JOB_TYPES = ("LIB_ANALYZE", "LIB_COMPARE")
OPT_JOB_TYPES = ("OPT_RUN",)
OPT_STAGES = ("opt_prep", "opt_load", "opt_deck", "opt_post")
# 계약 §6.3: 작업 progress 가중(step 순서 OPT_PREP·OPT_LOAD·OPT_DECK·OS_SOLVE·OPT_POST·OPT_REGISTER, 합 100)
OPT_STEP_WEIGHTS = {"OPT_PREP": 1, "OPT_LOAD": 4, "OPT_DECK": 1, "OS_SOLVE": 82, "OPT_POST": 10, "OPT_REGISTER": 2}

DOE_JOB_TYPES = ("DOE_PREP", "DOE_PREVIEW", "DOE_RUN")
DOE_STAGES = ("bd_input", "bd_mesh0", "bd_loads", "bd_matrix", "bd_eval", "bd_post",
              "bd_select_grid")   # = esl.doe.stages.STAGES(v0.15.0 select 미리보기 = BD_GRID 안 코어 자식)
# 계약 §9.3: 작업 progress 가중(step 순서, 합 100)
DOE_STEP_WEIGHTS = {
    "DOE_PREP": {"BD_INPUT": 10, "BD_MESH0": 5, "BD_GEOM": 60, "BD_LOADS": 20, "BD_PREP_REGISTER": 5},
    "DOE_PREVIEW": {"BD_MATRIX": 5, "BD_GRID": 90, "BD_PREVIEW_REGISTER": 5},
    "DOE_RUN": {"BD_BASELINE": 5, "BD_DESIGNS": 85, "BD_POST": 9, "BD_REGISTER": 1},
}

# v0.11.0(esl_scx_relay.md §8): SCX_FETCH 진행 가중(바이트 기준, 합 100)
SCX_JOB_TYPES = ("SCX_FETCH",)
SCX_STEP_WEIGHTS = {"SF_RAD": 10, "SF_H3D": 85, "SF_REGISTER": 5}
# v0.12.0(esl_scx_relay.md §8): 검증 낙하 진행 가중(합 100)
VERIFY_JOB_TYPES = ("VERIFY_DROP", "VERIFY_POST")
VERIFY_STEP_WEIGHTS = {
    "VERIFY_DROP": {"VD_PREP": 2, "VD_STAGE": 18, "VD_SUBMIT": 1, "VD_WAIT": 59, "VD_FETCH": 20},
    "VERIFY_POST": {"H3D_EXTRACT": 40, "VD_EXTRACT": 40, "VD_COMPARE": 15, "VD_REGISTER": 5},
}
RESERVED_JOB_TYPES: dict[str, tuple] = {}      # v0.11.0 예약분(VERIFY_*)은 v0.12.0 에서 JOB_TYPES 로 옮김
XFER_LANE = "XFER"

EXPORT_TARGETS = ("radioss_inc", "fem", "csv")


def steps_for(job_type: str, *, h3d: bool = False) -> tuple[StepDef, ...]:
    """작업에 만들 step 목록(h3d_only step 은 h3d 입력일 때만)."""
    return tuple(sd for sd in JOB_TYPES[job_type].steps if h3d or not sd.h3d_only)
