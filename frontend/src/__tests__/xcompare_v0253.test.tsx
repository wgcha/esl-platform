// v0.25.3 F1 — 종합분석 v2 화면(계약 esl_library_analysis_v2.md §10.5 V-0253-32~37) + 통합 V-0253-30(목 = 실제 코어 산출물)
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { renderApp } from "../test/render";
import { css, cssGradient, mapFor, srgb, textOn } from "../lib/colormap";
import { makeXcBrief, makeXcFields, makeXcompare } from "../mock/xcmock";
import { designChoices } from "../pages/library/AnalysisNew";
import { cellKey, cellLabel, defaultPair, figTitle, pctText, refsAllCells, refsToCells, relToT } from "../pages/library/xcompare/util";
import { GridFigure } from "../pages/library/xcompare/GridFigure";
import type { EntryOut, XcompareFieldsOut, XcompareOut } from "../api/types";

afterEach(cleanup);
const URL_ = "/p/p-body/library/analyses/an-1";
const xc = (d?: XcompareOut) => renderApp(URL_, "power", (s) => s.demoXcompare(d));
const doc = makeXcompare();
const REPO = path.resolve(__dirname, "../../..");
const FX = path.join(REPO, "tests", "library", "fixtures", "xcompare");
// fixture: 하중 A·B 는 설계안 D1(v001, 기준), 하중 C 는 D2(v002). 모든 하중에서 D2 가 유리.
const [LA, LB, LC] = doc.loads.map((l) => l.id);
const [D1, D2] = doc.designs.map((d) => d.id);
const cellOf = (l: string, d: string) => doc.cells.find((c) => c.load === l && c.design === d)!;
const sent = (id: string) => doc.summary.sentences.find((s) => s.id === id)!;

describe("V-0253-30 목 = 실제 코어 산출물(가정 대조)", () => {
  it("목 fixture = 코어 fixture 바이트 · fields range 규칙 = 코어 fields", () => {
    for (const n of ["xcompare.json", "xcompare_fields.json"])
      expect(readFileSync(path.resolve(__dirname, "../mock/fixtures", n), "utf8"), n).toBe(readFileSync(path.join(FX, n), "utf8"));
    const ex = JSON.parse(readFileSync(path.join(FX, "fields_example.json"), "utf8")) as XcompareFieldsOut;
    const got = makeXcFields(doc, ex.cells.map((c) => cellKey(c.load, c.design)));
    expect(got).toEqual(ex);
  });
  it("refs = 칸 [하중, 설계안] · 쌍 {kind, …} → 있는 칸 · cluster 0 기반 · rel 비율 · 설계안 id = base_design = cells.design", () => {
    const keys = new Set(doc.cells.map((c) => cellKey(c.load, c.design)));
    for (const s of doc.summary.sentences) {
      for (const c of s.refs.cells) expect(Array.isArray(c) && c.length === 2, s.id).toBe(true);
      for (const p of s.refs.pairs) expect(["load", "design"]).toContain(p.kind);
      for (const k of [...refsToCells(doc, s), ...refsAllCells(doc, s)]) expect(keys.has(k), `${s.id} ${k}`).toBe(true);
    }
    expect(refsToCells(doc, sent("S-PAIR"))).toEqual([cellKey(LA, D1), cellKey(LB, D1)]);
    expect(defaultPair(doc)).toEqual({ cells: [cellKey(LA, D1), cellKey(LB, D1)], sentence: "S-PAIR" });
    expect(Math.min(...doc.loads.map((l) => l.cluster ?? 99))).toBe(0);
    const c = cellOf(LA, D2);
    expect(Math.abs(c.rel_C! - (c.C! / cellOf(LA, D1).C! - 1))).toBeLessThan(1e-12);
    expect(doc.designs.map((d) => d.id)).toContain(doc.base_design);
    expect(new Set(doc.cells.map((x) => x.design))).toEqual(new Set(doc.designs.map((d) => d.id)));
    expect(doc.summary.limit?.id).toBe("S-LIMIT");
    expect(makeXcBrief(doc).headline).toBe(sent("S-BEST").text);
  });
  it("라벨: 설계안 = 버전만 · 하중 = 씬 라벨(모델 이름 없음) · 칸 라벨 = 코어 cells[].label", () => {
    expect(doc.designs.map((d) => d.label)).toEqual(doc.designs.map((d) => d.version));
    for (const l of doc.loads) for (const d of doc.designs) expect(l.label).not.toContain(d.product ?? "@@");
    expect(cellLabel(doc, LA, D2)).toBe(cellOf(LA, D2).label);
    expect(figTitle("하중", "x")).toBe("하중 · x");
  });
});

describe("V-0253-32 요약 카드", () => {
  it("문장 순서·수준 띠 = API 글자 그대로, 문장을 누르면 행렬·쌍이 선택됨", async () => {
    xc();
    const box = await screen.findByTestId("xc-summary");
    const items = within(box).getAllByTestId("xc-sentence");
    expect(items.map((li) => li.textContent)).toEqual(doc.summary.sentences.map((s) => s.text));
    expect(items.map((li) => li.getAttribute("data-level"))).toEqual(doc.summary.sentences.map((s) => s.level));
    const at = (id: string) => items[doc.summary.sentences.findIndex((s) => s.id === id)];
    expect(at("S-BEST").className).toContain("ok"); // good → 기존 ok 톤
    expect(at("S-TRUST").className).toContain("warn");
    expect(screen.getByTestId("xc-limit").textContent).toBe(doc.summary.limit!.text);
    // 기본 = S-PAIR 쌍(하중 쌍 → 기준 설계안 위)
    await waitFor(() => expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe(`${LA}:${D1},${LB}:${D1}`));
    // S-OWN 누름 → 같은 씬의 두 설계안 칸, 칸 강조
    fireEvent.click(within(at("S-OWN")).getByRole("button"));
    await waitFor(() => expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe(`${LA}:${D1},${LC}:${D2}`));
    const cell = document.querySelector(`[data-cell="${LC}:${D2}"]`) as HTMLElement;
    expect(cell.className).toContain("sel");
    expect(cell.className).toContain("hl");
    // S-BEST → 같은 하중의 두 설계안
    fireEvent.click(within(at("S-BEST")).getByRole("button"));
    await waitFor(() => expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe(`${LA}:${D1},${LA}:${D2}`));
  });
});

describe("V-0253-33 행렬", () => {
  it("토글 C ↔ umax · ● 위치 · 칸 색 방향 · 라벨", async () => {
    xc();
    const m = await screen.findByTestId("xc-matrix");
    const cell = (l: string, d: string) => m.querySelector(`[data-cell="${l}:${d}"]`) as HTMLElement;
    // 머리 = 설계안 라벨(버전), 행 = 하중 라벨
    for (const d of doc.designs) expect(m.querySelector(`th[data-design="${d.id}"]`)!.textContent).toContain(d.label);
    for (const l of doc.loads) expect(m.querySelector(`tr[data-load="${l.id}"] .xc-load-name`)!.textContent).toBe(l.label);
    expect(m.querySelector(`tr[data-load="${LA}"]`)!.textContent).toContain("패턴 묶음 C1"); // cluster 0 기반
    // C: 모든 하중의 best = D2
    for (const l of [LA, LB, LC]) expect(cell(l, D2).getAttribute("data-best")).toBe("true");
    expect(m.querySelectorAll('[data-best="true"]').length).toBe(doc.loads.length);
    // 기준 열은 "기준", 개선 칸 = − 부호 · 파랑 쪽(t<0.5)
    expect(cell(LA, D1).textContent).toContain("기준");
    const imp = cell(LA, D2);
    const c = cellOf(LA, D2);
    expect(imp.textContent).toContain(pctText(c.rel_C));
    expect(pctText(c.rel_C)).toBe("−16%");
    expect(Number(imp.getAttribute("data-t"))).toBeLessThan(0.5);
    expect(imp.style.background.replace(/ /g, "")).toBe(css(mapFor("div"), relToT(c.rel_C!)));
    const bg = srgb(mapFor("div"), relToT(c.rel_C!));
    expect(imp.style.color.replace(/ /g, "")).toBe(textOn(bg));
    expect(imp.getAttribute("title")).toContain(c.label!); // 툴팁 = 칸 라벨 · 종류 · 모드 · 구역(코어 낱말)
    expect(imp.getAttribute("title")).toContain(c.mode!.label);
    // 최악 하중 기준 줄
    expect(within(screen.getByTestId("xc-worst-row")).getByText("최악 하중 기준")).toBeTruthy();
    // 토글: umax
    fireEvent.click(screen.getByRole("button", { name: "변형 umax" }));
    expect(m.getAttribute("data-metric")).toBe("u");
    expect(cell(LB, D2).getAttribute("data-best")).toBe("true");
    expect(cell(LA, D2).textContent).toContain(pctText(c.rel_u));
    fireEvent.click(screen.getByRole("button", { name: "강성 C" }));
    expect(m.getAttribute("data-metric")).toBe("C");
  });
  it("악화 칸 = + · 빨강 쪽 · 비운 칸 사유(코어 문서를 고쳐 끼움)", async () => {
    const d = makeXcompare();
    const w = d.cells.find((x) => x.load === LC && x.design === D2)!;
    w.rel_C = 0.04;
    const e = d.cells.find((x) => x.load === LB && x.design === D2)!;
    Object.assign(e, { C: null, umax: null, rel_C: null, rel_u: null, mode: null, umax_at: null, skipped: { code: "XC_SIZE_MISMATCH", text: "크기(인치)가 다른 모델이라 같은 하중을 주지 않음" } });
    xc(d);
    const m = await screen.findByTestId("xc-matrix");
    const cell = (l: string, dd: string) => m.querySelector(`[data-cell="${l}:${dd}"]`) as HTMLElement;
    expect(cell(LC, D2).textContent).toContain("+4%");
    expect(Number(cell(LC, D2).getAttribute("data-t"))).toBeGreaterThan(0.5);
    const empty = cell(LB, D2);
    expect(empty.getAttribute("data-empty")).toBe("true");
    // 툴팁 = 사용자 문구만, 코드는 개발자용 data 속성(Verifier Minor 6)
    expect(empty.getAttribute("title")).toBe(`${e.label} — 크기(인치)가 다른 모델이라 같은 하중을 주지 않음`);
    expect(empty.getAttribute("data-code")).toBe("XC_SIZE_MISMATCH");
    expect(empty.textContent).toContain("크기 달라 제외");
    expect(empty.textContent).not.toContain("XC_");
    expect(empty.getAttribute("title")).not.toMatch(/[A-Z]+_[A-Z_]+/);
  });
  it("칸 2개를 눌러 쌍을 고름(세 번째 누름 = 앞 칸 교체)", async () => {
    xc();
    const m = await screen.findByTestId("xc-matrix");
    const pair = () => screen.getByTestId("xc-pair").getAttribute("data-cells");
    const click = (k: string) => fireEvent.click(m.querySelector(`[data-cell="${k}"]`)!);
    click(`${LA}:${D2}`); // 기본 쌍(A·B on D1)에 더함 → 앞 칸 교체
    await waitFor(() => expect(pair()).toBe(`${LB}:${D1},${LA}:${D2}`));
    click(`${LC}:${D2}`);
    await waitFor(() => expect(pair()).toBe(`${LA}:${D2},${LC}:${D2}`));
  });
});

describe("V-0253-34 쌍 그림", () => {
  it("두 칸 같은 색 범위 · 범례 방향 · 색 = colormap 역할 · 그림 제목 = 칸 라벨", async () => {
    xc();
    await screen.findByTestId("xc-matrix");
    const loads = await screen.findAllByTestId("xc-fig-load");
    const disps = await screen.findAllByTestId("xc-fig-disp");
    expect(loads).toHaveLength(2);
    expect(disps).toHaveLength(2);
    const want = makeXcFields(doc, [`${LA}:${D1}`, `${LB}:${D1}`]);
    expect(loads[0].getAttribute("data-range")).toBe(loads[1].getAttribute("data-range"));
    expect(Number(loads[0].getAttribute("data-range"))).toBeCloseTo(want.range.F, 6);
    expect(disps[0].getAttribute("data-range")).toBe(disps[1].getAttribute("data-range"));
    expect(Number(disps[0].getAttribute("data-range"))).toBeCloseTo(want.range.u, 6);
    expect(loads[0].getAttribute("data-role")).toBe("div");
    expect(disps[0].getAttribute("data-role")).toBe("seq");
    expect(loads[0].querySelector("figcaption")!.textContent).toBe(figTitle("하중", cellOf(LA, D1).label!));
    expect(disps[1].querySelector("figcaption")!.textContent).toBe(figTitle("변형", cellOf(LB, D1).label!));
    // 외곽선 = 코어 outline 선분 수
    expect(loads[0].querySelectorAll("line.xc-outline").length).toBe(want.cells[0].outline.length);
    // 그림 칸 색 = 역할 지도 (변형 최댓값 칸 = seq t=1 = 높음)
    const top = want.cells.findIndex((c) => Math.max(...c.u.flat()) === want.range.u);
    const fills = [...disps[top].querySelectorAll("svg > rect:not(.outline)")].map((r) => r.getAttribute("fill"));
    expect(fills).toContain(css(mapFor("seq"), 1) as string);
    const seq = mapFor("seq");
    const [r1, , b1] = srgb(seq, 1);
    expect(r1).toBeGreaterThan(b1); // 높음 = 빨강
    expect((screen.getByTestId("xc-ramp-disp") as HTMLElement).style.background.replace(/ /g, "")).toBe(cssGradient(mapFor("seq")).replace(/ /g, ""));
    expect((screen.getByTestId("xc-ramp-load") as HTMLElement).style.background.replace(/ /g, "")).toBe(cssGradient(mapFor("div")).replace(/ /g, ""));
    expect(screen.getByTestId("xc-legend-disp").textContent).toContain("높음 = 빨강");
    // 변위 단위 = 단위계에서 길이만(코어 inputs.length_unit — "Mg mm s" 가 아니라 "mm")
    expect(doc.inputs.length_unit).toBe("mm");
    expect(screen.getByTestId("xc-legend-disp").textContent).toContain(` ${doc.inputs.length_unit}`);
    expect(screen.getByTestId("xc-legend-disp").textContent).not.toContain(doc.inputs.units_label!);
    expect(screen.getAllByTestId("xc-pin").length).toBe(2);
    // 값 4개 + 쌍 문장 + 판정 낱말
    const pl = doc.pairs_load.find((p) => p.a === LA && p.b === LB)!;
    expect(screen.getByTestId("xc-v-cos").textContent).toBe(pl.cos!.toFixed(2));
    expect(screen.getByTestId("xc-v-mac").textContent).toBe(pl.mac!.toFixed(2));
    expect(screen.getByTestId("xc-values").textContent).toContain("다름");
    expect(screen.getByTestId("xc-v-mode").textContent).toBe(`${cellOf(LA, D1).mode!.label} → ${cellOf(LB, D1).mode!.label}`);
    expect(screen.getByTestId("xc-pair-sentence").textContent).toBe(sent("S-PAIR").text);
  });
  it("정적: xcompare 소스에 색 리터럴 없음(lint)", () => {
    const dirs = [path.resolve(__dirname, "../pages/library/xcompare")];
    for (const d of dirs)
      for (const f of readdirSync(d)) {
        const t = readFileSync(path.join(d, f), "utf8");
        expect(t, f).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
        expect(t, f).not.toMatch(/\brgba?\(\s*\d/);
        expect(t, f).not.toMatch(/\bhsla?\(/);
        expect(t, f).not.toMatch(/\[\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\]/);
      }
  });
});

describe("Verifier Minor 5·6 — 핀 잘림 · 원시 코드", () => {
  it("격자 가장자리 umax 핀도 viewBox 안(여백) — 하중·변형 그림 같은 여백", () => {
    const vals = [
      [1, 2],
      [3, 4],
      [5, 6],
    ];
    for (const pin of [
      { xi: 1, eta: 0 },
      { xi: 0, eta: 1 },
      { xi: 0.5, eta: 0.5 },
    ]) {
      const { container, unmount } = render(<GridFigure kind="disp" values={vals} range={6} pin={pin} label="t" />);
      const svg = container.querySelector("svg")!;
      const [x0, y0, w, h] = svg.getAttribute("viewBox")!.split(" ").map(Number);
      for (const c of container.querySelectorAll(".xc-pin circle")) {
        const cx = Number(c.getAttribute("cx"));
        const cy = Number(c.getAttribute("cy"));
        const r = Number(c.getAttribute("r"));
        expect(cx - r, JSON.stringify(pin)).toBeGreaterThanOrEqual(x0);
        expect(cy - r).toBeGreaterThanOrEqual(y0);
        expect(cx + r).toBeLessThanOrEqual(x0 + w);
        expect(cy + r).toBeLessThanOrEqual(y0 + h);
      }
      unmount();
    }
    const a = render(<GridFigure kind="load" values={[[1]]} range={1} label="a" />).container.querySelector("svg")!.getAttribute("viewBox");
    const b = render(<GridFigure kind="disp" values={[[1]]} range={1} pin={{ xi: 1, eta: 1 }} label="b" />).container.querySelector("svg")!.getAttribute("viewBox");
    expect(a).toBe(b);
  });
  it("경고 목록 = 코어 사용자 문구(text), 코드는 data 속성만", async () => {
    const d = makeXcompare();
    d.warnings = [
      { code: "REACTION_RESIDUAL", design: D1, load: LA, text: `${cellOf(LA, D1).label}: 지지 반력 잔차가 큽니다(상대 0.0123) — 이 칸은 조심해서 보세요.` },
      { code: "MAPPING_CONSERVATION", load: LB, text: "면 S5 · 3: 분석 격자로 옮긴 하중의 보존 오차가 큽니다(상대 0.00123).", detail: null },
      { code: "XC_DISP_FAILED", design: D2, text: "v002: 변위를 기준 설계안 노드로 옮기지 못해 변형 모양 비교(MAC)를 뺐습니다.", detail: "TRANSFER_FAILED: boom" },
    ];
    xc(d);
    const ul = await screen.findByTestId("xc-warnings");
    const lis = [...ul.querySelectorAll("li")];
    expect(lis.map((li) => li.textContent)).toEqual(d.warnings.map((w) => w.text));
    expect(ul.textContent).not.toMatch(/REACTION_RESIDUAL|MAPPING_CONSERVATION|XC_DISP_FAILED|TRANSFER_FAILED/);
    expect(lis.map((li) => li.getAttribute("data-code"))).toEqual(["REACTION_RESIDUAL", "MAPPING_CONSERVATION", "XC_DISP_FAILED"]);
    expect(lis[2].getAttribute("data-detail")).toBe("TRANSFER_FAILED: boom");
  });
  it("코어 fixture 문장 = 조사 붙여 씀(자원 문구 그대로 표시)", () => {
    const t = doc.summary.sentences.map((x) => x.text).join(" ");
    for (const bad of ["왼쪽 아래 에서", "v002 이", " 입니다", "))"]) expect(t).not.toContain(bad);
  });
});

describe("V-0253-35 옛 분석", () => {
  it("비교 요약 없음 1줄 + 지금 화면 그대로(접힘 요약·설정 · 파일 · 보고서 펼침)", async () => {
    const { container } = renderApp(URL_); // demoXcompare 없음 = 옛 분석 꼴
    expect((await screen.findByTestId("xc-none")).textContent).toContain("비교 요약 없음");
    expect(screen.queryByTestId("xcompare")).toBeNull();
    expect(container.querySelector(".xc-main")).toBeNull();
    expect(screen.getByText("요약·설정")).toBeTruthy();
    expect(screen.queryByText("상세 숫자")).toBeNull();
    expect(screen.queryByTestId("fold-report")).toBeNull();
    expect((screen.getByTestId("fold-summary") as HTMLDetailsElement).open).toBe(false);
    expect(await screen.findByTitle("종합분석 보고서")).toBeTruthy();
  });
});

describe("V-0253-36 레이아웃", () => {
  it("렌더 DOM: 요약 → [행렬 | 쌍] 한 줄 → 경고 → 접힘 3(닫힘) 순서 · 카드 몸통 = 스크롤 칸 · 행렬 칸 = 하중 × 설계안", async () => {
    const { container } = xc();
    const root = await screen.findByTestId("xcompare");
    await screen.findAllByTestId("xc-fig-load");
    // 1단: 요약 카드가 맨 앞, 문장 수 ≤ max_sentences(+ 한계 1줄은 목록 밖)
    const kids = [...root.children];
    expect(kids[0].querySelector('[data-testid="xc-summary"]')).toBeTruthy();
    expect(root.querySelectorAll('[data-testid="xc-sentence"]').length).toBeLessThanOrEqual(doc.thresholds.max_sentences as number);
    expect(within(screen.getByTestId("xc-summary")).getByTestId("xc-limit")).toBeTruthy();
    // 2·3단: .xc-main 한 줄에 카드 2개(왼쪽 = 행렬, 오른쪽 = 쌍) — 각 카드 몸통(.card-body)이 스크롤 칸
    const main = kids[1] as HTMLElement;
    expect(main.className).toContain("xc-main");
    const cards = [...main.children].filter((x) => x.classList.contains("card"));
    expect(cards).toHaveLength(2);
    expect(cards[0].querySelector('[data-testid="xc-matrix"]')).toBeTruthy();
    expect(cards[1].querySelector('[data-testid="xc-pair"]')).toBeTruthy();
    for (const c of cards) expect(c.querySelector(":scope > .card-body")).toBeTruthy();
    // 쌍 카드 = 그림 2 × 2 + 범례 + 값 4개
    expect(cards[1].querySelectorAll(".xc-pair-grid > *").length).toBe(4);
    expect(cards[1].querySelectorAll('[data-testid="xc-values"] > div').length).toBe(4);
    // 접힘 3개 = 비교 화면 뒤, 기본 닫힘
    const folds = ["fold-summary", "fold-files", "fold-report"].map((id) => screen.getByTestId(id) as HTMLDetailsElement);
    for (const f of folds) {
      expect(f.open).toBe(false);
      expect(root.compareDocumentPosition(f) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(container.querySelectorAll('[data-testid="xc-cell"]').length).toBe(doc.loads.length * doc.designs.length);
  });
  it("1~3단 = 요약 카드(내부 스크롤 ≤ 220px) → 행렬 5 : 쌍 7, 카드 안 스크롤(css 규칙)", async () => {
    xc();
    await screen.findByTestId("xcompare");
    const css_ = readFileSync(path.resolve(__dirname, "../pages/library/xcompare/xcompare.css"), "utf8");
    expect(css_).toMatch(/\.xc-summary\s*{[^}]*max-height:\s*220px;[^}]*overflow:\s*auto/);
    expect(css_).toMatch(/grid-template-columns:\s*minmax\(0,\s*5fr\)\s*minmax\(0,\s*7fr\)/);
    expect(css_).toMatch(/\.xc-main\s*{[^}]*height:\s*max\([^}]*100vh/);
    expect(css_).toMatch(/\.xc-main > \.card > \.card-body\s*{[^}]*overflow:\s*auto/);
    // 행 ≤ 12 · 열 ≤ 4 라 행렬 자체는 스크롤 없이 — 칸 수 = 하중 × 설계안
    expect(document.querySelectorAll('[data-testid="xc-cell"]').length).toBe(doc.loads.length * doc.designs.length);
  });
});

describe("V-0253-37 접힘·주 버튼·API", () => {
  it("접힘 3개 기본 닫힘 · 새 버튼 0(주 버튼 = 보고서 받기 1개)", async () => {
    const { container } = xc();
    await screen.findByTestId("xcompare");
    for (const id of ["fold-summary", "fold-files", "fold-report"]) expect((await screen.findByTestId(id) as HTMLDetailsElement).open).toBe(false);
    expect(screen.getByText("상세 숫자")).toBeTruthy();
    expect(container.querySelectorAll('[data-primary="true"]').length).toBe(0); // 보고서를 열기 전 — 새 주 버튼 없음
    const rep = screen.getByTestId("fold-report") as HTMLDetailsElement;
    rep.open = true;
    fireEvent(rep, new Event("toggle"));
    await screen.findByTitle("종합분석 보고서");
    await waitFor(() => expect(container.querySelectorAll('[data-primary="true"]').length).toBe(1));
  });
  it("기준 설계안 선택은 모델 버전이 2개 이상일 때만", () => {
    const e = (id: string, v: string) => ({ id, model: { name: "M", version: v }, scene: {} }) as unknown as EntryOut;
    expect(designChoices([e("a", "v1"), e("b", "v1")])).toEqual([]);
    expect(designChoices([e("a", "v1"), e("b", "v2"), e("c", "v2")])).toEqual([{ id: "a", label: "v1" }, { id: "b", label: "v2" }]); // 모델 1개 = 버전만
    const e2 = (id: string, n: string, v: string) => ({ id, model: { name: n, version: v }, scene: {} }) as unknown as EntryOut;
    expect(designChoices([e2("a", "M", "v1"), e2("b", "N", "v1")]).map((d) => d.label)).toEqual(["M · v1", "N · v1"]);
  });
  it("표시 서식", () => {
    expect(pctText(-0.123)).toBe("−12%");
    expect(pctText(0.004)).toBe("<1%");
    expect(pctText(null)).toBe("–");
    expect(figTitle("변형", "꼭지점 S3 · 146 × v074")).toBe("변형 · 꼭지점 S3 · 146 × v074");
  });
});
