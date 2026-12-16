// 종합분석 v2 화면 1~3단(계약 §7.4): 종합 요약 · 하중 × 설계안 행렬 · 등가하중·변형 모드 쌍 그림.
// 문장·판정 낱말은 xcompare.json 의 문자열을 그대로 표시한다(프런트에서 문장 생성 금지).
import { useEffect, useMemo, useState } from "react";
import { api } from "../../../api/endpoints";
import type { XcompareBrief, XcompareCell, XcompareFieldsOut, XcompareOut, XcompareSentence, XcompareSourceItem, XcompareSourcesOut } from "../../../api/types";
import { Badge, Card, Empty, ErrorLine } from "../../../components/ui";
import { errorText } from "../../../api/client";
import { css, f3, mapFor, srgb, textOn } from "../../../lib/colormap";
import { VerdictBadge } from "../common";
import { FigLegend, GridFigure } from "./GridFigure";
import { type Metric, KIND_LABEL, METRIC_C_TIP, METRIC_C_TIP_DEFAULT, VERDICT_WORD, cellKey, cellLabel, figTitle, skipShort, defaultPair, findCell, pairDesignOf, pairLoadOf, parseKey, pctText, refsAllCells, refsToCells, relOf, relToT, sentenceForPair, valOf } from "./util";
import "./xcompare.css";

/** 수준 → 왼쪽 띠 톤(기존 ok·warn 톤 재사용) */
const LEVEL_TONE: Record<string, string> = { good: "ok", warn: "warn", info: "info", muted: "muted" };

function SummaryCard({ doc, activeId, onPick, srcNote }: { doc: XcompareOut; activeId: string | null; onPick: (s: XcompareSentence) => void; srcNote?: XcompareSentence | null }) {
  const ss = doc.summary.sentences;
  // 출처 일치 문장(색인 글자 그대로): 그 문서 목록에 S-SRC 가 없을 때만 목록 위 꼬리표 1줄(목록 밖)
  const note = srcNote && srcNote.text && !ss.some((x) => x.id === srcNote.id) ? srcNote : null;
  return (
    <Card title="종합 요약">
      <div className="xc-summary" data-testid="xc-summary">
        {note && (
          <p className={`xc-src-note small ${LEVEL_TONE[note.level] ?? "info"}`} data-testid="xc-src-note" data-id={note.id} data-level={note.level}>
            {note.text}
          </p>
        )}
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

type SrcPick = { items: { key: string; label: string; status: string; reason?: string }[]; current: string; pending: string | null; onPick: (key: string) => void };

function MatrixCard({ doc, metric, onMetric, sel, hl, onCell, src }: { doc: XcompareOut; metric: Metric; onMetric: (m: Metric) => void; sel: string[]; hl: string[]; onCell: (k: string) => void; src?: SrcPick | null }) {
  const map = mapFor("div");
  const loadLabel = (id: string | null) => doc.loads.find((l) => l.id === id)?.label ?? id ?? "";
  const rowOf = (id: string) => doc.rows.find((r) => r.load === id);
  const nd = doc.designs.length;
  const metricToggle = (
    <div className="xc-toggle" role="group" aria-label="비교 지표">
      <button type="button" className={metric === "C" ? "on" : ""} aria-pressed={metric === "C"} onClick={() => onMetric("C")} title={METRIC_C_TIP[doc.source ?? ""] ?? METRIC_C_TIP_DEFAULT}>
        강성 C
      </button>
      <button type="button" className={metric === "u" ? "on" : ""} aria-pressed={metric === "u"} onClick={() => onMetric("u")} title="평가 영역 최대 변위 — 작을수록 좋음">
        변형 umax
      </button>
    </div>
  );
  return (
    <Card
      title="하중 × 설계안"
      right={
        src ? (
          <div className="xc-toggles">
            <div className="xc-toggle" role="group" aria-label="하중 출처" data-testid="xc-src-toggle" data-pending={src.pending ?? undefined}>
              {src.items.map((it) => (
                <button key={it.key} type="button" className={src.current === it.key ? "on" : ""} aria-pressed={src.current === it.key} disabled={it.status !== "ok"} data-src={it.key} title={it.status !== "ok" ? it.reason : undefined} onClick={() => src.onPick(it.key)}>
                  {it.label}
                </button>
              ))}
            </div>
            {metricToggle}
          </div>
        ) : (
          metricToggle
        )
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
              // 지그 자료 없는 하중 = 행 전체가 비어 있고 사유 코드가 XC_JIG_NO_SOURCE — 회색 행 + 사유 툴팁(글자 = 자원 문구)
              const miss = doc.cells.filter((c) => c.load === l.id);
              const noSrc = miss.length > 0 && miss.every((c) => c.skipped?.code === "XC_JIG_NO_SOURCE");
              return (
                <tr key={l.id} data-load={l.id} data-nosource={noSrc ? "true" : undefined} className={noSrc ? "xc-row-missing" : undefined}>
                  <th className="xc-load-h" scope="row" title={noSrc ? (l.jig?.reason ?? miss[0].skipped?.text) : undefined}>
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
                    return <Cell key={d.id} c={c} label={cellLabel(doc, l.id, d.id)} warn={refWarn(doc, l.id, d.id)} metric={metric} isBase={d.id === doc.base_design} best={best === d.id} selected={sel.includes(k)} hl={hl.includes(k)} onClick={() => onCell(k)} map={map} k={k} />;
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

/** 참고 칸 툴팁 = 그 칸(하중 × 설계안)의 경고 문구 — 글자는 코어 자원(WARN_*) 그대로 */
function refWarn(doc: XcompareOut, load: string, design: string): string[] {
  return doc.warnings.filter((w) => w.load === load && w.design === design).map((w) => w.text);
}

function Cell({ c, label, warn, metric, isBase, best, selected, hl, onClick, map, k }: { c: XcompareCell | undefined; label: string; warn: string[]; metric: Metric; isBase: boolean; best: boolean; selected: boolean; hl: boolean; onClick: () => void; map: ReturnType<typeof mapFor>; k: string }) {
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
      data-ref={c.jig_map?.ref ? "true" : undefined}
      title={[label, KIND_LABEL[c.kind] ?? c.kind, c.mode?.label, c.umax_at?.zone_label, ...(c.jig_map?.ref ? warn : [])].filter(Boolean).join(" · ")}
      onClick={onClick}
    >
      {c.jig_map?.ref && (
        <span className="xc-ref" data-testid="xc-ref">
          참고
        </span>
      )}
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

function PairCard({ analysisId, doc, keys, source }: { analysisId: string; doc: XcompareOut; keys: string[]; source?: string }) {
  const [data, setData] = useState<XcompareFieldsOut | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const joined = keys.join(",");
  useEffect(() => {
    let alive = true;
    setData(null);
    setErr(null);
    if (!keys.length) return;
    api
      .xcompareFields(analysisId, keys, source)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setErr(errorText(e)));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysisId, joined, source]);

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
            <FigLegend kind="load" range={data.range.F} unit={doc.inputs?.force_unit ?? undefined} />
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

/** 비활성 출처의 사유 툴팁 = 색인 reason.text 그대로 */
const reasonOf = (it: XcompareSourceItem | undefined) => it?.reason?.text;

/** 1~3단. 비교 요약 문서를 받아 선택 상태(쌍·문장·지표 토글·출처)를 가진다.
 *  brief.sources 가 2개 이상일 때만 출처 토글(v0.25.4) — 1개·색인 없음(옛 분석) = v0.25.3 과 같은 DOM */
export function XcompareView({ analysisId, doc: doc0, brief }: { analysisId: string; doc: XcompareOut; brief?: XcompareBrief | null }) {
  const sources = brief?.sources ?? [];
  const multi = sources.length > 1;
  const [cur, setCur] = useState<{ key: string | null; doc: XcompareOut }>({ key: brief?.source ?? null, doc: doc0 });
  const [pending, setPending] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [index, setIndex] = useState<XcompareSourcesOut | null>(null);
  const doc = cur.doc;
  // 부모가 새 문서를 주면(다시 불러옴) 보던 출처 문서도 바꾼다
  useEffect(() => {
    setCur({ key: brief?.source ?? null, doc: doc0 });
  }, [doc0, brief?.source]);
  useEffect(() => {
    let alive = true;
    if (!multi) return;
    api
      .xcompareSources(analysisId)
      .then((d) => alive && setIndex(d))
      .catch(() => alive && setIndex(null)); // 색인 없음(404) = 사유·꼬리표 없이 토글만
    return () => {
      alive = false;
    };
  }, [analysisId, multi]);

  const init = useMemo(() => defaultPair(doc), [doc]);
  const [metric, setMetric] = useState<Metric>("C");
  const [sel, setSel] = useState<string[]>(init.cells);
  const [active, setActive] = useState<string | null>(init.sentence);
  const [hl, setHl] = useState<string[]>(() => {
    const s = doc.summary.sentences.find((x) => x.id === init.sentence);
    return s ? refsAllCells(doc, s) : [];
  });

  const pickSource = (key: string) => {
    if (key === cur.key || pending) return;
    setPending(key);
    setErr(null);
    api
      .xcompare(analysisId, key)
      .then((d) => {
        // 고른 칸은 유지, 새 출처에서 빈 칸이면 선택만 해제. 문장 선택은 그 문장이 새 문서에도 있을 때만 유지
        const has = (k: string) => {
          const c = findCell(d, parseKey(k).load, parseKey(k).design);
          return !!c && !c.skipped && c.C != null;
        };
        setSel((cs) => cs.filter(has));
        const sn = active ? d.summary.sentences.find((x) => x.id === active) : undefined;
        setActive(sn ? sn.id : null);
        setHl(sn ? refsAllCells(d, sn) : []);
        setCur({ key, doc: d });
      })
      .catch((e) => setErr(errorText(e)))
      .finally(() => setPending(null));
  };

  const srcPick: SrcPick | null = multi
    ? {
        items: sources.map((x) => ({ key: x.key, label: x.label, status: x.status, reason: reasonOf(index?.items.find((i) => i.key === x.key)) })),
        current: cur.key ?? sources[0].key,
        pending,
        onPick: pickSource,
      }
    : null;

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
      <SummaryCard doc={doc} activeId={active} onPick={pickSentence} srcNote={multi ? index?.sentence : null} />
      {err && <ErrorLine text={err} />}
      <div className="xc-main">
        <MatrixCard doc={doc} metric={metric} onMetric={setMetric} sel={sel} hl={hl} onCell={pickCell} src={srcPick} />
        <PairCard analysisId={analysisId} doc={doc} keys={sel} source={multi ? (cur.key ?? undefined) : undefined} />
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
