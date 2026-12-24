// 생성 타입의 색인 시그니처([key: string]: unknown)가 화면 타입으로 새지 않는지 — 오타 속성은 컴파일 오류여야 한다.
// 판정은 `npm run typecheck`(tsc)가 한다: 오류가 사라지면 @ts-expect-error 가 "쓰이지 않음" 오류를 낸다.
import { describe, expect, it } from "vitest";
import type * as Gen from "../api/generated";
import type { Narrow, WithRequired } from "../api/narrow";
import type { XcompareOut, XcompareReason, XcompareSentence, XcompareSourceItem, XcompareSourcesOut, XcompareSummary } from "../api/types";

/** 이름 없는 키를 받아들이면 true */
type Open<T> = string extends keyof T ? true : false;

describe("화면 타입의 엄격함", () => {
  it("Xcompare 타입 6종: 오타 속성은 오류, 이름 있는 속성은 그대로", () => {
    const open: [Open<XcompareOut>, Open<XcompareReason>, Open<XcompareSentence>, Open<XcompareSourceItem>, Open<XcompareSourcesOut>, Open<XcompareSummary>] =
      [false, false, false, false, false, false];
    const typo = (out: XcompareOut, src: XcompareSourcesOut) => [
      // @ts-expect-error 오타(designs)
      out.desings,
      // @ts-expect-error 오타(text) — 문서 사유
      out.reason?.txt,
      // @ts-expect-error 오타(sentences)
      out.summary.sentence,
      // @ts-expect-error 오타(level)
      out.summary.sentences[0].levle,
      // @ts-expect-error 오타(effective)
      src.efective,
      // @ts-expect-error 오타(label)
      src.items[0].lable,
      // @ts-expect-error 오타(text) — 출처 사유
      src.items[0].reason?.txt,
      // @ts-expect-error 오타(text) — 출처 문장
      src.sentence?.txt,
    ];
    const known = (out: XcompareOut, src: XcompareSourcesOut): (string | null | undefined)[] => [
      out.schema, out.reason?.text, out.summary.sentences[0].text, src.effective, src.items[0].label, src.items[0].reason?.text];
    expect([open.some(Boolean), typeof typo, typeof known]).toEqual([false, "function", "function"]);
  });

  it("도우미 자체도 색인 시그니처를 떼고, 없는 필드 이름을 받지 않는다", () => {
    const open: [Open<Narrow<Gen.XcompareOut, { schema: "x" }>>, Open<WithRequired<Gen.XcompareSourceItem, "npz">>] = [false, false];
    // @ts-expect-error 명세에 없는 필드 이름
    type Bad = WithRequired<Gen.XcompareSourceItem, "npzz">;
    const bad = (b: Bad) => b;
    expect([open.some(Boolean), typeof bad]).toEqual([false, "function"]);
  });
});
