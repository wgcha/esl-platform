"""요청·응답 스키마(Pydantic v2). 응답에 lease_*·세션 토큰 없음."""

from __future__ import annotations

from enum import Enum

import re
from datetime import datetime
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Discriminator, Field, StrictBool, Tag, field_validator, model_serializer, model_validator

FOLDER_RE = r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$"
WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])$", re.IGNORECASE)


def check_folder_name(v: str) -> str:
    """Case 폴더명: FOLDER_RE + Windows 예약 장치명(확장자 붙어도)·끝 점/공백 금지."""
    if v != v.rstrip(" .") or v.endswith((" ", ".")):
        raise ValueError("폴더 이름은 점이나 공백으로 끝날 수 없습니다")
    if WIN_RESERVED.match(v.split(".", 1)[0].strip()):
        raise ValueError(f"Windows 예약 이름은 폴더 이름으로 쓸 수 없습니다: {v}")
    return v


class _Req(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Out(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------------------------------------------------------------- 요청
class InspectReq(_Req):
    purpose: Literal["RAD", "RESULTS", "H3D"]
    path: str = Field(min_length=1, max_length=1024)
    part_title: str | None = Field(default=None, max_length=200)  # RAD 전용. 없으면 설정 case.part_title


class CaseCreate(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    folder_name: str = Field(pattern=FOLDER_RE)
    title: str = Field(min_length=1, max_length=200)
    rad_path: str = Field(min_length=1, max_length=1024)
    # P3-UX §6: 결과 폴더(PC 추출) 또는 h3d(서버 추출) 중 정확히 하나
    results_dir: str | None = Field(default=None, min_length=1, max_length=1024)
    h3d_path: str | None = Field(default=None, min_length=1, max_length=1024)
    part_title: str | None = Field(default=None, min_length=1, max_length=200)
    run_all: bool = Field(default=False, description="v0.13.0 생성 후 일괄 실행(①→④, 같은 요청에서 시작)")

    @model_validator(mode="after")
    def _one_input(self) -> "CaseCreate":
        if (self.results_dir is None) == (self.h3d_path is None):
            raise ValueError("results_dir 와 h3d_path 중 정확히 하나가 필요합니다")
        return self

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("빈 제목")
        return v.strip()

    @field_validator("folder_name")
    @classmethod
    def _folder(cls, v: str) -> str:
        return check_folder_name(v)


class CasePatch(_Req):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    part_title: str | None = Field(default=None, min_length=1, max_length=200)


class JobCreate(_Req):
    job_type: Literal["CASE_EXTRACT", "ESL_SOLVE", "VALIDATE", "EXPORT", "CASE_REPORT"]
    params: dict[str, Any] = Field(default_factory=dict)


class CaseExtractParams(_Req):
    """CASE_EXTRACT(P3-UX §6): h3d 입력일 때 추출 옵션(없으면 코어 설정 extract.hot_k·tstar.top_n_times)."""

    hot_k: int | None = Field(default=None, ge=1, le=100000)
    top_n: int | None = Field(default=None, ge=1, le=100)


class CaseReportParams(_Req):
    validation_id: str | None = None


class EslSolveParams(_Req):
    frame_index: int | None = Field(default=None, ge=0)
    support_set_id: str | None = None
    material_override: dict[str, dict[str, float]] | None = None


class RunRefParams(_Req):
    esl_run_id: str


class ExportParams(_Req):
    esl_run_id: str
    targets: list[Literal["radioss_inc", "fem", "csv"]] = Field(default_factory=lambda: ["radioss_inc", "fem", "csv"],
                                                                min_length=1)


RunAllStep = Literal["input", "tstar", "esl", "validate"]


class RunAllStart(_Req):
    """v0.13.0 POST /cases/{id}/run-all — from 생략 = input(done 단계는 건너뜀). [이어서 실행] = 이전 행 stop_step."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    from_: RunAllStep | None = Field(default=None, alias="from")


class TstarPut(_Req):
    version: int = Field(ge=1)
    metric: str = Field(min_length=1, max_length=40)
    frame_index: int = Field(ge=0)


class SupportSuggestReq(_Req):
    pass


class SupportCreate(_Req):
    node_ids: list[int] = Field(min_length=3, max_length=3)

    @field_validator("node_ids")
    @classmethod
    def _distinct(cls, v: list[int]) -> list[int]:
        if len(set(v)) != 3:
            raise ValueError("서로 다른 노드 ID 3개")
        return v


# ---------------------------------------------------------------- 응답
class Health(_Out):
    status: str
    version: str


class Me(_Out):
    user_id: str
    username: str
    display_name: str
    is_global_admin: bool
    roles: dict[str, str]


class Project(_Out):
    id: str
    name: str
    product_name: str | None = None


class StageState(_Out):
    state: Literal["none", "running", "done", "stale", "failed"]
    job_id: str | None = None
    reason: dict[str, Any] | None = None     # v0.10.0 step_status: {code, message} (예 SUPPORT_AUTO_BLOCKED)


class CaseLibraryOut(_Out):
    """#49 Case 목록: 이 Case 에서 등록된 라이브러리 현황(ACTIVE 항목 수·최신 항목 판정)."""
    count: int = 0
    latest_entry_id: str | None = None
    latest_status: Literal["PASS", "CONDITIONAL", "FAIL", "UNDETERMINED", "LEGACY"] | None = None
    latest_registered_at: datetime | None = None


class RunAllStopReason(_Out):
    message: str
    detail: dict[str, Any] = Field(default_factory=dict)


class RunAllJobRef(_Out):
    step: RunAllStep
    job_id: str
    adopted: bool = False


class RunAllSkip(_Out):
    step: RunAllStep
    state: str = Field(description="done | auto_confirmed(② 자동 확정 — metric·frame_index·support 포함)")
    metric: str | None = None
    frame_index: int | None = None
    support: str | None = None


class RunAllOut(_Out):
    """v0.13.0 일괄 실행 체인 1행(계약 esl_run_all.md §8)."""

    id: str
    case_id: str
    from_step: RunAllStep
    status: Literal["RUNNING", "STOPPED", "DONE", "CANCELED"]
    cur_step: RunAllStep | None = None
    cur_job_id: str | None = None
    cur_job_state: str | None = None
    stop_step: RunAllStep | None = None
    stop_code: str | None = Field(default=None, description="§7 멈춤 코드(STOPPED·CANCELED, DONE 은 null)")
    stop_reason: RunAllStopReason | None = None
    verdict: Literal["PASS", "CONDITIONAL", "FAIL", "UNDETERMINED"] | None = None
    job_ids: list[RunAllJobRef] = Field(default_factory=list)
    skipped: list[RunAllSkip] = Field(default_factory=list)
    resumed_from_id: str | None = None
    created_by: str
    created_by_name: str
    canceled_by: str | None = None
    created_at: datetime
    finished_at: datetime | None = None
    can_resume: bool = False
    superseded: bool = False


class CaseOut(_Out):
    id: str
    project_id: str
    folder_name: str
    title: str
    status: str
    rad_path: str
    results_dir: str
    h3d_path: str | None = None
    input_kind: Literal["RESULTS", "H3D"] = "RESULTS"
    input_h3d_meta: dict[str, Any] | None = None
    input_fingerprint: dict[str, Any]
    part_title: str
    part_id: int | None = None
    extract_summary: dict[str, Any] | None = None
    tstar: dict[str, Any] | None = None
    current_support_set_id: str | None = None
    current_esl_run_id: str | None = None
    case_dir: str
    folder_path: str
    created_by: str
    created_by_name: str
    created_at: datetime
    updated_at: datetime
    version: int
    stage_status: dict[str, StageState] | None = None   # deprecated(v0.10.0): 옛 1..6 단계 — 화면은 step_status
    # v0.10.0(esl_menu_restructure.md §5.4): 화면 4단계 {input, tstar, esl, validate}
    step_status: dict[str, StageState] | None = None
    # #49: GET /cases(목록)에만 — 라이브러리 등록 현황
    library: CaseLibraryOut | None = None
    run_all: RunAllOut | None = Field(default=None, description="v0.13.0 최신 일괄 실행 1행(없으면 null)")
    run_all_error: dict[str, Any] | None = Field(default=None, description="v0.13.0 POST /cases run_all 시작 실패 {code, message}")


class StepOut(_Out):
    step_no: int
    step_key: str
    kind: str
    core_stage: str | None = None
    state: str
    progress_pct: float | None = None
    exit_code: int | None = None
    failure_code: str | None = None
    failure_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class JobOut(_Out):
    id: str
    case_id: str | None = None
    analysis_id: str | None = None
    comparison_id: str | None = None
    opt_run_id: str | None = None
    upload_id: str | None = Field(default=None, description="v0.11.0 SCX_FETCH 대상 업로드 세션")
    verify_drop_id: str | None = Field(default=None, description="v0.12.0 VERIFY_DROP·VERIFY_POST 대상 검증 낙하")
    project_id: str
    job_type: str
    stage: int
    lane: str = Field(description="SLOT | LIGHT | XFER(v0.11.0 — HTTP 전송·원격 대기)")
    state: str
    queue_position: int | None = None
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    current_step_no: int | None = None
    progress_pct: float | None = None
    progress_label: str | None = Field(default=None, description="진행 라벨(예: 'h3d 12.3 / 30.0 GB', '대시보드가 SCX에서 받는 중')")
    params: dict[str, Any]
    result: dict[str, Any] | None = None
    warnings: list[Any]
    failure_code: str | None = None
    failure_message: str | None = None
    cancel_requested: bool
    retry_of_job_id: str | None = None
    resume_from_step: int | None = None
    run_all_id: str | None = Field(default=None, description="v0.13.0 일괄 실행 체인이 만든 작업(입양 작업은 null)")
    created_by: str
    created_by_name: str
    created_at: datetime
    updated_at: datetime
    version: int
    steps: list[StepOut] | None = None


class QueueLane(_Out):
    running: JobOut | None = None
    queued: list[JobOut]


class QueueOut(_Out):
    running: JobOut | None = None
    running_all: list[JobOut] = []          # P3-UX §6: SLOT 레인 동시 실행(worker.slots) — 시작 순
    slots: int = 1
    queued: list[JobOut]
    light: QueueLane
    xfer: "QueueXfer | None" = None         # v0.11.0 XFER 레인(SCX 전송·원격 대기)


class QueueXfer(_Out):
    running_all: list[JobOut] = []
    queued: list[JobOut] = []
    lanes: int = 2


class LogOut(_Out):
    step: int
    lines: list[str]
    next_cursor: int
    eof: bool


class SupportSetOut(_Out):
    id: str
    case_id: str
    node_ids: list[int]
    dofs: list[str]
    source: str
    plane: dict[str, Any] | None = None
    created_by: str
    created_at: datetime
    is_current: bool = False


class SupportSuggestOut(_Out):
    node_ids: list[int]
    dofs: list[str]
    coords: list[list[float]]
    plane: dict[str, Any] | None = None
    corners: list[int]
    # v0.10.0(esl_menu_restructure.md §5.1·§5.2): 자동 선택 품질 검사 결과
    status: Literal["OK", "BLOCKED"] = "OK"
    mode: str | None = None
    checks: dict[str, float] | None = None
    problems: list[dict[str, Any]] = Field(default_factory=list)
    rule_version: int | None = None


class EslRunOut(_Out):
    id: str
    case_id: str
    job_id: str
    frame_index: int
    time: float | None = None
    metric: str
    support_set_id: str
    kabsch: dict[str, Any] | None = None
    forces: dict[str, Any] | None = None
    supports: list[dict[str, Any]] | None = None
    warnings: list[Any]
    dir_rel: str
    status: str
    created_at: datetime
    stale: bool
    is_current: bool
    latest_validation_id: str | None = None


class ForceRow(_Out):
    node_id: int
    x: float
    y: float
    z: float
    fx: float
    fy: float
    fz: float
    mag: float
    is_support: bool


class ForcesOut(_Out):
    esl_run_id: str
    n_nodes: int
    rows: list[ForceRow]


class View3dTopRow(_Out):
    rank: int
    node_id: int
    vertex: int
    x: float
    y: float
    z: float
    fx: float
    fy: float
    fz: float
    mag: float
    fn: float                         # 면외 하중 Fn = F·n_i (N, 부호 있음 — 툴팁·표)
    pa: float                          # 면압 |Fn|/A_i (MPa) — 표면 색 값
    is_support: bool


class View3dClusterRow(_Out):
    label: str
    n_nodes: int
    center: list[float]
    u_center: list[float]
    r: list[float]
    r_mag: float
    sum_abs: float
    cancel: float
    m: list[float]
    m_mag: float
    min_node_id: int


class View3dClusterSet(_Out):
    k_actual: int
    rows: list[View3dClusterRow]


class View3dFile(_Out):
    name: str
    bytes: int


class View3dLod(View3dFile):
    n_vertices: int


class View3dValuesArray(_Out):
    # v0.25.1 씬 값 파일(esl_view3d_scene_legend.md §2.3): c(C 기여도)·dc(차이) int16 배열이 뒤에 붙음 — 옛 view3d 파일은 pa·fn·fmag·u 만
    key: Literal["pa", "fn", "fmag", "u", "c", "dc"]
    dtype: Literal["int16", "uint16"]
    comps: int
    offset: int
    scale: float | list[float]


class View3dValues(View3dFile):
    arrays: list[View3dValuesArray]


class View3dBBox(_Out):
    min: list[float]
    max: list[float]
    diag: float


class View3dRange(_Out):
    max: float
    p99: float | None = None


class View3dRanges(_Out):
    pa: View3dRange
    fn_abs: View3dRange
    fmag_max: float
    u_max: float


class View3dSupport(_Out):
    node_id: int
    vertex: int
    dof: str
    x0: list[float]
    # v0.24.9 BM(esl_bead_pos_u.md §10.2): 지그 지지 표식의 방식별 자료 — kind(tie_fixed|tie_disp|tie_spring|aux_inplane|support321)·
    # dirs(구속 방향 단위벡터 목록)·val(tie_fixed 0 · tie_disp·aux_inplane 방향별 값 목록 · tie_spring {k[], g[]}). 옛 파일 = null(dof 로 그림)
    # 값이 없으면 키를 내지 않는다(옛 파일·옛 지지 출처 응답 바이트 불변 — v0.24.0 골든)
    kind: str | None = None
    dirs: list[list[float]] | None = None
    val: Any | None = None
    # v0.25.2 JF(esl_tstar_manual_jig_force.md §4.3·§6.3): "force" = 체결부 아닌 곳에 강제로 붙인 노드(강제 노드만 — 그 밖은 키 없음)
    via: str | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler):  # type: ignore[no-untyped-def]
        d = handler(self)
        for k in ("kind", "dirs", "val", "via"):
            if isinstance(d, dict) and d.get(k) is None:
                d.pop(k, None)
        return d


class View3dOut(_Out):
    """④ 3D 하중 보기 manifest(계약 esl_3d_load.md §3.6·§4). 파일 URL 은 API 루트 기준 경로."""

    schema_: str = Field(alias="schema")
    builder_version: int
    key: str
    esl_run_id: str
    n_nodes: int
    n_elems: int
    n_tris: int
    units: str
    force_unit: str
    pressure_unit: str
    up: str
    bbox: View3dBBox
    plate_normal: list[float]
    geometry: View3dFile
    lod: View3dLod | None = None
    values: View3dValues
    ranges: View3dRanges
    sum_f: list[float]
    sum_m: list[float]
    moment_center: list[float]
    supports: list[View3dSupport]
    top: list[View3dTopRow]
    clusters: dict[str, View3dClusterSet]
    created_at: str
    geometry_url: str
    lod_url: str | None = None
    values_url: str
    # v0.25.2 JF(§4.3·§6.3): 강제·못 붙임 체결부 표식 자료([{q, via: "force"|"miss", x[3], dist, n, far}] = jig_grid.json map.tie.marks 그대로,
    # 지그 응답 3D 만 — 없으면 키를 내지 않는다: 그 밖 manifest 응답 바이트 불변)
    tie_marks: list[dict[str, Any]] | None = None
    # 통합 INT(계약 §15): marks[].far 를 정한 먼 강제 임계 mm(= map.tie.force.far_mm — 설정 tie_force_far_warn_mm 기록 값, 범례 "{far} mm 넘음")
    tie_far_mm: float | None = None

    @model_serializer(mode="wrap")
    def _drop_tie_marks_absent(self, handler):  # type: ignore[no-untyped-def]
        d = handler(self)
        for k in ("tie_marks", "tie_far_mm"):
            if isinstance(d, dict) and d.get(k) is None:
                d.pop(k, None)
        return d


class View3dSceneRanges(View3dRanges):
    """v0.25.1 VL 씬 manifest ranges — 기존 키 + 선택 키 c·dc(옛 자료 = 키 없음 → null)."""

    c: dict[str, Any] | None = None
    dc: dict[str, Any] | None = None


class View3dSceneOut(View3dOut):
    """v0.25.1 VL(esl_view3d_scene_legend.md §2.3·§6) 씬 manifest = View3dOut + 선택 키 c·dc·pins·ranges.c·ranges.dc.
    기존 View3dOut(`/view3d/{did}/manifest.json`) 응답은 바이트 불변(새 키는 이 서브클래스에만)."""

    ranges: View3dSceneRanges
    c: dict[str, Any] | None = None
    dc: dict[str, Any] | None = None
    pins: dict[str, Any] | None = None
    # 통합 INT-12: 형상 파일(part.glb·part_lod.glb) 캐시 키 = 묶음 key(씬과 무관) — 씬을 바꿔도 형상 URL 이 같아 다시 받지 않음(§8)
    geometry_key: str | None = None


class View3dSourceRow(_Out):
    """v0.24.1 Case 3D 하중 출처 행(esl_view3d_sources.md §5.3). code·reason = 출처 불가 사유(코드·문구 — 사유 부분만),
    resp_* = 응답 변위(재현) 불가 사유, rigid = 재현 쌍 강체 제거 규칙."""

    key: str
    available: bool
    code: str | None = None
    reason: str | None = None
    resp: bool
    resp_code: str | None = None
    resp_reason: str | None = None
    rigid: Literal["kabsch", "linear"] | None = None


class View3dSourcesOut(_Out):
    """v0.24.1 `GET /esl-runs/{id}/view3d/sources` — 행 순서 = 출처 표 KEYS(jig·jig_disp·jig_spring·full·bforce·fint — v0.24.4 지그 3방식), default = 기본 탭(설정
    view3d.case_src_default)."""

    esl_run_id: str
    default: str
    rows: list[View3dSourceRow]


class View3dReconArray(_Out):
    key: Literal["tgt", "fit", "err"]
    dtype: Literal["int16"]
    comps: int
    offset: int
    scale: list[float]


class View3dReconRanges(_Out):
    tgt_max: float
    fit_max: float
    err_max: float


class View3dReconOut(_Out):
    """v0.24.1 재현(목표·응답·오차) — recon.json(스키마 esl/view3d_recon/1) + values_url(recon.bin). 정점 순서 = 하중 보기와 같음."""

    schema_: str = Field(alias="schema")
    recon_version: int
    key: str
    src: str
    esl_run_id: str
    n_nodes: int
    rigid: str
    bytes: int
    arrays: list[View3dReconArray]
    ranges: View3dReconRanges
    mac: float | None = None
    umax_tgt: float
    umax_fit: float
    umax_err: float | None = None
    values_url: str

    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class ValidationOut(_Out):
    id: str
    esl_run_id: str
    case_id: str
    job_id: str
    disp_rms_rel: float | None = None
    reaction_rel: float | None = None
    hotspots: list[dict[str, Any]]
    excluded: list[dict[str, Any]]
    verdict: Literal["PASS", "CONDITIONAL", "FAIL", "UNDETERMINED"]
    fail_reasons: list[str]
    criteria: dict[str, Any]
    field: dict[str, Any] | None = None
    dir_rel: str
    created_at: datetime
    stale: bool
    # 0.5.7(계약 esl_disp_primary.md §7): 변위 주지표 판정. scheme null = 이전 판정 체계(status LEGACY)
    scheme: str | None = None
    status: Literal["PASS", "CONDITIONAL", "FAIL", "UNDETERMINED", "LEGACY"] = "LEGACY"
    disp_max_rel: float | None = None
    disp_noise_rel: float | None = None
    undetermined_reason: str | None = None
    disp: dict[str, Any] | None = None
    strain_ref: dict[str, Any] | None = None
    # 0.24.5(계약 esl_validate_tiers.md §4.3): MAC(검증)·조건부 사유. 옛 행 mac null·cond_reasons []
    mac: float | None = None
    cond_reasons: list[str] = []


class ValidationSourceRow(_Out):
    """④ 검증 출처 1행(계약 esl_validate_sources.md §7.2)."""
    key: str
    available: bool
    code: str | None = None
    reason: str | None = None
    status: Literal["PASS", "CONDITIONAL", "FAIL", "UNDETERMINED", "LEGACY"] | None = None
    fail_reasons: list[str]
    undetermined_reason: str | None = None
    scheme: str | None = None                       # 0.24.5: 이 행의 판정 체계(disp_primary/1 = 옛 단일 기준·MAC 없음, /2 = 단계)
    cond_reasons: list[str] = []                    # 0.24.5: 조건부 PASS 사유 코드(새 체계만)
    reaction_role: Literal["judge", "info"] | None = None
    reaction_tol: float | None = None
    reaction_tol_key: str | None = None
    reaction_warn: float | None = None
    reaction_warned: bool | None = None
    cond_text: str | None = None
    note: str | None = None
    limits: list[str]
    limit_text: list[str]
    comparable: bool | None = None


class ValidationSourcesOut(_Out):
    validation_id: str
    default: str
    rows: list[ValidationSourceRow]


class ValidationSourcesHistItem(_Out):
    validation_id: str
    rows: list[ValidationSourceRow]


class ValidationSourcesHistOut(_Out):
    case_id: str
    items: list[ValidationSourcesHistItem]


LoadGradeLit = Literal["PASS", "CONDITIONAL", "caution", "not_comparable", "UNDETERMINED", "FAIL", "NO_RESULT"]   # 나쁜 쪽이 뒤(services.library.LOAD_GRADES)


class EntrySourceRow(ValidationSourceRow):
    """v0.24.4 P3 항목 출처 1행: ④ 검증 출처 행 + 출처 하중 존재·등급(esl_jig_case.md §9)."""
    load_available: bool
    load_code: str | None = None
    load_reason: str | None = None
    grade: LoadGradeLit
    flags: list[LoadGradeLit]
    # 비드 최적화로는 전달할 수 없는 하중이면 코드 LOAD_SOURCE_UNSUPPORTED + 사유(생성 때 422 와 같은 규칙 — 미리 안내, 선택 차단은 화면)
    opt_code: str | None = None
    opt_reason: str | None = None


class EntrySourcesItem(_Out):
    entry_id: str
    validation_id: str | None = None
    rows: list[EntrySourceRow]


class EntrySourceEntry(_Out):
    entry_id: str
    validation_id: str | None = None
    status: Literal["PASS", "CONDITIONAL", "FAIL", "UNDETERMINED", "LEGACY"] | None = None
    comparable: bool | None = None
    grade: LoadGradeLit
    flags: list[LoadGradeLit]
    limits: list[str]
    load_available: bool
    load_code: str | None = None
    load_reason: str | None = None


class EntrySourceSummary(_Out):
    key: str
    label: str | None = None
    worst: LoadGradeLit
    n: int
    unavailable_entry_ids: list[str]
    needs_confirm: bool
    entries: list[EntrySourceEntry]


class EntrySourcesOut(_Out):
    ids: list[str]
    items: list[EntrySourcesItem]
    sources: list[EntrySourceSummary]


class ArtifactOut(_Out):
    id: str
    case_id: str
    job_id: str | None = None
    kind: str
    rel: str
    size: int
    path: str
    downloadable: bool
    created_at: datetime


class ConfigIssue(_Out):
    key: str
    message: str


class ConfigStatus(_Out):
    ok: bool
    errors: list[ConfigIssue]


class WorkerStatus(_Out):
    online: bool
    last_seen_at: datetime | None = None
    limiter: str | None = None


class ToolsStatus(_Out):
    solver_backend: str
    solver_backends_available: list[str]


class StatusOut(_Out):
    config: ConfigStatus
    worker: WorkerStatus
    tools: ToolsStatus
    version: str
    core_version: str


# ---------------------------------------------------------------- P2: 전 요소 비교(계약 esl_p2_library.md §7.3·§11)
class FieldPlane(_Out):
    origin: list[float]
    e1: list[float]
    e2: list[float]


class ColorRange(_Out):
    min: float | None = None
    max: float | None = None


class ColorRangeRobust(_Out):
    """견고한 자동 범위(계약 esl_disp_primary.md §14.2): P99 를 유효숫자 2자리로 올림. raw = 올림 전 분위값."""

    min: float | None = None
    max: float | None = None
    basis: str = "p99"
    raw: float | None = None


class FieldOut(_Out):
    """points 행 = [elem_id, a, b, value(null = 값 없음), reason(OK|HOLD|LOW|EXCLUDED|NO_PREV), flags].
    flags = 비트(1 = 기준 초과 요소, 2 = 소성 영역 epsp>0), 예전 검증 산출물은 0."""

    validation_id: str
    layer: Literal["rad", "esl", "err"]
    n_total: int
    n_returned: int
    decimated: bool
    cell: list[float] | None = None
    plane: FieldPlane
    color_range: ColorRange
    color_range_robust: ColorRangeRobust | None = None
    points: list[list[int | float | str | None]]


class DispFieldOut(_Out):
    """변위 전 노드 분석 2D 점(계약 esl_disp_primary.md §7). points 행 = [node_id, a, b, value, is_support].
    layer: err = e/U, rel = ‖d_rel‖, val = ‖d_val‖. 다운샘플 셀 대표 = e 최대 노드."""

    validation_id: str
    layer: Literal["err", "rel", "val"]
    n_total: int
    n_returned: int
    decimated: bool
    cell: list[float] | None = None
    plane: FieldPlane
    color_range: ColorRange
    color_range_robust: ColorRangeRobust | None = None
    U: float
    points: list[list[int | float | None]]


class SectionStats(_Out):
    dw_max_abs: float | None = None
    s_at_dw_max: float | None = None
    dw_rms: float | None = None
    U: float | None = None
    dw_max_rel: float | None = None
    dw_rms_rel: float | None = None
    w_max_abs: float | None = None


class SectionLine(_Out):
    """지도에 그릴 단면 중심선(PCA 평면 실좌표, 대상 파트 범위 양 끝) + 띠 실좌표 반폭 band_abs."""

    a0: float
    b0: float
    a1: float
    b1: float
    band_abs: float
    xi_range: list[float]
    eta_range: list[float]


class SectionSuggest(_Out):
    key: Literal["max_disp_err", "hotspot1"]
    label: str
    xi: float
    eta: float
    id: int


class SectionOut(_Out):
    validation_id: str
    axis: Literal["xi", "eta"]
    at: float
    band: float
    n_elems: int
    s: list[float]
    w_rad: list[float]
    w_esl: list[float]
    w0: list[float]
    # 0.5.7(계약 §15.2)
    dw: list[float] = Field(default_factory=list)
    stats: SectionStats = Field(default_factory=SectionStats)
    has_val: bool = False
    line: SectionLine | None = None
    units: str | None = None
    suggest: list[SectionSuggest] = Field(default_factory=list)


# ---------------------------------------------------------------- P2: 라이브러리
class EntryModel(_Out):
    name: str | None = None
    inch: int | None = None
    version: str | None = None
    date: str | None = None
    project: str | None = None
    product_mass: float | None = None
    part_mass: float | None = None
    part_id: int | None = None
    part_title: str | None = None
    units_label: str | None = None
    n_nodes: int | None = None
    n_elems: int | None = None


class EntryScene(_Out):
    project: str | None = None
    scenario: str | None = None
    seq: int | None = None
    drop_type: str | None = None
    drop_class: str | None = None
    round: str | None = None
    scene_no: int | None = None
    orient: str | None = None
    suffix: str | None = None
    variant: str | None = None
    faces: list[int] | None = None
    raw: str | None = None
    warnings: list[str] = Field(default_factory=list)


class EntryQuality(_Out):
    verdict: str | None = None
    status: str | None = None          # PASS|FAIL|UNDETERMINED|LEGACY (0.5.7 이전 등록은 없음 → LEGACY 로 취급)
    scheme: str | None = None
    disp_max_rel: float | None = None
    disp_noise_rel: float | None = None
    strain_exceed_frac: float | None = None
    undetermined_reason: str | None = None
    fail_reasons: list[str] = Field(default_factory=list)
    field_max_err_pct: float | None = None
    field_p90_err_pct: float | None = None
    hotspot1_rel_err: float | None = None
    disp_rms_rel: float | None = None
    reaction_rel: float | None = None
    noise: dict[str, Any] | None = None
    confirmed_fail: dict[str, Any] | None = None
    confirmed_undetermined: dict[str, Any] | None = None
    revalidated: dict[str, Any] | None = None   # v0.10.0 재검증 전환 기록 {from_validation_id, from_status, job_id, at, by, by_name}
    strain_source: Literal["max_strain", "plastic_strain", "strain_tensor", "max_stress"] | None = Field(
        default=None, description="h3d 변형률 결과 source(v0.12.1 esl_strain_fallback.md §5). null = max_strain(옛 등록)")


class EntrySize(_Out):
    inch: int | None = None
    L_xi: float | None = None
    L_eta: float | None = None


class DeformModeOut(_Out):
    auto: Literal["dent", "twist", "bend"] | None = None
    user: Literal["dent", "twist", "bend"] | None = None
    effective: Literal["dent", "twist", "bend"] | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    user_by: str | None = None
    user_at: str | None = None
    rule_version: int | None = None


class EntryOut(_Out):
    id: str
    project_id: str
    case_id: str
    case_title: str | None = None
    esl_run_id: str
    validation_id: str | None = None
    status: Literal["ACTIVE", "RETIRED"]
    model: EntryModel
    scene: EntryScene
    quality: EntryQuality
    tstar: dict[str, Any] | None = None
    summary: dict[str, Any] | None = None
    dir_rel: str
    summary_rel: str
    sha256: str
    warnings: list[str]
    note: str | None = None
    force_reason: str | None = None
    registered_by: str
    registered_by_name: str
    registered_at: datetime
    retired_by_id: str | None = None
    retired_at: datetime | None = None
    retire_reason: str | None = None
    updated_at: datetime
    version: int
    # v0.7.0(esl_opt_run.md §5.1): 크기·S1 모델 키·변형 모드(지연 백필)
    size: EntrySize | None = None
    topo_sha256: str | None = None
    deform_mode: DeformModeOut | None = None
    # v0.10.0(esl_menu_restructure.md §7.4): 적격(현재 기준 PASS) 여부·재검증 가능 여부·진행 중 재검증 작업
    eligible: bool = False
    ineligible_reason: Literal["LEGACY", "FAIL", "UNDETERMINED"] | None = None
    revalidate_block: dict[str, Any] | None = None
    revalidate_job: dict[str, Any] | None = None


class EntryCreate(_Req):
    esl_run_id: str = Field(min_length=1, max_length=64)
    validation_id: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=2000)
    force_reason: str | None = Field(default=None, min_length=1, max_length=2000)   # v0.10.0: 무시(구 클라이언트 호환)


# ---------------------------------------------------------------- v0.10.0 라이브러리 다중 내보내기(§6.1)
class ExportOptions(_Req):
    id_offset: Literal["auto"] | int = "auto"
    id_policy: Literal["per_model_sequential", "independent"] = "per_model_sequential"

    @field_validator("id_offset")
    @classmethod
    def _off(cls, v):
        if not isinstance(v, str) and (isinstance(v, bool) or v < 0 or v > 2_147_483_646):
            raise ValueError("id_offset 은 'auto' 또는 0 이상 정수")
        return v


class ExportBatchCreate(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    entry_ids: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)
    options: ExportOptions = Field(default_factory=ExportOptions)


class ExportBatchJob(_Out):
    job_id: str
    case_id: str | None = None
    state: str
    progress_pct: float | None = None
    failure_code: str | None = None
    failure_message: str | None = None


class ExportBatchFile(_Out):
    rel: str
    size: int


class ExportBatchItem(_Out):
    entry_id: str
    label: str
    case_id: str | None = None
    legacy: bool = False
    state: Literal["PENDING", "DONE", "FAILED"]
    files: list[ExportBatchFile] = Field(default_factory=list)
    id_range: list[int] | None = None
    warnings: list[str] = Field(default_factory=list)
    error: dict[str, Any] | None = None


class ExportBundleInfo(_Out):
    ready: bool
    bytes: int | None = None


class ExportBatchOut(_Out):
    batch_id: str
    project_id: str
    created_by: str
    created_by_name: str | None = None
    created_at: datetime | str | None = None
    targets: list[str]
    options: dict[str, Any]
    state: Literal["QUEUED", "RUNNING", "SUCCEEDED", "PARTIAL", "FAILED", "CANCELED"]
    jobs: list[ExportBatchJob]
    items: list[ExportBatchItem]
    bundle: ExportBundleInfo


class ExportBatchSummary(_Out):
    batch_id: str
    project_id: str
    created_by: str
    created_by_name: str | None = None
    created_at: datetime | None = None
    targets: list[str] = Field(default_factory=list)
    n_items: int
    state: Literal["QUEUED", "RUNNING", "SUCCEEDED", "PARTIAL", "FAILED", "CANCELED"]
    job_ids: list[str] = Field(default_factory=list)


class EntryRetire(_Req):
    reason: str | None = Field(default=None, max_length=2000)


class EntryModelPatch(_Req):
    name: str | None = Field(default=None, max_length=200)
    inch: int | None = Field(default=None, ge=1, le=1000)
    version: str | None = Field(default=None, max_length=64)
    date: str | None = Field(default=None, max_length=32)
    product_mass: float | None = Field(default=None, gt=0)


class EntryScenePatch(_Req):
    project: str | None = Field(default=None, max_length=200)
    scenario: str | None = Field(default=None, max_length=200)
    seq: int | None = Field(default=None, ge=0)
    drop_type: Literal["Corner", "Edge", "Face"] | None = None
    round: str | None = Field(default=None, max_length=32)
    scene_no: int | None = Field(default=None, ge=0)
    orient: str | None = Field(default=None, pattern=r"^[1-6]{1,3}$")
    suffix: str | None = Field(default=None, max_length=32)
    variant: str | None = Field(default=None, max_length=64)


class EntryPatch(_Req):
    version: int = Field(ge=1)
    model: EntryModelPatch | None = None
    scene: EntryScenePatch | None = None
    note: str | None = Field(default=None, max_length=2000)
    # v0.7.0: 변형 모드 사용자 수정(null = 자동으로 되돌림). 키가 없으면 변경 없음
    deform_mode: Literal["dent", "twist", "bend"] | None = None


class AnalysisFilters(_Req):
    model: list[str] | None = None
    inch: list[int] | None = None
    drop_type: list[str] | None = None
    drop_class: list[str] | None = None
    orient: list[str] | None = None
    scenario: list[str] | None = None
    verdict: list[str] | None = None
    entry_ids: list[str] | None = None


class AnalysisOptions(_Req):
    normalization: Literal["none", "mass", "inch2"] | None = None
    n_representative: int | None = Field(default=None, ge=1, le=50)
    objective: Literal["minmax", "weighted"] | None = None
    worst_case: bool | None = None
    svd_energy: float | None = Field(default=None, gt=0, le=1)
    target_mass: float | None = Field(default=None, gt=0)
    target_inch: float | None = Field(default=None, gt=0)
    # §12.1 최적화 하중(덱 subcase) 구성: 없으면 설정 optdeck.cases(기본 all = 모든 씬)
    optdeck_cases: Literal["all", "representative", "representative+worst"] | None = None
    # v0.25.3 라이브러리 종합분석 v2(esl_library_analysis_v2.md §7.3): 기준 설계안(분석 항목·대상 항목 ID, 없으면 자동) ·
    # 하중 × 설계안 비교 단계 실행 여부(없으면 설정 xcompare.enabled)
    base_design: str | None = Field(default=None, min_length=1, max_length=64)
    xcompare: bool | None = None


class AnalysisCreate(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=200)
    target_entry_id: str | None = Field(default=None, max_length=64)
    filters: AnalysisFilters = Field(default_factory=AnalysisFilters)
    options: AnalysisOptions = Field(default_factory=AnalysisOptions)


class AnalysisOut(_Out):
    id: str
    project_id: str
    title: str | None = None
    target_entry_id: str | None = None
    filters: dict[str, Any]
    options: dict[str, Any]
    entry_ids: list[str]
    n_entries: int
    status: str
    job_id: str | None = None
    job: JobOut | None = None
    result: dict[str, Any] | None = None
    result_rel: str | None = None
    report_rel: str | None = None
    optdeck_rel: str | None = None
    dir_rel: str
    folder_path: str
    created_by: str
    created_by_name: str
    created_at: datetime
    updated_at: datetime
    can_delete: bool                      # v0.19.0 삭제 권한만 반영(등록자·전역 관리자 + 실행 권한, item_delete.enabled)
    delete_blocked: str | None = None     # v0.19.0 비종료 job·검증 낙하·SCX 제출이 있을 때 짧은 사유(없으면 null)
    excluded_ineligible: int | None = None   # v0.10.0: 필터 분석에서 뺀 부적격(LEGACY·FAIL·판정 불가) 항목 수(생성 응답만)


class ComparisonFilters(_Req):
    inch: list[int] | None = None
    drop_type: list[str] | None = None
    drop_class: list[str] | None = None
    orient: list[str] | None = None
    scenario: list[str] | None = None
    verdict: list[str] | None = None


class ComparisonOptions(_Req):
    cos_min: float | None = Field(default=None, gt=0, le=1)
    n_representative: int | None = Field(default=None, ge=1, le=50)


class ComparisonCreate(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=200)
    new_version: str = Field(min_length=1, max_length=64)
    base_version: str | None = Field(default=None, min_length=1, max_length=64)   # 없으면 비교 버전 직전
    title: str | None = Field(default=None, max_length=200)
    filters: ComparisonFilters = Field(default_factory=ComparisonFilters)
    options: ComparisonOptions = Field(default_factory=ComparisonOptions)


class ComparisonOut(_Out):
    id: str
    project_id: str
    title: str | None = None
    model: str
    base_version: str
    new_version: str
    filters: dict[str, Any]
    options: dict[str, Any]
    base_entry_ids: list[str]
    new_entry_ids: list[str]
    n_paired: int
    status: str
    verdict: Literal["CONVERGED", "ITERATE"] | None = None
    job_id: str | None = None
    job: JobOut | None = None
    result: dict[str, Any] | None = None
    result_rel: str | None = None
    report_rel: str | None = None
    dir_rel: str
    folder_path: str
    created_by: str
    created_by_name: str
    created_at: datetime
    updated_at: datetime
    can_delete: bool                      # v0.19.0 삭제 권한만 반영(등록자·전역 관리자 + 실행 권한, item_delete.enabled)
    delete_blocked: str | None = None     # v0.19.0 비종료 job·검증 낙하·SCX 제출이 있을 때 짧은 사유(없으면 null)


class AnalysisFileOut(_Out):
    rel: str
    kind: Literal["report", "optdeck", "analysis", "log", "other"]
    size: int
    path: str
    downloadable: bool


# ---------------------------------------------------------------- v0.25.3 라이브러리 종합분석 v2(esl_library_analysis_v2.md §7.1·§7.3)
# xcompare.json 그대로(esl/xcompare/1). 키 이름은 계약 §7.1 과 같다(api/types.ts 와 check:api). 안쪽 목록 원소는 코어가 쓴 dict 를 그대로 둔다
# (모르는 키도 잃지 않도록 extra=allow) — 화면 계약은 아래 최상위 키 + 문장 {id, level, code, text, refs}.
class _XcDoc(BaseModel):
    model_config = ConfigDict(extra="allow")


class XcompareReason(_XcDoc):
    code: str
    text: str


class XcompareSentence(_XcDoc):
    id: str
    level: str                                     # info | good | warn | muted
    code: str
    text: str
    refs: dict[str, Any] = Field(default_factory=dict)      # {cells[], pairs[]}


class XcompareSummary(_XcDoc):
    sentences: list[XcompareSentence] = Field(default_factory=list)
    limit: XcompareSentence | None = None          # S-LIMIT 한계 문장 객체(목록 밖, 항상) — 건너뜀·실패 문서는 null


class XcompareOut(_XcDoc):
    schema_: str = Field(alias="schema")           # "esl/xcompare/1"
    created_at: str | None = None
    status: Literal["ok", "skipped", "failed"]
    reason: XcompareReason | None = None
    source: str | None = None
    base_design: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    designs: list[dict[str, Any]] = Field(default_factory=list)
    loads: list[dict[str, Any]] = Field(default_factory=list)
    cells: list[dict[str, Any]] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    cols: list[dict[str, Any]] = Field(default_factory=list)
    own: list[dict[str, Any]] = Field(default_factory=list)
    pairs_load: list[dict[str, Any]] = Field(default_factory=list)
    pairs_design: list[dict[str, Any]] = Field(default_factory=list)
    summary: XcompareSummary = Field(default_factory=XcompareSummary)
    thresholds: dict[str, Any] = Field(default_factory=dict)
    cut: dict[str, Any] = Field(default_factory=dict)
    stats: dict[str, Any] = Field(default_factory=dict)
    warnings: list[Any] = Field(default_factory=list)
    # v0.25.4 XJ(esl_library_xcompare_jig.md §6.1·§8.2): 출처가 2개 이상일 때만 있는 키(전 노드 문서에는 없음 → 응답 불변)
    source_compare: dict[str, Any] | None = None

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    @model_serializer(mode="wrap")
    def _drop_absent_source_compare(self, handler):
        """전 노드 문서(source_compare 키 없음)는 v0.25.3 응답과 같은 본문 — null 키를 새로 내지 않는다(계약 §10)."""
        out = handler(self)
        if isinstance(out, dict) and out.get("source_compare") is None:
            out.pop("source_compare", None)
        return out


class XcompareSourceItem(_XcDoc):
    """색인 items[] — 코어 ``xcompare.finish_sources`` 가 늘 채운다(npz 만 status ≠ ok 일 때 null — 배열 없음)."""
    key: str
    label: str
    short: str
    status: Literal["ok", "skipped", "failed"]
    reason: XcompareReason | None = None
    file: str
    npz: str | None = None
    n_loads: int
    n_loads_ok: int
    n_cells_ok: int
    n_cells_ref: int


class XcompareSourcesOut(_XcDoc):
    """GET …/xcompare/sources = xcompare_sources.json 그대로(esl/xcompare_sources/1, 계약 §6.1)."""
    schema_: str = Field(alias="schema")           # "esl/xcompare_sources/1"
    created_at: str | None = None
    default: str
    effective: str
    order: list[str] = Field(default_factory=list)
    items: list[XcompareSourceItem] = Field(default_factory=list)
    agree: list[dict[str, Any]] = Field(default_factory=list)
    sentence: XcompareSentence | None = None
    stats: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="allow", populate_by_name=True)


class XcompareGrid(_Out):
    nx: int
    ny: int


class XcompareRange(_Out):
    F: float          # 요청 칸 공통 max |F_n|(발산 ±F)
    u: float          # 요청 칸 공통 max u(순차 0..u)


class XcompareFieldPin(_Out):
    xi: float | None = None
    eta: float | None = None


class XcompareFieldCell(_Out):
    load: str
    design: str
    F_n: list[list[float]]
    F_xi: list[list[float]]
    F_eta: list[list[float]]
    u: list[list[float]]
    pin: XcompareFieldPin | None = None
    outline: list[Any] = Field(default_factory=list)


class XcompareFieldsOut(_Out):
    grid: XcompareGrid
    range: XcompareRange
    cells: list[XcompareFieldCell]


# ---------------------------------------------------------------- P3-UX: 업로드·찾아보기·버전(계약 esl_p3_ux.md §1~§3)
class UploadResultKind(_Req):
    type: str = Field(min_length=1, max_length=64)
    layer: str | None = Field(default=None, max_length=32)


class UploadMeta(_Req):
    """h3d 업로드 메타(계약 esl_upload_speed.md §4.6) — `.h3d` 파일에만, JSON ≤ 16 KB. 서버는 표시·검사용으로만 신뢰."""
    kind: Literal["h3d_slim", "h3d_original"]
    v: int = Field(default=1, ge=1, le=1)
    source_name: str | None = Field(default=None, max_length=255)
    source_bytes: int | None = Field(default=None, ge=0)
    source_mtime: str | None = Field(default=None, max_length=40)
    slim_bytes: int | None = Field(default=None, ge=0)
    hvtrans_sec: float | None = Field(default=None, ge=0)
    hvtrans_version: str | None = Field(default=None, max_length=64)
    cfg: str | None = Field(default=None, max_length=8192)
    cfg_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    part_id: int | None = Field(default=None, ge=0)
    part_title: str | None = Field(default=None, max_length=200)
    results: list[UploadResultKind] | None = Field(default=None, max_length=8)
    frames: Literal["all"] | None = None
    tool_version: str | None = Field(default=None, max_length=32)


class UploadClient(_Req):
    name: str = Field(max_length=32)
    version: str = Field(max_length=32)


class UploadFileIn(_Req):
    rel: str = Field(min_length=1, max_length=400, description="rad/… | results/… | h3d/… ('/' 구분 상대경로)")
    size: int = Field(ge=0)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")
    meta: UploadMeta | None = None


class UploadCreate(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    files: list[UploadFileIn] = Field(min_length=1)
    client: UploadClient | None = None


class UploadFilesAdd(_Req):
    files: list[UploadFileIn] = Field(min_length=1)


class UploadFileOut(_Out):
    index: int
    rel: str
    source: Literal["browser", "scx"] = Field(default="browser", description="v0.11.0 scx = SCX 드라이브에서 워커가 받은 파일(PUT 409)")
    drive_rel: str | None = Field(default=None, description="v0.11.0 source scx: SCX 드라이브 경로(루트 기준)")
    size: int
    received: int = Field(description="앞에서부터 연속으로 받은 바이트(구 클라이언트 이어 올리기 offset)")
    received_total: int = 0
    chunks: list[list[int]] = Field(default=[], description="받은 청크 번호 범위 [[a,b),…]")
    n_chunks: int = 0
    removed: bool = False
    meta: dict[str, Any] | None = None
    done: bool
    sha256: str | None = None
    sha256_expected: str | None = None


class UploadCheckOut(_Out):
    ok: bool
    rad_path: str | None = None
    results_dir: str | None = None
    h3d_path: str | None = None
    h3d_meta: dict[str, Any] | None = None
    parts: list[dict[str, Any]] = []
    missing_includes: list[str] = []
    problems: list[str] = []
    state_includes: list[dict[str, Any]] = Field(
        default=[], description="v0.8.0 누적 씬: rad include 중 이전 런 상태 파일(.sta/.str 또는 #RADIOSS STATE FILE) "
                                "{rel, spec, kinds[geometry|initial], found}")
    scx: dict[str, Any] | None = Field(
        default=None, description="v0.11.0 SCX 드라이브에서 받은 세션: {root, rad_rel, h3d_rel, missing_specs[{spec, src, reason}]}"
                                  " (rel 은 루트 기준)")


class UploadClientOut(_Out):
    """업로드를 시작한 클라이언트(POST /uploads client) — esl-pc = PC 도구, esl-web = 브라우저. 없으면 null(구 세션·미지정)."""
    name: str
    version: str


class UploadOut(_Out):
    upload_id: str
    project_id: str
    name: str
    state: Literal["OPEN", "COMPLETED", "CANCELED", "STALE"]
    dir_path: str
    protocol: Literal[1, 2] = 2
    chunk_size: int
    max_parallel: int = 1
    total_bytes: int
    received_bytes: int
    problems_count: int = 0
    client: UploadClientOut | None = None
    files: list[UploadFileOut]
    result: UploadCheckOut | None = None
    backup_path: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class UploadChunkOut(_Out):
    index: int
    received: int
    received_total: int | None = None
    chunk: int | None = None
    duplicate: bool = False
    done: bool
    sha256: str | None = None


class UploadCompleteOut(UploadCheckOut):
    upload_id: str
    state: Literal["OPEN", "COMPLETED"]


class BrowseRoot(_Out):
    index: int
    label: str
    path: str
    kind: Literal["input", "upload", "spdm"]
    writable: bool


class BrowseEntry(_Out):
    name: str
    type: Literal["dir", "file"]
    size: int | None = None
    mtime: float
    hint: Literal["rad", "results", "h3d"] | None = None


class BrowseOut(_Out):
    roots: list[BrowseRoot]
    root: int | None = None
    path: str
    parent: str | None = None
    abs_path: str | None = None
    hint: Literal["results"] | None = None
    entries: list[BrowseEntry]
    total: int
    offset: int
    limit: int
    truncated: bool


class VersionOut(_Out):
    version: str
    commit: str | None = None
    built_at: str | None = None
    ui: dict[str, Any] = {}


class ChangelogEntry(_Out):
    version: str
    date: str | None = None
    sections: dict[str, list[str]]


# ---------------------------------------------------------------- P3-UX §9.1: PC 연결 코드·토큰
class ClientCodeCreate(_Req):
    project_id: str = Field(min_length=1, max_length=64)


class ClientCodeOut(_Out):
    code: str
    project_id: str
    expires_at: datetime


class ClientExchange(_Req):
    code: str = Field(min_length=1, max_length=32)
    device_name: str = Field(min_length=1, max_length=100)
    purpose: Literal["upload", "mcp"] = Field(default="upload", description="받을 토큰 종류: upload(업로드) | mcp(AI CLI 연결)")


class ClientUser(_Out):
    user_id: str
    username: str
    display_name: str


class ClientProject(_Out):
    id: str
    name: str | None = None


class ClientExchangeOut(_Out):
    token: str
    token_id: str
    user: ClientUser
    project: ClientProject
    expires_at: datetime


class ClientTokenOut(_Out):
    id: str
    kind: Literal["upload", "mcp"]
    token_prefix: str
    project_id: str
    project_name: str | None = None
    device_name: str
    user_id: str
    username: str
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
    state: Literal["ACTIVE", "EXPIRED", "REVOKED"]


# ---------------------------------------------------------------- P3-이력(계약 esl_p3_history.md §3)
class HistoryRef(_Out):
    kind: Literal["extract", "esl_run", "validation", "export", "report", "analysis", "comparison", "opt_run"]
    id: str


class HistoryItem(_Out):
    id: str
    job_type: str
    stage: int
    state: str
    case_id: str | None = None
    case_title: str | None = None
    case_folder: str | None = None
    analysis_id: str | None = None
    comparison_id: str | None = None
    opt_run_id: str | None = None
    subject_title: str | None = None
    created_by: str
    created_by_name: str
    created_at: datetime
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_s: float | None = None
    wait_s: float | None = None
    current_step_no: int | None = None
    progress_pct: float | None = None
    failure_code: str | None = None
    failure_message: str | None = None
    retry_of_job_id: str | None = None
    retried_by_job_id: str | None = None
    run_all_id: str | None = None             # v0.13.0 일괄 실행 체인이 만든 작업('일괄' 배지)
    result_ref: HistoryRef | None = None
    result_state: Literal["current", "past"] | None = None
    stale: bool = False
    summary: dict[str, Any] | None = None


class HistoryPage(_Out):
    items: list[HistoryItem]
    next_cursor: str | None = None
    has_more: bool


class ReviewStepOut(StepOut):
    command: list[str] | None = None        # 전역 관리자에게만 키가 나온다(그 외 응답에는 키 자체가 없음)


class ReviewJobOut(JobOut):
    steps: list[ReviewStepOut] | None = None


class ReviewStepTiming(_Out):
    step_no: int
    step_key: str
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_s: float | None = None


class ReviewTiming(_Out):
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    wait_s: float | None = None
    duration_s: float | None = None
    steps: list[ReviewStepTiming]


class ReviewFingerprint(_Out):
    kind: str
    path: str | None = None
    size: int | None = None
    mtime: float | None = None


class ReviewInput(_Out):
    params: dict[str, Any]
    settings_summary: dict[str, Any]
    input_fingerprint: list[ReviewFingerprint] | None = None


class ReviewFailedStep(_Out):
    step_no: int
    step_key: str
    exit_code: int | None = None
    failure_code: str | None = None
    failure_message: str | None = None


class ReviewError(_Out):
    failure_code: str | None = None
    failure_message: str | None = None
    failed_step: ReviewFailedStep | None = None
    warnings: list[Any]


class ReviewLog(_Out):
    step_no: int
    step_key: str
    state: str
    has_log: bool
    size: int


class DiffRow(_Out):
    key: str
    label: str
    past: Any = None
    current: Any = None


class ReviewResult(_Out):
    ref: HistoryRef | None = None
    availability: Literal["full", "summary", "none"]
    state: Literal["current", "past"] | None = None
    stale_reasons: list[str]
    files_note: str | None = None
    past: dict[str, Any]
    diff: list[DiffRow]
    links: dict[str, Any]


class ReviewOut(_Out):
    job: ReviewJobOut
    timing: ReviewTiming
    input: ReviewInput
    error: ReviewError
    logs: list[ReviewLog]
    result: ReviewResult


class HistoryFileOut(_Out):
    name: str
    size: int
    downloadable: bool


# ---------------------------------------------------------------- v0.7.0 비드 최적화(계약 esl_opt_run.md §5)
# 사각형·비드 치수 값 범위는 서비스가 검사한다(KEEPOUT_INVALID·INVALID_PARAMS — 계약 §5.3 오류 코드를 쓰기 위해 스키마는 느슨하게).
class RectIn(_Req):
    name: str | None = Field(default=None, max_length=200)
    corner: str = Field(min_length=1, max_length=8)        # a0b0 | a1b0 | a0b1 | a1b1
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float


class KeepoutAuto(_Req):
    hole: bool = True
    edge: bool = True


class KeepoutIn(_Req):
    rects: list[RectIn] = Field(default_factory=list, max_length=1000)
    auto: KeepoutAuto = Field(default_factory=KeepoutAuto)


class KeepoutSetIn(KeepoutIn):
    template_id: str | None = Field(default=None, max_length=64)
    topo_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    version: int | None = Field(default=None, ge=1)         # 갱신 시 필수(낙관적 잠금)

    @model_validator(mode="after")
    def _key(self) -> "KeepoutSetIn":
        if (self.template_id is None) == (self.topo_sha256 is None):
            raise ValueError("template_id 와 topo_sha256 중 정확히 하나가 필요합니다")
        return self


class TemplateCheckIn(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    upload_id: str = Field(min_length=1, max_length=64)
    part_title: str | None = Field(default=None, min_length=1, max_length=200)


class TemplateIn(TemplateCheckIn):
    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    title: str = Field(min_length=1, max_length=200)
    inch: int | None = Field(default=None, ge=1, le=1000)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("제목이 비었습니다")
        return v.strip()


class S1CheckIn(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    entry_ids: list[str] = Field(min_length=1, max_length=10000)


class BeadIn(_Req):
    angle: float
    min_width: float
    height: float


class OptDesignIn(_Req):
    nondesign_pids: list[int] | None = Field(default=None, max_length=10000)
    bead: BeadIn | None = None
    keepout: KeepoutIn = Field(default_factory=KeepoutIn)


class SupportIn(_Req):
    node_id: int
    dof: str = Field(pattern=r"^[1-6]{1,6}$")


class OptOptionsIn(_Req):
    supports: list[SupportIn] | None = Field(default=None, min_length=3, max_length=3)    # S2 만
    objective_norm: Literal["abs", "rel"] | None = None
    load_strategy: Literal["A", "B", "C"] | None = None
    k: int | None = None                                                                 # C 만, 1..max_cases


class OptRunIn(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    scenario: Literal["S1", "S2"]
    title: str | None = Field(default=None, max_length=200)
    entry_ids: list[str] = Field(min_length=1, max_length=10000)
    analysis_id: str | None = Field(default=None, max_length=64)
    template_id: str | None = Field(default=None, max_length=64)
    design: OptDesignIn = Field(default_factory=OptDesignIn)
    options: OptOptionsIn = Field(default_factory=OptOptionsIn)
    # v0.24.4 P3(esl_jig_case.md §9): 하중 출처(코어 출처 표 키 — 없으면 지금 동작 = 항목 자신의 하중·3-2-1). 검증 미통과·비교용
    # 아님·주의 출처는 load_source_ack true 가 있어야 진행(422 LOAD_SOURCE_UNCONFIRMED), 하중 없음 422 LOAD_SOURCE_UNAVAILABLE,
    # 지그 계열은 병진 고정·S1 만(422 LOAD_SOURCE_UNSUPPORTED)
    load_source: str | None = Field(default=None, min_length=1, max_length=32)
    load_source_ack: bool | None = None


class OptSizeSettings(_Out):
    tol_rel: float
    plate_tol_rel: float
    require_inch: bool


class OptBeadSettings(_Out):
    angle: float
    min_width: float
    height: float


class OptKeepoutAutoSettings(_Out):
    hole_radius_mm: float
    edge_band_mm: float


class OptLoadsSettings(_Out):
    default_objective_norm: Literal["abs", "rel"]
    default_strategy: Literal["A", "B", "C"]
    mac_merge: float
    max_cases: int
    default_k: int


class OptSettingsOut(_Out):
    load_source_default: str | None = None          # v0.24.4 P3 설정 opt_run.load_source_default(기본 "full", 안내용)
    enabled: bool
    solver_ready: bool
    solver_reason: str | None = None
    size: OptSizeSettings
    bead_defaults: OptBeadSettings
    keepout_auto: OptKeepoutAutoSettings
    loads: OptLoadsSettings
    method_sources: dict[str, Any]
    max_rects: int
    max_entries: int
    template_max_elems: int
    template_ext: list[str]
    max_preview_points: int


class MeshPid(_Out):
    pid: int
    title: str | None = None
    n_elems: int
    thickness: float | None = None
    E: float | None = None
    nu: float | None = None


class MeshCheckOut(_Out):
    upload_id: str
    ok: bool
    sha256: str
    format: Literal["rad", "fem"] | None = None
    file_name: str
    parts: list[dict[str, Any]] = Field(default_factory=list)
    part_title: str | None = None
    mesh: dict[str, Any]
    pids: list[MeshPid] = Field(default_factory=list)
    frame: dict[str, Any]
    quality: dict[str, Any]
    supports_auto: list[dict[str, Any]] = Field(default_factory=list)


class TemplateOut(_Out):
    id: str
    title: str
    inch: int | None = None
    description: str
    format: Literal["rad", "fem"]
    file_name: str
    part_title: str | None = None
    sha256: str
    n_nodes: int
    n_elems: int
    L_xi: float
    L_eta: float
    z_range: list[float]
    pids: list[MeshPid]
    quality_warnings: list[dict[str, Any]] = Field(default_factory=list)
    supports_auto: list[dict[str, Any]] = Field(default_factory=list)
    status: Literal["ACTIVE", "ARCHIVED"]
    n_runs: int
    created_by: str
    created_by_name: str
    created_at: datetime
    archived_at: datetime | None = None
    can_delete: bool


class TemplateDeleteOut(_Out):
    deleted: bool
    archived: bool


class S1Base(_Out):
    entry_id: str
    case_id: str
    case_title: str | None = None
    part_title: str | None = None
    rad_file_name: str | None = None
    n_nodes: int | None = None
    n_elems: int | None = None
    topo_sha256: str | None = None
    pids: list[MeshPid] = Field(default_factory=list)
    supports: list[dict[str, Any]] = Field(default_factory=list)


class S1EntryRow(_Out):
    entry_id: str
    same_model: bool
    reason: str | None = None


class S1CheckOut(_Out):
    base: S1Base
    entries: list[S1EntryRow]
    warnings: list[dict[str, Any]] = Field(default=[], description="정보 경고 {code, message} — v0.8.0 S1_BASE_CUMULATIVE")


class PlanViewFrame(_Out):
    a_range: list[float]
    b_range: list[float]


class PlanViewElems(_Out):
    n_total: int
    decimated: bool
    points: list[list[float]]


class PlanViewAuto(_Out):
    hole_radius_mm: float
    edge_band_mm: float
    polygons: list[list[list[float]]]
    kinds: list[Literal["hole", "edge"]] = Field(default_factory=list)   # polygons 와 같은 길이(구멍/가장자리)
    counts: dict[str, int] = Field(default_factory=dict)


class PlanViewOut(_Out):
    key: dict[str, str | None]
    frame: PlanViewFrame
    outline: list[list[float]]
    holes: list[list[list[float]]]
    elems: PlanViewElems
    auto_keepout: PlanViewAuto
    warnings: list[str] = Field(default_factory=list)


class KeepoutRectOut(_Out):
    name: str
    corner: Literal["a0b0", "a1b0", "a0b1", "a1b1"]
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float


class KeepoutSetOut(_Out):
    id: str
    key: dict[str, str | None]
    version: int
    rects: list[KeepoutRectOut]
    auto: dict[str, bool]
    frame: dict[str, Any]
    updated_by_name: str
    updated_at: datetime
    warnings: list[str] = Field(default_factory=list)


class OptRunOut(_Out):
    id: str
    project_id: str
    scenario: Literal["S1", "S2"]
    title: str | None = None
    entry_ids: list[str]
    analysis_id: str | None = None
    base: dict[str, Any] | None = None
    template_id: str | None = None
    template: dict[str, Any] | None = None
    size: dict[str, Any] | None = None
    design: dict[str, Any]
    options: dict[str, Any]
    load_strategy: Literal["A", "B", "C"]
    k: int | None = None
    objective_norm: Literal["abs", "rel"]
    job_id: str | None = None
    job: JobOut | None = None
    state: str
    result: dict[str, Any] | None = None
    report_ready: bool
    dir_rel: str
    folder_path: str
    created_by: str
    created_by_name: str
    created_at: datetime
    updated_at: datetime
    can_delete: bool                      # v0.19.0 삭제 권한만 반영(등록자·전역 관리자 + 실행 권한, item_delete.enabled)
    delete_blocked: str | None = None     # v0.19.0 비종료 job·검증 낙하·SCX 제출이 있을 때 짧은 사유(없으면 null)


class OptFileOut(_Out):
    rel: str
    kind: Literal["report", "result", "selection", "deck", "solve", "target", "log", "other"]
    size: int
    downloadable: bool


# ---------------------------------------------------------------- v0.9.0 비드 형상 DOE(계약 esl_bead_doe.md §10.2)
# 이름 = 프런트 types.ts 인터페이스 이름(check:api 대조). 중첩 인라인 객체는 dict(프런트 인라인 타입과 키 대조 생략).
DoeScenarioLit = Literal["same", "mesh", "step", "compare", "select"]    # v0.14.0 ④ compare, v0.15.0 select(esl_bead_select.md)
DoePhaseLit = Literal["PREP", "READY", "PREVIEW", "PREVIEW_READY", "RUN", "DONE", "FAILED"]


class DoeProps(_Req):
    t: float = Field(gt=0)
    E: float = Field(gt=0)
    nu: float = Field(ge=0, lt=0.5)


class CompareShapeIn(_Req):
    """v0.14.0 ④ 형상 1개(esl_step_compare.md §3): 업로드 세션 1개에 STEP 1개(rel 생략) 또는 여러 개(rel 로 고름). name 은 앞뒤 공백 제거 후 1..64자·제어문자 금지
    (서비스가 검사 — 422 SHAPE_NAME_INVALID), reference = 기준(최대 1개, 없으면 첫 ESL Case 메시)."""

    upload_id: str = Field(min_length=1, max_length=64)
    rel: str | None = Field(default=None, min_length=1, max_length=1024)   # 업로드 안 STEP 파일(여러 STEP 한 세션) — 1개면 생략
    name: str = Field(max_length=256)
    reference: bool = False
    # v0.16.0 메시 옵션(esl_compare_mesh_options.md §3·C2-D-1·4): source = 형상 출처(생략 = step, 기존 동작), mesh 면 rel = 메시
    # 주 파일(.rad/.inc — 세션에 둘 이상이면 필수), part_id = 쉘 파트 ID(파트 하나면 생략, step 에 주면 422 INVALID_PARAMS)
    source: Literal["step", "mesh"] = "step"
    part_id: int | None = Field(default=None, ge=1, le=2 ** 31 - 1)


class DoeCheckIn(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    scenario: DoeScenarioLit
    entry_ids: list[str] = Field(min_length=1, max_length=10000)
    step_upload_id: str | None = Field(default=None, min_length=1, max_length=64)     # ①②③ 필수, ④·select 금지
    shapes: list[CompareShapeIn] | None = Field(default=None, max_length=1000)         # ④ 만(1..compare.max_shapes)
    mesh_upload_id: str | None = Field(default=None, min_length=1, max_length=64)    # ② 만
    part_title: str | None = Field(default=None, min_length=1, max_length=200)     # ② 만(기본 bead_doe.part_title)
    inch: int | None = Field(default=None, ge=1, le=1000)
    mesh_mode: Literal["cad", "remesh", "freeform", "auto"] | None = None    # v0.16.0 ④·v0.18.0 select step 만(C2-D-9) — 없으면 bead_doe.compare.mesh.mode
    mesh_refine: bool | None = None     # v0.16.0 ④·v0.18.0 select step 만(§8 '실패 시 세분화 허용') — false 면 ladder 에서 refine_* 제외, 없으면 설정
    # v0.16.2 select 만(esl_bead_auto.md §3.3): seed 출처 auto(paicad 자동 탐지 — step_upload_id 필수)|manual(기본 — STEP 금지),
    # 기준 메시 case(기본 — 같은 모델 Case 메시)|mesh(② B 메시 — mesh_upload_id 필수, part_title·inch 선택). 다른 시나리오 422
    bead_source: Literal["auto", "manual"] | None = None
    # v0.18.0(esl_step_graph.md SG-D-1·3): step = ③ 다른 모델(STEP만) — step_upload_id 필수(auto·manual), props·inch·mesh_mode·
    # mesh_refine 선택, mesh_upload_id·part_title·mesh_size_mm 금지(h = ④ 프로필), schema 2 고정
    select_base: Literal["case", "mesh", "step"] | None = None
    # v0.20.0 하중 전달(esl_load_transfer.md §4.2·§13.6, 모든 시나리오 ①②③④ 공통): 없으면 bead_doe.load_transfer(최상위) 설정값. work + cell_size_mm 값 → 422 LOAD_TRANSFER_INVALID, cell + cell_size_mm 생략 = 설정값(명시적 null = 기존 24×14 격자)
    load_transfer: Literal["work", "cell"] | None = None
    cell_size_mm: float | None = None
    # v0.24.4 P3(esl_jig_case.md §9, 스터디 생성에만 적용 — check-inputs 는 무시): 하중 출처(코어 출처 표 키 — 없으면 지금 동작 =
    # rank.metric → metric_effective). 확인·하중 없음 규칙은 OptRunIn 과 같다(지그 계열은 스냅샷 rank.jig.methods 에 그 방식 포함)
    load_source: str | None = Field(default=None, min_length=1, max_length=32)
    load_source_ack: bool | None = None


class DoeStudyIn(DoeCheckIn):
    title: str | None = Field(default=None, max_length=200)
    # v0.24.7 DM(esl_bead_depth_mode.md §1.1·§6): 깊이 단면 동작 — 없으면 설정 bead_doe.depth_section. select 시나리오만 적용
    # (그 밖에 값을 주면 422 INVALID_PARAMS — 시나리오 검사는 서비스). 모르는 값 = 422
    depth_section: Literal["entry_fixed", "floor_fixed"] | None = None
    props: DoeProps | None = None                                                  # ③④ 만(기본 = A Ch/R, Q2 A)
    mesh_size_mm: float | None = Field(default=None, gt=0)                         # ③ 만(bead_doe.mesh.size_*_mm)


class DoeCloneIn(_Req):
    """v0.24.7 DM §6.1 복제 본문 {title?, depth_section?} — 모르는 키·값 422. depth_section 은 select 시나리오만(그 밖 422 INVALID_PARAMS)."""

    title: str | None = Field(default=None, max_length=200)
    depth_section: Literal["entry_fixed", "floor_fixed"] | None = None


class DoeSpecParam(_Req):
    name: str = Field(min_length=1, max_length=200)
    lo: float
    hi: float


class DoeSpec(_Req):
    method: Literal["lhs", "halton", "fullfact"]
    n: int | None = None
    levels: int | None = None
    seed: int | None = None
    params: list[DoeSpecParam] = Field(max_length=1000)


class DoeMatrixIn(_Req):
    version: int = Field(ge=1)
    spec: DoeSpec


class DoeRunIn(_Req):
    version: int = Field(ge=1)
    matrix_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")     # ①②③ 필수, ④ 없음(SC-D-1)
    solver: str = Field(default="linear", max_length=32)      # linear 만(다른 값 422 SOLVER_UNSUPPORTED, UI 칸 없음)


class DoeSettingsOut(_Out):
    load_source_default: str | None = None          # v0.24.4 P3 설정 bead_doe.load_source_default(기본 null = 순위 지표 기준, 안내용)
    enabled: bool
    reason: str | None = None
    paicad: dict[str, Any]
    gmsh: dict[str, Any]
    scenarios: dict[str, bool]
    max_entries: int
    max_designs: int
    doe: dict[str, Any]
    mesh: dict[str, Any]
    boundary: dict[str, Any]
    step_max_mb: float
    part_title: str | None = None
    method_sources: dict[str, Any]
    compare_reason: str | None = None               # v0.14.0 ④ 비활성 사유(DOE_DISABLED·COMPARE_DISABLED·GMSH_UNAVAILABLE), null = 사용 가능
    compare: dict[str, Any] | None = None          # v0.14.0 ④ {enabled, reason, max_shapes, total_max_mb, mesh_size_mm} + v0.16.0
    #                                                 {mesh_mode, remesh_available, mesh_input{enabled, formats, max_mb}, step_ready}
    # v0.20.0 하중 전달 설정(모든 모드 공통, §13.6): {method, cell_size_mm, cell_choices_mm, cell_min_mm} — 없으면 화면이 select 를 숨김
    load_transfer: dict[str, Any] | None = None
    # v0.20.0 강성 지표 설정 {metric, lin_form, lin_valid, imbalance_warn}(새 스터디 기본·경고 문턱)
    rank: dict[str, Any] | None = None
    # v0.21.0 형상 규칙 설정(표시용, esl_bead_shape_v021.md §6): {enabled, w_partial, range_guard{enabled}, mesh_route{relaxed_direct{enabled, min_faces}}}
    shape_rules: dict[str, Any] | None = None
    select_reason: str | None = None                # v0.15.0 select 비활성 사유(DOE_DISABLED·SELECT_DISABLED), null = 사용 가능
    select: dict[str, Any] | None = None           # v0.15.0 {enabled, reason, feature_angle_deg, max_beads, max_tiers, blend{min_mm, max_mm}}
    depth_section: Literal["entry_fixed", "floor_fixed"] | None = None   # v0.24.7 DM 새 스터디 기본 깊이 단면 동작(설정 bead_doe.depth_section)
    pos_u: dict[str, Any] | None = None             # v0.24.9 PU 새 스터디 기본(설정 bead_doe.pos_u: {enabled, range_rel, max_rel, gap_rel, hold_frac_max})
    load_follow: dict[str, Any] | None = None       # v0.24.9 PU 하중 공간 고정 설정 {cell_mm, noise_floor_min}
    # v0.25.0 VB 추가 비드 설정(표시용): {enabled, max_count, theta_default_deg, theta_range_deg, d_max_limit_mm, min_wall_elems, r_default_h_mult}
    virtual_bead: dict[str, Any] | None = None
    depth_section_notes: dict[str, str] | None = None   # v0.24.7 복제 창 안내 문구 {DS_CLONE_NOTE, DS_CLONE_NOTE_ENTRY({n}·{names} 자리), DS_CLONE_NOTE_ENTRY_NONE}


class DoeCheckOut(_Out):
    ok: bool
    step: dict[str, Any] | None = None             # ④ 은 null(형상은 shapes)
    shapes: list[dict[str, Any]] | None = None     # ④ [{index, name, file_name, sha256, size_mb, reference, id, source, part_id,
    #                                                 main_rel, files?[{rel, sha256, size_mb}], parts?[{id, title, n_shells}]}]
    reference_source: Literal["step", "case"] | None = None     # ④ 기준 출처
    base: dict[str, Any] | None = None
    mesh: MeshCheckOut | None = None
    entries: list[dict[str, Any]]
    size: dict[str, Any] | None = None
    props_default: dict[str, Any] | None = None
    mesh_size_default_mm: float | None = None
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    mesh_mode: Literal["cad", "remesh", "freeform", "auto"] | None = None   # v0.16.0 ④·v0.18.0 select step 적용 메시 방식(요청 또는 설정)
    remesh_available: bool | None = None                        # v0.16.0 ④·v0.18.0 select step 삼각형 재메시 가능(C2-D-16)
    # v0.18.0 select step(esl_step_graph.md §4.2·§6): 준비 전 미리 보는 정보 {size_mm(④ 프로필 h), ladder, tria_policy,
    # fixed_transfer{enabled, mode}, region{mode}}
    step_graph: dict[str, Any] | None = None
    # v0.20.0 해석된 하중 전달 {method, cell_size_mm} + compare 만 {support, region_mode}(요청 덮어쓰기 반영 — inputs.load_transfer 와 같은 값)
    load_transfer: dict[str, Any] | None = None


class RedropEntryOut(_Out):
    """v0.22.0 REDROP 엔트리 선택 항목(esl_redrop_bundle.md §1 — 이름 고정)."""

    entry_id: str
    label: str
    case_id: str | None = None
    case_title: str | None = None
    is_base: bool
    ok: bool
    blocked: str | None = None


class DoeStudyOut(_Out):
    id: str
    project_id: str
    scenario: DoeScenarioLit
    title: str
    entry_ids: list[str]
    inputs: dict[str, Any]                          # v0.16.2 select: + bead_source("auto"|"manual"), select_base?("mesh"|"step")
    #                                                 v0.24.7 DM select: + depth_section("floor_fixed" | null — DB 는 floor_fixed 만 키,
    #                                                 옛·입구 고정 = null → 화면 "입구 고정(이전)"), depth_section_rules?(floor_fixed 만),
    #                                                 spec_prefill(복제만 값 — 원 doe.spec, 없으면 null, §6.1)
    #                                                 v0.24.9 PU select: + pos_u({schema, range_rel, max_rel, gap_rel, hold_frac_max} | null — 옛 스터디 null =
    #                                                 U 행 없음), load_follow({schema, cell_mm} | null — 옛 null = node 경로)
    #                                                 v0.25.0 VB select: + virtual_bead({schema, min_wall_elems, margin_mm, theta_default_deg, theta_range_deg,
    #                                                 warp_max_deg, r_default_h_mult} | null — 옛 스터디 null = 추가 비드 VB_SCOPE)
    phase: DoePhaseLit
    version: int
    # select: {n_nodes, n_elems, fixed, auto?, select_base?, graph?} + v0.18.0 step 기준(esl_step_graph.md §4.2):
    # mesh{method, tri_frac, stage_times, …}, fixed{source, n, xfer{method, matched, unmatched, frame_ok}}, region{mode, n_in, n_out}
    prep: dict[str, Any] | None = None
    doe: dict[str, Any] | None = None
    job: JobOut | None = None
    result_ready: bool
    created_by_name: str
    created_at: datetime
    can_delete: bool                      # v0.19.0 삭제 권한만 반영(등록자·전역 관리자 + 실행 권한, item_delete.enabled)
    delete_blocked: str | None = None     # v0.19.0 비종료 job·검증 낙하·SCX 제출이 있을 때 짧은 사유(없으면 null)
    selection: dict[str, Any] | None = None        # v0.15.0 select 요약 {rev, sha256, mesh_sha256, n_beads, n_warnings, updated_by_name, updated_at}
    redrop_ok: bool = False                        # v0.22.0 재낙하 입력 받기 가능(설정·계획 열 ∧ 가능한 엔트리, 목록 응답은 앞 두 조건만)
    redrop_blocked: str | None = None              # v0.22.0 불가 사유 한 줄(가능하면 null)
    redrop_entries: list[RedropEntryOut] | None = None   # v0.22.0 엔트리 선택 목록(상세 응답만, 목록 응답은 null)


class DoeParamsOut(_Out):
    # v0.24.7 DM: beads[] += w_reason{code, text}|null(그래프 비드 W 사용 불가 사유 — 옛 스터디도 응답 때 계산, §4.3),
    # params[] D 행 += section{mode, cot_deg, applied, reason?}(floor_fixed 만), W 행 += w_side "one"(W1 만)
    # v0.24.9 PU(esl_bead_pos_u.md §1.3·§4): params[] U 행 {name B<n>_U, type "U", nominal 0, unit "mm", feasible[lo,hi], feasible_source, default_range,
    # use_default false, dir{xi,eta}, dir_text, w_ref, guard?, group_signs?}, beads[] += u_reason{code, text}|null(행 없을 때 — 새 스냅샷만 값, 옛 = null)
    beads: list[dict[str, Any]]
    params: list[dict[str, Any]]
    warnings: list[dict[str, Any]] = Field(default_factory=list)


class DoePlanOut(_Out):
    frame: PlanViewFrame
    outline: list[list[float]]
    holes: list[list[list[float]]]
    elems: PlanViewElems
    beads: list[dict[str, Any]] = Field(default_factory=list)
    fixed: list[dict[str, Any]] = Field(default_factory=list)
    a_points: list[dict[str, Any]] = Field(default_factory=list)
    load_points: list[dict[str, Any]] = Field(default_factory=list)
    links: list[dict[str, Any]] = Field(default_factory=list)
    nodes_ab: list[list[float]] | None = None      # v0.15.0 select 노드 점(표시 토글 — 기본 숨김)
    # v0.18.0 ③ select_base step(통합 §12): 평가 영역(주 시트) 바깥 고리 (a,b) mm — 영역 = 전체이거나 다른 기준이면 null.
    # fixed[] 에는 step 기준일 때 src "a_transfer"|"user" 가 더해짐(추가만)
    region_ab: list[list[list[float]]] | None = None
    warnings: list[str] = Field(default_factory=list)


class DoeMatrixOut(_Out):
    spec: dict[str, Any]
    matrix_sha256: str
    load_follow: Literal["node", "spatial"] | None = None    # v0.24.9 PU §2.2: 이 행렬의 하중 경로(U 변수 있음 = spatial). 코어가 안 주면 null
    designs: list[dict[str, Any]]
    n_designs: int
    dropped_duplicates: int
    warnings: list[dict[str, Any]] = Field(default_factory=list)


class DoeJigThOut(_Out):
    mac_min: float
    umax_err_max: float
    tie_rel_warn: float
    cancel_warn: float
    work_eff_min: float
    tie_spread_min: float | None = None     # D-JIG-19 JIG_SUPPORT_WEAK 임계(스냅샷 값)


class DoeJigEntryOut(_Out):
    entry_id: str
    label: str
    mac: float                              # 모드 포함
    umax_err: float                         # 모드 포함
    mac_nomodes: float | None = None        # 모드 제외 맞춤(모드 0 = null)
    umax_err_nomodes: float | None = None
    err_p95: float
    n_active: int
    F_sum_abs: float          # N
    cancel_rel: float         # 정보
    work_eff: float           # 일 효율(JIG_LOAD_CANCEL 판정 값)
    rot_deg: float            # 지그 노드 Kabsch 회전각


class DoeJigGridConvOut(_Out):
    """v0.24.8 격자 크기 수렴 진단 1크기(esl_jig_grid_map.md §4.2·§6 — d000, 방식·엔트리 최악)."""

    cell_mm: float
    dpi_max: float | None = None
    dumax_max: float | None = None
    mac_min: float | None = None


class DoeJigGridMethodOut(_Out):
    """v0.24.8 방식별 격자 진단(esl_jig_grid_map.md §6 — result.json jig.methods{src}.grid 값 그대로, types.ts 와 check:api 대조)."""

    n_ok: int
    n_failed: int
    case_recon_mac_min: float | None = None
    recon_mac_d000: float | None = None
    recon_umax_err_d000: float | None = None
    alpha: float | None = None                              # Case 스프링 α(기록만 — 스프링 출처가 아니면 null)
    conv: list[DoeJigGridConvOut] = []


class DoeJigGridMeshOut(_Out):
    """v0.24.8 fix(D-0.24.8-JG-23): 기준 d000 ↔ 형상 메시 비교(요소 변 길이 중앙값 h mm·삼각형 요소 비율) — mismatch 참 = 격자 순위
    noise_floor ≥ 설정 noise_floor_mismatch, 정보 JIG_GRID_MESH_MISMATCH. h_min·h_max·tri_max = 기준 밖 형상들(형상 없음 = null)."""

    h_ref: float
    h_min: float | None = None
    h_max: float | None = None
    tri_ref: float
    tri_max: float | None = None
    mismatch: bool


class DoeJigGridNfOut(_Out):
    """v0.24.8 fix(D-0.24.8-JG-26): 형상별 오차 범위 — 기준과 메시가 다른 형상 id 와 그 형상 행에 쓴 noise_floor(= max(기본, noise_floor_mismatch))."""

    id: str
    noise_floor: float


class DoeJigGridOut(_Out):
    """v0.24.8 스터디 격자 지그 요약(esl_jig_grid_map.md §1.5·§6 — result.json jig.grid 값 그대로, 최악값)."""

    cell_mm: float
    n_groups: int
    n_shapes: int
    n_shapes_failed: int
    tie_miss_max: float | None = None
    tie_area_ratio_min: float | None = None
    tie_area_ratio_max: float | None = None
    k_scale_min: float | None = None                        # 스프링 방식이 없으면 null
    k_scale_max: float | None = None
    noise_floor: float | None = None                        # 격자 순위 기본 nf(형상별 = noise_floor_mismatch_applied, solve 대체 순위면 null — 계약 §3)
    noise_floor_mismatch_applied: list[DoeJigGridNfOut] | None = None   # fix JG-26: 메시가 다른 형상의 nf(옛 결과 = null, 같은 메시만 = [])
    load_dF_max: float | None = None
    load_dM_max: float | None = None
    corr_rel_max: float | None = None
    small_frac_max: float | None = None
    frame_shift_max_mm: float | None = None
    sample_outside_max: float | None = None
    warnings: list[str] = []
    mesh: DoeJigGridMeshOut | None = None                   # v0.24.8 fix JG-23 — 옛 결과(이 키 없음) = null
    # v0.25.2 JF(§6.3 — 스냅샷에 tie_force 가 있을 때만 키): 강제 부여를 쓴 형상 수·참고용 형상 수. 없으면 키를 내지 않는다(옛 결과 바이트 불변)
    n_forced_shapes: int | None = None
    n_ref_shapes: int | None = None

    @model_serializer(mode="wrap")
    def _drop_force_absent(self, handler):  # type: ignore[no-untyped-def]
        d = handler(self)
        for k in ("n_forced_shapes", "n_ref_shapes"):
            if isinstance(d, dict) and d.get(k) is None:
                d.pop(k, None)
        return d


class DoeJigMethodOut(_Out):
    """v0.24.6 지그 방식 한 개의 상태(esl_viewer_hv.md §9.2 — 코어 result.json jig.methods{src} 값 그대로, types.ts 와 check:api 대조).
    status = 코어 문자열(ok·poor·fallback·unsupported 등 — 좁히지 않고 통과), 실패 = code·detail."""

    method: str | None = None
    method_name: str | None = None
    tie_dofs: Literal["normal", "translation"] | None = None
    status: str
    code: str | None = None
    detail: str | None = None
    fit_mac_min: float | None = None
    fit_umax_err_max: float | None = None
    warnings: list[str] = []
    limits: list[str] = []
    n_jig: int | None = None
    bc: dict[str, Any] | None = None
    spring: dict[str, Any] | None = None
    grid: DoeJigGridMethodOut | None = None                 # v0.24.8 격자 지그(jig.transfer == "grid" 일 때만, 옛 결과 = null)


class DoeJigOut(_Out):
    """v0.23.0 지그 순위 진단(esl_jig_rank.md §4 고정 필드명 — types.ts DoeJigOut 와 check:api 대조)."""

    status: Literal["ok", "poor", "fallback", "unsupported"]
    code: str | None = None                                 # fallback·unsupported 사유 코드 1개(ok·poor = null)
    region_source: Literal["contact", "mixed", "patch"] | None = None
    n_jig: int
    n_regions: int
    n_contact: int
    n_patch: int
    fit_mac_min: float | None = None                        # 엔트리 최솟값(모드 포함)
    fit_umax_err_max: float | None = None                   # 엔트리 최댓값(모드 포함)
    fit_mac_min_nomodes: float | None = None                # 모드 제외 맞춤(모드 0 = null)
    fit_umax_err_max_nomodes: float | None = None
    cancel_rel_max: float | None = None                     # 정보
    fit_work_eff_min: float | None = None                   # 엔트리 최솟값(JIG_LOAD_CANCEL 판정 값)
    tie_rel_max: float | None = None
    tie_spread: float | None = None                         # D-JIG-19 지그 노드 분포(2번째 주축 표준편차 / 파트 특성 길이)
    n_modes: int = 0                                        # 실제 쓴 모드 수(실패·끔 = 0)
    hz_jig: list[float] = []                                # 지그 구속 고유진동수 Hz(ρ_t 기준), 끔·실패 = []
    hz_321: list[float] | None = None                       # 3-2-1 기준(modes_ref321 거짓·실패 = null)
    hz_ratio: float | None = None                           # hz_jig[0] / hz_321[0]
    # v0.24.6(esl_viewer_hv.md §9.2): 지그 tie 자유도와 방식별 상태 — 코어 값 그대로(옛 결과 = null)
    tie_dofs: Literal["normal", "translation"] | None = None
    methods: dict[str, DoeJigMethodOut] | None = None
    # v0.24.8(esl_jig_grid_map.md §6): 격자 지그 — transfer "grid" = ④·옛 ③ 형상마다 격자 매핑, "base" = 같은 메시 안(옛 결과·base 모드 = null)
    transfer: Literal["base", "grid"] | None = None
    grid: DoeJigGridOut | None = None
    th: DoeJigThOut
    entries: list[DoeJigEntryOut]


class DoeJigDiagRegionOut(_Out):
    """v0.23.3 지그 진단 영역(esl_jig_view.md §5 — types.ts 와 check:api 대조)."""

    id: int
    kind: Literal["contact", "patch"]
    part: int | None = None
    part_title: str | None = None
    n_nodes: int
    area_mm2: float
    center: list[float]


class DoeJigTieGroupOut(_Out):
    """v0.23.3 지그 노드 상대 부품별 요약(esl_jig_view.md §1.6 — 현장 2026-11-18 추가, 보고만)."""

    other_part_id: int | None = None
    other_part_title: str | None = None
    n_nodes: int
    n_clusters: int
    bbox_mm: list[float]
    cluster_dmax_mm: float
    kinds: list[str]


class DoeJigDiagForceOut(_Out):
    region: int
    kind: str
    F: list[float]
    F_mag: float
    F_n: float
    F_t1: float
    F_t2: float
    active: bool


class DoeJigDiagEntryOut(_Out):
    entry_id: str
    label: str
    kk: int
    dirs: dict[str, str]
    mac: float
    umax_err: float
    mac_nomodes: float | None = None
    umax_err_nomodes: float | None = None
    work_eff: float
    tie_rel: float
    tie_rel_groups: list[float] = []
    rot_deg: float
    umax_tgt: float
    umax_fit: float
    err_max: float
    tgt_out_frac: float
    contrib: dict[str, float]
    forces: list[DoeJigDiagForceOut]
    F_region_sum: list[float]
    body: list[float] | None = None
    modes: list[dict[str, Any]]


class DoeJigDiagOut(_Out):
    """v0.23.3 기준 d000 엔트리별 지그 진단(목표 u_tgt·맞춤 u_fit·오차 3D 폴더 + 진단 값)."""

    n_jig: int
    tie_spread: float | None = None
    n_contact: int
    n_patch: int
    regions_from: str | None = None
    regions: list[DoeJigDiagRegionOut]
    tie_groups: list[DoeJigTieGroupOut] = []
    tie_partner_source: Literal["deck", "none", "failed"] | None = None
    entries: list[DoeJigDiagEntryOut]


class DoeRankViewOut(_Out):
    """v0.23.3 하중 정의 탭 1개의 순위 보기(그 지표로 일관된 순위·score·개선율·최악 ESL·민감도 — 다른 쪽 키 없음)."""

    metric: str
    C_ref: float
    baseline: dict[str, Any]
    n_ok: int
    n_skipped: dict[str, int]
    n_failed: dict[str, int]
    ranking: list[dict[str, Any]]
    per_esl_inline: bool
    sensitivity: dict[str, Any] | None = None
    sensitivity_reason: str | None = None
    best_clean: str | None = None
    # v0.25.2 DS(§4.1·§6.3): 참고용 형상 수(> 0 일 때만)·결과 개수 줄([{key, label, n}] — 새 결과만). 없으면 키를 내지 않는다
    n_ref: int | None = None
    counts: list[dict[str, Any]] | None = None

    @model_serializer(mode="wrap")
    def _drop_counts_absent(self, handler):  # type: ignore[no-untyped-def]
        d = handler(self)
        for k in ("n_ref", "counts"):
            if isinstance(d, dict) and d.get(k) is None:
                d.pop(k, None)
        return d


class DoeRankViewsOut(_Out):
    jig: DoeRankViewOut | None = None
    jig_disp: DoeRankViewOut | None = None            # v0.24.4 지그 변위(사이드카 jig_view.json rank_views — #88 응답에서 빠지던 키)
    jig_spring: DoeRankViewOut | None = None          # v0.24.4 지그 스프링
    full: DoeRankViewOut | None = None
    bforce: DoeRankViewOut | None = None              # v0.24.0 경계력 ESL 보기(사이드카 post/bforce_view.json — esl_bforce.md §7)
    fint: DoeRankViewOut | None = None                # v0.24.0 내력 ESL 보기(사이드카 post/fint_view.json — esl_fint.md §7)


class DoeBforceEntryOut(_Out):
    """v0.24.0 엔트리별 경계력 ESL 자료(Case 04_esl/bforce.json 요약 — 데이터 등급·평형·재현)."""

    entry_id: str
    label: str
    grade: str
    mass_source: str | None = None
    source: str | None = None
    eq_force_rel: float | None = None
    eq_moment_rel: float | None = None
    abar_g: float | None = None
    corr_rel: float | None = None
    sign_suspect: bool | None = None                  # CONT 부호 의심(BF_SIGN_SUSPECT — 진단만, 결과 불변). None = 점검 대상 아님(fint 등급)
    recon_mac: float | None = None
    recon_umax_err: float | None = None
    reaction_rel: float | None = None
    limits: list[str] = Field(default_factory=list)
    reason: str | None = None
    # v0.24.0 보완(esl_fint.md §5.1·§4): 소성 진단(Case — 두 출처 공통), 내력 ESL 잔차·공유 노드(경계력 = null)
    plastic_frac: float | None = None
    plastic_max: float | None = None
    res_force_rel: float | None = None
    res_moment_rel: float | None = None
    n_shared: int | None = None
    unbalanced: bool | None = None


class DoeBforceOut(_Out):
    """v0.24.0 노드 힘 출처 블록(경계력·내력 공통 형식 — source): status ok | unavailable(데이터 등급·하중 찾기 사유), 등급 최솟값, 한계 문구."""

    source: str | None = None                         # 출처 키(bforce | fint) — 옛 사이드카 = null(경계력)
    status: str
    code: str | None = None
    reason: str | None = None
    grade_min: str | None = None
    entries: list[DoeBforceEntryOut] = Field(default_factory=list)
    limits: list[str] = Field(default_factory=list)
    limit_text: list[str] = Field(default_factory=list)
    recon_mac_min: float | None = None                # 재현 MAC 경고 기준(설정 bead_doe.bforce.recon_mac_min) — 화면 하드코딩 금지
    n_designs: int = 0
    n_failed: int = 0


class DoeView3dRegenOut(_Out):
    """v0.23.3 3D 다시 만들기: available = 지그 계산된 결과, allowed = 권한(admin ∨ 작성자)·작업 조건, reason = 막힌 이유."""

    available: bool
    allowed: bool
    reason: str | None = None


# 순위 지표 키(코어 RANK_SOURCES.metric 열 + lin·solve·jig·effective 의 값) — v0.24.4 P3 로 jd·js·bf·fi 가 기본 지표가 될 수 있음
RankMetricLit = Literal["lin", "solve", "jig", "jd", "js", "bf", "fi"]


class DoeSceneEntryOut(_Out):
    entry_id: str
    kk: int | str


class DoeSceneSkippedOut(_Out):
    did: str | None = None
    entry_id: str | None = None
    code: str
    text: str


class DoeScenePackOut(_Out):
    c_kind: Literal["fu", "mixed"] | None = None
    designs: dict[str, list[str]]
    skipped: list[DoeSceneSkippedOut] = Field(default_factory=list)
    # 통합 INT-11: 3D 가 표와 다른 씬(사이드카 warnings 의 SCENE_C_MISMATCH·SCENE_PIN_MISMATCH — 색·핀은 근사, 숫자는 표 기준)
    approx: list[DoeSceneSkippedOut] = Field(default_factory=list)


class DoeSceneBudgetOut(_Out):
    max_mb: float
    est_mb: float


class DoeSceneViewOut(_Out):
    """v0.25.1 VL 사이드카 post/scene_view.json 요약(계약 §6) — packs 키 = 순위 보기 키(full·jig·jig_disp·jig_spring·bforce·fint)."""

    entries: list[DoeSceneEntryOut]
    packs: dict[str, DoeScenePackOut]
    budget: DoeSceneBudgetOut | None = None


class DoeSceneAddOut(_Out):
    """v0.25.1 VL [씬 3D 만들기] 가능 여부: ok = 권한·작업 조건·설정 enabled 모두 충족, blocked = 막힌 이유(ok 이면 null)."""

    ok: bool
    blocked: str | None = None


class DoeResultOut(_Out):
    scenario: DoeScenarioLit | None = None          # v0.14.0
    reference_source: Literal["step", "case"] | None = None    # ④ 만
    sensitivity_reason: str | None = None           # ④ COMPARE_NO_PARAMS
    C_ref: float
    baseline: dict[str, Any]
    n_ok: int
    n_skipped: dict[str, int]
    n_failed: dict[str, int]
    # v0.25.2 DS(§4.1·§6.3): 참고용 형상 수(> 0 일 때만)·결과 개수 줄 counts[{key, label, n}](= 코어 rank.count_items — 새 결과만). 없으면 키를 내지 않는다
    n_ref: int | None = None
    counts: list[dict[str, Any]] | None = None
    ranking: list[dict[str, Any]]
    excluded: list[dict[str, Any]] = Field(default_factory=list)
    sensitivity: dict[str, Any] | None = None
    boundary_warnings_n: int
    view3d: list[str]
    best: dict[str, Any] | None = None
    noise_floor: float | None = None
    # v0.10.0 §11.4 ESL별 개선 지표(행: worst_ratio·min_improvement·all_improved·n_improved·n_worsened·
    # geo_mean_improvement·pareto, per_esl_inline 이면 per_esl[{entry_id,label,C,ratio,umax,epsmax}])
    ratio_tol: float | None = None
    per_esl_inline: bool = False
    esl: list[dict[str, Any]] = Field(default_factory=list)
    sort: str = "score"
    warnings: list[dict[str, Any]] = Field(default_factory=list)      # v0.24.9 PU: + LOAD_FOLLOW_SPATIAL{cell_mm, n_pos_vars}·PU_*(PU_PARTIAL·PU_LIN_SKIPPED …) 코어 코드 그대로
    # v0.24.9 PU §2.3: 하중 공간 고정 진단 {mode, cell_mm, dF_max, dM_max, corr_rel_max, small_frac_max, d000_shift_rel} — node 스터디·옛 결과 = null
    load_follow: dict[str, Any] | None = None
    # v0.16.1 select(esl_select_relax.md SR-D-11): {best_clean: 경고 없는 최상위 안 id | null}. ranking 행 warn[] 은 행 dict 안
    summary: dict[str, Any] | None = None
    # v0.20.0 하중 전달 진단 요약(esl_load_transfer.md §5·§13.7, 모든 시나리오): {method, cell_size_mm, support?, region_mode?, alt{method, cell_size_mm}|null,
    # truth, summary[{variant, umax_ratio[min,max], C_ratio[min,max], mac_min, load_corr_min}], rank_alt_same, warnings_n}.
    # 옛 스터디(legacy) = 세 키 모두 null. view3d_ref{entry_id: "d000_e<kk>"}·view3d_esl{did: entry_id} = 3D 비교 좌우 같은 ESL(LT-9)
    load_transfer: dict[str, Any] | None = None
    # v0.20.0 강성 지표(esl_stiffness_metric.md §6): 순위 기준 metric(lin|solve)·lin_form(ritz|taylor) — 옛 스터디 = null(solve).
    # ranking 행(dict) += score_solve·imbalance_max·rho_min·rho_max·umax_def, per_esl 행 += C_lin·C_ritz·rho·imbalance_rel·umax_def·ts_err?
    # (새 스냅샷만), 경고 SM_LIN_RANGE·SM_IMBALANCE — 모두 코어가 쓴 대로 통과
    metric: RankMetricLit | None = None
    # v0.24.4 P3(esl_jig_case.md §9): 스터디 load_source 를 고른 새 스냅샷만 — 고른 출처 키·그 출처가 없을 때의 기본 지표(없으면 null)
    load_source: str | None = None
    metric_default: RankMetricLit | None = None
    lin_form: Literal["ritz", "taylor"] | None = None
    # 이 스터디 스냅샷 {metric, lin_form, lin_valid, imbalance_warn}(경고 문턱 SM_LIN_RANGE·SM_IMBALANCE 를 화면이 상수 대신 사용), 옛 스터디 null
    rank: dict[str, Any] | None = None
    # 결정 A(2026-11-13): 순위에 실제로 쓴 지표(lin = 같은 메시 1차 강성 지표 | solve) — 다른 메시 비교(옛 ③·④)는 solve·cross_mesh true
    # (경고 SM_CROSS_MESH, 정밀도 낮음). rank{…} 에도 같은 두 키. 옛 스터디 = null
    metric_effective: RankMetricLit | None = None
    cross_mesh: bool | None = None
    C_ref_solve: float | None = None         # 재풀이 C 기준값(보조 열). ranking 행 += C_solve{entry_id: C}, n_failed.sm = 지표 계산 실패 수
    # v0.23.0 지그 순위(esl_jig_rank.md §4): 지그 블록(옛 스터디·지그 블록 없는 스냅샷 = null). ranking 행(dict) += score_jig·umax_jig·C_jig{},
    # per_esl 행 += C_jig·umax_jig, n_failed.jig = 지그 재풀이 실패 수 — 코어가 쓴 대로 통과
    jig: "DoeJigOut | None" = None
    view3d_ref: dict[str, str] | None = None
    view3d_esl: dict[str, str] | None = None
    # v0.23.2 지그 3D(esl_v0232_fixes.md §4): 지그 응답 변위장 view3d 폴더 {did: "<did>_jig"}·{did: entry_id}·{entry_id: "d000_jig_e<kk>"}
    # (지그 계산된 새 결과만 — 없으면 null). jig_on_clone = 지그 블록 없는(또는 옛 ④·옛 ③ unsupported 블록) 결과에서 "복제하면 지그 계산" 여부(그 밖 블록 있으면 null)
    view3d_jig: dict[str, str] | None = None
    view3d_jig_esl: dict[str, str] | None = None
    view3d_jig_ref: dict[str, str] | None = None
    jig_on_clone: bool | None = None
    # v0.24.6(esl_viewer_hv.md §8.3): 지그 변위·스프링 3D(사이드카 post/jig_view.json 병합 — 백엔드 거울 표 RANK_V3D = 코어 RANK_SOURCES 열 v3d,
    # 폴더 꼬리표 jd·js). 없으면 null
    view3d_jd: dict[str, str] | None = None
    view3d_jd_esl: dict[str, str] | None = None
    view3d_jd_ref: dict[str, str] | None = None
    view3d_js: dict[str, str] | None = None
    view3d_js_esl: dict[str, str] | None = None
    view3d_js_ref: dict[str, str] | None = None
    # v0.24.5 #88 후속: 이 스터디 모드의 계획 표 열 sm_jig(base = 같은 메시 안 지그 계산 | none = 이 모드는 지그 ESL 을 계산하지 않음 —
    # 화면 지그 탭 사유를 모드 이름 대신 이 값으로 고름). v0.24.8: grid = ④·옛 ③ 형상마다 Case 지그를 격자 매핑(jig_kind). 모르는 조합 = null
    jig_plan: Literal["base", "grid", "none"] | None = None
    # v0.23.3(esl_jig_view.md §5): 지그 진단 3D 요약·하중 정의 탭 보기·3D 다시 만들기 가능 여부(사이드카 post/jig_view.json — 없으면 null)
    jig_diag: "DoeJigDiagOut | None" = None
    rank_views: "DoeRankViewsOut | None" = None
    view3d_regen: "DoeView3dRegenOut | None" = None
    # v0.24.0 경계력 ESL(esl_bforce.md §7 — 사이드카 post/bforce_view.json, 없으면 null): 블록·3D(안 응답 {did: "<did>_bf"}·{did: entry}·
    # {entry: "d000_bf_e<kk>"})·추가 계산(bforce_add: available = 계획 열 bf base 이면 항상, allowed = 권한·작업 조건 — 막힌 이유는 reason)
    bforce: "DoeBforceOut | None" = None
    view3d_bf: dict[str, str] | None = None
    view3d_bf_esl: dict[str, str] | None = None
    view3d_bf_ref: dict[str, str] | None = None
    bforce_add: "DoeView3dRegenOut | None" = None
    # v0.24.0 보완 내력 ESL(esl_fint.md §7 — 사이드카 post/fint_view.json): 블록(같은 형식)·3D <did>_fi·d000_fi_e<kk>·추가 계산
    fint: "DoeBforceOut | None" = None
    view3d_fi: dict[str, str] | None = None
    view3d_fi_esl: dict[str, str] | None = None
    view3d_fi_ref: dict[str, str] | None = None
    fint_add: "DoeView3dRegenOut | None" = None
    # v0.24.0 평가 영역 요약(새 스냅샷만 — esl_fint.md §6.2): {mode, free_edge_mm, boxes, n_nodes, n_total}
    eval_region: dict[str, Any] | None = None
    # v0.24.1(esl_view3d_sources.md §5.2): 자료 만들기 가능 출처 {jig|bforce|fint: 가능·허용·사유} — 백엔드 표 SOURCE_ADD 한 루프
    # (조건을 만족하는 행만, 없으면 null). 옛 키 view3d_regen·bforce_add·fint_add 는 같은 값 거울. 노드 힘 출처 재현 진단 폴더
    # {entry: "d000_<pe>_e<kk>"}(사이드카에 있을 때만 — 그 폴더의 recon.json·recon.bin)
    source_add: "dict[str, DoeView3dRegenOut] | None" = None
    # v0.25.1 VL(esl_view3d_scene_legend.md §6): 씬 묶음 사이드카 요약(없음·깨짐 = null)·[씬 3D 만들기] 가능 여부
    scene_view: "DoeSceneViewOut | None" = None
    scene_add: "DoeSceneAddOut | None" = None
    view3d_bf_recon: dict[str, str] | None = None
    view3d_fi_recon: dict[str, str] | None = None

    @model_serializer(mode="wrap")
    def _drop_v0252_absent(self, handler):  # type: ignore[no-untyped-def]
        """v0.25.2: n_ref·counts 가 없으면 키를 내지 않는다(옛 결과 응답 바이트 불변)."""
        d = handler(self)
        for k in ("n_ref", "counts"):
            if isinstance(d, dict) and d.get(k) is None:
                d.pop(k, None)
        return d


class DoePerEslDesign(_Out):
    id: str
    name: str | None = None                         # v0.14.0 ④ 형상 이름
    per_esl: list[dict[str, Any]]


class DoePerEslOut(_Out):
    esl: list[dict[str, Any]]
    ratio_tol: float | None = None
    designs: list[DoePerEslDesign]


class DoeFileOut(_Out):
    rel: str
    size: int = 0
    downloadable: bool = True


# ---------------------------------------------------------------- v0.15.0 비드 직접 선택(계약 esl_bead_select.md §4·§9)
# 구조(형식·길이)만 여기서 본다. 의미 검사(구간 정렬·겹침·없는 요소·빈 단·단 번호·묶음·id/이름 규칙·크기)는 코어
# esl.doe.bead_select.normalize 가 한 곳에서(422 SELECT_*·413 SELECT_TOO_LARGE).
SelectRanges = list[list[int]]                       # [[first, last], …] 요소 ID 닫힌 구간


class SelectElemSet(_Req):
    q: SelectRanges = Field(default_factory=list, max_length=1_000_000)     # 4각(/SHELL)
    t: SelectRanges = Field(default_factory=list, max_length=1_000_000)     # 3각(/SH3N)


class SelectTierIn(_Req):
    k: int
    floor: SelectElemSet


class SelectSlopeIn(_Req):
    mode: Literal["auto", "edited"] = "auto"
    add: SelectElemSet = Field(default_factory=SelectElemSet)
    remove: SelectElemSet = Field(default_factory=SelectElemSet)


class SelectBeadIn(_Req):
    id: str = Field(max_length=16)                   # ^b[1-9][0-9]?$ (코어 검사 — SELECT_BEAD_ID_INVALID)
    name: str | None = Field(default=None, max_length=256)   # 1..32, 제어문자 금지(코어 — SELECT_NAME_INVALID), 기본 "B<n>"
    tiers: list[SelectTierIn] = Field(max_length=64)
    slope: SelectSlopeIn = Field(default_factory=SelectSlopeIn)
    blend_mm: Literal["auto"] | float = "auto"
    floor_follow: Literal[0, 1] | None = None        # 생략 = bead_doe.select.width.floor_follow
    links: list[list[int]] = Field(default_factory=list, max_length=64)
    # v0.16.1 '체결 구멍 둘레 고정'(esl_select_relax.md SR-D-9): 1 = 고정 노드 둘레 링 제자리 + 블렌딩(보스). 생략·0 = 끔.
    # 형식 오류(bool·0/1 밖) = 422 SELECT_HOLD_INVALID(main 의 검증 오류 코드 표)
    hold_fixed: Literal[0, 1] | None = None

    @field_validator("hold_fixed", mode="before")
    @classmethod
    def _hold_not_bool(cls, v: Any) -> Any:
        if isinstance(v, bool):                      # Literal[0, 1] 은 True == 1 을 받으므로 bool 은 따로 거부(코어 규칙과 같게)
            raise ValueError("hold_fixed 는 0 또는 1(정수)")
        return v


class SelectionIn(_Req):
    schema_version: Literal[1] = 1
    feature_angle_deg: float | None = None           # 기록용(확장은 브라우저), 생략 = 설정 기본
    beads: list[SelectBeadIn] = Field(max_length=100)
    fixed_user: SelectElemSet = Field(default_factory=SelectElemSet)
    exclude: SelectElemSet = Field(default_factory=SelectElemSet)   # v0.16.1: 사면 자동·섬 판정에서 뺄 요소(SR-D-15)


# ---------------------------------------------------------------- v0.17.0 선택 schema 2(계약 esl_beadgraph.md §5.1 BG-D-35~38)
# 구조(형식·길이)만 여기서 본다. 의미 검사(앵커 해석·묶음 연결·tie 공칭·편집 유효성·요소 겹침)는 코어 esl.doe.bead_graph
# (422 BG_*·SELECT_OVERLAP). schema 1 은 위 SelectionIn 그대로(본문·dump·sha 바이트 불변).
_ANCHOR = Field(ge=0, le=2 ** 31 - 1)


def _no_bool(v: Any, what: str) -> Any:
    if isinstance(v, bool):                          # Literal[0, 1]·int 는 True 를 받으므로 bool 은 따로 거부
        raise ValueError(f"{what} 는 정수")
    return v


class GraphAnchorRef(_Req):
    anchor: int = _ANCHOR

    @field_validator("anchor", mode="before")
    @classmethod
    def _a(cls, v: Any) -> Any:
        return _no_bool(v, "anchor")


class GraphSegRef(_Req):
    """비드 구성 = 세그먼트 앵커 {anchor} 또는 네트워크 묶기 {network: 앵커}(BG-D-17·18) — 정확히 하나."""

    anchor: int | None = Field(default=None, ge=0, le=2 ** 31 - 1)
    network: int | None = Field(default=None, ge=0, le=2 ** 31 - 1)

    @field_validator("anchor", "network", mode="before")
    @classmethod
    def _a(cls, v: Any) -> Any:
        return _no_bool(v, "anchor")

    @model_validator(mode="after")
    def _one(self) -> "GraphSegRef":
        if (self.anchor is None) == (self.network is None):
            raise ValueError("segs 항목은 {anchor} 또는 {network} 중 하나")
        return self


class GraphToggleIn(_Req):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    anchor: int = _ANCHOR
    as_: Literal["bead", "island"] = Field(alias="as")


class GraphSplitIn(_Req):
    anchor: int = _ANCHOR
    at: list[float] = Field(min_length=2, max_length=2)       # 평면 좌표 [x, y](mm)

    @field_validator("at")
    @classmethod
    def _finite(cls, v: list[float]) -> list[float]:
        if any(x != x or x in (float("inf"), float("-inf")) for x in v):
            raise ValueError("at 은 유한한 수")
        return v


class GraphEditsIn(_Req):
    """BG-D-37 편집: 적용 순서 toggle → merge → split(코어 beadgraph.apply_edits)."""

    toggle: list[GraphToggleIn] = Field(default_factory=list, max_length=10000)
    merge: list[Annotated[list[GraphAnchorRef], Field(min_length=2, max_length=1000)]] = Field(default_factory=list,
                                                                                             max_length=10000)
    split: list[GraphSplitIn] = Field(default_factory=list, max_length=10000)


class GraphRefIn(_Req):
    """선택이 기준으로 삼은 분류 결과 — sha256 = prep/select/graph.json 바이트 sha(다르면 409 BG_GRAPH_STALE, BG-D-38)."""

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    rules: int = Field(ge=0, le=1_000_000)
    edits: GraphEditsIn = Field(default_factory=GraphEditsIn)


class SelectGraphBeadIn(_Req):
    """src graph 비드(BG-D-17) = 세그먼트 앵커 묶음 → 변수 D(·W). vars 생략 = 가능한 것 전부, hold_fixed 생략 = 1(BG-D-28)."""

    id: str = Field(max_length=16)
    name: str | None = Field(default=None, max_length=256)
    src: Literal["graph"]
    segs: list[GraphSegRef] = Field(min_length=1, max_length=1000)
    vars: list[Literal["D", "W"]] | None = Field(default=None, min_length=1, max_length=2)
    hold_fixed: Literal[0, 1] | None = None

    @field_validator("hold_fixed", mode="before")
    @classmethod
    def _hold_not_bool(cls, v: Any) -> Any:
        if isinstance(v, bool):
            raise ValueError("hold_fixed 는 0 또는 1(정수)")
        return v

    @field_validator("vars")
    @classmethod
    def _uniq(cls, v: list[str] | None) -> list[str] | None:
        if v is not None and len(set(v)) != len(v):
            raise ValueError("vars 중복")
        return v


class SelectElemsBeadIn(SelectBeadIn):
    """src elems 비드 = schema 1 비드 본문 그대로(BG-D-36 — v0.16.2 derive 경로, 섬 상한만 그래프 값)."""

    src: Literal["elems"]


SelectBeadV2 = Annotated[Union[SelectGraphBeadIn, SelectElemsBeadIn], Field(discriminator="src")]


_VB_NUM = Field(allow_inf_nan=False)


class VirtualBeadIn(_Req):
    """v0.25.0 VB(esl_virtual_bead.md §2.1·§19.9) 추가 비드 1개 — 평판 위 선분 + 단면. 형식은 (a) p0·p1 | (b) p0·length·angle_deg 중 하나(둘 다·
    섞임 = 코어 422 VB_INPUT_INVALID), 범위·기본값·정규화·r_cap 은 코어 ``normalize_v2``(여기는 모양만). **side 키 없음**(개정 3 — 주면 422,
    방향은 자동 + ``flip``). flip false·None, 생략 = 코어에 넘기지 않음(자동 방향). r 생략 = 요소 크기 기본(``r_default_h_mult``), 준 값은
    0 도 그대로(각진 모서리)."""

    id: str = Field(max_length=16)                                      # ^a[1-9]$ 고유(코어)
    name: str | None = Field(default=None, max_length=256)             # 1..32, 제어문자 금지(코어)
    p0: list[Annotated[float, _VB_NUM]] = Field(min_length=3, max_length=3)
    p1: list[Annotated[float, _VB_NUM]] | None = Field(default=None, min_length=3, max_length=3)
    length: float | None = Field(default=None, allow_inf_nan=False)
    angle_deg: float | None = Field(default=None, allow_inf_nan=False)
    w_top: float = Field(allow_inf_nan=False)
    theta_deg: float | None = Field(default=None, allow_inf_nan=False)
    d_max: float = Field(allow_inf_nan=False)
    flip: StrictBool | None = None
    end: Literal["round", "square"] | None = None
    r: float | None = Field(default=None, allow_inf_nan=False)


class SelectionInV2(_Req):
    """v0.17.0 SelectionIn schema 2(BG-D-36). graph 생략 = 분류 결과 없음(GRAPH_FAILED — elems 비드만)."""

    schema_version: Literal[2]
    feature_angle_deg: float | None = None
    graph: GraphRefIn | None = None
    beads: list[SelectBeadV2] = Field(max_length=100)
    ties: list[Annotated[list[str], Field(min_length=2, max_length=100)]] = Field(default_factory=list, max_length=100)
    fixed_user: SelectElemSet = Field(default_factory=SelectElemSet)
    exclude: SelectElemSet = Field(default_factory=SelectElemSet)
    # v0.25.0 VB §2.1: 추가 비드(빈 목록 = 코어에 넘기지 않음 — 옛 선택 sha 불변). 선택 규칙 = len(beads) + len(virtual_beads) ≥ 1(코어)
    virtual_beads: list[VirtualBeadIn] = Field(default_factory=list, max_length=9)


def _selection_tag(v: Any) -> str:
    sv = v.get("schema_version") if isinstance(v, dict) else getattr(v, "schema_version", None)
    return "2" if sv == 2 and not isinstance(sv, bool) else "1"


# schema_version 2 → SelectionInV2, 그 밖(생략·1·잘못된 값) → schema 1 모델(오류도 v0.16.2 와 같음)
SelectionAny = Annotated[Union[Annotated[SelectionIn, Tag("1")], Annotated[SelectionInV2, Tag("2")]],
                         Discriminator(_selection_tag)]


class DoeSelectDeriveIn(_Req):
    selection: SelectionAny
    bead: str | None = Field(default=None, max_length=16)    # 주면 그 비드만 다시 계산


class DoeSelectionPutIn(_Req):
    version: int = Field(ge=1)
    selection: SelectionAny


class SelectionDerived(_Out):
    rev: int | None = None                           # derive 응답은 null(저장 안 함)
    sha256: str
    mesh_sha256: str | None = None
    beads: list[dict[str, Any]]
    fixed: dict[str, Any]
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    slope_suggested: dict[str, Any] | None = None    # derive 응답만 {bead id: ElemSet}
    # v0.16.1(esl_select_relax.md §4.2): 계산 규칙 판(없음 = v0.16.0), derive 응답만 섬 표시용 {bead id: ElemSet}(SR-D-14).
    # 비드별 islands·holes·inner_loops_n·hold_fixed·hold 는 beads[] dict 안
    algo: int | None = None
    islands_suggested: dict[str, Any] | None = None
    # v0.17.0(esl_beadgraph.md §6.1): schema 2 — graph{sha256, graph_algo, edits_applied, segments, junction_zones, beads, sym_pairs}
    graph: dict[str, Any] | None = None
    graph_algo: int | None = None
    # v0.25.0 VB §8·§19.7(가상 비드 있을 때만 값): virtual_beads[{id, name, p0, p0_resolved(INT-8 — 판 평면 위 시작점), p1_resolved, len_mm, angle_deg, side_resolved("+"|"-" — 적용 방향),
    # ok, reasons[{code, text}], warnings[{code, level, text, …}], h, n_wall, n_top, r_resolved, r_source("default"|"user"), host("base"|"area"|"plateau"),
    # host_floor, stretch_max?, n_fp?, n_elems_fp?, outline_ab?, preview?{idx, vec, g, c}}], vb_frame{origin, e_xi, e_eta, n_h}
    virtual_beads: list[dict[str, Any]] | None = None
    vb_frame: dict[str, Any] | None = None

    @model_serializer(mode="wrap")
    def _drop_vb_absent(self, handler):  # type: ignore[no-untyped-def]
        """가상 비드가 없으면 두 키를 내지 않는다(옛 derive 응답 바이트 불변 — §7.3 "derive 응답 동일")."""
        d = handler(self)
        for k in ("virtual_beads", "vb_frame"):
            if isinstance(d, dict) and d.get(k) is None:
                d.pop(k, None)
        return d


class DoeSelectAutoOut(_Out):
    """v0.16.2 GET …/select/auto(esl_bead_auto.md §3.3): 자동 탐지 seed = SelectionIn schema 1 + 정규화 sha(수동 저장과 같은 식),
    map[{bead, paicad_id, n_floor}], warnings(AUTO_* 코드), paicad_version."""

    selection: dict[str, Any]
    sha256: str | None = None
    map: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    paicad_version: str | None = None
    # v0.17.0(esl_beadgraph.md BG-D-42·§6.1): schema 2 스터디 = source "graph"(메시 분류기 seed), hints = paicad flanks 비교(있으면)
    # v0.18.0(esl_step_graph.md SG-D-16): select_base step manual seed = "fixed_transfer"(빈 비드 + 이전 고정 fixed_user)
    source: Literal["paicad", "graph", "fixed_transfer"] | None = None
    hints: list[dict[str, Any]] = Field(default_factory=list)


class DoeSelectGraphOut(_Out):
    """v0.17.0 GET …/select/graph(esl_beadgraph.md §6.1): 분류 결과 beadgraph/1(편집 적용 전), sha256 = graph.json 바이트 sha."""

    graph: dict[str, Any]
    sha256: str
    edits_applied: dict[str, Any] | None = None
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    beadgraph_version: str | None = None
    rules: int | None = None
    morph_rules: int | None = None


class DoeSelectionOut(_Out):
    rev: int
    sha256: str
    input: dict[str, Any]
    derived: dict[str, Any]
    updated_by_name: str
    updated_at: str


# ---------------------------------------------------------------- v0.11.0 SCX 릴레이(계약 esl_scx_relay.md §7.1) — 기능 A
class ScxAvail(_Out):
    enabled: bool
    reason_code: str | None = None
    reason: str | None = None


class ScxRootOut(_Out):
    key: str
    label: str


class ScxRelayOut(_Out):
    reachable: bool
    drive_state: str | None = None
    queue_paused: bool = False
    writes_active: bool = False
    job_api: bool = False
    max_download_bytes: int | None = None
    checked_at: datetime | None = None


class ScxAdaptersOut(_Out):
    version: str | None = None
    commit: str | None = None


class ScxStatusOut(_Out):
    fetch: ScxAvail
    verify: ScxAvail
    roots: list[ScxRootOut]
    relay: ScxRelayOut
    adapters: ScxAdaptersOut


class ScxEntryOut(_Out):
    name: str
    kind: Literal["dir", "file"]
    size: int | None = None
    modified_at: str | None = None
    hint: Literal["rad", "engine", "h3d", "include", "state"] | None = None


class ScxBrowseOut(_Out):
    root: str
    path: str = Field(description="루트 기준 상대 경로('' = 루트)")
    display: str = Field(description="표시 전용 전체 경로(home_display 기준)")
    entries: list[ScxEntryOut]
    total: int
    truncated: bool


class ScxFetchIn(_Req):
    project_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=64)
    root: str = Field(min_length=1, max_length=32)
    rad_rel: str = Field(min_length=1, max_length=1024, description="루트 기준 rad(starter) 경로")
    h3d_rel: str = Field(min_length=1, max_length=1024, description="루트 기준 h3d 경로(필수)")


class ScxFetchOut(_Out):
    upload_id: str
    job_id: str


# ---------------------------------------------------------------- v0.12.0 Radioss 검증 낙하(계약 esl_scx_relay.md §7.1) — 기능 B
class VerifyHpcIn(_Req):
    version: str | None = Field(default=None, pattern=r"^[0-9A-Za-z][0-9A-Za-z._\- ]{0,31}$",
                                description="Radioss 버전(비우면 hpc.scx.version)")
    ncpu: int | None = Field(default=None, ge=1, le=4096)


class VerifyDropIn(_Req):
    bead_doe_id: str = Field(min_length=1, max_length=64)
    design_id: str = Field(min_length=1, max_length=64)
    mode: Literal["worst", "all"] = Field(description="worst = 가장 나쁜 씬 N개(r 큰 순), all = 스터디에서 고른 ESL 전부")
    n: int | None = Field(default=None, ge=1, le=1000, description="worst 일 때 N(기본 verify_drop.default_worst_n)")
    title: str | None = Field(default=None, max_length=200)
    hpc: VerifyHpcIn | None = None


class VerifySceneOut(_Out):
    entry_id: str
    case_id: str
    case_title: str
    label: str | None = None
    r_c: float | None = None
    r_umax: float | None = None
    r_epsmax: float | None = None


class VerifyExcludedOut(_Out):
    entry_id: str | None = None
    case_id: str | None = None
    case_title: str | None = None
    code: str
    reason: str


class VerifyDesignOut(_Out):
    id: str
    rank: int


class VerifyHpcDefaultOut(_Out):
    version: str | None = None
    ncpu: int | None = None


class VerifyPlanOut(_Out):
    design_id: str
    mode: Literal["worst", "all"]
    scenes: list[VerifySceneOut]
    excluded: list[VerifyExcludedOut]
    n_submit: int
    est_hours: float = Field(description="씬당 예상 시간(같은 프로젝트 완료 검증 중앙값, 없으면 verify_drop.est_hours_per_scene)")
    max_scenes: int
    default_worst_n: int
    default_n: int = Field(description="= default_worst_n(설정 verify_drop.default_worst_n)")
    designs: list[VerifyDesignOut] = Field(description="검증 가능한 안(best/ 남은 순위 1~keep_files_top)")
    hpc: dict[str, Any] = Field(description="Radioss 기본값 {version, ncpu}(설정 hpc.scx)")
    hpc_default: VerifyHpcDefaultOut


class VerifyCompareRow(_Out):
    key: str
    label: str
    orig: float | None = None
    verify: float | None = None
    ratio: float | None = None
    predicted: float | None = None
    verdict: Literal["better", "worse", "same"]
    agree: bool | None = None


class VerifyCompare(_Out):
    rows: list[VerifyCompareRow]
    hot: dict[str, Any]
    warnings: list[str] = []
    tstar: dict[str, Any]
    # v0.12.1(esl_strain_fallback.md §5): 양쪽 변형률 source(다르면 warnings 에 VD_STRAIN_SOURCE_MISMATCH). null = max_strain
    strain_source: Literal["max_strain", "plastic_strain", "strain_tensor", "max_stress"] | None = Field(default=None, description="= vd_strain_source")
    orig_strain_source: Literal["max_strain", "plastic_strain", "strain_tensor", "max_stress"] | None = None
    vd_strain_source: Literal["max_strain", "plastic_strain", "strain_tensor", "max_stress"] | None = None


class VerifySubmissionOut(_Out):
    request_id: str
    state: str
    attempt: int
    error_code: str | None = None
    error_message: str | None = None


class VerifyDropOut(_Out):
    id: str
    batch_id: str
    project_id: str
    bead_doe_id: str
    design_id: str
    case_id: str
    case_title: str | None = None
    entry_id: str
    title: str | None = None
    phase: str = Field(description="PREP·STAGING·SUBMITTED·RUNNING·FETCHED·POST·DONE·FAILED·CANCELED")
    version: int
    drive_dir_display: str | None = None
    scx_job_id: str | None = None
    scx_status: str | None = None
    submission: VerifySubmissionOut | None = None
    files_n: int = 0
    files_bytes: int = 0
    predicted: dict[str, Any] | None = None
    result: VerifyCompare | None = None
    job_ids: list[str]
    job: JobOut | None = Field(default=None, description="최근 작업(VERIFY_DROP 또는 VERIFY_POST)")
    created_by_name: str
    created_at: datetime
    updated_at: datetime


class VerifyDropCreateOut(_Out):
    batch_id: str
    drops: list[VerifyDropOut]
    excluded: list[VerifyExcludedOut]


class VerifyResolveIn(_Req):
    version: int = Field(ge=1)
    action: Literal["attach", "link", "abandon"] = Field(description="attach(= link) = SCX 잡 ID 연결, abandon = 포기")
    scx_job_id: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("action")
    @classmethod
    def _norm_action(cls, v: str) -> str:
        return "attach" if v == "link" else v


# ---------------------------------------------------------------- v0.19.0 목록 항목 삭제(계약 esl_item_delete.md §1 — 필드명은 types.ts 와 고정 접점)
class DeleteKind(str, Enum):      # components.schemas.DeleteKind (check:api 가 이름으로 대조)
    DOE = "DOE"
    OPT = "OPT"
    ANALYSIS = "ANALYSIS"
    COMPARE = "COMPARE"


class DeleteBlockOut(_Out):
    code: str
    message: str
    job_id: str | None = None
    job_type: str | None = None
    state: str | None = None
    verify_drop_id: str | None = None


class DeleteFolderOut(_Out):
    rel: str
    exists: bool


class DeleteCheckOut(_Out):
    kind: DeleteKind
    id: str
    title: str
    can_delete: bool
    blocked: list[DeleteBlockOut]
    n_jobs: int
    n_verify_drops: int
    n_opt_unlinked: int
    folders: list[DeleteFolderOut]


class DeleteOut(_Out):
    deleted: bool
    kind: DeleteKind
    id: str
    purge: Literal["PENDING", "ABSENT"]
    deletion_id: str
    n_jobs: int
    n_verify_drops: int
    n_opt_unlinked: int
