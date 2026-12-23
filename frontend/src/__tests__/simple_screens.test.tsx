// v0.26.0 ③·④ 화면 간소화(계약 esl_simple_screens.md §5 S3·S4·S5): 기본 출처 · 남김/뺌 DOM(5상태) · 사유 코드 없음.
import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import type { ValidationOut, View3dSourcesOut } from "../api/types";
import { App } from "../app/App";
import { FigLegend } from "../pages/library/xcompare/GridFigure";
import { fmtUmaxErr } from "../components/KeyIndex";
import { variantValidation } from "../mock/data";
import { reasonText } from "../stages/Stage5";
import { MockServer, createMockFetch } from "../mock/server";
import { valSourceRows } from "../mock/valsrcmock";
import { defaultCaseSource, defaultValSource } from "../view3d/sources";

type Kind = Parameters<typeof variantValidation>[1];
const C = "/p/p-body/c/c-demo";

function renderAt(path: string, setup?: (s: MockServer) => void) {
  const server = new MockServer({ user: "power" });
  setup?.(server);
  const calls: string[] = [];
  const orig = server.handle.bind(server);
  server.handle = (m, p, q, b) => {
    calls.push(`${m} ${p}?${q.toString()}`);
    return orig(m, p, q, b);
  };
  globalThis.fetch = createMockFetch(server);
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return { server, calls };
}

/** 화면 글자(툴팁 제외)에 내부 사유 코드가 없다 */
const CODES = /\b(DISP_RMS|DISP_MAX|DISP_NOISE|REACTION|NOISE_FLOOR|HOTSPOT_STRAIN|FIELD_MAX_ERR|FIELD_P90_ERR|UMAX_ERR|NO_FULL_SOLVE|ZERO_DISP|JIG_[A-Z_]+|V3D_[A-Z_]+|VAL_[A-Z_]+)\b|full_solve/;

beforeEach(() => {
  try {
    window.localStorage.clear();
  } catch {
    /* 무시 */
  }
});

describe("S3 기본 출처", () => {
  const row = (key: string, ok: boolean) => ({ key, available: ok, code: null, reason: null, resp: ok, resp_code: null, resp_reason: null, rigid: null });
  const v3 = (def: string, spring: boolean): View3dSourcesOut => ({ esl_run_id: "r", default: def, rows: [row("jig", true), row("jig_spring", spring), row("full", true)] });

  it("응답 default → 전 노드 → 첫 탭 (③·④ 같은 순서)", () => {
    expect(defaultCaseSource(v3("jig_spring", true))).toBe("jig_spring");
    expect(defaultCaseSource(v3("jig_spring", false))).toBe("full");
    expect(defaultCaseSource({ ...v3("jig_spring", false), rows: [row("jig", true), row("full", false)] })).toBe("jig");
    const rows = valSourceRows(variantValidation(new MockServer({ user: "power" }).validations[0], "TIER_PASS"), "ok", true, true);
    expect(defaultValSource({ validation_id: "v", default: "jig_spring", rows })).toBe("full"); // 지그 스프링 = 이 검증에 없음
    expect(defaultValSource({ validation_id: "v", default: "jig_spring", rows: rows.map((r) => (r.key === "jig_spring" ? { ...r, available: true } : r)) })).toBe("jig_spring");
  });

  it("③: 지그 스프링이 있으면 그 탭 + 그 출처의 대표 지수, 없으면 전 노드", async () => {
    const a = renderAt(`${C}/step/3`, (s) => {
      s.jigRows = true;
      s.jigSpringOk = true;
    });
    const tab = async () => (await screen.findByTestId("v3d-src-tab")).querySelector("[aria-selected=true]")!.getAttribute("data-tab");
    expect(await tab()).toBe("jig_spring");
    await waitFor(() => expect(a.calls).toContain("GET /esl/api/esl-runs/run-1/view3d/recon?src=jig_spring"));
    await waitFor(() => expect(screen.getByTestId("key-mac").textContent).toMatch(/^MAC 0\.\d{3}$/));
    expect(a.calls.some((c) => c.includes("recon.bin"))).toBe(false);
  });
});

describe("S4 ③ 남김·뺌", () => {
  it("입력 요약·상태·대표 지수·3D 만, 수치 칸·하중 표 없음. 소성 면적 > 0 일 때만 경고 한 줄", async () => {
    renderAt(`${C}/step/3`, (s) => {
      const run = s.runs.find((r) => r.id === "run-1")!;
      run.forces = { ...run.forces!, plastic: { status: "ok", eps_min: 0.002, frac: 0.031, max: 0.04, n: 10, n_total: 100 } };
    });
    await screen.findByTestId("v3d-src-tab");
    await waitFor(() => expect(screen.getByTestId("key-umax").textContent).toMatch(/^최대 변위 오차 [+−]\d+\.\d %$/));
    expect(screen.getByText("t*")).toBeTruthy();
    expect(screen.getByText("지지 노드")).toBeTruthy();
    expect(screen.getByTestId("esl-plastic-line").textContent).toBe("소성 영역이 있어 선형 ESL 이 그 부분을 재현하지 못합니다(면적 3.1 %)");
    for (const t of ["지표", "dof", "강체 회전각", "ΣF", "ΣM", "평형 오차", "하중 노드 수", "F_eq 상위 노드", "군집 합력"]) expect(screen.queryByText(t)).toBeNull();
    for (const id of ["load-table", "esl-bforce-line", "esl-fint-line"]) expect(screen.queryByTestId(id)).toBeNull();
    expect(document.body.textContent).not.toMatch(CODES);
  });

  it("응답이 없는 출처 = – + 툴팁 사유(recon 을 부르지 않음), 소성 없으면 줄 없음", async () => {
    const { calls } = renderAt(`${C}/step/3`, (s) => {
      s.v3dSources = { ...s.v3dSources, rows: s.v3dSources.rows.map((r) => (r.key === "full" ? { ...r, resp: false, resp_reason: "응답 변위 없음" } : r)) };
      const run = s.runs.find((r) => r.id === "run-1")!;
      run.forces = { ...run.forces!, plastic: { status: "none" } };
    });
    await screen.findByTestId("v3d-src-tab");
    await waitFor(() => expect(screen.getByTestId("key-mac").getAttribute("title")).toBe("응답 변위 없음"));
    expect(screen.getByTestId("key-mac").textContent).toBe("MAC –");
    expect(screen.queryByTestId("esl-plastic-line")).toBeNull();
    expect(calls.some((c) => c.includes("/view3d/recon"))).toBe(false);
  });
});

describe("S4·S5 ④ 5상태", () => {
  const REMOVED_TEXT = ["변위 RMS (상대)", "반력 (상대)", "변위 잡음 바닥", "변위 오차 상위 노드", "제외 요소", "hotspot ε_eq 오차"];
  const OLD_WHY = "검증을 다시 실행하면 표시됩니다";
  it.each<[string, Kind, string, string, number]>([
    ["PASS", "TIER_PASS", "PASS", "MAC 0.993", 0],
    ["조건부", "TIER_COND", "조건부 PASS", "MAC 0.931", 2],
    ["FAIL", "TIER_FAIL", "FAIL", "MAC 0.620", 2],
    ["판정 불가", "UNDETERMINED", "판정 불가", "MAC –", 0],
    ["옛 검증", "PASS", "PASS", "MAC –", 0],
  ])("%s", async (_name, kind, badge, mac, nReasons) => {
    renderAt(`${C}/step/4`, (s) => (s.validations[0] = variantValidation(s.validations[0], kind)));
    await screen.findByTestId("judge-stats");
    const sec = screen.getByRole("region", { name: "단면 조사" });
    expect(await within(sec).findByTestId("sec-rad")).toBeTruthy();
    const judge = screen.getByRole("region", { name: "판정" });
    expect(within(judge).getByText(badge)).toBeTruthy();
    expect(screen.getByTestId("key-mac").textContent).toBe(mac);
    expect(within(judge).queryAllByRole("listitem")).toHaveLength(nReasons);
    expect(await within(judge).findByRole("link", { name: "보고서 보기" })).toBeTruthy();
    for (const t of REMOVED_TEXT) expect(screen.queryByText(t)).toBeNull();
    for (const id of ["strain-compare", "disp-top", "ovl-box"]) expect(screen.queryByTestId(id)).toBeNull();
    expect(screen.queryByRole("img", { name: /히스토그램/ })).toBeNull();
    expect(screen.queryByRole("region", { name: /변형률|hotspot|제외/ })).toBeNull();
    const why = screen.getByTestId("key-umax").getAttribute("title");
    if (kind === "PASS") expect(why).toBe(OLD_WHY);
    if (kind === "UNDETERMINED") expect(why).toContain("전체 재해석을 생략해");
    else {
      expect(within(sec).getByTestId("disp-canvas")).toBeTruthy();
      expect(within(sec).getByTestId("sec-stats").textContent).toMatch(/^Δw 최대 \S+ mm$/);
    }
    expect(document.body.textContent).not.toMatch(CODES);
  });

  it("대표 지수 부호는 항상 표시", () => {
    expect([fmtUmaxErr(-0.057), fmtUmaxErr(0.012), fmtUmaxErr(0), fmtUmaxErr(null)]).toEqual(["−5.7 %", "+1.2 %", "+0.0 %", "–"]);
  });
});

describe("§6 ④ 지그 스프링·지그 변위 판정(J4·J6)", () => {
  /** 새 체계 검증 + 지그 3방식(스프링 가능). patch = 지그 스프링 검증 응답 바꿔치기 */
  const openJig = (patch?: (v: ValidationOut) => ValidationOut) =>
    renderAt(`${C}/step/4`, (s) => {
      s.validations[0] = variantValidation(s.validations[0], "TIER_PASS");
      s.valSourcesMode = "ok";
      s.jigRows = true;
      s.jigSpringOk = true;
      if (!patch) return;
      const orig = s.handle.bind(s);
      s.handle = (m, p, q, b) => {
        const res = orig(m, p, q, b);
        return /\/validations\/[^/]+$/.test(p) && q.get("src") === "jig_spring" ? { ...res, body: patch(res.body as ValidationOut) } : res;
      };
    });
  const judged = async (badge: string) => {
    await screen.findByTestId("judge-stats"); // 출처 응답이 온 뒤의 카드
    expect(screen.getByTitle(/^이 출처 판정/).textContent).toBe(badge);
    return screen.getByRole("region", { name: "판정" });
  };
  const lines = (judge: HTMLElement) => within(judge).queryAllByRole("listitem").map((li) => li.textContent);
  const tone = () => [screen.getByTestId("key-mac").className, screen.getByTestId("key-umax").className];
  const withUmax = (v: ValidationOut, x: number) => ({ ...v, disp: { ...v.disp!, umax_err: x } });

  it("PASS: 변위 RMS 7.2 % 라도 PASS, 사유·색 없음", async () => {
    openJig((v) => withUmax({ ...v, status: "PASS", verdict: "PASS", cond_reasons: [] }, -0.04));
    const judge = await judged("PASS");
    expect(screen.getByTestId("val-src-tab").querySelector("[aria-selected=true]")!.getAttribute("data-tab")).toBe("jig_spring");
    expect(screen.getByTestId("key-umax").textContent).toBe("최대 변위 오차 −4.0 %");
    expect(lines(judge)).toEqual([]);
    expect(tone()).toEqual(["key-item", "key-item"]);
    expect(judge.textContent).not.toContain("변위 RMS");
    expect(screen.queryByTestId("val-reg-basis")).toBeNull();
  });

  it("조건부: PASS 기준 ±10 %, 대표 지수 색, 등록 기준 글자", async () => {
    openJig();
    const judge = await judged("조건부 PASS");
    expect(lines(judge)).toEqual(["최대 변위 오차 +15.0 % — PASS 기준 ±10 % 초과"]);
    expect(tone()).toEqual(["key-item", "key-item warn"]);
    expect(screen.getByTestId("val-reg-basis").textContent).toBe("등록 기준(전 노드): PASS");
    expect(document.body.textContent).not.toMatch(CODES);
  });

  it("FAIL(음수): 조건부 상한 ±20 %, 기준 숫자는 criteria 에서", async () => {
    openJig((v) => withUmax({ ...v, status: "FAIL", verdict: "FAIL", fail_reasons: ["UMAX_ERR"], cond_reasons: [] }, -0.23));
    const judge = await judged("FAIL");
    expect(lines(judge)).toEqual(["최대 변위 오차 −23.0 % — 기준 ±20 % 초과"]);
    expect(tone()).toEqual(["key-item", "key-item bad"]);
    expect(document.body.textContent).not.toMatch(CODES);
  });

  it("기준 문장: 설정한 기준을 따르고, 반올림해 같아 보이면 자릿수를 늘린다", () => {
    const base = variantValidation(new MockServer({ user: "power" }).validations[0], "TIER_PASS");
    const v = (x: number) => ({ ...base, criteria: { ...base.criteria, umax_err_max: 0.15, umax_err_cond_max: 0.3 }, disp: { umax_err: x } as ValidationOut["disp"] });
    expect(reasonText("UMAX_ERR", v(-0.31), "fail")).toBe("최대 변위 오차 −31.0 % — 기준 ±30 % 초과");
    expect(reasonText("UMAX_ERR", v(0.1500001), "cond")).toBe("최대 변위 오차 +15.0000 % — PASS 기준 ±15 % 초과");
  });

  it("옛 검증: 옛 사유 그대로, 최대 변위 오차 = – (색 없음)", async () => {
    openJig((v) => {
      const { umax_err_max: _a, umax_err_cond_max: _b, ...criteria } = v.criteria as Record<string, unknown>;
      const { umax_err: _c, ...disp } = v.disp!;
      return { ...v, status: "FAIL", verdict: "FAIL", fail_reasons: ["DISP_RMS"], cond_reasons: [], criteria, disp } as ValidationOut;
    });
    const judge = await judged("FAIL");
    expect(lines(judge)).toEqual(["변위 RMS 오차 7.2 % — 기준 10 % 초과"]);
    expect(screen.getByTestId("key-umax").textContent).toBe("최대 변위 오차 –");
    expect(tone()).toEqual(["key-item", "key-item"]);
  });
});

describe("§4 쌍 그림 변형 범례 툴팁", () => {
  it("변형 범례에만 '칸 평균' 안내", () => {
    render(
      <>
        <FigLegend kind="disp" range={1} unit="mm" />
        <FigLegend kind="load" range={1} />
      </>,
    );
    expect(screen.getByTestId("xc-legend-disp").title).toBe("그림은 칸 평균이라 요약의 최대 변위보다 작을 수 있습니다");
    expect(screen.getByTestId("xc-legend-load").title).toBe("");
  });
});
