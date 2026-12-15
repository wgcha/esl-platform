// 종합분석 v2 화면 공용 도우미(계약 esl_library_analysis_v2.md §7.4). 문장·판정 낱말은 만들지 않는다 — API 문자열을 그대로 쓴다.
import type { XcompareCell, XcompareOut, XcomparePairDesign, XcomparePairLoad, XcompareSentence } from "../../../api/types";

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

/** 문장 refs → 쌍 비교에 올릴 칸 키 ≤ 2개. cells 가 2개 이상이면 앞 둘, 아니면 pairs 에서 유도(하중 쌍 = 기준 설계안 위, 설계안 쌍 = 같은 하중) */
export function refsToCells(doc: XcompareOut, s: XcompareSentence): string[] {
  const cs = s.refs?.cells ?? [];
  if (cs.length >= 2) return cs.slice(0, 2);
  for (const p of s.refs?.pairs ?? []) {
    const parts = p.split(":");
    if (parts.length === 2) return [cellKey(parts[0], doc.base_design), cellKey(parts[1], doc.base_design)];
    if (parts.length === 3) return [cellKey(parts[0], parts[1]), cellKey(parts[0], parts[2])];
  }
  return cs.slice(0, 1);
}

/** 문장 refs 가 가리키는 모든 칸(행렬에서 연하게 표시) */
export function refsAllCells(doc: XcompareOut, s: XcompareSentence): string[] {
  const out = new Set<string>(s.refs?.cells ?? []);
  for (const p of s.refs?.pairs ?? []) {
    const parts = p.split(":");
    if (parts.length === 2) parts.forEach((l) => out.add(cellKey(l, doc.base_design)));
    if (parts.length === 3) {
      out.add(cellKey(parts[0], parts[1]));
      out.add(cellKey(parts[0], parts[2]));
    }
  }
  return [...out];
}

/** 처음 보이는 쌍: S-PAIR 문장 → 쌍을 낼 수 있는 첫 문장 → 기준 설계안 열의 첫 두 하중 */
export function defaultPair(doc: XcompareOut): { cells: string[]; sentence: string | null } {
  const ss = doc.summary?.sentences ?? [];
  const order = [...ss.filter((s) => s.id === "S-PAIR"), ...ss.filter((s) => s.id !== "S-PAIR")];
  for (const s of order) {
    const c = refsToCells(doc, s);
    if (c.length >= 2) return { cells: c, sentence: s.id };
  }
  const base = doc.base_design;
  const cells = doc.loads.slice(0, 2).map((l) => cellKey(l.id, base));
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

/** 고른 두 칸에 해당하는 문장 1개(refs 의 칸 또는 쌍이 같은 것) */
export function sentenceForPair(doc: XcompareOut, keys: string[]): XcompareSentence | undefined {
  if (keys.length < 2) return undefined;
  const want = new Set(keys);
  return doc.summary.sentences.find((s) => {
    const cs = s.refs?.cells ?? [];
    if (cs.length >= 2 && cs.every((k) => want.has(k)) && keys.every((k) => cs.includes(k))) return true;
    const derived = refsToCells(doc, s);
    return derived.length === 2 && derived.every((k) => want.has(k)) && s.id !== "S-LIMIT";
  });
}

/** 비운 칸 사유 코드 → 칸 안 짧은 문구(코어 자원의 REASON_* 는 문장이라 칸에 안 맞음 — 칸용 문구는 여기 한 곳). 모르는 코드 = "제외" */
export const SKIP_SHORT: Record<string, string> = {
  XC_SIZE_MISMATCH: "크기 달라 제외",
  XC_MEMORY: "메모리 부족",
  XC_SOLVE_FAILED: "풀이 실패",
  XC_SOURCE_UNAVAILABLE: "출처 꺼짐",
  XC_NO_DESIGN: "설계안 없음",
  XC_NOT_IMPLEMENTED: "구현 중",
};
export const skipShort = (code: string | undefined | null) => (code ? SKIP_SHORT[code] ?? "제외" : "");

/** 그림 제목 — 설계안 라벨이 하중 라벨에 이미 들어 있으면(앞부분 겹침) 생략 */
export function figTitle(kindLabel: string, loadLabel: string, designLabel: string): string {
  return designLabel && !loadLabel.includes(designLabel) ? `${kindLabel} · ${loadLabel} · ${designLabel}` : `${kindLabel} · ${loadLabel}`;
}
