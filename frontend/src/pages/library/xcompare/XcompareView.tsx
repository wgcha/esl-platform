// 종합분석 v2 화면 1~3단(계약 §7.4): 종합 요약 · 하중 × 설계안 행렬 · 등가하중·변형 모드 쌍 그림.
// 문장·판정 낱말은 xcompare.json 의 문자열을 그대로 표시한다(프런트에서 문장 생성 금지).
import { useEffect, useMemo, useState } from "react";
import { api } from "../../../api/endpoints";
import type { XcompareCell, XcompareFieldsOut, XcompareOut, XcompareSentence } from "../../../api/types";
import { Badge, Card, Empty, ErrorLine } from "../../../components/ui";
import { errorText } from "../../../api/client";
import { css, f3, mapFor, srgb, textOn } from "../../../lib/colormap";
import { VerdictBadge } from "../common";
import { FigLegend, GridFigure } from "./GridFigure";
import { type Metric, KIND_LABEL, VERDICT_WORD, cellKey, cellLabel, figTitle, skipShort, defaultPair, findCell, pairDesignOf, pairLoadOf, parseKey, pctText, refsAllCells, refsToCells, relOf, relToT, sentenceForPair, valOf } from "./util";
import "./xcompare.css";

/** 수준 → 왼쪽 띠 톤(기존 ok·warn 톤 재사용) */
const LEVEL_TONE: Record<string, string> = { good: "ok", warn: "warn", info: "info", muted: "muted" };

function SummaryCard({ doc, activeId, onPick }: { doc: XcompareOut; activeId: string | null; onPick: (s: XcompareSentence) => void }) {
  const ss = doc.summary.sentences;
  return (
    <Card title="종합 요약">
      <div className="xc-summary" data-testid="xc-summary">
        <ol className="xc-sentences">
          {ss.map((s) => (
            <li key={s.id + s.code} data-testid="xc-sentence" data-id={s.id} data-level={s.level} className={`xc-sent ${LEVEL_TONE[s.level] ?? "info"}${activeId === s.id ? " active" : ""}`}>
              <button type="button" className="xc-sent-btn" aria-pressed={activeId === s.id} onClick={() => onPick(s)}>
                {s.text}
              </button>
            </li>
          ))}
        </ol>
        {doc.summary.limit && (
          <p className="xc-limit small muted" data-testid="xc-limit">
            {doc.summary.limit.text}
          </p>
        )}
      </div>
    </Card>
  );
}

function MatrixCard({ doc, metric, onMetric, sel, hl, onCell }: { doc: XcompareOut; metric: Metric; onMetric: (m: Metric) => void; sel: string[]; hl: string[]; onCell: (k: string) => void }) {
  const map = mapFor("div");
  const loadLabel = (id: string | null) => doc.loads.find((l) => l.id === id)?.label ?? id ?? "";
  const rowOf = (id: string) => doc.rows.find((r) => r.load === id);
  const nd = doc.designs.length;
  return (
    <Card
      title="하중 × 설계안"
      right={
        <div className="xc-toggle" role="group" aria-label="비교 지표">
          <button type="button" className={metric === "C" ? "on" : ""} aria-pressed={metric === "C"} onClick={() => onMetric("C")} title="컴플라이언스 — 작을수록 강함">
            강성 C
          </button>
          <button type="button" className={metric === "u" ? "on" : ""} aria-pressed={metric === "u"} onClick={() => onMetric("u")} title="평가 영역 최대 변위 — 작을수록 좋음">
            변형 umax
          </button>
        </div>
      }
    >
      <div className="xc-matrix-wrap">
        <table className="xc-matrix" data-testid="xc-matrix" data-metric={metric} style={{ ["--xc-cols" as string]: nd }}>
          <thead>
            <tr>
              <th className="xc-load-h">하중</th>
              {doc.designs.map((d) => (
                <th key={d.id} data-design={d.id}>
                  {d.label}
                  {d.id === doc.base_design && (
                    <>
                      {" "}
                      <Badge kind="ok">기준</Badge>
                    </>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {doc.loads.map((l) => {
              const row = rowOf(l.id);
              const best = metric === "C" ? row?.best : row?.best_u;
              return (
                <tr key={l.id} data-load={l.id}>
                  <th className="xc-load-h" scope="row">
                    <span className="xc-load-name" title={l.label}>
                      {l.label}
                    </span>
                    <span className="xc-load-sub">
                      {l.cluster != null && <span className="xc-tag">패턴 묶음 C{l.cluster + 1}</span>}
                      <VerdictBadge v={l.verdict} />
                    </span>
                  </th>
                  {doc.designs.map((d) => {
                    const c = findCell(doc, l.id, d.id);
                    const k = cellKey(l.id, d.id);
                    return <Cell key={d.id} c={c} label={cellLabel(doc, l.id, d.id)} metric={metric} isBase={d.id === doc.base_design} best={best === d.id} selected={sel.includes(k)} hl={hl.includes(k)} onClick={() => onCell(k)} map={map} k={k} />;
                  })}
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr data-testid="xc-worst-row">
              <th className="xc-load-h" scope="row">
                최악 하중 기준
              </th>
              {doc.designs.map((d) => {
                const col = doc.cols.find((x) => x.design === d.id);
                const rel = metric === "C" ? col?.rel_C_worst : col?.rel_u_worst;
                const val = metric === "C" ? col?.C_worst : col?.umax_worst;
                const wl = metric === "C" ? col?.worst_load : col?.worst_load_u;
                const base = d.id === doc.base_design;
                const t = rel != null ? relToT(rel) : 0.5;
                const bg = srgb(map, t);
                return (
                  <td key={d.id} className="xc-cell xc-worst" style={rel != null ? { background: css(map, t), color: textOn(bg) } : undefined} title={wl ? `최악 하중: ${loadLabel(wl)}` : undefined}>
                    <span className="xc-pct">{base ? "기준" : pctText(rel)}</span>
                    <span className="xc-val">{f3(val)}</span>
                  </td>
                );
              })}
            </tr>
          </tfoot>
        </table>
      </div>
      <div className="xc-hint small muted">칸 색: 파랑 = 기준보다 좋음 · 빨강 = 나쁨(±50 %) · ● = 그 하중에서 가장 나은 설계안 · 칸 2개를 눌러 오른쪽에서 비교</div>
    </Card>
  );
}

function Cell({ c, label, metric, isBase, best, selected, hl, onClick, map, k }: { c: XcompareCell | undefined; label: string; metric: Metric; isBase: boolean; best: boolean; selected: boolean; hl: boolean; onClick: () => void; map: ReturnType<typeof mapFor>; k: string }) {
  const cls = `xc-cell${selected ? " sel" : ""}${hl ? " hl" : ""}`;
  if (!c || c.skipped || valOf(c, metric) == null) {
    // 툴팁 = 사용자 문구만(코어 자원 REASON_*), 코드·원문은 개발자용 data 속성
    const why = `${label} — ${c?.skipped ? c.skipped.text : "값 없음"}`;
    return (
      <td className={`${cls} empty`} data-testid="xc-cell" data-cell={k} data-empty="true" data-code={c?.skipped?.code} data-detail={c?.skipped?.detail ?? undefined} title={why}>
        <span className="xc-pct">–</span>
        <span className="xc-val">{skipShort(c?.skipped?.code)}</span>
      </td>
    );
  }
  const rel = relOf(c, metric);
  const t = rel != null ? relToT(rel) : 0.5;
  const bg = srgb(map, t);
  return (
    <td
      className={cls}
      data-testid="xc-cell"
      data-cell={k}
      data-best={best ? "true" : undefined}
      data-t={t.toFixed(4)}
      style={{ background: css(map, t), color: textOn(bg) }}
      title={[label, KIND_LABEL[c.kind] ?? c.kind, c.mode?.label, c.umax_at?.zone_label].filter(Boolean).join(" · ")}
      onClick={onClick}
    >
      <span className="xc-pct">{isBase ? "기준" : pctText(rel)}</span>
      <span className="xc-val">{f3(valOf(c, metric))}</span>
      {best && (
        <span className="xc-best" aria-label="가장 나은 설계안">
          ●
        </span>
      )}
    </td>
  );
}

function PairCard({ analysisId, doc, keys }: { analysisId: string; doc: XcompareOut; keys: string[] }) {
  const [data, setData] = useState<XcompareFieldsOut | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const joined = keys.join(",");
  useEffect(() => {
    let alive = true;
    setData(null);
    setErr(null);
    if (!keys.length) return;
    api
      .xcompareFields(analysisId, keys)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setErr(errorText(e)));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysisId, joined]);

  const [A, B] = keys.map(parseKey);
  const cA = A ? findCell(doc, A.load, A.design) : undefined;
  const cB = B ? findCell(doc, B.load, B.design) : undefined;
  const sentence = sentenceForPair(doc, keys);

  // 값 4개: cos · 크기 비 · MAC · 모드 이름 (같은 설계안 = 하중 쌍, 같은 하중 = 설계안 쌍)
  const pl = A && B && A.load !== B.load ? pairLoadOf(doc, A.load, B.load) : undefined;
  const pd = A && B && A.load === B.load && A.design !== B.design ? pairDesignOf(doc, A.load, A.design, B.design) : undefined;
  const cos = pl?.cos ?? null;
  const ratio = pl?.force_ratio ?? null;
  const mac = (pl ?? pd)?.mac ?? null;
  const modes = [cA?.mode?.label, cB?.mode?.label].filter(Boolean).join(" → ");
  const vPattern = pl?.verdict.pattern ?? null;
  const vMode = (pl ?? pd)?.verdict.mode ?? null;

  const fig = (c: XcompareFieldsOut["cells"][number] | undefined, kind: "load" | "disp") => {
    if (!c || !data) return <div className="xc-fig xc-fig-empty muted small">{err ? "불러오지 못함" : data === null && keys.length ? "불러오는 중…" : ""}</div>;
    const label = figTitle(kind === "load" ? "하중" : "변형", cellLabel(doc, c.load, c.design));
    return kind === "load" ? (
      <GridFigure kind="load" values={c.F_n} range={data.range.F} arrows={{ xi: c.F_xi, eta: c.F_eta }} outline={c.outline} label={label} testId="xc-fig-load" />
    ) : (
      <GridFigure kind="disp" values={c.u} range={data.range.u} pin={c.pin} outline={c.outline} label={label} testId="xc-fig-disp" />
    );
  };
  const fa = data?.cells.find((c) => A && c.load === A.load && c.design === A.design);
  const fb = data?.cells.find((c) => B && c.load === B.load && c.design === B.design);

  return (
    <Card title="등가하중 · 변형 모드 비교">
      <div className="xc-pair" data-testid="xc-pair" data-cells={joined}>
        <ErrorLine text={err} />
        {keys.length < 2 && <div className="xc-pair-hint small muted">행렬에서 칸을 하나 더 누르면 나란히 비교합니다.</div>}
        <div className="xc-pair-grid">
          {fig(fa, "load")}
          {keys.length >= 2 ? fig(fb, "load") : <div className="xc-fig xc-fig-empty" />}
          {fig(fa, "disp")}
          {keys.length >= 2 ? fig(fb, "disp") : <div className="xc-fig xc-fig-empty" />}
        </div>
        {data && (
          <div className="xc-legends">
            <FigLegend kind="load" range={data.range.F} unit="N" />
            <FigLegend kind="disp" range={data.range.u} unit={doc.inputs?.length_unit ?? undefined} />
          </div>
        )}
        {sentence && (
          <p className="xc-pair-sentence" data-testid="xc-pair-sentence">
            {sentence.text}
          </p>
        )}
        <dl className="xc-values" data-testid="xc-values">
          <div>
            <dt>cos</dt>
            <dd data-testid="xc-v-cos">{cos != null ? cos.toFixed(2) : "–"}</dd>
            {vPattern && <dd className="small muted">{VERDICT_WORD[vPattern] ?? vPattern}</dd>}
          </div>
          <div>
            <dt>크기 비</dt>
            <dd data-testid="xc-v-ratio">{ratio != null ? f3(ratio) : "–"}</dd>
          </div>
          <div>
            <dt>MAC</dt>
            <dd data-testid="xc-v-mac">{mac != null ? mac.toFixed(2) : "–"}</dd>
            {vMode && <dd className="small muted">{VERDICT_WORD[vMode] ?? vMode}</dd>}
          </div>
          <div>
            <dt>변형 모드</dt>
            <dd data-testid="xc-v-mode">{modes || "–"}</dd>
          </div>
        </dl>
      </div>
    </Card>
  );
}

/** 1~3단. 비교 요약 문서를 받아 선택 상태(쌍·문장·지표 토글)를 가진다 */
export function XcompareView({ analysisId, doc }: { analysisId: string; doc: XcompareOut }) {
  const init = useMemo(() => defaultPair(doc), [doc]);
  const [metric, setMetric] = useState<Metric>("C");
  const [sel, setSel] = useState<string[]>(init.cells);
  const [active, setActive] = useState<string | null>(init.sentence);
  const [hl, setHl] = useState<string[]>(() => {
    const s = doc.summary.sentences.find((x) => x.id === init.sentence);
    return s ? refsAllCells(doc, s) : [];
  });

  const pickSentence = (s: XcompareSentence) => {
    setActive(s.id);
    setHl(refsAllCells(doc, s));
    const c = refsToCells(doc, s);
    if (c.length) setSel(c);
  };
  const pickCell = (k: string) => {
    setActive(null);
    setHl([]);
    setSel((cur) => (cur.includes(k) ? cur.filter((x) => x !== k) : cur.length >= 2 ? [cur[1], k] : [...cur, k]));
  };

  return (
    <div className="xc-root" data-testid="xcompare">
      <SummaryCard doc={doc} activeId={active} onPick={pickSentence} />
      <div className="xc-main">
        <MatrixCard doc={doc} metric={metric} onMetric={setMetric} sel={sel} hl={hl} onCell={pickCell} />
        <PairCard analysisId={analysisId} doc={doc} keys={sel} />
      </div>
      {doc.warnings.length > 0 && (
        <ul className="reasons small warn-text" data-testid="xc-warnings">
          {doc.warnings.map((w, i) => (
            // 글자 = 코어 자원 WARN_* 문구(칸·하중·설계안 라벨 포함), 코드·원문은 개발자용 data 속성
            <li key={`${w.code}-${i}`} data-code={w.code} data-detail={w.detail ?? undefined}>
              {w.text}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export { Empty };
