// v0.25.3 종합분석 v2 목 — 실제 코어 산출물(tests/library/fixtures/xcompare/make_fixture.py 가 같은 바이트로 복사한
// fixtures/xcompare.json · xcompare_fields.json). 목은 값을 만들지 않는다: 문서는 그대로, fields 는 모든 칸 응답에서 요청 칸만 골라
// range 를 코어 esl.library.xcompare.fields 와 같은 규칙(요청 칸 공통 max |F_n| · max u)으로 다시 센다(V-0253-30).
import type { XcompareBrief, XcompareFieldsOut, XcompareOut, XcompareSourcesOut } from "../api/types";
import fx from "./fixtures/xcompare.json";
import fxFields from "./fixtures/xcompare_fields.json";
// v0.25.4: 지그 스프링 출처·색인 = 실제 코어 산출물(make_fixture.py --mock 바이트 복사 — V-0254-35)
import fxJig from "./fixtures/xcompare_jig_spring.json";
import fxJigFields from "./fixtures/xcompare_jig_spring_fields.json";
import fxSources from "./fixtures/xcompare_sources.json";

const DOC = fx as unknown as XcompareOut;
const FIELDS = fxFields as unknown as XcompareFieldsOut;
const JIG = fxJig as unknown as XcompareOut;
const JIG_FIELDS = fxJigFields as unknown as XcompareFieldsOut;
const SOURCES = fxSources as unknown as XcompareSourcesOut;

export const XC_KEY = (l: string, d: string) => `${l}:${d}`;

/** 코어 산출물 xcompare.json(깊은 복사 — 시험이 고쳐도 원본 불변) */
export function makeXcompare(): XcompareOut {
  return JSON.parse(JSON.stringify(DOC)) as XcompareOut;
}

/** 대표 문장 우선 표 = 코어 esl.library.narrate HEADLINE_IDS · HEADLINE_SKIP(D-0.25.4-23 — 목 시험이 코어 소스와 대조) */
export const XC_HEADLINE_IDS = ["S-BEST", "S-SAME", "S-WORSE"] as const;
export const XC_HEADLINE_SKIP = ["S-SCOPE", "S-SRC", "S-SRCMISS"] as const;

/** AnalysisOut.result.xcompare = 워커 register._xcompare_summary 와 같은 규칙(코어 narrate.headline: 설계안 판정 문장 →
 *  범위·출처 문장을 뺀 첫 문장 → 첫 문장) */
export function makeXcBrief(doc: XcompareOut = makeXcompare()): XcompareBrief {
  const ss = doc.summary.sentences.filter((s) => s.text);
  const judged = XC_HEADLINE_IDS.map((id) => ss.find((s) => s.id === id)).find((s) => s);
  const rest = ss.filter((s) => !(XC_HEADLINE_SKIP as readonly string[]).includes(s.id));
  const head = judged ?? (rest.length ? rest : ss)[0];
  const headline = doc.status !== "ok" ? (doc.reason?.text ?? null) : (head?.text ?? null);
  return { status: doc.status, n_loads: doc.loads.length, n_designs: doc.designs.length, base_design: doc.base_design, headline };
}

/** GET …/xcompare/fields?cells=… — 코어가 만든 칸 값 그대로, range 는 요청 칸 공통 최대(코어 fields 와 같은 규칙) */
export function makeXcFields(_doc: XcompareOut, keys: string[], source?: string): XcompareFieldsOut {
  const FX = source === "jig_spring" ? JIG_FIELDS : FIELDS;
  const cells = keys.map((k) => {
    const c = FX.cells.find((x) => XC_KEY(x.load, x.design) === k);
    if (!c) throw new Error(`fixture 에 없는 칸: ${k}`);
    return JSON.parse(JSON.stringify(c)) as XcompareFieldsOut["cells"][number];
  });
  let F = 0;
  let u = 0;
  for (const c of cells)
    for (let i = 0; i < c.F_n.length; i++)
      for (let j = 0; j < c.F_n[i].length; j++) {
        F = Math.max(F, Math.abs(c.F_n[i][j]));
        u = Math.max(u, c.u[i][j]);
      }
  return { grid: { ...FX.grid }, range: { F, u }, cells };
}

/** v0.25.4: 출처별 문서(키 → 문서) · 색인 · 요약(result.xcompare.source·sources — 색인 있을 때만) */
export const makeXcSourceDoc = (key: string): XcompareOut | null => (key === "jig_spring" ? (JSON.parse(JSON.stringify(JIG)) as XcompareOut) : key === "full" ? makeXcompare() : null);
export const makeXcSources = (): XcompareSourcesOut => JSON.parse(JSON.stringify(SOURCES)) as XcompareSourcesOut;
export function makeXcBriefSources(idx: XcompareSourcesOut = makeXcSources()): XcompareBrief {
  const doc = makeXcSourceDoc(idx.effective) ?? makeXcompare();
  // 워커 register 와 같이 색인 items 순서 그대로
  return { ...makeXcBrief(doc), source: idx.effective, sources: idx.items.map((i) => ({ key: i.key, label: i.label, status: i.status })) };
}
