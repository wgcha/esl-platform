// 백엔드 실제 API 타입. 기준: docs/contracts/openapi_p1b.json(components.schemas) — 인터페이스 이름 = 스키마 이름.
// `npm run check:api`(scripts/check-api.mjs)가 스키마 키·필수·null 허용을 이 파일과 대조한다.
// 스키마가 자유 형식(object)인 응답(/tstar, /preview, /paths/inspect, extract_summary 등)은 백엔드 서비스 코드
// (backend/esl_platform/api/services, core/core_outputs.py, worker/esl_worker/register.py) 기준으로 옮겼다.

// ---------------------------------------------------------------- 오류
/** 오류 본문 {detail:{code,message,...}}. 413 ARTIFACT_TOO_LARGE 는 rel·path·size·limit 를 더 준다. */
export interface ApiErrorDetail {
  code: string;
  message: string;
  missing?: string[];
  candidates?: number[];
  rel?: string;
  path?: string;
  size?: number;
  limit?: number;
  [k: string]: unknown;
}

export interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
  input?: unknown;
  ctx?: Record<string, unknown>;
}

export interface HTTPValidationError {
  detail?: ValidationError[];
}

// ---------------------------------------------------------------- 사용자·프로젝트·상태
export type Role = "general" | "power" | "admin";

export interface Me {
  user_id: string;
  username: string;
  display_name: string;
  is_global_admin: boolean;
  roles: Record<string, string>; // project_id → 역할(Role)
}

export interface Project {
  id: string;
  name: string;
  product_name: string | null;
}

export interface Health {
  status: string;
  version: string;
}

/** 설정 검증 오류 1건(키 경로 + 메시지) */
export interface ConfigIssue {
  key: string;
  message: string;
}
export interface ConfigStatus {
  ok: boolean;
  errors: ConfigIssue[];
}
export interface WorkerStatus {
  online: boolean;
  last_seen_at?: string | null;
  limiter?: string | null;
}
/** 코어 solver.backend 해석값(= ShellModel.stats.backend)과 사용 가능 백엔드(iterative 포함) */
export interface ToolsStatus {
  solver_backend: string;
  solver_backends_available: string[];
}
export interface StatusOut {
  config: ConfigStatus;
  worker: WorkerStatus;
  tools: ToolsStatus;
  version: string;
  core_version: string;
}
export type SystemStatus = StatusOut;

// ---------------------------------------------------------------- Case
export type StageStateName = "none" | "running" | "done" | "stale" | "failed";
export type StageNo = 1 | 2 | 3 | 4 | 5 | 6;
/** openapi StageState = 단계 상태 객체 */
export interface StageState {
  state: StageStateName;
  job_id?: string | null;
  /** v0.10.0(esl_menu_restructure.md §5.4): 상태 사유(예: SUPPORT_AUTO_BLOCKED·TSTAR_NOT_CONFIRMED) */
  reason?: StageReason | null;
}
export interface StageReason {
  code: string;
  message: string;
}
/** v0.10.0 §5.4: 화면 4단계 상태(①입력 ②t*·지지점 ③ESL ④검증). stage_status("1".."6")는 하위 호환(deprecated) */
export interface StepStatus {
  input: StageState;
  tstar: StageState;
  esl: StageState;
  validate: StageState;
}
export type StepKey = keyof StepStatus;

/** v0.10.0 §5.2: 자동 3-2-1 지지 품질 검사 */
export interface SupportChecks {
  area_ratio: number | null;
  min_dist_rel: number | null;
  cond_ratio: number | null;
}
export interface SupportProblem {
  code: string;
  message: string;
  value?: number | null;
  limit?: number | null;
}
/** cases.tstar.support_auto(§5.1): OK = 자동 저장, BLOCKED = 검사 실패(지지 없음), KEPT = 기존 지지 유지, MANUAL = 고급 칸 수동 지정 */
export interface SupportAuto {
  status: "OK" | "BLOCKED" | "KEPT" | "MANUAL";
  mode?: "pca4" | "pca8" | null;
  source?: "auto" | "user" | null;
  checks?: SupportChecks | null;
  problems?: SupportProblem[] | null;
  rule_version?: number | null;
}
export type StageStatus = StageState;

export type Metric = "max_strain" | "plastic_strain";
/** v0.12.1 h3d 변형률 결과 대체(esl_strain_fallback.md §1·§7): 실제 쓴 변형률 source. 없음(null) = max_strain(옛 자료) */
export type StrainSource = "max_strain" | "plastic_strain" | "strain_tensor" | "max_stress";

/** cases.tstar */
export interface TStar {
  metric: Metric;
  frame_index: number;
  time: number;
  elem_id: number;
  value: number;
  source: "auto" | "user";
  /** v0.10.0 §5.1: t* 확정 때 함께 한 자동 3-2-1 결과(추출 재등록 시 사라짐) */
  support_auto?: SupportAuto | null;
  /** v0.13.0 일괄 실행이 자동 확정했으면 {by:"run_all", run_all_id, user_id}(esl_run_all.md §4.2) */
  confirmed?: TStarConfirmed | null;
  /** v0.25.2 §6.1: 후보 밖 프레임을 직접 고른 t* 일 때만(없으면 자동 후보 선택) */
  manual?: TStarManual | null;
}
/** v0.25.2 §2.3·§6.1 — 직접 고른 t* 의 자동 대비 값. rel = 자동 t* 보다 앞·같음·뒤 */
export interface TStarManual {
  auto_frame: number;
  auto_time: number;
  auto_value: number;
  ratio: number | null;
  rel: "before" | "at" | "after";
  in_D: boolean;
  have: boolean;
}
export interface TStarConfirmed {
  by: string;
  run_all_id?: string | null;
  user_id?: string | null;
}

export interface MaterialSummary {
  id: number;
  law: string;
  E: number | null;
  nu: number | null;
  rho?: number | null;
  source: string;
}

/** cases.extract_summary (worker register_extract) */
export interface ExtractSummary {
  job_id: string;
  requested_part_title: string;
  part_id: number | null;
  part_title: string | null;
  units_label: string | null;
  n_nodes: number;
  n_elems: number;
  n_quad: number | null;
  n_tria: number | null;
  n_frames: number;
  mats: MaterialSummary[];
  /** 변위가 추출된 후보 프레임 D */
  disp_frames: number[];
  metrics: Metric[];
  warnings: string[];
  /** v0.8.0 누적 낙하 씬(rad 가 이전 런 상태 파일 .str/.sta 를 include)일 때만 — 계약 esl_cumulative_input.md §8·§13 */
  cumulative?: CumulativeSummary;
  /** v0.12.1 esl_strain_fallback.md §5·§7 */
  strain_source?: StrainSource | null;
}

export type CumulativeMode = "cumulative" | "incremental" | "trivial";
export interface CumulativeDiagnosis {
  mode: CumulativeMode;
  detected: CumulativeMode | "ambiguous";
  r0: number | null;
  mono: number | null;
  n_S: number;
  forced: boolean;
}
export interface CumulativeThickness {
  source: "state" | "rad";
  k_l_source?: "state" | "prop" | "rad";
  n_elems: number;
  n_state: number;
  t0: number | number[] | null;
  ratio: { min: number; p01: number; mean: number; p99: number; max: number } | null;
  n_changed: number | null;
  max_thinning_pct: number | null;
  elem_max_thinning: number | null;
}
export interface CumulativeSummary {
  enabled: boolean;
  files: { name: string; kinds: ("geometry" | "initial")[]; runname: string | null; size: number | null }[];
  epsp_mode: CumulativeMode;
  eq_mode: CumulativeMode;
  /** 이전 소성 요소값 집계(mid_mean·mid_max·max·mean) */
  agg: string;
  n_prev_elems: number;
  prev_max: number;
  prev_p99?: number;
  coord_source: "state" | "rad" | "state+rad";
  n_nodes_state: number;
  n_nodes_rad?: number;
  thickness: CumulativeThickness;
  diagnosis?: { epsp: CumulativeDiagnosis; eq: CumulativeDiagnosis };
  warning_codes: string[];
}

export interface CaseOut {
  id: string;
  project_id: string;
  folder_name: string;
  title: string;
  status: string; // ACTIVE | ARCHIVED
  rad_path: string;
  /** h3d 입력이면 서버 추출 출력 폴더(<esl_root>/_h3d/<폴더>/raw — 추출 전엔 없음) */
  results_dir: string;
  h3d_path: string | null;
  /** §6·§10: 입력 종류 — H3D = 서버가 h3d 에서 추출(① 첫 step H3D_EXTRACT), RESULTS = 추출 결과 폴더 */
  input_kind: CaseInputKind;
  input_fingerprint: Record<string, unknown>;
  part_title: string;
  part_id: number | null;
  extract_summary: ExtractSummary | null;
  tstar: TStar | null;
  current_support_set_id: string | null;
  current_esl_run_id: string | null;
  /** Case 산출물 폴더(= folder_path) */
  case_dir: string;
  /** 결과 폴더 절대경로(표시·복사용) */
  folder_path: string;
  created_by: string;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  version: number;
  /** v0.6.0 §6.5: 입력 h3d 의 업로드 메타(압축 모드 배지). 없으면 null */
  input_h3d_meta?: H3dMeta | null;
  /** GET /cases/{id}·쓰기 응답에만 (v0.10.0: deprecated — 화면은 step_status 만 쓴다) */
  stage_status?: Record<string, StageState> | null;
  /** v0.10.0 §5.4: 화면 4단계 상태 */
  step_status?: StepStatus | null;
  /** #49: GET /cases(목록)에만 — 이 Case 의 라이브러리 등록 현황 */
  library?: CaseLibraryOut | null;
  /** v0.13.0 일괄 실행(esl_run_all.md §8): 최신 체인 1행 요약(없으면 null) */
  run_all?: RunAllOut | null;
  /** v0.13.0 §8: POST /cases run_all=true 인데 시작이 실패했을 때(Case 는 만들어짐) */
  run_all_error?: RunAllError | null;
}
export type Case = CaseOut;
/** #49: Case 의 라이브러리 등록 현황 — count = ACTIVE 항목 수, latest_status = 최신 항목 판정(라이브러리 목록 판정 배지와 같은 규칙) */
export interface CaseLibraryOut {
  count?: number;
  latest_entry_id?: string | null;
  latest_status?: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | "LEGACY" | null;
  latest_registered_at?: string | null;
}

// ---------------------------------------------------------------- v0.13.0 일괄 실행 (esl_run_all.md §2·§7·§8)
export type RunAllStatus = "RUNNING" | "STOPPED" | "DONE" | "CANCELED";
/** 체인이 만든·입양한 작업(순서대로) */
export interface RunAllJobRef {
  step: StepKey;
  job_id: string;
  adopted: boolean;
}
/** 건너뛴 단계: state = done | auto_confirmed(② 자동 확정 — metric·frame_index·support 포함) */
export interface RunAllSkip {
  step: StepKey;
  state: string;
  metric?: string | null;
  frame_index?: number | null;
  support?: string | null;
}
/** §7 멈춤 사유: message 는 서버가 완성, detail 은 코드별(missing·problems·job_id·failure_code·reasons·verdict) — 없으면 {} */
export interface RunAllStopReason {
  message: string;
  detail?: Record<string, unknown>;
}
export interface RunAllError {
  code: string;
  message: string;
}
/** POST /cases/{id}/run-all body. from 생략 = input */
export interface RunAllStart {
  from?: StepKey | null;
}
export interface RunAllOut {
  id: string;
  case_id: string;
  from_step: StepKey;
  status: RunAllStatus;
  cur_step: StepKey | null;
  cur_job_id: string | null;
  cur_job_state: JobState | null;
  stop_step: StepKey | null;
  /** §7 멈춤 코드(TSTAR_REVIEW_REQUIRED·SUPPORT_AUTO_BLOCKED·STEP_FAILED·VALIDATION_FAIL …) */
  stop_code: string | null;
  stop_reason: RunAllStopReason | null;
  verdict: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | null;
  job_ids: RunAllJobRef[];
  skipped: RunAllSkip[];
  resumed_from_id: string | null;
  created_by: string;
  created_by_name: string;
  canceled_by: string | null;
  created_at: string;
  finished_at: string | null;
  /** STOPPED ∧ 이후 RUNNING 행 없음 → 화면 주 버튼 [이어서 실행] */
  can_resume: boolean;
  /** 종료 뒤 이 체인과 무관한 ①③④ 작업이 새로 생김 → 진행 줄 숨김 */
  superseded: boolean;
}

export type CaseInputKind = "RESULTS" | "H3D";

/** §6: rad 필수 + h3d_path(서버 추출) 또는 results_dir(추출 결과 폴더) 중 하나 */
export interface CaseCreate {
  project_id: string;
  folder_name: string;
  title: string;
  rad_path: string;
  h3d_path?: string | null;
  results_dir?: string | null;
  part_title?: string | null;
  /** v0.13.0 §8: true 면 생성 직후 일괄 실행 시작(기본 false) */
  run_all?: boolean;
}

export interface CasePatch {
  version: number;
  title?: string | null;
  part_title?: string | null;
}

// ---------------------------------------------------------------- 경로 확인 (POST /paths/inspect, 자유 형식)
export interface InspectReq {
  purpose: "RAD" | "RESULTS" | "H3D";
  path: string;
  part_title?: string | null;
}

export interface RadPart {
  id: number;
  title: string;
  n_elems?: number;
  [k: string]: unknown;
}

export interface InspectRadResult {
  normalized_path: string;
  ok: boolean;
  problems: string[];
  parts: RadPart[];
  includes: { path: string; ok: boolean }[];
  part_title: string;
  target_part: RadPart | null;
}

export interface ResultsFile {
  name: string;
  size?: number;
  mtime?: number;
  [k: string]: unknown;
}

export interface InspectResultsResult {
  normalized_path: string;
  ok: boolean;
  problems: string[];
  /** done.json 이 없거나 읽을 수 없으면 null */
  done: {
    ok: boolean;
    part_id: number | null;
    part_spec: string | null;
    candidate_frames: Partial<Record<Metric, number[]>> | null;
    hot_k: number | null;
    warnings: string[];
    h3d?: string | null;
  } | null;
  n_frames: number | null;
  files: ResultsFile[];
}

// ---------------------------------------------------------------- 작업
/** P2(계약 esl_p2_library.md §11·§12): CASE_REPORT(LIGHT, Case HTML 보고서), LIB_ANALYZE(SLOT, 라이브러리 종합분석),
 *  LIB_COMPARE(LIGHT, 설계 버전 비교) */
export type JobType = "CASE_EXTRACT" | "ESL_SOLVE" | "VALIDATE" | "EXPORT" | "CASE_REPORT" | "LIB_ANALYZE" | "LIB_COMPARE" | "OPT_RUN" | "DOE_PREP" | "DOE_PREVIEW" | "DOE_RUN" | "SCX_FETCH" | "VERIFY_DROP" | "VERIFY_POST";
export type JobState = "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELED" | "INTERRUPTED";

export interface JobCreate {
  job_type: JobType;
  params?: Record<string, unknown>;
}

export interface StepOut {
  step_no: number;
  step_key: string;
  kind: string;
  core_stage: string | null;
  state: string;
  progress_pct: number | null;
  exit_code: number | null;
  failure_code: string | null;
  failure_message: string | null;
  started_at: string | null;
  finished_at: string | null;
}
export type JobStep = StepOut;

export interface JobOut {
  id: string;
  /** 라이브러리 작업(LIB_ANALYZE)은 null */
  case_id: string | null;
  /** LIB_ANALYZE 의 analysis_runs.id */
  analysis_id?: string | null;
  /** LIB_COMPARE 의 comparisons.id */
  comparison_id?: string | null;
  /** v0.7.0 OPT_RUN 의 opt_runs.id (esl_opt_run.md §6.1) */
  opt_run_id?: string | null;
  /** v0.11.0 SCX_FETCH 대상 업로드 세션(esl_scx_relay.md §8) */
  upload_id?: string | null;
  /** v0.12.0 VERIFY_DROP·VERIFY_POST 의 verify_drops.id (esl_scx_relay.md §7) */
  verify_drop_id?: string | null;
  project_id: string;
  job_type: JobType;
  stage: number;
  /** v0.11.0 XFER = HTTP 전송·원격 대기 전용 레인(esl_scx_relay.md SR-D-9) */
  lane: "SLOT" | "LIGHT" | "XFER";
  state: JobState;
  params: Record<string, unknown>;
  result: Record<string, unknown> | null;
  warnings: string[];
  cancel_requested: boolean;
  current_step_no: number | null;
  progress_pct: number | null;
  /** v0.11.0 진행 문구(예 "h3d 12.3 / 30.0 GB", "h3d: 대시보드가 SCX에서 받는 중 00:42" — esl_scx_relay.md §7.1) */
  progress_label?: string | null;
  /** 대기 중일 때 대기열 순번(1부터) */
  queue_position: number | null;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  failure_code: string | null;
  failure_message: string | null;
  retry_of_job_id: string | null;
  resume_from_step: number | null;
  created_by: string;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  version: number;
  /** GET /jobs/{id}·작업 생성 응답에만 */
  steps?: StepOut[] | null;
  /** v0.13.0 일괄 실행이 만든 작업이면 run_alls.id(입양 작업·일반 작업은 null) */
  run_all_id?: string | null;
}
export type Job = JobOut;
export type JobSummary = JobOut;

export interface LogOut {
  step: number;
  lines: string[];
  /** 바이트 오프셋. 다음 요청의 cursor */
  next_cursor: number;
  eof: boolean;
}
export type JobLog = LogOut;

export interface QueueLane {
  running: JobOut | null;
  queued: JobOut[];
}

export interface QueueOut {
  /** 하위 호환: SLOT 레인 실행 중 첫 작업 */
  running: JobOut | null;
  /** §6: SLOT 레인 실행 중 전부(동시 실행 최대 slots 개) */
  running_all: JobOut[];
  /** worker.slots — SLOT 레인 동시 실행 수 */
  slots: number;
  queued: JobOut[];
  light: QueueLane;
  /** v0.11.0 XFER 레인(HTTP 전송·원격 대기 — SCX_FETCH). 설정에 따라 없을 수 있음 */
  xfer?: QueueXfer | null;
}
/** v0.11.0 XFER 레인: worker.xfer_lanes 개 루프 */
export interface QueueXfer {
  lanes?: number;
  running_all?: JobOut[];
  queued?: JobOut[];
}
export type Queue = QueueOut;

// ---------------------------------------------------------------- t* (GET /cases/{id}/tstar, 자유 형식)
export interface TstarFrame {
  frame_index: number;
  time: number;
}
export interface TstarFill {
  available: boolean;
  code: string | null;
  text: string | null;
}
export interface TstarPoint {
  frame_index: number;
  time: number;
  elem_id: number;
  /** 누적 씬이면 누적값(이전 + 이번) */
  value: number;
  /** v0.8.0 누적 씬만: 이번 낙하 증분·이전 값 */
  value_inc?: number;
  value_prev?: number;
}

export interface TstarCandidate extends TstarPoint {
  rank: number;
  /** 변위가 추출된 프레임(D)인지. false 면 t*로 고를 수 없음(422 FRAME_NOT_CANDIDATE) */
  in_D: boolean | null;
}

export interface Hotspot {
  rank: number;
  elem_id: number;
  value: number;
  centroid: [number, number, number] | null;
  /** t* 에서 상승 중(검증 대상). null = 정보 없음 */
  rising: boolean | null;
  value_inc?: number;
  value_prev?: number;
}

export interface TstarMetricBlock {
  tstar: TstarPoint | null;
  candidates: TstarCandidate[];
  /** max-hold 곡선 m(f) = max_{e∈H} v[f,e] (누적 씬이면 누적, value_inc = 이번 낙하 증분) */
  history: { time: number[]; value: number[]; value_inc?: number[]; /** v0.25.2 §6.1: 곡선 점의 프레임 번호(없으면 frames 순서) */ frame_index?: number[] };
  hotspots: Hotspot[];
  error?: string;
  /** v0.8.0 누적 씬: 이전 손상만(이번 증가 없음) 제외 수 */
  cumulative?: { mode: CumulativeMode; n_excluded_no_increment: number };
}

export interface TstarView {
  selected: TStar | null;
  default_metric: Metric | null;
  metrics: Partial<Record<Metric, TstarMetricBlock>>;
  /** 선택(없으면 기본) 지표의 hotspot */
  hotspots: Hotspot[];
  /** 변위가 추출된 후보 프레임 D */
  frames_D: number[];
  /** v0.25.2 §6.1: 고를 수 있는 프레임 전부(history.npz 순서) */
  frames?: TstarFrame[];
  /** v0.25.2: 변위·변형률이 있는 프레임(D ∪ 채운 프레임) */
  frames_have?: number[];
  /** v0.25.2: D 밖 프레임 채움 가능 여부(frame_fill.DECIDE — 불가면 code·text) */
  fill?: TstarFill;
  /** v0.25.2(통합 INT — 코어 설정 값 그대로): 직접 고른 t* 경고 임계 tstar.manual_ratio_warn. 없으면 경고색 판정 생략 */
  manual_ratio_warn?: number;
  /** v0.8.0 누적 씬만 */
  cumulative?: { enabled: boolean; epsp_mode: CumulativeMode; eq_mode: CumulativeMode; agg: string; n_prev_elems: number; min_increment: number };
}

export interface TstarPut {
  version: number;
  metric: string;
  frame_index: number;
}

// ---------------------------------------------------------------- 지지점·미리보기
export interface Plane {
  origin: number[];
  e1: number[];
  e2: number[];
  n: number[];
}

/** GET /cases/{id}/preview (자유 형식) */
export interface Preview {
  frame_index: number | null;
  plane: Plane;
  /** [node_id, a, b, value] */
  points: [number, number, number, number][];
  decimated: boolean;
  n_nodes: number;
  value: string;
  supports: { node_id: number; dof: string }[];
}

export type SupportSuggestReq = Record<string, never>;

export interface SupportSuggestOut {
  node_ids: number[];
  dofs: string[];
  coords: number[][];
  plane?: Plane | null;
  /** PCA 4꼭지점 노드 ID */
  corners: number[];
  /** v0.10.0 §5.1: 같은 auto_support 결과(status 기본 OK, BLOCKED 면 node_ids 비고 problems) */
  status?: "OK" | "BLOCKED";
  mode?: "pca4" | "pca8" | null;
  checks?: SupportChecks | null;
  problems?: SupportProblem[];
  rule_version?: number | null;
}
export type SupportSuggest = SupportSuggestOut;

export interface SupportCreate {
  node_ids: number[];
}

export interface SupportSetOut {
  id: string;
  case_id: string;
  node_ids: number[];
  dofs: string[];
  source: "auto" | "user";
  plane: Plane | null;
  created_by: string;
  created_at: string;
  is_current?: boolean;
}
export type SupportSet = SupportSetOut;

// ---------------------------------------------------------------- ESL·검증·산출물
export interface EslKabsch {
  rot_deg: number | null;
  rms_def: number | null;
  max_def: number | null;
}

export interface EslForces {
  n_nodes_loaded: number | null;
  sum_f: number[] | null;
  sum_m: number[] | null;
  sum_abs_f?: number | null;
  equilibrium_rel: number | null;
  moment_rel?: number | null;
  max_f: { node_id: number; mag: number } | null;
  noise: { force_rel: number | null; hotspot_strain_rel: number | null; disp_precision?: string | null };
  /** v0.24.0 경계력 ESL 요약(esl_bforce.md §4 — ESL 단계 요약, 이전 실행 = 없음) */
  bforce?: EslBforceSummary | null;
  /** v0.24.0 내력 ESL 요약(esl_fint.md §3) */
  fint?: EslFintSummary | null;
  /** v0.24.0 소성 진단(esl_fint.md §4 — t* 소성 변형률) */
  plastic?: EslPlasticSummary | null;
}

/** v0.24.0 ESL 단계 내력 ESL 요약 */
export interface EslFintSummary extends EslBforceSummary {
  res_force_rel?: number | null;
  res_moment_rel?: number | null;
  unbalanced?: boolean | null;
  balance_applied?: string | null;
  shared_status?: string | null;
  n_shared?: number | null;
  n_rot?: number | null;
  sign?: number | null;
}

/** v0.24.0 소성 진단(status none = 소성 변형률 결과 없음) */
export interface EslPlasticSummary {
  status: "ok" | "none" | "failed" | string;
  eps_min?: number | null;
  frac?: number | null;
  max?: number | null;
  n?: number | null;
  n_total?: number | null;
  reason?: string | null;
}

/** v0.24.0 ESL 단계 경계력 ESL 요약 한 줄 자료 */
export interface EslBforceSummary {
  grade: string | null;
  code?: string | null;
  reason?: string | null;
  mass_source?: string | null;
  sum_abs?: number | null;
  sum_abs_ratio_full?: number | null;
  abar_g?: number | null;
  corr_rel?: number | null;
  eq_force_rel?: number | null;
  eq_moment_rel?: number | null;
  recon?: string | null;
  mac?: number | null;
  umax_err?: number | null;
  reaction_rel?: number | null;
  limits?: string[];
  limit_text?: string[];
  sign_suspect?: boolean | null;
}

export interface EslRunOut {
  id: string;
  case_id: string;
  job_id: string;
  frame_index: number;
  time: number | null;
  metric: string;
  support_set_id: string;
  kabsch: EslKabsch | null;
  forces: EslForces | null;
  supports: { node_id: number; dof: string }[] | null;
  warnings: string[];
  dir_rel: string;
  status: "READY" | "FAILED";
  created_at: string;
  stale: boolean;
  is_current: boolean;
  /** 이 ESL 결과의 최신 검증 id */
  latest_validation_id: string | null;
}
export type EslRun = EslRunOut;

export interface ForceRow {
  node_id: number;
  x: number;
  y: number;
  z: number;
  fx: number;
  fy: number;
  fz: number;
  mag: number;
  is_support: boolean;
}

export interface ForcesOut {
  esl_run_id: string;
  n_nodes: number;
  rows: ForceRow[];
}

export interface ValidationHotspot {
  rank?: number | null;
  elem_id: number;
  eps_rad: number;
  eps_val: number;
  rel_err: number;
}

export interface ValidationOut {
  id: string;
  esl_run_id: string;
  case_id: string;
  job_id: string;
  /** full solve 생략 시 null(skipped) */
  disp_rms_rel: number | null;
  reaction_rel: number | null;
  hotspots: ValidationHotspot[];
  excluded: { elem_id: number; reason: string }[];
  /** v0.5.7(esl_disp_primary §3.3): UNDETERMINED = 판정 불가(전체 재해석 생략·변형 없음) */
  verdict: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED";
  /** 판정 체계: 새 검증 "disp_primary/2"(v0.24.5 — 단계 판정·MAC), 이전 "disp_primary/1"(단일 기준·MAC 없음), 0.5.7 이전 검증은 null(= LEGACY) */
  scheme: string | null;
  /** 표시 상태. scheme 이 null 이면 LEGACY, 아니면 verdict */
  status: ValidationStatus;
  disp_max_rel: number | null;
  disp_noise_rel: number | null;
  /** NO_FULL_SOLVE | ZERO_DISP (UNDETERMINED 일 때만) */
  undetermined_reason: string | null;
  /** 변위 전 노드 분석 요약(§3.5). full_solve 미수행·LEGACY 는 null */
  disp: DispSummary | null;
  /** 변형률 참고 집계(§3.4). LEGACY 는 null */
  strain_ref: StrainRef | null;
  fail_reasons: string[];
  /** v0.24.5: 조건부 PASS 사유 코드(DISP_RMS·MAC·REACTION). 옛 서버·옛 결과 = 없음/[] */
  cond_reasons?: string[];
  /** v0.24.5: MAC(검증) — 새 체계(disp_primary/2)만, 옛 결과 null */
  mac?: number | null;
  /** 코어 validation.json criteria (disp_rms_rel_max, hotspot_strain_rel_err_max, reaction_rel_max, …) */
  criteria: Record<string, unknown>;
  dir_rel: string;
  created_at: string;
  stale: boolean;
  /** P2 §7.2·§11: 전 요소 재현 정확도 요약(validation.json field). 예전 검증은 null/없음 */
  field?: FieldSummary | null;
}
export type Validation = ValidationOut;
/** v0.24.5: CONDITIONAL = 조건부 PASS(esl_validate_tiers.md) — 게이트에서는 통과, 표식만 다르다 */
export type ValidationStatus = "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | "LEGACY";

// ---------------------------------------------------------------- 변위 주지표 판정 (계약 esl_disp_primary.md §3.4·§3.5·§4·§7)
export interface DispHist {
  /** log10(r) bin 경계(균등) */
  edges_log10: number[];
  counts: number[];
  n: number;
  /** r = 0 노드 수(따로 센다) */
  n_zero: number;
}

export interface DispTopRow {
  node_id: number;
  /** e/U */
  r: number;
  e: number;
  /** ‖d_rel‖ */
  u_rel_mag: number;
  a: number;
  b: number;
  is_support: boolean;
}

export interface DispSummary {
  U: number;
  n_nodes: number;
  n_support: number;
  rms_rel: number;
  max_rel: number;
  max_node_id: number;
  /** v0.26.0: (max‖d_val‖ − max‖d_rel‖) / max‖d_rel‖ (부호 있음). 옛 검증에는 없음 */
  umax_err?: number | null;
  /** r = e/U 분위 */
  p50?: number;
  p90?: number;
  p99?: number;
  max?: number;
  hist: DispHist;
  top: DispTopRow[];
  support: { node_id: number; r: number; e?: number }[];
  plane?: FieldPlane;
}

export interface StrainPlastic {
  n_plastic: number;
  frac_plastic: number;
  n_exceed_plastic: number;
}

/** 변형률 참고 집계. 소성 영역은 epsp 가 없으면 plastic = null */
export interface StrainRef {
  exceeded: boolean;
  n_exceed: number;
  frac_exceed: number;
  frac_exceed_valid?: number | null;
  p99_err_pct: number | null;
  plastic?: StrainPlastic | null;
  n_plastic?: number | null;
  frac_plastic?: number | null;
  n_exceed_plastic?: number | null;
  /** v0.8.0 누적 씬: 비교 기준 = 이번 낙하 증분, 소성 요소 수 누적/이번 */
  basis?: "increment";
  n_plastic_cum?: number;
  n_plastic_inc?: number;
  cum_max?: number;
  inc_max?: number;
}

export interface ArtifactOut {
  id: string;
  case_id: string;
  job_id: string | null;
  kind: string;
  rel: string;
  size: number;
  /** 서버 절대경로(복사용) */
  path: string;
  /** size ≤ ui.max_artifact_bytes. false 면 다운로드는 413 ARTIFACT_TOO_LARGE */
  downloadable: boolean;
  created_at: string;
}
export type Artifact = ArtifactOut;

export type ExportTarget = "radioss_inc" | "fem" | "csv";

// ================================================================ P2 (계약 esl_p2_library.md §7·§11)
// openapi_p1b.json 갱신 전: 계약 §11 + 코어(esl/pipeline.py _field_compare, esl/report/field.py summarize) 기준.

// ---------------------------------------------------------------- 전 요소 비교 요약 (validation.field)
/** 비교 사유 코드(field.REASONS): OK 만 비교 대상 */
export type FieldReason = "OK" | "HOLD" | "LOW" | "EXCLUDED" | "NO_PREV";

export interface FieldRow {
  elem_id: number;
  eps_rad: number;
  eps_esl: number;
  err_pct: number | null;
  valid: boolean;
  reason: string;
  xi?: number;
  eta?: number;
}

/** 최대변형률 비교: t* 상승 요소 중 ε_rad 최대 요소와 같은 요소의 ESL 값, ESL 전체 최대 */
export interface FieldMax {
  elem_id: number;
  eps_rad: number;
  eps_esl: number;
  err_pct: number;
  abs_err_pct: number;
  eps_esl_max: number;
  eps_esl_max_elem_id: number;
  peak_err_pct: number;
  xi?: number;
  eta?: number;
  esl_max_xi?: number;
  esl_max_eta?: number;
}

export interface FieldQuantiles {
  mean: number;
  p50: number;
  p90: number;
  p95: number;
  max: number;
}

export interface FieldHist {
  edges: number[];
  counts: number[];
  range_pct: number | null;
  n: number;
  n_clipped: number;
}

export interface FieldSummary {
  n_elems: number;
  n_rising: number;
  n_valid: number;
  n_ok?: number;
  n_hold?: number;
  n_low?: number;
  n_excluded?: number;
  n_no_prev?: number;
  max: FieldMax | null;
  /** valid 요소 |오차| % 분위수 */
  abs_err_pct: FieldQuantiles | null;
  /** 오차 ≤5·10·20 % 요소 비율(0~1), 키 "5"·"10"·"20" */
  frac_within: Record<string, number> | null;
  top: FieldRow[];
  worst: FieldRow[];
  hist: FieldHist;
  /** 판정 기준(%): 최대변형률 오차·P90 */
  criteria?: { max_err_pct_max: number; p90_err_max: number };
  min_rel?: number;
  prev_source?: string;
  reason_text?: Record<string, string>;
  note?: string;
}

// ---------------------------------------------------------------- 겹쳐보기 자료 (GET /validations/{id}/field, /section)
export type FieldLayer = "rad" | "esl" | "err";
/** [elem_id, a, b, value, reason, flags?] — (a, b) = PCA 평면 실좌표(ξ, η). value: err 레이어는 valid 아니면 null.
 *  flags(v0.5.7, 비트): 1 = 기준 초과 요소, 2 = 소성 영역(epsp>0). 예전 서버는 열이 없다. */
export type FieldPoint = [number, number, number, number | null, string, number?];

export interface FieldPlane {
  origin: number[];
  e1: number[];
  e2: number[];
}

/** rad·esl = 두 레이어 공통 [min, max](유한값 전체), err = ±R %(|오차| P99 기준). 값이 없으면 null */
export interface ColorRange {
  min?: number | null;
  max?: number | null;
}

/** 견고한 자동 색 범위(§14.2): raw = 올림 전 분위값 */
export interface ColorRangeRobust {
  min: number | null;
  max: number | null;
  basis: string;
  raw: number | null;
}

export interface FieldOut {
  validation_id: string;
  layer: FieldLayer;
  n_total: number;
  n_returned: number;
  decimated: boolean;
  /** 다운샘플 격자 칸 크기 [dξ, dη] (다운샘플 안 하면 null) */
  cell?: number[] | null;
  plane: FieldPlane;
  color_range: ColorRange;
  color_range_robust?: ColorRangeRobust | null;
  points: FieldPoint[];
}

/** 변위 컨투어 레이어: err = e/U, rel = ‖d_rel‖(Radioss), val = ‖d_val‖(ESL) */
export type DispLayer = "err" | "rel" | "val";
/** [node_id, a, b, value, is_support] */
export type DispPoint = [number, number, number, number, boolean | number];

export interface DispFieldOut {
  validation_id: string;
  layer: DispLayer;
  n_total: number;
  n_returned: number;
  decimated: boolean;
  cell?: number[] | null;
  plane: FieldPlane;
  color_range: ColorRange;
  color_range_robust?: ColorRangeRobust | null;
  U: number;
  points: DispPoint[];
}

export type SectionAxis = "xi" | "eta";
/** 단면선: s = 단면 방향 실좌표, w0 = 초기 면외 좌표, w_rad·w_esl = 면외 변위(Radioss u_rel·ESL u_val) */
export interface SectionOut {
  validation_id: string;
  axis: SectionAxis;
  at: number;
  band: number;
  n_elems: number;
  s: number[];
  w_rad: number[];
  w_esl: number[];
  w0: number[];
  /** w_esl − w_rad (실제 길이 단위, 배율 없음). has_val=false 면 빈 배열 */
  dw: number[];
  stats: SectionStats;
  /** 전체 재해석 해가 있는가(compare_disp.npz). false 면 ESL·Δw 선을 숨긴다 */
  has_val: boolean;
  /** 지도에 그릴 단면 중심선(PCA 평면 실좌표)과 띠 반폭 */
  line: SectionLine | null;
  /** 길이 단위 표시 문자열(설정 units.length) */
  units: string | null;
  suggest: SectionSuggest[];
}

/** 단면이 비면 전부 null */
export interface SectionStats {
  dw_max_abs: number | null;
  s_at_dw_max: number | null;
  dw_rms: number | null;
  U: number | null;
  dw_max_rel: number | null;
  dw_rms_rel: number | null;
  /** max(|w_rad|, |w_esl|) — 배율 표기용 실제 최대 면외 변위 */
  w_max_abs: number | null;
}

export interface SectionLine {
  a0: number;
  b0: number;
  a1: number;
  b1: number;
  band_abs: number;
  /** 대상 파트 요소 중심의 정규화 xi 범위 [min,max] — 지도 클릭 정규화 기준 */
  xi_range: number[];
  eta_range: number[];
}

export type SectionSuggestKey = "max_disp_err" | "hotspot1";
/** xi·eta = 0~1 정규화 좌표, id = node_id(max_disp_err) 또는 elem_id(hotspot1) */
export interface SectionSuggest {
  key: SectionSuggestKey;
  label: string;
  xi: number;
  eta: number;
  id: number;
}

// ---------------------------------------------------------------- 라이브러리 (library_entries)
export type EntryStatus = "ACTIVE" | "RETIRED";
export type DropType = "Corner" | "Edge" | "Face";

export interface EntryModel {
  name?: string | null;
  inch?: number | null;
  version?: string | null;
  date?: string | null;
  project?: string | null;
  /** 제품 질량(kg, 사용자 입력). mass 정규화에 필요(없으면 NORMALIZATION_META_MISSING) */
  product_mass?: number | null;
  /** 파트 질량(rad 계산) — 제품 질량 아님 */
  part_mass?: number | null;
  part_id?: number | null;
  part_title?: string | null;
  units_label?: string | null;
  n_nodes?: number | null;
  n_elems?: number | null;
}

export interface EntryScene {
  project?: string | null;
  scenario?: string | null;
  seq?: number | null;
  drop_type?: string | null;
  /** ISTA orient 면 수로 본 분류(Corner|Edge|Face) */
  drop_class?: string | null;
  round?: string | null;
  scene_no?: number | null;
  orient?: string | null;
  faces?: number[] | null;
  suffix?: string | null;
  variant?: string | null;
  raw?: string | null;
  warnings?: string[];
}

/** FAIL 확정 등록 기록 */
export interface ConfirmedFail {
  reason: string | null;
  by: string;
  by_name: string;
  at: string;
}

export interface EntryQuality {
  verdict?: string | null;
  fail_reasons?: string[];
  field_max_err_pct?: number | null;
  field_p90_err_pct?: number | null;
  hotspot1_rel_err?: number | null;
  disp_rms_rel?: number | null;
  reaction_rel?: number | null;
  noise?: Record<string, unknown> | null;
  confirmed_fail?: ConfirmedFail | null;
  /** v0.5.7: scheme 없음 = LEGACY(이전 판정 체계) */
  status?: ValidationStatus | null;
  scheme?: string | null;
  disp_max_rel?: number | null;
  disp_noise_rel?: number | null;
  strain_exceed_frac?: number | null;
  undetermined_reason?: string | null;
  confirmed_undetermined?: ConfirmedFail | null;
  /** v0.10.0 §7.4: 재검증으로 정상 전환된 기록 */
  revalidated?: EntryRevalidated | null;
  /** v0.12.1 esl_strain_fallback.md §5·§7 */
  strain_source?: StrainSource | null;
}

export interface EntryRevalidated {
  from_validation_id: string | null;
  from_status: string | null;
  job_id: string;
  at: string;
  by: string;
  by_name: string;
}

/** v0.10.0 §7.4: 부적격 사유(LEGACY·사유와 함께 등록된 FAIL·판정 불가) */
export type IneligibleReason = "LEGACY" | "FAIL" | "UNDETERMINED";
/** §7.3 재검증 불가 사유: code = 오류 코드(CASE_ARCHIVED·REVALIDATE_NOT_POSSIBLE·CASE_JOB_BUSY), reason = 세부(RUN_SNAPSHOT_MISSING·EXTRACT_CHANGED, 없으면 code), message = 한글 안내(툴팁) */
export interface RevalidateBlock {
  code: string;
  reason: string;
  message: string;
}

export interface EntryOut {
  id: string;
  project_id: string;
  case_id: string;
  case_title?: string | null;
  esl_run_id: string;
  validation_id?: string | null;
  status: EntryStatus;
  retired_by_id?: string | null;
  retired_at?: string | null;
  retire_reason?: string | null;
  model: EntryModel;
  scene: EntryScene;
  quality: EntryQuality;
  tstar?: Record<string, unknown> | null;
  summary?: Record<string, unknown> | null;
  dir_rel: string;
  summary_rel: string;
  sha256: string;
  registered_by: string;
  registered_by_name: string;
  registered_at: string;
  updated_at: string;
  note?: string | null;
  force_reason?: string | null;
  warnings: string[];
  version: number;
  /** v0.7.0(esl_opt_run.md §5.1): 크기·모델 동일성 키·변형 모드(지연 백필이라 없을 수 있음) */
  size?: EntrySize | null;
  topo_sha256?: string | null;
  deform_mode?: DeformModeOut | null;
  /** v0.10.0 §7.4: 강성 평가 스터디·비드 최적화·종합분석에 쓸 수 있는가(quality.status PASS ∧ scheme) */
  eligible?: boolean;
  ineligible_reason?: IneligibleReason | null;
  /** 재검증 불가 사유(미리 계산) — 있으면 [재검증] 비활성 + 툴팁 */
  revalidate_block?: RevalidateBlock | null;
  /** 진행 중인 재검증 작업(VALIDATE origin library_revalidate) */
  revalidate_job?: { job_id: string; state: JobState } | null;
}
export type LibraryEntry = EntryOut;

/** 변형 모드(§7.4): 덴팅·뒤틀림·굽힘 */
export type DeformMode = "dent" | "twist" | "bend";
export interface EntrySize {
  inch: number | null;
  /** 정규화 frame 치수(mm) */
  L_xi: number | null;
  L_eta: number | null;
}
export interface DeformModeOut {
  /** 자동 분류(분류 불가면 null) */
  auto?: DeformMode | null;
  /** 사용자 수정(없으면 null) */
  user?: DeformMode | null;
  /** user ?? auto */
  effective?: DeformMode | null;
  metrics?: { bend?: number; twist?: number; resid?: number; kappa?: number };
  user_by?: string | null;
  user_at?: string | null;
  rule_version?: number | null;
}

export interface EntryCreate {
  esl_run_id: string;
  validation_id?: string | null;
  note?: string | null;
  /** 검증 FAIL 을 확정 등록할 때 필수 */
  force_reason?: string | null;
}

export interface EntryModelPatch {
  name?: string | null;
  inch?: number | null;
  version?: string | null;
  date?: string | null;
  product_mass?: number | null;
}

export interface EntryScenePatch {
  project?: string | null;
  scenario?: string | null;
  seq?: number | null;
  drop_type?: DropType | null;
  round?: string | null;
  scene_no?: number | null;
  orient?: string | null;
  suffix?: string | null;
  variant?: string | null;
}

export interface EntryPatch {
  version: number;
  model?: EntryModelPatch | null;
  scene?: EntryScenePatch | null;
  note?: string | null;
  /** v0.7.0: 변형 모드 사용자 수정. null = 자동으로 되돌림, 키 없음 = 변경 없음 */
  deform_mode?: DeformMode | null;
}

export interface EntryRetire {
  reason?: string | null;
}

export interface EntryQuery {
  project_id: string;
  model?: string;
  inch?: string;
  drop_type?: string;
  drop_class?: string;
  orient?: string;
  scenario?: string;
  verdict?: string;
  status?: EntryStatus;
  /** v0.7.0: 변형 모드(effective) 필터 */
  mode?: string;
}

// ---------------------------------------------------------------- 종합분석 (analysis_runs)
export type Normalization = "none" | "mass" | "inch2";
export type Objective = "minmax" | "weighted";
/** §12.1 최적화 하중(덱 subcase) 구성: 모든 씬(기본) | 대표 | 대표+최악 */
export type OptdeckCases = "all" | "representative" | "representative+worst";

/** 비우면 전체. entry_ids 를 주면 다른 필터 무시 */
export interface AnalysisFilters {
  entry_ids?: string[] | null;
  model?: string[] | null;
  inch?: number[] | null;
  drop_type?: string[] | null;
  drop_class?: string[] | null;
  orient?: string[] | null;
  scenario?: string[] | null;
  verdict?: string[] | null;
}

export interface AnalysisOptions {
  normalization?: Normalization | null;
  n_representative?: number | null;
  objective?: Objective | null;
  svd_energy?: number | null;
  worst_case?: boolean | null;
  /** 정규화 대상 값(대상 항목 메타가 없을 때) */
  target_mass?: number | null;
  target_inch?: number | null;
  /** 없으면 서버 설정 optdeck.cases(기본 all) */
  optdeck_cases?: OptdeckCases | null;
  /** v0.25.3 §7.3: 기준 설계안(분석 항목·대상 ID, ≤ 64). 없음 = 자동 */
  base_design?: string | null;
  /** v0.25.3 §7.3: 없으면 서버 설정 xcompare.enabled */
  xcompare?: boolean | null;
}

export interface AnalysisCreate {
  project_id: string;
  title?: string | null;
  target_entry_id?: string | null;
  filters?: AnalysisFilters;
  options?: AnalysisOptions;
}

/** analysis_runs.result (워커 register._analysis_summary) */
export interface AnalysisCase {
  index: number;
  entry_id: string;
  product: string | null;
  inch: number | null;
  drop_class: string | null;
  orient: string | null;
  scene: number | string | null;
  scenario: string | null;
  verdict: string | null;
  cluster: number;
  is_medoid: boolean;
  is_worst: boolean;
  sum_abs_f: number;
  scale_factor: number;
  svd_coef: number[];
}

export interface AnalysisLoadCase {
  label: string;
  role: "medoid" | "worst";
  cluster: number;
  entry_id: string;
  case_index: number;
}

export interface AnalysisCluster {
  id: number;
  size: number;
  medoid_entry: string;
  worst_entry: string;
  mean_dist: number;
  members: (string | null)[];
}

export interface AnalysisResult {
  n_cases: number;
  grid: { nx: number; ny: number } | null;
  target: { entry_id: string; model: Record<string, unknown> | null } | null;
  svd: { n_modes: number; threshold: number | null; feature: string | null; cum_energy_at_r: number | null; energy: number[] };
  load_cases: AnalysisLoadCase[];
  clusters: AnalysisCluster[];
  envelope: { max: number; argmax_cell: number[] } | null;
  mapping: Record<string, unknown> | null;
  stats: Record<string, unknown> | null;
  cases: AnalysisCase[];
  warnings: string[];
  optdeck: {
    deck: string;
    files: string[];
    objective: string;
    n_subcases: number;
    n_design_elems: number;
    n_nondesign_elems: number;
    card_format: string;
    reference_compliance: unknown;
  } | null;
  /** §12.1 덱 하중 구성(이전 분석에는 없음) */
  deck?: DeckSummary | null;
  /** v0.25.3 §7.3: 하중 × 설계안 비교 요약(옛 분석 = 키 없음) */
  xcompare?: XcompareBrief | null;
}

// ---------------------------------------------------------------- v0.25.3 종합분석 v2 (계약 esl_library_analysis_v2.md §7.1·§7.3·§15)
// 모양 = 코어 esl.library.xcompare 실제 산출물(tests/library/fixtures/xcompare/xcompare.json — 목도 같은 바이트, V-0253-30).
// 라벨(designs·loads·cells[].label)·문장·낱말(zone_label·mode.label)은 코어가 만든 글자 그대로 쓴다(프런트에서 만들지 않음).
export type XcompareStatus = "ok" | "skipped" | "failed";
export type XcompareLevel = "info" | "good" | "warn" | "muted";
export type XcompareRelation = "self" | "topo" | "cross" | "size";
/** 판정 코드(낱말은 화면 표시 서식에서) */
export type XcompareVerdictCode = "same" | "similar" | "diff";

/** AnalysisOut.result.xcompare */
export interface XcompareBrief {
  status: XcompareStatus;
  n_loads: number;
  n_designs: number;
  base_design: string | null;
  /** 첫 판정 문장 text (v0.25.4: effective 출처의 첫 판정 문장) */
  headline: string | null;
  /** v0.25.4 §8.2: 기본으로 보일 출처 키(= 색인 effective). 색인 없는 분석 = 키 없음 */
  source?: string | null;
  /** v0.25.4 §8.2: 출처 목록(색인 order 순). 글자 = label 그대로 */
  sources?: XcompareSourceBrief[];
}

/** AnalysisOut.result.xcompare.sources[] */
export interface XcompareSourceBrief {
  key: string;
  label: string;
  status: XcompareStatus;
}

export interface XcompareReason {
  code: string;
  text: string;
}

/** 칸 비운 사유(코어 xcompare._skip): text = 사용자 문구(자원 REASON_*), detail = 개발자용 원문(화면은 data 속성만) */
export interface XcompareSkip {
  code: string;
  text: string;
  detail?: string | null;
}

export interface XcompareDesign {
  /** D1… (버전 자연 정렬) */
  id: string;
  /** 버전만(v072) — 설계안끼리 모델이 다르면 "모델 · 버전" */
  label: string;
  mesh_sha256: string;
  topo_sha256: string | null;
  entry_id: string;
  n_nodes: number;
  version: string | null;
  product: string | null;
  is_base: boolean;
  /** 이 설계안(같은 메시)에 묶인 버전들 — 두께만 다른 버전도 묶인다 */
  versions?: string[];
}

export interface XcompareLoad {
  /** = entry_id */
  id: string;
  /** 씬 라벨만(꼭지점 S3 · 146), 같은 라벨이 여럿이면 "(버전)" */
  label: string;
  scene_key: string;
  /** 이 하중 항목이 속한 설계안 id(잘린 설계안이면 null) */
  design: string | null;
  verdict: string | null;
  /** 패턴 묶음(0 기반 — 화면 C{n+1}) */
  cluster: number | null;
  sum_abs_f: number;
  drop_class?: string | null;
  /** v0.25.4: 지그 출처 문서의 하중 행만 */
  jig?: XcompareLoadJig | null;
}

export interface XcompareMode {
  bend: number;
  twist: number;
  dent: number;
  /** bend | twist | dent | none */
  name: string;
  /** 굽힘·뒤틀림·국부 변형(코어 자원 낱말) */
  label: string;
}

export interface XcompareTransfer {
  far_frac: number | null;
  dF_rel: number | null;
  dM_rel: number | null;
  fail_frac?: number | null;
  placement?: string | null;
  strategy?: string | null;
  warnings?: unknown[];
  support?: string | null;
}

export interface XcompareCell {
  load: string;
  design: string;
  relation: XcompareRelation;
  /** own = 낙하 그대로 · same_load = 같은 하중 */
  kind: "own" | "same_load";
  /** 칸 라벨(그림 제목 — 보고서와 같은 글자). 하중 × 설계안 */
  label?: string;
  /** 비운 칸(size 등)은 값 null */
  C: number | null;
  umax: number | null;
  umax_at: { xi: number | null; eta: number | null; zone: string; zone_label: string } | null;
  mode: XcompareMode | null;
  /** C/C(k, 기준) − 1 (비율, % 아님) */
  rel_C: number | null;
  rel_u: number | null;
  transfer: XcompareTransfer | null;
  reaction_rel: number | null;
  skipped: XcompareSkip | null;
  /** v0.25.4 §4.3: 지그 출처 문서의 칸만 */
  jig?: XcompareCellJig | null;
  /** v0.25.4 §4.3: 격자 매핑(cross) 칸만. ref = 참고 칸(꼬리표 "참고") */
  jig_map?: XcompareJigMap | null;
}

export interface XcompareCellJig {
  C_mix: number | null;
  E: number | null;
  W_F?: number | null;
  W_g?: number | null;
  R_sum?: number | null;
  ref?: string | null;
  pattern_sha?: string | null;
  via?: "case" | "node" | "grid" | string;
}

export interface XcompareJigMap {
  n_clusters?: number;
  n_band?: number;
  n_snap?: number;
  n_force?: number;
  n_miss?: number;
  n_far?: number;
  dist_max_mm?: number | null;
  area_ratio_min?: number | null;
  area_ratio_max?: number | null;
  load_dF_rel?: number | null;
  load_dM_rel?: number | null;
  shift_mm?: number | null;
  ref: boolean;
  codes?: string[];
}

/** 하중 행의 지그 진단(Case 진단 문서 값 그대로) */
export interface XcompareLoadJig {
  status: "ok" | "missing";
  code?: string | null;
  /** 사용자 문구(자원) — 화면은 그대로 */
  reason?: string | null;
  fit_mac?: number | null;
  recon_mac?: number | null;
  umax_err?: number | null;
  warnings?: unknown[];
  npz_sha256?: string | null;
}

export interface XcompareRow {
  load: string;
  /** 설계안 순위(C 오름차순) */
  order: string[];
  best: string | null;
  best_u: string | null;
}

export interface XcompareCol {
  design: string;
  /** 컴플라이언스 최대 하중 */
  worst_load: string | null;
  /** 최대 변위 최대 하중 */
  worst_load_u: string | null;
  C_worst: number | null;
  umax_worst: number | null;
  rel_C_worst: number | null;
  rel_u_worst: number | null;
}

export interface XcompareOwn {
  scene_key: string;
  label: string;
  cells: { design: string; load: string; umax: number | null; C: number | null }[];
  a: string;
  b: string;
  rel_u: number | null;
  rel_C: number | null;
}

export interface XcomparePairLoad {
  a: string;
  b: string;
  cos: number | null;
  force_ratio: number | null;
  center_a: number[] | null;
  center_b: number[] | null;
  /** 하중 중심 이동 [dξ, dη] */
  shift: number[] | null;
  conc_a: number | null;
  conc_b: number | null;
  mac: number | null;
  cluster_same: boolean;
  same_scene: boolean;
  verdict: { pattern: XcompareVerdictCode; mode: XcompareVerdictCode | null };
}

export interface XcomparePairDesign {
  load: string;
  a: string;
  b: string;
  mac: number | null;
  mode_delta: Record<string, number> | null;
  umax_shift: number | null;
  verdict: { mode: XcompareVerdictCode | null };
}

/** 문장 근거: 칸 = [하중, 설계안], 쌍 = 하중 쌍(기준 설계안 위) | 설계안 쌍(하중 1개) */
export type XcompareRefPair = { kind: "load"; a: string; b: string } | { kind: "design"; load: string; a: string; b: string };

export interface XcompareSentence {
  id: string;
  level: XcompareLevel;
  code: string;
  /** 코어가 만든 글자 그대로 표시(프런트에서 문장 생성 금지) */
  text: string;
  refs: { cells: [string, string][]; pairs: XcompareRefPair[] };
}

export interface XcompareSummary {
  sentences: XcompareSentence[];
  /** S-LIMIT 한계 문장(목록 밖, 항상) */
  limit: XcompareSentence | null;
}

export interface XcompareWarning {
  code: string;
  design?: string | null;
  load?: string | null;
  /** 사용자 문구(코어 자원 WARN_*) — 화면·보고서에 그대로 */
  text: string;
  /** 개발자용 원문(예외 코드·메시지) — 화면은 data 속성만 */
  detail?: string | null;
}

/** GET /library/analyses/{id}/xcompare = xcompare.json 그대로 */
export interface XcompareOut {
  schema: string;
  created_at: string | null;
  status: XcompareStatus;
  reason?: XcompareReason | null;
  source: string | null;
  base_design: string | null;
  /** units_label = 모델 단위계(rad /BEGIN "Mg mm s"), length_unit = 그 길이 단위(변위 단위 — 코어 narrate.length_unit) */
  inputs: { entry_ids: string[]; mesh_sha256: string[]; cfg_sha256: string | null; units_label?: string | null; length_unit?: string | null; /** v0.25.4 §11.2 힘 단위(kN·N…) — 못 정하면 null·키 없음 = 단위 없이 */ force_unit?: string | null; jig?: { cell_mm?: number | null; tie_force?: boolean | null; methods?: string[] } };
  designs: XcompareDesign[];
  loads: XcompareLoad[];
  cells: XcompareCell[];
  rows: XcompareRow[];
  cols: XcompareCol[];
  own: XcompareOwn[];
  pairs_load: XcomparePairLoad[];
  pairs_design: XcomparePairDesign[];
  summary: XcompareSummary;
  thresholds: Record<string, number | boolean>;
  cut: { loads: string[]; designs: string[] };
  stats: { n_factorizations: number; n_solves: number; seconds: number };
  warnings: XcompareWarning[];
  /** v0.25.4 §8.2: 출처 일치 판정(출처 ≥ 2 계산한 문서만) */
  source_compare?: XcompareSourceAgree | null;
}

export interface XcompareSourceAgree {
  a?: string;
  b?: string;
  verdict: "same" | "partial" | "diff" | "na";
  best_a?: string | null;
  best_b?: string | null;
  rows_n?: number;
  rows_flip?: { load: string; best_a: string | null; best_b: string | null }[];
}

/** xcompare_sources.json 그대로(esl/xcompare_sources/1) — GET …/xcompare/sources */
export interface XcompareSourceItem {
  key: string;
  label: string;
  short: string;
  status: XcompareStatus;
  reason?: XcompareReason | null;
  file: string;
  /** status ≠ ok = null(배열 없음) */
  npz: string | null;
  n_loads: number;
  n_loads_ok: number;
  n_cells_ok: number;
  n_cells_ref: number;
}
export interface XcompareSourcesOut {
  schema: string;
  created_at: string | null;
  default: string;
  effective: string;
  order: string[];
  items: XcompareSourceItem[];
  agree: (XcompareSourceAgree & { a: string; b: string })[];
  /** S-SRC 문장(글자 원본 — 전 노드 보기에서는 목록 위 꼬리표 1줄) */
  sentence: XcompareSentence | null;
  stats: { seconds: number; n_factorizations: number };
}

export interface XcompareGrid {
  nx: number;
  ny: number;
}

export interface XcompareRange {
  /** 요청 칸 공통 max |F_n|(발산 ±F) */
  F: number;
  /** 요청 칸 공통 max u(순차 0..u) */
  u: number;
}

export interface XcompareFieldPin {
  xi: number | null;
  eta: number | null;
}

export interface XcompareFieldCell {
  load: string;
  design: string;
  /** [i][j] 셀 법선 성분 F_n (발산) */
  F_n: number[][];
  F_xi: number[][];
  F_eta: number[][];
  /** [i][j] 강체 제거 변위 셀 평균 크기 ‖u‖ (순차) */
  u: number[][];
  pin: XcompareFieldPin | null;
  /** 설계안 외곽 선분 [[[ξ0, η0], [ξ1, η1]], …] (정규화 좌표 0..1) */
  outline: number[][][];
}

/** GET /library/analyses/{id}/xcompare/fields?cells=<load>:<design>[,…] — range 는 요청한 칸 공통 */
export interface XcompareFieldsOut {
  grid: XcompareGrid;
  range: XcompareRange;
  cells: XcompareFieldCell[];
}

/** 덱 하중 구성: 설정·적용 모드, subcase 수, max_cases 초과 자동 축소 여부, 제외 씬(사유) */
export interface DeckSummary {
  requested: OptdeckCases;
  mode: OptdeckCases;
  reduced: boolean;
  max_cases: number;
  n_cases: number;
  n_subcases: number;
  n_excluded: number;
  excluded: { entry_id: string; scene: string | null; reason: string }[];
}

export interface AnalysisOut {
  id: string;
  project_id: string;
  title?: string | null;
  target_entry_id?: string | null;
  filters: AnalysisFilters;
  options: AnalysisOptions;
  entry_ids: string[];
  n_entries: number;
  /** 연동 작업(LIB_ANALYZE) 상태, 작업이 없으면 NONE */
  status: JobState | "NONE";
  job_id?: string | null;
  job?: JobOut | null;
  result?: AnalysisResult | null;
  /** v0.10.0 §7.5: 필터 기반 분석에서 부적격이라 뺀 항목 수(0이면 생략) */
  excluded_ineligible?: number | null;
  dir_rel: string;
  folder_path: string;
  result_rel?: string | null;
  report_rel?: string | null;
  optdeck_rel?: string | null;
  created_by: string;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  /** v0.19.0 ITEM_DELETE §1: 삭제 권한(등록자·전역 관리자)만 반영 */
  can_delete: boolean;
  /** 비종료 job·검증 낙하·SCX 제출이 있을 때 짧은 사유(없으면 null) */
  delete_blocked: string | null;
}
export type Analysis = AnalysisOut;

/** GET /library/analyses/{id}/files — 다운로드는 GET /library/analyses/{id}/download?rel= */
export interface AnalysisFileOut {
  rel: string;
  kind: "report" | "optdeck" | "analysis" | "log" | "other";
  size: number;
  path: string;
  downloadable: boolean;
}

// ---------------------------------------------------------------- 설계 버전 비교 (comparisons, §12.2)
export interface ComparisonFilters {
  inch?: number[] | null;
  drop_type?: string[] | null;
  drop_class?: string[] | null;
  orient?: string[] | null;
  scenario?: string[] | null;
  verdict?: string[] | null;
}

export interface ComparisonOptions {
  cos_min?: number | null;
  n_representative?: number | null;
}

/** POST /library/comparisons — 기준 버전이 없으면 비교 버전 직전(서버 자연 정렬) */
export interface ComparisonCreate {
  project_id: string;
  model: string;
  new_version: string;
  base_version?: string | null;
  title?: string | null;
  filters?: ComparisonFilters;
  options?: ComparisonOptions;
}

export type ComparisonVerdict = "CONVERGED" | "ITERATE";

export interface ComparisonQuality {
  verdict: string | null;
  hotspot1_rel_err: number | null;
  field_p90: number | null;
}

/** comparisons.result.scenes[] (워커 _compare_summary) */
export interface ComparisonScene {
  label: string;
  base_entry: string;
  new_entry: string;
  cos: number;
  force_ratio: number | null;
  hotspot_shift: number | null;
  eps_ratio: number | null;
  quality_base: ComparisonQuality;
  quality_new: ComparisonQuality;
  changed: boolean;
  reasons: string[];
}

interface Range3 {
  min: number | null;
  max: number | null;
  mean: number | null;
}

/** 판정 기준(§12.4: cos_min 기본 0.95, 셀당 노드 하한 64, coarsen false|half) */
export interface ComparisonCriteria {
  cos_min: number;
  rep_same: boolean;
  min_nodes_per_cell?: number;
  coarsen?: false | "half";
}

/** 셀당 노드 해상도(§12.4): ok | warn(< min_nodes_per_cell) | low(< 16, 판정 신뢰 낮음) | unknown */
export type ComparisonReliability = "ok" | "warn" | "low" | "unknown";

export interface ComparisonResolution {
  nodes_per_cell_min: number | null;
  nodes_per_cell_base_min: number | null;
  nodes_per_cell_new_min: number | null;
  min_nodes_per_cell: number;
  low_trust_below: number;
  level: ComparisonReliability;
  label: string;
  coarsen: false | "half";
  coarsen_applied: boolean;
  feature_grid: { nx: number; ny: number };
}

export interface ComparisonResult {
  convergence: {
    verdict: ComparisonVerdict;
    label: string;
    converged: boolean;
    criteria: ComparisonCriteria;
    reliability?: ComparisonReliability;
    reliability_label?: string;
    reasons: string[];
    changed_scenes: { label: string; base_entry: string; new_entry: string; cos: number; reasons: string[] }[];
  };
  aggregate: {
    n_paired: number;
    cos_min: number;
    cos_mean: number;
    argmin_cos: string;
    force_ratio: Range3;
    eps_ratio: Range3;
    hotspot_shift: Range3;
    n_below_cos: number;
    n_verdict_changed: number;
    n_changed: number;
  };
  criteria: ComparisonCriteria;
  resolution?: ComparisonResolution | null;
  n_base: number;
  n_new: number;
  n_paired: number;
  representatives: {
    k: number;
    rep_same: boolean;
    /** medoid_cos = 짝 medoid cos ≥ cos_min, base_kept = 기준 대표가 새 버전에서도 거의 최적 */
    rep_basis?: "medoid_cos" | "base_kept" | null;
    medoid_id_same?: boolean;
    partition_same: boolean;
    partition_agreement: number;
    base_reps_cost_excess?: number;
    matching: unknown[];
  };
  scenes: ComparisonScene[];
  unpaired: { base_only: { label: string; entry_id: string }[]; new_only: { label: string; entry_id: string }[] } | null;
  warnings: string[];
}

export interface ComparisonOut {
  id: string;
  project_id: string;
  title?: string | null;
  model: string;
  base_version: string;
  new_version: string;
  filters: ComparisonFilters;
  options: ComparisonOptions;
  base_entry_ids: string[];
  new_entry_ids: string[];
  n_paired: number;
  /** 연동 작업(LIB_COMPARE) 상태, 작업이 없으면 NONE */
  status: JobState | "NONE";
  verdict?: ComparisonVerdict | null;
  job_id?: string | null;
  job?: JobOut | null;
  result?: ComparisonResult | null;
  result_rel?: string | null;
  report_rel?: string | null;
  dir_rel: string;
  folder_path: string;
  created_by: string;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  /** v0.19.0 ITEM_DELETE §1: 삭제 권한(등록자·전역 관리자)만 반영 */
  can_delete: boolean;
  /** 비종료 job·검증 낙하·SCX 제출이 있을 때 짧은 사유(없으면 null) */
  delete_blocked: string | null;
}

// ---------------------------------------------------------------- P3-UX (계약 esl_p3_ux.md §1~§3)
/** POST /uploads 파일 항목. rel = "rad/<상대경로>" 또는 "results/<상대경로>" */
export interface UploadFileIn {
  rel: string;
  size: number;
  sha256?: string | null;
  /** v0.6.0 §4.6: .h3d 에만. PC 도구가 보내는 압축 모드 메타(브라우저는 보내지 않음) */
  meta?: H3dMeta | null;
}
/** v0.6.0 계약 esl_upload_speed.md §4.6 결과 종류(openapi UploadResultKind) */
export interface UploadResultKind {
  type: string;
  layer?: string | null;
}
/** v0.6.0 계약 esl_upload_speed.md §4.6 h3d 업로드 메타(openapi UploadMeta) */
export interface UploadMeta {
  kind: "h3d_slim" | "h3d_original";
  v?: number;
  source_name?: string | null;
  source_bytes?: number | null;
  source_mtime?: string | null;
  /** 슬림 크기(= 파일 size) */
  slim_bytes?: number | null;
  hvtrans_sec?: number | null;
  hvtrans_version?: string | null;
  cfg?: string | null;
  cfg_sha256?: string | null;
  part_id?: number | null;
  part_title?: string | null;
  results?: UploadResultKind[] | null;
  frames?: "all" | null;
  tool_version?: string | null;
}
/** 화면용 별칭(응답의 meta·h3d_meta·input_h3d_meta 는 서버가 그대로 돌려준 UploadMeta) */
export type H3dMeta = UploadMeta;
export interface UploadCreate {
  project_id: string;
  name: string;
  files: UploadFileIn[];
  /** v0.6.0: 시작한 클라이언트(esl-web = 브라우저, esl-pc = PC 도구) — UploadOut.client 로 돌려준다 */
  client?: UploadClient | null;
}
export interface UploadClient {
  name: string;
  version: string;
}
/** UploadOut.client(없으면 null: 구 세션·client 미지정) */
export interface UploadClientOut {
  name: string;
  version: string;
}
export interface UploadChunkOut {
  index: number;
  /** 연속 앞부분 바이트 */
  received: number;
  /** v0.6.0 프로토콜 2: 받은 청크 바이트 합 */
  received_total?: number | null;
  chunk?: number | null;
  duplicate?: boolean;
  done: boolean;
  sha256?: string | null;
}
export interface UploadFileOut {
  index: number;
  rel: string;
  size: number;
  /** 연속 앞부분 바이트(프로토콜 1 의미 유지) */
  received: number;
  done: boolean;
  sha256?: string | null;
  sha256_expected?: string | null;
  /** v0.6.0 프로토콜 2 — 받은 바이트 합, 받은 청크 번호 범위 [a,b), 청크 수, 제거 여부, 메타 */
  received_total?: number;
  chunks?: [number, number][];
  n_chunks?: number;
  removed?: boolean;
  meta?: H3dMeta | null;
  /** v0.11.0: scx = SCX 드라이브에서 워커가 받은 파일(브라우저 PUT 409 UPLOAD_SCX_MANAGED) */
  source?: "browser" | "scx";
  /** v0.11.0 source scx: SCX 드라이브 경로(루트 기준) */
  drive_rel?: string | null;
}
/** complete 검사 결과(UploadOut.result 에도 저장) */
export interface UploadCheckOut {
  ok: boolean;
  rad_path?: string | null;
  h3d_path?: string | null;
  results_dir?: string | null;
  parts?: RadPart[];
  missing_includes?: string[];
  problems?: string[];
  /** v0.6.0: h3d 파일의 업로드 메타(없으면 null) */
  h3d_meta?: H3dMeta | null;
  /** v0.8.0: rad include 중 이전 런 상태 파일(.sta/.str) */
  state_includes?: Record<string, unknown>[];
  /** v0.11.0 SCX 드라이브에서 받은 세션만: {root, rad_rel, h3d_rel, missing_specs} (rel 은 루트 기준) */
  scx?: UploadScx | null;
}
/** v0.11.0 UploadCheckOut.scx (스키마는 자유 객체 — 키 대조 대상 아님) */
export type UploadScx = {
  root?: string;
  rad_rel?: string;
  h3d_rel?: string;
  /** 받지 못한 include: spec(rad 안 원문), src(참조한 파일, 루트 기준), reason */
  missing_specs?: { spec: string; src: string | null; reason: string }[];
} & Record<string, unknown>;
export interface StateInclude {
  rel: string | null;
  spec: string;
  kinds: ("geometry" | "initial")[];
  found: boolean;
}
export interface UploadCompleteOut extends UploadCheckOut {
  upload_id: string;
  state: "OPEN" | "COMPLETED";
}
export type UploadState = "OPEN" | "COMPLETED" | "CANCELED" | "STALE";
/** POST /uploads·GET /uploads/{id}·POST …/files·DELETE 응답 */
export interface UploadOut {
  upload_id: string;
  project_id: string;
  name: string;
  state: UploadState;
  dir_path: string;
  chunk_size: number;
  total_bytes: number;
  received_bytes: number;
  /** v0.6.0: 2 = 병렬·위치 지정 쓰기. 없거나 1 = 순차(구 서버·업그레이드 전 세션) */
  protocol?: 1 | 2;
  max_parallel?: number;
  /** v0.6.0: 마지막 complete 검사 문제 수(problems + missing_includes) */
  problems_count?: number;
  /** v0.6.0: 시작한 클라이언트 — esl-pc 면 'PC에서 올림', 아니면 '브라우저에서 올림' */
  client?: UploadClientOut | null;
  files: UploadFileOut[];
  result?: UploadCheckOut | null;
  backup_path?: string | null;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
}
export interface UploadFilesAdd {
  files: UploadFileIn[];
}
/** 하위 호환 별칭 */
export type CaseCreateP3 = CaseCreate;

/** POST /paths/inspect purpose H3D(자유 형식): 크기·헤더 검사 */
export interface InspectH3dResult {
  normalized_path: string;
  ok: boolean;
  problems: string[];
  size: number;
  mtime: number;
}

// ---------------------------------------------------------------- PC 연결 코드·토큰(§9.1, /client-tokens*)
export interface ClientCodeCreate {
  project_id: string;
}
export interface ClientCodeOut {
  code: string;
  project_id: string;
  expires_at: string;
}
export interface ClientExchange {
  code: string;
  device_name: string;
}
export interface ClientUser {
  user_id: string;
  username: string;
  display_name: string;
}
export interface ClientProject {
  id: string;
  name?: string | null;
}
export interface ClientExchangeOut {
  token: string;
  token_id: string;
  user: ClientUser;
  project: ClientProject;
  expires_at: string;
}
export type ClientTokenState = "ACTIVE" | "EXPIRED" | "REVOKED";
export interface ClientTokenOut {
  id: string;
  token_prefix: string;
  project_id: string;
  project_name?: string | null;
  device_name: string;
  user_id: string;
  username: string;
  created_at: string;
  expires_at: string;
  last_used_at?: string | null;
  revoked_at?: string | null;
  state: ClientTokenState;
}
/** 서버 폴더 찾아보기(§1.2, §6). hint "h3d" = 서버 추출 입력 */
export type BrowseHint = "rad" | "results" | "h3d";
export interface BrowseRoot {
  index: number;
  label: string;
  path: string;
  kind: "input" | "upload" | "spdm";
  writable: boolean;
}
export interface BrowseEntry {
  name: string;
  type: "dir" | "file";
  size?: number | null;
  mtime: number;
  hint?: BrowseHint | null;
}
export interface BrowseOut {
  roots: BrowseRoot[];
  root?: number | null;
  /** 루트 기준 상대경로 */
  path: string;
  abs_path?: string | null;
  parent?: string | null;
  /** 지금 폴더 자체의 힌트(결과 폴더면 "results") */
  hint?: "results" | null;
  entries: BrowseEntry[];
  total: number;
  offset: number;
  limit: number;
  truncated: boolean;
}
/** GET /version */
export interface VersionOut {
  version: string;
  commit: string | null;
  built_at: string | null;
  /** v0.6.0: 공개 설정. upload_slim_hint_gb = 이 크기(GB) 초과 h3d 에 압축 모드 안내(0 = 끔, 없으면 5) */
  ui?: { upload_slim_hint_gb?: number; library_export_enabled?: boolean; library_export_max_entries?: number; /** v0.24.5 화면에서 숨길 하중 출처 키(설정 ui.hidden_sources) — 없으면 숨김 없음 */ hidden_sources?: string[] };
}
export type ChangelogSection = "추가" | "변경" | "수정";
/** GET /changelog 원소 */
export interface ChangelogEntry {
  version: string;
  date?: string | null;
  sections: Partial<Record<ChangelogSection, string[]>>;
}

// ---------------------------------------------------------------- v0.5.8 3D 하중 보기 (계약 esl_3d_load.md §3.6·§4)
export interface View3dValuesArray {
  /** fn(int16, N, 부호) · fmag(uint16, N) · u(int16×3, mm) · pa(uint16, 면압 |Fn|/A MPa — 사용자 결정 2026-10-28)
   *  · v0.25.1 씬 값 파일만 c(int16, C 기여도 N·mm) · dc(int16, 차이 — 안 묶음만) */
  key: "fn" | "fmag" | "u" | "pa" | "c" | "dc";
  dtype: "int16" | "uint16";
  comps: number;
  offset: number;
  scale: number | number[];
}
export interface View3dTopRow {
  rank: number;
  node_id: number;
  vertex: number;
  x: number;
  y: number;
  z: number;
  fx: number;
  fy: number;
  fz: number;
  mag: number;
  fn: number;
  /** 면압 |Fn|/A (MPa) */
  pa: number;
  is_support: boolean;
}
export interface View3dClusterRow {
  label: string;
  n_nodes: number;
  center: number[];
  u_center: number[];
  r: number[];
  r_mag: number;
  sum_abs: number;
  cancel: number;
  m: number[];
  m_mag: number;
  min_node_id: number;
}
export interface View3dCluster {
  k_actual: number;
  rows: View3dClusterRow[];
}
export interface View3dSupport {
  node_id: number;
  vertex: number;
  dof: string;
  x0: number[];
  /** v0.24.9 지그 표식 방식(esl_bead_pos_u.md §10.2) — 없으면 옛 파일(dof 문자열 기호) */
  kind?: "tie_fixed" | "tie_disp" | "tie_spring" | "aux_inplane" | "support321" | null;
  /** 구속 방향(통합 형식 INT-1 — 코어 esl.mech.jig_bc.support_marks_full 그대로): 행 방향 단위 벡터 [[x,y,z],…](법선 1개·꺾임 2개·면내 1~2개). support321 = 없음 */
  dirs?: number[][] | null;
  /** 값(INT-1, dirs 와 같은 순서): tie_fixed 0 · tie_disp [g…](mm) · tie_spring {k: [N/mm…], g: [mm…]} · aux_inplane [지정값…](mm) · support321 = 없음 */
  val?: number | number[] | { k: number[]; g: number[] } | null;
  /** v0.25.2 §4.3: "force" = 체결부가 아닌 곳에 강제로 붙인 노드(옛 manifest·강제 아님 = 없음) */
  via?: "force" | null;
}
/** v0.25.2 §4.3·§6.3 map.tie.marks 그대로 — 강제·못 붙임 체결부 묶음. x = Case 체결부 중심(형상 전역 좌표), dist = 옮긴 거리(mm), n = 묶음 노드 수 */
export interface View3dTieMark {
  q: number;
  via: "force" | "miss";
  /** Case 체결부 중심(형상 전역 좌표) */
  x: number[];
  /** 통합 INT(코어 구현 사실): 붙인 노드 면적 가중 중심(형상 전역 — force 만). 선 = x → to */
  to?: number[] | null;
  /** 옮긴 거리 mm(force) — miss 는 null */
  dist: number | null;
  n: number;
  far: boolean;
}
export interface View3dRange {
  max: number;
  p99?: number | null;
}
export interface View3dBBox {
  min: number[];
  max: number[];
  diag: number;
}
export interface View3dFile {
  name: string;
  bytes: number;
}
export interface View3dLod {
  name: string;
  bytes: number;
  n_vertices: number;
}
export interface View3dValues {
  name: string;
  bytes: number;
  arrays: View3dValuesArray[];
}
export interface View3dRanges {
  /** 면압 MPa (표면 색 기본 범위) */
  pa: View3dRange;
  fn_abs: View3dRange;
  fmag_max: number;
  u_max: number;
}
export interface View3dClusterSet {
  k_actual: number;
  rows: View3dClusterRow[];
}
/** GET /esl-runs/{id}/view3d — 파일 URL 은 API 루트 기준 경로(접두 /esl/api 없음) */
export interface View3dOut {
  schema: string;
  builder_version: number;
  key: string;
  esl_run_id: string;
  n_nodes: number;
  n_elems: number;
  n_tris: number;
  units: string;
  force_unit: string;
  pressure_unit: string;
  up: string;
  bbox: View3dBBox;
  plate_normal: number[];
  geometry: View3dFile;
  lod?: View3dLod | null;
  values: View3dValues;
  ranges: View3dRanges;
  sum_f: number[];
  sum_m: number[];
  moment_center: number[];
  supports: View3dSupport[];
  /** v0.25.2 §4.3: 강제·못 붙임 체결부 표식 자료(지그 응답 3D 만 — 없으면 옛 그림 그대로) */
  tie_marks?: View3dTieMark[] | null;
  /** v0.25.2(통합 INT): 먼 강제 임계 mm(= map.tie.force.far_mm, 설정 tie_force_far_warn_mm 기록 값) — 범례 문구용. 없으면 숫자 없이 표기 */
  tie_far_mm?: number | null;
  top: View3dTopRow[];
  clusters: Record<string, View3dClusterSet>;
  created_at: string;
  geometry_url: string;
  lod_url?: string | null;
  values_url: string;
}
/** v0.25.1 씬 manifest 범위(View3dRanges + 선택 키 c·dc — 새 키는 씬 manifest 에만) */
export interface View3dSceneRanges extends View3dRanges {
  c?: Record<string, unknown> | null;
  dc?: Record<string, unknown> | null;
}
/** GET /doe/studies/{sid}/view3d-scene/{src}/{did}/{entry_id}/manifest.json — View3dOut + 선택 키 c·dc·pins·ranges.c·ranges.dc(계약 §2.3·§15.1 #1) */
export interface View3dSceneOut extends View3dOut {
  c?: Record<string, unknown> | null;
  dc?: Record<string, unknown> | null;
  pins?: Record<string, unknown> | null;
  ranges: View3dSceneRanges;
  /** 통합 INT-12: 형상 파일 캐시 키 = 묶음 key(씬과 무관 — 씬을 바꿔도 형상 URL 같음) */
  geometry_key?: string | null;
}

/** v0.24.3 ④ 검증 출처(esl_validate_sources.md §7.2) — GET /validations/{id}/sources · /cases/{id}/validations/sources */
export interface ValidationSourceRow {
  key: string;
  /** 이 출처의 검증 결과가 있음(판정 PASS·FAIL·판정 불가) */
  available: boolean;
  code: string | null;
  reason: string | null;
  status: ValidationStatus | null;
  fail_reasons: string[];
  undetermined_reason: string | null;
  /** v0.24.5: 이 행의 판정 체계(disp_primary/2 = 단계 판정·MAC, 그 밖 = 옛 단일 기준). 옛 서버 = 없음 */
  scheme?: string | null;
  /** v0.24.5: 조건부 PASS 사유 코드. 옛 서버 = 없음 */
  cond_reasons?: string[];
  /** judge = 반력도 판정 · info = 지지 반력(정보) */
  reaction_role: "judge" | "info" | null;
  /** 이 출처의 반력 불합격 허용치(상대, 판정에 쓴 값 — 출처별 설정 validation.sources.reaction_tol, 없으면 공통 기준) */
  reaction_tol: number | null;
  reaction_tol_key: string | null;
  /** 반력 주의 문턱(validation.sources.reaction_warn) — 초과 ~ 허용치 이하 = PASS + 주의 */
  reaction_warn: number | null;
  reaction_warned: boolean | null;
  /** 하중 프레임·지지·균형·응답 한 줄(탭 툴팁) */
  cond_text: string | null;
  /** 변위 비교 설명 줄 */
  note: string | null;
  limits: string[];
  limit_text: string[];
  /** false = '비교용 아님' 한계 포함, null = 알 수 없음 */
  comparable: boolean | null;
}
export interface ValidationSourcesOut {
  validation_id: string;
  default: string;
  rows: ValidationSourceRow[];
}
/** v0.24.4 P3 출처 하중 등급(esl_jig_case.md §9) — 나쁜 쪽이 뒤: PASS < CONDITIONAL(v0.24.5 조건부 PASS) < caution < not_comparable < UNDETERMINED < FAIL < NO_RESULT */
export type LoadGrade = "PASS" | "CONDITIONAL" | "caution" | "not_comparable" | "UNDETERMINED" | "FAIL" | "NO_RESULT";
/** v0.24.4 P3 항목 출처 1행: ④ 검증 출처 행 + 출처 하중 존재·등급 */
export interface EntrySourceRow extends ValidationSourceRow {
  load_available: boolean;
  load_code?: string | null;
  load_reason?: string | null;
  grade: LoadGrade;
  flags: LoadGrade[];
  /** 비드 최적화로 전달 불가한 하중이면 "LOAD_SOURCE_UNSUPPORTED" + 사유(생성 422 와 같은 규칙 — 미리 안내). 옛 서버 = 없음 */
  opt_code?: string | null;
  opt_reason?: string | null;
}
/** v0.24.4 P3 묶음 판정 GET /library/entries/sources?ids= (검증 없는 항목 = 모든 행 available false·code VAL_SRC_NOT_RUN, validation_id null) */
export interface EntrySourcesItem {
  entry_id: string;
  validation_id?: string | null;
  rows: EntrySourceRow[];
}
export interface EntrySourceEntry {
  entry_id: string;
  validation_id?: string | null;
  status?: ValidationStatus | null;
  comparable?: boolean | null;
  grade: LoadGrade;
  flags: LoadGrade[];
  limits: string[];
  load_available: boolean;
  load_code?: string | null;
  load_reason?: string | null;
}
export interface EntrySourceSummary {
  key: string;
  label?: string | null;
  worst: LoadGrade;
  n: number;
  unavailable_entry_ids: string[];
  needs_confirm: boolean;
  entries: EntrySourceEntry[];
}
export interface EntrySourcesOut {
  ids: string[];
  items: EntrySourcesItem[];
  sources: EntrySourceSummary[];
}
/** v0.24.4 P3 스냅샷 load_source_check(esl_jig_case.md §9) */
export interface LoadSourceCheckEntry {
  entry_id: string;
  status: ValidationStatus | null;
  comparable: boolean | null;
  validation_id: string | null;
}
export interface LoadSourceCheck {
  key: string;
  entries: LoadSourceCheckEntry[];
  worst: LoadGrade | null;
}
export interface ValidationSourcesHistItem {
  validation_id: string;
  rows: ValidationSourceRow[];
}
export interface ValidationSourcesHistOut {
  case_id: string;
  items: ValidationSourcesHistItem[];
}

/** v0.24.1 3D 하중 출처(esl_view3d_sources.md §5.3) — GET /esl-runs/{id}/view3d/sources */
export type View3dRigid = "kabsch" | "linear";
export interface View3dSourceRow {
  key: string;
  available: boolean;
  code: string | null;
  reason: string | null;
  /** 응답·오차(재현) 보기 가능 */
  resp: boolean;
  resp_code: string | null;
  resp_reason: string | null;
  rigid: View3dRigid | null;
}
export interface View3dSourcesOut {
  esl_run_id: string;
  default: string;
  rows: View3dSourceRow[];
}
export interface View3dReconArray {
  key: "tgt" | "fit" | "err";
  dtype: "int16";
  comps: number;
  offset: number;
  scale: number[];
}
export interface View3dReconRanges {
  tgt_max: number;
  fit_max: number;
  err_max: number;
}
/** 스터디 폴더 recon.json = View3dReconOut 에서 values_url 만 없음 */
export type DoeReconFile = Omit<View3dReconOut, "values_url">;
/** GET /esl-runs/{id}/view3d/recon?src= */
export interface View3dReconOut {
  schema: "esl/view3d_recon/1" | string;
  recon_version: number;
  key: string;
  src: string;
  esl_run_id: string;
  n_nodes: number;
  rigid: string;
  bytes: number;
  arrays: View3dReconArray[];
  ranges: View3dReconRanges;
  mac: number | null;
  umax_tgt: number;
  umax_fit: number;
  umax_err: number | null;
  values_url: string;
}

// ---------------------------------------------------------------- v0.7.0 비드 최적화 서버 실행 (esl_opt_run.md §5.2)
// 기준 = 백엔드 openapi(components.schemas) — 인터페이스 이름 = 스키마 이름(check:api 대조). 자유 형식(dict) 필드는
// 백엔드 서비스(api/services/opt*.py)·코어(esl/opt/mesh_check.py·select.py·post.py)·워커(register.py) 실제 값 기준.
export type OptScenario = "S1" | "S2";
export type LoadStrategy = "A" | "B" | "C";
export type ObjectiveNorm = "abs" | "rel";
/** 사각형 기준 모서리: a0b0 좌하 · a1b0 우하 · a0b1 좌상 · a1b1 우상 (ξ 오른쪽, η 위) */
export type RectCorner = "a0b0" | "a1b0" | "a0b1" | "a1b1";

export interface OptMethodSource {
  title: string;
  authors?: string | null;
  url?: string | null;
  note?: string | null;
}
/** resources/opt_method_sources.json (§9.1) — 문구·링크 원본 1곳(파일을 못 읽으면 서버가 {error} 를 준다) */
export interface OptMethodSources {
  version: string;
  summary_ko: string[];
  strategies: Record<LoadStrategy, string>;
  objective_norms: Record<ObjectiveNorm, string>;
  sources: OptMethodSource[];
  error?: string;
}

export interface OptSizeSettings {
  tol_rel: number;
  plate_tol_rel: number;
  require_inch: boolean;
}
export interface OptBeadSettings {
  /** 경사(°) */
  angle: number;
  /** 최소 폭(mm) */
  min_width: number;
  /** 높이(mm) */
  height: number;
}
export type OptBead = OptBeadSettings;
export interface OptKeepoutAutoSettings {
  hole_radius_mm: number;
  edge_band_mm: number;
}
export interface OptLoadsSettings {
  default_objective_norm: ObjectiveNorm;
  default_strategy: LoadStrategy;
  mac_merge: number;
  max_cases: number;
  default_k: number;
}
export interface OptSettingsOut {
  /** v0.24.4 P3 설정 opt_run.load_source_default(기본 "full") */
  load_source_default?: string | null;
  enabled: boolean;
  solver_ready: boolean;
  solver_reason?: string | null;
  size: OptSizeSettings;
  bead_defaults: OptBeadSettings;
  keepout_auto: OptKeepoutAutoSettings;
  loads: OptLoadsSettings;
  method_sources: OptMethodSources;
  max_rects: number;
  max_entries: number;
  template_max_elems: number;
  template_ext: string[];
  max_preview_points: number;
}

export interface MeshPid {
  pid: number;
  title?: string | null;
  n_elems: number;
  thickness?: number | null;
  E?: number | null;
  nu?: number | null;
}
export type OptPid = MeshPid;
export interface SupportIn {
  node_id: number;
  /** 구속 자유도 문자열(예 "123") */
  dof: string;
}
export type OptSupport = SupportIn;
/** 검사 문제 1건(코어 mesh_check: {code, message}) */
export interface MeshIssue {
  code: string;
  message: string;
}
/** rad 파트 목록(코어 list_parts) */
export interface MeshPart {
  id: number;
  title: string;
  n_elems: number;
  [k: string]: unknown;
}

export interface MeshCheckOut {
  upload_id: string;
  ok: boolean;
  sha256: string;
  format?: "rad" | "fem" | null;
  file_name: string;
  parts?: MeshPart[];
  part_title?: string | null;
  mesh: { n_nodes: number; n_elems: number; n_quad: number; n_tria: number; unsupported: Record<string, number> };
  pids?: MeshPid[];
  frame: { L_xi: number | null; L_eta: number | null; z_range: number[] | null; warnings: string[] };
  quality: { errors: MeshIssue[]; warnings: MeshIssue[]; metrics: Record<string, unknown> };
  supports_auto?: SupportIn[];
}
export interface TemplateCheckIn {
  project_id: string;
  upload_id: string;
  part_title?: string | null;
}
export interface TemplateIn {
  project_id: string;
  upload_id: string;
  sha256: string;
  part_title?: string | null;
  title: string;
  inch?: number | null;
  description?: string | null;
}
export type TemplateStatus = "ACTIVE" | "ARCHIVED";
export interface TemplateOut {
  id: string;
  title: string;
  inch?: number | null;
  description: string;
  format: "rad" | "fem";
  file_name: string;
  part_title?: string | null;
  sha256: string;
  n_nodes: number;
  n_elems: number;
  L_xi: number;
  L_eta: number;
  /** [z_min, z_max] mm */
  z_range: number[];
  pids: MeshPid[];
  quality_warnings?: MeshIssue[];
  supports_auto?: SupportIn[];
  status: TemplateStatus;
  n_runs: number;
  created_by: string;
  created_by_name: string;
  created_at: string;
  archived_at?: string | null;
  can_delete: boolean;
}
/** v0.19.0 ITEM_DELETE §1 (schemas.py 와 필드명 동일 — 바꾸지 말 것) */
export type DeleteKind = "DOE" | "OPT" | "ANALYSIS" | "COMPARE";
export interface DeleteBlockOut {
  code: string;
  message: string;
  job_id: string | null;
  job_type: string | null;
  state: string | null;
  verify_drop_id: string | null;
}
export interface DeleteFolderOut {
  rel: string;
  exists: boolean;
}
export interface DeleteCheckOut {
  kind: DeleteKind;
  id: string;
  title: string;
  can_delete: boolean;
  blocked: DeleteBlockOut[];
  n_jobs: number;
  n_verify_drops: number;
  n_opt_unlinked: number;
  folders: DeleteFolderOut[];
}
export interface DeleteOut {
  deleted: boolean;
  kind: DeleteKind;
  id: string;
  purge: "PENDING" | "ABSENT";
  deletion_id: string;
  n_jobs: number;
  n_verify_drops: number;
  n_opt_unlinked: number;
}
export interface TemplateDeleteOut {
  deleted: boolean;
  archived: boolean;
}

export interface S1CheckIn {
  project_id: string;
  entry_ids: string[];
}
export interface S1Base {
  entry_id: string;
  case_id: string;
  case_title?: string | null;
  part_title?: string | null;
  rad_file_name?: string | null;
  n_nodes?: number | null;
  n_elems?: number | null;
  topo_sha256?: string | null;
  pids?: MeshPid[];
  supports?: SupportIn[];
}
export type S1CheckBase = S1Base;
/** reason(서버 _same_model_rows): TOPOLOGY(노드·요소 연결 다름) · MODEL_INFO_MISSING(모델 정보 없음) */
export interface S1EntryRow {
  entry_id: string;
  same_model: boolean;
  reason?: string | null;
}
export interface S1CheckOut {
  base: S1Base;
  entries: S1EntryRow[];
  /** v0.8.0 정보 경고 {code, message} (S1_BASE_CUMULATIVE) */
  warnings?: Record<string, unknown>[];
}

export type XY = [number, number];
export interface PlanViewFrame {
  /** mm */
  a_range: XY;
  b_range: XY;
}
export interface PlanViewElems {
  n_total: number;
  decimated: boolean;
  /** [a, b, pid] */
  points: [number, number, number][];
}
export type AutoKeepoutKind = "hole" | "edge";
export interface PlanViewAuto {
  hole_radius_mm: number;
  edge_band_mm: number;
  /** 자동 영역 경계 루프 — 같은 kind 끼리 evenodd 로 칠한다 */
  polygons: XY[][];
  /** polygons 와 같은 길이(구멍/가장자리). 길이가 다르면(구 캐시) 화면은 구분 없이 칠함 */
  kinds?: AutoKeepoutKind[];
  counts?: Record<string, number>;
}
export interface PlanViewOut {
  key: { template_id?: string | null; topo_sha256?: string | null };
  frame: PlanViewFrame;
  outline: XY[];
  holes: XY[][];
  elems: PlanViewElems;
  auto_keepout: PlanViewAuto;
  warnings?: string[];
}

export interface RectIn {
  name?: string | null;
  corner: string;
  x_mm: number;
  y_mm: number;
  w_mm: number;
  h_mm: number;
}
export interface KeepoutRectOut {
  name: string;
  corner: RectCorner;
  x_mm: number;
  y_mm: number;
  w_mm: number;
  h_mm: number;
}
/** 화면 편집 값(이름 필수·기준 모서리 4종) — 서버 RectIn 으로 그대로 보낼 수 있다 */
export type KeepoutRect = KeepoutRectOut;
export interface KeepoutAuto {
  hole?: boolean;
  edge?: boolean;
}
export interface KeepoutIn {
  rects?: RectIn[];
  auto?: KeepoutAuto;
}
export interface KeepoutSetIn {
  template_id?: string | null;
  topo_sha256?: string | null;
  /** 갱신 시 필수 */
  version?: number | null;
  rects?: RectIn[];
  auto?: KeepoutAuto;
}
export interface KeepoutSetOut {
  id: string;
  key: { template_id?: string | null; topo_sha256?: string | null };
  version: number;
  rects: KeepoutRectOut[];
  auto: { hole: boolean; edge: boolean };
  frame: { a_range: XY; b_range: XY };
  updated_by_name: string;
  updated_at: string;
  /** 저장 frame 과 현재 대상 경계 차이 등 */
  warnings?: string[];
}

export interface BeadIn {
  angle: number;
  min_width: number;
  height: number;
}
export interface OptDesignIn {
  nondesign_pids?: number[] | null;
  bead?: BeadIn | null;
  keepout?: KeepoutIn;
}
export interface OptOptionsIn {
  /** S2 만 */
  supports?: SupportIn[] | null;
  objective_norm?: ObjectiveNorm | null;
  load_strategy?: LoadStrategy | null;
  /** C 만, 1..max_cases */
  k?: number | null;
}
export type OptRunOptions = OptOptionsIn;
export interface OptRunIn {
  /** v0.24.4 P3: 하중 출처(없으면 필드 생략 = 지금과 같음) · 경고 확인 뒤 재요청에만 load_source_ack: true */
  load_source?: string | null;
  load_source_ack?: boolean | null;
  project_id: string;
  scenario: OptScenario;
  title?: string | null;
  entry_ids: string[];
  analysis_id?: string | null;
  template_id?: string | null;
  design?: OptDesignIn;
  options?: OptOptionsIn;
}

export type LoadRowStatus = "included" | "merged" | "cluster_rep" | "clustered" | "mode_rep" | "not_selected";
export interface LoadSelectionRow {
  entry_id: string;
  scene: string | null;
  mode: DeformMode | null;
  C0: number;
  /** 덱 DOBJREF POS 값: abs = C_ref, rel = C0 */
  pos: number | null;
  umax: number | null;
  status: LoadRowStatus;
  merged_into: string | null;
  mac_to_target: number | null;
  /** 병합 대상과 반대 방향이면 -1 */
  sign: 1 | -1 | null;
  cluster: number | null;
  /** 선정된 케이스 라벨 L01… */
  label: string | null;
  /** "C0<=0"(제외) 등 */
  note?: string | null;
}
export interface LoadSelection {
  strategy: LoadStrategy;
  objective_norm: ObjectiveNorm;
  C_ref: number | null;
  k: number | null;
  mac_merge: number | null;
  max_cases: number;
  n_selected_esl: number;
  n_cases: number;
  rows: LoadSelectionRow[];
  clusters: { id: number; rep_entry_id: string; members: string[]; min_mac: number }[];
  excluded_modes: DeformMode[];
  sources_ref: string | null;
  warnings?: string[];
}
export interface OptSubcase {
  label: string;
  entry_id: string;
  C0_self: number;
  C0_os: number | null;
  C_final: number | null;
  ratio: number | null;
}
/** OPT_REGISTER 뒤 opt_runs.result = opt.json(OptResult) + files + job_id */
export interface OptResult {
  load_selection: LoadSelection;
  objective_norm: ObjectiveNorm;
  C_ref: number | null;
  converged: boolean;
  iterations: number | null;
  desmax: number;
  objective: { initial: number | null; final: number | null; history: number[] };
  subcases: OptSubcase[];
  keepout: { n_elems_auto_hole: number; n_elems_auto_edge: number; n_elems_rects: number; n_design_elems: number };
  bead: { height_max: number | null; area_frac: number | null };
  normals_flipped?: number | null;
  normals_opposite?: number | null;
  solve: { seconds: number | null; license_waits: number; reused: boolean };
  warnings: string[];
  /** 결과 파일(실행 폴더 기준 상대 경로) */
  files?: { rel: string; size: number }[];
  job_id?: string;
}
/** OPT_LOAD 뒤·완료 전 opt_runs.result = {stage:"load", load_selection} */
export interface OptLoadStageResult {
  stage: "load";
  load_selection: LoadSelection;
}
export type OptRunResult = OptResult | OptLoadStageResult;
export const isFullResult = (r: OptRunResult | null | undefined): r is OptResult => !!r && !("stage" in r) && "objective" in r;

export interface OptRunOut {
  id: string;
  project_id: string;
  scenario: OptScenario;
  title?: string | null;
  entry_ids: string[];
  analysis_id?: string | null;
  /** S1: s1-check base 와 같은 모양(서버 경로 제외) */
  base?: S1Base | null;
  template_id?: string | null;
  /** S2: 템플릿 요약 */
  template?: Pick<TemplateOut, "id" | "title" | "status" | "inch" | "L_xi" | "L_eta" | "format" | "file_name" | "n_nodes" | "n_elems"> | null;
  size?: { entries?: unknown[]; template?: unknown; warnings?: string[] } | null;
  /** 실행 스냅샷 */
  design: { bead: BeadIn; nondesign_pids: number[]; keepout: { rects: KeepoutRect[]; auto: { hole: boolean; edge: boolean } } };
  /** v0.24.4 P3 스냅샷 = options.load_source·load_source_check(옛 실행 = 키 없음) */
  options: { objective_norm: ObjectiveNorm; load_strategy: LoadStrategy; k: number | null; supports: SupportIn[] | null; load_source?: string | null; load_source_check?: LoadSourceCheck | null };
  load_strategy: LoadStrategy;
  k?: number | null;
  objective_norm: ObjectiveNorm;
  job_id?: string | null;
  job?: JobOut | null;
  /** 작업 상태(작업 없으면 "NONE") */
  state: JobState | "NONE";
  /** OPT_LOAD 뒤 부분 결과(stage "load"), 완료 뒤 OptResult — isFullResult 로 구분 */
  result?: OptRunResult | null;
  report_ready: boolean;
  dir_rel: string;
  folder_path: string;
  created_by: string;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  /** v0.19.0 ITEM_DELETE §1: 삭제 권한(등록자·전역 관리자)만 반영 */
  can_delete: boolean;
  /** 비종료 job·검증 낙하·SCX 제출이 있을 때 짧은 사유(없으면 null) */
  delete_blocked: string | null;
}
export type OptFileKind = "report" | "result" | "selection" | "deck" | "solve" | "target" | "log" | "other";
export interface OptFileOut {
  rel: string;
  kind: OptFileKind;
  size: number;
  downloadable: boolean;
}

// ---------------------------------------------------------------- v0.9.0 비드 형상 DOE (esl_bead_doe.md §10.2)
// 인터페이스 이름 = 계약 스키마 이름(check:api 대조 — 백엔드 openapi 가 나오면 맞춤). 계약에 없는 보강 칸은 "(보강)" 표시.
/** v0.14.0 compare = ④ 형상 직접 비교(esl_step_compare.md) */
/** v0.15.0 select = ① 같은 모델 + 비드 직접 선택(esl_bead_select.md BS-D-1) */
export type DoeScenario = "same" | "mesh" | "step" | "compare" | "select";
/** v0.16.2 select 초기 선택 출처(esl_bead_auto.md AD-D-1) — auto = 자동 탐지 seed, manual = 빈 선택(기본) */
export type DoeBeadSource = "auto" | "manual";
/** v0.16.2 select 기준 메시(AD-D-13) — case = ① Case 메시(기본, 키 없음), mesh = ② B 메시.
 * v0.18.0(esl_step_graph.md SG-D-1) step = ③ B STEP → ④ 메시 사다리 기준 메시(schema 2 고정) */
export type DoeSelectBase = "case" | "mesh" | "step";
/** v0.18.0 ③ select 고정 이전 방법(SG-D-13 개정 2026-11-12·15): xyz_nearest = 구멍 특징 좌표 일치 최근접 노드, xyz_fitted = 구멍 강체 맞춤 뒤 최근접 노드, ab_hole_snap = 정규화 frame + B 구멍 스냅, none = 자동 설정 없음 */
export type DoeFixedXferMethod = "xyz_nearest" | "xyz_fitted" | "ab_hole_snap" | "none";
/** v0.18.0 ③ select 평가 영역 규칙(SG-D-19) */
export type DoeRegionMode = "auto" | "a_bbox" | "largest" | "all";
export type DoeMethod = "lhs" | "halton" | "fullfact";
export type DoePhase = "PREP" | "READY" | "PREVIEW" | "PREVIEW_READY" | "RUN" | "DONE" | "FAILED";
/** v0.25.0 A = 추가 비드(가상 비드) 깊이 — paicad V(위치 V)와 다른 문자(esl_virtual_bead.md D-0.25.0-VB-13) */
export type DoeParamType = "D" | "W" | "U" | "V" | "A";
/** 안 상태(§9.2) */
export type DoeDesignStatus =
  | "READY"
  | "RUNNING"
  | "OK"
  | "SKIPPED_COLLISION"
  | "SKIPPED_FIXED"
  | "SKIPPED_GEOM"
  | "FAILED_MORPH"
  | "FAILED_MESH"
  | "FAILED_SOLVE"
  /** v0.14.0 ④ 형상 크기·정렬 불일치(SC-D-7b) */
  | "FAILED_SIZE"
  | "CANCELED";
/** 경고·정보 1건(code 는 §6.3·§8.2·§10.3 코드, message 는 서버 resources/doe_messages.json 문구) */
export interface DoeWarning {
  code: string;
  message?: string | null;
  name?: string | null;
  /** v0.16.1 select derive: "info" = 정상 안내(⚠ 개수 제외 — SR-D-25·28) */
  level?: "info" | null;
  [k: string]: unknown;
}
/** 방법·출처(원본 resources/doe_method_sources.json, GET /doe/settings.method_sources) */
export interface DoeMethodSources {
  version: string;
  summary_ko: string[];
  /** DOE 방식별 한 줄(lhs·halton·fullfact) */
  methods: Record<string, string>;
  /** 지표·민감도 설명(score·src·spearman 등, 선택) */
  metrics?: Record<string, string>;
  /** 한계(선형 비교·ESL 재분배 미반영 등, 선택) */
  limits?: string[];
  sources: OptMethodSource[];
  error?: string;
}
/** v0.20.0 순위 지표 설정 묶음(스냅샷 = 결과 응답 rank, 없으면 settings.rank) — 임계값은 여기서만 읽고 화면에 상수를 두지 않음 */
export interface DoeRankCfg {
  metric?: DoeRankMetric | null;
  lin_form?: "taylor" | "ritz" | null;
  lin_valid?: number | null;
  imbalance_warn?: number | null;
  /** 결정 A(결과의 rank 에만): 순위에 실제로 쓴 지표·다른 메시 비교 여부 */
  metric_effective?: DoeRankMetric | null;
  cross_mesh?: boolean | null;
  /** R-SM-1 결정: 1차 범위 밖이라 재풀이 C 로 대체한 안 수(lin 결과만) */
  n_fallback?: number | null;
}
/** v0.21.0 스터디 스냅샷 shape_rules(§7 — DoeStudyOut.inputs.shape_rules. 옛 스터디 = 키 없음/null = v0.20.0 화면 그대로) */
export interface DoeShapeRules {
  schema: number;
  w_partial: boolean;
  /** null = guard 꺼짐 */
  range_guard: {
    jac_min?: number;
    tria_angle_min_deg?: number;
    area_ratio_min?: number;
    max_new_fail_ratio?: number | null;
    flip_deg?: number;
    steps?: number;
    min_keep_frac?: number;
    combo?: { enabled?: boolean; full_max_vars?: number; samples?: number; max_group?: number };
    budget?: { prep_timeout_s?: number; matrix_timeout_s?: number; max_evals?: number; max_vars?: number };
  } | null;
  mesh_route: {
    relaxed_direct: { enabled: boolean; min_faces: number | null; min_step_mb: number | null };
    rank_quality: { fail_ratio: number; tria_pct: number };
  };
}
/** v0.21.0 변수 행 guard(§4.4 — 새 스냅샷의 그래프 변수만) */
export type DoeGuardState = "ok" | "limited" | "blocked" | "unchecked";
export interface DoeGuardWarp {
  limit_deg: number;
  n: number;
  max_deg: number;
  at: number;
  text?: string | null;
}
export interface DoeGuard {
  state: DoeGuardState;
  /** v0.25.0 A 행: 뒤틀린 사각 요소 정보(판정 아님 — §19.2). n = 공칭 이하 → 기준 초과로 새로 뒤틀린 수. text = n > 0 일 때 서버 문구(VB_WARP_INFO) */
  warp?: DoeGuardWarp | null;
  from: XY;
  usable: XY | null;
  /** 첫 위반 기준(inverted·jac·tri_angle·area_ratio·new_fail) */
  reason: string | null;
  value: number | null;
  combo_scale: number | null;
}
/** v0.21.0 ④ 형상 행·③ 기준 메시의 메싱 경로(§5.3) */
export interface DoeShapeRoute {
  path: "cad" | "cad_relaxed";
  reason: ("faces" | "step_mb")[];
  n_faces: number | null;
  step_mb?: number | null;
  min_faces: number | null;
  min_step_mb?: number | null;
}
/** v0.21.0 순위 행 메시 품질(§5.4 — 걸린 형상만) */
export interface DoeRankMq {
  fail_ratio: number;
  tria_pct: number;
  over?: ("fail" | "tria")[] | null;
}
/** v0.21.0 GET /doe/settings.shape_rules(esl_bead_shape_v021.md §6 — 표시용, 옛 서버면 없음) */
export interface DoeSettingsShapeRules {
  enabled: boolean;
  w_partial: boolean;
  range_guard: { enabled: boolean };
  mesh_route: { relaxed_direct: { enabled: boolean; min_faces: number | null } };
}
export interface DoeSettingsOut {
  /** v0.24.7 설정 bead_doe.depth_section(새 스터디 기본 — 옛 서버면 없음 = 라디오 숨김) */
  depth_section?: DoeDepthSection | null;
  /** v0.24.9 PU 새 스터디 기본(설정 bead_doe.pos_u — 표시용, 스냅샷에 고정되는 값). 옛 서버 = 없음 */
  pos_u?: { enabled: boolean; range_rel: number; max_rel: number; gap_rel: number; hold_frac_max: number } | null;
  /** v0.24.9 PU 하중 공간 고정 설정(bead_doe.load_follow) */
  load_follow?: { cell_mm: number; noise_floor_min: number } | null;
  /** v0.24.7 복제 창 안내 문구(원본 resources/doe_messages.json — 화면에 문구 거울 없음). DS_CLONE_NOTE(입구→깊이면) · DS_CLONE_NOTE_ENTRY({n}·{names} 치환, 깊이면→입구) · DS_CLONE_NOTE_ENTRY_NONE(깊이면→입구, 빠지는 변수 없음) */
  depth_section_notes?: { DS_CLONE_NOTE?: string | null; DS_CLONE_NOTE_ENTRY?: string | null; DS_CLONE_NOTE_ENTRY_NONE?: string | null } | null;
  /** v0.24.4 P3 설정 bead_doe.load_source_default(기본 null = 순위 지표 기준) */
  load_source_default?: string | null;
  /** v0.21.0 형상 규칙 설정 요약(표시용 — 새 스냅샷 판정은 study.inputs.shape_rules, 옛 서버면 없음) */
  shape_rules?: DoeSettingsShapeRules | null;
  /** v0.20.0 순위 지표 설정(옛 서버면 없음) */
  rank?: DoeRankCfg | null;
  /** v0.20.0 하중 전달 설정 — 모든 모드 공통 최상위 칸(esl_load_transfer.md §13.6, 옛 서버면 없음 = select 숨김) */
  load_transfer?: DoeLoadTransferCfg | null;
  enabled: boolean;
  /** 비활성 사유 코드(§6.5) */
  reason: string | null;
  paicad: { ready: boolean; version: string | null; pinned: string | null; warning: string | null };
  gmsh: { ready: boolean; version: string | null };
  /** v0.25.0 추가 비드 설정(bead_doe.virtual_bead — 칸 범위·기본값 표시용, 옛 서버면 없음 = 절 숨김) */
  virtual_bead?: DoeVirtualBeadCfg | null;
  /** select 는 v0.15.0 이후 서버만(없으면 꺼짐) */
  scenarios: Record<Exclude<DoeScenario, "select">, boolean> & {
    select?: boolean;
    /** v0.16.2 자동 탐지 가능. v0.17.0(esl_beadgraph.md §5.5) = select 가능 ∧ select.graph.enabled(paicad 무관) — 옛 서버면 없음 */
    select_auto?: boolean;
    /** v0.16.2 ② B 메시 기준 select 가능(= select 가능) — 옛 서버면 없음 */
    select_mesh?: boolean;
    /** v0.18.0 ③ STEP 기준 select 가능(= select 가능 ∧ gmsh ready, paicad 무관 — esl_step_graph.md §4.2). 옛 서버면 없음 */
    select_step?: boolean;
  };
  max_entries: number;
  max_designs: number;
  doe: {
    methods: DoeMethod[];
    default_method: DoeMethod;
    default_n: number;
    seed: number;
    levels_default: number;
    levels_max: number;
    /** (보강) 기본 포함 변수 종류 — 설정 bead_doe.doe.default_types */
    default_types?: DoeParamType[];
  };
  mesh: { size_auto: boolean; size_min_mm: number; size_max_mm: number };
  boundary: { fastener_warn_mm: number; load_warn_mm: number; load_share_min: number };
  step_max_mb: number;
  /** (보강) ② B 메시 기본 파트 제목 — 설정 bead_doe.part_title */
  part_title?: string | null;
  method_sources: DoeMethodSources;
  /** v0.14.0 ④ 비활성 사유(DOE_DISABLED·COMPARE_DISABLED·GMSH_UNAVAILABLE — paicad 사유 없음, SC-D-3). null = 사용 가능 */
  compare_reason?: string | null;
  /** v0.14.0 ④ 형상 직접 비교 설정(bead_doe.compare.*) */
  compare?: DoeCompareCfg | null;
  /** v0.15.0 비드 직접 선택 설정(esl_bead_select.md §9 — bead_doe.select.*) */
  select?: DoeSelectCfg | null;
  /** v0.15.0 select 비활성 사유(DOE_DISABLED·SELECT_DISABLED, paicad 무관). null = 사용 가능 */
  select_reason?: string | null;
}
/** v0.25.0 스냅샷 doe.virtual_bead = inputs.virtual_bead(§7.2 — schema 1 + 해시 안 키) */
export interface DoeVbBlock {
  schema: number;
  min_wall_elems?: number;
  margin_mm?: number;
  theta_default_deg?: number;
  theta_range_deg?: [number, number];
  warp_max_deg?: number;
  r_default_h_mult?: number;
}
/** v0.25.0 GET /doe/settings virtual_bead 칸(§8·§19.7) */
export interface DoeVirtualBeadCfg {
  enabled: boolean;
  max_count: number;
  theta_default_deg: number;
  /** [15, 60] — θ 칸 min·max */
  theta_range_deg: [number, number];
  d_max_limit_mm: number;
  min_wall_elems: number;
  r_default_h_mult?: number | null;
}
/** v0.15.0 GET /doe/settings select 칸 */
export interface DoeSelectCfg {
  enabled: boolean;
  /** DOE_DISABLED · SELECT_DISABLED */
  reason: string | null;
  feature_angle_deg: number;
  max_beads: number;
  max_tiers: number;
  /** k = select.blend.k(표 "R 작음" 배지) — 서버가 안 주면 배지 없음 */
  blend: { min_mm: number; max_mm: number; k?: number | null };
  /** v0.16.1 고정 침범·품질 FAIL 정책(esl_select_relax.md SR-D-2) — 옛 서버면 없음(= skip 동작) */
  fixed_policy?: "warn" | "skip" | null;
  quality_fail_policy?: "warn" | "skip" | null;
  /** v0.16.1 체결 구멍 둘레 고정 링·블렌딩(SR-D-9, Q2 = A: 3 · 8 mm) */
  hold?: { ring_mm: number; blend_mm: number } | null;
  /** v0.16.1 섬 판정(§5.2·SR-D-26 — 브라우저 enclosedIslands 거울): 크기 상한·고리형 둔덕 비율 */
  island?: { max_mm: number; ring_frac: number } | null;
  /** v0.16.2 구멍 건너 잇기 상한(AD-D-7, 기본 20 mm) */
  hole?: { bridge_max_mm: number } | null;
  /** v0.17.0 비드 네트워크 분류기(esl_beadgraph.md §5.5 — GET /doe/settings select.graph) — 옛 서버면 없음 */
  graph?: { enabled: boolean; island: { max_mm: number }; sym_tol_mm: number } | null;
  /** v0.18.0 ③ STEP 기준 select(esl_step_graph.md §4.2 — settings select.step_graph) — 옛 서버면 없음 */
  step_graph?: {
    tria_policy: "warn" | "block";
    tria_warn_frac?: number;
    max_elems?: number;
    /** ④ 프로필 h(요소 크기 칸 없음) */
    size_mm?: number;
    fixed_transfer?: { enabled: boolean; mode: "auto" | "xyz" | "hole" };
    region?: { mode: DoeRegionMode };
  } | null;
}
/** v0.14.0 ④ GET /doe/settings compare 칸 */
export interface DoeCompareCfg {
  enabled: boolean;
  reason: string | null;
  max_shapes: number;
  total_max_mb: number;
  mesh_size_mm: number;
  /** v0.16.0 메시 방식 기본값(bead_doe.compare.mesh.mode, C2-D-9) — 옛 서버면 없음(고급 설정 숨김) */
  mesh_mode?: DoeMeshMode | null;
  /** v0.16.0 삼각형 재메시 가능(gmsh importStl, C2-D-16) */
  remesh_available?: boolean;
  /** v0.16.0 메시 입력(C2-D-2) */
  mesh_input?: { enabled: boolean; formats: string[]; max_mb: number } | null;
  /** v0.16.0 gmsh 준비(STEP 형상 가능) */
  step_ready?: boolean;
  /** v0.16.1 사다리(SR-D-16 — defeature 포함) */
  mesh?: { ladder?: DoeLadderStage[] | null } | null;
  /** v0.16.1 작은 형상 억제 기준(§4.4) */
  defeature?: { hole_max_d_mm: number; min_bead_height_mm: number; fillet_max_r_mm: number; kinds: DoeDefeatureKind[] } | null;
}
/** v0.16.1 ④ 사다리 단계(SR-D-16) */
export type DoeLadderStage = "cad" | "refine_local" | "refine_global" | "defeature" | "remesh" | "freeform" | "tria";
/** v0.16.1 억제 특징 종류(SR-D-17) */
export type DoeDefeatureKind = "hole" | "slot" | "flange" | "bead" | "fillet" | "narrow";
/** v0.16.1 형상 행 억제 요약(§5A.5 — defeature 형상만) */
export interface DoeShapeDefeature {
  n: number;
  counts: Partial<Record<DoeDefeatureKind, number>>;
  skipped_n?: number | null;
  suppressed_max_mm?: number | null;
  outside_hausdorff_mm?: number | null;
}
/** v0.16.1 메시 입력 진단(SR-D-24 — 보고만) */
export interface DoeShapeDiag {
  holes_n: number;
  holes_small_n: number;
  islands_n: number;
  free_loops_n: number;
}
/** v0.16.1 억제 특징 1개(SR-D-20 mesh/defeature.json) */
export interface DoeDefeatureFeature {
  id: string | number;
  kind: DoeDefeatureKind;
  center: [number, number, number];
  bbox?: number[] | null;
  size?: { d_mm?: number; w_mm?: number; l_mm?: number; h_mm?: number; r_mm?: number } | null;
  area_mm2?: number | null;
  faces_n?: number | null;
  action?: "suppressed" | "skipped" | string | null;
  method?: string | null;
  reason?: string | null;
  dev_mm?: number | null;
}
/** v0.16.1 GET /doe/studies/{sid}/shapes/{did}/defeature = mesh/defeature.json 그대로(행 ≤ list_max, 넘으면 truncated + 개수만) */
export interface DoeDefeatureList {
  features: DoeDefeatureFeature[];
  n?: number | null;
  truncated?: boolean | null;
  counts?: Partial<Record<DoeDefeatureKind, number>> | null;
}
/** v0.16.0 ④ 메시 방식 모드(esl_compare_mesh_options.md C2-D-9) */
export type DoeMeshMode = "cad" | "remesh" | "freeform" | "auto";
/** v0.16.0 ④ 형상 출처(C2-D-1) — case = 기준 Case 메시 */
export type DoeShapeSource = "step" | "mesh" | "case";
/** v0.16.0 ④ 결과 메시 방식(C2-D-10·22) */
export type DoeMeshMethod = "cad" | "refine" | "remesh" | "fallback" | "mesh_input" | "defeature";
/** v0.16.0 재메시 충실도(C2-D-13) */
export interface DoeShapeFidelity {
  hausdorff_mm: number;
  max_dev_mm: number;
  p95_mm: number;
  area_ratio: number;
  deflection_mm: number;
  warn_mm: number;
  fail_mm: number | null;
  over_warn: boolean;
}
/** v0.16.0 메시 입력 파트 1개(check-inputs parts[], ≤50) */
export interface DoeMeshPart {
  id: number;
  title: string;
  n_shells: number;
}
/** (보강, 계약 §3 미기재 — C2-D-22 mesh.json.refine 을 형상 행에 그대로) 세분화 기록 */
export interface DoeShapeRefine {
  kind: "local" | "global";
  stage_index?: number | null;
  h_mm: number;
  factor: number;
  base_h_mm: number;
  faces?: { bbox_key: string; type?: string | null; center?: number[] | null; ring?: number | null }[] | null;
  n_elems?: number | null;
  n_est?: number | null;
  elem_ratio_h?: number | null;
  elem_ratio_ref?: number | null;
  attempts?: DoeMeshAttempt[] | null;
}
/** 사다리 시도 1건(C2-D-22 attempts[]) — skipped 면 reason(REFINE_SKIPPED_LIMIT: elems·memory·time) */
export interface DoeMeshAttempt {
  stage: string;
  factor?: number | null;
  h_mm?: number | null;
  status: string;
  code?: string | null;
  seconds?: number | null;
  n_elems?: number | null;
  skipped?: boolean | null;
  reason?: string | null;
}
/** (보강, C2-D-24) 수렴 점검: 기준 d000 을 h_r 로 다시 풀어 얻은 메시 편향 δ_e(ESL별) */
export interface DoeRefineBias {
  h_mm: number;
  delta_max: number;
  tol: number | null;
  over_tol: boolean;
  per_esl?: { entry_id: string; delta: number }[] | null;
}
/** v0.14.0 ④ 형상 1개(esl_step_compare.md §3) */
export interface CompareShapeIn {
  upload_id: string;
  /** 업로드 안 STEP 파일 rel(한 세션에 STEP 여러 개면 필수) */
  rel?: string | null;
  name: string;
  reference?: boolean;
  /** v0.16.0 형상 출처(기본 step). mesh = rel 이 메시 주 파일(C2-D-1·2) */
  source?: "step" | "mesh";
  /** v0.16.0 메시 형상 파트 ID(쉘 파트가 하나면 생략 가능, C2-D-4) */
  part_id?: number | null;
}
/** v0.20.0 ④ 하중 전달: work = 일 등가, cell = 셀 매핑 */
export type DoeLoadTransferMethod = "work" | "cell";
/** GET /doe/settings compare.load_transfer(LT-11) — cell_choices_mm 의 null = 기존 ESL 요약 24×14 격자 */
export interface DoeLoadTransferCfg {
  method: DoeLoadTransferMethod;
  cell_size_mm: number | null;
  cell_choices_mm: (number | null)[];
  cell_min_mm: number;
}
/** 해석된 하중 전달 값(DoeCheckOut·DoeStudyOut.inputs — 옛 스터디 = 키 없음) */
export interface DoeLoadTransferResolved {
  method: DoeLoadTransferMethod;
  cell_size_mm: number | null;
  /** ④ 만(§13.6) */
  support?: "transfer" | "auto";
  region_mode?: "auto" | "a_bbox" | "largest" | "all";
}
export interface DoeCheckIn {
  /** v0.24.4 P3: 하중 출처(스터디 생성 — check-inputs 에는 보내지 않음). 없으면 필드 생략 = 지금과 같음 */
  load_source?: string | null;
  load_source_ack?: boolean | null;
  project_id: string;
  scenario: DoeScenario;
  entry_ids: string[];
  /** ①②③ 필수, ④ 금지 */
  step_upload_id?: string | null;
  mesh_upload_id?: string | null;
  part_title?: string | null;
  inch?: number | null;
  /** ④ 만(1..compare.max_shapes) */
  shapes?: CompareShapeIn[] | null;
  /** v0.16.0 ④ 메시 방식(없으면 설정값, C2-D-9) */
  mesh_mode?: DoeMeshMode | null;
  /** (보강, 계약 §3 미기재 — §8 '실패 시 세분화 허용' = ladder 에 refine_* 포함, C2-D-18) false 면 auto 사다리에서 refine_* 를 뺌. 없으면 설정값 */
  mesh_refine?: boolean | null;
  /** v0.20.0 ④ 만: 하중 전달 방식(없으면 설정값, 기본과 같으면 보내지 않음) */
  load_transfer?: DoeLoadTransferMethod | null;
  /** v0.20.0 ④ 만: 셀 크기(cell 일 때만, work + 값 = 422 LOAD_TRANSFER_INVALID). null = 기존 24×14 격자 */
  cell_size_mm?: number | null;
  /** v0.16.2 select 만: manual(기본) = STEP 금지. v0.17.0(esl_beadgraph.md §5.3) auto = STEP 선택(있으면 paicad 힌트만) */
  bead_source?: DoeBeadSource | null;
  /** v0.16.2 select 만: mesh = ② B 메시(mesh_upload_id 필수), case(기본) = ① Case 메시.
   *  v0.18.0 step = ③ STEP 기준(SG-D-3): step_upload_id·props 필수, inch·mesh_mode·mesh_refine 선택, mesh_upload_id·part_title·mesh_size_mm 금지(422) */
  select_base?: DoeSelectBase | null;
}
/** ④ check-inputs 형상 1행 */
export interface DoeCheckShape {
  index: number;
  /** 형상 id(기준 STEP = d000, 나머지 d001…) */
  id?: string;
  name: string;
  file_name: string;
  sha256: string;
  size_mb: number;
  reference: boolean;
  /** v0.16.0 */
  source?: "step" | "mesh";
  part_id?: number | null;
  /** 메시 주 파일 rel */
  main_rel?: string | null;
  /** 메시: 주 + include */
  files?: { rel: string; sha256: string; size_mb: number }[] | null;
  /** 메시: 파트 목록(≤50) — 하나면 화면이 자동 채움 */
  parts?: DoeMeshPart[] | null;
}
/** ④ 형상 이름·파일(결과 행·기준). Case 메시 기준 = {name:"Case 메시", file_name:null, source:"case"} */
export interface DoeShapeRef {
  name: string;
  file_name: string | null;
  reference?: boolean;
  source?: DoeShapeSource | null;
  /** v0.16.0 메시 방식·충실도(C2-D-10·13) */
  mesh_method?: DoeMeshMethod | null;
  fidelity?: DoeShapeFidelity | null;
  /** (보강) 세분화 기록·수렴 점검 δ(C2-D-22·24) */
  refine?: DoeShapeRefine | null;
  refine_bias?: DoeRefineBias | null;
  /** v0.16.1 작은 형상 억제 요약(defeature 형상만)·메시 입력 진단 */
  defeature?: DoeShapeDefeature | null;
  diag?: DoeShapeDiag | null;
}
/** ④ 형상 메시 품질 요약(SC-D-13, 이슈 #53 criteria) — over_limit = fail_ratio > max_fail_ratio(경고 SHAPE_QUALITY_FAIL, 차단 아님) */
export interface DoeShapeQuality {
  fail_elems: number;
  fail_ratio: number;
  warn_elems: number;
  warn_ratio: number;
  tria_pct: number;
  over_limit: boolean;
  max_fail_ratio: number;
}
/** ④ 준비 결과 형상 1행(prep.shapes) — 메시 요소 수·상태·품질 */
export interface DoePrepShape {
  id: string;
  name: string;
  file_name: string | null;
  reference: boolean;
  /** step = 업로드 STEP, mesh = 업로드 메시(v0.16.0), case = 첫 ESL Case 메시(기준 미지정) */
  source?: DoeShapeSource | null;
  status: DoeDesignStatus;
  code?: string | null;
  message?: string | null;
  n_nodes?: number | null;
  n_elems?: number | null;
  quad_ratio?: number | null;
  quality?: DoeShapeQuality | null;
  /** v0.16.0 메시 방식(C2-D-10)·CAD 첫 오류·충실도·요소 크기 중앙값·연결 성분 수 */
  mesh_method?: DoeMeshMethod | null;
  cad_error?: { code: string; message: string } | null;
  fidelity?: DoeShapeFidelity | null;
  edge_median_mm?: number | null;
  n_components?: number | null;
  /** (보강) 세분화 기록(C2-D-22) */
  refine?: DoeShapeRefine | null;
  /** auto 사다리 시도 목록(cad 실패 뒤 — 모두 실패한 형상의 문구·툴팁) */
  attempts?: DoeMeshAttempt[] | null;
  /** v0.16.3 C2-D-28·30: 성공한 이산 단계, 단계별 결과·초 */
  fallback_stage?: "freeform" | "tria" | "remesh" | null;
  stage_times?: { stage: string; outcome: "READY" | "FAILED_MESH" | "SKIPPED"; seconds: number; tries: number; reason?: string; code?: string; timed_out?: boolean }[] | null;
  /** v0.16.1 작은 형상 억제 요약(defeature 형상만, §5A.5)·메시 입력 진단(SR-D-24) */
  defeature?: DoeShapeDefeature | null;
  diag?: DoeShapeDiag | null;
  /** v0.21.0 메싱 경로(cad | cad_relaxed)·선택 근거(새 스냅샷만) */
  mesh_path?: "cad" | "cad_relaxed" | null;
  route?: DoeShapeRoute | null;
  /** v0.25.2 §4.4: 판 앞뒷면 두 장 의심(경고가 날 때만 키) — frac = 마주 보는 면 비율, gap_mm = 간격 중앙값 */
  double_sheet?: { frac: number; gap_mm: number } | null;
}
export interface DoeProps {
  t: number;
  E: number;
  nu: number;
}
export interface DoeCheckOut {
  ok: boolean;
  /** ①②③ 만(④ 는 shapes) */
  step?: { file_name: string; sha256: string; size_mb: number } | null;
  base?: { entry_id: string; case_id: string; case_title?: string | null; part_title: string; n_nodes: number; n_elems: number; topo_sha256: string } | null;
  mesh?: MeshCheckOut | null;
  entries: { entry_id: string; ok: boolean; reason: string | null }[];
  size?: { L_xi: number; L_eta: number; inch: number | null; rel_xi: number; rel_eta: number } | null;
  props_default?: DoeProps | null;
  mesh_size_default_mm?: number | null;
  /** ④ 형상 목록·기준 출처 */
  shapes?: DoeCheckShape[] | null;
  reference_source?: "step" | "case" | null;
  /** v0.16.0 ④ 적용 메시 방식·재메시 가능 */
  mesh_mode?: DoeMeshMode | null;
  remesh_available?: boolean | null;
  /** v0.20.0 ④ 해석된 하중 전달 값 */
  load_transfer?: DoeLoadTransferResolved | null;
  /** v0.18.0 select_base step(esl_step_graph.md §4.2·§6): 준비 전 안내 — h(④ 프로필)·사다리·tria 정책·고정 이전·평가 영역 */
  step_graph?: DoeCheckStepGraph | null;
  warnings: DoeWarning[];
}
/** v0.18.0 DoeCheckOut.step_graph(openapi 는 dict — 백엔드 _select_step_check 의 키) */
export interface DoeCheckStepGraph {
  size_mm: number;
  ladder: string[];
  tria_policy: "warn" | "block";
  fixed_transfer: { enabled: boolean; mode: "auto" | "xyz" | "hole" };
  region: { mode: DoeRegionMode };
}
/** v0.24.7 DM 깊이 단면 동작(esl_bead_depth_mode.md §1.1) — entry_fixed = 입구 고정(깊이면 좁아짐), floor_fixed = 깊이면 폭 유지(입구 넓어짐) */
export type DoeDepthSection = "entry_fixed" | "floor_fixed";
/** v0.24.7 복제 본문(§6 — select 스터디만 depth_section, 없으면 원 값) */
export interface DoeCloneIn {
  title?: string | null;
  depth_section?: DoeDepthSection | null;
}
export interface DoeStudyIn extends DoeCheckIn {
  /** v0.24.7 select 만(없으면 서버 설정 depth_section) */
  depth_section?: DoeDepthSection | null;
  title?: string | null;
  props?: DoeProps | null;
  mesh_size_mm?: number | null;
}
export interface DoeSpecParam {
  name: string;
  lo: number;
  hi: number;
}
export interface DoeSpec {
  method: DoeMethod;
  n?: number | null;
  levels?: number | null;
  seed?: number | null;
  params: DoeSpecParam[];
}
/** (보강) 미리보기 셀 1개 — 썸네일 격자 상태 배지용. 계약 preview 요약(ok·skipped)만으로는 안별 표시가 안 됨 */
export interface DoePreviewCell {
  id: string;
  values: Record<string, number>;
  status: DoeDesignStatus;
  /** paicad 원 코드(스킵·실패) */
  code?: string | null;
  /** 썸네일 있음(false = THUMB_UNAVAILABLE 회색) */
  thumb: boolean;
  /** v0.15.1 select 고정 침범 원인(SKIPPED_FIXED 칸만): 침범 노드 수·최대 이동·변수별 이동(큰 순)·노드 번호(0 기준, 최대 500) */
  fixed_viol?: DoeFixedViol | null;
  /** v0.16.1 경고 안(READY + 경고, SR-D-1) — 비었으면 키 없음 */
  warnings?: DoeCellWarning[] | null;
}
/** v0.16.1 안 경고(§4.3) */
export type DoeCellWarning =
  | { code: "SELECT_FIXED_MOVED"; n: number; max_mm: number }
  | { code: "SELECT_QUALITY_WARN"; new_fail: number; new_fail_ratio: number; area_ratio_min?: number; rot_max_deg?: number }
  /** v0.16.1 SR-D-38 다른 선택 비드 침범(warn 정책) */
  | { code: "SELECT_CROSS_BEAD_MOVE"; n: number; max_mm: number; beads?: string[][] }
  /** v0.21.0 이 안은 점검된 안전 범위 밖 값(경고만, §4.3) */
  | { code: "RG_OUTSIDE_GUARD"; vars: { name: string; value: number; usable: XY }[] };
export interface DoeFixedViol {
  n: number;
  max_mm: number;
  bead_vars: { name: string; bead: string; n: number; max_mm: number }[];
  node_idx: number[];
}
export interface DoePreviewOut {
  rev: number;
  matrix_sha256: string;
  ok: number;
  /** v0.15.0 mesh = FAILED_MESH(품질 실패) 수 */
  skipped: { collision: number; fixed: number; geom: number; mesh?: number };
  cells?: DoePreviewCell[];
  /** v0.15.0 select: 미리보기를 만든 선택 sha(BS-D-3) */
  selection_sha256?: string | null;
  /** v0.15.0 select: 썸네일 색 범위(grid_manifest.color — 모든 칸 같은 ±v_max).
   *  v0.25.1 map = 썸네일을 그린 색 지도 이름(select_render.color_meta — 계약 esl_view3d_scene_legend.md §5.9). 없음 = 옛 썸네일(옛 범례) */
  color?: { v_max: number; unit: string; map?: string } | null;
  /** v0.16.1 경고 READY 수(§6 counts.warn) */
  warn?: number | null;
  /** v0.16.1 판정 규칙 판이 옛 미리보기(grid_manifest.rules 없음, §7.4) */
  rules_outdated?: boolean | null;
}
/** v0.22.0 REDROP(esl_redrop_bundle.md §1) — 재낙하 입력 받기 엔트리 1행 */
export interface RedropEntryOut {
  entry_id: string;
  label: string;
  case_id: string | null;
  case_title: string | null;
  is_base: boolean;
  ok: boolean;
  blocked: string | null;
}
export interface DoeStudyOut {
  id: string;
  project_id: string;
  scenario: DoeScenario;
  title: string;
  entry_ids: string[];
  inputs: {
    /** ①②③ 만 */
    step?: { file_name: string; sha256: string } | null;
    mesh?: { file_name: string; sha256: string } | null;
    part_title: string | null;
    inch: number | null;
    props?: DoeProps | null;
    mesh_size_mm?: number | null;
    /** ④ 형상(d000 = 기준 STEP, 기준 없음이면 d001…) */
    shapes?: { id: string; name: string; file_name: string | null; sha256: string | null; upload_id: string | null; rel?: string | null; reference: boolean; source?: "step" | "mesh"; part_id?: number | null }[] | null;
    reference_source?: "step" | "case" | null;
    /** v0.16.0 ④ 메시 방식(v0.15.x 스터디는 없음 = cad) */
    mesh_mode?: DoeMeshMode | null;
    /** (보강) 세분화 허용 */
    mesh_refine?: boolean | null;
    /** v0.20.0 ④ 하중 전달(옛 스터디 = 키 없음 = legacy) */
    load_transfer?: DoeLoadTransferResolved | null;
    /** v0.20.0 순위 지표(esl_stiffness_metric.md SM-2 — 옛 스터디 = 키 없음 = solve) */
    rank_metric?: DoeRankMetric | null;
    /** v0.16.2 select 초기 선택 출처(없으면 manual) */
    bead_source?: DoeBeadSource | null;
    /** v0.16.2 select 기준 메시("mesh"·v0.18.0 "step" 일 때만 — 없으면 case) */
    select_base?: DoeSelectBase | null;
    /** v0.17.0 선택 schema(BG-D-35): 2 = 그래프 스터디(v0.17.0 이후 만든 select), 키 없음 = 1 */
    select_schema?: 1 | 2 | null;
    /** v0.21.0 형상 규칙 스냅샷(esl_bead_shape_v021.md §2.1 — 옛 스터디 = 키 없음/null) */
    shape_rules?: DoeShapeRules | null;
    /** v0.24.9 위치 U 설정 블록(새 스냅샷만 — 없으면 U 행 없음·하중 node) · 하중 공간 고정 설정 */
    pos_u?: { schema: number; range_rel?: number; max_rel?: number; gap_rel?: number; hold_frac_max?: number } | null;
    load_follow?: { schema: number; cell_mm: number } | null;
    /** v0.25.0 추가 비드 스냅샷 블록(새 select 그래프 스터디·설정 켬만 — 옛 스터디 = null = 추가 비드 절 숨김, INT-5) */
    virtual_bead?: DoeVbBlock | null;
    /** v0.24.4 P3 스냅샷(옛 스터디 = 키 없음) */
    load_source?: string | null;
    load_source_check?: LoadSourceCheck | null;
    /** v0.24.7 깊이 단면 동작 스냅샷(select 만 — 키 없음 = 옛 스터디 = "입구 고정(이전)") */
    depth_section?: DoeDepthSection | null;
    /** v0.24.7 select 복제만 — 원 doe.spec(변수 표 초기값, §6.1) */
    spec_prefill?: DoeSpec | null;
  };
  phase: DoePhase;
  version: number;
  prep: {
    n_beads?: number;
    n_params?: number;
    paicad_version?: string | null;
    warnings: DoeWarning[];
    boundary?: { n_warn: number; n_info: number } | null;
    /** ④ 준비 요약(§5 BD_PREP_REGISTER) */
    n_shapes?: number;
    n_ready?: number;
    failed?: { id: string; status: DoeDesignStatus; code: string | null }[];
    reference_source?: "step" | "case" | null;
    /** ④ 메시 프로필(모든 형상 같음). v0.18.0 ③ select(step) = 기준 메시 방식·삼각형 비율·단계 시간(§4.2 DoeStudyOut.prep.mesh) */
    mesh?: DoePrepMesh | null;
    /** ④ 형상별 메시·상태·품질 */
    shapes?: DoePrepShape[];
    /** v0.16.1 작은 형상 억제(defeature) 단계로 메시한 형상 수 */
    n_defeature?: number | null;
    /** v0.15.0 select 준비 요약(§8.1 BD_PREP_REGISTER) */
    n_nodes?: number;
    n_elems?: number;
    /** v0.18.0 ③ select(step): source a_transfer|none + xfer{method, matched, unmatched, frame_ok}(SG-D-14) */
    fixed?: { source: DoeFixedSource; n: number; xfer?: DoePrepFixedXfer | null } | null;
    /** v0.18.0 ③ select(step) 평가 영역(SG-D-19) — n_out 0 = 영역 = 전체 */
    region?: DoePrepRegion | null;
    /** v0.16.2 자동 탐지 결과(bead_source auto 만, esl_bead_auto.md §3.4) */
    auto?: DoePrepAuto | null;
    /** v0.16.2 ② B 메시 기준 select 만 "mesh"(① 은 키 없음), v0.18.0 ③ = "step" */
    select_base?: "mesh" | "step" | null;
  } | null;
  doe: { rev: number; spec: DoeSpec; matrix_sha256: string; n_designs: number; preview: DoePreviewOut | null } | null;
  /** v0.15.0 select: 저장된 선택 요약(PUT …/selection 응답) — 없으면 미저장 */
  selection?: DoeSelectionSummary | null;
  job: JobOut | null;
  result_ready: boolean;
  created_by_name: string;
  created_at: string;
  /** v0.19.0 ITEM_DELETE §1: 삭제 권한(등록자·전역 관리자)만 반영 */
  can_delete: boolean;
  /** 비종료 job·검증 낙하·SCX 제출이 있을 때 짧은 사유(없으면 null) */
  delete_blocked: string | null;
  /** v0.22.0 REDROP: 계획 열·설정 기준 허용 여부 */
  redrop_ok: boolean;
  /** v0.22.0 REDROP: 불가 사유 한 줄(가능하면 null) */
  redrop_blocked: string | null;
  /** v0.22.0 REDROP: 엔트리별 판정 — 상세 응답만, 목록 응답은 null */
  redrop_entries: RedropEntryOut[] | null;
}
export interface DoeBead {
  id: string;
  k: number;
  shape: "linear" | "circular" | string;
  sense: string;
  center_ab: XY;
  nominal: { depth: number; width: number; length?: number | null };
  fixed_overlap: boolean;
  png: string | null;
  /** v0.15.0 select 비드(§9 params): kind = "select" */
  kind?: "select" | "virtual" | null;
  name?: string | null;
  /** v0.25.0 kind "virtual": 거부 사유 1건(첫 사유 — 회색 1줄) */
  vb_reason?: DoeWReason | null;
  n_tiers?: number | null;
  W_nom?: number | null;
  W_min?: number | null;
  W_max?: number | null;
  /** 해석된 블렌딩 반경(mm) */
  blend_mm?: number | null;
  warnings?: DoeWarning[] | null;
  /** v0.16.1 select 비드 섬 수(params 비드 행) */
  islands_n?: number | null;
  /** v0.24.7 W 사용 불가·기본 끔 사유(§4.1 — text 는 서버 문구 그대로, 화면 거울 없음). 사유 없음 = 키 없음/null */
  w_reason?: DoeWReason | null;
  /** v0.24.9 U(위치) 사용 불가 사유(§1.2 — text 는 서버 문구 그대로). 사유 없음 = 키 없음/null */
  u_reason?: DoeWReason | null;
}
/** v0.24.7 W 사유 1건 */
export interface DoeWReason {
  code: string;
  text: string;
}
/** v0.24.7 D 행 단면 판정(floor_fixed 만): applied = false 이면 입구 고정으로 대체(reason = DS_FALLBACK 사유 코드) */
export interface DoeParamSection {
  mode: DoeDepthSection;
  cot_deg?: number | null;
  applied: boolean;
  reason?: string | null;
}
/** v0.24.9 result.load_follow */
export interface DoeLoadFollowOut {
  mode: "node" | "spatial";
  cell_mm: number | null;
  dF_max?: number | null;
  dM_max?: number | null;
  corr_rel_max?: number | null;
  small_frac_max?: number | null;
  d000_shift_rel?: number | null;
}
export interface DoeParam {
  name: string;
  type: DoeParamType;
  bead: string;
  /** v0.15.0 select D 변수의 단 번호 */
  tier?: number | null;
  nominal: number;
  feasible: XY;
  feasible_source: "estimate" | "sweep";
  default_range: XY;
  use_default: boolean;
  group_members: string[];
  /** v0.21.0 품질 점검 결과(새 스냅샷의 그래프 변수만) */
  guard?: DoeGuard | null;
  /** v0.21.0 W 행: 폭 정보가 있는 구간 앵커·길이 비율(부분일 때만) */
  w_segs?: number[] | null;
  w_cover?: number | null;
  /** v0.24.7 D 행(floor_fixed 만) */
  section?: DoeParamSection | null;
  /** v0.24.7 W 행: "one" = 한쪽 입구 W1(floor_fixed 만) */
  w_side?: "one" | null;
  /** v0.24.9 U 행(§1.3): ESL frame 평균 t⊥ 성분·방향 문구("+ξ 쪽"·"바깥쪽")·W_ref(mm)·대칭 묶음 부호 */
  dir?: { xi: number; eta: number } | null;
  dir_text?: string | null;
  w_ref?: number | null;
  group_signs?: Record<string, number> | null;
  /** v0.25.0 A 행(§5.1·§19.7): 평가 형식·화면 라벨 "추가 비드 n · 깊이"·사면 요소 수·단면 요약·정확도 표 칸 */
  form?: "hinge" | null;
  label?: string | null;
  wall_elems?: number | null;
  vb?: DoeParamVb | null;
  acc_hint?: DoeAccHint | null;
}
/** v0.25.0 params A 행 vb(§5.1·§19.7) — side = 적용 방향(자동 × flip) */
export interface DoeParamVb {
  w_top: number;
  theta_deg: number;
  side: "+" | "-";
  n_wall: number | null;
  n_top: number | null;
  len_mm: number | null;
  angle_deg: number | null;
  d_max?: number | null;
  r?: number | null;
  r_source?: "default" | "user" | null;
  host?: "base" | "area" | "plateau" | null;
}
/** v0.25.0 정확도 표 칸(resources/vbead_accuracy.json 에서 API 가 고름 — 표 밖 = null) */
export interface DoeAccHint {
  h: number;
  d: number;
  theta: number;
  r?: number | null;
  c_err_pct: number | null;
  pi_err_pct: number | null;
}
export interface DoeParamsOut {
  beads: DoeBead[];
  params: DoeParam[];
  warnings: DoeWarning[];
}
export interface DoePlanLink {
  from: string;
  to: string;
  d_mm: number;
  warn: boolean;
  /** (보강) 선 긋기용 좌표(B 평면 mm)·종류 */
  from_ab?: XY;
  to_ab?: XY;
  kind?: "fastener" | "load" | "support";
}
export interface DoePlanOut {
  frame: PlanViewFrame;
  outline: XY[];
  holes: XY[][];
  elems: PlanViewElems;
  /** v0.15.0 select: ring 대신 ring_ab·e_ab·label_ab·tiers(§7.1) */
  beads: { id: string; ring: XY[]; name?: string; ring_ab?: XY[][]; e_ab?: XY[][]; label_ab?: XY; tiers?: { k: number; ring_ab: XY[][] }[]; section?: DoeSection | null }[];
  /** v0.15.0 select: 노드 점(표시 토글, 기본 숨김) */
  nodes_ab?: XY[] | null;

  /** select 는 {a, b} 만(§7.1). (v0.18.0 통합 §12 — 백엔드 plan_view 추가 필드) src = "a_transfer" 면 ③ A 고정 이전 노드, "user" = 화면에서 칠한 고정(step 기준만 — 평면도 표시), 없으면 구분 없음 */
  fixed: { label?: string; kind?: string; a: number; b: number; src?: "a_transfer" | "user" | "scan" | null }[];
  a_points: { label: string; a: number; b: number }[];
  load_points: { entry_id: string; share: number; a: number; b: number }[];
  links: DoePlanLink[];
  /** v0.18.0 ③ select_base step: 평가 영역(주 시트) 바깥 고리 (a,b) mm — 영역 = 전체이거나 다른 기준이면 null/없음 */
  region_ab?: XY[][] | null;
  warnings?: string[];
}
export interface DoeMatrixIn {
  version: number;
  spec: DoeSpec;
}
export interface DoeMatrixOut {
  spec: DoeSpec;
  matrix_sha256: string;
  /** v0.24.9 PU §2.2: 이 행렬의 하중 경로(코어 load_follow_effective — U 변수 있음 = spatial). 옛 스터디 = null */
  load_follow?: "node" | "spatial" | null;
  designs: { id: string; values: Record<string, number> }[];
  n_designs: number;
  dropped_duplicates: number;
  warnings: DoeWarning[];
}
export interface DoeRunIn {
  version: number;
  /** ④ 는 없음 */
  matrix_sha256?: string | null;
  solver?: "linear";
}
export interface DoeRankRow {
  rank: number;
  id: string;
  values: Record<string, number>;
  score: number;
  improvement: number;
  worst_entry_id: string;
  umax: number;
  epsmax: number;
  umax_all: number;
  epsmax_all: number;
  noise?: boolean;
  warnings_n: number;
  /** v0.10.0 §11.4 ESL별 개선 지표(r_i = C_안,i / C_베이스라인,i). v0.10.0 이전 결과엔 없음 */
  worst_ratio?: number | null;
  min_improvement?: number | null;
  all_improved?: boolean | null;
  n_improved?: number;
  n_worsened?: number;
  n_unchanged?: number;
  geo_mean_improvement?: number | null;
  pareto?: boolean;
  /** 결과의 per_esl_inline 이 true 일 때만(아니면 GET …/results/per-esl) */
  per_esl?: DoePerEsl[];
  /** v0.25.2 §4.1: 지그 순위가 참고용(강제·못 붙임 비율 또는 먼 강제) — 참일 때만 키 */
  jig_ref?: boolean;
  /** ④ 형상 이름(values = {}) */
  shape?: DoeShapeRef | null;
  /** v0.16.1 경고 안(SR-D-11) — 비었으면 키 없음 */
  warn?: DoeRankWarn[] | null;
  /** v0.20.0 보조 열(SM §6 — 새 스냅샷만): 재풀이 C 기준 score, 불평형 최대, ρ 범위, 강체 제거 umax(최악 ESL) */
  score_solve?: number | null;
  imbalance_max?: number | null;
  rho_min?: number | null;
  rho_max?: number | null;
  umax_def?: number | null;
  /** SM-11 보조 열(새 스냅샷, 주 열 = 재풀이 C 일 때): 1차 강성 지표 비(lin_form 식) — 값 없으면 null */
  score_lin?: number | null;
  /** R-SM-1 결정(lin 결과만): 순위 값 기준 — lin(1차 지표) | solve(|ρ−1| > lin_valid 라 재풀이 C 로 대체), 대체 안 sm_warn ["SM_LIN_RANGE"] */
  basis?: "lin" | "solve" | null;
  sm_warn?: string[] | null;
  /** v0.20.0 ESL별 재풀이 C(entry_id → C) — 새 스냅샷만 */
  C_solve?: Record<string, number> | null;
  /** v0.21.0 ④ 메시 품질 미달 형상(걸린 형상만 — 새 스냅샷) */
  mq?: DoeRankMq | null;
  /** v0.23.0 지그 값(esl_jig_rank.md §4 — 지그 블록이 있을 때만): 지그 C 비·umax(지그) 비(기준 d000 = 1)·ESL별 C_jig(N·mm) */
  score_jig?: number | null;
  umax_jig?: number | null;
  C_jig?: Record<string, number> | null;
  /** v0.24.0 보조 지표 umax(평가 영역)(esl_fint.md §6.2 — 새 스냅샷만): 최악 엔트리·전 엔트리 최대(mm, 그 출처 해석값) */
  umax_ev?: number | null;
  umax_ev_all?: number | null;
}
/** v0.20.0 순위 지표: lin = 1차 섭동(새 기본), solve = 재풀이 C(옛) */
export type DoeRankMetric = "lin" | "solve" | "jig" | "jd" | "js" | "bf" | "fi";
/** v0.16.2 AD-D-8: MORPH_EXTREME_ELEMENTS(극단 요소)도 순위 ⚠ */
export type DoeRankWarn = "FIXED_MOVED" | "QUALITY_WARN" | "CROSS_BEAD_MOVE" | "MORPH_EXTREME_ELEMENTS" | "MESH_QUALITY_RANK";
/** 안 1개 · ESL 1개의 컴플라이언스·베이스라인 대비 비율 */
export interface DoePerEsl {
  entry_id: string;
  label?: string | null;
  C: number;
  ratio: number;
  umax: number;
  epsmax: number;
  /** v0.20.0(SM §6, 새 스냅샷만) */
  /** 재풀이 C(보조 — lin 일 때 C·ratio 는 순위 지표 값) */
  C_solve?: number | null;
  C_lin?: number | null;
  C_ritz?: number | null;
  rho?: number | null;
  imbalance_rel?: number | null;
  umax_def?: number | null;
  /** v0.24.0 umax(평가 영역)(새 스냅샷만) */
  umax_ev?: number | null;
}
export interface DoePerEslDesign {
  id: string;
  /** ④ 형상 이름 */
  name?: string | null;
  per_esl: DoePerEsl[];
}
/** GET /doe/studies/{id}/results/per-esl?design=… */
export interface DoePerEslOut {
  esl: { entry_id: string; label?: string | null }[];
  ratio_tol?: number | null;
  designs: DoePerEslDesign[];
}
/** (보강) 순위 밖 안(스킵·실패) — 순위표 아래 상태 배지 */
export interface DoeExcluded {
  id: string;
  status: DoeDesignStatus;
  code?: string | null;
  /** ④ 는 없음 */
  values?: Record<string, number>;
  /** ④ 형상 이름 */
  shape?: DoeShapeRef | null;
}
export interface DoeSensParam {
  name: string;
  src: number;
  spearman: number;
  main_effects?: { level: number; mean: number }[];
}
export interface DoeFileOut {
  rel: string;
  size?: number;
  downloadable?: boolean;
}
/** v0.23.0 지그 순위 진단(esl_jig_rank.md §4 고정 필드 — schemas.py ↔ 이 파일, check:api) */
export interface DoeJigThOut {
  mac_min: number;
  umax_err_max: number;
  tie_rel_warn: number;
  /** 정보 표시 임계(경고 없음) */
  cancel_warn: number;
  /** 일 효율 미달 임계 → JIG_LOAD_CANCEL */
  work_eff_min: number;
  /** 지그 노드 분포 미달 임계 → JIG_SUPPORT_WEAK(D-JIG-19) */
  tie_spread_min: number | null;
}
export interface DoeJigEntryOut {
  entry_id: string;
  label: string;
  /** 모드 포함 */
  mac: number;
  umax_err: number;
  /** 모드 제외 맞춤(모드 0 = null) */
  mac_nomodes: number | null;
  umax_err_nomodes: number | null;
  err_p95: number;
  n_active: number;
  /** N */
  F_sum_abs: number;
  /** 정보용 */
  cancel_rel: number;
  /** 일 효율 |Σf·u| / Σ‖f‖‖u‖ — JIG_LOAD_CANCEL 판정 값 */
  work_eff: number;
  /** 지그 노드 Kabsch 회전각(도) */
  rot_deg: number;
}
/** v0.24.6 지그 방식별 결과(esl_viewer_hv.md §9.2 — 코어 result.json jig.methods[src] 그대로 통과, 옛 결과 = 응답 methods null) */
export interface DoeJigMethodOut {
  method: string | null;
  method_name: string | null;
  tie_dofs: "normal" | "translation" | null;
  /** ok = 계산됨 · 그 밖(fallback·poor 가 아닌 실패 등) = 계산 실패 */
  status: string;
  code: string | null;
  detail: string | null;
  fit_mac_min: number | null;
  fit_umax_err_max: number | null;
  warnings: string[];
  limits: string[];
  n_jig: number | null;
  bc: Record<string, unknown> | null;
  spring: Record<string, unknown> | null;
  /** v0.24.8 격자 지그(esl_jig_grid_map.md §6) 방식별 진단 — 격자 스냅샷 ④·옛 ③ 만, 그 밖 null·키 없음 */
  grid?: DoeJigGridMethodOut | null;
}
/** v0.24.8 격자 크기 수렴 진단 1줄(d000 — 크기마다 방식·엔트리 최악) */
export interface DoeJigGridConvOut {
  cell_mm: number;
  dpi_max: number | null;
  dumax_max: number | null;
  mac_min: number | null;
}
/** v0.24.8 §6 result.json jig.methods[src].grid */
export interface DoeJigGridMethodOut {
  n_ok: number;
  n_failed: number;
  case_recon_mac_min: number | null;
  recon_mac_d000: number | null;
  recon_umax_err_d000: number | null;
  alpha: number | null;
  conv: DoeJigGridConvOut[];
}
/** v0.24.8 §6 result.json jig.grid — 스터디 요약(매핑 오차 최악값) */
export interface DoeJigGridOut {
  cell_mm: number;
  n_groups: number;
  n_shapes: number;
  n_shapes_failed: number;
  tie_miss_max: number | null;
  tie_area_ratio_min: number | null;
  tie_area_ratio_max: number | null;
  /** 스프링 출처가 없으면 null */
  k_scale_min: number | null;
  k_scale_max: number | null;
  /** 격자 순위 기본 불확실 구간(형상별 = noise_floor_mismatch_applied, solve 대체 순위면 null) */
  noise_floor: number | null;
  /** v0.24.8 fix 기준과 메시가 다른 형상의 불확실 구간(옛 결과 null·키 없음, 메시가 모두 같으면 []) */
  noise_floor_mismatch_applied?: DoeJigGridNfOut[] | null;
  load_dF_max: number | null;
  load_dM_max: number | null;
  corr_rel_max: number | null;
  small_frac_max: number | null;
  frame_shift_max_mm: number | null;
  sample_outside_max: number | null;
  /** v0.25.2 §6.3: 체결부 강제 부여·참고용 형상 수(스냅샷에 tie_force 가 있을 때만 — 옛 결과 키 없음) */
  n_forced_shapes?: number | null;
  n_ref_shapes?: number | null;
  warnings: string[];
  /** v0.24.8 fix 기준 d000 ↔ 형상 메시 비교(옛 결과 null·키 없음) */
  mesh?: DoeJigGridMeshOut | null;
}
/** v0.24.8 fix 형상별 오차 범위 — 기준과 메시가 다른 형상 id·그 행의 noise_floor */
export interface DoeJigGridNfOut {
  id: string;
  noise_floor: number;
}
/** v0.24.8 fix 기준·형상 메시 통계 — h = 요소 변 길이 중앙값(mm), tri = 삼각형 요소 비율. mismatch = 격자 순위 noise_floor 상향 */
export interface DoeJigGridMeshOut {
  h_ref: number;
  h_min: number | null;
  h_max: number | null;
  tri_ref: number;
  tri_max: number | null;
  mismatch: boolean;
}
export interface DoeJigOut {
  /** v0.24.8 지그 전달 방식 — "grid" = 다른 메시 스터디의 격자 매핑 지그, "base" = 같은 메시. 옛 결과 null·키 없음 */
  transfer?: "base" | "grid" | null;
  /** v0.24.8 격자 지그 요약(transfer = grid 일 때만) */
  grid?: DoeJigGridOut | null;
  /** v0.24.6 지그 tie 자유도(법선 | 병진) — 옛 결과 null */
  tie_dofs?: "normal" | "translation" | null;
  /** v0.24.6 방식별 결과 {rank 출처 키: …} — 옛 단일 경로(고정만) 결과 = null */
  methods?: Record<string, DoeJigMethodOut> | null;
  status: "ok" | "poor" | "fallback" | "unsupported";
  /** fallback·unsupported 사유 코드 1개(ok·poor = null) */
  code: string | null;
  region_source: "contact" | "mixed" | "patch" | null;
  n_jig: number;
  n_regions: number;
  n_contact: number;
  n_patch: number;
  fit_mac_min: number | null;
  fit_umax_err_max: number | null;
  /** 모드 제외 맞춤 값(모드 0 = null) */
  fit_mac_min_nomodes: number | null;
  fit_umax_err_max_nomodes: number | null;
  cancel_rel_max: number | null;
  /** 엔트리 최솟값 — JIG_LOAD_CANCEL 판정 값 */
  fit_work_eff_min: number | null;
  tie_rel_max: number | null;
  /** 지그 노드 분포 = 2번째 주축 표준편차 / 대상 파트 1번째 주축 표준편차(D-JIG-19) */
  tie_spread: number | null;
  /** 실제 쓴 모드 수(끔·실패 = 0), 지그 구속 고유진동수 Hz, 3-2-1 기준 Hz, 비 hz_jig[0]/hz_321[0] */
  n_modes: number;
  hz_jig: number[];
  hz_321: number[] | null;
  hz_ratio: number | null;
  th: DoeJigThOut;
  entries: DoeJigEntryOut[];
}
/** v0.25.2 §4.1 결과 개수 1줄의 항목(= esl.doe.rank.count_items — 새 결과만, 옛 결과는 화면이 n_failed 로 계산) */
export interface DoeCountItem {
  key: string;
  label: string;
  n: number;
}
export interface DoeResultOut {
  C_ref: number;
  /** v0.25.2: 지그 순위가 참고용인 형상 수(> 0 일 때만 키 — 스키마는 선택·null 허용) */
  n_ref?: number | null;
  counts?: DoeCountItem[] | null;
  baseline: { id: "d000"; score: number; umax: number; epsmax: number; umax_def?: number | null; umax_ev?: number | null; umax_ev_all?: number | null; shape?: DoeShapeRef | null; worst_entry_id?: string | null };
  n_ok: number;
  n_skipped: Record<string, number>;
  n_failed: Record<string, number>;
  ranking: DoeRankRow[];
  excluded?: DoeExcluded[];
  sensitivity: { method: string; r2: number; params: DoeSensParam[] } | null;
  /** ④ = "COMPARE_NO_PARAMS" */
  sensitivity_reason?: string | null;
  scenario?: DoeScenario | null;
  reference_source?: "step" | "case" | null;
  boundary_warnings_n: number;
  view3d: string[];
  best: { id: string; files: DoeFileOut[] } | null;
  /** (보강) ③ 잡음 바닥(|개선율|) — §7.2 */
  noise_floor?: number | null;
  /** v0.10.0 §11.4: '변화 없음' 허용치(③ 은 max(설정, noise_floor)) */
  ratio_tol?: number | null;
  /** 순위 행에 per_esl 이 들어 있는가(안 수 × ESL 수 ≤ 설정 상한) */
  per_esl_inline?: boolean;
  /** ESL 열 순서·라벨 */
  esl?: { entry_id: string; label?: string | null }[];
  /** 서버 정렬 키(기본 score) */
  sort?: string;
  /** v0.16.1 결과 요약 — best_clean = 경고 없는 최상위 안 id(없으면 null, Q1 = A) */
  summary?: {
    best_clean?: string | null;
    /** v0.21.0 ④: 메시 품질 경고 없는 최상위 형상 id(최상위가 깨끗하면 그 id, 없으면 null) */
    best_clean_mq?: string | null;
    /** v0.21.0 ③: 기준 메시 품질(모든 안이 같은 메시) */
    mesh_quality?: { fail_ratio: number; tria_pct: number; warn: boolean } | null;
  } | null;
  /** v0.20.0 순위 지표(esl_stiffness_metric.md §6 — 옛 결과 = 키 없음 = solve 표시 그대로). lin = 재풀이 없는 1차 섭동 지표 */
  metric?: DoeRankMetric | null;
  /** v0.24.4 P3: 스터디 load_source 를 고른 새 결과만 — 고른 출처 키·그 출처가 없을 때의 기본 지표 */
  load_source?: string | null;
  metric_default?: DoeRankMetric | null;
  lin_form?: "taylor" | "ritz" | null;
  /** v0.20.0 이 스터디 스냅샷의 순위 지표 설정(임계값 출처 1순위) */
  rank?: DoeRankCfg | null;
  /** 결정 A(2026-11-13): 순위에 실제로 쓴 지표 — 다른 메시 비교(옛 ③·④)는 solve(work 하중 재풀이 C)·cross_mesh true(SM_CROSS_MESH) */
  metric_effective?: DoeRankMetric | null;
  cross_mesh?: boolean | null;
  /** v0.20.0 d000 재풀이 C 기준(max_i C_solve) */
  C_ref_solve?: number | null;
  /** v0.23.0 지그 순위 진단(없는 스냅샷·옛 스터디 = null/키 없음 = 화면 그대로) */
  jig?: DoeJigOut | null;
  /** v0.20.0 하중 전달 요약(LT-13 — legacy = 키 없음) */
  load_transfer?: DoeLoadTransferSummary | null;
  /** v0.20.0 3D 같은 ESL: entry_id → 기준 view3d id(`d000_e<kk>`), did → 그 형상 최악 ESL entry_id. result.view3d 목록에는 안 들어감(LT-9) */
  view3d_ref?: Record<string, string> | null;
  view3d_esl?: Record<string, string> | null;
  /** v0.23.2 지그 응답 3D(esl_v0232_fixes.md §4): did → `<did>_jig`, did → 지그 기준 최악 entry_id, entry_id → `d000_jig_e<kk>`(지그 계산된 결과만) */
  view3d_jig?: Record<string, string> | null;
  view3d_jig_esl?: Record<string, string> | null;
  view3d_jig_ref?: Record<string, string> | null;
  /** v0.24.6 지그 변위(jd)·스프링(js) 응답 3D(esl_viewer_hv.md §8.3 — 사이드카 병합, 없으면 null): did → `<did>_jd`, did → 최악 entry_id, entry_id → `d000_jd_e<kk>` */
  view3d_jd?: Record<string, string> | null;
  view3d_jd_esl?: Record<string, string> | null;
  view3d_jd_ref?: Record<string, string> | null;
  view3d_js?: Record<string, string> | null;
  view3d_js_esl?: Record<string, string> | null;
  view3d_js_ref?: Record<string, string> | null;
  /** v0.23.2 지그 블록 없는 결과: 복제하면 지그가 계산되는가(블록 있으면 null) */
  jig_on_clone?: boolean | null;
  /** v0.24.9 하중 공간 고정(esl_bead_pos_u.md §2.3) — 위치 U 변수가 있는 스터디만(없으면 키 없음 = node) */
  load_follow?: DoeLoadFollowOut | null;
  /** v0.24.5 #88 후속: 이 모드의 계획 표 열 sm_jig — base = 지그 계산 모드, none = 이 모드는 지그 ESL 을 계산하지 않음(탭 사유를 이 값으로 고름), v0.24.8 grid = 다른 메시 스터디의 격자 매핑 지그(상태 판정은 base 와 같음). 모르는 조합 = null */
  jig_plan?: "base" | "grid" | "none" | null;
  /** v0.23.3 기준 d000 엔트리별 지그 진단(목표·맞춤·오차 3D + 값, esl_jig_view.md §1.5) — 사이드카 없으면 null */
  jig_diag?: DoeJigDiagOut | null;
  /** v0.23.3 하중 정의 탭 보기 {jig, full}(§2) — 지그 계산된 결과만 */
  rank_views?: DoeRankViewsOut | null;
  /** v0.23.3 3D 다시 만들기 가능 여부(§3) — 지그 블록 ok/poor 결과만 */
  view3d_regen?: DoeView3dRegenOut | null;
  /** v0.24.0 경계력 ESL 블록(esl_bforce.md §5.6 — 사이드카 post/bforce_view.json, 없으면 null) */
  bforce?: DoeBforceOut | null;
  /** v0.24.0 경계력 응답 3D: did → `<did>_bf`, did → 최악 entry_id, entry_id → `d000_bf_e<kk>` */
  view3d_bf?: Record<string, string> | null;
  view3d_bf_esl?: Record<string, string> | null;
  view3d_bf_ref?: Record<string, string> | null;
  /** v0.24.0 경계력 ESL 추가 계산 가능 여부(§6) — 같은 메시 계획만 */
  bforce_add?: DoeView3dRegenOut | null;
  /** v0.24.0 보완 내력 ESL 블록(esl_fint.md §7 — 사이드카 post/fint_view.json, 경계력과 같은 형식) */
  fint?: DoeBforceOut | null;
  /** 내력 응답 3D: did → `<did>_fi`, did → 최악 entry_id, entry_id → `d000_fi_e<kk>` */
  view3d_fi?: Record<string, string> | null;
  view3d_fi_esl?: Record<string, string> | null;
  view3d_fi_ref?: Record<string, string> | null;
  fint_add?: DoeView3dRegenOut | null;
  /** v0.24.1 자료 만들기 가능 여부(SOURCE_ADD 행마다 — jig·bforce·fint). 옛 키 view3d_regen·bforce_add·fint_add 는 같은 값 거울 */
  source_add?: Record<string, DoeView3dRegenOut> | null;
  /** v0.24.1 노드 힘 출처 재현 진단: entry_id → 폴더(`d000_bf_e<kk>` — recon.json·recon.bin) */
  view3d_bf_recon?: Record<string, string> | null;
  view3d_fi_recon?: Record<string, string> | null;
  /** v0.24.0 평가 영역 요약(새 스냅샷만 — esl_fint.md §6.2) */
  eval_region?: DoeEvalRegionOut | null;
  /** v0.25.1 씬별 3D 사이드카 요약(post/scene_view.json — 없으면 null = 옛 결과) */
  scene_view?: DoeSceneViewOut | null;
  /** v0.25.1 [씬 3D 만들기] 가능 여부 */
  scene_add?: DoeSceneAddOut | null;
  warnings: DoeWarning[];
}
export interface DoeSceneEntryOut {
  entry_id: string;
  kk: number | string;
}
export interface DoeSceneSkippedOut {
  code: string;
  did?: string | null;
  entry_id?: string | null;
  text: string;
}
export interface DoeScenePackOut {
  c_kind?: "fu" | "mixed" | null;
  designs: Record<string, string[]>;
  skipped?: DoeSceneSkippedOut[];
  /** 통합 INT-11: 3D 색·핀이 표와 다른 씬(SCENE_C_MISMATCH·SCENE_PIN_MISMATCH) — 숫자는 표 기준 */
  approx?: DoeSceneSkippedOut[];
}
export interface DoeSceneBudgetOut {
  max_mb: number;
  est_mb: number;
}
export interface DoeSceneViewOut {
  entries: DoeSceneEntryOut[];
  packs: Record<string, DoeScenePackOut>;
  budget?: DoeSceneBudgetOut | null;
}
export interface DoeSceneAddOut {
  ok: boolean;
  blocked?: string | null;
}
/** v0.24.0 평가 영역(보조 지표 umax(평가 영역)) */
export interface DoeEvalRegionOut {
  mode: "part" | "exclude_free_edges" | "box" | string;
  free_edge_mm?: number | null;
  boxes?: { lo: number[]; hi: number[] }[];
  n_nodes?: number | null;
  n_total?: number | null;
}
/** v0.24.0 엔트리별 경계력 ESL 자료(데이터 등급·평형·재현) */
export interface DoeBforceEntryOut {
  entry_id: string;
  label: string;
  grade: string;
  mass_source?: string | null;
  source?: string | null;
  eq_force_rel?: number | null;
  eq_moment_rel?: number | null;
  abar_g?: number | null;
  corr_rel?: number | null;
  sign_suspect?: boolean | null;
  recon_mac?: number | null;
  recon_umax_err?: number | null;
  reaction_rel?: number | null;
  limits?: string[];
  reason?: string | null;
  /** v0.24.0 보완(esl_fint.md §4·§5.1): 소성 진단(면적 비율·최대 εᵖ — Case), 내력 ESL 잔차·공유 노드(경계력 = null) */
  plastic_frac?: number | null;
  plastic_max?: number | null;
  res_force_rel?: number | null;
  res_moment_rel?: number | null;
  n_shared?: number | null;
  unbalanced?: boolean | null;
}
/** v0.24.0 노드 힘 출처 블록(경계력·내력 공통 — source) */
export interface DoeBforceOut {
  source?: string | null;
  status: string;
  code?: string | null;
  reason?: string | null;
  grade_min?: string | null;
  entries?: DoeBforceEntryOut[];
  limits?: string[];
  limit_text?: string[];
  recon_mac_min?: number | null;
  n_designs?: number;
  n_failed?: number;
}
/** v0.23.3 지그 진단 영역(esl_jig_view.md §5) */
export interface DoeJigDiagRegionOut {
  id: number;
  kind: "contact" | "patch";
  part?: number | null;
  /** 상대 부품 /PART 제목(deck — 없으면 null) */
  part_title?: string | null;
  n_nodes: number;
  area_mm2: number;
  center: number[];
}
/** v0.23.3 지그 노드 상대 부품별 요약(§1.6) */
export interface DoeJigTieGroupOut {
  other_part_id?: number | null;
  other_part_title?: string | null;
  n_nodes: number;
  n_clusters: number;
  bbox_mm: number[];
  cluster_dmax_mm: number;
  kinds: string[];
}
export interface DoeJigDiagForceOut {
  region: number;
  kind: string;
  F: number[];
  F_mag: number;
  F_n: number;
  F_t1: number;
  F_t2: number;
  active: boolean;
}
export interface DoeJigDiagEntryOut {
  entry_id: string;
  label: string;
  kk: number;
  /** tgt · fit · err → view3d 폴더 이름(d000_jigdiag_e<kk>_<tag>) */
  dirs: Record<string, string>;
  mac: number;
  umax_err: number;
  mac_nomodes?: number | null;
  umax_err_nomodes?: number | null;
  work_eff: number;
  tie_rel: number;
  /** tie_rel 의 상대 부품 그룹별 값(tie_groups 순서) */
  tie_rel_groups?: number[];
  rot_deg: number;
  umax_tgt: number;
  umax_fit: number;
  err_max: number;
  /** 목표 면외 에너지 비(면내 = 1 − 값) */
  tgt_out_frac: number;
  /** 기저 종류별 변위 노름 비 region · body · mode */
  contrib: Record<string, number>;
  forces: DoeJigDiagForceOut[];
  F_region_sum: number[];
  body?: number[] | null;
  modes: Record<string, unknown>[];
}
export interface DoeJigDiagOut {
  n_jig: number;
  tie_spread?: number | null;
  n_contact: number;
  n_patch: number;
  regions_from?: string | null;
  regions: DoeJigDiagRegionOut[];
  tie_groups?: DoeJigTieGroupOut[];
  tie_partner_source?: "deck" | "none" | "failed" | null;
  entries: DoeJigDiagEntryOut[];
}
/** v0.23.3 하중 정의 탭 1개 보기 — 그 지표로 일관된 순위·score·최악 ESL·민감도(다른 쪽 키 없음) */
export interface DoeRankViewOut {
  metric: string;
  C_ref: number;
  n_ref?: number | null;
  counts?: DoeCountItem[] | null;
  baseline: Record<string, unknown>;
  n_ok: number;
  n_skipped: Record<string, number>;
  n_failed: Record<string, number>;
  ranking: Record<string, unknown>[];
  per_esl_inline: boolean;
  sensitivity?: Record<string, unknown> | null;
  sensitivity_reason?: string | null;
  best_clean?: string | null;
}
export interface DoeRankViewsOut {
  jig?: DoeRankViewOut | null;
  jig_disp?: DoeRankViewOut | null;
  jig_spring?: DoeRankViewOut | null;
  full?: DoeRankViewOut | null;
  bforce?: DoeRankViewOut | null;
  fint?: DoeRankViewOut | null;
}
export interface DoeView3dRegenOut {
  available: boolean;
  allowed: boolean;
  reason?: string | null;
}
/** v0.23.3 지그 진단 regions.json(d000_jigdiag_e<kk>_fit/) */
export interface DoeJigRegionsFile {
  schema: string;
  regions: { id: number; kind: "contact" | "patch"; part?: number | null; part_title?: string | null; n_nodes: number; area_mm2: number; center: number[]; normal?: number[]; vertices: number[] }[];
  jig_vertices: number[];
  /** jig_vertices 마다 tie 그룹 번호(jig_diag.tie_groups 순서) */
  jig_groups?: number[];
}
/** post/result.json.load_transfer(esl_load_transfer.md §5) */
export interface DoeLoadTransferSummary {
  method: DoeLoadTransferMethod;
  cell_size_mm: number | null;
  support?: "transfer" | "auto";
  region_mode?: string;
  alt: { method: DoeLoadTransferMethod; cell_size_mm: number | null } | null;
  truth: "direct_nodal" | "a_direct" | null;
  summary: { variant: string; umax_ratio: [number, number]; C_ratio: [number, number]; mac_min: number | null; load_corr_min: number | null }[];
  rank_alt_same: boolean | null;
  warnings_n: number;
}
/** post/load_transfer_diag.json 의 지표 묶음(primary·alt) */
export interface DoeLtMetrics {
  sum_abs_f: number;
  max_abs_f: number;
  dF_rel: number;
  dM_rel_before: number;
  dM_rel: number;
  corr_rel: number;
  far_frac: number;
  small_frac?: number | null;
  C?: number;
  umax?: number;
}
/** post/load_transfer_diag.json(esl/doe_load_transfer_diag/1) */
export interface DoeLoadTransferDiag {
  schema: string;
  method: DoeLoadTransferMethod;
  cell_size_mm: number | null;
  alt: { method: DoeLoadTransferMethod; cell_size_mm: number | null } | null;
  reference: { did: string; source: "case" | "step"; identity: boolean; truth: "direct_nodal" | "a_direct" | null };
  /** §13.7 전달 계획(모든 모드) */
  plan?: { id: string; reuse: "once" | "per_target"; placement?: { kind: string; resid_med_mm?: number | null } | null; alt_designs?: string } | null;
  shapes: {
    id: string;
    status: string;
    /** ④ 행에만(§13.7) */
    supports?: { mode: "transfer" | "auto" | "fallback"; max_dist_mm: number | null; reason?: string | null } | null;
    region?: { mode: string; n_in: number; n_out: number } | null;
    transfer: { max_dist_mm: number; far_n: number; newton_fallback_n: number; seconds: number };
    per_esl: { entry_id: string; label?: string | null; primary: DoeLtMetrics; alt?: DoeLtMetrics | null }[];
    score_alt?: number | null;
  }[];
  d000: {
    truth: "direct_nodal" | "a_direct" | null;
    rows: { entry_id: string; label?: string | null; variant: string; load_corr: number | null; sum_abs_ratio: number; max_abs_ratio: number; umax_ratio: number; C_ratio: number; mac: number | null }[];
  };
  warnings: unknown[];
  seconds?: number;
}

// ---------------------------------------------------------------- v0.11.0 SCX 드라이브에서 고르기(계약 esl_scx_relay.md §7·§7.1 — 기능 A)
/** 기능별 사용 가능 여부(SR-D-19: 사유 판정은 서버 1곳) */
export interface ScxAvail {
  enabled: boolean;
  reason_code: string | null;
  reason: string | null;
}
export interface ScxRootOut {
  key: string;
  label: string;
}
export interface ScxRelayOut {
  reachable: boolean;
  drive_state: string | null;
  queue_paused: boolean;
  writes_active: boolean;
  job_api: boolean;
  max_download_bytes: number | null;
  /** 헬스 확인 시각(설정 꺼짐 등으로 확인하지 않았으면 null) */
  checked_at: string | null;
}
export interface ScxAdaptersOut {
  version: string | null;
  commit: string | null;
}
/** GET /scx/status?project_id= (항상 200 — 사유는 본문) */
export interface ScxStatusOut {
  fetch: ScxAvail;
  /** v0.11.0 은 항상 enabled=false(VD_DISABLED 또는 VD_NOT_AVAILABLE — 기능 B 는 v0.12.0) */
  verify: ScxAvail;
  /** 이 프로젝트에 허용된 루트(scx_drive.roots)만 */
  roots: ScxRootOut[];
  relay: ScxRelayOut;
  adapters: ScxAdaptersOut;
}
/** §7.1 hint: *_0000.rad → rad, engine_globs → engine, .h3d → h3d, .inc·.k → include, .sta·.str → state */
export type ScxHint = "rad" | "engine" | "h3d" | "include" | "state";
export interface ScxEntryOut {
  name: string;
  kind: "dir" | "file";
  size: number | null;
  modified_at: string | null;
  hint: ScxHint | null;
}
/** GET /scx/browse?project_id=&root=&path=&offset=&limit= */
export interface ScxBrowseOut {
  root: string;
  /** 루트 기준 상대("" = 루트) */
  path: string;
  /** 표시 전용 경로(공용 계정 홈 기준) */
  display: string;
  entries: ScxEntryOut[];
  total: number;
  truncated: boolean;
}
/** POST /scx/fetches — rel 은 루트 기준, h3d 필수 */
export interface ScxFetchIn {
  project_id: string;
  name: string;
  root: string;
  rad_rel: string;
  h3d_rel: string;
}
/** 202: 업로드 세션(OPEN) + SCX_FETCH 작업 */
export interface ScxFetchOut {
  upload_id: string;
  job_id: string;
}

// ---------------------------------------------------------------- v0.12.0 Radioss 검증 낙하(계약 esl_scx_relay.md §7·§7.1·§9.3 — 기능 B)
export type VerifyMode = "worst" | "all";
export type VerifyDropPhase = "PREP" | "STAGING" | "SUBMITTED" | "RUNNING" | "FETCHED" | "POST" | "DONE" | "FAILED" | "CANCELED";
export type VerifySubmissionState = "SUBMITTING" | "SUBMITTED" | "UNKNOWN" | "FAILED" | "ATTACHED" | "ABANDONED";
/** 작업별 Radioss 입력 덮어쓰기(비우면 설정 hpc.scx.*) */
export interface VerifyHpcIn {
  version?: string | null;
  ncpu?: number | null;
}
/** POST /verify-drops · /verify-drops/plan */
export interface VerifyDropIn {
  bead_doe_id: string;
  design_id: string;
  mode: VerifyMode;
  /** worst 일 때 1~max_scenes(비우면 verify_drop.default_worst_n) */
  n?: number | null;
  title?: string | null;
  hpc?: VerifyHpcIn | null;
}
/** 계획 씬(같은 Case 의 ESL 은 1개 씬, r 큰 순) */
export interface VerifySceneOut {
  entry_id: string;
  case_id: string;
  case_title: string;
  /** ESL 라벨(엔트리) */
  label: string | null;
  r_c: number | null;
  r_umax: number | null;
  r_epsmax: number | null;
}
/** 씬별 제외(오류 아님): VD_CUMULATIVE_EXCLUDED·VD_ENGINE_MISSING·VD_INCLUDE_LAYOUT·VD_ALREADY_ACTIVE·VD_CASE_NOT_READY */
export interface VerifyExcludedOut {
  entry_id: string | null;
  case_id: string | null;
  case_title: string | null;
  code: string;
  reason: string;
}
/** 검증 가능한 안 = best/ 가 남은 안(순위 1~paicad.keep_files_top) */
export interface VerifyDesignOut {
  id: string;
  rank: number;
}
/** 설정 hpc.scx.version·ncpu('고급' 칸 자리표시) */
export interface VerifyHpcDefaultOut {
  version: string | null;
  ncpu: number | null;
}
/** POST /verify-drops/plan (저장 안 함) */
export interface VerifyPlanOut {
  design_id: string;
  mode: VerifyMode;
  scenes: VerifySceneOut[];
  excluded: VerifyExcludedOut[];
  n_submit: number;
  /** 씬당 예상 시간(h) — 같은 프로젝트 완료 검증 중앙값, 없으면 verify_drop.est_hours_per_scene */
  est_hours: number;
  max_scenes: number;
  /** verify_drop.default_worst_n */
  default_worst_n: number;
  /** = default_worst_n(N 초기값) */
  default_n: number;
  /** 대화상자 안 목록 */
  designs: VerifyDesignOut[];
  /** Radioss 기본값(설정 hpc.scx) */
  hpc: VerifyHpcDefaultOut;
  hpc_default: VerifyHpcDefaultOut;
}
export interface VerifySubmissionOut {
  request_id: string;
  state: VerifySubmissionState;
  /** 제출 시도 번호(1부터 — [포기] 후 재시도 = 새 attempt) */
  attempt: number;
  error_code: string | null;
  error_message: string | null;
}
export interface VerifyPredicted {
  r_umax: number | null;
  r_epsmax: number | null;
  r_c: number | null;
}
export type VerifyVerdict = "better" | "worse" | "same";
export interface VerifyCompareRow {
  key: string;
  label: string;
  orig: number | null;
  verify: number | null;
  ratio: number | null;
  predicted: number | null;
  verdict: VerifyVerdict;
  agree: boolean | null;
}
/** §9.3 비교(정보 표시 — PASS/FAIL 없음) */
export interface VerifyCompare {
  rows: VerifyCompareRow[];
  hot: { n: number; mean_ratio: number | null; max_ratio: number | null; elem_ids?: number[] };
  /** 경고 문구(서버 문자열 그대로) */
  warnings: string[];
  tstar: { orig_time: number | null; verify_time: number | null };
  /** v0.12.1 esl_strain_fallback.md §5·§7: 검증 낙하 source(= vd_strain_source), 원 낙하 source */
  strain_source?: StrainSource | null;
  orig_strain_source?: StrainSource | null;
  vd_strain_source?: StrainSource | null;
}
export interface VerifyDropOut {
  id: string;
  batch_id: string;
  project_id: string;
  bead_doe_id: string;
  design_id: string;
  case_id: string;
  case_title: string | null;
  entry_id: string;
  title: string | null;
  phase: VerifyDropPhase;
  version: number;
  drive_dir_display: string | null;
  scx_job_id: string | null;
  scx_status: string | null;
  submission: VerifySubmissionOut | null;
  files_n: number;
  files_bytes: number;
  predicted: VerifyPredicted | null;
  result: VerifyCompare | null;
  job_ids: string[];
  /** 최근 작업(VERIFY_DROP 또는 VERIFY_POST) */
  job: JobOut | null;
  created_by_name: string;
  created_at: string;
  updated_at: string;
}
/** POST /verify-drops 응답(201) */
export interface VerifyDropCreateOut {
  batch_id: string;
  drops: VerifyDropOut[];
  excluded: VerifyExcludedOut[];
}
/** POST /verify-drops/{id}/resolve — attach(= link) = SCX 잡 ID 연결(서버가 VD_WAIT 부터 새 작업을 자동 큐), abandon = 포기 */
export interface VerifyResolveIn {
  version: number;
  action: "attach" | "link" | "abandon";
  scx_job_id?: string | null;
}

// ---------------------------------------------------------------- v0.15.0 비드 직접 선택(esl_bead_select.md §4·§9)
/** 요소 ID 정렬·겹침 없음·닫힌 구간 [[first, last], …] */
export type DoeRanges = [number, number][];
/** q = 4각(/SHELL), t = 3각(/SH3N) — openapi SelectElemSet */
export interface SelectElemSet {
  q: DoeRanges;
  t: DoeRanges;
}
export type DoeElemSet = SelectElemSet;
/** openapi SelectTierIn */
export interface SelectTierIn {
  k: number;
  floor: SelectElemSet;
}
/** openapi SelectSlopeIn */
export interface SelectSlopeIn {
  mode: "auto" | "edited";
  add: SelectElemSet;
  remove: SelectElemSet;
}
/** openapi SelectBeadIn(요청 — 서버가 기본값을 채움). 화면이 보내는 값은 DoeBeadSel(더 엄격) */
export interface SelectBeadIn {
  id: string;
  name?: string | null;
  tiers: SelectTierIn[];
  slope?: SelectSlopeIn;
  blend_mm?: "auto" | number;
  floor_follow?: 0 | 1 | null;
  links?: number[][];
  /** v0.16.1 체결 구멍 둘레 고정(SR-D-9) */
  hold_fixed?: 0 | 1 | null;
}
/** openapi SelectionIn(요청) */
export interface SelectionIn {
  schema_version?: 1;
  feature_angle_deg?: number | null;
  beads: SelectBeadIn[];
  fixed_user?: SelectElemSet;
  exclude?: SelectElemSet;
}
/** openapi GraphAnchorRef(v0.17.0 — 세그먼트 앵커) */
export interface GraphAnchorRef {
  anchor: number;
}
/** openapi GraphToggleIn(섬 ↔ 비드 전환, BG-D-37) */
export interface GraphToggleIn {
  anchor: number;
  as: "bead" | "island";
}
/** openapi GraphSplitIn(분할 — at = 평면 좌표 [x, y]) */
export interface GraphSplitIn {
  anchor: number;
  at: number[];
}
/** openapi GraphEditsIn(요청 — 키 생략 = []). 화면이 보내는 값은 BgEdits(키 모두) */
export interface GraphEditsIn {
  toggle?: GraphToggleIn[];
  merge?: GraphAnchorRef[][];
  split?: GraphSplitIn[];
}
/** openapi GraphRefIn(선택이 기준으로 삼은 분류 결과 — sha 다르면 409 BG_GRAPH_STALE) */
export interface GraphRefIn {
  sha256: string;
  rules: number;
  edits?: GraphEditsIn;
}
/** openapi GraphSegRef(요청 — anchor | network 정확히 하나). 화면 값은 BgSegRef */
export interface GraphSegRef {
  anchor?: number | null;
  network?: number | null;
}
/** openapi SelectGraphBeadIn(요청). 화면이 보내는 값은 DoeBeadSelGraph(더 엄격) */
export interface SelectGraphBeadIn {
  id: string;
  name?: string | null;
  src: "graph";
  segs: GraphSegRef[];
  vars?: ("D" | "W")[] | null;
  hold_fixed?: 0 | 1 | null;
}
/** openapi SelectElemsBeadIn(요청 — schema 1 비드 본문 + src elems). 화면 값은 DoeBeadSelElems */
export interface SelectElemsBeadIn extends SelectBeadIn {
  src: "elems";
}
/** openapi SelectionInV2(요청, BG-D-36). graph 생략·null = 분류 결과 없음(GRAPH_FAILED — elems 비드만). 화면 값은 DoeSelectionV2 */
export interface SelectionInV2 {
  schema_version: 2;
  feature_angle_deg?: number | null;
  graph?: GraphRefIn | null;
  beads: (SelectGraphBeadIn | SelectElemsBeadIn)[];
  ties?: string[][];
  fixed_user?: SelectElemSet;
  exclude?: SelectElemSet;
  /** v0.25.0 추가 비드(없음·빈 목록 = 키 없음) */
  virtual_beads?: VirtualBeadIn[];
}
/** openapi VirtualBeadIn(esl_virtual_bead.md §2.1·§19.7) — (a) p0 + p1 | (b) p0 + length + angle_deg. flip true 만 키. r 생략 = 요소 크기 기본(0 도 키 유지). side 키 없음(주면 422) */
export interface VirtualBeadIn {
  /** ^a[1-9]$ */
  id: string;
  name?: string | null;
  p0: [number, number, number];
  p1?: [number, number, number] | null;
  length?: number | null;
  /** ESL frame +ξ 기준 +η 쪽(°) — (−180, 180] */
  angle_deg?: number | null;
  w_top: number;
  /** [theta_range_deg] — 생략 = theta_default_deg */
  theta_deg?: number | null;
  d_max: number;
  /** true = 자동 방향의 반대(개정 3). false·생략 = 키 없음 */
  flip?: true | null;
  end?: "round" | "square" | null;
  r?: number | null;
}
/** POST …/select/derive 요청(v0.17.0 schema 2 수용) */
export interface DoeSelectDeriveIn {
  selection: SelectionIn | SelectionInV2;
  bead?: string | null;
}
/** PUT …/selection 요청(v0.17.0 schema 2 수용) */
export interface DoeSelectionPutIn {
  version: number;
  selection: SelectionIn | SelectionInV2;
}
export interface DoeBeadSel {
  /** ^b[1-9][0-9]?$ */
  id: string;
  name: string;
  tiers: { k: number; floor: DoeElemSet }[];
  slope: { mode: "auto" | "edited"; add: DoeElemSet; remove: DoeElemSet };
  blend_mm: "auto" | number;
  floor_follow: 0 | 1;
  links: number[][];
  /** v0.16.1 체결 구멍 둘레 고정 — 1 일 때만 키(정규화가 0 을 생략, SR-D-13a) */
  hold_fixed?: 1;
}
/** SelectionIn(schema_version 1) — API·DB 공통 */
export interface DoeSelectionIn {
  schema_version: 1;
  feature_angle_deg: number;
  beads: DoeBeadSel[];
  fixed_user: DoeElemSet;
  exclude: DoeElemSet;
}
export interface DoeSection {
  s: number[];
  z: number[];
  dz_dD: Record<string, number[]>;
  /** v0.24.7 깊이 단위 변화당 가로(s) 변위 — 단별. 키·값 없음 = 0(옛 응답·입구 고정 elems). 한쪽 비드는 열린 쪽만 값(§6) */
  ds_dD?: Record<string, number[]> | null;
  ds_dW: number[];
  dz_dW: number[];
}
export interface DoeBeadDerived {
  id: string;
  name: string;
  n_elems: number;
  n_nodes: number;
  tiers: { k: number; n_elems: number; D_nom: number; normal: [number, number, number]; planarity_mm: number }[];
  slope: { n_elems: number; elems: DoeElemSet; suggested_n: number; edited: boolean };
  boundary: { loops: { closed: boolean; n_nodes: number; length_mm: number }[]; n_nodes: number };
  W_nom: number | null;
  W_min: number | null;
  W_max: number | null;
  sense: "concave" | "convex";
  blend_mm: number;
  blend_clipped: boolean;
  fixed_in_bead_n: number;
  fixed_in_blend_n: number;
  plan?: { ring_ab: XY[][]; e_ab: XY[][] } | null;
  section?: DoeSection | null;
  range_default: { D: Record<string, XY>; W: XY | null };
  warnings: DoeWarning[];
  /** v0.16.1 섬·관통 구멍·안쪽 고리·hold(esl_select_relax.md §4.2) — 옛 서버면 없음 */
  islands?: DoeIslandDerived[] | null;
  holes?: { n: number; n_nodes: number } | null;
  inner_loops_n?: number | null;
  hold_fixed?: 0 | 1 | null;
  hold?: { n_ring_nodes: number; n_blend_nodes: number; n_fixed: number } | null;
  /** v0.21.0 그래프 비드 W 가 일부 구간에만(부분일 때만): 폭 정보 있는 세그먼트 앵커·길이 비율 0..1 */
  w_segs?: number[] | null;
  w_cover?: number | null;
}
/** v0.16.1 섬 1개(§4.2) */
export interface DoeIslandDerived {
  k: number;
  n_elems: number;
  n_nodes: number;
  elems: DoeElemSet;
  rim_n: number;
  size_mm: number;
  free_loops: number;
}
export type DoeFixedSource = "scan" | "user" | "scan+user" | "none" | "a_transfer";
/** v0.18.0 DoeStudyOut.prep.mesh(④ 프로필 + ③ select step 기준 메시 — esl_step_graph.md §4.2) */
export interface DoePrepMesh {
  /** ④ 프로필 */
  size_mm?: number | null;
  gmsh_version?: string | null;
  /** ③ select step: 사다리가 성공한 메시 방식(cad·freeform·tria …) */
  method?: string | null;
  /** 삼각형 요소 비율(0..1) */
  tri_frac?: number | null;
  /** ④ 단계별 결과·초(C2-D-30 형식) */
  stage_times?: { stage: string; outcome: "READY" | "FAILED_MESH" | "SKIPPED"; seconds: number; tries?: number; reason?: string; code?: string; timed_out?: boolean }[] | null;
  /** v0.21.0 ③ 기준 메시 경로·품질(새 스냅샷만, §5.3) */
  route?: DoeShapeRoute | null;
  quality?: { fail_ratio: number; tria_pct: number; fail_elems: number; n_elems: number } | null;
}
/** v0.18.0 prep.fixed.xfer(SG-D-13~15 요약) */
export interface DoePrepFixedXfer {
  method: DoeFixedXferMethod;
  /** 옮긴 A 고정 클러스터 수 */
  matched: number;
  /** 못 옮긴 A 클러스터 수(목록은 prep.warnings FIXED_XFER_UNMATCHED) */
  unmatched: number;
  /** A·B frame 일치(원점·축) */
  frame_ok: boolean | null;
}
/** v0.18.0 prep.region(SG-D-19) */
export interface DoePrepRegion {
  mode: DoeRegionMode;
  n_in: number;
  n_out: number;
}
/** openapi SelectionDerived(derive 응답·GET selection.derived — 저장 요약은 section·plan·slope_suggested 없음) */
export interface SelectionDerived {
  rev?: number | null;
  sha256: string;
  mesh_sha256?: string | null;
  beads: DoeBeadDerived[];
  fixed: { scan_n: number; user_n: number; source: DoeFixedSource };
  warnings?: DoeWarning[];
  slope_suggested?: Record<string, DoeElemSet> | null;
  /** v0.16.1 derive 응답 — 비드별 섬 요소(화면 표시용, SR-D-14) */
  islands_suggested?: Record<string, DoeElemSet> | null;
  /** v0.16.1 계산 규칙 판(SR-D-13c) */
  algo?: number | null;
  /** v0.17.0 그래프 기저 판(BG-D-39) */
  graph_algo?: number | null;
  /** v0.17.0 schema 2 선택의 그래프 요약 */
  graph?: DoeDerivedGraph | null;
  /** v0.25.0 추가 비드 결과(가상 비드가 있을 때만 키 — §8) */
  virtual_beads?: DoeVirtualBeadDerived[] | null;
  /** v0.25.0 입력 칸 ξ·η ↔ 모델 좌표 변환용(ab = (x − origin)·e) */
  vb_frame?: DoeVbFrame | null;
}
export interface DoeVbFrame {
  origin: [number, number, number];
  e_xi: [number, number, number];
  e_eta: [number, number, number];
  n_h: [number, number, number];
}
/** derive 경고·정보 1건(text = 서버가 자리표시 채움) */
export interface DoeVbWarning {
  code: string;
  level?: "info" | null;
  vbead?: string;
  text?: string | null;
  [k: string]: unknown;
}
/** derive virtual_beads[] 1개(§8·§19.7) */
export interface DoeVirtualBeadDerived {
  id: string;
  name: string;
  p0: [number, number, number];
  /** INT-8: 판 평면 위 시작점(좌표 입력 높이를 코어가 host 면에 맞춘 뒤 — 옛 서버면 없음) */
  p0_resolved?: [number, number, number] | null;
  p1_resolved: [number, number, number] | null;
  len_mm: number | null;
  angle_deg: number | null;
  /** 적용 방향("+" = n_h 쪽, 자동 × flip) */
  side_resolved: "+" | "-" | null;
  ok: boolean;
  reasons: { code: string; text: string }[];
  warnings: DoeVbWarning[];
  h: number | null;
  n_wall: number | null;
  n_top: number | null;
  r_resolved?: number | null;
  r_source?: "default" | "user" | null;
  host?: "base" | "area" | "plateau" | null;
  host_floor?: number | null;
  stretch_max?: number;
  n_fp?: number;
  n_elems_fp?: number;
  /** 발자국 윤곽 — ESL frame (a, b) 닫힌 꺾은선 */
  outline_ab?: { a: number; b: number }[] | null;
  /** ok 인 비드만(노드 수 > preview_max_nodes 면 생략 + VB_PREVIEW_SKIPPED). g·c 는 해석된 r 기준 — 깊이 보상은 평가 식(depthEff) */
  preview?: { idx: number[]; vec: number[][]; g: number[]; c: number } | null;
}
export type DoeSelectionDerived = SelectionDerived;
/** v0.17.0 derive 응답 graph 칸(esl_beadgraph.md §6.1) — schema 2 선택만 */
export interface DoeDerivedGraph {
  sha256: string;
  graph_algo: number;
  edits_applied: { toggle: number; merge: number; split: number };
  segments: { id: number; anchor: number; type: BgSegType; side: BgSide | null; tier: number; D: number; entry_width: number | null; length: number | null; network: number }[];
  junction_zones: { id: number; anchor: number; reason: BgZoneReason }[];
  beads: { id: string; src: "graph" | "elems"; segs: number[]; vars: ("D" | "W")[]; D_nom: number | null; W_nom: number | null; tier: number | null; w_segs?: number[] | null; w_cover?: number | null }[];
  /** 대칭 묶기 제안(BG-D-21) — 세그먼트 앵커 쌍 */
  sym_pairs: [number, number][];
}
/** POST …/select/derive 응답 */
export type DoeDeriveOut = SelectionDerived;
/** GET …/selection 응답(없으면 null) */
export interface DoeSelectionOut {
  rev: number;
  sha256: string;
  input: DoeSelectionAny;
  derived: DoeSelectionDerived;
  updated_by_name: string;
  updated_at: string;
}
/** v0.16.2 DoeStudyOut.prep.auto — 자동 탐지 결과(워커 BD_PREP_REGISTER). step·code = 실패 단계·코드(성공이면 null) */
export interface DoePrepAuto {
  ok: boolean;
  step: string | null;
  code: string | null;
  /** prep/select/auto_selection.json 있음(GET …/select/auto 가능) */
  available: boolean;
  n_beads: number;
  selection_sha256: string | null;
}
/** v0.16.2 GET …/select/auto 비드 대응 1행(paicad 비드 → b<i>) */
export interface DoeSelectAutoMap {
  bead: string;
  paicad_id: string | number | null;
  n_floor: number;
}
/** v0.16.2 GET /doe/studies/{id}/select/auto(esl_bead_auto.md §3.3) — 자동 탐지 seed. 404 AUTO_NOT_AVAILABLE · 409 PREP_NOT_READY */
export interface DoeSelectAutoOut {
  /** v0.17.0 schema 2 스터디 = 그래프 seed(schema 2) */
  selection: DoeSelectionAny;
  /** v0.17.0 seed 출처(schema 2 = "graph", 옛 = 없음/paicad) */
  source?: "graph" | "paicad" | null;
  /** v0.17.0 paicad 힌트(AUTO_SLOPE_DIFF 등 — 미리 채우지 않음). 서버 스키마 null 불가(없으면 키 없음·[]) */
  hints?: DoeWarning[];
  /** 정규화 sha(수동 저장과 같은 식) — 서버 스키마 null 허용 */
  sha256: string | null;
  map: DoeSelectAutoMap[];
  warnings: DoeWarning[];
  paicad_version: string | null;
}
/** DoeStudyOut.selection 요약 */
export interface DoeSelectionSummary {
  rev: number;
  sha256: string;
  mesh_sha256?: string | null;
  n_beads?: number;
  n_warnings?: number;
  updated_by_name?: string;
  updated_at?: string;
}
/** select/view/select_manifest.json(schema esl/bead_select_view/1) */
export interface DoeSelectViewManifest {
  schema: string;
  n_nodes: number;
  n_elems: number;
  n_tris: number;
  mesh_sha256: string;
  h_med: number;
  plate_normal: [number, number, number];
  fixed: { scan_n: number; source?: "scan" | "none" };
  glb?: { name: string; bytes: number };
  /** select.bin 섹션 배치(코어 bead_select.view_files — 섹션마다 4바이트 경계 채움) */
  bin: { name: string; bytes: number; layout: DoeSelectBinSection[] };
}
/** select.bin 섹션 1개: offset = 바이트, count = 원소 수, dtype = numpy dtype.str('<u4' | 'u1') */
export interface DoeSelectBinSection {
  name: string;
  dtype: string;
  offset: number;
  count: number;
}
/** basis.json 변수 1개(순서 = basis.bin). R_mm = 폭 변수 블렌딩 반경(깊이 변수 null) */
export interface DoeBasisVar {
  name: string;
  type: "D" | "W" | "A";
  bead: string;
  nominal: number;
  n: number;
  R_mm: number | null;
  /** v0.25.0 hinge 변수: basis.bin 에 vec 뒤 [g:f32×n] 꼬리, c = 입구 둥글림 상수(mm). 키 없음 = linear */
  form?: "hinge";
  c?: number;
}
/** select/basis?meta=1 → basis.json(schema esl/bead_select_basis/1, 변수 순서 = basis.bin). 비드 방향 n̂_b 는 없음 — basis.bin 이 3D 벡터 전체를 담는다 */
export interface DoeBasisMeta {
  schema?: string;
  /** basis.bin sha256(헤더 X-ESL-Basis-Sha 와 같음) */
  sha256: string;
  selection_sha256: string;
  basis_sha256?: string | null;
  mesh_sha256?: string;
  cfg_sha256?: string;
  n_nodes?: number;
  vars: DoeBasisVar[];
}

// ---------------------------------------------------------------- v0.17.0 BEADGRAPH(esl_beadgraph.md §2.5·§5.1·§6.1)
export type BgSide = "top" | "bottom" | "left" | "right";
export type BgSegType = "ring" | "leg" | "channel" | "pocket" | "flare" | "corner" | "tooth" | "spur" | "plateau" | "area" | "base";
export type BgJunctionType = "T" | "X" | "L" | "W" | "Y" | "step" | "split";
export type BgZoneReason = "junction" | "corner" | "short_strip" | "spur" | "step" | "split";
export type BgFloorKind = "base" | "base_fragment" | "bead" | "area" | "island";
export interface BgFloor {
  id: number;
  anchor: number;
  level: number;
  rel_height: number;
  parent: number;
  tier: number;
  kind: BgFloorKind;
  island: number;
  area: number;
  n_elems: number;
  outer_free_frac: number;
  network: number;
}
export interface BgTransition {
  id: number;
  upper: number;
  lower: number;
  type: "parent-child" | "junction" | "self" | "other";
  child: number;
  n_elems: number;
  step_mm?: number;
}
export interface BgNetwork {
  id: number;
  floor: number;
  segments: number[];
  junction_zones: number[];
}
export interface BgSegment {
  id: number;
  anchor: number;
  floor: number;
  parent: number;
  tier: number;
  network: number;
  type: BgSegType;
  side: BgSide | null;
  rel_depth: number;
  D: number;
  entry_width: number | null;
  floor_width: number | null;
  length: number | null;
  open_end: boolean;
  junctions: number[];
  children: number[];
  islands: number[];
  fixed_n: number;
  n_elems: number;
  /** 평면 골격 [x, y](≤ 256 점) */
  skeleton: [number, number][];
}
export interface BgJunction {
  id: number;
  type: BgJunctionType;
  plan: [number, number];
  pos: [number, number, number];
  radius: number;
  segments: number[];
  floors: number[];
  zone: number;
  step_mm?: number;
}
export interface BgJunctionZone {
  id: number;
  anchor: number;
  network: number;
  reason: BgZoneReason;
  junctions: number[];
  adj_segments: number[];
  n_elems: number;
}
export interface BgIsland {
  id: number;
  anchor: number;
  floors: number[];
  parent: number;
  owner_segment: number;
  size_mm: number;
  rel_height: number;
  lance: boolean;
  straddle: boolean;
  touch: { kind: string; ids: number[]; n: number }[];
  fixed: boolean;
  plan: [number, number];
  n_elems: number;
}
export interface BgHole {
  id: number;
  plan: [number, number];
  center: [number, number, number];
  d_eq: number;
  area: number;
  circularity: number;
  owner_floor: number;
  owner_island: number;
  lance_slot: boolean;
  fixed: boolean;
  n_nodes: number;
}
/** beadgraph/1 그래프(요소별 배열 없음 — 화면은 graph.bin) */
export interface BeadGraph {
  schema: string;
  version: string;
  rules: number;
  morph_rules: number;
  input: { n_nodes: number; n_elems: number; n_tri: number; n_fixed: number; sha256: string };
  cfg?: Record<string, unknown>;
  cfg_sha256?: string;
  /** origin = 평면 좌표 원점(코어: 평면 좌표 = [X·e1, X·e2] − origin — 골격·split at 이 이 좌표). 옛 그래프는 없음 = [0, 0] */
  frame: { n0: [number, number, number]; e1: [number, number, number]; e2: [number, number, number]; h_mm: number; origin?: [number, number]; bbox_center?: [number, number] };
  root: number;
  root_group: number[];
  floors: BgFloor[];
  transitions: BgTransition[];
  networks: BgNetwork[];
  segments: BgSegment[];
  junctions: BgJunction[];
  junction_zones: BgJunctionZone[];
  islands: BgIsland[];
  holes: BgHole[];
  warnings: DoeWarning[];
}
/** GET /doe/studies/{sid}/select/graph — 404 GRAPH_NOT_AVAILABLE(schema 1·GRAPH_FAILED), 409 PREP_NOT_READY */
export interface DoeSelectGraphOut {
  graph: BeadGraph;
  sha256: string;
  edits_applied: null;
  warnings: DoeWarning[];
  /** 서버 스키마 null 허용(graph.json 에 판 기록이 없을 때) */
  beadgraph_version: string | null;
  rules: number | null;
  morph_rules: number | null;
}
/** 세그먼트 참조(앵커 = 그 집합 최소 요소 index, BG-D-12) | 네트워크 묶기(BG-D-18) */
export type BgSegRef = { anchor: number } | { network: number };
/** 그래프 편집(BG-D-37) — 적용 순서 toggle → merge → split */
export interface BgEdits {
  toggle: { anchor: number; as: "bead" | "island" }[];
  merge: { anchor: number }[][];
  split: { anchor: number; at: [number, number] }[];
}
/** schema 2 그래프 비드(세그먼트 참조) */
export interface DoeBeadSelGraph {
  id: string;
  name?: string;
  src: "graph";
  segs: BgSegRef[];
  /** 기본 = 가능한 것 전부(키 생략) */
  vars?: ("D" | "W")[];
  /** 그래프 비드 기본 1 — 0 일 때만 키(BG-D-36) */
  hold_fixed?: 0;
}
/** schema 2 요소 비드 = schema 1 비드 본문 그대로 + src */
export type DoeBeadSelElems = DoeBeadSel & { src: "elems" };
/** SelectionIn schema 2(BG-D-36) */
export interface DoeSelectionV2 {
  schema_version: 2;
  feature_angle_deg: number;
  /** 그래프 없음(GRAPH_FAILED) = 키 없음 — elems 비드만 */
  graph?: { sha256: string; rules: number; edits: BgEdits };
  beads: (DoeBeadSelGraph | DoeBeadSelElems)[];
  /** 대칭 묶기(BG-D-21) */
  ties: string[][];
  fixed_user: DoeElemSet;
  exclude: DoeElemSet;
  /** v0.25.0 추가 비드(없음·빈 목록 = 키 없음) */
  virtual_beads?: VirtualBeadIn[];
}
/** 저장·seed 선택(schema 1 | 2) */
export type DoeSelectionAny = DoeSelectionIn | DoeSelectionV2;
