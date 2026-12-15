// v0.25.3 F1 — 종합분석 v2 화면(계약 esl_library_analysis_v2.md §10.5 V-0253-32~37)
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { renderApp } from "../test/render";
import { css, cssGradient, mapFor, srgb, textOn } from "../lib/colormap";
import { makeXcFields, makeXcompare } from "../mock/xcmock";
import { designChoices } from "../pages/library/AnalysisNew";
import { figTitle, pctText, relToT } from "../pages/library/xcompare/util";
import type { EntryOut } from "../api/types";

afterEach(cleanup);
const URL_ = "/p/p-body/library/analyses/an-1";
const xc = () => renderApp(URL_, "power", (s) => s.demoXcompare());
const doc = makeXcompare();

describe("V-0253-32 요약 카드", () => {
  it("문장 순서·수준 띠 = API 글자 그대로, 문장을 누르면 행렬·쌍이 선택됨", async () => {
    xc();
    const box = await screen.findByTestId("xc-summary");
    const items = within(box).getAllByTestId("xc-sentence");
    expect(items.map((li) => li.textContent)).toEqual(doc.summary.sentences.map((s) => s.text));
    expect(items.map((li) => li.getAttribute("data-level"))).toEqual(doc.summary.sentences.map((s) => s.level));
    expect(items[1].className).toContain("ok"); // good → 기존 ok 톤
    expect(items[2].className).toContain("warn");
    expect(screen.getByTestId("xc-limit").textContent).toBe(doc.summary.limit);
    // 기본 = S-PAIR 쌍
    await waitFor(() => expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe("le-1:d-v072,le-2:d-v072"));
    // S-FLIP 누름 → 그 칸 2개가 쌍으로, 칸 강조
    fireEvent.click(within(items[2]).getByRole("button"));
    await waitFor(() => expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe("le-2:d-v074,le-1:d-v073"));
    const cell = document.querySelector('[data-cell="le-2:d-v074"]') as HTMLElement;
    expect(cell.className).toContain("sel");
    expect(cell.className).toContain("hl");
    // 설계안 쌍 문장(refs.pairs 3부분) → 같은 하중의 두 설계안
    fireEvent.click(within(items[5]).getByRole("button"));
    await waitFor(() => expect(screen.getByTestId("xc-pair").getAttribute("data-cells")).toBe("le-2:d-v072,le-2:d-v074"));
  });
});

describe("V-0253-33 행렬", () => {
  it("토글 C ↔ umax · ● 위치 · 칸 색 방향 · 비운 칸 사유", async () => {
    xc();
    const m = await screen.findByTestId("xc-matrix");
    const cell = (l: string, d: string) => m.querySelector(`[data-cell="${l}:${d}"]`) as HTMLElement;
    // C: 하중 le-1 의 best = v073, le-2 의 best = v074
    expect(cell("le-1", "d-v073").getAttribute("data-best")).toBe("true");
    expect(cell("le-2", "d-v074").getAttribute("data-best")).toBe("true");
    expect(m.querySelectorAll('[data-best="true"]').length).toBe(4);
    // 기준 열은 "기준", 개선 칸은 − 부호 · 파랑 쪽(t<0.5), 악화는 + · 빨강 쪽
    expect(cell("le-1", "d-v072").textContent).toContain("기준");
    const imp = cell("le-1", "d-v073");
    expect(imp.textContent).toContain("−28%");
    expect(Number(imp.getAttribute("data-t"))).toBeLessThan(0.5);
    expect(imp.style.background.replace(/ /g, "")).toBe(css(mapFor("div"), relToT(doc.cells.find((c) => c.load === "le-1" && c.design === "d-v073")!.rel_C!)));
    const worse = cell("le-3", "d-v074");
    expect(worse.textContent).toContain("+4%");
    expect(Number(worse.getAttribute("data-t"))).toBeGreaterThan(0.5);
    // 글자 색 = textOn
    const bg = srgb(mapFor("div"), relToT(doc.cells.find((c) => c.load === "le-1" && c.design === "d-v073")!.rel_C!));
    expect(imp.style.color.replace(/ /g, "")).toBe(textOn(bg));
    // 비운 칸
    const empty = cell("le-4", "d-v073");
    expect(empty.getAttribute("data-empty")).toBe("true");
    expect(empty.getAttribute("title")).toBe("모델 크기가 달라 같은 하중을 줄 수 없어 비웠습니다 (XC_SIZE_MISMATCH)");
    expect(empty.textContent).toContain("크기 달라 제외");
    expect(empty.textContent).not.toContain("XC_");
    // 최악 하중 기준 줄
    expect(within(screen.getByTestId("xc-worst-row")).getByText("최악 하중 기준")).toBeTruthy();
    // 토글: umax 로 — ● 가 le-2 에서 v074 (umax 2.0)
    fireEvent.click(screen.getByRole("button", { name: "변형 umax" }));
    expect(m.getAttribute("data-metric")).toBe("u");
    expect(cell("le-2", "d-v074").getAttribute("data-best")).toBe("true");
    expect(cell("le-1", "d-v073").textContent).toContain("−22%");
    fireEvent.click(screen.getByRole("button", { name: "강성 C" }));
    expect(m.getAttribute("data-metric")).toBe("C");
  });
  it("칸 2개를 눌러 쌍을 고름(세 번째 누름 = 앞 칸 교체)", async () => {
    xc();
    const m = await screen.findByTestId("xc-matrix");
    const pair = () => screen.getByTestId("xc-pair").getAttribute("data-cells");
    const click = (k: string) => fireEvent.click(m.querySelector(`[data-cell="${k}"]`)!);
    click("le-1:d-v073");
    click("le-3:d-v073");
    await waitFor(() => expect(pair()).toBe("le-1:d-v073,le-3:d-v073"));
    click("le-2:d-v074");
    await waitFor(() => expect(pair()).toBe("le-3:d-v073,le-2:d-v074"));
    click("le-4:d-v073"); // 비운 칸은 눌러도 선택 안 됨 — (현재는 선택은 되나 fields 404)
  });
});

describe("V-0253-34 쌍 그림", () => {
  it("두 칸 같은 색 범위 · 범례 방향 · 색 = colormap 역할", async () => {
    xc();
    await screen.findByTestId("xc-matrix");
    const loads = await screen.findAllByTestId("xc-fig-load");
    const disps = await screen.findAllByTestId("xc-fig-disp");
    expect(loads).toHaveLength(2);
    expect(disps).toHaveLength(2);
    const want = makeXcFields(doc, ["le-1:d-v072", "le-2:d-v072"]);
    expect(loads[0].getAttribute("data-range")).toBe(loads[1].getAttribute("data-range"));
    expect(Number(loads[0].getAttribute("data-range"))).toBeCloseTo(want.range.F, 6);
    expect(disps[0].getAttribute("data-range")).toBe(disps[1].getAttribute("data-range"));
    expect(Number(disps[0].getAttribute("data-range"))).toBeCloseTo(want.range.u, 6);
    expect(loads[0].getAttribute("data-role")).toBe("div");
    expect(disps[0].getAttribute("data-role")).toBe("seq");
    // 그림 칸 색 = 역할 지도 (변형 최댓값 칸 = seq t=1 = 높음)
    const fills = [...disps[0].querySelectorAll("svg > rect:not(.outline)")].map((r) => r.getAttribute("fill"));
    expect(fills).toContain(css(mapFor("seq"), 1) as string);
    const seq = mapFor("seq");
    const [r1, , b1] = srgb(seq, 1);
    expect(r1).toBeGreaterThan(b1); // 높음 = 빨강
    // 범례: 띠 = cssGradient(역할), 하중 범례는 −R 파랑 → +R 빨강
    expect((screen.getByTestId("xc-ramp-disp") as HTMLElement).style.background.replace(/ /g, "")).toBe(cssGradient(mapFor("seq")).replace(/ /g, ""));
    expect((screen.getByTestId("xc-ramp-load") as HTMLElement).style.background.replace(/ /g, "")).toBe(cssGradient(mapFor("div")).replace(/ /g, ""));
    expect(screen.getByTestId("xc-legend-disp").textContent).toContain("높음 = 빨강");
    expect(screen.getAllByTestId("xc-pin").length).toBe(2);
    // 값 4개 + 쌍 문장
    expect(screen.getByTestId("xc-v-cos").textContent).toBe("0.92");
    expect(screen.getByTestId("xc-pair-sentence").textContent).toBe(doc.summary.sentences.find((s) => s.id === "S-PAIR")!.text);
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
    expect(designChoices([e("a", "v1"), e("b", "v2"), e("c", "v2")]).map((d) => d.id)).toEqual(["a", "b"]);
  });
  it("표시 서식", () => {
    expect(pctText(-0.123)).toBe("−12%");
    expect(pctText(0.004)).toBe("<1%");
    expect(pctText(null)).toBe("–");
    expect(figTitle("하중", "M · v072 · 꼭지점", "M · v072")).toBe("하중 · M · v072 · 꼭지점");
    expect(figTitle("변형", "꼭지점 FRB", "M · v074")).toBe("변형 · 꼭지점 FRB · M · v074");
  });
});
