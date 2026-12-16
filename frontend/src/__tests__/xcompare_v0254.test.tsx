// v0.25.4 F1 — 라이브러리 종합분석 출처 토글(계약 esl_library_xcompare_jig.md §8.3·§7·§11.2, V-0254-37~42)
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { renderApp } from "../test/render";
import { makeXcSourceDoc, makeXcSources } from "../mock/xcmock";
import { findCell, pctText } from "../pages/library/xcompare/util";
import type { XcompareOut, XcompareSourcesOut } from "../api/types";

afterEach(cleanup);
const URL_ = "/p/p-body/library/analyses/an-1";
const src = (idx?: XcompareSourcesOut, docs?: Record<string, XcompareOut>) => renderApp(URL_, "power", (s) => s.demoXcompareSources(idx, docs));
const full = makeXcSourceDoc("full")!;
const jig = makeXcSourceDoc("jig_spring")!;
const [LA, LB, LC] = full.loads.map((l) => l.id);
const [D1, D2] = full.designs.map((d) => d.id);
// 목 = 실제 코어 산출물(make_fixture.py --mock): 지그 스프링 = 하중 A·B 만(C 는 Case 없음 → 행 비움), 전 노드 = 세 하중 모두
const relC = (doc: XcompareOut, l: string, d: string) => pctText(findCell(doc, l, d)!.rel_C);
const sentences = async () => within(await screen.findByTestId("xc-summary")).getAllByTestId("xc-sentence").map((li) => li.textContent);

describe("V-0254-37 출처 토글", () => {
  it("2칸(글자 = 색인 label) · 처음 = result.xcompare.source · 누르면 요약·행렬·쌍 그림이 그 출처 문서로", async () => {
    src();
    const tg = await screen.findByTestId("xc-src-toggle");
    const btns = within(tg).getAllByRole("button");
    expect(btns.map((b) => b.textContent)).toEqual(makeXcSources().items.map((i) => i.label));
    const on = (k: string) => tg.querySelector(`[data-src="${k}"]`) as HTMLElement;
    expect(on("jig_spring").getAttribute("aria-pressed")).toBe("true");
    expect(await sentences()).toEqual(jig.summary.sentences.map((s) => s.text));
    const m = await screen.findByTestId("xc-matrix");
    const val = (l: string, d: string) => (m.querySelector(`[data-cell="${l}:${d}"]`) as HTMLElement).textContent;
    expect(relC(jig, LA, D2)).not.toBe(relC(full, LA, D2)); // 출처마다 다른 값(실제 산출물)
    expect(val(LA, D2)).toContain(relC(jig, LA, D2));
    await waitFor(() => expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe(`${LA}:${D1},${LB}:${D1}`));
    await screen.findAllByTestId("xc-fig-disp");
    fireEvent.click(on("full"));
    await waitFor(() => expect(on("full").getAttribute("aria-pressed")).toBe("true"));
    expect(await sentences()).toEqual([...full.summary.sentences.map((s) => s.text)]);
    expect(val(LA, D2)).toContain(relC(full, LA, D2));
    expect(val(LC, D1)).not.toContain("–"); // 전 노드 = 모든 하중 행이 채워짐
    // 고른 칸은 유지(전 노드에도 있음)
    expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe(`${LA}:${D1},${LB}:${D1}`);
    // 쌍 그림 = 그 출처의 필드(지그 보기에서 u 를 0.8 배로 둔 목 → 다른 범례 범위)
    await screen.findAllByTestId("xc-fig-disp");
    const rFull = screen.getByTestId("xc-legend-disp").getAttribute("data-range");
    fireEvent.click(on("jig_spring"));
    await waitFor(() => expect(on("jig_spring").getAttribute("aria-pressed")).toBe("true"));
    await waitFor(() => expect(screen.getByTestId("xc-legend-disp").getAttribute("data-range")).not.toBe(rFull));
  });
  it("status != ok 출처 = 칸 비활성 + 색인 reason.text 툴팁 · 고른 칸이 빈 칸이 되면 선택만 해제", async () => {
    const idx = makeXcSources();
    idx.effective = "full";
    idx.items[0].status = "skipped";
    idx.items[0].reason = { code: "XC_JIG_NO_SOURCE", text: "모든 하중에 지그 스프링 자료가 없습니다." };
    src(idx);
    const tg = await screen.findByTestId("xc-src-toggle");
    const b = tg.querySelector('[data-src="jig_spring"]') as HTMLButtonElement;
    expect(b.disabled).toBe(true);
    await waitFor(() => expect(b.getAttribute("title")).toBe("모든 하중에 지그 스프링 자료가 없습니다."));
    expect((tg.querySelector('[data-src="full"]') as HTMLElement).getAttribute("aria-pressed")).toBe("true");
    // 위 목은 jig 가 skipped 라 서버가 422 — 눌러도 바뀌지 않는다
    fireEvent.click(b);
    expect((tg.querySelector('[data-src="full"]') as HTMLElement).getAttribute("aria-pressed")).toBe("true");
  });
  it("지그 보기에서 빈 칸이 되는 선택은 해제된다", async () => {
    src();
    const tg = await screen.findByTestId("xc-src-toggle");
    const m = await screen.findByTestId("xc-matrix");
    fireEvent.click(tg.querySelector('[data-src="full"]') as HTMLElement);
    await waitFor(() => expect(tg.querySelector('[data-src="full"]')!.getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(m.querySelector(`[data-cell="${LC}:${D1}"]`) as HTMLElement); // 선택 [LA, LB] → [LB, LC]
    await waitFor(() => expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe(`${LB}:${D1},${LC}:${D1}`));
    fireEvent.click(tg.querySelector('[data-src="jig_spring"]') as HTMLElement);
    await waitFor(() => expect(tg.querySelector('[data-src="jig_spring"]')!.getAttribute("aria-pressed")).toBe("true"));
    expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe(`${LB}:${D1}`);
  });
});

describe("V-0254-38 색인 없음 = v0.25.3 DOM", () => {
  it("색인 없는 분석 · 출처 1개 → 토글 없음 · 래퍼 없음", async () => {
    renderApp(URL_, "power", (s) => s.demoXcompare());
    await screen.findByTestId("xc-matrix");
    expect(screen.queryByTestId("xc-src-toggle")).toBeNull();
    expect(document.querySelector(".xc-toggles")).toBeNull();
    expect(document.querySelectorAll(".xc-toggle").length).toBe(1);
    expect(screen.queryByTestId("xc-src-note")).toBeNull();
    cleanup();
    const idx = makeXcSources();
    idx.items = idx.items.slice(1);
    idx.order = ["full"];
    idx.effective = "full";
    renderApp(URL_, "power", (s) => s.demoXcompareSources(idx));
    await screen.findByTestId("xc-matrix");
    expect(screen.queryByTestId("xc-src-toggle")).toBeNull();
    expect(document.querySelectorAll(".xc-toggle").length).toBe(1);
  });
  it("전 노드 문서(source=full·키 없음 = 쿼리 없음) 강성 툴팁 = 전 노드 문구", async () => {
    renderApp(URL_, "power", (s) => s.demoXcompare());
    await screen.findByTestId("xc-matrix");
    expect(screen.getByRole("button", { name: "강성 C" }).getAttribute("title")).toBe("컴플라이언스 — 작을수록 강함");
  });
});

describe("V-0254-39 S-SRC 꼬리표", () => {
  it("전 노드 보기 = 색인 문장 1줄(목록 밖) · 지그 보기 = 목록 안 1번만(중복 없음)", async () => {
    const idx = makeXcSources();
    src(idx);
    const tg = await screen.findByTestId("xc-src-toggle");
    // 지그 보기: S-SRC 가 문서 목록에 있음 → 꼬리표 없음
    await sentences();
    await waitFor(() => expect(within(screen.getByTestId("xc-summary")).getAllByTestId("xc-sentence").some((li) => li.getAttribute("data-id") === "S-SRC")).toBe(true));
    expect(screen.queryByTestId("xc-src-note")).toBeNull();
    expect((await sentences()).filter((t) => t === idx.sentence!.text)).toHaveLength(1);
    fireEvent.click(tg.querySelector('[data-src="full"]') as HTMLElement);
    const note = await screen.findByTestId("xc-src-note");
    expect(note.textContent).toBe(idx.sentence!.text);
    expect(note.closest("ol")).toBeNull();
    expect(await sentences()).not.toContain(idx.sentence!.text);
  });
  it("색인 문장이 warn 이면 warn 띠", async () => {
    const idx = makeXcSources();
    idx.sentence = { ...idx.sentence!, level: "warn", code: "SRC_DIFF", text: "하중 출처에 따라 판정이 다릅니다." };
    src(idx, { full: full });
    const tg = await screen.findByTestId("xc-src-toggle");
    fireEvent.click(tg.querySelector('[data-src="full"]') as HTMLElement);
    const note = await screen.findByTestId("xc-src-note");
    expect(note.getAttribute("data-level")).toBe("warn");
    expect(note.className).toContain("warn");
  });
});

describe("V-0254-40 참고 칸 · 지그 자료 없는 행 · 강성 툴팁", () => {
  it("참고 칸 꼬리표 = jig_map.ref 칸만 · 툴팁 = 경고 문구 · 전 노드 보기엔 없음", async () => {
    // 실제 산출물은 참고 칸이 없다(같은 판 다른 분할 → 강제 부여 0) — cross 칸 하나를 참고 칸으로 고쳐 끼운다(코어 force_diag 꼴)
    const j = makeXcSourceDoc("jig_spring")!;
    expect(j.cells.filter((c) => c.jig_map?.ref)).toHaveLength(0);
    const c0 = findCell(j, LA, D2)!;
    expect(c0.relation).toBe("cross");
    c0.jig_map = { ...c0.jig_map!, ref: true, n_force: 1, n_far: 1, codes: ["JIG_GRID_TIE_FORCED", "JIG_GRID_TIE_FAR"] };
    j.warnings = [{ code: "JIG_GRID_TIE_FAR", load: LA, design: D2, text: "체결부 1곳을 12.5 mm 옮겨 강제로 붙였습니다." }];
    src(undefined, { jig_spring: j });
    const m = await screen.findByTestId("xc-matrix");
    const cell = (l: string, d: string) => m.querySelector(`[data-cell="${l}:${d}"]`) as HTMLElement;
    expect(within(m).getAllByTestId("xc-ref").map((e) => e.textContent)).toEqual(["참고"]);
    expect(cell(LA, D2).querySelector('[data-testid="xc-ref"]')).toBeTruthy();
    expect(cell(LB, D2).querySelector('[data-testid="xc-ref"]')).toBeNull(); // cross 이지만 참고 아님
    expect(cell(LA, D2).getAttribute("title")).toContain(j.warnings[0].text);
    expect(cell(LA, D2).getAttribute("title")).not.toContain("JIG_GRID");
    fireEvent.click(screen.getByRole("button", { name: "전 노드 ESL" }));
    await waitFor(() => expect(screen.queryByTestId("xc-ref")).toBeNull());
  });
  it("지그 자료 없는 하중 = 회색 행 + 사유 툴팁(글자 = 문서 문구, 코드는 data 속성)", async () => {
    src();
    const m = await screen.findByTestId("xc-matrix");
    const row = m.querySelector(`tr[data-load="${LC}"]`) as HTMLElement;
    expect(row.getAttribute("data-nosource")).toBe("true");
    const reason = jig.loads.find((l) => l.id === LC)!.jig!.reason!;
    expect(row.querySelector("th")!.getAttribute("title")).toBe(reason);
    const c = row.querySelector('[data-testid="xc-cell"]') as HTMLElement;
    expect(c.getAttribute("data-empty")).toBe("true");
    expect(c.getAttribute("data-code")).toBe("XC_JIG_NO_SOURCE");
    expect(c.getAttribute("title")).toContain("지그 스프링 결과가 없습니다");
    expect(c.textContent).not.toContain("XC_");
    expect(m.querySelector(`tr[data-load="${LA}"]`)!.getAttribute("data-nosource")).toBeNull();
  });
  it("강성 C 툴팁 = 출처별", async () => {
    src();
    await screen.findByTestId("xc-src-toggle");
    const tip = () => screen.getByRole("button", { name: "강성 C" }).getAttribute("title");
    expect(tip()).toBe("지그 경계 컴플라이언스(받침 일 포함) — 작을수록 강함");
    fireEvent.click(screen.getByRole("button", { name: "전 노드 ESL" }));
    await waitFor(() => expect(tip()).toBe("컴플라이언스 — 작을수록 강함"));
  });
});

describe("V-0254-41 힘 범례 단위(N2)", () => {
  it("범례 단위 = inputs.force_unit · 키 없으면 단위 없음", async () => {
    src();
    await screen.findAllByTestId("xc-fig-load");
    const leg = await screen.findByTestId("xc-legend-load");
    expect(leg.textContent).toMatch(/\d N\b/);
    cleanup();
    const j = makeXcSourceDoc("jig_spring")!;
    j.inputs.force_unit = "kN";
    src(undefined, { jig_spring: j });
    expect((await screen.findByTestId("xc-legend-load")).textContent).toMatch(/\d kN\b/);
    cleanup();
    const k = makeXcSourceDoc("jig_spring")!;
    delete k.inputs.force_unit;
    src(undefined, { jig_spring: k });
    const t = (await screen.findByTestId("xc-legend-load")).textContent!;
    expect(t).not.toMatch(/\d k?N\b/);
  });
  it("정적: xcompare 소스에 unit=\"N\" 리터럴 없음 · 출처 키 문자열 비교 없음(표 정의 제외)", () => {
    const dir = path.resolve(__dirname, "../pages/library/xcompare");
    for (const f of readdirSync(dir)) {
      const t = readFileSync(path.join(dir, f), "utf8");
      expect(t, f).not.toMatch(/unit=\{?"N"\}?/);
      expect(t, f).not.toMatch(/[=!]==\s*"(jig_spring|full)"/);
    }
  });
});

describe("V-0254-42 한 줄 · 새 버튼 0", () => {
  it("토글 2개가 카드 머리 한 줄(inline-flex) · 출처 토글이 지표 토글 왼쪽 · 새 버튼 = 출처 칸뿐", async () => {
    src();
    const tg = await screen.findByTestId("xc-src-toggle");
    const wrap = tg.parentElement as HTMLElement;
    expect(wrap.className).toBe("xc-toggles");
    expect([...wrap.children].map((e) => e.getAttribute("aria-label"))).toEqual(["하중 출처", "비교 지표"]);
    const css = readFileSync(path.resolve(__dirname, "../pages/library/xcompare/xcompare.css"), "utf8");
    expect(css).toMatch(/\.xc-toggles\s*\{[^}]*display:\s*inline-flex/);
    expect(document.querySelectorAll('[data-primary="true"]').length).toBe(0);
  });
});

describe("V-0254-35 목 = 실제 코어 산출물 · 대표 문장 · 첫 요청", () => {
  const REPO = path.resolve(__dirname, "../../..");
  const FX = path.join(REPO, "tests", "library", "fixtures", "xcompare");
  it("목 fixture 5개 = 코어 fixture 바이트(make_fixture.py --mock) · 지그 문서 = 실제 지그 출처(Case 지그 · 행 비움)", () => {
    for (const n of ["xcompare.json", "xcompare_fields.json", "xcompare_jig_spring.json", "xcompare_sources.json", "xcompare_jig_spring_fields.json"])
      expect(readFileSync(path.resolve(__dirname, "../mock/fixtures", n), "utf8"), n).toBe(readFileSync(path.join(FX, n), "utf8"));
    expect(jig.source).toBe("jig_spring");
    expect(jig.loads.find((l) => l.id === LC)!.jig!.status).toBe("missing");
    expect(jig.cells.filter((c) => c.load === LC).every((c) => c.skipped?.code === "XC_JIG_NO_SOURCE")).toBe(true);
    expect(jig.inputs.force_unit).toBe("N");
  });
  it("대표 문장 우선 표 = 코어 narrate.HEADLINE_IDS·HEADLINE_SKIP · 지그 기본 → S-BEST(S-SRC 아님)", async () => {
    const { XC_HEADLINE_IDS, XC_HEADLINE_SKIP, makeXcBrief, makeXcBriefSources } = await import("../mock/xcmock");
    const py = readFileSync(path.join(REPO, "esl", "library", "narrate.py"), "utf8");
    const tup = (name: string) => [...py.match(new RegExp(`^${name} = \\(([^)]*)\\)`, "m"))![1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
    expect([...XC_HEADLINE_IDS]).toEqual(tup("HEADLINE_IDS"));
    expect([...XC_HEADLINE_SKIP]).toEqual(tup("HEADLINE_SKIP"));
    const b = makeXcBriefSources();
    expect(jig.summary.sentences[1].id).toBe("S-SRC");
    expect(b.headline).toBe(jig.summary.sentences.find((s) => s.id === "S-BEST")!.text);
    expect(b.source).toBe("jig_spring");
    expect(makeXcBrief(full).headline).toBe(full.summary.sentences.find((s) => s.id === "S-BEST")!.text);
  });
  it("첫 요청: 색인 있으면 ?source=<result.xcompare.source>, 없으면 쿼리 없음(v0.25.3 요청 그대로)", async () => {
    const seen: string[] = [];
    const spy = () => {
      const f = globalThis.fetch;
      globalThis.fetch = ((u: RequestInfo | URL, i?: RequestInit) => {
        seen.push(String(u));
        return f(u, i);
      }) as typeof fetch;
    };
    src();
    spy();
    await screen.findByTestId("xc-src-toggle");
    expect(seen.filter((u) => /\/xcompare(\?|$)/.test(u))[0]).toMatch(/\/library\/analyses\/an-1\/xcompare\?source=jig_spring$/);
    cleanup();
    seen.length = 0;
    renderApp(URL_, "power", (s) => s.demoXcompare());
    spy();
    await screen.findByTestId("xc-matrix");
    expect(seen.filter((u) => /\/xcompare(\?|$)/.test(u))).toEqual([expect.stringMatching(/\/library\/analyses\/an-1\/xcompare$/)]);
  });
});
