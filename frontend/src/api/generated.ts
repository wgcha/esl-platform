// 자동 생성 파일 — 손으로 고치지 않는다. 원본: docs/contracts/openapi_p1b.json(components.schemas)
// 다시 만들기: npm run gen:api (scripts/gen-api.mjs). 더 좁은 타입은 types.ts 등에서 그 필드만 덮어쓴다.

export interface AnalysisCreate {
  filters?: AnalysisFilters;
  options?: AnalysisOptions;
  project_id: string;
  target_entry_id?: string | null;
  title?: string | null;
}

export interface AnalysisFileOut {
  downloadable: boolean;
  kind: "report" | "optdeck" | "analysis" | "log" | "other";
  path: string;
  rel: string;
  size: number;
}

export interface AnalysisFilters {
  drop_class?: string[] | null;
  drop_type?: string[] | null;
  entry_ids?: string[] | null;
  inch?: number[] | null;
  model?: string[] | null;
  orient?: string[] | null;
  scenario?: string[] | null;
  verdict?: string[] | null;
}

export interface AnalysisOptions {
  base_design?: string | null;
  n_representative?: number | null;
  normalization?: "none" | "mass" | "inch2" | null;
  objective?: "minmax" | "weighted" | null;
  optdeck_cases?: "all" | "representative" | "representative+worst" | null;
  svd_energy?: number | null;
  target_inch?: number | null;
  target_mass?: number | null;
  worst_case?: boolean | null;
  xcompare?: boolean | null;
}

export interface AnalysisOut {
  can_delete: boolean;
  created_at: string;
  created_by: string;
  created_by_name: string;
  delete_blocked?: string | null;
  dir_rel: string;
  entry_ids: string[];
  excluded_ineligible?: number | null;
  filters: Record<string, unknown>;
  folder_path: string;
  id: string;
  job?: JobOut | null;
  job_id?: string | null;
  n_entries: number;
  optdeck_rel?: string | null;
  options: Record<string, unknown>;
  project_id: string;
  report_rel?: string | null;
  result?: Record<string, unknown> | null;
  result_rel?: string | null;
  status: string;
  target_entry_id?: string | null;
  title?: string | null;
  updated_at: string;
}

export interface ArtifactOut {
  case_id: string;
  created_at: string;
  downloadable: boolean;
  id: string;
  job_id?: string | null;
  kind: string;
  path: string;
  rel: string;
  size: number;
}

export interface BeadIn {
  angle: number;
  height: number;
  min_width: number;
}

export interface BrowseEntry {
  hint?: "rad" | "results" | "h3d" | null;
  mtime: number;
  name: string;
  size?: number | null;
  type: "dir" | "file";
}

export interface BrowseOut {
  abs_path?: string | null;
  entries: BrowseEntry[];
  hint?: "results" | null;
  limit: number;
  offset: number;
  parent?: string | null;
  path: string;
  root?: number | null;
  roots: BrowseRoot[];
  total: number;
  truncated: boolean;
}

export interface BrowseRoot {
  index: number;
  kind: "input" | "upload" | "spdm";
  label: string;
  path: string;
  writable: boolean;
}

export interface CaseCreate {
  folder_name: string;
  h3d_path?: string | null;
  part_title?: string | null;
  project_id: string;
  rad_path: string;
  results_dir?: string | null;
  /** v0.13.0 생성 후 일괄 실행(①→④, 같은 요청에서 시작) */
  run_all?: boolean;
  title: string;
}

/** #49 Case 목록: 이 Case 에서 등록된 라이브러리 현황(ACTIVE 항목 수·최신 항목 판정). */
export interface CaseLibraryOut {
  count?: number;
  latest_entry_id?: string | null;
  latest_registered_at?: string | null;
  latest_status?: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | "LEGACY" | null;
}

export interface CaseOut {
  case_dir: string;
  created_at: string;
  created_by: string;
  created_by_name: string;
  current_esl_run_id?: string | null;
  current_support_set_id?: string | null;
  extract_summary?: Record<string, unknown> | null;
  folder_name: string;
  folder_path: string;
  h3d_path?: string | null;
  id: string;
  input_fingerprint: Record<string, unknown>;
  input_h3d_meta?: Record<string, unknown> | null;
  input_kind?: "RESULTS" | "H3D";
  library?: CaseLibraryOut | null;
  part_id?: number | null;
  part_title: string;
  project_id: string;
  rad_path: string;
  results_dir: string;
  /** v0.13.0 최신 일괄 실행 1행(없으면 null) */
  run_all?: RunAllOut | null;
  /** v0.13.0 POST /cases run_all 시작 실패 {code, message} */
  run_all_error?: Record<string, unknown> | null;
  stage_status?: Record<string, StageState> | null;
  status: string;
  step_status?: Record<string, StageState> | null;
  title: string;
  tstar?: Record<string, unknown> | null;
  updated_at: string;
  version: number;
}

export interface CasePatch {
  part_title?: string | null;
  title?: string | null;
  version: number;
}

export interface ChangelogEntry {
  date?: string | null;
  sections: Record<string, string[]>;
  version: string;
}

export interface ClientCodeCreate {
  project_id: string;
}

export interface ClientCodeOut {
  code: string;
  expires_at: string;
  project_id: string;
}

export interface ClientExchange {
  code: string;
  device_name: string;
  /** 받을 토큰 종류: upload(업로드) | mcp(AI CLI 연결) */
  purpose?: "upload" | "mcp";
}

export interface ClientExchangeOut {
  expires_at: string;
  project: ClientProject;
  token: string;
  token_id: string;
  user: ClientUser;
}

export interface ClientProject {
  id: string;
  name?: string | null;
}

export interface ClientTokenOut {
  created_at: string;
  device_name: string;
  expires_at: string;
  id: string;
  kind: "upload" | "mcp";
  last_used_at?: string | null;
  project_id: string;
  project_name?: string | null;
  revoked_at?: string | null;
  state: "ACTIVE" | "EXPIRED" | "REVOKED";
  token_prefix: string;
  user_id: string;
  username: string;
}

export interface ClientUser {
  display_name: string;
  user_id: string;
  username: string;
}

export interface ColorRange {
  max?: number | null;
  min?: number | null;
}

/** 견고한 자동 범위(계약 esl_disp_primary.md §14.2): P99 를 유효숫자 2자리로 올림. raw = 올림 전 분위값. */
export interface ColorRangeRobust {
  basis?: string;
  max?: number | null;
  min?: number | null;
  raw?: number | null;
}

/**
 * v0.14.0 ④ 형상 1개(esl_step_compare.md §3): 업로드 세션 1개에 STEP 1개(rel 생략) 또는 여러 개(rel 로 고름). name 은 앞뒤 공백 제거 후 1..64자·제어문자 금지
 * (서비스가 검사 — 422 SHAPE_NAME_INVALID), reference = 기준(최대 1개, 없으면 첫 ESL Case 메시).
 */
export interface CompareShapeIn {
  name: string;
  part_id?: number | null;
  reference?: boolean;
  rel?: string | null;
  source?: "step" | "mesh";
  upload_id: string;
}

export interface ComparisonCreate {
  base_version?: string | null;
  filters?: ComparisonFilters;
  model: string;
  new_version: string;
  options?: ComparisonOptions;
  project_id: string;
  title?: string | null;
}

export interface ComparisonFilters {
  drop_class?: string[] | null;
  drop_type?: string[] | null;
  inch?: number[] | null;
  orient?: string[] | null;
  scenario?: string[] | null;
  verdict?: string[] | null;
}

export interface ComparisonOptions {
  cos_min?: number | null;
  n_representative?: number | null;
}

export interface ComparisonOut {
  base_entry_ids: string[];
  base_version: string;
  can_delete: boolean;
  created_at: string;
  created_by: string;
  created_by_name: string;
  delete_blocked?: string | null;
  dir_rel: string;
  filters: Record<string, unknown>;
  folder_path: string;
  id: string;
  job?: JobOut | null;
  job_id?: string | null;
  model: string;
  n_paired: number;
  new_entry_ids: string[];
  new_version: string;
  options: Record<string, unknown>;
  project_id: string;
  report_rel?: string | null;
  result?: Record<string, unknown> | null;
  result_rel?: string | null;
  status: string;
  title?: string | null;
  updated_at: string;
  verdict?: "CONVERGED" | "ITERATE" | null;
}

export interface ConfigIssue {
  key: string;
  message: string;
}

export interface ConfigStatus {
  errors: ConfigIssue[];
  ok: boolean;
}

export interface DeformModeOut {
  auto?: "dent" | "twist" | "bend" | null;
  effective?: "dent" | "twist" | "bend" | null;
  metrics?: Record<string, unknown>;
  rule_version?: number | null;
  user?: "dent" | "twist" | "bend" | null;
  user_at?: string | null;
  user_by?: string | null;
}

export interface DeleteBlockOut {
  code: string;
  job_id?: string | null;
  job_type?: string | null;
  message: string;
  state?: string | null;
  verify_drop_id?: string | null;
}

export interface DeleteCheckOut {
  blocked: DeleteBlockOut[];
  can_delete: boolean;
  folders: DeleteFolderOut[];
  id: string;
  kind: DeleteKind;
  n_jobs: number;
  n_opt_unlinked: number;
  n_verify_drops: number;
  title: string;
}

export interface DeleteFolderOut {
  exists: boolean;
  rel: string;
}

export type DeleteKind = "DOE" | "OPT" | "ANALYSIS" | "COMPARE";

export interface DeleteOut {
  deleted: boolean;
  deletion_id: string;
  id: string;
  kind: DeleteKind;
  n_jobs: number;
  n_opt_unlinked: number;
  n_verify_drops: number;
  purge: "PENDING" | "ABSENT";
}

export interface DiffRow {
  current?: unknown;
  key: string;
  label: string;
  past?: unknown;
}

/**
 * 변위 전 노드 분석 2D 점(계약 esl_disp_primary.md §7). points 행 = [node_id, a, b, value, is_support].
 * layer: err = e/U, rel = ‖d_rel‖, val = ‖d_val‖. 다운샘플 셀 대표 = e 최대 노드.
 */
export interface DispFieldOut {
  U: number;
  cell?: number[] | null;
  color_range: ColorRange;
  color_range_robust?: ColorRangeRobust | null;
  decimated: boolean;
  layer: "err" | "rel" | "val";
  n_returned: number;
  n_total: number;
  plane: FieldPlane;
  points: ((number | null)[])[];
  validation_id: string;
}

/** v0.24.0 엔트리별 경계력 ESL 자료(Case 04_esl/bforce.json 요약 — 데이터 등급·평형·재현). */
export interface DoeBforceEntryOut {
  abar_g?: number | null;
  corr_rel?: number | null;
  entry_id: string;
  eq_force_rel?: number | null;
  eq_moment_rel?: number | null;
  grade: string;
  label: string;
  limits?: string[];
  mass_source?: string | null;
  n_shared?: number | null;
  plastic_frac?: number | null;
  plastic_max?: number | null;
  reaction_rel?: number | null;
  reason?: string | null;
  recon_mac?: number | null;
  recon_umax_err?: number | null;
  res_force_rel?: number | null;
  res_moment_rel?: number | null;
  sign_suspect?: boolean | null;
  source?: string | null;
  unbalanced?: boolean | null;
}

/** v0.24.0 노드 힘 출처 블록(경계력·내력 공통 형식 — source): status ok | unavailable(데이터 등급·하중 찾기 사유), 등급 최솟값, 한계 문구. */
export interface DoeBforceOut {
  code?: string | null;
  entries?: DoeBforceEntryOut[];
  grade_min?: string | null;
  limit_text?: string[];
  limits?: string[];
  n_designs?: number;
  n_failed?: number;
  reason?: string | null;
  recon_mac_min?: number | null;
  source?: string | null;
  status: string;
}

export interface DoeCheckIn {
  bead_source?: "auto" | "manual" | null;
  cell_size_mm?: number | null;
  entry_ids: string[];
  inch?: number | null;
  load_source?: string | null;
  load_source_ack?: boolean | null;
  load_transfer?: "work" | "cell" | null;
  mesh_mode?: "cad" | "remesh" | "freeform" | "auto" | null;
  mesh_refine?: boolean | null;
  mesh_upload_id?: string | null;
  part_title?: string | null;
  project_id: string;
  scenario: "same" | "mesh" | "step" | "compare" | "select";
  select_base?: "case" | "mesh" | "step" | null;
  shapes?: CompareShapeIn[] | null;
  step_upload_id?: string | null;
}

export interface DoeCheckOut {
  base?: Record<string, unknown> | null;
  entries: Record<string, unknown>[];
  load_transfer?: Record<string, unknown> | null;
  mesh?: MeshCheckOut | null;
  mesh_mode?: "cad" | "remesh" | "freeform" | "auto" | null;
  mesh_size_default_mm?: number | null;
  ok: boolean;
  props_default?: Record<string, unknown> | null;
  reference_source?: "step" | "case" | null;
  remesh_available?: boolean | null;
  shapes?: Record<string, unknown>[] | null;
  size?: Record<string, unknown> | null;
  step?: Record<string, unknown> | null;
  step_graph?: Record<string, unknown> | null;
  warnings?: Record<string, unknown>[];
}

/** v0.24.7 DM §6.1 복제 본문 {title?, depth_section?} — 모르는 키·값 422. depth_section 은 select 시나리오만(그 밖 422 INVALID_PARAMS). */
export interface DoeCloneIn {
  depth_section?: "entry_fixed" | "floor_fixed" | null;
  title?: string | null;
}

export interface DoeFileOut {
  downloadable?: boolean;
  rel: string;
  size?: number;
}

export interface DoeJigDiagEntryOut {
  F_region_sum: number[];
  body?: number[] | null;
  contrib: Record<string, number>;
  dirs: Record<string, string>;
  entry_id: string;
  err_max: number;
  forces: DoeJigDiagForceOut[];
  kk: number;
  label: string;
  mac: number;
  mac_nomodes?: number | null;
  modes: Record<string, unknown>[];
  rot_deg: number;
  tgt_out_frac: number;
  tie_rel: number;
  tie_rel_groups?: number[];
  umax_err: number;
  umax_err_nomodes?: number | null;
  umax_fit: number;
  umax_tgt: number;
  work_eff: number;
}

export interface DoeJigDiagForceOut {
  F: number[];
  F_mag: number;
  F_n: number;
  F_t1: number;
  F_t2: number;
  active: boolean;
  kind: string;
  region: number;
}

/** v0.23.3 기준 d000 엔트리별 지그 진단(목표 u_tgt·맞춤 u_fit·오차 3D 폴더 + 진단 값). */
export interface DoeJigDiagOut {
  entries: DoeJigDiagEntryOut[];
  n_contact: number;
  n_jig: number;
  n_patch: number;
  regions: DoeJigDiagRegionOut[];
  regions_from?: string | null;
  tie_groups?: DoeJigTieGroupOut[];
  tie_partner_source?: "deck" | "none" | "failed" | null;
  tie_spread?: number | null;
}

/** v0.23.3 지그 진단 영역(esl_jig_view.md §5 — types.ts 와 check:api 대조). */
export interface DoeJigDiagRegionOut {
  area_mm2: number;
  center: number[];
  id: number;
  kind: "contact" | "patch";
  n_nodes: number;
  part?: number | null;
  part_title?: string | null;
}

export interface DoeJigEntryOut {
  F_sum_abs: number;
  cancel_rel: number;
  entry_id: string;
  err_p95: number;
  label: string;
  mac: number;
  mac_nomodes?: number | null;
  n_active: number;
  rot_deg: number;
  umax_err: number;
  umax_err_nomodes?: number | null;
  work_eff: number;
}

/** v0.24.8 격자 크기 수렴 진단 1크기(esl_jig_grid_map.md §4.2·§6 — d000, 방식·엔트리 최악). */
export interface DoeJigGridConvOut {
  cell_mm: number;
  dpi_max?: number | null;
  dumax_max?: number | null;
  mac_min?: number | null;
}

/**
 * v0.24.8 fix(D-0.24.8-JG-23): 기준 d000 ↔ 형상 메시 비교(요소 변 길이 중앙값 h mm·삼각형 요소 비율) — mismatch 참 = 격자 순위
 * noise_floor ≥ 설정 noise_floor_mismatch, 정보 JIG_GRID_MESH_MISMATCH. h_min·h_max·tri_max = 기준 밖 형상들(형상 없음 = null).
 */
export interface DoeJigGridMeshOut {
  h_max?: number | null;
  h_min?: number | null;
  h_ref: number;
  mismatch: boolean;
  tri_max?: number | null;
  tri_ref: number;
}

/** v0.24.8 방식별 격자 진단(esl_jig_grid_map.md §6 — result.json jig.methods{src}.grid 값 그대로, types.ts 와 check:api 대조). */
export interface DoeJigGridMethodOut {
  alpha?: number | null;
  case_recon_mac_min?: number | null;
  conv?: DoeJigGridConvOut[];
  n_failed: number;
  n_ok: number;
  recon_mac_d000?: number | null;
  recon_umax_err_d000?: number | null;
}

/** v0.24.8 fix(D-0.24.8-JG-26): 형상별 오차 범위 — 기준과 메시가 다른 형상 id 와 그 형상 행에 쓴 noise_floor(= max(기본, noise_floor_mismatch)). */
export interface DoeJigGridNfOut {
  id: string;
  noise_floor: number;
}

/** v0.24.8 스터디 격자 지그 요약(esl_jig_grid_map.md §1.5·§6 — result.json jig.grid 값 그대로, 최악값). */
export interface DoeJigGridOut {
  cell_mm: number;
  corr_rel_max?: number | null;
  frame_shift_max_mm?: number | null;
  k_scale_max?: number | null;
  k_scale_min?: number | null;
  load_dF_max?: number | null;
  load_dM_max?: number | null;
  mesh?: DoeJigGridMeshOut | null;
  n_forced_shapes?: number | null;
  n_groups: number;
  n_ref_shapes?: number | null;
  n_shapes: number;
  n_shapes_failed: number;
  noise_floor?: number | null;
  noise_floor_mismatch_applied?: DoeJigGridNfOut[] | null;
  sample_outside_max?: number | null;
  small_frac_max?: number | null;
  tie_area_ratio_max?: number | null;
  tie_area_ratio_min?: number | null;
  tie_miss_max?: number | null;
  warnings?: string[];
}

/**
 * v0.24.6 지그 방식 한 개의 상태(esl_viewer_hv.md §9.2 — 코어 result.json jig.methods{src} 값 그대로, types.ts 와 check:api 대조).
 * status = 코어 문자열(ok·poor·fallback·unsupported 등 — 좁히지 않고 통과), 실패 = code·detail.
 */
export interface DoeJigMethodOut {
  bc?: Record<string, unknown> | null;
  code?: string | null;
  detail?: string | null;
  fit_mac_min?: number | null;
  fit_umax_err_max?: number | null;
  grid?: DoeJigGridMethodOut | null;
  limits?: string[];
  method?: string | null;
  method_name?: string | null;
  n_jig?: number | null;
  spring?: Record<string, unknown> | null;
  status: string;
  tie_dofs?: "normal" | "translation" | null;
  warnings?: string[];
}

/** v0.23.0 지그 순위 진단(esl_jig_rank.md §4 고정 필드명 — types.ts DoeJigOut 와 check:api 대조). */
export interface DoeJigOut {
  cancel_rel_max?: number | null;
  code?: string | null;
  entries: DoeJigEntryOut[];
  fit_mac_min?: number | null;
  fit_mac_min_nomodes?: number | null;
  fit_umax_err_max?: number | null;
  fit_umax_err_max_nomodes?: number | null;
  fit_work_eff_min?: number | null;
  grid?: DoeJigGridOut | null;
  hz_321?: number[] | null;
  hz_jig?: number[];
  hz_ratio?: number | null;
  methods?: Record<string, DoeJigMethodOut> | null;
  n_contact: number;
  n_jig: number;
  n_modes?: number;
  n_patch: number;
  n_regions: number;
  region_source?: "contact" | "mixed" | "patch" | null;
  status: "ok" | "poor" | "fallback" | "unsupported";
  th: DoeJigThOut;
  tie_dofs?: "normal" | "translation" | null;
  tie_rel_max?: number | null;
  tie_spread?: number | null;
  transfer?: "base" | "grid" | null;
}

export interface DoeJigThOut {
  cancel_warn: number;
  mac_min: number;
  tie_rel_warn: number;
  tie_spread_min?: number | null;
  umax_err_max: number;
  work_eff_min: number;
}

/** v0.23.3 지그 노드 상대 부품별 요약(esl_jig_view.md §1.6 — 현장 2026-11-18 추가, 보고만). */
export interface DoeJigTieGroupOut {
  bbox_mm: number[];
  cluster_dmax_mm: number;
  kinds: string[];
  n_clusters: number;
  n_nodes: number;
  other_part_id?: number | null;
  other_part_title?: string | null;
}

export interface DoeMatrixIn {
  spec: DoeSpec;
  version: number;
}

export interface DoeMatrixOut {
  designs: Record<string, unknown>[];
  dropped_duplicates: number;
  load_follow?: "node" | "spatial" | null;
  matrix_sha256: string;
  n_designs: number;
  spec: Record<string, unknown>;
  warnings?: Record<string, unknown>[];
}

export interface DoeParamsOut {
  beads: Record<string, unknown>[];
  params: Record<string, unknown>[];
  warnings?: Record<string, unknown>[];
}

export interface DoePerEslDesign {
  id: string;
  name?: string | null;
  per_esl: Record<string, unknown>[];
}

export interface DoePerEslOut {
  designs: DoePerEslDesign[];
  esl: Record<string, unknown>[];
  ratio_tol?: number | null;
}

export interface DoePlanOut {
  a_points?: Record<string, unknown>[];
  beads?: Record<string, unknown>[];
  elems: PlanViewElems;
  fixed?: Record<string, unknown>[];
  frame: PlanViewFrame;
  holes: number[][][];
  links?: Record<string, unknown>[];
  load_points?: Record<string, unknown>[];
  nodes_ab?: number[][] | null;
  outline: number[][];
  region_ab?: number[][][] | null;
  warnings?: string[];
}

export interface DoeProps {
  E: number;
  nu: number;
  t: number;
}

/** v0.23.3 하중 정의 탭 1개의 순위 보기(그 지표로 일관된 순위·score·개선율·최악 ESL·민감도 — 다른 쪽 키 없음). */
export interface DoeRankViewOut {
  C_ref: number;
  baseline: Record<string, unknown>;
  best_clean?: string | null;
  counts?: Record<string, unknown>[] | null;
  metric: string;
  n_failed: Record<string, number>;
  n_ok: number;
  n_ref?: number | null;
  n_skipped: Record<string, number>;
  per_esl_inline: boolean;
  ranking: Record<string, unknown>[];
  sensitivity?: Record<string, unknown> | null;
  sensitivity_reason?: string | null;
}

export interface DoeRankViewsOut {
  bforce?: DoeRankViewOut | null;
  fint?: DoeRankViewOut | null;
  full?: DoeRankViewOut | null;
  jig?: DoeRankViewOut | null;
  jig_disp?: DoeRankViewOut | null;
  jig_spring?: DoeRankViewOut | null;
}

export interface DoeResultOut {
  C_ref: number;
  C_ref_solve?: number | null;
  baseline: Record<string, unknown>;
  best?: Record<string, unknown> | null;
  bforce?: DoeBforceOut | null;
  bforce_add?: DoeView3dRegenOut | null;
  boundary_warnings_n: number;
  counts?: Record<string, unknown>[] | null;
  cross_mesh?: boolean | null;
  esl?: Record<string, unknown>[];
  eval_region?: Record<string, unknown> | null;
  excluded?: Record<string, unknown>[];
  fint?: DoeBforceOut | null;
  fint_add?: DoeView3dRegenOut | null;
  jig?: DoeJigOut | null;
  jig_diag?: DoeJigDiagOut | null;
  jig_on_clone?: boolean | null;
  jig_plan?: "base" | "grid" | "none" | null;
  lin_form?: "ritz" | "taylor" | null;
  load_follow?: Record<string, unknown> | null;
  load_source?: string | null;
  load_transfer?: Record<string, unknown> | null;
  metric?: "lin" | "solve" | "jig" | "jd" | "js" | "bf" | "fi" | null;
  metric_default?: "lin" | "solve" | "jig" | "jd" | "js" | "bf" | "fi" | null;
  metric_effective?: "lin" | "solve" | "jig" | "jd" | "js" | "bf" | "fi" | null;
  n_failed: Record<string, number>;
  n_ok: number;
  n_ref?: number | null;
  n_skipped: Record<string, number>;
  noise_floor?: number | null;
  per_esl_inline?: boolean;
  rank?: Record<string, unknown> | null;
  rank_views?: DoeRankViewsOut | null;
  ranking: Record<string, unknown>[];
  ratio_tol?: number | null;
  reference_source?: "step" | "case" | null;
  scenario?: "same" | "mesh" | "step" | "compare" | "select" | null;
  scene_add?: DoeSceneAddOut | null;
  scene_view?: DoeSceneViewOut | null;
  sensitivity?: Record<string, unknown> | null;
  sensitivity_reason?: string | null;
  sort?: string;
  source_add?: Record<string, DoeView3dRegenOut> | null;
  summary?: Record<string, unknown> | null;
  view3d: string[];
  view3d_bf?: Record<string, string> | null;
  view3d_bf_esl?: Record<string, string> | null;
  view3d_bf_recon?: Record<string, string> | null;
  view3d_bf_ref?: Record<string, string> | null;
  view3d_esl?: Record<string, string> | null;
  view3d_fi?: Record<string, string> | null;
  view3d_fi_esl?: Record<string, string> | null;
  view3d_fi_recon?: Record<string, string> | null;
  view3d_fi_ref?: Record<string, string> | null;
  view3d_jd?: Record<string, string> | null;
  view3d_jd_esl?: Record<string, string> | null;
  view3d_jd_ref?: Record<string, string> | null;
  view3d_jig?: Record<string, string> | null;
  view3d_jig_esl?: Record<string, string> | null;
  view3d_jig_ref?: Record<string, string> | null;
  view3d_js?: Record<string, string> | null;
  view3d_js_esl?: Record<string, string> | null;
  view3d_js_ref?: Record<string, string> | null;
  view3d_ref?: Record<string, string> | null;
  view3d_regen?: DoeView3dRegenOut | null;
  warnings?: Record<string, unknown>[];
}

export interface DoeRunIn {
  matrix_sha256?: string | null;
  solver?: string;
  version: number;
}

/** v0.25.1 VL [씬 3D 만들기] 가능 여부: ok = 권한·작업 조건·설정 enabled 모두 충족, blocked = 막힌 이유(ok 이면 null). */
export interface DoeSceneAddOut {
  blocked?: string | null;
  ok: boolean;
}

export interface DoeSceneBudgetOut {
  est_mb: number;
  max_mb: number;
}

export interface DoeSceneEntryOut {
  entry_id: string;
  kk: number | string;
}

export interface DoeScenePackOut {
  approx?: DoeSceneSkippedOut[];
  c_kind?: "fu" | "mixed" | null;
  designs: Record<string, string[]>;
  skipped?: DoeSceneSkippedOut[];
}

export interface DoeSceneSkippedOut {
  code: string;
  did?: string | null;
  entry_id?: string | null;
  text: string;
}

/** v0.25.1 VL 사이드카 post/scene_view.json 요약(계약 §6) — packs 키 = 순위 보기 키(full·jig·jig_disp·jig_spring·bforce·fint). */
export interface DoeSceneViewOut {
  budget?: DoeSceneBudgetOut | null;
  entries: DoeSceneEntryOut[];
  packs: Record<string, DoeScenePackOut>;
}

/**
 * v0.16.2 GET …/select/auto(esl_bead_auto.md §3.3): 자동 탐지 seed = SelectionIn schema 1 + 정규화 sha(수동 저장과 같은 식),
 * map[{bead, paicad_id, n_floor}], warnings(AUTO_* 코드), paicad_version.
 */
export interface DoeSelectAutoOut {
  hints?: Record<string, unknown>[];
  map?: Record<string, unknown>[];
  paicad_version?: string | null;
  selection: Record<string, unknown>;
  sha256?: string | null;
  source?: "paicad" | "graph" | "fixed_transfer" | null;
  warnings?: Record<string, unknown>[];
}

export interface DoeSelectDeriveIn {
  bead?: string | null;
  selection: SelectionIn | SelectionInV2;
}

/** v0.17.0 GET …/select/graph(esl_beadgraph.md §6.1): 분류 결과 beadgraph/1(편집 적용 전), sha256 = graph.json 바이트 sha. */
export interface DoeSelectGraphOut {
  beadgraph_version?: string | null;
  edits_applied?: Record<string, unknown> | null;
  graph: Record<string, unknown>;
  morph_rules?: number | null;
  rules?: number | null;
  sha256: string;
  warnings?: Record<string, unknown>[];
}

export interface DoeSelectionOut {
  derived: Record<string, unknown>;
  input: Record<string, unknown>;
  rev: number;
  sha256: string;
  updated_at: string;
  updated_by_name: string;
}

export interface DoeSelectionPutIn {
  selection: SelectionIn | SelectionInV2;
  version: number;
}

export interface DoeSettingsOut {
  boundary: Record<string, unknown>;
  compare?: Record<string, unknown> | null;
  compare_reason?: string | null;
  depth_section?: "entry_fixed" | "floor_fixed" | null;
  depth_section_notes?: Record<string, string> | null;
  doe: Record<string, unknown>;
  enabled: boolean;
  gmsh: Record<string, unknown>;
  load_follow?: Record<string, unknown> | null;
  load_source_default?: string | null;
  load_transfer?: Record<string, unknown> | null;
  max_designs: number;
  max_entries: number;
  mesh: Record<string, unknown>;
  method_sources: Record<string, unknown>;
  paicad: Record<string, unknown>;
  part_title?: string | null;
  pos_u?: Record<string, unknown> | null;
  rank?: Record<string, unknown> | null;
  reason?: string | null;
  scenarios: Record<string, boolean>;
  select?: Record<string, unknown> | null;
  select_reason?: string | null;
  shape_rules?: Record<string, unknown> | null;
  step_max_mb: number;
  virtual_bead?: Record<string, unknown> | null;
}

export interface DoeSpec {
  levels?: number | null;
  method: "lhs" | "halton" | "fullfact";
  n?: number | null;
  params: DoeSpecParam[];
  seed?: number | null;
}

export interface DoeSpecParam {
  hi: number;
  lo: number;
  name: string;
}

export interface DoeStudyIn {
  bead_source?: "auto" | "manual" | null;
  cell_size_mm?: number | null;
  depth_section?: "entry_fixed" | "floor_fixed" | null;
  entry_ids: string[];
  inch?: number | null;
  load_source?: string | null;
  load_source_ack?: boolean | null;
  load_transfer?: "work" | "cell" | null;
  mesh_mode?: "cad" | "remesh" | "freeform" | "auto" | null;
  mesh_refine?: boolean | null;
  mesh_size_mm?: number | null;
  mesh_upload_id?: string | null;
  part_title?: string | null;
  project_id: string;
  props?: DoeProps | null;
  scenario: "same" | "mesh" | "step" | "compare" | "select";
  select_base?: "case" | "mesh" | "step" | null;
  shapes?: CompareShapeIn[] | null;
  step_upload_id?: string | null;
  title?: string | null;
}

export interface DoeStudyOut {
  can_delete: boolean;
  created_at: string;
  created_by_name: string;
  delete_blocked?: string | null;
  doe?: Record<string, unknown> | null;
  entry_ids: string[];
  id: string;
  inputs: Record<string, unknown>;
  job?: JobOut | null;
  phase: "PREP" | "READY" | "PREVIEW" | "PREVIEW_READY" | "RUN" | "DONE" | "FAILED";
  prep?: Record<string, unknown> | null;
  project_id: string;
  redrop_blocked?: string | null;
  redrop_entries?: RedropEntryOut[] | null;
  redrop_ok?: boolean;
  result_ready: boolean;
  scenario: "same" | "mesh" | "step" | "compare" | "select";
  selection?: Record<string, unknown> | null;
  title: string;
  version: number;
}

/** v0.23.3 3D 다시 만들기: available = 지그 계산된 결과, allowed = 권한(admin ∨ 작성자)·작업 조건, reason = 막힌 이유. */
export interface DoeView3dRegenOut {
  allowed: boolean;
  available: boolean;
  reason?: string | null;
}

export interface EntryCreate {
  esl_run_id: string;
  force_reason?: string | null;
  note?: string | null;
  validation_id?: string | null;
}

export interface EntryModel {
  date?: string | null;
  inch?: number | null;
  n_elems?: number | null;
  n_nodes?: number | null;
  name?: string | null;
  part_id?: number | null;
  part_mass?: number | null;
  part_title?: string | null;
  product_mass?: number | null;
  project?: string | null;
  units_label?: string | null;
  version?: string | null;
}

export interface EntryModelPatch {
  date?: string | null;
  inch?: number | null;
  name?: string | null;
  product_mass?: number | null;
  version?: string | null;
}

export interface EntryOut {
  case_id: string;
  case_title?: string | null;
  deform_mode?: DeformModeOut | null;
  dir_rel: string;
  eligible?: boolean;
  esl_run_id: string;
  force_reason?: string | null;
  id: string;
  ineligible_reason?: "LEGACY" | "FAIL" | "UNDETERMINED" | null;
  model: EntryModel;
  note?: string | null;
  project_id: string;
  quality: EntryQuality;
  registered_at: string;
  registered_by: string;
  registered_by_name: string;
  retire_reason?: string | null;
  retired_at?: string | null;
  retired_by_id?: string | null;
  revalidate_block?: Record<string, unknown> | null;
  revalidate_job?: Record<string, unknown> | null;
  scene: EntryScene;
  sha256: string;
  size?: EntrySize | null;
  status: "ACTIVE" | "RETIRED";
  summary?: Record<string, unknown> | null;
  summary_rel: string;
  topo_sha256?: string | null;
  tstar?: Record<string, unknown> | null;
  updated_at: string;
  validation_id?: string | null;
  version: number;
  warnings: string[];
}

export interface EntryPatch {
  deform_mode?: "dent" | "twist" | "bend" | null;
  model?: EntryModelPatch | null;
  note?: string | null;
  scene?: EntryScenePatch | null;
  version: number;
}

export interface EntryQuality {
  confirmed_fail?: Record<string, unknown> | null;
  confirmed_undetermined?: Record<string, unknown> | null;
  disp_max_rel?: number | null;
  disp_noise_rel?: number | null;
  disp_rms_rel?: number | null;
  fail_reasons?: string[];
  field_max_err_pct?: number | null;
  field_p90_err_pct?: number | null;
  hotspot1_rel_err?: number | null;
  noise?: Record<string, unknown> | null;
  reaction_rel?: number | null;
  revalidated?: Record<string, unknown> | null;
  scheme?: string | null;
  status?: string | null;
  strain_exceed_frac?: number | null;
  /** h3d 변형률 결과 source(v0.12.1 esl_strain_fallback.md §5). null = max_strain(옛 등록) */
  strain_source?: "max_strain" | "plastic_strain" | "strain_tensor" | "max_stress" | null;
  undetermined_reason?: string | null;
  verdict?: string | null;
}

export interface EntryRetire {
  reason?: string | null;
}

export interface EntryScene {
  drop_class?: string | null;
  drop_type?: string | null;
  faces?: number[] | null;
  orient?: string | null;
  project?: string | null;
  raw?: string | null;
  round?: string | null;
  scenario?: string | null;
  scene_no?: number | null;
  seq?: number | null;
  suffix?: string | null;
  variant?: string | null;
  warnings?: string[];
}

export interface EntryScenePatch {
  drop_type?: "Corner" | "Edge" | "Face" | null;
  orient?: string | null;
  project?: string | null;
  round?: string | null;
  scenario?: string | null;
  scene_no?: number | null;
  seq?: number | null;
  suffix?: string | null;
  variant?: string | null;
}

export interface EntrySize {
  L_eta?: number | null;
  L_xi?: number | null;
  inch?: number | null;
}

export interface EntrySourceEntry {
  comparable?: boolean | null;
  entry_id: string;
  flags: ("PASS" | "CONDITIONAL" | "caution" | "not_comparable" | "UNDETERMINED" | "FAIL" | "NO_RESULT")[];
  grade: "PASS" | "CONDITIONAL" | "caution" | "not_comparable" | "UNDETERMINED" | "FAIL" | "NO_RESULT";
  limits: string[];
  load_available: boolean;
  load_code?: string | null;
  load_reason?: string | null;
  status?: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | "LEGACY" | null;
  validation_id?: string | null;
}

/** v0.24.4 P3 항목 출처 1행: ④ 검증 출처 행 + 출처 하중 존재·등급(esl_jig_case.md §9). */
export interface EntrySourceRow {
  available: boolean;
  code?: string | null;
  comparable?: boolean | null;
  cond_reasons?: string[];
  cond_text?: string | null;
  fail_reasons: string[];
  flags: ("PASS" | "CONDITIONAL" | "caution" | "not_comparable" | "UNDETERMINED" | "FAIL" | "NO_RESULT")[];
  grade: "PASS" | "CONDITIONAL" | "caution" | "not_comparable" | "UNDETERMINED" | "FAIL" | "NO_RESULT";
  key: string;
  limit_text: string[];
  limits: string[];
  load_available: boolean;
  load_code?: string | null;
  load_reason?: string | null;
  note?: string | null;
  opt_code?: string | null;
  opt_reason?: string | null;
  reaction_role?: "judge" | "info" | null;
  reaction_tol?: number | null;
  reaction_tol_key?: string | null;
  reaction_warn?: number | null;
  reaction_warned?: boolean | null;
  reason?: string | null;
  scheme?: string | null;
  status?: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | "LEGACY" | null;
  undetermined_reason?: string | null;
}

export interface EntrySourceSummary {
  entries: EntrySourceEntry[];
  key: string;
  label?: string | null;
  n: number;
  needs_confirm: boolean;
  unavailable_entry_ids: string[];
  worst: "PASS" | "CONDITIONAL" | "caution" | "not_comparable" | "UNDETERMINED" | "FAIL" | "NO_RESULT";
}

export interface EntrySourcesItem {
  entry_id: string;
  rows: EntrySourceRow[];
  validation_id?: string | null;
}

export interface EntrySourcesOut {
  ids: string[];
  items: EntrySourcesItem[];
  sources: EntrySourceSummary[];
}

export interface EslRunOut {
  case_id: string;
  created_at: string;
  dir_rel: string;
  forces?: Record<string, unknown> | null;
  frame_index: number;
  id: string;
  is_current: boolean;
  job_id: string;
  kabsch?: Record<string, unknown> | null;
  latest_validation_id?: string | null;
  metric: string;
  stale: boolean;
  status: string;
  support_set_id: string;
  supports?: Record<string, unknown>[] | null;
  time?: number | null;
  warnings: unknown[];
}

export interface ExportBatchCreate {
  entry_ids?: string[];
  options?: ExportOptions;
  project_id: string;
  targets?: string[];
}

export interface ExportBatchFile {
  rel: string;
  size: number;
}

export interface ExportBatchItem {
  case_id?: string | null;
  entry_id: string;
  error?: Record<string, unknown> | null;
  files?: ExportBatchFile[];
  id_range?: number[] | null;
  label: string;
  legacy?: boolean;
  state: "PENDING" | "DONE" | "FAILED";
  warnings?: string[];
}

export interface ExportBatchJob {
  case_id?: string | null;
  failure_code?: string | null;
  failure_message?: string | null;
  job_id: string;
  progress_pct?: number | null;
  state: string;
}

export interface ExportBatchOut {
  batch_id: string;
  bundle: ExportBundleInfo;
  created_at?: string | null;
  created_by: string;
  created_by_name?: string | null;
  items: ExportBatchItem[];
  jobs: ExportBatchJob[];
  options: Record<string, unknown>;
  project_id: string;
  state: "QUEUED" | "RUNNING" | "SUCCEEDED" | "PARTIAL" | "FAILED" | "CANCELED";
  targets: string[];
}

export interface ExportBatchSummary {
  batch_id: string;
  created_at?: string | null;
  created_by: string;
  created_by_name?: string | null;
  job_ids?: string[];
  n_items: number;
  project_id: string;
  state: "QUEUED" | "RUNNING" | "SUCCEEDED" | "PARTIAL" | "FAILED" | "CANCELED";
  targets?: string[];
}

export interface ExportBundleInfo {
  bytes?: number | null;
  ready: boolean;
}

export interface ExportOptions {
  id_offset?: "auto" | number;
  id_policy?: "per_model_sequential" | "independent";
}

/**
 * points 행 = [elem_id, a, b, value(null = 값 없음), reason(OK|HOLD|LOW|EXCLUDED|NO_PREV), flags].
 * flags = 비트(1 = 기준 초과 요소, 2 = 소성 영역 epsp>0), 예전 검증 산출물은 0.
 */
export interface FieldOut {
  cell?: number[] | null;
  color_range: ColorRange;
  color_range_robust?: ColorRangeRobust | null;
  decimated: boolean;
  layer: "rad" | "esl" | "err";
  n_returned: number;
  n_total: number;
  plane: FieldPlane;
  points: ((number | string | null)[])[];
  validation_id: string;
}

export interface FieldPlane {
  e1: number[];
  e2: number[];
  origin: number[];
}

export interface ForceRow {
  fx: number;
  fy: number;
  fz: number;
  is_support: boolean;
  mag: number;
  node_id: number;
  x: number;
  y: number;
  z: number;
}

export interface ForcesOut {
  esl_run_id: string;
  n_nodes: number;
  rows: ForceRow[];
}

export interface GraphAnchorRef {
  anchor: number;
}

/** BG-D-37 편집: 적용 순서 toggle → merge → split(코어 beadgraph.apply_edits). */
export interface GraphEditsIn {
  merge?: GraphAnchorRef[][];
  split?: GraphSplitIn[];
  toggle?: GraphToggleIn[];
}

/** 선택이 기준으로 삼은 분류 결과 — sha256 = prep/select/graph.json 바이트 sha(다르면 409 BG_GRAPH_STALE, BG-D-38). */
export interface GraphRefIn {
  edits?: GraphEditsIn;
  rules: number;
  sha256: string;
}

/** 비드 구성 = 세그먼트 앵커 {anchor} 또는 네트워크 묶기 {network: 앵커}(BG-D-17·18) — 정확히 하나. */
export interface GraphSegRef {
  anchor?: number | null;
  network?: number | null;
}

export interface GraphSplitIn {
  anchor: number;
  at: number[];
}

export interface GraphToggleIn {
  anchor: number;
  as: "bead" | "island";
}

export interface HTTPValidationError {
  detail?: ValidationError[];
}

export interface Health {
  status: string;
  version: string;
}

export interface HistoryFileOut {
  downloadable: boolean;
  name: string;
  size: number;
}

export interface HistoryItem {
  analysis_id?: string | null;
  case_folder?: string | null;
  case_id?: string | null;
  case_title?: string | null;
  comparison_id?: string | null;
  created_at: string;
  created_by: string;
  created_by_name: string;
  current_step_no?: number | null;
  duration_s?: number | null;
  failure_code?: string | null;
  failure_message?: string | null;
  finished_at?: string | null;
  id: string;
  job_type: string;
  opt_run_id?: string | null;
  progress_pct?: number | null;
  queued_at?: string | null;
  result_ref?: HistoryRef | null;
  result_state?: "current" | "past" | null;
  retried_by_job_id?: string | null;
  retry_of_job_id?: string | null;
  run_all_id?: string | null;
  stage: number;
  stale?: boolean;
  started_at?: string | null;
  state: string;
  subject_title?: string | null;
  summary?: Record<string, unknown> | null;
  wait_s?: number | null;
}

export interface HistoryPage {
  has_more: boolean;
  items: HistoryItem[];
  next_cursor?: string | null;
}

export interface HistoryRef {
  id: string;
  kind: "extract" | "esl_run" | "validation" | "export" | "report" | "analysis" | "comparison" | "opt_run";
}

export interface InspectReq {
  part_title?: string | null;
  path: string;
  purpose: "RAD" | "RESULTS" | "H3D";
}

export interface JobCreate {
  job_type: "CASE_EXTRACT" | "ESL_SOLVE" | "VALIDATE" | "EXPORT" | "CASE_REPORT";
  params?: Record<string, unknown>;
}

export interface JobOut {
  analysis_id?: string | null;
  cancel_requested: boolean;
  case_id?: string | null;
  comparison_id?: string | null;
  created_at: string;
  created_by: string;
  created_by_name: string;
  current_step_no?: number | null;
  failure_code?: string | null;
  failure_message?: string | null;
  finished_at?: string | null;
  id: string;
  job_type: string;
  /** SLOT | LIGHT | XFER(v0.11.0 — HTTP 전송·원격 대기) */
  lane: string;
  opt_run_id?: string | null;
  params: Record<string, unknown>;
  /** 진행 라벨(예: 'h3d 12.3 / 30.0 GB', '대시보드가 SCX에서 받는 중') */
  progress_label?: string | null;
  progress_pct?: number | null;
  project_id: string;
  queue_position?: number | null;
  queued_at?: string | null;
  result?: Record<string, unknown> | null;
  resume_from_step?: number | null;
  retry_of_job_id?: string | null;
  /** v0.13.0 일괄 실행 체인이 만든 작업(입양 작업은 null) */
  run_all_id?: string | null;
  stage: number;
  started_at?: string | null;
  state: string;
  steps?: StepOut[] | null;
  updated_at: string;
  /** v0.11.0 SCX_FETCH 대상 업로드 세션 */
  upload_id?: string | null;
  /** v0.12.0 VERIFY_DROP·VERIFY_POST 대상 검증 낙하 */
  verify_drop_id?: string | null;
  version: number;
  warnings: unknown[];
}

export interface KeepoutAuto {
  edge?: boolean;
  hole?: boolean;
}

export interface KeepoutIn {
  auto?: KeepoutAuto;
  rects?: RectIn[];
}

export interface KeepoutRectOut {
  corner: "a0b0" | "a1b0" | "a0b1" | "a1b1";
  h_mm: number;
  name: string;
  w_mm: number;
  x_mm: number;
  y_mm: number;
}

export interface KeepoutSetIn {
  auto?: KeepoutAuto;
  rects?: RectIn[];
  template_id?: string | null;
  topo_sha256?: string | null;
  version?: number | null;
}

export interface KeepoutSetOut {
  auto: Record<string, boolean>;
  frame: Record<string, unknown>;
  id: string;
  key: Record<string, string | null>;
  rects: KeepoutRectOut[];
  updated_at: string;
  updated_by_name: string;
  version: number;
  warnings?: string[];
}

export interface LogOut {
  eof: boolean;
  lines: string[];
  next_cursor: number;
  step: number;
}

export interface Me {
  display_name: string;
  is_global_admin: boolean;
  roles: Record<string, string>;
  user_id: string;
  username: string;
}

export interface MeshCheckOut {
  file_name: string;
  format?: "rad" | "fem" | null;
  frame: Record<string, unknown>;
  mesh: Record<string, unknown>;
  ok: boolean;
  part_title?: string | null;
  parts?: Record<string, unknown>[];
  pids?: MeshPid[];
  quality: Record<string, unknown>;
  sha256: string;
  supports_auto?: Record<string, unknown>[];
  upload_id: string;
}

export interface MeshPid {
  E?: number | null;
  n_elems: number;
  nu?: number | null;
  pid: number;
  thickness?: number | null;
  title?: string | null;
}

export interface OptBeadSettings {
  angle: number;
  height: number;
  min_width: number;
}

export interface OptDesignIn {
  bead?: BeadIn | null;
  keepout?: KeepoutIn;
  nondesign_pids?: number[] | null;
}

export interface OptFileOut {
  downloadable: boolean;
  kind: "report" | "result" | "selection" | "deck" | "solve" | "target" | "log" | "other";
  rel: string;
  size: number;
}

export interface OptKeepoutAutoSettings {
  edge_band_mm: number;
  hole_radius_mm: number;
}

export interface OptLoadsSettings {
  default_k: number;
  default_objective_norm: "abs" | "rel";
  default_strategy: "A" | "B" | "C";
  mac_merge: number;
  max_cases: number;
}

export interface OptOptionsIn {
  k?: number | null;
  load_strategy?: "A" | "B" | "C" | null;
  objective_norm?: "abs" | "rel" | null;
  supports?: SupportIn[] | null;
}

export interface OptRunIn {
  analysis_id?: string | null;
  design?: OptDesignIn;
  entry_ids: string[];
  load_source?: string | null;
  load_source_ack?: boolean | null;
  options?: OptOptionsIn;
  project_id: string;
  scenario: "S1" | "S2";
  template_id?: string | null;
  title?: string | null;
}

export interface OptRunOut {
  analysis_id?: string | null;
  base?: Record<string, unknown> | null;
  can_delete: boolean;
  created_at: string;
  created_by: string;
  created_by_name: string;
  delete_blocked?: string | null;
  design: Record<string, unknown>;
  dir_rel: string;
  entry_ids: string[];
  folder_path: string;
  id: string;
  job?: JobOut | null;
  job_id?: string | null;
  k?: number | null;
  load_strategy: "A" | "B" | "C";
  objective_norm: "abs" | "rel";
  options: Record<string, unknown>;
  project_id: string;
  report_ready: boolean;
  result?: Record<string, unknown> | null;
  scenario: "S1" | "S2";
  size?: Record<string, unknown> | null;
  state: string;
  template?: Record<string, unknown> | null;
  template_id?: string | null;
  title?: string | null;
  updated_at: string;
}

export interface OptSettingsOut {
  bead_defaults: OptBeadSettings;
  enabled: boolean;
  keepout_auto: OptKeepoutAutoSettings;
  load_source_default?: string | null;
  loads: OptLoadsSettings;
  max_entries: number;
  max_preview_points: number;
  max_rects: number;
  method_sources: Record<string, unknown>;
  size: OptSizeSettings;
  solver_ready: boolean;
  solver_reason?: string | null;
  template_ext: string[];
  template_max_elems: number;
}

export interface OptSizeSettings {
  plate_tol_rel: number;
  require_inch: boolean;
  tol_rel: number;
}

export interface PlanViewAuto {
  counts?: Record<string, number>;
  edge_band_mm: number;
  hole_radius_mm: number;
  kinds?: ("hole" | "edge")[];
  polygons: number[][][];
}

export interface PlanViewElems {
  decimated: boolean;
  n_total: number;
  points: number[][];
}

export interface PlanViewFrame {
  a_range: number[];
  b_range: number[];
}

export interface PlanViewOut {
  auto_keepout: PlanViewAuto;
  elems: PlanViewElems;
  frame: PlanViewFrame;
  holes: number[][][];
  key: Record<string, string | null>;
  outline: number[][];
  warnings?: string[];
}

export interface Project {
  id: string;
  name: string;
  product_name?: string | null;
}

export interface QueueLane {
  queued: JobOut[];
  running?: JobOut | null;
}

export interface QueueOut {
  light: QueueLane;
  queued: JobOut[];
  running?: JobOut | null;
  running_all?: JobOut[];
  slots?: number;
  xfer?: QueueXfer | null;
}

export interface QueueXfer {
  lanes?: number;
  queued?: JobOut[];
  running_all?: JobOut[];
}

export interface RectIn {
  corner: string;
  h_mm: number;
  name?: string | null;
  w_mm: number;
  x_mm: number;
  y_mm: number;
}

/** v0.22.0 REDROP 엔트리 선택 항목(esl_redrop_bundle.md §1 — 이름 고정). */
export interface RedropEntryOut {
  blocked?: string | null;
  case_id?: string | null;
  case_title?: string | null;
  entry_id: string;
  is_base: boolean;
  label: string;
  ok: boolean;
}

export interface ReviewError {
  failed_step?: ReviewFailedStep | null;
  failure_code?: string | null;
  failure_message?: string | null;
  warnings: unknown[];
}

export interface ReviewFailedStep {
  exit_code?: number | null;
  failure_code?: string | null;
  failure_message?: string | null;
  step_key: string;
  step_no: number;
}

export interface ReviewFingerprint {
  kind: string;
  mtime?: number | null;
  path?: string | null;
  size?: number | null;
}

export interface ReviewInput {
  input_fingerprint?: ReviewFingerprint[] | null;
  params: Record<string, unknown>;
  settings_summary: Record<string, unknown>;
}

export interface ReviewJobOut {
  analysis_id?: string | null;
  cancel_requested: boolean;
  case_id?: string | null;
  comparison_id?: string | null;
  created_at: string;
  created_by: string;
  created_by_name: string;
  current_step_no?: number | null;
  failure_code?: string | null;
  failure_message?: string | null;
  finished_at?: string | null;
  id: string;
  job_type: string;
  /** SLOT | LIGHT | XFER(v0.11.0 — HTTP 전송·원격 대기) */
  lane: string;
  opt_run_id?: string | null;
  params: Record<string, unknown>;
  /** 진행 라벨(예: 'h3d 12.3 / 30.0 GB', '대시보드가 SCX에서 받는 중') */
  progress_label?: string | null;
  progress_pct?: number | null;
  project_id: string;
  queue_position?: number | null;
  queued_at?: string | null;
  result?: Record<string, unknown> | null;
  resume_from_step?: number | null;
  retry_of_job_id?: string | null;
  /** v0.13.0 일괄 실행 체인이 만든 작업(입양 작업은 null) */
  run_all_id?: string | null;
  stage: number;
  started_at?: string | null;
  state: string;
  steps?: ReviewStepOut[] | null;
  updated_at: string;
  /** v0.11.0 SCX_FETCH 대상 업로드 세션 */
  upload_id?: string | null;
  /** v0.12.0 VERIFY_DROP·VERIFY_POST 대상 검증 낙하 */
  verify_drop_id?: string | null;
  version: number;
  warnings: unknown[];
}

export interface ReviewLog {
  has_log: boolean;
  size: number;
  state: string;
  step_key: string;
  step_no: number;
}

export interface ReviewOut {
  error: ReviewError;
  input: ReviewInput;
  job: ReviewJobOut;
  logs: ReviewLog[];
  result: ReviewResult;
  timing: ReviewTiming;
}

export interface ReviewResult {
  availability: "full" | "summary" | "none";
  diff: DiffRow[];
  files_note?: string | null;
  links: Record<string, unknown>;
  past: Record<string, unknown>;
  ref?: HistoryRef | null;
  stale_reasons: string[];
  state?: "current" | "past" | null;
}

export interface ReviewStepOut {
  command?: string[] | null;
  core_stage?: string | null;
  exit_code?: number | null;
  failure_code?: string | null;
  failure_message?: string | null;
  finished_at?: string | null;
  kind: string;
  progress_pct?: number | null;
  started_at?: string | null;
  state: string;
  step_key: string;
  step_no: number;
}

export interface ReviewStepTiming {
  duration_s?: number | null;
  finished_at?: string | null;
  started_at?: string | null;
  step_key: string;
  step_no: number;
}

export interface ReviewTiming {
  duration_s?: number | null;
  finished_at?: string | null;
  queued_at?: string | null;
  started_at?: string | null;
  steps: ReviewStepTiming[];
  wait_s?: number | null;
}

export interface RunAllJobRef {
  adopted?: boolean;
  job_id: string;
  step: "input" | "tstar" | "esl" | "validate";
}

/** v0.13.0 일괄 실행 체인 1행(계약 esl_run_all.md §8). */
export interface RunAllOut {
  can_resume?: boolean;
  canceled_by?: string | null;
  case_id: string;
  created_at: string;
  created_by: string;
  created_by_name: string;
  cur_job_id?: string | null;
  cur_job_state?: string | null;
  cur_step?: "input" | "tstar" | "esl" | "validate" | null;
  finished_at?: string | null;
  from_step: "input" | "tstar" | "esl" | "validate";
  id: string;
  job_ids?: RunAllJobRef[];
  resumed_from_id?: string | null;
  skipped?: RunAllSkip[];
  status: "RUNNING" | "STOPPED" | "DONE" | "CANCELED";
  /** §7 멈춤 코드(STOPPED·CANCELED, DONE 은 null) */
  stop_code?: string | null;
  stop_reason?: RunAllStopReason | null;
  stop_step?: "input" | "tstar" | "esl" | "validate" | null;
  superseded?: boolean;
  verdict?: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | null;
}

export interface RunAllSkip {
  frame_index?: number | null;
  metric?: string | null;
  /** done | auto_confirmed(② 자동 확정 — metric·frame_index·support 포함) */
  state: string;
  step: "input" | "tstar" | "esl" | "validate";
  support?: string | null;
}

/** v0.13.0 POST /cases/{id}/run-all — from 생략 = input(done 단계는 건너뜀). [이어서 실행] = 이전 행 stop_step. */
export interface RunAllStart {
  from?: "input" | "tstar" | "esl" | "validate" | null;
}

export interface RunAllStopReason {
  detail?: Record<string, unknown>;
  message: string;
}

export interface S1Base {
  case_id: string;
  case_title?: string | null;
  entry_id: string;
  n_elems?: number | null;
  n_nodes?: number | null;
  part_title?: string | null;
  pids?: MeshPid[];
  rad_file_name?: string | null;
  supports?: Record<string, unknown>[];
  topo_sha256?: string | null;
}

export interface S1CheckIn {
  entry_ids: string[];
  project_id: string;
}

export interface S1CheckOut {
  base: S1Base;
  entries: S1EntryRow[];
  /** 정보 경고 {code, message} — v0.8.0 S1_BASE_CUMULATIVE */
  warnings?: Record<string, unknown>[];
}

export interface S1EntryRow {
  entry_id: string;
  reason?: string | null;
  same_model: boolean;
}

export interface ScxAdaptersOut {
  commit?: string | null;
  version?: string | null;
}

export interface ScxAvail {
  enabled: boolean;
  reason?: string | null;
  reason_code?: string | null;
}

export interface ScxBrowseOut {
  /** 표시 전용 전체 경로(home_display 기준) */
  display: string;
  entries: ScxEntryOut[];
  /** 루트 기준 상대 경로('' = 루트) */
  path: string;
  root: string;
  total: number;
  truncated: boolean;
}

export interface ScxEntryOut {
  hint?: "rad" | "engine" | "h3d" | "include" | "state" | null;
  kind: "dir" | "file";
  modified_at?: string | null;
  name: string;
  size?: number | null;
}

export interface ScxFetchIn {
  /** 루트 기준 h3d 경로(필수) */
  h3d_rel: string;
  name: string;
  project_id: string;
  /** 루트 기준 rad(starter) 경로 */
  rad_rel: string;
  root: string;
}

export interface ScxFetchOut {
  job_id: string;
  upload_id: string;
}

export interface ScxRelayOut {
  checked_at?: string | null;
  drive_state?: string | null;
  job_api?: boolean;
  max_download_bytes?: number | null;
  queue_paused?: boolean;
  reachable: boolean;
  writes_active?: boolean;
}

export interface ScxRootOut {
  key: string;
  label: string;
}

export interface ScxStatusOut {
  adapters: ScxAdaptersOut;
  fetch: ScxAvail;
  relay: ScxRelayOut;
  roots: ScxRootOut[];
  verify: ScxAvail;
}

/** 지도에 그릴 단면 중심선(PCA 평면 실좌표, 대상 파트 범위 양 끝) + 띠 실좌표 반폭 band_abs. */
export interface SectionLine {
  a0: number;
  a1: number;
  b0: number;
  b1: number;
  band_abs: number;
  eta_range: number[];
  xi_range: number[];
}

export interface SectionOut {
  at: number;
  axis: "xi" | "eta";
  band: number;
  dw?: number[];
  has_val?: boolean;
  line?: SectionLine | null;
  n_elems: number;
  s: number[];
  stats?: SectionStats;
  suggest?: SectionSuggest[];
  units?: string | null;
  validation_id: string;
  w0: number[];
  w_esl: number[];
  w_rad: number[];
}

export interface SectionStats {
  U?: number | null;
  dw_max_abs?: number | null;
  dw_max_rel?: number | null;
  dw_rms?: number | null;
  dw_rms_rel?: number | null;
  s_at_dw_max?: number | null;
  w_max_abs?: number | null;
}

export interface SectionSuggest {
  eta: number;
  id: number;
  key: "max_disp_err" | "hotspot1";
  label: string;
  xi: number;
}

export interface SelectBeadIn {
  blend_mm?: "auto" | number;
  floor_follow?: 0 | 1 | null;
  hold_fixed?: 0 | 1 | null;
  id: string;
  links?: number[][];
  name?: string | null;
  slope?: SelectSlopeIn;
  tiers: SelectTierIn[];
}

export interface SelectElemSet {
  q?: number[][];
  t?: number[][];
}

/** src elems 비드 = schema 1 비드 본문 그대로(BG-D-36 — v0.16.2 derive 경로, 섬 상한만 그래프 값). */
export interface SelectElemsBeadIn {
  blend_mm?: "auto" | number;
  floor_follow?: 0 | 1 | null;
  hold_fixed?: 0 | 1 | null;
  id: string;
  links?: number[][];
  name?: string | null;
  slope?: SelectSlopeIn;
  src: "elems";
  tiers: SelectTierIn[];
}

/** src graph 비드(BG-D-17) = 세그먼트 앵커 묶음 → 변수 D(·W). vars 생략 = 가능한 것 전부, hold_fixed 생략 = 1(BG-D-28). */
export interface SelectGraphBeadIn {
  hold_fixed?: 0 | 1 | null;
  id: string;
  name?: string | null;
  segs: GraphSegRef[];
  src: "graph";
  vars?: ("D" | "W")[] | null;
}

export interface SelectSlopeIn {
  add?: SelectElemSet;
  mode?: "auto" | "edited";
  remove?: SelectElemSet;
}

export interface SelectTierIn {
  floor: SelectElemSet;
  k: number;
}

export interface SelectionDerived {
  algo?: number | null;
  beads: Record<string, unknown>[];
  fixed: Record<string, unknown>;
  graph?: Record<string, unknown> | null;
  graph_algo?: number | null;
  islands_suggested?: Record<string, unknown> | null;
  mesh_sha256?: string | null;
  rev?: number | null;
  sha256: string;
  slope_suggested?: Record<string, unknown> | null;
  vb_frame?: Record<string, unknown> | null;
  virtual_beads?: Record<string, unknown>[] | null;
  warnings?: Record<string, unknown>[];
}

export interface SelectionIn {
  beads: SelectBeadIn[];
  exclude?: SelectElemSet;
  feature_angle_deg?: number | null;
  fixed_user?: SelectElemSet;
  schema_version?: 1;
}

/** v0.17.0 SelectionIn schema 2(BG-D-36). graph 생략 = 분류 결과 없음(GRAPH_FAILED — elems 비드만). */
export interface SelectionInV2 {
  beads: (SelectGraphBeadIn | SelectElemsBeadIn)[];
  exclude?: SelectElemSet;
  feature_angle_deg?: number | null;
  fixed_user?: SelectElemSet;
  graph?: GraphRefIn | null;
  schema_version: 2;
  ties?: string[][];
  virtual_beads?: VirtualBeadIn[];
}

export interface StageState {
  job_id?: string | null;
  reason?: Record<string, unknown> | null;
  state: "none" | "running" | "done" | "stale" | "failed";
}

export interface StatusOut {
  config: ConfigStatus;
  core_version: string;
  tools: ToolsStatus;
  version: string;
  worker: WorkerStatus;
}

export interface StepOut {
  core_stage?: string | null;
  exit_code?: number | null;
  failure_code?: string | null;
  failure_message?: string | null;
  finished_at?: string | null;
  kind: string;
  progress_pct?: number | null;
  started_at?: string | null;
  state: string;
  step_key: string;
  step_no: number;
}

export interface SupportCreate {
  node_ids: number[];
}

export interface SupportIn {
  dof: string;
  node_id: number;
}

export interface SupportSetOut {
  case_id: string;
  created_at: string;
  created_by: string;
  dofs: string[];
  id: string;
  is_current?: boolean;
  node_ids: number[];
  plane?: Record<string, unknown> | null;
  source: string;
}

export interface SupportSuggestOut {
  checks?: Record<string, number> | null;
  coords: number[][];
  corners: number[];
  dofs: string[];
  mode?: string | null;
  node_ids: number[];
  plane?: Record<string, unknown> | null;
  problems?: Record<string, unknown>[];
  rule_version?: number | null;
  status?: "OK" | "BLOCKED";
}

export interface SupportSuggestReq {
}

export interface TemplateCheckIn {
  part_title?: string | null;
  project_id: string;
  upload_id: string;
}

export interface TemplateDeleteOut {
  archived: boolean;
  deleted: boolean;
}

export interface TemplateIn {
  description?: string | null;
  inch?: number | null;
  part_title?: string | null;
  project_id: string;
  sha256: string;
  title: string;
  upload_id: string;
}

export interface TemplateOut {
  L_eta: number;
  L_xi: number;
  archived_at?: string | null;
  can_delete: boolean;
  created_at: string;
  created_by: string;
  created_by_name: string;
  description: string;
  file_name: string;
  format: "rad" | "fem";
  id: string;
  inch?: number | null;
  n_elems: number;
  n_nodes: number;
  n_runs: number;
  part_title?: string | null;
  pids: MeshPid[];
  quality_warnings?: Record<string, unknown>[];
  sha256: string;
  status: "ACTIVE" | "ARCHIVED";
  supports_auto?: Record<string, unknown>[];
  title: string;
  z_range: number[];
}

export interface ToolsStatus {
  solver_backend: string;
  solver_backends_available: string[];
}

export interface TstarPut {
  frame_index: number;
  metric: string;
  version: number;
}

export interface UploadCheckOut {
  h3d_meta?: Record<string, unknown> | null;
  h3d_path?: string | null;
  missing_includes?: string[];
  ok: boolean;
  parts?: Record<string, unknown>[];
  problems?: string[];
  rad_path?: string | null;
  results_dir?: string | null;
  /** v0.11.0 SCX 드라이브에서 받은 세션: {root, rad_rel, h3d_rel, missing_specs[{spec, src, reason}]} (rel 은 루트 기준) */
  scx?: Record<string, unknown> | null;
  /** v0.8.0 누적 씬: rad include 중 이전 런 상태 파일(.sta/.str 또는 #RADIOSS STATE FILE) {rel, spec, kinds[geometry|initial], found} */
  state_includes?: Record<string, unknown>[];
}

export interface UploadChunkOut {
  chunk?: number | null;
  done: boolean;
  duplicate?: boolean;
  index: number;
  received: number;
  received_total?: number | null;
  sha256?: string | null;
}

export interface UploadClient {
  name: string;
  version: string;
}

/** 업로드를 시작한 클라이언트(POST /uploads client) — esl-pc = PC 도구, esl-web = 브라우저. 없으면 null(구 세션·미지정). */
export interface UploadClientOut {
  name: string;
  version: string;
}

export interface UploadCompleteOut {
  h3d_meta?: Record<string, unknown> | null;
  h3d_path?: string | null;
  missing_includes?: string[];
  ok: boolean;
  parts?: Record<string, unknown>[];
  problems?: string[];
  rad_path?: string | null;
  results_dir?: string | null;
  /** v0.11.0 SCX 드라이브에서 받은 세션: {root, rad_rel, h3d_rel, missing_specs[{spec, src, reason}]} (rel 은 루트 기준) */
  scx?: Record<string, unknown> | null;
  state: "OPEN" | "COMPLETED";
  /** v0.8.0 누적 씬: rad include 중 이전 런 상태 파일(.sta/.str 또는 #RADIOSS STATE FILE) {rel, spec, kinds[geometry|initial], found} */
  state_includes?: Record<string, unknown>[];
  upload_id: string;
}

export interface UploadCreate {
  client?: UploadClient | null;
  files: UploadFileIn[];
  name: string;
  project_id: string;
}

export interface UploadFileIn {
  meta?: UploadMeta | null;
  /** rad/… | results/… | h3d/… ('/' 구분 상대경로) */
  rel: string;
  sha256?: string | null;
  size: number;
}

export interface UploadFileOut {
  /** 받은 청크 번호 범위 [[a,b),…] */
  chunks?: number[][];
  done: boolean;
  /** v0.11.0 source scx: SCX 드라이브 경로(루트 기준) */
  drive_rel?: string | null;
  index: number;
  meta?: Record<string, unknown> | null;
  n_chunks?: number;
  /** 앞에서부터 연속으로 받은 바이트(구 클라이언트 이어 올리기 offset) */
  received: number;
  received_total?: number;
  rel: string;
  removed?: boolean;
  sha256?: string | null;
  sha256_expected?: string | null;
  size: number;
  /** v0.11.0 scx = SCX 드라이브에서 워커가 받은 파일(PUT 409) */
  source?: "browser" | "scx";
}

export interface UploadFilesAdd {
  files: UploadFileIn[];
}

/** h3d 업로드 메타(계약 esl_upload_speed.md §4.6) — `.h3d` 파일에만, JSON ≤ 16 KB. 서버는 표시·검사용으로만 신뢰. */
export interface UploadMeta {
  cfg?: string | null;
  cfg_sha256?: string | null;
  frames?: "all" | null;
  hvtrans_sec?: number | null;
  hvtrans_version?: string | null;
  kind: "h3d_slim" | "h3d_original";
  part_id?: number | null;
  part_title?: string | null;
  results?: UploadResultKind[] | null;
  slim_bytes?: number | null;
  source_bytes?: number | null;
  source_mtime?: string | null;
  source_name?: string | null;
  tool_version?: string | null;
  v?: number;
}

export interface UploadOut {
  backup_path?: string | null;
  chunk_size: number;
  client?: UploadClientOut | null;
  completed_at?: string | null;
  created_at: string;
  dir_path: string;
  files: UploadFileOut[];
  max_parallel?: number;
  name: string;
  problems_count?: number;
  project_id: string;
  protocol?: 1 | 2;
  received_bytes: number;
  result?: UploadCheckOut | null;
  state: "OPEN" | "COMPLETED" | "CANCELED" | "STALE";
  total_bytes: number;
  updated_at: string;
  upload_id: string;
}

export interface UploadResultKind {
  layer?: string | null;
  type: string;
}

export interface ValidationError {
  ctx?: Record<string, unknown>;
  input?: unknown;
  loc: (string | number)[];
  msg: string;
  type: string;
}

export interface ValidationOut {
  case_id: string;
  cond_reasons?: string[];
  created_at: string;
  criteria: Record<string, unknown>;
  dir_rel: string;
  disp?: Record<string, unknown> | null;
  disp_max_rel?: number | null;
  disp_noise_rel?: number | null;
  disp_rms_rel?: number | null;
  esl_run_id: string;
  excluded: Record<string, unknown>[];
  fail_reasons: string[];
  field?: Record<string, unknown> | null;
  hotspots: Record<string, unknown>[];
  id: string;
  job_id: string;
  mac?: number | null;
  reaction_rel?: number | null;
  scheme?: string | null;
  stale: boolean;
  status?: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | "LEGACY";
  strain_ref?: Record<string, unknown> | null;
  undetermined_reason?: string | null;
  verdict: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED";
}

/** ④ 검증 출처 1행(계약 esl_validate_sources.md §7.2). */
export interface ValidationSourceRow {
  available: boolean;
  code?: string | null;
  comparable?: boolean | null;
  cond_reasons?: string[];
  cond_text?: string | null;
  fail_reasons: string[];
  key: string;
  limit_text: string[];
  limits: string[];
  note?: string | null;
  reaction_role?: "judge" | "info" | null;
  reaction_tol?: number | null;
  reaction_tol_key?: string | null;
  reaction_warn?: number | null;
  reaction_warned?: boolean | null;
  reason?: string | null;
  scheme?: string | null;
  status?: "PASS" | "CONDITIONAL" | "FAIL" | "UNDETERMINED" | "LEGACY" | null;
  undetermined_reason?: string | null;
}

export interface ValidationSourcesHistItem {
  rows: ValidationSourceRow[];
  validation_id: string;
}

export interface ValidationSourcesHistOut {
  case_id: string;
  items: ValidationSourcesHistItem[];
}

export interface ValidationSourcesOut {
  default: string;
  rows: ValidationSourceRow[];
  validation_id: string;
}

export interface VerifyCompare {
  hot: Record<string, unknown>;
  orig_strain_source?: "max_strain" | "plastic_strain" | "strain_tensor" | "max_stress" | null;
  rows: VerifyCompareRow[];
  /** = vd_strain_source */
  strain_source?: "max_strain" | "plastic_strain" | "strain_tensor" | "max_stress" | null;
  tstar: Record<string, unknown>;
  vd_strain_source?: "max_strain" | "plastic_strain" | "strain_tensor" | "max_stress" | null;
  warnings?: string[];
}

export interface VerifyCompareRow {
  agree?: boolean | null;
  key: string;
  label: string;
  orig?: number | null;
  predicted?: number | null;
  ratio?: number | null;
  verdict: "better" | "worse" | "same";
  verify?: number | null;
}

export interface VerifyDesignOut {
  id: string;
  rank: number;
}

export interface VerifyDropCreateOut {
  batch_id: string;
  drops: VerifyDropOut[];
  excluded: VerifyExcludedOut[];
}

export interface VerifyDropIn {
  bead_doe_id: string;
  design_id: string;
  hpc?: VerifyHpcIn | null;
  /** worst = 가장 나쁜 씬 N개(r 큰 순), all = 스터디에서 고른 ESL 전부 */
  mode: "worst" | "all";
  /** worst 일 때 N(기본 verify_drop.default_worst_n) */
  n?: number | null;
  title?: string | null;
}

export interface VerifyDropOut {
  batch_id: string;
  bead_doe_id: string;
  case_id: string;
  case_title?: string | null;
  created_at: string;
  created_by_name: string;
  design_id: string;
  drive_dir_display?: string | null;
  entry_id: string;
  files_bytes?: number;
  files_n?: number;
  id: string;
  /** 최근 작업(VERIFY_DROP 또는 VERIFY_POST) */
  job?: JobOut | null;
  job_ids: string[];
  /** PREP·STAGING·SUBMITTED·RUNNING·FETCHED·POST·DONE·FAILED·CANCELED */
  phase: string;
  predicted?: Record<string, unknown> | null;
  project_id: string;
  result?: VerifyCompare | null;
  scx_job_id?: string | null;
  scx_status?: string | null;
  submission?: VerifySubmissionOut | null;
  title?: string | null;
  updated_at: string;
  version: number;
}

export interface VerifyExcludedOut {
  case_id?: string | null;
  case_title?: string | null;
  code: string;
  entry_id?: string | null;
  reason: string;
}

export interface VerifyHpcDefaultOut {
  ncpu?: number | null;
  version?: string | null;
}

export interface VerifyHpcIn {
  ncpu?: number | null;
  /** Radioss 버전(비우면 hpc.scx.version) */
  version?: string | null;
}

export interface VerifyPlanOut {
  /** = default_worst_n(설정 verify_drop.default_worst_n) */
  default_n: number;
  default_worst_n: number;
  design_id: string;
  /** 검증 가능한 안(best/ 남은 순위 1~keep_files_top) */
  designs: VerifyDesignOut[];
  /** 씬당 예상 시간(같은 프로젝트 완료 검증 중앙값, 없으면 verify_drop.est_hours_per_scene) */
  est_hours: number;
  excluded: VerifyExcludedOut[];
  /** Radioss 기본값 {version, ncpu}(설정 hpc.scx) */
  hpc: Record<string, unknown>;
  hpc_default: VerifyHpcDefaultOut;
  max_scenes: number;
  mode: "worst" | "all";
  n_submit: number;
  scenes: VerifySceneOut[];
}

export interface VerifyResolveIn {
  /** attach(= link) = SCX 잡 ID 연결, abandon = 포기 */
  action: "attach" | "link" | "abandon";
  scx_job_id?: string | null;
  version: number;
}

export interface VerifySceneOut {
  case_id: string;
  case_title: string;
  entry_id: string;
  label?: string | null;
  r_c?: number | null;
  r_epsmax?: number | null;
  r_umax?: number | null;
}

export interface VerifySubmissionOut {
  attempt: number;
  error_code?: string | null;
  error_message?: string | null;
  request_id: string;
  state: string;
}

export interface VersionOut {
  built_at?: string | null;
  commit?: string | null;
  ui?: Record<string, unknown>;
  version: string;
}

export interface View3dBBox {
  diag: number;
  max: number[];
  min: number[];
}

export interface View3dClusterRow {
  cancel: number;
  center: number[];
  label: string;
  m: number[];
  m_mag: number;
  min_node_id: number;
  n_nodes: number;
  r: number[];
  r_mag: number;
  sum_abs: number;
  u_center: number[];
}

export interface View3dClusterSet {
  k_actual: number;
  rows: View3dClusterRow[];
}

export interface View3dFile {
  bytes: number;
  name: string;
}

export interface View3dLod {
  bytes: number;
  n_vertices: number;
  name: string;
}

/** ④ 3D 하중 보기 manifest(계약 esl_3d_load.md §3.6·§4). 파일 URL 은 API 루트 기준 경로. */
export interface View3dOut {
  bbox: View3dBBox;
  builder_version: number;
  clusters: Record<string, View3dClusterSet>;
  created_at: string;
  esl_run_id: string;
  force_unit: string;
  geometry: View3dFile;
  geometry_url: string;
  key: string;
  lod?: View3dLod | null;
  lod_url?: string | null;
  moment_center: number[];
  n_elems: number;
  n_nodes: number;
  n_tris: number;
  plate_normal: number[];
  pressure_unit: string;
  ranges: View3dRanges;
  schema: string;
  sum_f: number[];
  sum_m: number[];
  supports: View3dSupport[];
  tie_far_mm?: number | null;
  tie_marks?: Record<string, unknown>[] | null;
  top: View3dTopRow[];
  units: string;
  up: string;
  values: View3dValues;
  values_url: string;
}

export interface View3dRange {
  max: number;
  p99?: number | null;
}

export interface View3dRanges {
  fmag_max: number;
  fn_abs: View3dRange;
  pa: View3dRange;
  u_max: number;
}

export interface View3dReconArray {
  comps: number;
  dtype: "int16";
  key: "tgt" | "fit" | "err";
  offset: number;
  scale: number[];
}

/** v0.24.1 재현(목표·응답·오차) — recon.json(스키마 esl/view3d_recon/1) + values_url(recon.bin). 정점 순서 = 하중 보기와 같음. */
export interface View3dReconOut {
  arrays: View3dReconArray[];
  bytes: number;
  esl_run_id: string;
  key: string;
  mac?: number | null;
  n_nodes: number;
  ranges: View3dReconRanges;
  recon_version: number;
  rigid: string;
  schema: string;
  src: string;
  umax_err?: number | null;
  umax_fit: number;
  umax_tgt: number;
  values_url: string;
}

export interface View3dReconRanges {
  err_max: number;
  fit_max: number;
  tgt_max: number;
}

/**
 * v0.25.1 VL(esl_view3d_scene_legend.md §2.3·§6) 씬 manifest = View3dOut + 선택 키 c·dc·pins·ranges.c·ranges.dc.
 * 기존 View3dOut(`/view3d/{did}/manifest.json`) 응답은 바이트 불변(새 키는 이 서브클래스에만).
 */
export interface View3dSceneOut {
  bbox: View3dBBox;
  builder_version: number;
  c?: Record<string, unknown> | null;
  clusters: Record<string, View3dClusterSet>;
  created_at: string;
  dc?: Record<string, unknown> | null;
  esl_run_id: string;
  force_unit: string;
  geometry: View3dFile;
  geometry_key?: string | null;
  geometry_url: string;
  key: string;
  lod?: View3dLod | null;
  lod_url?: string | null;
  moment_center: number[];
  n_elems: number;
  n_nodes: number;
  n_tris: number;
  pins?: Record<string, unknown> | null;
  plate_normal: number[];
  pressure_unit: string;
  ranges: View3dSceneRanges;
  schema: string;
  sum_f: number[];
  sum_m: number[];
  supports: View3dSupport[];
  tie_far_mm?: number | null;
  tie_marks?: Record<string, unknown>[] | null;
  top: View3dTopRow[];
  units: string;
  up: string;
  values: View3dValues;
  values_url: string;
}

/** v0.25.1 VL 씬 manifest ranges — 기존 키 + 선택 키 c·dc(옛 자료 = 키 없음 → null). */
export interface View3dSceneRanges {
  c?: Record<string, unknown> | null;
  dc?: Record<string, unknown> | null;
  fmag_max: number;
  fn_abs: View3dRange;
  pa: View3dRange;
  u_max: number;
}

/**
 * v0.24.1 Case 3D 하중 출처 행(esl_view3d_sources.md §5.3). code·reason = 출처 불가 사유(코드·문구 — 사유 부분만),
 * resp_* = 응답 변위(재현) 불가 사유, rigid = 재현 쌍 강체 제거 규칙.
 */
export interface View3dSourceRow {
  available: boolean;
  code?: string | null;
  key: string;
  reason?: string | null;
  resp: boolean;
  resp_code?: string | null;
  resp_reason?: string | null;
  rigid?: "kabsch" | "linear" | null;
}

/**
 * v0.24.1 `GET /esl-runs/{id}/view3d/sources` — 행 순서 = 출처 표 KEYS(jig·jig_disp·jig_spring·full·bforce·fint — v0.24.4 지그 3방식), default = 기본 탭(설정
 * view3d.case_src_default).
 */
export interface View3dSourcesOut {
  default: string;
  esl_run_id: string;
  rows: View3dSourceRow[];
}

export interface View3dSupport {
  dirs?: number[][] | null;
  dof: string;
  kind?: string | null;
  node_id: number;
  val?: unknown;
  vertex: number;
  via?: string | null;
  x0: number[];
}

export interface View3dTopRow {
  fn: number;
  fx: number;
  fy: number;
  fz: number;
  is_support: boolean;
  mag: number;
  node_id: number;
  pa: number;
  rank: number;
  vertex: number;
  x: number;
  y: number;
  z: number;
}

export interface View3dValues {
  arrays: View3dValuesArray[];
  bytes: number;
  name: string;
}

export interface View3dValuesArray {
  comps: number;
  dtype: "int16" | "uint16";
  key: "pa" | "fn" | "fmag" | "u" | "c" | "dc";
  offset: number;
  scale: number | number[];
}

/**
 * v0.25.0 VB(esl_virtual_bead.md §2.1·§19.9) 추가 비드 1개 — 평판 위 선분 + 단면. 형식은 (a) p0·p1 | (b) p0·length·angle_deg 중 하나(둘 다·
 * 섞임 = 코어 422 VB_INPUT_INVALID), 범위·기본값·정규화·r_cap 은 코어 ``normalize_v2``(여기는 모양만). **side 키 없음**(개정 3 — 주면 422,
 * 방향은 자동 + ``flip``). flip false·None, 생략 = 코어에 넘기지 않음(자동 방향). r 생략 = 요소 크기 기본(``r_default_h_mult``), 준 값은
 * 0 도 그대로(각진 모서리).
 */
export interface VirtualBeadIn {
  angle_deg?: number | null;
  d_max: number;
  end?: "round" | "square" | null;
  flip?: boolean | null;
  id: string;
  length?: number | null;
  name?: string | null;
  p0: number[];
  p1?: number[] | null;
  r?: number | null;
  theta_deg?: number | null;
  w_top: number;
}

export interface WorkerStatus {
  last_seen_at?: string | null;
  limiter?: string | null;
  online: boolean;
}

export interface XcompareFieldCell {
  F_eta: number[][];
  F_n: number[][];
  F_xi: number[][];
  design: string;
  load: string;
  outline?: unknown[];
  pin?: XcompareFieldPin | null;
  u: number[][];
}

export interface XcompareFieldPin {
  eta?: number | null;
  xi?: number | null;
}

export interface XcompareFieldsOut {
  cells: XcompareFieldCell[];
  grid: XcompareGrid;
  range: XcompareRange;
}

export interface XcompareGrid {
  nx: number;
  ny: number;
}

export interface XcompareOut {
  base_design?: string | null;
  cells?: Record<string, unknown>[];
  cols?: Record<string, unknown>[];
  created_at?: string | null;
  cut?: Record<string, unknown>;
  designs?: Record<string, unknown>[];
  inputs?: Record<string, unknown>;
  loads?: Record<string, unknown>[];
  own?: Record<string, unknown>[];
  pairs_design?: Record<string, unknown>[];
  pairs_load?: Record<string, unknown>[];
  reason?: XcompareReason | null;
  rows?: Record<string, unknown>[];
  schema: string;
  source?: string | null;
  source_compare?: Record<string, unknown> | null;
  stats?: Record<string, unknown>;
  status: "ok" | "skipped" | "failed";
  summary?: XcompareSummary;
  thresholds?: Record<string, unknown>;
  warnings?: unknown[];
  [key: string]: unknown;
}

export interface XcompareRange {
  F: number;
  u: number;
}

export interface XcompareReason {
  code: string;
  text: string;
  [key: string]: unknown;
}

export interface XcompareSentence {
  code: string;
  id: string;
  level: string;
  refs?: Record<string, unknown>;
  text: string;
  [key: string]: unknown;
}

/** 색인 items[] — 코어 ``xcompare.finish_sources`` 가 늘 채운다(npz 만 status ≠ ok 일 때 null — 배열 없음). */
export interface XcompareSourceItem {
  file: string;
  key: string;
  label: string;
  n_cells_ok: number;
  n_cells_ref: number;
  n_loads: number;
  n_loads_ok: number;
  npz?: string | null;
  reason?: XcompareReason | null;
  short: string;
  status: "ok" | "skipped" | "failed";
  [key: string]: unknown;
}

/** GET …/xcompare/sources = xcompare_sources.json 그대로(esl/xcompare_sources/1, 계약 §6.1). */
export interface XcompareSourcesOut {
  agree?: Record<string, unknown>[];
  created_at?: string | null;
  default: string;
  effective: string;
  items?: XcompareSourceItem[];
  order?: string[];
  schema: string;
  sentence?: XcompareSentence | null;
  stats?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface XcompareSummary {
  limit?: XcompareSentence | null;
  sentences?: XcompareSentence[];
  [key: string]: unknown;
}
