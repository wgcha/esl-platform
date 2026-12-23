// 목 서버: fetch 래퍼 수준. 백엔드 실제 응답 모양(openapi_p1b.json + 자유 형식 응답은 서비스 코드)을 흉내 낸다.
// tick()마다 작업이 한 걸음 진행된다.
import { mockView3d } from "./view3dmock";
import { sceneBin } from "./scenemock";
import type {
  AnalysisCreate, AnalysisFilters, AnalysisOut, ComparisonCreate, ComparisonOut, DispLayer, EntryOut, FieldLayer, SectionAxis,
  ArtifactOut, CaseLibraryOut, CaseOut, ConfigIssue, EslRunOut, ExportTarget, JobOut, JobState, JobType, Me, Metric, RunAllOut, StageState, StepKey, StepStatus, SupportAuto, SupportProblem,
  SupportSetOut, ValidationOut, View3dSourceRow, View3dSourcesOut, EntrySourceRow, LoadGrade, XcompareOut, XcompareSourcesOut,
} from "../api/types";
import type { ExportBatchItem, ExportBatchOut, ExportBatchState, ExportBatchSummary, ExportOptions } from "../api/library";
import {
  CANDIDATE_FRAMES, CORNER_IDS, ESL_ROOT, EXTRACT_SUMMARY, FRAMES_D, MAX_ARTIFACT_BYTES, N_NODES, PLANE, PROJECTS, USERS, baseCase,
  makeArtifact, makeEslRun, makeForces, makePreview, makeSupportSet, makeTstarMetrics, makeValidation, toXYZ, variantValidation,
  type MockUserKey,
} from "./data";
import { makeStrainRef, enrichValidation, envelopeCsv, makeAnalysisFiles, makeAnalysisResult, makeComparisonResult, makeEntries, makeField, makeFieldSummary, makeSection, reportHtml } from "./p2data";
import { makeDispField } from "./dispdata";
import { makeXcBrief, makeXcBriefSources, makeXcFields, makeXcSourceDoc, makeXcSources, makeXcompare } from "./xcmock";
import { entryStatus, isPassing, statusOf } from "../components/VerdictStatus";
import { modelVersions, pairEntries, prevVersion } from "../pages/library/common";
import { MOCK_VERSION, P3Mock } from "./p3mock";
import { HistoryMock } from "./historymock";
import { OptMock, enrichEntries } from "./optdata";
import { DoeMock } from "./doedata";
import { ScxMock } from "./scxmock";
import { VerifyMock } from "./verifymock";
import { ItemDeleteMock } from "./deletemock";
import { stopCodeText } from "../api/client";
import { valSourceOut, valSourceRows, type ValSourcesMode } from "./valsrcmock";

interface MockResponse {
  status: number;
  body?: unknown;
}

const STEPS: Record<JobType, string[]> = {
  CASE_EXTRACT: ["EXTRACT", "TSTAR_SCAN", "EXTRACT_REGISTER"],
  ESL_SOLVE: ["ESL", "ESL_REGISTER"],
  VALIDATE: ["VALIDATE", "VALIDATE_REGISTER"],
  EXPORT: ["EXPORT", "EXPORT_REGISTER"],
  CASE_REPORT: ["REPORT", "REPORT_REGISTER"],
  LIB_ANALYZE: ["LIB_ANALYZE", "OPTDECK", "REPORT", "LIB_REGISTER"],
  LIB_COMPARE: ["COMPARE", "COMPARE_REGISTER"],
  OPT_RUN: ["OPT_PREP", "OPT_LOAD", "OPT_DECK", "OS_SOLVE", "OPT_POST", "OPT_REGISTER"],
  DOE_PREP: ["BD_INPUT", "BD_MESH0", "BD_GEOM", "BD_LOADS", "BD_PREP_REGISTER"],
  DOE_PREVIEW: ["BD_MATRIX", "BD_GRID", "BD_PREVIEW_REGISTER"],
  DOE_RUN: ["BD_BASELINE", "BD_DESIGNS", "BD_POST", "BD_REGISTER"],
  SCX_FETCH: ["SF_RAD", "SF_H3D", "SF_REGISTER"],
  VERIFY_DROP: ["VD_PREP", "VD_STAGE", "VD_SUBMIT", "VD_WAIT", "VD_FETCH"],
  VERIFY_POST: ["H3D_EXTRACT", "VD_EXTRACT", "VD_COMPARE", "VD_REGISTER"],
};
/** 라이브러리 작업(LIB_ANALYZE·LIB_COMPARE)·보고서는 Case 단계가 아님(0) */
const STAGE_OF: Record<JobType, number> = { CASE_EXTRACT: 1, ESL_SOLVE: 4, VALIDATE: 5, EXPORT: 6, CASE_REPORT: 0, LIB_ANALYZE: 0, LIB_COMPARE: 0, OPT_RUN: 10, DOE_PREP: 11, DOE_PREVIEW: 11, DOE_RUN: 11, SCX_FETCH: 12, VERIFY_DROP: 13, VERIFY_POST: 13 };
const LIGHT: JobType[] = ["EXPORT", "CASE_REPORT", "LIB_COMPARE"];
/** v0.11.0 XFER 레인(HTTP 전송·원격 대기) — 루프 수 worker.xfer_lanes(기본 2) */
const XFER: JobType[] = ["SCX_FETCH", "VERIFY_DROP"];
const XFER_LANES = 2;
const ACTIVE: JobState[] = ["QUEUED", "RUNNING"];
/** v0.13.0 일괄 실행 단계 순서 */
const RA_STEPS: StepKey[] = ["input", "tstar", "esl", "validate"];
const runAllStepTitle = (k: StepKey) => ({ input: "① 입력", tstar: "② t*·지지점", esl: "③ ESL", validate: "④ 검증" })[k];
const TERMINAL: JobState[] = ["SUCCEEDED", "FAILED", "CANCELED", "INTERRUPTED"];

/** §5.2 자동 3-2-1 품질 지표(목) */
const AUTO_CHECKS = { area_ratio: 0.82, min_dist_rel: 0.61, cond_ratio: 0.12 };
const BLOCKED_PROBLEMS: SupportProblem[] = [
  { code: "SUPPORT_COLLINEAR", message: "지지 3점이 거의 한 줄입니다(면적비 0.04 < 0.10)", value: 0.04, limit: 0.1 },
  { code: "SUPPORT_ILL_CONDITIONED", message: "지지 구속이 약합니다(조건비 4e-4 < 1e-3)", value: 4e-4, limit: 1e-3 },
  { code: "SUPPORT_NO_VALID_CANDIDATE", message: "후보 8개 조합 중 통과 없음" },
];
/** 목 수동 지정 검사: 노드 ID 범위가 이보다 좁으면 SUPPORT_TOO_CLOSE */
const MANUAL_MIN_SPREAD = 100;

const err = (status: number, code: string, message: string, extra: Record<string, unknown> = {}): MockResponse => ({
  status,
  body: { detail: { code, message, ...extra } },
});

type Run = EslRunOut & { inputs: string };

/** 시드 라이브러리 항목은 검증 레코드가 없어 묶음 출처 판정 목이 쓰는 PASS 뼈대(목 전용) */
const STUB_VALIDATION = { verdict: "PASS", status: "PASS", fail_reasons: [], undetermined_reason: null, disp_rms_rel: 1e-6, disp_max_rel: 1e-5, reaction_rel: 1e-8, criteria: {} };

export class MockServer {
  user: MockUserKey;
  /** v0.5.8 3D 하중 보기: 오류 시연(413/503/404) */
  view3dMode: "ok" | "too_large" | "busy" | "disabled" = "ok";
  /** v0.24.1 /view3d/sources: ok = 출처 4행(아래 v3dSources) · old = 404(옛 서버 — 출처 탭 없이 legacy 화면) */
  view3dSourcesMode: "ok" | "old" = "ok";
  v3dSources: View3dSourcesOut = {
    esl_run_id: "",
    default: "full",
    rows: [
      { key: "jig", available: false, code: "V3D_STUDY_ONLY", reason: "강성 평가 스터디에서만 계산됩니다(Case 산출물 없음)", resp: false, resp_code: "V3D_STUDY_ONLY", resp_reason: "강성 평가 스터디에서만 계산됩니다(Case 산출물 없음)", rigid: null },
      { key: "full", available: true, code: null, reason: null, resp: true, resp_code: null, resp_reason: null, rigid: "linear" },
      { key: "bforce", available: true, code: null, reason: null, resp: true, resp_code: null, resp_reason: null, rigid: "kabsch" },
      { key: "fint", available: false, code: "V3D_SRC_NOT_RUN", reason: "이 ESL 결과에는 없습니다(v0.24.0 이전 계산) — ESL 을 다시 계산하면 생깁니다", resp: false, resp_code: "V3D_SRC_NOT_RUN", resp_reason: "이 ESL 결과에는 없습니다(v0.24.0 이전 계산) — ESL 을 다시 계산하면 생깁니다", rigid: null },
    ],
  };
  /** v0.24.3 ④ 검증 출처별: ok = 출처 행·?src= 응답 · notrun = 이 검증에 출처 결과 없음 · old = 404(옛 서버 — 출처 탭 없이 v0.24.2 화면). 기본 old(기존 시험 DOM 불변) */
  valSourcesMode: ValSourcesMode = "old";
  /** v0.24.4 지그 3행(jig·jig_disp·jig_spring — esl_jig_case.md §5.4·5.5): false = 옛 서버·옛 Case(새 행 없음, 4행 그대로 — 기존 시험 DOM 불변) */
  jigRows = false;
  /** v0.24.9 시연: 지그 스프링 행도 가능(Case ③ 3방식 표식) — ?demoJigRows=2 */
  jigSpringOk = false;
  /** v0.24.1 재현 오류 시연: 응답 없음(409 V3D_RECON_UNAVAILABLE) */
  v3dReconFail = false;
  cases: CaseOut[] = [];
  jobs: JobOut[] = [];
  logs: Record<string, string[]> = {};
  supportSets: SupportSetOut[] = [];
  runs: Run[] = [];
  validations: ValidationOut[] = [];
  artifacts: Record<string, ArtifactOut[]> = {};
  tstarMetrics = makeTstarMetrics();
  seq = 10;
  workerOnline = true;
  /** GET /status config.errors (백엔드 형식 {key, message}[]) */
  configErrors: ConfigIssue[] = [];
  entries: EntryOut[] = [];
  analyses: AnalysisOut[] = [];
  comparisons: ComparisonOut[] = [];
  /** §6: worker.slots — SLOT 레인 동시 실행 수 */
  slots = 2;
  /** v0.10.0(esl_menu_restructure.md §5): 자동 3-2-1 이 품질 검사에 걸리는 Case(시연·시험용) */
  supportBlocked = new Set<string>();
  /** v0.13.0 일괄 실행(esl_run_all.md): 체인 행(시도 1회 = 1행) */
  runAlls: RunAllOut[] = [];
  /** 시연·시험용: ② 가드 실패(1순위 D 밖 → TSTAR_ADJUSTED)로 볼 Case */
  tstarAdjusted = new Set<string>();
  /** 시연·시험용: 이 Case 의 다음 검증 판정을 바꾼다 */
  validationVariant = new Map<string, Parameters<typeof variantValidation>[1]>();
  /** 시연·시험용: 이 작업 종류는 첫 step 에서 FAILED */
  failJobTypes = new Set<JobType>();
  /** v0.10.0 §6: 라이브러리 다중 내보내기 묶음 */
  exportBatches: { batch: ExportBatchOut; jobIds: string[] }[] = [];
  /** 한 번에 내보낼 수 있는 ESL 수(서버 library_export.max_entries) */
  exportMax = 50;
  /** P3-UX: 업로드·서버 폴더·결과 zip·버전·PC 연결 */
  p3 = new P3Mock({
    canRun: (pid) => this.canRun(pid),
    username: () => this.me.username,
    userId: () => this.me.user_id,
    projectName: (pid) => PROJECTS.find((p) => p.id === pid)?.name ?? null,
    casePath: (id) => this.findCase(id)?.folder_path ?? null,
  });

  /** P3-이력: 실행 이력 목록·작업 상세·과거 run/검증(읽기 전용 열람용, 현재 Case 목록에는 섞이지 않음) */
  history = new HistoryMock({ userId: () => this.me.user_id, isAdmin: () => this.me.is_global_admin, canRun: (pid) => this.canRun(pid) });

  /** v0.19.0 목록 항목 삭제(esl_item_delete.md §1) — delete-check·DELETE 4종, 행의 can_delete·delete_blocked */
  del = new ItemDeleteMock(this);

  /** v0.7.0 비드 최적화(esl_opt_run.md §5) */
  opt = new OptMock({
    deleteFlags: (kind, id) => this.del.flags(kind, id),
    entries: () => this.entries,
    me: () => this.me,
    canRun: (pid) => this.canRun(pid),
    newJob: (pid, params) => this.newJob({ id: null, project_id: pid }, "OPT_RUN", params),
    jobs: () => this.jobs,
    now: () => this.now(),
    upload: (id) => {
      const u = this.p3.uploads.get(id);
      if (!u) return null;
      const live = u.files.filter((f) => !f.removed);
      return { project_id: u.project_id, state: u.state, files: live.map((f) => f.rel), ready: u.state === "COMPLETED" || live.every((f) => f.done) };
    },
    markUploadCompleted: (id) => {
      const u = this.p3.uploads.get(id);
      if (u) u.state = "COMPLETED";
    },
  });

  /** v0.11.0 SCX 드라이브에서 고르기(esl_scx_relay.md §7 — 기능 A) */
  scx = new ScxMock({
    p3: this.p3,
    canRun: (pid) => this.canRun(pid),
    newJob: (pid, params) => this.newJob({ id: null, project_id: pid }, "SCX_FETCH", params),
    log: (id, line) => (this.logs[id] ??= []).push(line),
    now: () => this.now(),
  });

  /** v0.12.0 Radioss 검증 낙하(esl_scx_relay.md §7 — 기능 B) */
  verify = new VerifyMock({
    study: (id) => {
      const r = this.doe.recs.find((x) => x.out.id === id);
      if (!r) return null;
      const s = this.doe.handle("GET", `/doe/studies/${id}`, new URLSearchParams(), {})?.body as { phase?: string } | undefined;
      return { project_id: r.out.project_id, scenario: r.out.scenario, phase: s?.phase ?? r.out.phase, entry_ids: r.out.entry_ids, result: r.result };
    },
    entries: () => this.entries,
    canRun: (pid) => this.canRun(pid),
    avail: (pid) => this.scx.verifyAvail(pid),
    newJob: (pid, jt, params) => this.newJob({ id: null, project_id: pid }, jt, params),
    jobs: () => this.jobs,
    log: (id, line) => (this.logs[id] ??= []).push(line),
    now: () => this.now(),
    userName: () => this.me.display_name,
  });

  /** v0.9.0 비드 형상 DOE(esl_bead_doe.md §10) */
  doe = new DoeMock({
    deleteFlags: (kind, id) => this.del.flags(kind, id),
    entries: () => this.entries,
    me: () => this.me,
    canRun: (pid) => this.canRun(pid),
    newJob: (pid, jt, params) => this.newJob({ id: null, project_id: pid }, jt, params),
    jobs: () => this.jobs,
    now: () => this.now(),
    upload: (id) => {
      const u = this.p3.uploads.get(id);
      if (!u) return null;
      const live = u.files.filter((f) => !f.removed);
      return { project_id: u.project_id, state: u.state, files: live.map((f) => f.rel), ready: u.state === "COMPLETED" || live.every((f) => f.done) };
    },
    markUploadCompleted: (id) => {
      const u = this.p3.uploads.get(id);
      if (u) u.state = "COMPLETED";
    },
  });

  /** v0.25.3 시연: 새·기존 분석에 하중 × 설계안 비교(result.xcompare)를 붙인다 — 끄면 이전 분석 꼴(기존 시험 불변) */
  xcompareOn = false;
  /** 시험용: 비교 문서를 바꿔 끼움(없으면 코어 fixture 그대로) */
  xcDoc: XcompareOut | null = null;
  /** v0.25.4 시연: 출처 색인(xcompare_sources.json) + 출처별 문서 — 시험이 색인·문서를 고쳐 끼울 수 있다. null = 색인 없음(v0.25.3 꼴) */
  xcSources: XcompareSourcesOut | null = null;
  xcSourceDocs: Record<string, XcompareOut> = {};
  demoXcompare(doc?: XcompareOut) {
    this.xcompareOn = true;
    if (doc) this.xcDoc = doc;
    for (const a of this.analyses) if (a.result) a.result.xcompare = this.xcBrief();
  }
  demoXcompareSources(idx?: XcompareSourcesOut, docs?: Record<string, XcompareOut>) {
    this.xcSources = idx ?? makeXcSources();
    this.xcSourceDocs = docs ?? {};
    this.demoXcompare();
  }
  private xcBrief() {
    return this.xcSources ? makeXcBriefSources(this.xcSources) : makeXcBrief(this.xcDoc ?? undefined);
  }
  private xcDocOf(source: string | null): XcompareOut | null {
    if (!source) return this.xcDoc ?? makeXcompare();
    if (!this.xcSources || !this.xcSources.items.some((i) => i.key === source && i.status === "ok")) return null;
    return this.xcSourceDocs[source] ?? makeXcSourceDoc(source);
  }

  constructor(opts: { user?: MockUserKey } = {}) {
    this.user = opts.user ?? "power";
    this.seed();
  }

  get me(): Me {
    return USERS[this.user];
  }

  private id(prefix: string) {
    this.seq += 1;
    return `${prefix}-${this.seq}`;
  }

  private now() {
    return new Date(Date.UTC(2026, 9, 19, 1, 0, this.seq)).toISOString();
  }

  private seed() {
    // 완료 Case
    const a = baseCase("c-demo", "p-body", "후방 충돌 40kph", "rear40");
    this.cases.push(a);
    this.finishExtract(a);
    const ss = makeSupportSet("ss-1", a.id);
    this.supportSets.push(ss);
    a.current_support_set_id = ss.id;
    a.tstar = { ...a.tstar!, support_auto: { status: "OK", mode: "pca4", checks: AUTO_CHECKS, rule_version: 1 } };
    const run: Run = { ...makeEslRun("run-1", a.id, ss.id, a.tstar!.frame_index, a.tstar!.time), inputs: this.inputsKey(a) };
    this.runs.push(run);
    a.current_esl_run_id = run.id;
    const v = makeValidation("val-1", run.id, a.id);
    this.validations.push(v);
    run.latest_validation_id = v.id;
    this.artifacts[a.id] = this.makeArtifacts(a, "j-exp-1", ["radioss_inc", "fem", "csv"]);

    // stale Case: t*를 바꾼 뒤 ESL 결과가 남아 있음
    const b = baseCase("c-stale", "p-body", "후방 충돌 56kph", "rear56");
    this.cases.push(b);
    this.finishExtract(b);
    const ss2 = makeSupportSet("ss-2", b.id);
    this.supportSets.push(ss2);
    b.current_support_set_id = ss2.id;
    const t0 = this.tstarMetrics.max_strain.candidates[0];
    const run2: Run = { ...makeEslRun("run-2", b.id, ss2.id, t0.frame_index, t0.time), inputs: this.inputsKey(b) };
    this.runs.push(run2);
    b.current_esl_run_id = run2.id;
    const c1 = this.tstarMetrics.max_strain.candidates[1];
    b.tstar = { metric: "max_strain", frame_index: c1.frame_index, time: c1.time, elem_id: c1.elem_id, value: c1.value, source: "user" };

    // 새 Case
    this.cases.push(baseCase("c-new", "p-body", "후방 오프셋 충돌", "rear_offset"));

    // 라이브러리: 항목 8개(1개 폐기) + 완료된 종합분석 1개
    this.entries = makeEntries("p-body");
    enrichEntries(this.entries);
    // v0.10.0 §7: 이전 판정 체계(scheme 없음)로 등록된 LEGACY 항목 1개(le-7) — 재검증 시연(PASS 로 전환)
    const legacy = this.entries.find((e) => e.id === "le-7");
    if (legacy) legacy.quality = { ...legacy.quality, scheme: null, status: null };
    const pass = this.entries.filter((e) => e.status === "ACTIVE" && e.quality.verdict === "PASS");
    const an = this.makeAnalysis("an-1", { project_id: "p-body", title: "QN80H 꼭지점·모서리 강건 비드", target_entry_id: "le-1", filters: { verdict: ["PASS"] }, options: { normalization: "inch2", n_representative: 4, objective: "minmax" } }, pass);
    an.created_at = an.updated_at = "2026-10-18T05:00:00Z";
    this.finishAnalysis(an);
    this.analyses.push(an);
    // 설계 버전 비교 1개(완료): 75QN80H v072 → v073
    const cmp = this.makeComparison("cmp-1", { project_id: "p-body", model: "75QN80H", base_version: "v072", new_version: "v073", title: "비드 1차 반영 검증" });
    cmp.created_at = cmp.updated_at = "2026-10-19T05:00:00Z";
    this.finishComparison(cmp);
    this.comparisons.push(cmp);
    this.opt.seed();
    this.doe.seed();
  }

  private makeComparison(id: string, body: ComparisonCreate & { base_version: string }): ComparisonOut {
    const { pairs } = pairEntries(this.entries, body.model, body.base_version, body.new_version);
    return {
      id,
      project_id: body.project_id,
      title: body.title ?? null,
      model: body.model,
      base_version: body.base_version,
      new_version: body.new_version,
      filters: body.filters ?? {},
      options: body.options ?? {},
      base_entry_ids: pairs.map((p) => p.base.id),
      new_entry_ids: pairs.map((p) => p.next.id),
      n_paired: pairs.length,
      status: "QUEUED",
      verdict: null,
      job_id: null,
      job: null,
      result: null,
      result_rel: null,
      report_rel: null,
      dir_rel: `_compare/${id}`,
      folder_path: `E:\\ESL_ROOT\\_compare\\${id}`,
      created_by: this.me.user_id,
      created_by_name: this.me.display_name,
      created_at: this.now(),
      updated_at: this.now(),
      can_delete: true,
      delete_blocked: null,
    };
  }

  private finishComparison(c: ComparisonOut) {
    const { pairs } = pairEntries(this.entries, c.model, c.base_version, c.new_version);
    c.status = "SUCCEEDED";
    c.result = makeComparisonResult(pairs, c.options.cos_min ?? 0.95);
    c.verdict = c.result.convergence.verdict;
    c.result_rel = `${c.dir_rel}/compare.json`;
    c.report_rel = `${c.dir_rel}/report.html`;
  }

  private comparisonOut(c: ComparisonOut): ComparisonOut {
    const j = c.job_id ? this.jobs.find((x) => x.id === c.job_id) : undefined;
    return { ...c, ...this.del.flags("COMPARE", c.id), status: j ? j.state : c.status, job: j ?? null };
  }

  private makeAnalysis(id: string, body: AnalysisCreate, hit: EntryOut[]): AnalysisOut {
    const dir = `_analysis/${id}`;
    return {
      id,
      project_id: body.project_id,
      title: body.title ?? null,
      target_entry_id: body.target_entry_id ?? null,
      filters: body.filters ?? {},
      options: body.options ?? {},
      entry_ids: hit.map((e) => e.id),
      n_entries: hit.length,
      status: "QUEUED",
      job_id: null,
      job: null,
      result: null,
      dir_rel: dir,
      folder_path: `E:\\ESL_ROOT\\_analysis\\${id}`,
      result_rel: null,
      report_rel: null,
      optdeck_rel: null,
      created_by: this.me.user_id,
      created_by_name: this.me.display_name,
      created_at: this.now(),
      updated_at: this.now(),
      can_delete: true,
      delete_blocked: null,
    };
  }

  private finishAnalysis(a: AnalysisOut) {
    const hit = this.entries.filter((e) => a.entry_ids.includes(e.id));
    const target = this.entries.find((e) => e.id === a.target_entry_id) ?? null;
    a.status = "SUCCEEDED";
    a.result = makeAnalysisResult(hit, target, a.options.n_representative ?? 5, !!a.options.worst_case, a.options.objective ?? "minmax", a.options.optdeck_cases ?? "all");
    // v0.25.3: 새 분석은 비교 단계 요약을 가진다(options.xcompare === false = 건너뜀 → 키 없음 = 옛 분석 꼴)
    if (this.xcompareOn && a.options.xcompare !== false) a.result.xcompare = this.xcBrief();
    a.result_rel = `${a.dir_rel}/analysis.json`;
    a.report_rel = `${a.dir_rel}/report.html`;
    a.optdeck_rel = target ? `${a.dir_rel}/opt` : null;
  }

  private inputsKey(c: CaseOut) {
    return `${c.tstar?.metric}:${c.tstar?.frame_index}:${c.current_support_set_id}:${c.part_title}`;
  }

  private finishExtract(c: CaseOut) {
    // v0.12.1 esl_strain_fallback.md §8 T3: h3d 입력 Case = 실서버 목록(Max_Strain·Plastic Strain 없음) → Strain 텐서 대체
    c.extract_summary =
      c.input_kind === "H3D"
        ? { ...EXTRACT_SUMMARY, strain_source: "strain_tensor", warnings: [...EXTRACT_SUMMARY.warnings, "H3D_NO_EPSP: no plastic strain result in subcase 1; epsp = 0", "STRAIN_TMAX_SAMPLED: Strain 텐서(순간값)를 h3d 출력 프레임에서만 표본해 시간 누적 최대(TMAX)를 재현함 — ε 과소평가 가능, t* 는 출력 프레임으로 양자화(프레임 간격 중앙값 0.0001). 덱에 /H3D/SHELL/TENS/STRAIN/TMAX 출력을 권장"] }
        : EXTRACT_SUMMARY;
    c.part_id = 10;
    c.h3d_path = c.results_dir.replace(/h3d_csv$/, "chassis_rear.h3d");
    const t = this.tstarMetrics.max_strain.tstar!;
    c.tstar = { metric: "max_strain", ...t, source: "auto" };
  }

  private makeArtifacts(c: CaseOut, jobId: string, targets: ExportTarget[]): ArtifactOut[] {
    const files: [ExportTarget, string, string, number][] = [
      ["radioss_inc", "radioss_inc", "esl_cload.inc", 1_482_331],
      ["radioss_inc", "radioss_inc", "esl_bcs.inc", 2_118],
      ["fem", "fem", "esl_force.fem", 31_904_772],
      ["csv", "csv", "f_eq.csv", 402_118],
      ["csv", "csv", "u_rel.csv", 398_511],
      ["csv", "csv", "reactions_321.csv", 311],
      ["csv", "csv", "validation.csv", 1_204],
    ];
    return files
      .filter(([t]) => targets.includes(t))
      .map(([, kind, name, size], k) => makeArtifact(`${jobId}-a${k}`, c, `06_export/${name}`, size, kind, jobId));
  }

  canRun(projectId: string) {
    const me = this.me;
    if (me.is_global_admin) return true;
    const r = me.roles[projectId];
    return r === "power" || r === "admin";
  }

  /** Case 단계 작업(라이브러리 내보내기·재검증 origin 은 제외 — §3 MR-D-7) */
  private caseJob = (j: JobOut, caseId: string, stage: number) => j.case_id === caseId && j.stage === stage && !j.params?.origin;

  private activeJob(caseId: string, stage: number) {
    return this.jobs.find((j) => this.caseJob(j, caseId, stage) && ACTIVE.includes(j.state));
  }

  private lastJob(caseId: string, stage: number) {
    return [...this.jobs].reverse().find((j) => this.caseJob(j, caseId, stage));
  }

  /** §5.4 화면 4단계 상태 */
  stepStatus(c: CaseOut): StepStatus {
    const ss = this.stageStatus(c);
    let tstar: StageState;
    if (ss["1"].state === "running") tstar = { state: "running", job_id: ss["1"].job_id };
    else if (!c.tstar) tstar = { state: "none", job_id: null };
    else if (c.current_support_set_id) tstar = { state: "done", job_id: null };
    else if (c.tstar.support_auto?.status === "BLOCKED")
      tstar = { state: "failed", job_id: null, reason: { code: "SUPPORT_AUTO_BLOCKED", message: "지지점 자동 선택 실패 — 사유 확인" } };
    else tstar = { state: "none", job_id: null, reason: { code: "TSTAR_NOT_CONFIRMED", message: "t* 확정이 필요합니다" } };
    return { input: ss["1"], tstar, esl: ss["4"], validate: ss["5"] };
  }

  private currentRun(c: CaseOut) {
    return this.runs.find((r) => r.id === c.current_esl_run_id);
  }

  stageStatus(c: CaseOut): Record<string, StageState> {
    const run = this.currentRun(c);
    const runStale = !!run && run.inputs !== this.inputsKey(c);
    const out: Record<string, StageState> = {};
    const has: Record<number, boolean> = {
      1: !!c.extract_summary,
      2: !!c.tstar,
      3: !!c.current_support_set_id,
      4: !!run,
      5: !!run?.latest_validation_id,
      6: (this.artifacts[c.id] ?? []).length > 0,
    };
    for (let n = 1; n <= 6; n++) {
      const stage = n === 2 ? 1 : n;
      const active = this.activeJob(c.id, stage);
      const last = this.lastJob(c.id, stage);
      let st: StageState = { state: has[n] ? "done" : "none", job_id: last?.id ?? null };
      if (n >= 4 && has[n] && runStale) st = { state: "stale", job_id: last?.id ?? null };
      if (!has[n] && last && (last.state === "FAILED" || last.state === "INTERRUPTED"))
        st = { state: "failed", job_id: last.id, ...(last.failure_code || last.failure_message ? { reason: { code: last.failure_code ?? "FAILED", message: last.failure_message ?? last.failure_code ?? "" } } : {}) };
      if (active) st = { state: "running", job_id: active.id };
      out[String(n)] = st;
    }
    return out;
  }

  private caseOut(c: CaseOut): CaseOut {
    const run = this.currentRun(c);
    if (run) run.stale = run.inputs !== this.inputsKey(c);
    return { ...c, stage_status: this.stageStatus(c), step_status: this.stepStatus(c), run_all: this.latestRunAll(c.id) };
  }

  /** §5.2 자동 3-2-1(목): supportBlocked 면 BLOCKED + problems, 아니면 PCA 꼭지점 3개 */
  private autoSupport(c: CaseOut): SupportAuto & { node_ids?: number[] } {
    if (this.supportBlocked.has(c.id))
      return { status: "BLOCKED", mode: "pca8", rule_version: 1, problems: BLOCKED_PROBLEMS, checks: { area_ratio: 0.04, min_dist_rel: 0.31, cond_ratio: 4e-4 } };
    return { status: "OK", mode: "pca4", checks: AUTO_CHECKS, rule_version: 1, node_ids: [CORNER_IDS[0], CORNER_IDS[1], CORNER_IDS[3]] };
  }

  /** §5.1: 지지 세트가 없을 때만 자동 3-2-1, 있으면 유지(KEPT) — PUT /tstar 와 일괄 실행 ② 자동 확정이 같이 쓴다 */
  private applyAutoSupport(c: CaseOut) {
    if (!c.tstar) return;
    const cur = this.supportSets.find((x) => x.id === c.current_support_set_id);
    if (cur) c.tstar.support_auto = { status: "KEPT", source: cur.source };
    else {
      const sa = this.autoSupport(c);
      const ids = sa.node_ids;
      delete sa.node_ids;
      c.tstar.support_auto = sa;
      if (sa.status === "OK" && ids) {
        const ss: SupportSetOut = { id: this.id("ss"), case_id: c.id, node_ids: ids, dofs: ["123", "23", "3"], source: "auto", plane: PLANE, created_by: this.me.user_id, created_at: this.now(), is_current: true };
        this.supportSets.push(ss);
        c.current_support_set_id = ss.id;
      }
    }
  }

  /** 시연·시험용: Case 를 '추출 완료 + t* 있음 + 자동 지지 BLOCKED(지지 세트 없음)' 상태로 */
  demoSupportBlocked(caseId: string) {
    const c = this.findCase(caseId);
    if (!c) return;
    this.supportBlocked.add(caseId);
    if (!c.extract_summary) this.finishExtract(c);
    c.current_support_set_id = null;
    const sa = this.autoSupport(c);
    delete sa.node_ids;
    c.tstar = { ...c.tstar!, support_auto: sa };
  }

  /** #49 Case 목록 등록 현황: ACTIVE 항목 수 + 최신 항목 판정 */
  private caseLibrary(caseId: string): CaseLibraryOut {
    const act = this.entries.filter((e) => e.case_id === caseId && e.status === "ACTIVE").sort((a, b) => b.registered_at.localeCompare(a.registered_at));
    const e = act[0];
    if (!e) return { count: 0, latest_entry_id: null, latest_status: null, latest_registered_at: null };
    const o = this.entryOut(e);
    return { count: act.length, latest_entry_id: e.id, latest_status: o.eligible ? (entryStatus(e.quality) === "CONDITIONAL" ? "CONDITIONAL" : "PASS") : o.ineligible_reason ?? "LEGACY", latest_registered_at: e.registered_at };
  }

  /** §7.4 EntryOut 추가 키(목: Case·run 행 없이 quality 로 계산) */
  private entryOut(e: EntryOut): EntryOut {
    const st = entryStatus(e.quality);
    const eligible = isPassing(st);
    const rj = [...this.jobs].reverse().find((j) => j.params?.origin === "library_revalidate" && j.params?.entry_id === e.id && ACTIVE.includes(j.state));
    return {
      ...e,
      eligible,
      ineligible_reason: eligible ? null : !e.quality.scheme ? "LEGACY" : st === "UNDETERMINED" ? "UNDETERMINED" : "FAIL",
      revalidate_block: e.revalidate_block ?? null,
      revalidate_job: rj ? { job_id: rj.id, state: rj.state } : null,
    };
  }

  private runOut(run: Run): EslRunOut {
    const c = this.findCase(run.case_id)!;
    const { inputs, ...rest } = run;
    return { ...rest, stale: inputs !== this.inputsKey(c), is_current: c.current_esl_run_id === run.id };
  }

  private isLatestValidation(v: ValidationOut) {
    const vs = this.validations.filter((x) => x.case_id === v.case_id);
    return vs[vs.length - 1]?.id === v.id;
  }

  /** ?src= 검증: 모르는 출처 404 · 결과 없음 409 VAL_SOURCE_UNAVAILABLE(옛 서버는 src 를 무시하므로 old 모드는 통과) */
  /** v0.24.1 출처 행 응답(jigRows 면 지그 3행: 고정·변위 가능, 스프링 = JIG_NOT_RUN) */
  private v3dSourcesOut(): View3dSourcesOut {
    // v0.26.0 default 규칙(백엔드): 지그 스프링이 가능하면 jig_spring, 아니면 설정 default
    if (!this.jigRows) return this.v3dSources;
    const na = (key: string, code: string, reason: string): View3dSourceRow => ({ key, available: false, code, reason, resp: false, resp_code: code, resp_reason: reason, rigid: null });
    const ok = (key: string): View3dSourceRow => ({ key, available: true, code: null, reason: null, resp: true, resp_code: null, resp_reason: null, rigid: "kabsch" });
    const rest = this.v3dSources.rows.filter((r) => r.key !== "jig");
    return { ...this.v3dSources, default: this.jigSpringOk ? "jig_spring" : this.v3dSources.default, rows: [ok("jig"), ok("jig_disp"), (this.jigSpringOk ? ok("jig_spring") : na("jig_spring", "JIG_NOT_RUN", "이 ESL 결과에는 지그 스프링 계산이 없습니다(v0.24.4 이전 계산) — ESL 을 다시 계산하면 생깁니다")), ...rest] };
  }

  private valSrcError(v: ValidationOut, src: string | null): MockResponse | null {
    if (!src || src === "full" || this.valSourcesMode === "old") return null;
    const rows = valSourceRows(this.validationOut(v), this.valSourcesMode, this.isLatestValidation(v), this.jigRows, this.jigSpringOk);
    const row = rows.find((x) => x.key === src);
    if (!row) return err(404, "SOURCE_NOT_FOUND", "모르는 검증 출처입니다.", { src, keys: rows.map((x) => x.key) });
    if (!row.available) return err(409, "VAL_SOURCE_UNAVAILABLE", `${src} 검증 결과 없음 — ${row.reason}`, { src, reason_code: row.code, reason: row.reason });
    return null;
  }

  private validationOut(v: ValidationOut): ValidationOut {
    const run = this.runs.find((x) => x.id === v.esl_run_id)!;
    const c = this.findCase(run.case_id)!;
    return enrichValidation({ ...v, stale: run.inputs !== this.inputsKey(c) || c.current_esl_run_id !== run.id, field: makeFieldSummary() });
  }

  /** 테스트·스크린샷용: 특정 Case 상태를 직접 바꾼다 */
  findCase(id: string) {
    return this.cases.find((c) => c.id === id);
  }

  findArtifact(id: string) {
    return Object.values(this.artifacts).flat().find((a) => a.id === id);
  }

  private queuePositions() {
    for (const lane of ["SLOT", "LIGHT", "XFER"] as const) {
      let k = 0;
      for (const j of this.jobs) if (j.lane === lane) j.queue_position = j.state === "QUEUED" ? ++k : null;
    }
  }

  handle(method: string, rawPath: string, query: URLSearchParams, body: unknown, bodySize = 0): MockResponse {
    const path = rawPath.replace(/^\/esl\/api/, "");
    const b = (body ?? {}) as Record<string, unknown>;
    const m = (re: RegExp) => path.match(re);
    let r: RegExpMatchArray | null;
    this.queuePositions();
    const dl = this.del.handle(method, path);
    if (dl) return dl;
    const p3r = this.p3.handle(method, path, query, b, bodySize);
    if (p3r) return p3r;
    const hr = this.history.handle(method, path, query);
    if (hr) return hr;
    const or = this.opt.handle(method, path, query, b);
    if (or) return or;
    const dr = this.doe.handle(method, path, query, b);
    if (dr) return dr;
    const vr = this.verify.handle(method, path, query, b);
    if (vr) return vr;
    const sr = this.scx.handle(method, path, query, b);
    if (sr) return sr;

    if (method === "GET" && path === "/health") return { status: 200, body: { status: "ok", version: MOCK_VERSION.version } };
    if (method === "GET" && path === "/me") return { status: 200, body: this.me };
    if (method === "GET" && path === "/projects") return { status: 200, body: PROJECTS };
    if (method === "GET" && path === "/status")
      return {
        status: 200,
        body: {
          config: { ok: this.configErrors.length === 0, errors: this.configErrors },
          worker: { online: this.workerOnline, last_seen_at: this.now(), limiter: "posix" },
          tools: { solver_backend: "cholmod", solver_backends_available: ["cholmod", "pardiso", "superlu", "iterative"] },
          version: MOCK_VERSION.version,
          core_version: MOCK_VERSION.version,
        },
      };
    if ((r = m(/^\/cases\/([^/]+)\/report$/)) && method === "GET") {
      const c = this.findCase(r[1]);
      if (!c) return err(404, "CASE_NOT_FOUND", "Case를 찾을 수 없습니다.");
      if (!this.runs.some((x) => x.case_id === c.id && x.latest_validation_id)) return err(404, "REPORT_NOT_FOUND", "보고서가 아직 없습니다(검증 후 생성)");
      return { status: 200, body: reportHtml(`Case 보고서 — ${c.title}`) };
    }
    if (method === "GET" && path === "/queue") {
      const live = this.jobs.filter((j) => ACTIVE.includes(j.state));
      const sum = (j: JobOut) => ({ ...j, steps: null });
      const lane = (name: "SLOT" | "LIGHT") => {
        const js = live.filter((j) => j.lane === name);
        const run = js.filter((j) => j.state === "RUNNING");
        return { running: run.length ? sum(run[0]) : null, running_all: run.map(sum), queued: js.filter((j) => j.state === "QUEUED").map(sum) };
      };
      const slot = lane("SLOT");
      const light = lane("LIGHT");
      return {
        status: 200,
        body: { running: slot.running, running_all: slot.running_all, slots: this.slots, queued: slot.queued, light: { running: light.running, queued: light.queued } },
      };
    }
    if (method === "POST" && path === "/paths/inspect") {
      const p = String(b.path ?? "").trim();
      if (!p) return err(422, "PATH_NOT_FOUND", "경로를 입력하세요.");
      if (b.purpose === "H3D") {
        if (!/\.h3d$/i.test(p)) return err(422, "PATH_UNSAFE", "h3d 파일이 아닙니다.");
        return { status: 200, body: { normalized_path: p, ok: true, problems: [], size: 6_812_331_000, mtime: 1760900000 } };
      }
      if (!/^[A-Za-z]:\\ESL_INPUT\\|^[A-Za-z]:\\VD_SIMULATION_WEB\\esl-input\\|^\/data\/esl_input\/|^\\\\spdm\\/i.test(p))
        return err(422, "PATH_OUTSIDE_ROOT", "허용된 입력 폴더(input_roots) 밖의 경로입니다.");
      if (b.purpose === "RAD") {
        const parts = [
          { id: 10, title: "chassis_rear", n_elems: 223415 },
          { id: 11, title: "bumper_beam", n_elems: 18220 },
          { id: 12, title: "crash_box_L", n_elems: 6402 },
        ];
        return {
          status: 200,
          body: {
            normalized_path: p,
            ok: true,
            problems: [],
            parts,
            includes: [
              { path: p.replace(/[^\\/]+$/, "inc_mat.inc"), ok: true },
              { path: p.replace(/[^\\/]+$/, "inc_mesh.inc"), ok: true },
            ],
            part_title: "chassis_rear",
            target_part: parts[0],
          },
        };
      }
      const files = ["done.json", "frames.csv", "model.csv", "final.csv", "history.csv", "disp.csv", "strain_frames.csv"].map((name, k) => ({
        name,
        size: 1000 * (k + 1),
        mtime: 1760000000 + k,
      }));
      return {
        status: 200,
        body: {
          normalized_path: p,
          ok: true,
          problems: [],
          done: {
            ok: true,
            part_id: 10,
            part_spec: "chassis_rear",
            candidate_frames: CANDIDATE_FRAMES,
            hot_k: 200,
            warnings: [],
            h3d: "D:\\CAE\\chassis_rear.h3d",
          },
          n_frames: 126,
          files,
        },
      };
    }
    if (method === "GET" && path === "/cases") {
      const pid = query.get("project_id");
      // #49: 목록 = step_status + library(서버처럼 stage_status 없음)
      return { status: 200, body: this.cases.filter((c) => !pid || c.project_id === pid).map((c) => ({ ...this.caseOut(c), stage_status: null, library: this.caseLibrary(c.id) })) };
    }
    if (method === "POST" && path === "/cases") {
      if (!this.canRun(String(b.project_id))) return err(403, "FORBIDDEN", "이 프로젝트에서 실행 권한이 없습니다.");
      const folder = String(b.folder_name ?? "");
      if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(folder))
        return err(422, "INVALID_FOLDER_NAME", "폴더 이름은 영문·숫자·_·- 만 쓸 수 있습니다.");
      if (this.cases.some((c) => c.folder_name === folder)) return err(409, "FOLDER_EXISTS", "같은 폴더 이름이 이미 있습니다.");
      const c = baseCase(this.id("c"), String(b.project_id), String(b.title || folder), folder);
      c.rad_path = String(b.rad_path);
      if (!b.h3d_path && !b.results_dir) return err(422, "INPUT_MISSING", "h3d 또는 추출 결과 폴더가 필요합니다.");
      if (b.h3d_path && b.results_dir) return err(422, "INPUT_CONFLICT", "h3d 와 추출 결과 폴더 중 하나만 고르세요.");
      // §10: h3d 입력 → 서버 추출 출력 = <esl_root>/_h3d/<폴더>/raw
      c.input_kind = b.h3d_path ? "H3D" : "RESULTS";
      c.results_dir = b.results_dir ? String(b.results_dir) : `${ESL_ROOT}\\_h3d\\${folder}\\raw`;
      c.h3d_path = b.h3d_path ? String(b.h3d_path) : null;
      c.input_h3d_meta = c.h3d_path ? this.p3.metaForPath(c.h3d_path) : null;
      this.p3.markInUse(c.h3d_path);
      c.part_title = String(b.part_title || "chassis_rear");
      c.part_id = 10;
      this.cases.push(c);
      // v0.13.0 §8: run_all=true 면 생성 뒤 시작. 시작이 실패해도 Case 는 만들어진다(run_all_error)
      if (b.run_all === true) {
        const r = this.runAllStart(c, null);
        if (r.status >= 400) return { status: 201, body: { ...this.caseOut(c), run_all: null, run_all_error: (r.body as { detail: { code: string; message: string } }).detail } };
      }
      return { status: 201, body: { ...this.caseOut(c), run_all_error: null } };
    }
    if ((r = m(/^\/cases\/([^/]+)$/))) {
      const c = this.findCase(r[1]);
      if (!c) return err(404, "CASE_NOT_FOUND", "Case를 찾을 수 없습니다.");
      if (method === "GET") return { status: 200, body: this.caseOut(c) };
      if (method === "PATCH") {
        if (!this.canRun(c.project_id)) return err(403, "FORBIDDEN", "권한이 없습니다.");
        if (b.version !== c.version) return err(409, "VERSION_CONFLICT", "다른 사용자가 먼저 바꿨습니다. 새로고침하세요.");
        if (typeof b.title === "string") c.title = b.title;
        if (typeof b.part_title === "string") c.part_title = b.part_title;
        c.version += 1;
        return { status: 200, body: this.caseOut(c) };
      }
    }
    if ((r = m(/^\/cases\/([^/]+)\/(.+)$/))) {
      const c = this.findCase(r[1]);
      if (!c) return err(404, "CASE_NOT_FOUND", "Case를 찾을 수 없습니다.");
      return this.caseSub(c, method, r[2], b, query);
    }
    if ((r = m(/^\/jobs\/([^/]+)(\/log|\/cancel|\/retry)?$/))) {
      const j = this.jobs.find((x) => x.id === r![1]);
      if (!j) return err(404, "JOB_NOT_FOUND", "작업을 찾을 수 없습니다.");
      if (method === "GET" && !r[2]) return { status: 200, body: j };
      if (method === "GET" && r[2] === "/log") {
        const lines = this.logs[j.id] ?? [];
        if (query.get("tail") === "true") return { status: 200, body: { step: Number(query.get("step")) || (j.current_step_no ?? 1), lines: lines.slice(-200), next_cursor: lines.length, eof: TERMINAL.includes(j.state) } };
        const cur = Number(query.get("cursor") ?? 0) || 0;
        return { status: 200, body: { step: j.current_step_no ?? 1, lines: lines.slice(cur), next_cursor: lines.length, eof: TERMINAL.includes(j.state) } };
      }
      if (method === "POST" && r[2] === "/cancel") {
        if (TERMINAL.includes(j.state)) return err(409, "JOB_TERMINAL", "이미 끝난 작업입니다");
        j.cancel_requested = true;
        this.complete(j, "CANCELED");
        return { status: 200, body: j };
      }
      if (method === "POST" && r[2] === "/retry") {
        if (j.case_id && ["CASE_EXTRACT", "ESL_SOLVE", "VALIDATE"].includes(j.job_type) && this.runAlls.some((x) => x.case_id === j.case_id && x.status === "RUNNING"))
          return err(409, "RUN_ALL_ACTIVE", "일괄 실행 중입니다 — 먼저 [일괄 취소]");
        if (!["FAILED", "INTERRUPTED", "CANCELED"].includes(j.state)) {
          const code = TERMINAL.includes(j.state) ? "JOB_TERMINAL" : "JOB_NOT_TERMINAL";
          return err(409, code, "실패·중단·취소된 작업만 재시도할 수 있습니다");
        }
        if (j.params.verify_drop_id) {
          const blocked = this.verify.retryBlocked(j);
          if (blocked) return blocked;
        }
        const nj = this.newJob({ id: j.case_id, project_id: j.project_id }, j.job_type, j.params);
        if (j.params.verify_drop_id) {
          nj.params.verify_drop_id = j.params.verify_drop_id;
          this.verify.onRetry(nj);
        }
        nj.analysis_id = j.analysis_id ?? null;
        nj.comparison_id = j.comparison_id ?? null;
        const a = this.analyses.find((x) => x.job_id === j.id);
        if (a) a.job_id = nj.id;
        const cp = this.comparisons.find((x) => x.job_id === j.id);
        if (cp) cp.job_id = nj.id;
        nj.retry_of_job_id = j.id;
        return { status: 201, body: nj };
      }
    }
    if ((r = m(/^\/esl-runs\/([^/]+)\/view3d\/sources$/)) && method === "GET") {
      const run = this.runs.find((x) => x.id === r![1]);
      if (!run) return err(404, "ESL_RUN_NOT_FOUND", "ESL 결과를 찾을 수 없습니다.");
      if (this.view3dSourcesMode === "old") return err(404, "NOT_FOUND", "Not Found");
      return { status: 200, body: { ...this.v3dSourcesOut(), esl_run_id: run.id } };
    }
    if ((r = m(/^\/esl-runs\/([^/]+)\/view3d\/recon$/)) && method === "GET") {
      const run = this.runs.find((x) => x.id === r![1]);
      if (!run) return err(404, "ESL_RUN_NOT_FOUND", "ESL 결과를 찾을 수 없습니다.");
      const src = query.get("src") ?? "full";
      const row = this.v3dSourcesOut().rows.find((x) => x.key === src);
      if (!row) return err(404, "SOURCE_NOT_FOUND", "알 수 없는 하중 출처입니다.", { src });
      if (this.v3dReconFail || !row.resp) return err(409, "V3D_RECON_UNAVAILABLE", row.resp_reason ?? "응답 변위 없음", { src, reason_code: row.resp_code, reason: row.resp_reason });
      return { status: 200, body: mockView3d().recon(run.id, query.get("src"), row.rigid ?? "kabsch") };
    }
    if ((r = m(/^\/esl-runs\/([^/]+)\/view3d$/)) && method === "GET") {
      const run = this.runs.find((x) => x.id === r![1]);
      if (!run) return err(404, "ESL_RUN_NOT_FOUND", "ESL 결과를 찾을 수 없습니다.");
      if (this.view3dMode === "too_large")
        return err(413, "VIEW3D_TOO_LARGE", "부품이 너무 커서 3D 보기를 만들 수 없습니다(노드 2,000,000 초과).", { limits: { max_nodes: 2000000 } });
      if (this.view3dMode === "busy") return err(503, "VIEW3D_BUSY", "3D 자료를 만드는 중입니다. 잠시 후 다시 시도하세요.");
      if (this.view3dMode === "disabled") return err(404, "VIEW3D_DISABLED", "3D 보기가 꺼져 있습니다.");
      const src = query.get("src");
      if (src) {
        const row = this.v3dSourcesOut().rows.find((x) => x.key === src);
        if (!row) return err(404, "SOURCE_NOT_FOUND", "알 수 없는 하중 출처입니다.", { src, keys: this.v3dSourcesOut().rows.map((x) => x.key) });
        if (!row.available) return err(409, "V3D_SOURCE_UNAVAILABLE", row.reason ?? "출처 없음", { src, reason_code: row.code, reason: row.reason });
      }
      return { status: 200, body: mockView3d().manifest(run.id, src) };
    }
    if ((r = m(/^\/esl-runs\/([^/]+)(\/forces)?$/)) && method === "GET") {
      const run = this.runs.find((x) => x.id === r![1]);
      if (!run) return err(404, "ESL_RUN_NOT_FOUND", "ESL 결과를 찾을 수 없습니다.");
      if (r[2]) return { status: 200, body: { esl_run_id: run.id, n_nodes: N_NODES, rows: makeForces().slice(0, Number(query.get("top") ?? 50)) } };
      return { status: 200, body: this.runOut(run) };
    }
    if ((r = m(/^\/validations\/([^/]+)\/sources$/)) && method === "GET") {
      const vv = this.validations.find((x) => x.id === r![1]);
      if (!vv) return err(404, "VALIDATION_NOT_FOUND", "검증 결과를 찾을 수 없습니다.");
      if (this.valSourcesMode === "old") return err(404, "NOT_FOUND", "Not Found");
      const vrows = valSourceRows(this.validationOut(vv), this.valSourcesMode, this.isLatestValidation(vv), this.jigRows, this.jigSpringOk);
      return { status: 200, body: { validation_id: vv.id, default: vrows.some((x) => x.key === "jig_spring" && x.available) ? "jig_spring" : "full", rows: vrows } };
    }
    if ((r = m(/^\/validations\/([^/]+)\/(field|section|disp-field)$/)) && method === "GET") {
      const vv = this.validations.find((x) => x.id === r![1]);
      if (!vv) return err(404, "VALIDATION_NOT_FOUND", "검증 결과를 찾을 수 없습니다.");
      const sErr = this.valSrcError(vv, query.get("src"));
      if (sErr) return sErr;
      // 전체 재해석 해(compare_disp.npz)가 있는가: 새 체계이고 UNDETERMINED 가 아닐 때
      const hasVal = !!vv.scheme && vv.status !== "UNDETERMINED";
      if (r[2] === "field") {
        const layer = (query.get("layer") ?? "rad") as FieldLayer;
        if (!["rad", "esl", "err"].includes(layer)) return err(422, "INVALID_PARAMS", "layer: rad|esl|err");
        return { status: 200, body: makeField(r[1] + (query.get("src") ? `:${query.get("src")}` : ""), layer, Number(query.get("max_points") ?? 20000) || 20000) };
      }
      if (r[2] === "disp-field") {
        const layer = (query.get("layer") ?? "err") as DispLayer;
        if (!["err", "rel", "val"].includes(layer)) return err(422, "INVALID_PARAMS", "layer: err|rel|val");
        if (!hasVal) return err(409, "PREREQUISITE_MISSING", "변위 비교 자료가 없습니다.", { missing: ["disp_compare"] });
        return { status: 200, body: makeDispField(r[1] + (query.get("src") ? `:${query.get("src")}` : ""), layer, Number(query.get("max_points") ?? 20000) || 20000) };
      }
      const axis = (query.get("axis") ?? "eta") as SectionAxis;
      if (!["xi", "eta"].includes(axis)) return err(422, "INVALID_PARAMS", "axis: xi|eta");
      const at = Number(query.get("at") ?? 0.5);
      if (!(at >= 0 && at <= 1)) return err(422, "INVALID_PARAMS", "at: 0~1");
      return { status: 200, body: makeSection(r[1] + (query.get("src") ? `:${query.get("src")}` : ""), axis, at, hasVal) };
    }
    if (path.startsWith("/library/")) return this.library(method, path, query, b);
    if ((r = m(/^\/validations\/([^/]+)$/)) && method === "GET") {
      const v = this.validations.find((x) => x.id === r![1]);
      if (!v) return err(404, "VALIDATION_NOT_FOUND", "검증 결과를 찾을 수 없습니다.");
      const src = query.get("src");
      const sErr = this.valSrcError(v, src);
      if (sErr) return sErr;
      return { status: 200, body: src && src !== "full" ? valSourceOut(this.validationOut(v), src) : this.validationOut(v) };
    }
    if ((r = m(/^\/artifacts\/([^/]+)\/download$/)) && method === "GET") {
      const a = this.findArtifact(r[1]);
      if (!a) return err(404, "ARTIFACT_NOT_FOUND", "산출물을 찾을 수 없습니다");
      if (a.size > MAX_ARTIFACT_BYTES)
        return err(413, "ARTIFACT_TOO_LARGE", "파일이 커서 다운로드할 수 없습니다. 경로를 복사해 여세요", {
          rel: a.rel,
          path: a.path,
          size: a.size,
          limit: MAX_ARTIFACT_BYTES,
        });
      return { status: 200, body: "mock file\n" };
    }
    return err(404, "NOT_FOUND", `목 서버에 없는 경로: ${method} ${path}`);
  }

  /** 라이브러리 API (계약 §11, openapi EntryOut·AnalysisOut) */
  private library(method: string, path: string, query: URLSearchParams, b: Record<string, unknown>): MockResponse {
    let r: RegExpMatchArray | null;
    // v0.24.4 P3 묶음 출처 판정(esl_jig_case.md §9 — 항목별 /validations/{vid}/sources). 옛 서버 모양(valSourcesMode old) = 404
    if (path === "/library/entries/sources" && method === "GET") {
      const mode = this.valSourcesMode;
      if (mode === "old") return err(404, "NOT_FOUND", "Not Found");
      const ids = (query.get("ids") ?? "").split(",").filter(Boolean);
      const items = ids.map((id) => {
        const e = this.entries.find((x) => x.id === id);
        const vid = e?.validation_id ?? this.runs.find((x) => x.id === e?.esl_run_id)?.latest_validation_id ?? this.validations[0]?.id;
        const v = e ? this.validations.find((x) => x.id === vid) : null;
        const base = e ? valSourceRows(v ? this.validationOut(v) : (STUB_VALIDATION as unknown as ValidationOut), mode, true, this.jigRows, this.jigSpringOk) : [];
        // B3 실제 형식: 행마다 load_available·load_code·load_reason·grade·flags(검증 전 = 하중은 있음)
        const rows: EntrySourceRow[] = base.map((r) => {
          const ok = r.available || r.code === "VAL_SRC_NOT_RUN";
          const g: LoadGrade = !r.available ? "NO_RESULT" : r.status === "FAIL" ? "FAIL" : r.status === "UNDETERMINED" ? "UNDETERMINED" : r.comparable === false ? "not_comparable" : r.limits.length ? "caution" : r.status === "CONDITIONAL" ? "CONDITIONAL" : "PASS";
          return { ...r, load_available: ok, load_code: ok ? null : r.code, load_reason: ok ? null : r.reason, grade: g, flags: [g] };
        });
        return { entry_id: id, validation_id: v?.id ?? null, rows };
      });
      const order: LoadGrade[] = ["PASS", "CONDITIONAL", "caution", "not_comparable", "UNDETERMINED", "FAIL", "NO_RESULT"];
      const sources = (items[0]?.rows ?? []).map((_r, k) => {
        const ents = items.map((it) => ({ entry_id: it.entry_id, validation_id: it.validation_id, status: it.rows[k].status, comparable: it.rows[k].comparable, grade: it.rows[k].grade, flags: it.rows[k].flags, limits: it.rows[k].limits, load_available: it.rows[k].load_available, load_code: it.rows[k].load_code, load_reason: it.rows[k].load_reason }));
        const worst = ents.reduce<LoadGrade>((a, x) => (order.indexOf(x.grade) > order.indexOf(a) ? x.grade : a), "PASS");
        const un = ents.filter((x) => !x.load_available).map((x) => x.entry_id);
        return { key: items[0].rows[k].key, label: null, worst, n: ents.length, unavailable_entry_ids: un, needs_confirm: !un.length && !isPassing(worst), entries: ents };
      });
      return { status: 200, body: { ids, items, sources } };
    }
    if (path === "/library/entries" && method === "GET") {
      const f = (k: string) => query.get(k);
      const out = this.entries.filter(
        (e) =>
          (!f("project_id") || e.project_id === f("project_id")) &&
          (!f("model") || e.model.name === f("model")) &&
          (!f("inch") || String(e.model.inch) === f("inch")) &&
          (!f("drop_type") || e.scene.drop_type === f("drop_type")) &&
          (!f("orient") || e.scene.orient === f("orient")) &&
          (!f("scenario") || e.scene.scenario === f("scenario")) &&
          (!f("verdict") || entryStatus(e.quality) === f("verdict")) &&
          (!f("status") || e.status === f("status")) &&
          (!f("mode") || e.deform_mode?.effective === f("mode")),
      );
      return { status: 200, body: out.map((e) => this.entryOut(e)) };
    }
    if (path === "/library/entries" && method === "POST") {
      const run = this.runs.find((x) => x.id === b.esl_run_id);
      if (!run) return err(404, "ESL_RUN_NOT_FOUND", "ESL 결과를 찾을 수 없습니다.");
      const c = this.findCase(run.case_id)!;
      if (!this.canRun(c.project_id)) return err(403, "FORBIDDEN", "이 프로젝트에서 실행 권한이 없습니다.");
      const v = this.validations.find((x) => x.id === (b.validation_id ?? run.latest_validation_id));
      if (!v) return err(409, "PREREQUISITE_MISSING", "검증 결과가 필요합니다", { missing: ["validation"] });
      if (this.entries.some((e) => e.esl_run_id === run.id && e.status === "ACTIVE"))
        return err(409, "ENTRY_EXISTS", "이 ESL 결과는 이미 라이브러리에 등록되어 있습니다");
      // v0.10.0 §7.2: 현재 기준 PASS 만(force_reason 은 무시)
      const reason = "";
      const vs = statusOf(v);
      if (vs === "LEGACY") return err(422, "VALIDATION_LEGACY", "이전 판정 체계 결과는 등록할 수 없습니다 — ④에서 다시 검증하세요");
      if (!isPassing(vs)) return err(422, "VALIDATION_NOT_PASS", "변위 기준 PASS(조건부 PASS 포함)만 등록할 수 있습니다", { verdict: v.verdict });
      const fs = makeFieldSummary();
      const fs0 = makeStrainRef();
      const t = this.now();
      const base = makeEntries(c.project_id)[0];
      const id = this.id("le");
      const e: EntryOut = {
        ...base,
        id,
        case_id: c.id,
        case_title: c.title,
        esl_run_id: run.id,
        validation_id: v.id,
        dir_rel: `_library/${id}`,
        summary_rel: `_library/${id}/summary.npz`,
        quality: {
          verdict: v.verdict,
          status: v.scheme ? vs : null,
          scheme: v.scheme,
          disp_max_rel: v.disp_max_rel,
          disp_noise_rel: v.disp_noise_rel,
          undetermined_reason: v.undetermined_reason,
          strain_exceed_frac: v.scheme ? fs0.frac_exceed : null,
          fail_reasons: v.fail_reasons,
          field_max_err_pct: fs.max?.abs_err_pct ?? null,
          field_p90_err_pct: fs.abs_err_pct?.p90 ?? null,
          noise: { hotspot_strain_rel: 0.0011 },
          confirmed_fail: reason && v.verdict === "FAIL" ? { reason, by: this.me.user_id, by_name: this.me.display_name, at: t } : null,
          confirmed_undetermined: reason && v.verdict === "UNDETERMINED" ? { reason, by: this.me.user_id, by_name: this.me.display_name, at: t } : null,
        },
        registered_by: this.me.user_id,
        registered_by_name: this.me.display_name,
        registered_at: t,
        updated_at: t,
        note: typeof b.note === "string" ? b.note : null,
        force_reason: reason || null,
      };
      this.entries.unshift(e);
      return { status: 201, body: this.entryOut(e) };
    }
    if ((r = path.match(/^\/library\/entries\/([^/]+)\/revalidate$/)) && method === "POST") return this.revalidate(r[1]);
    if (path.startsWith("/library/exports")) return this.libraryExports(method, path, query, b);
    if ((r = path.match(/^\/library\/entries\/([^/]+)(\/retire)?$/))) {
      const e = this.entries.find((x) => x.id === r![1]);
      if (!e) return err(404, "ENTRY_NOT_FOUND", "라이브러리 항목을 찾을 수 없습니다.");
      if (method === "GET" && !r[2]) return { status: 200, body: this.entryOut(e) };
      if (!this.canRun(e.project_id)) return err(403, "FORBIDDEN", "이 프로젝트에서 실행 권한이 없습니다.");
      // 메타 수정·폐기 = 등록자 또는 관리자(서버 can_edit_meta·retire_entry 와 같음). 변형 모드만 바꿀 때는 power 이면 됨
      const owner = e.registered_by === this.me.user_id || this.me.is_global_admin || this.me.roles[e.project_id] === "admin";
      const metaPatch = method === "PATCH" && ("model" in b || "scene" in b || "note" in b);
      if (((method === "POST" && r[2]) || metaPatch) && !owner) return err(403, "FORBIDDEN", "등록자 또는 관리자만 수정할 수 있습니다");
      if (method === "POST" && r[2]) {
        if (e.status === "RETIRED") return err(409, "ENTRY_RETIRED", "이미 폐기된 항목입니다");
        e.status = "RETIRED";
        e.retired_by_id = this.me.user_id;
        e.retired_at = this.now();
        e.retire_reason = typeof b.reason === "string" ? b.reason : null;
        e.version += 1;
        return { status: 200, body: e };
      }
      if (method === "PATCH" && !r[2]) {
        if (b.version !== e.version) return err(409, "VERSION_CONFLICT", "다른 사용자가 먼저 수정했습니다. 새로 고친 뒤 다시 시도하세요");
        if (e.status === "RETIRED") return err(409, "ENTRY_RETIRED", "retired 항목은 수정할 수 없습니다");
        const mm = (b.model ?? {}) as Record<string, unknown>;
        if ("product_mass" in mm) {
          const v = mm.product_mass;
          if (v !== null && !(typeof v === "number" && v > 0)) return err(422, "INVALID_PARAMS", "product_mass 는 양수(kg)입니다");
        }
        if ("inch" in mm && mm.inch !== null && !(Number.isInteger(mm.inch) && (mm.inch as number) >= 1)) return err(422, "INVALID_PARAMS", "inch 는 1 이상 정수입니다");
        e.model = { ...e.model, ...(mm as Partial<EntryOut["model"]>) };
        if ("inch" in mm && e.size) e.size = { ...e.size, inch: (mm.inch as number | null) ?? null };
        if (b.scene) {
          const sc = b.scene as Record<string, string | null>;
          e.scene = { ...e.scene, ...sc };
          if ("orient" in sc || "drop_type" in sc) e.scene.drop_class = e.scene.orient ? (["Face", "Edge", "Corner"][e.scene.orient.length - 1] ?? null) : e.scene.drop_type ?? null;
        }
        if ("note" in b) e.note = (b.note as string | null) ?? null;
        if ("deform_mode" in b) {
          const dm = b.deform_mode;
          if (dm !== null && !["dent", "twist", "bend"].includes(String(dm))) return err(422, "INVALID_PARAMS", "deform_mode 는 dent|twist|bend|null 입니다");
          const cur = e.deform_mode ?? { auto: null, user: null, effective: null };
          const user = (dm ?? null) as "dent" | "twist" | "bend" | null;
          e.deform_mode = { ...cur, user, effective: user ?? cur.auto };
        }
        e.version += 1;
        e.updated_at = this.now();
        return { status: 200, body: e };
      }
    }
    if (path === "/library/analyses" && method === "GET") {
      const pid = query.get("project_id");
      return { status: 200, body: this.analyses.filter((a) => !pid || a.project_id === pid).map((a) => this.analysisOut(a)).reverse() };
    }
    if (path === "/library/analyses" && method === "POST") {
      const body = b as unknown as AnalysisCreate;
      if (!this.canRun(body.project_id)) return err(403, "FORBIDDEN", "이 프로젝트에서 실행 권한이 없습니다.");
      const f: AnalysisFilters = body.filters ?? {};
      const inList = (xs: (string | number)[] | null | undefined, v: string | number | null | undefined) => !xs?.length || (v != null && xs.includes(v));
      const hit = this.entries.filter(
        (e) =>
          e.project_id === body.project_id &&
          e.status === "ACTIVE" &&
          (f.entry_ids?.length
            ? f.entry_ids.includes(e.id)
            : inList(f.model, e.model.name) &&
              inList(f.inch, e.model.inch) &&
              inList(f.drop_type, e.scene.drop_type) &&
              inList(f.orient, e.scene.orient) &&
              inList(f.scenario, e.scene.scenario) &&
              inList(f.verdict, e.quality.verdict)),
      );
      // v0.10.0 §7.5 게이트: 지정 항목에 부적격이 있으면 422, 필터 분석은 부적격을 뺀다
      const bad = hit.filter((e) => !this.entryOut(e).eligible);
      if (f.entry_ids?.length && bad.length) return err(422, "ENTRY_NOT_ELIGIBLE", "LEGACY·FAIL·판정 불가 항목은 쓸 수 없습니다", { entry_ids: bad.map((e) => e.id), reasons: bad.map((e) => this.entryOut(e).ineligible_reason) });
      if (!f.entry_ids?.length) hit.splice(0, hit.length, ...hit.filter((e) => !bad.includes(e)));
      if (!hit.length) return err(422, "NO_MATCHING_ENTRIES", "필터에 맞는 활성 라이브러리 항목이 없습니다");
      const o = body.options ?? {};
      if (o.n_representative != null && (!Number.isInteger(o.n_representative) || o.n_representative < 1))
        return err(422, "INVALID_PARAMS", "n_representative 는 1 이상 정수입니다");
      const tgt = this.entries.find((e) => e.id === body.target_entry_id);
      if (body.target_entry_id && (!tgt || tgt.status !== "ACTIVE")) return err(422, "TARGET_INVALID", "대상은 이 프로젝트의 활성 라이브러리 항목이어야 합니다");
      if (o.normalization === "mass" || o.normalization === "inch2") {
        const key = o.normalization === "mass" ? "product_mass" : "inch";
        const miss = hit.filter((e) => !e.model[key]).map((e) => e.id);
        const tval = (o.normalization === "mass" ? o.target_mass : o.target_inch) ?? tgt?.model[key];
        if (miss.length || !tval)
          return err(422, "NORMALIZATION_META_MISSING", `normalization=${o.normalization}: ${key} 가 필요합니다`, { entry_ids: miss, target_missing: !tval });
      }
      const a = this.makeAnalysis(this.id("an"), body, hit);
      const j = this.newJob({ id: null, project_id: body.project_id }, "LIB_ANALYZE", { analysis_id: a.id });
      j.analysis_id = a.id;
      a.job_id = j.id;
      this.analyses.push(a);
      return { status: 201, body: this.analysisOut(a) };
    }
    if ((r = path.match(/^\/library\/analyses\/([^/]+)\/xcompare(\/fields|\/sources)?$/)) && method === "GET") {
      const a = this.analyses.find((x) => x.id === r![1]);
      if (!a) return err(404, "ANALYSIS_NOT_FOUND", "분석을 찾을 수 없습니다");
      if (!a.result?.xcompare) return err(404, "XC_NOT_AVAILABLE", "이 분석에는 하중 × 설계안 비교가 없습니다");
      if (r[2] === "/sources") return this.xcSources ? { status: 200, body: this.xcSources } : err(404, "XC_NOT_AVAILABLE", "출처 색인이 없습니다");
      const source = query.get("source");
      const doc = this.xcDocOf(source);
      if (!doc) return err(422, "XC_SOURCE_UNAVAILABLE", `쓸 수 없는 하중 출처: ${source}`);
      if (!r[2]) return { status: 200, body: doc };
      const keys = (query.get("cells") ?? "").split(",").filter(Boolean);
      if (keys.length > 4) return err(422, "INVALID_PARAMS", "cells 는 4개까지입니다");
      const bad = keys.filter((k) => !doc.cells.some((c) => `${c.load}:${c.design}` === k && !c.skipped));
      if (!keys.length || bad.length) return err(404, "XC_NOT_AVAILABLE", `없는 칸: ${bad.join(", ")}`);
      return { status: 200, body: makeXcFields(doc, keys, source ?? undefined) };
    }
    if ((r = path.match(/^\/library\/analyses\/([^/]+)(\/report|\/files|\/download)?$/)) && method === "GET") {
      const a = this.analyses.find((x) => x.id === r![1]);
      if (!a) return err(404, "ANALYSIS_NOT_FOUND", "분석을 찾을 수 없습니다");
      const out = this.analysisOut(a);
      if (!r[2]) return { status: 200, body: out };
      if (out.status !== "SUCCEEDED") return r[2] === "/files" ? { status: 200, body: [] } : err(404, "REPORT_NOT_FOUND", "보고서가 아직 없습니다(분석 작업 완료 후 생성)");
      if (r[2] === "/files") return { status: 200, body: makeAnalysisFiles(a) };
      if (r[2] === "/report") return { status: 200, body: reportHtml(`종합분석 ${a.title ?? a.id}`) };
      const rel = query.get("rel") ?? "";
      const file = makeAnalysisFiles(a).find((x) => x.rel === rel);
      if (!file) return err(404, "FILE_NOT_FOUND", "파일이 없습니다");
      if (!file.downloadable)
        return err(413, "ARTIFACT_TOO_LARGE", "파일이 커서 다운로드할 수 없습니다. 경로를 복사해 여세요", { rel, path: file.path, size: file.size, limit: MAX_ARTIFACT_BYTES });
      return { status: 200, body: rel === "envelope.csv" ? envelopeCsv() : "mock file\n" };
    }
    if (path === "/library/comparisons" && method === "GET") {
      const pid = query.get("project_id");
      return { status: 200, body: this.comparisons.filter((c) => !pid || c.project_id === pid).map((c) => this.comparisonOut(c)).reverse() };
    }
    if (path === "/library/comparisons" && method === "POST") {
      const body = b as unknown as ComparisonCreate;
      if (!this.canRun(body.project_id)) return err(403, "FORBIDDEN", "이 프로젝트에서 실행 권한이 없습니다.");
      const mine = this.entries.filter((e) => e.project_id === body.project_id);
      const versions = modelVersions(mine).find((m) => m.model === body.model)?.versions ?? [];
      if (!versions.includes(body.new_version)) return err(422, "VERSION_NOT_FOUND", `모델 ${body.model} 에 비교 버전 ${body.new_version} 의 활성 항목이 없습니다`, { versions });
      const base = body.base_version ?? prevVersion(versions, body.new_version);
      if (!base) return err(422, "NO_PAIRED_SCENES", `비교 버전 ${body.new_version} 이전 버전이 없습니다`, { versions });
      if (base === body.new_version) return err(422, "INVALID_PARAMS", "기준 버전과 비교 버전이 같습니다");
      if (!pairEntries(mine, body.model, base, body.new_version).pairs.length)
        return err(422, "NO_PAIRED_SCENES", "기준·비교 버전에 같은 씬 키의 항목이 없습니다", { base_version: base, new_version: body.new_version });
      const c = this.makeComparison(this.id("cmp"), { ...body, base_version: base });
      const j = this.newJob({ id: null, project_id: body.project_id }, "LIB_COMPARE", { comparison_id: c.id, model: c.model, base_version: base, new_version: c.new_version });
      j.comparison_id = c.id;
      c.job_id = j.id;
      this.comparisons.push(c);
      return { status: 201, body: this.comparisonOut(c) };
    }
    if ((r = path.match(/^\/library\/comparisons\/([^/]+)(\/report)?$/)) && method === "GET") {
      const c = this.comparisons.find((x) => x.id === r![1]);
      if (!c) return err(404, "COMPARISON_NOT_FOUND", "비교를 찾을 수 없습니다");
      const out = this.comparisonOut(c);
      if (!r[2]) return { status: 200, body: out };
      if (out.status !== "SUCCEEDED") return err(404, "REPORT_NOT_FOUND", "보고서가 아직 없습니다(비교 작업 완료 후 생성)");
      return { status: 200, body: reportHtml(`버전 비교 ${c.model} ${c.base_version} → ${c.new_version}`) };
    }
    return err(404, "NOT_FOUND", `목 서버에 없는 경로: ${method} ${path}`);
  }

  private analysisOut(a: AnalysisOut): AnalysisOut {
    const j = a.job_id ? this.jobs.find((x) => x.id === a.job_id) : undefined;
    return { ...a, ...this.del.flags("ANALYSIS", a.id), status: j ? j.state : a.status, job: j ?? null };
  }

  private newJob(c: { id: string | null; project_id: string }, jt: JobType, params: Record<string, unknown>): JobOut {
    const t = this.now();
    const job: JobOut = {
      id: this.id("j"),
      case_id: c.id,
      project_id: c.project_id,
      job_type: jt,
      stage: STAGE_OF[jt],
      lane: XFER.includes(jt) ? "XFER" : LIGHT.includes(jt) ? "LIGHT" : "SLOT",
      state: "QUEUED",
      params,
      result: null,
      warnings: [],
      cancel_requested: false,
      current_step_no: null,
      progress_pct: null,
      queue_position: null,
      queued_at: t,
      started_at: null,
      finished_at: null,
      failure_code: null,
      failure_message: null,
      retry_of_job_id: null,
      resume_from_step: null,
      created_by: this.me.user_id,
      created_by_name: this.me.display_name,
      created_at: t,
      updated_at: t,
      version: 1,
      ...(typeof params.verify_drop_id === "string" ? { verify_drop_id: params.verify_drop_id } : {}),
      steps: this.stepsOf(c.id, jt).map((k, i) => ({
        step_no: i + 1,
        step_key: k,
        kind: k === "H3D_EXTRACT" ? "LOCAL" : "INTERNAL",
        core_stage: null,
        state: "PENDING",
        progress_pct: 0,
        exit_code: null,
        failure_code: null,
        failure_message: null,
        started_at: null,
        finished_at: null,
      })),
    };
    this.jobs.push(job);
    this.queuePositions();
    this.logs[job.id] = [`[${job.job_type}] 대기열 등록 (#${job.queue_position})`];
    return job;
  }

  /** §6: h3d 입력 Case 의 CASE_EXTRACT 는 첫 step H3D_EXTRACT(워커가 HyperView 실행) */
  private stepsOf(caseId: string | null, jt: JobType): string[] {
    const c = caseId ? this.findCase(caseId) : undefined;
    return jt === "CASE_EXTRACT" && c?.input_kind === "H3D" ? ["H3D_EXTRACT", ...STEPS[jt]] : STEPS[jt];
  }

  private caseSub(c: CaseOut, method: string, sub: string, b: Record<string, unknown>, query: URLSearchParams = new URLSearchParams(), internal = false): MockResponse {
    const write = method !== "GET";
    if (sub === "run-all" && method === "GET")
      return { status: 200, body: query.get("all") ? this.runAllRows(c.id).slice(0, 50).map((x) => this.runAllOut(x)) : this.latestRunAll(c.id) };
    if (write && !this.canRun(c.project_id)) return err(403, "FORBIDDEN", "이 프로젝트에서 실행 권한이 없습니다.");
    if (sub === "run-all" && method === "POST") {
      const from = (b.from ?? null) as StepKey | null;
      if (from !== null && !RA_STEPS.includes(from)) return err(422, "INVALID_PARAMS", "from 값이 올바르지 않습니다");
      return this.runAllStart(c, from);
    }
    if (sub === "run-all/cancel" && method === "POST") return this.runAllCancel(c);
    // RA-D-7: 체인 RUNNING 중 상태 변경 API 는 409 RUN_ALL_ACTIVE
    const busyRA = this.runAlls.some((x) => x.case_id === c.id && x.status === "RUNNING");
    const jt0 = b.job_type as JobType | undefined;
    if (
      busyRA &&
      !internal &&
      ((sub === "tstar" && method === "PUT") ||
        (sub === "support-sets" && method === "POST") ||
        (sub === "jobs" && method === "POST" && (jt0 === "CASE_EXTRACT" || jt0 === "ESL_SOLVE" || jt0 === "VALIDATE")))
    )
      return err(409, "RUN_ALL_ACTIVE", "일괄 실행 중입니다 — 먼저 [일괄 취소]");
    if (sub === "tstar" && method === "GET") {
      if (!c.extract_summary) return err(409, "PREREQUISITE_MISSING", "t* 산출물(02_tstar/tstar.json)이 없습니다", { missing: ["tstar"] });
      const sel = (c.tstar?.metric ?? "max_strain") as Metric;
      return {
        status: 200,
        body: {
          selected: c.tstar,
          default_metric: "max_strain",
          metrics: this.tstarMetrics,
          hotspots: this.tstarMetrics[sel].hotspots,
          frames_D: FRAMES_D,
          // v0.25.2 §6.1: 임의 프레임 선택 자료(목 — frame_stride 1, 채움 가능)
          frames: this.tstarMetrics[sel].history.time.map((t, i) => ({ frame_index: i, time: t })),
          frames_have: FRAMES_D,
          fill: { available: true, code: null, text: null },
          manual_ratio_warn: 0.5,
        },
      };
    }
    if (sub === "tstar" && method === "PUT") {
      if (b.version !== c.version) return err(409, "VERSION_CONFLICT", "다른 사용자가 먼저 수정했습니다. 새로 고친 뒤 다시 시도하세요");
      const metric = b.metric as Metric;
      const blk = this.tstarMetrics[metric];
      if (!blk) return err(422, "INVALID_METRIC", `지표 ${metric} 가 없습니다`);
      const cand = blk.candidates.find((x) => x.frame_index === b.frame_index);
      const hf = b.frame_index as number;
      if (!cand && Number.isInteger(hf) && hf >= 0 && hf < blk.history.time.length) {
        // v0.25.2 §6.1 2번: 후보 밖 — 변위가 있거나 채움 가능이면 저장(manual 포함)
        const auto = blk.tstar!;
        const value = blk.history.value[hf];
        const ratio = auto.value > 0 ? value / auto.value : null;
        c.tstar = {
          metric, frame_index: hf, time: blk.history.time[hf], elem_id: 0, value, source: "user",
          manual: { auto_frame: auto.frame_index, auto_time: auto.time, auto_value: auto.value, ratio, rel: hf < auto.frame_index ? "before" : hf > auto.frame_index ? "after" : "at", in_D: FRAMES_D.includes(hf), have: FRAMES_D.includes(hf) },
        };
        this.applyAutoSupport(c);
        c.version += 1;
        return { status: 200, body: this.caseOut(c) };
      }
      if (!cand && !(Number.isInteger(hf) && hf >= 0)) return err(422, "FRAME_NOT_FOUND", "h3d 에 없는 프레임입니다");
      if (!cand && hf >= blk.history.time.length) return err(422, "FRAME_NOT_FOUND", "h3d 에 없는 프레임입니다");
      if (!cand || cand.in_D === false)
        return err(422, "FRAME_NOT_CANDIDATE", `frame ${b.frame_index} 은 ${metric} 후보가 아닙니다`, {
          candidates: blk.candidates.filter((x) => x.in_D !== false).map((x) => x.frame_index),
        });
      c.tstar = { metric, frame_index: cand.frame_index, time: cand.time, elem_id: cand.elem_id, value: cand.value, source: "user" };
      // §5.1: 지지 세트가 없을 때만 자동 3-2-1, 있으면 유지(KEPT)
      this.applyAutoSupport(c);
      c.version += 1;
      return { status: 200, body: this.caseOut(c) };
    }
    if (sub.startsWith("preview") && method === "GET") {
      const sup = this.supportSets.find((s) => s.id === c.current_support_set_id);
      return {
        status: 200,
        body: makePreview(c.tstar?.frame_index ?? null, sup ? sup.node_ids.map((n, k) => ({ node_id: n, dof: sup.dofs[k] })) : []),
      };
    }
    if (sub === "support-sets/suggest" && method === "POST") {
      const ids = [CORNER_IDS[0], CORNER_IDS[1], CORNER_IDS[3]];
      const sa = this.autoSupport(c);
      return { status: 200, body: { node_ids: ids, dofs: ["123", "23", "3"], coords: ids.map(toXYZ), plane: PLANE, corners: CORNER_IDS, status: sa.status, problems: sa.problems ?? [] } };
    }
    if (sub === "support-sets" && method === "GET")
      return {
        status: 200,
        body: this.supportSets.filter((s) => s.case_id === c.id).map((s) => ({ ...s, is_current: s.id === c.current_support_set_id })),
      };
    if (sub === "support-sets" && method === "POST") {
      const ids = (b.node_ids as number[]) ?? [];
      const bad = ids.filter((x) => !Number.isInteger(x) || x < 1 || x > N_NODES);
      if (ids.length !== 3) return err(422, "INVALID_PARAMS", "node_ids 는 3개입니다");
      if (bad.length) return err(422, "NODE_NOT_IN_PART", `대상 파트에 없는 노드: ${bad}`, { node_ids: bad });
      if (new Set(ids).size < 3) return err(422, "INVALID_PARAMS", "세 노드가 서로 달라야 합니다.");
      // §5.1 수동 지정도 같은 품질 검사(목: 노드 ID 범위가 좁으면 '너무 가까움')
      if (Math.max(...ids) - Math.min(...ids) < MANUAL_MIN_SPREAD)
        return err(422, "SUPPORT_CHECK_FAILED", "지정한 지지 노드가 품질 검사를 통과하지 못했습니다", {
          problems: [{ code: "SUPPORT_TOO_CLOSE", message: "지지 두 점이 너무 가깝습니다(거리 0.02·대각선 < 0.15)", value: 0.02, limit: 0.15 }],
        });
      const auto = [CORNER_IDS[0], CORNER_IDS[1], CORNER_IDS[3]];
      const ss: SupportSetOut = {
        id: this.id("ss"),
        case_id: c.id,
        node_ids: ids,
        dofs: ["123", "23", "3"],
        source: [...ids].sort().join() === [...auto].sort().join() ? "auto" : "user",
        plane: PLANE,
        created_by: this.me.user_id,
        created_at: this.now(),
        is_current: true,
      };
      this.supportSets.push(ss);
      c.current_support_set_id = ss.id;
      if (c.tstar) c.tstar = { ...c.tstar, support_auto: { status: "MANUAL", checks: { area_ratio: 0.55, min_dist_rel: 0.42, cond_ratio: 0.08 }, rule_version: 1 } };
      c.version += 1;
      return { status: 201, body: ss };
    }
    if (sub === "esl-runs" && method === "GET")
      return { status: 200, body: this.runs.filter((x) => x.case_id === c.id).reverse().map((x) => this.runOut(x)) };
    if (sub === "validations/sources" && method === "GET") {
      if (this.valSourcesMode === "old") return err(404, "NOT_FOUND", "Not Found");
      const mode = this.valSourcesMode;
      const vs = this.validations.filter((v) => v.case_id === c.id).reverse();
      return { status: 200, body: { case_id: c.id, items: vs.map((v, i) => ({ validation_id: v.id, rows: valSourceRows(this.validationOut(v), mode, i === 0, this.jigRows, this.jigSpringOk) })) } };
    }
    if (sub === "validations" && method === "GET")
      return { status: 200, body: this.validations.filter((v) => v.case_id === c.id).reverse().map((v) => this.validationOut(v)) };
    if (sub === "artifacts" && method === "GET") return { status: 200, body: this.artifacts[c.id] ?? [] };
    if (sub === "jobs" && method === "GET")
      return { status: 200, body: this.jobs.filter((j) => j.case_id === c.id).reverse().map((j) => ({ ...j, steps: null })) };
    if (sub === "jobs" && method === "POST") {
      const jt = b.job_type as JobType;
      if (!STEPS[jt]) return err(422, "INVALID_PARAMS", "요청 값이 올바르지 않습니다");
      if (this.jobs.some((j) => j.case_id === c.id && j.job_type === jt && ACTIVE.includes(j.state)))
        return err(409, "CASE_JOB_BUSY", "같은 Case 에서 같은 종류의 작업이 대기 중이거나 실행 중입니다");
      const missing: string[] = [];
      if (jt === "ESL_SOLVE") {
        if (!c.extract_summary) missing.push("extract");
        if (!c.tstar) missing.push("tstar");
        if (!c.current_support_set_id) missing.push("support_set");
        // §5.3 MR-D-4: 자동 지지 BLOCKED 면 support_blocked 를 함께
        if (!c.current_support_set_id && c.tstar?.support_auto?.status === "BLOCKED")
          return err(409, "PREREQUISITE_MISSING", "앞 단계가 필요합니다", { missing, support_blocked: true });
      }
      if (jt === "VALIDATE" || jt === "EXPORT") {
        const run = this.currentRun(c);
        if (!run || (b.params as Record<string, unknown>)?.esl_run_id !== run.id) missing.push("esl_run");
        else if (jt === "VALIDATE" && run.inputs !== this.inputsKey(c)) missing.push("fresh_esl_run");
      }
      if (missing.length) return err(409, "PREREQUISITE_MISSING", "앞 단계가 필요합니다", { missing });
      return { status: 201, body: this.newJob(c, jt, (b.params as Record<string, unknown>) ?? {}) };
    }
    return err(404, "NOT_FOUND", `목 서버에 없는 경로: ${method} /cases/${c.id}/${sub}`);
  }


  // ---------------------------------------------------------------- v0.13.0 일괄 실행(esl_run_all.md §3~§8)
  private runAllRows(caseId: string) {
    return this.runAlls.filter((x) => x.case_id === caseId).sort((a, b) => (a.created_at < b.created_at ? 1 : a.created_at > b.created_at ? -1 : b.id.localeCompare(a.id, "en", { numeric: true })));
  }

  /** §8 RunAllOut 파생 키(can_resume·superseded·cur_job_state) */
  private runAllOut(r: RunAllOut): RunAllOut {
    const rows = this.runAllRows(r.case_id);
    const later = rows.some((x) => x.id !== r.id && x.status === "RUNNING");
    const mine = new Set(r.job_ids.map((x) => x.job_id));
    const superseded =
      r.status !== "RUNNING" && !!r.finished_at && this.jobs.some((j) => j.case_id === r.case_id && [1, 4, 5].includes(j.stage) && !j.params?.origin && !mine.has(j.id) && j.created_at > r.finished_at!);
    const cj = r.cur_job_id ? this.jobs.find((j) => j.id === r.cur_job_id) : undefined;
    // 백엔드와 같게: cur_job_state = cur_job_id 작업의 현재 상태(종료 행도 마지막 작업 상태 그대로)
    return { ...r, can_resume: r.status === "STOPPED" && !later, superseded, cur_job_state: cj?.state ?? null };
  }

  latestRunAll(caseId: string): RunAllOut | null {
    const r = this.runAllRows(caseId)[0];
    return r ? this.runAllOut(r) : null;
  }

  private runAllStart(c: CaseOut, from: StepKey | null): MockResponse {
    if (c.status === "ARCHIVED") return err(409, "CASE_ARCHIVED", "보관된 Case 입니다");
    if (this.runAlls.some((x) => x.case_id === c.id && x.status === "RUNNING")) return err(409, "RUN_ALL_ACTIVE", "이미 일괄 실행 중입니다");
    const f = from ?? "input";
    const ss = this.stepStatus(c);
    const missing = RA_STEPS.slice(0, RA_STEPS.indexOf(f)).filter((k) => ss[k].state !== "done");
    if (missing.length) return err(409, "PREREQUISITE_MISSING", "앞 단계가 필요합니다", { missing });
    // 백엔드와 같게: 최신 행이 STOPPED 이면 이어서 실행(resumed_from_id) — from 지정 여부와 무관
    const last = this.runAllRows(c.id)[0];
    const prev = last?.status === "STOPPED" ? last : undefined;
    const t = this.now();
    const run: RunAllOut = {
      id: this.id("ra"),
      case_id: c.id,
      from_step: f,
      status: "RUNNING",
      cur_step: null,
      cur_job_id: null,
      cur_job_state: null,
      stop_step: null,
      stop_code: null,
      stop_reason: null,
      verdict: null,
      job_ids: [],
      skipped: [],
      resumed_from_id: prev ? prev.id : null,
      created_by: this.me.user_id,
      created_by_name: this.me.display_name,
      canceled_by: null,
      created_at: t,
      finished_at: null,
      can_resume: false,
      superseded: false,
    };
    this.runAlls.push(run);
    this.runAllEvaluate(c, run, f);
    return { status: 201, body: this.runAllOut(run) };
  }

  private runAllStop(run: RunAllOut, step: StepKey, code: string, message: string, detail: Record<string, unknown> = {}) {
    run.status = "STOPPED";
    run.stop_step = step;
    run.stop_code = code;
    run.stop_reason = { message, detail };
    // 백엔드(repo.finish)는 cur_step·cur_job_id 를 그대로 둔다
    run.finished_at = this.now();
  }

  private runAllWait(run: RunAllOut, step: StepKey, j: JobOut, adopted: boolean) {
    run.cur_step = step;
    run.cur_job_id = j.id;
    run.job_ids = [...run.job_ids, { step, job_id: j.id, adopted }];
    if (!adopted) j.run_all_id = run.id;
  }

  /** §4 평가: Skip·ConfirmTstar 는 계속, Create·Adopt·Stop·Done 에서 끝 */
  private runAllEvaluate(c: CaseOut, run: RunAllOut, start: StepKey) {
    if (c.status === "ARCHIVED") return this.runAllStop(run, start, "CASE_ARCHIVED", stopCodeText("CASE_ARCHIVED"));
    const JT: Record<StepKey, JobType | null> = { input: "CASE_EXTRACT", tstar: null, esl: "ESL_SOLVE", validate: "VALIDATE" };
    for (const k of RA_STEPS.slice(RA_STEPS.indexOf(start))) {
      const st = this.stepStatus(c)[k];
      if (k === "tstar") {
        if (st.state === "done") {
          run.skipped = [...run.skipped, { step: k, state: "done" }];
          continue;
        }
        if (st.state === "failed" && st.reason?.code === "SUPPORT_AUTO_BLOCKED")
          return this.runAllStop(run, k, "SUPPORT_AUTO_BLOCKED", stopCodeText("SUPPORT_AUTO_BLOCKED"), { problems: c.tstar?.support_auto?.problems ?? [] });
        if (st.state === "none" && st.reason?.code === "TSTAR_NOT_CONFIRMED") {
          if (this.tstarAdjusted.has(c.id)) return this.runAllStop(run, k, "TSTAR_REVIEW_REQUIRED", stopCodeText("TSTAR_REVIEW_REQUIRED"), { reasons: [{ code: "TSTAR_ADJUSTED", message: "1순위 시점이 변위 추출 프레임에 없어 다른 후보로 바뀌었습니다" }] });
          // 자동 확정(put_tstar 와 같은 저장): source auto + confirmed.by run_all
          c.tstar = { ...c.tstar!, source: "auto", confirmed: { by: "run_all", run_all_id: run.id, user_id: run.created_by } };
          this.applyAutoSupport(c);
          c.version += 1;
          if (!c.current_support_set_id)
            return this.runAllStop(run, k, "SUPPORT_AUTO_BLOCKED", stopCodeText("SUPPORT_AUTO_BLOCKED"), { problems: c.tstar.support_auto?.problems ?? [] });
          run.cur_step = k;
          run.skipped = [...run.skipped, { step: k, state: "auto_confirmed", metric: c.tstar.metric, frame_index: c.tstar.frame_index, support: c.tstar.support_auto?.status ?? null }];
          continue;
        }
        return this.runAllStop(run, k, "PREREQUISITE_MISSING", stopCodeText("PREREQUISITE_MISSING"), { missing: ["extract"] });
      }
      const active = this.jobs.find((j) => j.case_id === c.id && j.job_type === JT[k] && ACTIVE.includes(j.state) && !j.params?.origin);
      if (active) return this.runAllWait(run, k, active, true);
      if (st.state === "done") {
        if (k !== "validate") {
          run.skipped = [...run.skipped, { step: k, state: "done" }];
          continue;
        }
        const v = this.validations.find((x) => x.id === this.currentRun(c)?.latest_validation_id);
        run.verdict = v?.verdict ?? null;
        if (v?.verdict === "FAIL")
          return this.runAllStop(run, k, "VALIDATION_FAIL", stopCodeText("VALIDATION_FAIL"), { verdict: "FAIL", validation_id: v.id, fail_reasons: v.fail_reasons });
        if (v?.verdict === "UNDETERMINED")
          return this.runAllStop(run, k, "VALIDATION_UNDETERMINED", `검증 판정 불가 — ${v.undetermined_reason ?? ""}`, { verdict: "UNDETERMINED", validation_id: v.id, undetermined_reason: v.undetermined_reason });
        run.status = "DONE";
        run.verdict = v?.verdict === "CONDITIONAL" ? "CONDITIONAL" : "PASS";
        run.cur_step = k;
        run.stop_reason = { message: `④ 검증 ${run.verdict === "CONDITIONAL" ? "조건부 PASS" : "PASS"} — 라이브러리 등록은 ④에서`, detail: { verdict: run.verdict, validation_id: v?.id ?? null } };
        run.finished_at = this.now();
        return;
      }
      const params: Record<string, unknown> = k === "esl" ? { frame_index: c.tstar?.frame_index, support_set_id: c.current_support_set_id } : k === "validate" ? { esl_run_id: c.current_esl_run_id } : {};
      const r = this.caseSub(c, "POST", "jobs", { job_type: JT[k], params }, new URLSearchParams(), true);
      if (r.status >= 400) {
        const d = (r.body as { detail: Record<string, unknown> }).detail;
        const code = d.support_blocked ? "SUPPORT_AUTO_BLOCKED" : "PREREQUISITE_MISSING";
        return this.runAllStop(run, k, code, `${stopCodeText(code)}: ${String(d.message ?? "")}`, { missing: d.missing ?? [], code: d.code });
      }
      return this.runAllWait(run, k, r.body as JobOut, false);
    }
  }

  /** §5 on_job_end */
  private runAllOnJobEnd(j: JobOut) {
    const run = this.runAlls.find((x) => x.status === "RUNNING" && x.cur_job_id === j.id);
    if (!run) return;
    const c = this.findCase(run.case_id)!;
    const step = run.cur_step!;
    if (j.state === "SUCCEEDED") {
      const next = RA_STEPS[RA_STEPS.indexOf(step) + (step === "validate" ? 0 : 1)];
      return this.runAllEvaluate(c, run, next);
    }
    if (j.state === "CANCELED") {
      run.status = "CANCELED";
      run.stop_step = step;
      run.stop_code = "JOB_CANCELED";
      run.stop_reason = { message: stopCodeText("JOB_CANCELED"), detail: { job_id: j.id, job_type: j.job_type } };
      run.finished_at = this.now();
      return;
    }
    const code = j.state === "INTERRUPTED" ? "STEP_INTERRUPTED" : "STEP_FAILED";
    const msg = code === "STEP_FAILED" ? `${runAllStepTitle(step)} 작업 실패: ${j.failure_code ?? ""} ${j.failure_message ?? ""}`.trim() : stopCodeText(code);
    this.runAllStop(run, step, code, msg, { job_id: j.id, job_type: j.job_type, failure_code: j.failure_code, failure_message: j.failure_message });
  }

  private runAllCancel(c: CaseOut): MockResponse {
    const run = this.runAlls.find((x) => x.case_id === c.id && x.status === "RUNNING");
    if (!run) return err(409, "RUN_ALL_NOT_RUNNING", "진행 중인 일괄 실행이 없습니다");
    run.status = "CANCELED";
    run.canceled_by = this.me.user_id;
    run.stop_step = run.cur_step;
    run.stop_code = "RUN_ALL_CANCELED";
    run.stop_reason = { message: stopCodeText("RUN_ALL_CANCELED"), detail: {} };
    run.finished_at = this.now();
    const j = this.jobs.find((x) => x.id === run.cur_job_id);
    // 체인이 만든 작업만 취소(입양 작업은 놓아 둠)
    if (j && j.run_all_id === run.id && ACTIVE.includes(j.state)) {
      j.cancel_requested = true;
      this.complete(j, "CANCELED");
    }
    return { status: 200, body: this.runAllOut(run) };
  }

  /** 시연·시험용: 진행 중 체인의 현재 작업을 실패시킨다 */
  failRunAllJob(caseId: string, code = "CORE_FAILED", message = "코어 오류(목)") {
    const run = this.runAlls.find((x) => x.case_id === caseId && x.status === "RUNNING");
    const j = run && this.jobs.find((x) => x.id === run.cur_job_id);
    if (!j) return;
    j.failure_code = code;
    j.failure_message = message;
    this.complete(j, "FAILED");
  }

  /** 작업 1단계 진행 */
  tick() {
    for (const lane of ["SLOT", "LIGHT", "XFER"] as const) {
      // §6: SLOT 레인은 slots 개까지 동시 실행(같은 Case 는 직렬), LIGHT 는 1개, XFER 는 xfer_lanes 개(v0.11.0)
      const cap = lane === "SLOT" ? Math.max(1, this.slots) : lane === "XFER" ? XFER_LANES : 1;
      const running = this.jobs.filter((j) => j.lane === lane && j.state === "RUNNING");
      for (const j of running) this.advance(j);
      const busyCases = new Set(this.jobs.filter((j) => j.state === "RUNNING" && j.case_id).map((j) => j.case_id));
      let n = this.jobs.filter((j) => j.lane === lane && j.state === "RUNNING").length;
      for (const next of this.jobs.filter((j) => j.lane === lane && j.state === "QUEUED")) {
        if (n >= cap) break;
        if (next.case_id && busyCases.has(next.case_id)) continue;
        next.state = "RUNNING";
        next.started_at = this.now();
        // resume_from_step(재시도·검증 낙하 잡 ID 연결) = 앞 단계가 이미 SUCCEEDED → 첫 PENDING 단계부터
        const first = next.steps!.find((x) => x.state === "PENDING") ?? next.steps![0];
        next.current_step_no = first.step_no;
        first.state = "RUNNING";
        this.logs[next.id].push(`작업 시작 — step ${first.step_no} ${first.step_key}`);
        if (next.case_id) busyCases.add(next.case_id);
        n += 1;
      }
    }
    this.queuePositions();
  }

  private advance(j: JobOut) {
    const steps = j.steps!;
    const step = steps.find((s) => s.state === "RUNNING");
    if (!step) return;
    if (j.job_type === "SCX_FETCH" || j.job_type === "VERIFY_DROP" || j.job_type === "VERIFY_POST") {
      const r = j.job_type === "SCX_FETCH" ? this.scx.advance(j, step) : this.verify.advance(j, step);
      if (r !== "step_done") return;
      step.state = "SUCCEEDED";
      step.exit_code = 0;
      const nx = steps.find((s) => s.state === "PENDING");
      if (nx) {
        nx.state = "RUNNING";
        j.current_step_no = nx.step_no;
        this.logs[j.id].push(`step ${nx.step_no} ${nx.step_key} 시작`);
        return;
      }
      return this.complete(j, "SUCCEEDED");
    }
    if (this.failJobTypes.has(j.job_type)) {
      step.state = "FAILED";
      step.failure_code = j.failure_code = "CORE_FAILED";
      step.failure_message = j.failure_message = `${step.step_key} 코어 오류(목)`;
      return this.complete(j, "FAILED");
    }
    step.progress_pct = Math.min(100, (step.progress_pct ?? 0) + (step.step_key === "H3D_EXTRACT" ? 25 : 50));
    if (step.step_key === "H3D_EXTRACT") {
      const pass = Math.min(3, Math.ceil(step.progress_pct / 34));
      this.logs[j.id].push(`  [hw] esl_h3d_extract.tcl pass ${pass}/3 ${["메시·파트", "변위 프레임", "변형률 이력"][pass - 1]} — ${step.progress_pct}%`);
    } else this.logs[j.id].push(`  ${step.step_key}: ${step.progress_pct}%`);
    j.progress_pct = Math.round(((steps.filter((s) => s.state === "SUCCEEDED").length + step.progress_pct / 100) / steps.length) * 100);
    if (step.progress_pct < 100) return;
    step.state = "SUCCEEDED";
    step.exit_code = 0;
    const nxt = steps.find((s) => s.state === "PENDING");
    if (nxt) {
      nxt.state = "RUNNING";
      j.current_step_no = nxt.step_no;
      this.logs[j.id].push(`step ${nxt.step_no} ${nxt.step_key} 시작`);
      return;
    }
    this.complete(j, "SUCCEEDED");
  }

  private complete(j: JobOut, state: JobState) {
    this.completeInner(j, state);
    // v0.13.0 RA-D-2: 종료 전이 훅 — 이 작업을 기다리는 RUNNING 체인을 진행
    this.runAllOnJobEnd(j);
  }

  private completeInner(j: JobOut, state: JobState) {
    j.state = state;
    j.finished_at = this.now();
    this.logs[j.id].push(`작업 종료: ${state}`);
    if (state !== "SUCCEEDED") return;
    if (j.job_type === "VERIFY_DROP" || j.job_type === "VERIFY_POST") return this.verify.finished(j);
    if (j.job_type === "LIB_ANALYZE") {
      const a = this.analyses.find((x) => x.job_id === j.id);
      if (a) this.finishAnalysis(a);
      return;
    }
    if (j.job_type === "LIB_COMPARE") {
      const c = this.comparisons.find((x) => x.job_id === j.id);
      if (c) this.finishComparison(c);
      return;
    }
    if (j.job_type === "EXPORT" && j.params?.origin === "library") return this.finishLibraryExport(j);
    if (j.job_type === "VALIDATE" && j.params?.origin === "library_revalidate") return this.finishRevalidate(j);
    const c = j.case_id ? this.findCase(j.case_id) : undefined;
    if (!c) return;
    if (j.job_type === "CASE_EXTRACT") this.finishExtract(c);
    if (j.job_type === "ESL_SOLVE") {
      const run: Run = {
        ...makeEslRun(this.id("run"), c.id, c.current_support_set_id!, c.tstar!.frame_index, c.tstar!.time, c.tstar!.metric),
        inputs: this.inputsKey(c),
      };
      run.job_id = j.id;
      this.runs.push(run);
      c.current_esl_run_id = run.id;
      this.artifacts[c.id] = [];
    }
    if (j.job_type === "VALIDATE") {
      const run = this.currentRun(c)!;
      const v0 = { ...makeValidation(this.id("val"), run.id, c.id), job_id: j.id };
      const vk = this.validationVariant.get(c.id);
      const v = vk ? variantValidation(v0, vk) : v0;
      this.validations.push(v);
      run.latest_validation_id = v.id;
    }
    if (j.job_type === "EXPORT") {
      this.artifacts[c.id] = this.makeArtifacts(c, j.id, (j.params.targets as ExportTarget[]) ?? []);
    }
    // 백엔드: 추출·ESL 등록만 cases 를 갱신(version+1). 검증·내보내기는 Case 를 바꾸지 않는다.
    if (j.job_type === "CASE_EXTRACT" || j.job_type === "ESL_SOLVE") c.version += 1;
  }

  // ---------------------------------------------------------------- v0.10.0 라이브러리 다중 내보내기(§6)·재검증(§7.3)
  private libraryExports(method: string, path: string, query: URLSearchParams, b: Record<string, unknown>): MockResponse {
    let r: RegExpMatchArray | null;
    if (path === "/library/exports" && method === "POST") {
      const pid = String(b.project_id ?? "");
      if (!this.canRun(pid)) return err(403, "FORBIDDEN", "이 프로젝트에서 실행 권한이 없습니다.");
      const ids = Array.isArray(b.entry_ids) ? (b.entry_ids as string[]) : [];
      const targets = Array.isArray(b.targets) ? (b.targets as ExportTarget[]) : [];
      const opts = (b.options ?? { id_offset: "auto" }) as ExportOptions;
      if (!ids.length || new Set(ids).size !== ids.length || !targets.length || targets.some((t) => !["radioss_inc", "fem", "csv"].includes(t)))
        return err(422, "INVALID_PARAMS", "요청 값이 올바르지 않습니다");
      if (opts.id_offset !== "auto" && !(Number.isInteger(opts.id_offset) && (opts.id_offset as number) >= 0)) return err(422, "INVALID_PARAMS", "id_offset 은 auto 또는 0 이상 정수입니다");
      if (ids.length > this.exportMax) return err(422, "TOO_MANY_ENTRIES", `최대 ${this.exportMax}개`, { max: this.exportMax });
      const es = ids.map((id) => this.entries.find((e) => e.id === id && e.project_id === pid && e.status === "ACTIVE"));
      const missing = ids.filter((_, k) => !es[k]);
      if (missing.length) return err(422, "ENTRY_NOT_FOUND", "라이브러리 항목을 찾을 수 없습니다", { entry_ids: missing });
      const caseIds = [...new Set(es.map((e) => e!.case_id))];
      const busy = caseIds.filter((cid) => this.jobs.some((j) => j.case_id === cid && j.job_type === "EXPORT" && ACTIVE.includes(j.state)));
      if (busy.length) return err(409, "CASE_JOB_BUSY", "같은 Case 에 진행 중인 내보내기가 있습니다", { case_ids: busy });
      const batchId = this.id("bx");
      const items: ExportBatchItem[] = es.map((e, k) => ({
        entry_id: e!.id,
        label: `${String(k + 1).padStart(2, "0")}_${(e!.model.name ?? "model").replace(/[^A-Za-z0-9_-]/g, "")}_${e!.scene.drop_type ?? ""}${e!.scene.orient ?? ""}_${e!.id.slice(0, 8)}`,
        case_id: e!.case_id,
        legacy: !this.entryOut(e!).eligible,
        state: "PENDING",
        files: [],
        id_range: null,
        warnings: [],
        error: null,
      }));
      const jobIds = caseIds.map((cid) => {
        const its = items.filter((it) => it.case_id === cid);
        const j = this.newJob({ id: cid, project_id: pid }, "EXPORT", { origin: "library", batch_id: batchId, targets, options: opts, items: its.map((it) => ({ entry_id: it.entry_id, label: it.label })) });
        return j.id;
      });
      const batch: ExportBatchOut = {
        batch_id: batchId,
        project_id: pid,
        created_by: this.me.user_id,
        created_by_name: this.me.display_name,
        created_at: this.now(),
        targets,
        options: { id_policy: "per_model_sequential", ...opts },
        state: "QUEUED",
        jobs: [],
        items,
        bundle: { ready: false, bytes: null },
      };
      this.exportBatches.unshift({ batch, jobIds });
      return { status: 202, body: this.batchOut(batch.batch_id)! };
    }
    if (path === "/library/exports" && method === "GET") {
      const pid = query.get("project_id");
      const lim = Math.min(100, Number(query.get("limit") ?? 20) || 20);
      return {
        status: 200,
        body: this.exportBatches
          .filter((x) => !pid || x.batch.project_id === pid)
          .slice(0, lim)
          .map((x) => {
            const o = this.batchOut(x.batch.batch_id)!;
            // 서버 ExportBatchSummary 모양 그대로
            const row: ExportBatchSummary = { batch_id: o.batch_id, project_id: o.project_id, created_by: o.created_by, created_by_name: o.created_by_name, created_at: o.created_at, state: o.state, targets: o.targets, n_items: o.items.length, job_ids: x.jobIds };
            return row;
          }),
      };
    }
    if ((r = path.match(/^\/library\/exports\/([^/]+)(\/bundle)?$/)) && method === "GET") {
      const o = this.batchOut(r[1]);
      if (!o) return err(404, "EXPORT_NOT_FOUND", "내보내기를 찾을 수 없습니다");
      if (!r[2]) return { status: 200, body: o };
      if (o.state === "QUEUED" || o.state === "RUNNING") return err(409, "EXPORT_NOT_READY", "내보내기가 아직 진행 중입니다");
      if (!o.items.some((it) => it.state === "DONE")) return err(409, "EXPORT_FAILED", "성공한 항목이 없습니다");
      return { status: 200, body: "mock zip\n" };
    }
    return err(404, "NOT_FOUND", `목 서버에 없는 경로: ${method} ${path}`);
  }

  /** 묶음 상태 = 작업 상태에서 계산(§6.1) */
  private batchOut(batchId: string): ExportBatchOut | null {
    const rec = this.exportBatches.find((x) => x.batch.batch_id === batchId);
    if (!rec) return null;
    const js = rec.jobIds.map((id) => this.jobs.find((j) => j.id === id)!).filter(Boolean);
    const b = rec.batch;
    const done = b.items.filter((it) => it.state === "DONE").length;
    const allEnd = js.every((j) => TERMINAL.includes(j.state));
    let state: ExportBatchState = js.some((j) => j.state === "RUNNING") ? "RUNNING" : js.every((j) => j.state === "QUEUED") ? "QUEUED" : "RUNNING";
    if (allEnd) state = js.some((j) => j.state === "CANCELED") ? "CANCELED" : done === b.items.length ? "SUCCEEDED" : done > 0 ? "PARTIAL" : "FAILED";
    return {
      ...b,
      state,
      jobs: js.map((j) => ({ job_id: j.id, case_id: j.case_id!, state: j.state, progress_pct: j.progress_pct, failure_code: j.failure_code, failure_message: j.failure_message })),
      bundle: { ready: allEnd && done > 0, bytes: allEnd && done > 0 ? 1_204_331 * done : null },
    };
  }

  /** EXPORT(library) 완료: 항목 DONE + 파일·ID 범위(같은 모델은 이어서 — per_model_sequential). failExportEntries 에 든 항목은 실패 */
  failExportEntries = new Set<string>();
  private finishLibraryExport(j: JobOut) {
    const rec = this.exportBatches.find((x) => x.jobIds.includes(j.id));
    if (!rec) return;
    const names: Record<ExportTarget, string[]> = { radioss_inc: ["esl_cload.inc", "esl_bcs.inc"], fem: ["esl_force.fem"], csv: ["f_eq.csv", "u_rel.csv", "supports_321.csv"] };
    const nextId: Record<string, number> = {};
    for (const it of rec.batch.items) {
      if (it.case_id !== j.case_id) continue;
      if (this.failExportEntries.has(it.entry_id)) {
        it.state = "FAILED";
        it.error = { code: "ENTRY_FILES_MISSING", message: "항목 파일(raw.npz)이 없습니다" };
        continue;
      }
      const e = this.entries.find((x) => x.id === it.entry_id);
      const topo = e?.topo_sha256 ?? it.entry_id;
      const off = rec.batch.options.id_offset === "auto" ? 9_000_000 : (rec.batch.options.id_offset as number);
      // 같은 모델(topo)은 앞 항목 끝 ID 다음부터(다른 Case 작업의 결과 포함)
      const prev = rec.batch.items.filter((x) => x.state === "DONE" && x.id_range && this.entries.find((y) => y.id === x.entry_id)?.topo_sha256 === topo);
      const start = nextId[topo] ?? prev.reduce((m, x) => Math.max(m, x.id_range![1] + 1), off);
      const end = start + 1233;
      nextId[topo] = end + 1;
      it.state = "DONE";
      it.id_range = [start, end];
      it.files = rec.batch.targets.flatMap((t) => names[t]).map((n, k) => ({ rel: `${it.label}/${n}`, size: 1000 * (k + 3) }));
      if (rec.batch.targets.includes("csv")) it.warnings = ["u_total 은 Case 결과 zip 참고"];
    }
  }

  /** §7.3 POST /library/entries/{id}/revalidate */
  private revalidate(eid: string): MockResponse {
    const e = this.entries.find((x) => x.id === eid);
    if (!e) return err(404, "ENTRY_NOT_FOUND", "라이브러리 항목을 찾을 수 없습니다.");
    if (!this.canRun(e.project_id)) return err(403, "FORBIDDEN", "이 프로젝트에서 실행 권한이 없습니다.");
    if (e.status === "RETIRED") return err(409, "ENTRY_RETIRED", "이미 폐기된 항목입니다");
    if (this.entryOut(e).eligible) return err(409, "ENTRY_NOT_LEGACY", "이미 현재 기준 PASS 항목입니다");
    if (e.revalidate_block) return err(409, e.revalidate_block.code, e.revalidate_block.message, { reason: e.revalidate_block.reason });
    if (this.jobs.some((j) => j.case_id === e.case_id && j.job_type === "VALIDATE" && ACTIVE.includes(j.state))) return err(409, "CASE_JOB_BUSY", "같은 Case 에서 검증이 진행 중입니다");
    const j = this.newJob({ id: e.case_id, project_id: e.project_id }, "VALIDATE", { esl_run_id: e.esl_run_id, origin: "library_revalidate", entry_id: e.id });
    return { status: 201, body: j };
  }

  /** 재검증 완료(§7.4): 당시 FAIL 이던 항목은 다시 FAIL(KEPT_LEGACY), 그 외는 PASS 로 전환(PROMOTED) */
  private finishRevalidate(j: JobOut) {
    const e = this.entries.find((x) => x.id === j.params.entry_id);
    if (!e || e.status !== "ACTIVE") {
      j.result = { revalidate: { outcome: "ENTRY_CHANGED" } };
      return;
    }
    if (e.quality.verdict === "FAIL") {
      j.result = { revalidate: { outcome: "KEPT_LEGACY", status: "FAIL", fail_reasons: e.quality.fail_reasons ?? [] } };
      return;
    }
    const from = { from_validation_id: e.validation_id ?? null, from_status: entryStatus(e.quality), job_id: j.id, at: this.now(), by: this.me.user_id, by_name: this.me.display_name };
    e.quality = { ...e.quality, verdict: "PASS", status: "PASS", scheme: "disp_primary/1", fail_reasons: [], undetermined_reason: null, confirmed_fail: null, confirmed_undetermined: null, revalidated: from };
    e.validation_id = this.id("val");
    e.force_reason = null;
    e.version += 1;
    j.result = { revalidate: { outcome: "PROMOTED", status: "PASS" } };
  }

  /** 시연·시험용(§6): h3d 입력 Case 를 만들고 ① 추출을 걸어 서버 추출(H3D_EXTRACT) 진행 중으로 둔다. 다른 Case 계산도 하나
   *  같이 돌려 대기열에 동시 실행(slots)이 보이게 한다. 반환 = Case id */
  demoH3dExtract(): string {
    const r = this.handle("POST", "/cases", new URLSearchParams(), {
      project_id: "p-body",
      folder_name: "QN80H_rear40",
      title: "QN80H 후방 40kph(h3d)",
      rad_path: "E:\\VD_SIMULATION_WEB\\esl-input\\kim\\20261020-00001_QN80H_rear40\\rad\\QN80H_rear40_0000.rad",
      h3d_path: "E:\\VD_SIMULATION_WEB\\esl-input\\kim\\20261020-00001_QN80H_rear40\\h3d\\QN80H_rear40.h3d",
      part_title: "chassis_rear",
    });
    const c = r.body as CaseOut;
    this.handle("POST", `/cases/${c.id}/jobs`, new URLSearchParams(), { job_type: "CASE_EXTRACT", params: {} });
    this.handle("POST", "/cases/c-new/jobs", new URLSearchParams(), { job_type: "CASE_EXTRACT", params: {} });
    this.tick();
    this.tick();
    return c.id;
  }

  /** 테스트용: 작업 끝까지 진행 */
  drain() {
    for (let k = 0; k < 100 && this.jobs.some((j) => ACTIVE.includes(j.state)); k++) this.tick();
  }
}

export function createMockFetch(server: MockServer, real?: typeof fetch): typeof fetch {
  return async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url, "http://mock.local");
    if (!url.pathname.startsWith("/esl/api")) {
      if (real) return real(input, init);
      return new Response("not found", { status: 404 });
    }
    const method = (init?.method ?? "GET").toUpperCase();
    if (method !== "GET") {
      const h = new Headers(init?.headers);
      if (h.get("X-ESL-Request") !== "1")
        return new Response(JSON.stringify({ detail: { code: "CSRF_HEADER_REQUIRED", message: "요청 헤더가 없습니다." } }), { status: 403 });
    }
    if (server.p3.shouldHang(method, url.pathname.replace(/^\/esl\/api/, ""))) {
      // 응답이 오지 않는 PUT. AbortController 로 멈추면 실제 fetch 처럼 AbortError
      await new Promise((_, rej) => init?.signal?.addEventListener("abort", () => rej(new DOMException("aborted", "AbortError"))));
    }
    if (method === "PUT" && server.p3.putDelayMs) await new Promise((r) => setTimeout(r, server.p3.putDelayMs));
    if (method === "PUT") server.p3.chunkShas.push(new Headers(init?.headers).get("X-Chunk-Sha256"));
    const bin = /^\/esl\/api\/esl-runs\/[^/]+\/view3d\/(part\.glb|values\.bin|recon\.bin)$/.exec(url.pathname);
    if (bin && method === "GET") {
      if (server.view3dMode !== "ok") return new Response(JSON.stringify({ detail: { code: "VIEW3D_STALE", message: "3D 자료가 바뀌었습니다. 다시 불러오세요." } }), { status: 409 });
      const v = mockView3d();
      return new Response(bin[1] === "part.glb" ? v.glb : bin[1] === "recon.bin" ? v.reconBin : v.values, { status: 200, headers: { "Content-Type": bin[1] === "part.glb" ? "model/gltf-binary" : "application/octet-stream" } });
    }
    // v0.9.0 비드 DOE 3D 비교 파일(목: 같은 메시·값)
    const dbin = /^\/esl\/api\/doe\/studies\/[^/]+\/view3d\/[^/]+\/(part\.glb|values\.bin|recon\.bin)$/.exec(url.pathname);
    if (dbin && method === "GET") {
      const v = mockView3d();
      return new Response(dbin[1] === "part.glb" ? v.glb : dbin[1] === "recon.bin" ? v.reconBin : v.values, { status: 200, headers: { "Content-Type": dbin[1] === "part.glb" ? "model/gltf-binary" : "application/octet-stream" } });
    }
    // v0.25.1 씬 묶음 파일: part.glb · e<kk>.bin (did/엔트리 순번으로 값 결정)
    const sbin = /^\/esl\/api\/doe\/studies\/([^/]+)\/view3d-scene\/([^/]+)\/([^/]+)\/(part\.glb|e(\d+)\.bin)$/.exec(url.pathname);
    if (sbin && method === "GET") {
      const v = mockView3d();
      if (sbin[4] === "part.glb") return new Response(v.glb, { status: 200, headers: { "Content-Type": "model/gltf-binary" } });
      const rec = server.doe.recs.find((x) => x.out.id === sbin[1]);
      const eid = rec?.result?.scene_view?.entries[Number(sbin[5])]?.entry_id ?? "e";
      return new Response(sceneBin(decodeURIComponent(sbin[3]), eid), { status: 200, headers: { "Content-Type": "application/octet-stream" } });
    }
    const raw = init?.body;
    const isBuf = raw instanceof ArrayBuffer || ArrayBuffer.isView(raw as ArrayBufferView);
    const isBin = (typeof Blob !== "undefined" && raw instanceof Blob) || isBuf;
    const body = raw && !isBin ? JSON.parse(String(raw)) : undefined;
    const r = server.handle(method, url.pathname, url.searchParams, body, isBin ? (raw instanceof Blob ? raw.size : (raw as ArrayBuffer).byteLength) : 0);
    // v0.15.0 select 바이너리(part.glb·select.bin·basis.bin)
    if (r.body instanceof ArrayBuffer) return new Response(r.body, { status: r.status, headers: { "Content-Type": "application/octet-stream" } });
    if (typeof r.body === "string") {
      // v0.7.0: 목 비드 맵은 SVG(실제 서버는 PNG)
      // v0.9.0: 목 DOE 썸네일·비드 그림도 SVG(실제 서버는 PNG)
      const type = /\/bead-map\.png$|\/doe\/studies\/[^/]+\/(preview\/thumb\/|beads\/)/.test(url.pathname) ? "image/svg+xml" : /\/doe\/studies\/[^/]+\/report$/.test(url.pathname) ? "text/html" : "application/octet-stream";
      return new Response(r.body, { status: r.status, headers: { "Content-Type": type } });
    }
    return new Response(r.body === undefined ? null : JSON.stringify(r.body), {
      status: r.status,
      headers: { "Content-Type": "application/json" },
    });
  };
}
