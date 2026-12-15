// v0.25.3 종합분석 v2 목(계약 esl_library_analysis_v2.md §7.1 예시 꼴) — xcompare.json · fields 응답. 숫자·문장은 시연용 고정값(코어가 만든 글자라고 가정).
import type { XcompareBrief, XcompareCell, XcompareCol, XcompareFieldCell, XcompareFieldsOut, XcompareOut, XcomparePairDesign, XcomparePairLoad, XcompareRow, XcompareSentence } from "../api/types";

export const XC_GRID = { nx: 24, ny: 14 };

const DESIGNS = [
  { id: "d-v072", label: "75QN80H · v072", version: "v072" },
  { id: "d-v073", label: "75QN80H · v073", version: "v073" },
  { id: "d-v074", label: "75QN80H · v074", version: "v074" },
];
const LOADS = [
  { id: "le-1", label: "75QN80H · v072 · 꼭지점 Scene 3 · FRB", design: "d-v072", cluster: 0, verdict: "PASS", sum: 2.31e6 },
  { id: "le-2", label: "75QN80H · v072 · 모서리 Scene 5 · FB", design: "d-v072", cluster: 0, verdict: "PASS", sum: 2.02e6 },
  { id: "le-3", label: "75QN80H · v073 · 꼭지점 Scene 3 · FRB", design: "d-v073", cluster: 1, verdict: "CONDITIONAL", sum: 2.16e6 },
  { id: "le-4", label: "75QN80H · v074 · 면 Scene 1 · B", design: "d-v074", cluster: 2, verdict: "PASS", sum: 1.4e6 },
];
// 칸 값(C, umax): 설계안마다 하중 의존이 다르게 — 하중 le-2 에서는 v074 가, 나머지는 v073 이 유리
const BASE_C: Record<string, number[]> = { "le-1": [10.0, 7.2, 8.9], "le-2": [8.0, 7.9, 5.9], "le-3": [9.0, 6.1, 9.4], "le-4": [5.0, 4.7, 4.1] };
const BASE_U: Record<string, number[]> = { "le-1": [3.2, 2.5, 3.1], "le-2": [2.6, 2.7, 2.0], "le-3": [3.0, 2.2, 3.4], "le-4": [1.6, 1.5, 1.3] };
const ZONES = ["왼쪽 아래", "가운데 아래", "오른쪽 아래", "왼쪽", "가운데", "오른쪽", "왼쪽 위", "가운데 위", "오른쪽 위"];
const MODES = ["굽힘", "뒤틀림", "국부 변형"];

export const XC_KEY = (l: string, d: string) => `${l}:${d}`;

export function makeXcompare(): XcompareOut {
  const base = DESIGNS[0].id;
  const cells: XcompareCell[] = [];
  LOADS.forEach((l, li) =>
    DESIGNS.forEach((d, di) => {
      const C = BASE_C[l.id][di];
      const u = BASE_U[l.id][di];
      const xi = 0.2 + 0.25 * ((li + di) % 3);
      const eta = 0.25 + 0.25 * ((li * 2 + di) % 3);
      const own = l.design === d.id;
      // le-4 의 v073 칸은 크기가 달라 비운 칸(사유 시연)
      if (l.id === "le-4" && d.id === "d-v073")
        cells.push({ load: l.id, design: d.id, relation: "size", kind: "같은 하중", C: null, umax: null, umax_at: null, mode: null, rel_C: null, rel_u: null, reaction_rel: null, skipped: { code: "XC_SIZE_MISMATCH", text: "모델 크기가 달라 같은 하중을 줄 수 없어 비웠습니다" } });
      else
        cells.push({
          load: l.id,
          design: d.id,
          relation: own ? "self" : "topo",
          kind: own ? "낙하 그대로" : "같은 하중",
          C,
          umax: u,
          umax_at: { xi, eta, zone: ZONES[Math.min(2, Math.floor(eta * 3)) * 3 + Math.min(2, Math.floor(xi * 3))] },
          mode: { bend: 0.6 - 0.1 * di, twist: 0.25 + 0.05 * di, dent: 0.15 + 0.05 * di, name: MODES[di % 3] },
          rel_C: C / BASE_C[l.id][0] - 1,
          rel_u: u / BASE_U[l.id][0] - 1,
          reaction_rel: 1e-9,
        });
    }),
  );
  const rows: XcompareRow[] = LOADS.map((l) => {
    const ok = cells.filter((c) => c.load === l.id && c.C != null);
    const byC = [...ok].sort((a, b) => a.C! - b.C!);
    const byU = [...ok].sort((a, b) => a.umax! - b.umax!);
    return { load: l.id, order: byC.map((c) => c.design), best: byC[0].design, best_u: byU[0].design };
  });
  const cols: XcompareCol[] = DESIGNS.map((d) => {
    const ok = cells.filter((c) => c.design === d.id && c.C != null);
    const wc = [...ok].sort((a, b) => b.C! - a.C!)[0];
    const wu = [...ok].sort((a, b) => b.umax! - a.umax!)[0];
    const bc = cells.filter((c) => c.design === base && c.C != null).sort((a, b) => b.C! - a.C!)[0];
    const bu = cells.filter((c) => c.design === base && c.umax != null).sort((a, b) => b.umax! - a.umax!)[0];
    return { design: d.id, worst_load: wc.load, worst_load_u: wu.load, C_worst: wc.C, umax_worst: wu.umax, rel_C_worst: wc.C! / bc.C! - 1, rel_u_worst: wu.umax! / bu.umax! - 1 };
  });
  const pairs_load: XcomparePairLoad[] = [];
  for (let i = 0; i < LOADS.length; i++)
    for (let j = i + 1; j < LOADS.length; j++)
      pairs_load.push({
        a: LOADS[i].id,
        b: LOADS[j].id,
        cos: 0.97 - 0.05 * (j - i) ** 2,
        force_ratio: 0.8 + 0.1 * (j - i),
        center_a: [0.3, 0.4],
        center_b: [0.3 + 0.1 * (j - i), 0.4],
        shift: 0.1 * (j - i),
        conc_a: 0.5,
        conc_b: 0.5 + 0.05 * j,
        mac: Math.max(0.4, 0.95 - 0.07 * (j - i) ** 2),
        cluster_same: LOADS[i].cluster === LOADS[j].cluster,
        same_scene: i === 0 && j === 2,
        verdict: { pattern: j - i === 1 ? "비슷" : "다름", mode: j - i === 1 ? "비슷" : "다름" },
      });
  const pairs_design: XcomparePairDesign[] = [
    { load: "le-2", a: "d-v072", b: "d-v074", mac: 0.62, mode_delta: { bend: -0.2, twist: 0.1, dent: 0.1 }, umax_shift: 0.3, verdict: { mode: "다름" } },
    { load: "le-1", a: "d-v072", b: "d-v073", mac: 0.93, mode_delta: { bend: -0.1, twist: 0.05, dent: 0.05 }, umax_shift: 0.05, verdict: { mode: "같음" } },
  ];
  const sentences: XcompareSentence[] = [
    { id: "S-SCOPE", level: "info", code: "SCOPE", text: "하중 4개(낙하 씬)를 설계안 3개에 똑같이 주고 비교했습니다. 기준은 75QN80H · v072 입니다.", refs: { cells: [], pairs: [] } },
    { id: "S-BEST", level: "good", code: "BEST", text: "75QN80H · v073 이 가장 유리합니다 — 가장 불리한 하중(75QN80H · v072 · 꼭지점 Scene 3 · FRB)에서도 기준보다 최대 변위가 31 % 작고 컴플라이언스(작을수록 강함)가 28 % 낮습니다.", refs: { cells: ["le-1:d-v073", "le-1:d-v072"], pairs: [] } },
    { id: "S-FLIP", level: "warn", code: "RANK_FLIP", text: "하중에 따라 순위가 바뀝니다 — 75QN80H · v072 · 모서리 Scene 5 · FB 에서는 v074, 75QN80H · v072 · 꼭지점 Scene 3 · FRB 에서는 v073 이 유리합니다.", refs: { cells: ["le-2:d-v074", "le-1:d-v073"], pairs: [] } },
    { id: "S-WLOAD", level: "info", code: "WORST_LOAD", text: "가장 불리한 하중은 75QN80H · v073 · 꼭지점 Scene 3 · FRB 입니다 — 최대 변위 3.4 mm 가 오른쪽 위에서 생기고 굽힘이 주됩니다.", refs: { cells: ["le-3:d-v074"], pairs: [] } },
    { id: "S-PAIR", level: "info", code: "PAIR_similar_similar", text: "75QN80H · v072 · 꼭지점 Scene 3 · FRB 와 75QN80H · v072 · 모서리 Scene 5 · FB 는 하중 패턴이 비슷하지만(cos 0.92) 뒤쪽이 가운데 아래에 더 집중됩니다.", refs: { cells: ["le-1:d-v072", "le-2:d-v072"], pairs: ["le-1:le-2"] } },
    { id: "S-DMODE", level: "warn", code: "DESIGN_MODE_CHANGED", text: "75QN80H · v072 와 v074 는 변형 모드가 달라지고(MAC 0.62) 국부 변형 성분이 늘어납니다.", refs: { cells: [], pairs: ["le-2:d-v072:d-v074"] } },
    { id: "S-TRUST", level: "warn", code: "TRUST_VERDICT", text: "조건부 PASS 하중 1개가 포함되어 있습니다.", refs: { cells: ["le-3:d-v073"], pairs: [] } },
  ];
  return {
    schema: "esl/xcompare/1",
    created_at: "2026-12-15T05:10:00Z",
    status: "ok",
    reason: null,
    source: "full",
    base_design: base,
    inputs: { entry_ids: LOADS.map((l) => l.id), mesh_sha256: DESIGNS.map((d) => d.id), cfg_sha256: "0".repeat(64) },
    designs: DESIGNS.map((d, i) => ({ id: d.id, label: d.label, mesh_sha256: `${i}`.repeat(64), topo_sha256: "a".repeat(64), entry_id: LOADS.find((l) => l.design === d.id)!.id, n_nodes: 220000 - 1000 * i, version: d.version, product: "75QN80H" })),
    loads: LOADS.map((l) => ({ id: l.id, label: l.label, scene_key: l.id, design: l.design, verdict: l.verdict, cluster: l.cluster, sum_abs_f: l.sum })),
    cells,
    rows,
    cols,
    own: [{ scene_key: "corner|3", label: "꼭지점 Scene 3", cells: [{ design: "d-v072", load: "le-1", umax: 3.2, C: 10 }, { design: "d-v073", load: "le-3", umax: 2.2, C: 6.1 }], rel_u: -0.31, rel_C: -0.39 }],
    pairs_load,
    pairs_design,
    summary: { sentences, limit: "전 노드 등가하중을 같은 크기로 준 선형 정적 비교입니다 — 순위를 보는 용도이며 값 자체는 낙하 결과가 아닙니다." },
    thresholds: { sig_pct: 5, cos_diff: 0.8, mac_same: 0.9, mac_diff: 0.7 },
    cut: { loads: [], designs: [] },
    stats: { n_factorizations: 3, n_solves: 11, seconds: 4.2 },
    warnings: [],
  };
}

export function makeXcBrief(doc: XcompareOut = makeXcompare()): XcompareBrief {
  return { status: doc.status, n_loads: doc.loads.length, n_designs: doc.designs.length, base_design: doc.base_design, headline: doc.summary.sentences[0]?.text ?? null };
}

function field(doc: XcompareOut, load: string, design: string): XcompareFieldCell {
  const { nx, ny } = XC_GRID;
  const c = doc.cells.find((x) => x.load === load && x.design === design)!;
  const li = Math.max(0, doc.loads.findIndex((l) => l.id === load));
  const di = Math.max(0, doc.designs.findIndex((d) => d.id === design));
  const sign = li % 2 === 0 ? 1 : -1;
  const F_n: number[][] = [];
  const F_xi: number[][] = [];
  const F_eta: number[][] = [];
  const u: number[][] = [];
  const scale = 1200 * (c.C ?? 1);
  const uAt = c.umax_at ?? { xi: 0.5, eta: 0.5 };
  for (let i = 0; i < nx; i++) {
    F_n.push([]);
    F_xi.push([]);
    F_eta.push([]);
    u.push([]);
    for (let j = 0; j < ny; j++) {
      const x = (i + 0.5) / nx;
      const y = (j + 0.5) / ny;
      const g1 = Math.exp(-((x - 0.2 - 0.1 * li) ** 2 + (y - 0.3) ** 2) / 0.02);
      const g2 = Math.exp(-((x - 0.8) ** 2 + (y - 0.7 - 0.05 * di) ** 2) / 0.03);
      F_n[i].push(sign * scale * (g1 - 0.6 * g2));
      F_xi[i].push(scale * 0.3 * (g1 + g2) * Math.cos(2 * x + li));
      F_eta[i].push(scale * 0.3 * (g1 + g2) * Math.sin(3 * y));
      u[i].push((c.umax ?? 1) * Math.exp(-((x - uAt.xi) ** 2 + (y - uAt.eta) ** 2) / 0.12));
    }
  }
  return { load, design, F_n, F_xi, F_eta, u, pin: c.umax_at ? { xi: c.umax_at.xi, eta: c.umax_at.eta } : null, outline: [[0, 0, 1, 0], [1, 0, 1, 1], [1, 1, 0, 1], [0, 1, 0, 0]] };
}

/** GET …/xcompare/fields?cells=… — range 는 요청 칸 공통 최대 */
export function makeXcFields(doc: XcompareOut, keys: string[]): XcompareFieldsOut {
  const cells = keys.map((k) => {
    const i = k.lastIndexOf(":");
    return field(doc, k.slice(0, i), k.slice(i + 1));
  });
  let F = 0;
  let u = 0;
  for (const c of cells) for (let i = 0; i < c.F_n.length; i++) for (let j = 0; j < c.F_n[i].length; j++) {
    F = Math.max(F, Math.abs(c.F_n[i][j]));
    u = Math.max(u, c.u[i][j]);
  }
  return { grid: XC_GRID, range: { F, u }, cells };
}
