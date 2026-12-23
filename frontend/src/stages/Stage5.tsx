// ④ 검증(v0.26.0 esl_simple_screens.md §3; 판정 = 변위 지표 4 + MAC, 단계 PASS·조건부 PASS·FAIL):
//   판정 카드(출처 탭·배지·대표 지수·사유 문장·등록/보고서) → 단면 조사(변위 그림 + 단면 그래프) → 검증 이력(접힘).
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/endpoints";
import { history } from "../api/history";
import { PastFrame } from "../components/PastBadge";
import type { ValidationOut } from "../api/types";
import { Card, Empty } from "../components/ui";
import { DispOverlay } from "../components/DispOverlay";
import { KeyIndex } from "../components/KeyIndex";
import { STATUS_LABEL, StatusBadge, statusOf, undeterminedText } from "../components/VerdictStatus";
import { SectionChart, useSectionCtl } from "../components/SectionChart";
import { ReportLink } from "../components/ReportLink";
import { LibraryRegister, REGISTER_LABEL, RegisterReason, useRegistration } from "../components/LibraryRegister";
import { stepPath, stepState } from "../shell/StageStepper";
import { SourceTabs } from "../view3d/SourceTabs";
import { defaultValSource, isLegacySource, isTierScheme, sourceRow, unavailText, valRowOf, valTabItems } from "../view3d/sources";
import { usePolling } from "../lib/usePolling";
import { plainText } from "../lib/plainText";
import { dt } from "../lib/format";
import { StageFrame, type StageProps } from "./StageFrame";
import { blockReason, submitJob, useAction } from "./common";

const UNKNOWN_REASON = "판정 기준을 넘었습니다";
const num = (x: unknown) => (typeof x === "number" && Number.isFinite(x) ? x : undefined);

type Unit = "ratio" | "percent" | "plain";
interface ReasonSpec {
  label: string;
  unit: Unit;
  value: (v: ValidationOut) => number | null | undefined;
  /** PASS 기준 키 · 조건부(FAIL) 기준 키 */
  pass: string;
  cond?: string;
  /** true = 클수록 좋음(MAC) → "미만" */
  min?: boolean;
  /** 조건부일 때 덧붙이는 말 */
  condNote?: string;
  /** true = 부호 있는 값을 크기로 판정 → 값은 부호와 함께, 기준은 "±", 조건부는 "PASS 기준" */
  signed?: boolean;
}
const NOISE: ReasonSpec = { label: "변위 정밀도 잡음", unit: "ratio", value: (v) => v.disp_noise_rel, pass: "disp_noise_rel_max" };
/** 사유 코드 → 문장 재료(코드는 화면에 보이지 않는다). 아래 4줄 = 0.5.7 이전(LEGACY) 검증의 코드 */
const REASONS: Readonly<Record<string, ReasonSpec>> = {
  DISP_RMS: { label: "변위 RMS 오차", unit: "ratio", value: (v) => v.disp_rms_rel, pass: "disp_rms_rel_max", cond: "disp_rms_rel_cond_max" },
  DISP_MAX: { label: "절점별 변위 차이 최댓값", unit: "ratio", value: (v) => v.disp_max_rel, pass: "disp_max_rel_max" },
  MAC: { label: "MAC", unit: "plain", value: (v) => v.mac, pass: "mac_min", cond: "mac_cond_min", min: true },
  UMAX_ERR: { label: "최대 변위 오차", unit: "ratio", value: (v) => v.disp?.umax_err, pass: "umax_err_max", cond: "umax_err_cond_max", signed: true },
  REACTION: { label: "반력", unit: "ratio", value: (v) => v.reaction_rel, pass: "reaction_rel_max", condNote: "받침점 주변 국부 변형 확인" },
  DISP_NOISE: NOISE,
  NOISE_FLOOR: NOISE,
  HOTSPOT_STRAIN: { label: "hotspot 1위 변형률 오차", unit: "ratio", value: (v) => v.hotspots[0]?.rel_err, pass: "hotspot_strain_rel_err_max" },
  FIELD_MAX_ERR: { label: "최대변형률 요소 오차", unit: "percent", value: (v) => (v.field?.max?.err_pct == null ? undefined : Math.abs(v.field.max.err_pct)), pass: "max_err_pct_max" },
  FIELD_P90_ERR: { label: "전 요소 오차 P90", unit: "percent", value: (v) => v.field?.abs_err_pct?.p90, pass: "p90_err_max" },
};

/** 부호 있는 값·± 기준 표기(대표 지수와 같은 소수 1자리). 반올림해 둘이 같아 보이면 자릿수를 늘린다 */
function signedValueText(x: number, crit: number): [string, string] {
  const lim = String(Number((crit * 100).toPrecision(6)));
  let d = 1;
  while (d < 4 && Math.abs(x * 100).toFixed(d) === Number(lim).toFixed(d)) d++;
  return [`${x < 0 ? "−" : "+"}${Math.abs(x * 100).toFixed(d)} %`, `±${lim} %`];
}

/** 값·기준 표기. 반올림해 둘이 같아 보이면 자릿수를 늘린다 */
function valueText(x: number, crit: number, unit: Unit): [string, string] {
  const k = unit === "ratio" ? 100 : 1;
  const tail = unit === "plain" ? "" : " %";
  let d = 3;
  let a = "";
  let b = "";
  for (; d <= 6; d++) {
    a = String(Number((x * k).toPrecision(d)));
    b = String(Number((crit * k).toPrecision(d)));
    if (a !== b) break;
  }
  return [a + tail, b + tail];
}

/** 실패(fail)·조건부(cond) 사유 한 문장 — 값과 넘은 기준을 함께 */
export function reasonText(code: string, v: ValidationOut, level: "fail" | "cond"): string {
  const r = REASONS[code];
  if (!r) return UNKNOWN_REASON;
  const tier = isTierScheme(v.scheme);
  const cr: Record<string, unknown> = { ...(v.field?.criteria ?? {}), ...v.criteria };
  // 반력 주의 문턱이 있는 새 체계: PASS 기준 = 주의 문턱, 조건부 상한 = 허용치
  const warn = tier && code === "REACTION" ? num(cr.reaction_warn_rel) : undefined;
  const passCrit = warn ?? num(cr[r.pass]);
  const condCrit = warn !== undefined ? num(cr[r.pass]) : tier && r.cond ? num(cr[r.cond]) : undefined;
  const crit = level === "fail" ? condCrit ?? passCrit : passCrit;
  const x = r.value(v);
  if (x == null || !Number.isFinite(x) || crit === undefined) return `${r.label} — ${UNKNOWN_REASON}`;
  const [val, lim] = r.signed ? signedValueText(x, crit) : valueText(x, crit, r.unit);
  const note = level === "cond" && r.condNote ? `, ${r.condNote}` : "";
  const basis = r.signed && level === "cond" ? "PASS 기준" : "기준";
  return `${r.label} ${val} — ${basis} ${lim} ${r.min ? "미만" : "초과"}${note}`;
}

/** 출처 탭의 판정 배지 title — 등록·내보내기 기준은 legacy(전 노드 ESL) 판정 */
const SRC_BADGE_TITLE = "이 출처 판정 — 라이브러리 등록·내보내기 기준은 전 노드 ESL 판정";
/** ④ 대표 지수가 없을 때의 툴팁 */
export const OLD_INDEX_WHY = "검증을 다시 실행하면 표시됩니다";

export { STATUS_LABEL, StatusBadge, statusOf, undeterminedText } from "../components/VerdictStatus";

export function Stage5({ c, reload, allowed }: StageProps) {
  const [sp] = useSearchParams();
  const pastVal = sp.get("val"); // 과거 실행 읽기 전용(?val=)
  const runId = pastVal ? null : c.current_esl_run_id;
  const st5 = stepState(c, 4);
  // 검증 완료는 Case version 을 바꾸지 않으므로 ⑤ 상태(job_id·state)가 바뀌면 다시 읽는다
  const run = usePolling(() => (runId ? api.eslRun(runId) : Promise.resolve(null)), 0, [runId, c.version, st5?.state, st5?.job_id]);
  const vid = pastVal ?? run.data?.latest_validation_id ?? null;
  const val = usePolling(() => (vid ? api.validation(vid) : Promise.resolve(null)), 0, [vid]); // legacy(전 노드) = 옛 URL 그대로
  const vHistory = usePolling(() => (pastVal ? Promise.resolve(null) : api.validations(c.id)), 0, [c.id, vid, c.version, st5?.state]);
  const act = useAction(reload);
  const v0 = val.data; // 등록·주 버튼·이력 기준 = legacy(전 노드) 검증
  const pastJobId = pastVal ? v0?.job_id ?? null : null;
  const review = usePolling(() => (pastJobId ? history.review(pastJobId) : Promise.resolve(null)), 0, [pastJobId]);
  const filesGone = !!pastVal && review.data?.result.availability !== "full";

  const prereq = !runId ? "③ ESL을 먼저 계산하세요" : run.data?.stale ? "③ ESL을 다시 계산하세요(입력이 바뀜)" : null;
  // v0.24.3 출처 탭(esl_validate_sources.md §8): 옛 서버(sources 실패)는 null → 탭 없이 v0.24.2 화면 그대로
  const srcs = usePolling(() => (vid ? api.validationSources(vid).catch(() => null) : Promise.resolve(null)), 0, [vid]);
  const sources = srcs.data;
  const items = useMemo(() => valTabItems(sources, !pastVal && allowed), [sources, pastVal, allowed]);
  const [pick, setPick] = useState<string | null>(null);
  useEffect(() => setPick(null), [vid]);
  const def = defaultValSource(sources);
  const cur = sources ? (pick && items?.find((i) => i.key === pick && (i.ok || i.add)) ? pick : def) : null;
  const src = cur && !isLegacySource(cur) ? cur : undefined; // legacy 탭 = src 없음(옛 URL)
  const curRow = valRowOf(sources, cur);
  const notRun = !!src && !!curRow && !curRow.available; // 결과 없는 선택 가능 탭(VAL_SRC_NOT_RUN)
  const srcVal = usePolling(() => (vid && src && curRow?.available ? api.validation(vid, src) : Promise.resolve(null)), 0, [vid, src, curRow?.available]);
  const v = src ? (notRun ? null : srcVal.data) : v0;
  // 단면 위치·축·추천은 변위 컨투어와 단면 차트가 함께 쓴다
  const sectionOn = !!v && !!v.field && !filesGone;
  const ctl = useSectionCtl(v?.id ?? null, sectionOn, src);
  const histSrc = usePolling(() => (!pastVal && src ? api.validationsSources(c.id).catch(() => null) : Promise.resolve(null)), 0, [c.id, src, vid, c.version, st5?.state]);
  // §7.1 주 버튼 1개: 최신 검증 PASS(현재 기준) ∧ 미등록 → '라이브러리에 등록', 그 외 '검증 실행'
  const reg = useRegistration(c.project_id, pastVal ? null : v0 ?? null, allowed);
  const registerMode = !pastVal && reg.canRegister && st5?.state !== "running";
  const status = v ? statusOf(v) : null;
  // 새 체계(disp_primary/2): 조건부 사유·MAC. 옛 체계(없음·/1)는 지금 규칙 그대로
  const tiered = !!v && isTierScheme(v.scheme);
  const condCodes = v?.cond_reasons ?? [];
  const tabsEl = items ? <SourceTabs items={items} tab={cur ?? ""} setTab={setPick} label="검증 출처" prefix="val-src" testId="val-src-tab" whyTestId="val-src-tab-why" /> : null;
  const headRight = (vv: ValidationOut | null) => (
    <span className="inline-actions">
      {tabsEl}
      {vv && (src ? <span title={SRC_BADGE_TITLE}><StatusBadge v={vv} /></span> : <StatusBadge v={vv} />)}
      {vv && src && v0 && statusOf(vv) !== statusOf(v0) && (
        <span className="small muted val-basis" data-testid="val-reg-basis">
          등록 기준(전 노드): {STATUS_LABEL[statusOf(v0)]}
        </span>
      )}
      {!pastVal && v0 && <ReportLink url={api.caseReportUrl(c.id)} dep={`${v0.id}:${st5?.state}`} />}
      {!pastVal && v0 && <LibraryRegister projectId={c.project_id} reg={reg} reasonBelow />}
    </span>
  );
  const curLabel = sourceRow(cur)?.label ?? cur ?? "";
  const rerunWhy = blockReason(allowed, c, 4, prereq);
  const histCell = (h: ValidationOut) => {
    if (!src) return <StatusBadge v={h} />;
    const row = histSrc.data?.items.find((i) => i.validation_id === h.id)?.rows.find((r) => r.key === cur);
    if (row?.available && row.status) return <StatusBadge v={{ status: row.status, verdict: h.verdict }} />;
    return (
      <span className="muted" title={row ? unavailText(curLabel, row.reason) : undefined}>
        –
      </span>
    );
  };

  // 대표 지수 값이 없는 사유: 새 검증의 판정 불가는 그 문장, 그 밖(옛 검증)은 다시 실행
  const indexWhy = status === "UNDETERMINED" && v ? undeterminedText(v) : OLD_INDEX_WHY;
  const toneOf = (code: string) => (v?.fail_reasons.includes(code) ? "bad" : condCodes.includes(code) ? "warn" : undefined);
  const content = (
    <>
      {!v0 ? (
        <Empty>{pastVal ? "불러오는 중…" : runId ? "아직 검증하지 않았습니다" : "③ ESL을 먼저 계산하세요"}</Empty>
      ) : !v ? (
        <Card title="판정" right={headRight(null)}>
          {!pastVal && v0 && <RegisterReason reg={reg} />}
          {notRun ? (
            <div data-testid="val-src-notrun">
              <div className="small muted" role="status">
                {unavailText(curLabel, curRow?.reason)}
              </div>
              <button type="button" className="btn small" data-testid="val-src-rerun" disabled={!!rerunWhy || act.busy} title={rerunWhy ?? undefined} onClick={() => act.run(() => submitJob(c, "VALIDATE", { esl_run_id: runId }))}>
                검증 다시 실행
              </button>
            </div>
          ) : srcVal.error ? (
            <div className="small error-text" role="alert">
              {srcVal.error}
            </div>
          ) : (
            <Empty>불러오는 중…</Empty>
          )}
        </Card>
      ) : (
        <div className="val-stack">
          <Card title="판정" right={headRight(v)}>
            {!pastVal && v0 && <RegisterReason reg={reg} />}
            <KeyIndex mac={v.mac} umaxErr={v.disp?.umax_err} why={indexWhy} macTone={toneOf("MAC")} umaxTone={toneOf("UMAX_ERR")} testId="judge-stats" />
            {src && !tiered && curRow?.reaction_warned && (
              <div className="small warn-text" role="status" data-testid="reaction-warn">
                {plainText(curRow.limit_text[curRow.limits.indexOf("REACTION_ABOVE_WARN")] ?? "반력이 주의 문턱을 넘었습니다")}
              </div>
            )}
            {status === "UNDETERMINED" && (
              <div className="small" role="status" data-testid="undetermined-reason">
                {undeterminedText(v)}
              </div>
            )}
            {v.fail_reasons.length > 0 && (
              <ul className="reasons" data-testid="fail-reasons">
                {v.fail_reasons.map((f) => (
                  <li key={f} className="error-text">
                    {reasonText(f, v, "fail")}
                  </li>
                ))}
              </ul>
            )}
            {condCodes.length > 0 && (
              <ul className="reasons" data-testid="cond-reasons">
                {condCodes.map((f) => (
                  <li key={f} className="warn-text">
                    {reasonText(f, v, "cond")}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="단면 조사">
            {!v.disp && (
              <div className="small muted" role="status" data-testid="disp-note">
                {status === "LEGACY" ? "이전 판정 체계 결과 — 다시 검증하면 변위 분석이 나옵니다" : "전체 재해석이 없어 변위 비교를 표시할 수 없습니다"}
              </div>
            )}
            {filesGone ? (
              <div className="small muted" role="status">
                보존 파일이 없어 단면을 표시할 수 없습니다
              </div>
            ) : (
              <div className={v.disp && sectionOn ? "val-section" : undefined}>
                {v.disp && <DispOverlay vid={v.id} disp={v.disp} sec={ctl.map} src={src} />}
                {sectionOn ? (
                  <div data-testid="section-card">
                    <SectionChart ctl={ctl} />
                  </div>
                ) : (
                  !pastVal &&
                  !v.undetermined_reason && (
                    <div className="small muted" role="status">
                      단면 자료가 없는 예전 검증입니다 — ④ 검증을 다시 실행하면 볼 수 있습니다.
                    </div>
                  )
                )}
              </div>
            )}
          </Card>

          {vHistory.data && vHistory.data.length > 1 && (
            <details className="card" aria-label="검증 이력">
              <summary>검증 이력 ({vHistory.data.length}건)</summary>
              <div className="table-wrap scroll">
                <table className="table compact">
                  <thead>
                    <tr>
                      <th className="num">시각</th>
                      <th>판정</th>
                      <th>ESL 결과</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {vHistory.data.map((h) => (
                      <tr key={h.id} className={h.id === v.id ? "hl" : undefined}>
                        <td className="num">{dt(h.created_at)}</td>
                        <td data-testid="hist-status">{histCell(h)}</td>
                        <td className="mono small">{h.esl_run_id}</td>
                        <td>{h.stale ? <span className="muted">이전 입력</span> : ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </div>
      )}
    </>
  );
  if (pastVal)
    return (
      <PastFrame title="④ 검증" review={review.data} error={val.error ?? review.error} currentHref={stepPath(c.project_id, c.id, 4)}>
        {content}
      </PastFrame>
    );
  return (
    <StageFrame
      title="④ 검증"
      status={st5}
      error={act.error ?? reg.error ?? run.error ?? val.error}
      onJobDone={() => void reload()}
      primary={
        registerMode
          ? { label: REGISTER_LABEL, onClick: () => void reg.register(), disabledReason: reg.permission, busy: reg.busy }
          : {
              label: "검증 실행",
              onClick: () => act.run(() => submitJob(c, "VALIDATE", { esl_run_id: runId })),
              disabledReason: blockReason(allowed, c, 4, prereq),
              busy: act.busy,
            }
      }
    >
      {content}
    </StageFrame>
  );
}
