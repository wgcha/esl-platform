// v0.26.0 화면 문구(esl_simple_screens.md §5 S5): 실제 문구(resources/doe_messages.json·esl/pipeline.py)에서 코드·설정 키가 남지 않는다.
import { describe, expect, it } from "vitest";
import doeMessages from "../../../resources/doe_messages.json";
import { CODE_TEXT } from "../api/client";
import { PLAIN_FALLBACK, plainText } from "../lib/plainText";
import { unavailText } from "../view3d/sources";

const CODE_LIKE = /\b[A-Z][A-Z0-9]*(_[A-Z0-9]+)+\b/;
const KEY_LIKE = /\b[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+\b|\bfew_contact\b/;
/** 실제 파이프라인이 넣는 값 꼴(_jig_text 호출부) */
const FILL: Record<string, string> = {
  detail: "jig.enabled",
  reason: "few_contact",
  stage: "jig",
  err: "JIG_SUPPORT_DEGENERATE",
  did: "d001",
  label: "지그 스프링",
  method: "지그 스프링",
  name: "지그 스프링",
};
const jig = Object.entries((doeMessages as { messages: Record<string, string> }).messages).filter(([k]) => k.startsWith("JIG_"));
/** JIG_FIT_POOR 의 detail 은 설정 키가 아니라 재현 수치 문장 */
const fill = (code: string, t: string) =>
  t.replace(/\{(\w+)\}/g, (_m, k: string) => (code === "JIG_FIT_POOR" && k === "detail" ? "지그 고정: MAC 0.610(기준 ≥ 0.9)" : FILL[k] ?? "3"));

describe("plainText", () => {
  it("JIG_* 문구 전부: 코드·설정 키·영어 덧말이 남지 않고 한국어 설명은 남는다", () => {
    expect(jig.length).toBeGreaterThan(30);
    for (const [code, tpl] of jig) {
      const out = plainText(`${code}: ${fill(code, tpl)}`);
      expect(out, code).not.toMatch(CODE_LIKE);
      expect(out, code).not.toMatch(KEY_LIKE);
      expect(out, code).not.toMatch(/\((Jig|Info|Tie|No|Contact|Normal|Null|Large)\b/);
      expect(out, code).toMatch(/[가-힣]/);
    }
  });

  it("예: 끝의 영어 문장·사유 코드 괄호를 빼고 뜻이 있는 한국어 괄호는 남긴다", () => {
    expect(plainText("JIG_FIT_POOR: 기준 재현 품질 미달 — 지그 고정: MAC 0.610(기준 ≥ 0.9). 순위는 산출했지만 기준 낙하 대표성이 낮을 수 있습니다. (Jig fit poor.)")).toBe(
      "기준 재현 품질 미달 — 지그 고정: MAC 0.610(기준 ≥ 0.9). 순위는 산출했지만 기준 낙하 대표성이 낮을 수 있습니다.",
    );
    expect(plainText("JIG_REGION_FALLBACK: 접촉 영역이 부족해(접촉 1개) 공간 패치 3개로 보충했습니다(few_contact). (Contact regions supplemented by patches.)")).toBe(
      "접촉 영역이 부족해(접촉 1개) 공간 패치 3개로 보충했습니다.",
    );
    expect(plainText("BF_MASS_APPROX: deck 밀도·두께로 근사한 질량으로 관성 항 계산 — 질량 스케일링 추가 질량 미포함")).toBe("deck 밀도·두께로 근사한 질량으로 관성 항 계산 — 질량 스케일링 추가 질량 미포함");
    expect(plainText("설정에서 꺼짐(bforce.enabled · bforce.fint.enabled)")).toBe("설정에서 꺼짐");
    expect(plainText("입력 파일이 없어짐(추출 이후): /data/CASE_A/model_0000.rad")).toBe("입력 파일이 없어짐(추출 이후): /data/CASE_A/model_0000.rad");
  });

  it("코드만 있으면 CODE_TEXT, 모르는 코드면 일반 문구. 아는 코드는 번역 우선", () => {
    const known = Object.keys(CODE_TEXT).find((k) => k === "ENTRY_EXISTS")!;
    expect(plainText(known)).toBe(CODE_TEXT[known]);
    expect(plainText(`${known}: 상세`)).toBe(`${CODE_TEXT[known]} (상세)`);
    expect(plainText("SOMETHING_UNKNOWN")).toBe(PLAIN_FALLBACK);
  });

  it("출처 탭 사유(unavailText)에도 적용", () => {
    expect(unavailText("지그 고정", "지그 tie 노드 준비(paicad fixed-scan)가 실패해 지그 ESL 을 계산하지 못했습니다(PAICAD_FAILED: boom). (Jig fixed-scan failed.)")).toBe(
      "지그 고정 불가 — 지그 tie 노드 준비(paicad fixed-scan)가 실패해 지그 ESL 을 계산하지 못했습니다(boom).",
    );
  });
});
