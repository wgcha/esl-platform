// v0.26.0 대표 지수 2개(esl_simple_screens.md §3) — ③ ESL·④ 검증 공용: MAC · 최대 변위 오차(umax 오차, 부호 항상 표시).
// 값 없음 = "–" + 툴팁 사유.
import { plainText } from "../lib/plainText";

export const fmtMac = (v: number | null | undefined): string => (v == null || !Number.isFinite(v) ? "–" : v.toFixed(3));

export function fmtUmaxErr(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return "–";
  return `${v < 0 ? "−" : "+"}${Math.abs(v * 100).toFixed(1)} %`;
}

export interface KeyIndexProps {
  mac: number | null | undefined;
  umaxErr: number | null | undefined;
  /** 값이 "–" 일 때의 툴팁 사유 */
  why?: string | null;
  /** 그 지표가 판정 사유일 때만 색 */
  macTone?: "bad" | "warn";
  umaxTone?: "bad" | "warn";
  testId?: string;
}

const MAC_TITLE = "변형 형상 일치(1에 가까울수록 일치)";
const UMAX_TITLE = "최대 변위 크기의 차이 ÷ 기준 최대 변위";

export function KeyIndex({ mac, umaxErr, why, macTone, umaxTone, testId = "key-index" }: KeyIndexProps) {
  const item = (label: string, text: string, title: string, id: string, tone?: "bad" | "warn") => (
    <div className={tone ? `key-item ${tone}` : "key-item"} title={text === "–" ? (why ? plainText(why) : undefined) : title} data-testid={id}>
      <span className="key-label">{label}</span> <strong className="key-value">{text}</strong>
    </div>
  );
  return (
    <div className="key-index" data-testid={testId}>
      {item("MAC", fmtMac(mac), MAC_TITLE, "key-mac", macTone)}
      {item("최대 변위 오차", fmtUmaxErr(umaxErr), UMAX_TITLE, "key-umax", umaxTone)}
    </div>
  );
}
