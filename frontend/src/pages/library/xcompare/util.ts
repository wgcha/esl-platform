// 종합분석 v2 화면 공용 도우미(계약 esl_library_analysis_v2.md §7.4). 문장·판정 낱말은 만들지 않는다 — API 문자열을 그대로 쓴다.
import type { XcompareCell, XcompareOut, XcomparePairDesign, XcomparePairLoad, XcompareRefPair, XcompareSentence } from "../../../api/types";

export type Metric = "C" | "u";
export const cellKey = (load: string, design: string) => `${load}:${design}`;
export const findCell = (doc: XcompareOut, load: string, design: string): XcompareCell | undefined => doc.cells.find((c) => c.load === load && c.design === design);

/** 칸 값(기준 대비 비율) — 비운 칸은 null */
export const relOf = (c: XcompareCell | undefined, m: Metric) => (c ? (m === "C" ? c.rel_C : c.rel_u) : null);
export const valOf = (c: XcompareCell | undefined, m: Metric) => (c ? (m === "C" ? c.C : c.umax) : null);

/** 비율 → "−12%" · "+8%" · "<1%"(표시 서식만, 문장 아님) */
export function pctText(rel: number | null | undefined): string {
  if (rel === null || rel === undefined || !Number.isFinite(rel)) return "–";
  const p = rel * 100;
  if (Math.abs(p) < 1) return "<1%";
  return `${p < 0 ? "−" : "+"}${Math.round(Math.abs(p))}%`;
}

/** 칸 색용 t(0~1): 발산 ±0.5 → 0.5 + rel (− = 개선 = 파랑 쪽, + = 악화 = 빨강 쪽) */
export const RANGE_REL = 0.5;
export const relToT = (rel: number) => 0.5 + Math.max(-RANGE_REL, Math.min(RANGE_REL, rel)) / (2 * RANGE_REL);

export interface PairSel {
  cells: string[];
}

/** 문장 refs(코어: cells = [[하중, 설계안]], pairs = {kind: load, a, b} | {kind: design, load, a, b}) → 칸 키 목록 */
const refCellKeys = (s: XcompareSentence) => (s.refs?.cells ?? []).map(([l, d]) => cellKey(l, d));
function pairCellKeys(doc: XcompareOut, p: XcompareRefPair): string[] {
  if (p.kind === "load") return [cellKey(p.a, doc.base_design ?? ""), cellKey(p.b, doc.base_design ?? "")];
  return [cellKey(p.load, p.a), cellKey(p.load, p.b)];
}

/** 문장 refs → 쌍 비교에 올릴 칸 키 ≤ 2개. 쌍(pairs)이 있으면 그 쌍(하중 쌍 = 기준 설계안 위, 설계안 쌍 = 같은 하중), 없으면 cells 앞 둘 */
export function refsToCells(doc: XcompareOut, s: XcompareSentence): string[] {
  const ps = s.refs?.pairs ?? [];
  if (ps.length) return pairCellKeys(doc, ps[0]);
  return refCellKeys(s).slice(0, 2);
}

/** 문장 refs 가 가리키는 모든 칸(행렬에서 연하게 표시) */
export function refsAllCells(doc: XcompareOut, s: XcompareSentence): string[] {
  const out = new Set<string>(refCellKeys(s));
  for (const p of s.refs?.pairs ?? []) pairCellKeys(doc, p).forEach((k) => out.add(k));
  return [...out];
}

/** 처음 보이는 쌍: S-PAIR 문장 → 쌍을 낼 수 있는 첫 문장 → 기준 설계안 열의 첫 두 하중 */
export function defaultPair(doc: XcompareOut): { cells: string[]; sentence: string | null } {
  const ss = doc.summary?.sentences ?? [];
  const order = [...ss.filter((s) => s.id === "S-PAIR"), ...ss.filter((s) => s.id !== "S-PAIR")];
  // 지그 출처에서 비운 칸(지그 자료 없는 하중)은 쌍 그림에 올릴 수 없으므로 건너뜀
  const filled = (k: string) => {
    const p = parseKey(k);
    const c = findCell(doc, p.load, p.design);
    return !c || !c.skipped;
  };
  for (const s of order) {
    const c = refsToCells(doc, s);
    if (c.length >= 2 && c.every(filled)) return { cells: c, sentence: s.id };
  }
  const base = doc.base_design ?? "";
  const cells = doc.loads.map((l) => cellKey(l.id, base)).filter(filled).slice(0, 2);
  return { cells, sentence: null };
}

export function parseKey(k: string): { load: string; design: string } {
  const i = k.lastIndexOf(":");
  return { load: k.slice(0, i), design: k.slice(i + 1) };
}

export function pairLoadOf(doc: XcompareOut, a: string, b: string): XcomparePairLoad | undefined {
  return doc.pairs_load.find((p) => (p.a === a && p.b === b) || (p.a === b && p.b === a));
}
export function pairDesignOf(doc: XcompareOut, load: string, a: string, b: string): XcomparePairDesign | undefined {
  return doc.pairs_design.find((p) => p.load === load && ((p.a === a && p.b === b) || (p.a === b && p.b === a)));
}

/** 고른 두 칸에 해당하는 문장 1개 — 쌍(refs.pairs)으로 그 두 칸을 가리키는 문장(하중 쌍·설계안 쌍 비교 문장)을 먼저, 없으면 칸 2개가 같은 문장 */
export function sentenceForPair(doc: XcompareOut, keys: string[]): XcompareSentence | undefined {
  if (keys.length < 2) return undefined;
  const want = new Set(keys);
  const same = (ks: string[]) => ks.length === 2 && ks.every((k) => want.has(k));
  const ss = doc.summary.sentences;
  return ss.find((s) => (s.refs?.pairs ?? []).some((p) => same(pairCellKeys(doc, p)))) ?? ss.find((s) => same(refsToCells(doc, s)));
}

/** 비운 칸 사유 코드 → 칸 안 짧은 문구(코어 자원의 REASON_* 는 문장이라 칸에 안 맞음 — 칸용 문구는 여기 한 곳). 모르는 코드 = "제외" */
export const SKIP_SHORT: Record<string, string> = {
  XC_SIZE_MISMATCH: "크기 달라 제외",
  XC_MEMORY: "메모리 부족",
  XC_SOLVE_FAILED: "풀이 실패",
  XC_SOURCE_UNAVAILABLE: "출처 꺼짐",
  XC_NO_DESIGN: "설계안 없음",
  XC_NOT_IMPLEMENTED: "구현 중",
  XC_JIG_NO_SOURCE: "지그 자료 없음",
  XC_JIG_FAILED: "지그 풀이 실패",
  XC_JIG_BUDGET: "계산 상한",
};
export const skipShort = (code: string | undefined | null) => (code ? SKIP_SHORT[code] ?? "제외" : "");

/** 칸 종류(코어 코드) → 표시 낱말 */
export const KIND_LABEL: Record<string, string> = { own: "낙하 그대로", same_load: "같은 하중" };
/** 판정 코드(코어 verdict) → 표시 낱말(계약 §6.2 같음·비슷·다름) */
export const VERDICT_WORD: Record<string, string> = { same: "같음", similar: "비슷", diff: "다름" };

/** 칸 라벨 = 코어 cells[].label(보고서 그림 제목과 같은 글자). 옛 문서(라벨 없음)는 "하중 × 설계안" */
export function cellLabel(doc: XcompareOut, load: string, design: string): string {
  const c = findCell(doc, load, design);
  if (c?.label) return c.label;
  const l = doc.loads.find((x) => x.id === load)?.label ?? load;
  const d = doc.designs.find((x) => x.id === design)?.label ?? design;
  return `${l} × ${d}`;
}

/** 그림 제목 = 종류 · 칸 라벨 */
export function figTitle(kindLabel: string, label: string): string {
  return `${kindLabel} · ${label}`;
}

/** 강성 C 토글 툴팁(출처별, 계약 §8.3). 키 = 문서 source, 모르면 전 노드 문구 */
export const METRIC_C_TIP_DEFAULT = "컴플라이언스 — 작을수록 강함";
const METRIC_C_TIP_JIG = "지그 경계 컴플라이언스(받침 일 포함) — 작을수록 강함";
export const METRIC_C_TIP: Record<string, string> = {
  full: METRIC_C_TIP_DEFAULT,
  jig_disp: METRIC_C_TIP_JIG,
  jig_spring: METRIC_C_TIP_JIG,
};
