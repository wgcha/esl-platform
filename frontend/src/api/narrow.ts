// 생성 타입(generated.ts)을 손 타입이 더 좁게 쓸 때의 도우미.
// 서버가 모르는 키를 허용하는 모델은 색인 시그니처([key: string]: unknown)가 붙어 생성된다. 화면에서 그대로 쓰면 오타 속성이
// unknown 으로 통과하므로, 여기 도우미는 모두 색인 시그니처를 떼고 이름 있는 속성만 남긴다(시험: __tests__/apiTypes.test.ts).

/** 색인 시그니처를 뺀 T — 명세에 이름이 있는 속성만. */
export type Known<T> = { [K in keyof T as string extends K ? never : number extends K ? never : K]: T[K] };

/** T 에서 O 에 적은 필드만 O 의 타입(선택 여부 포함)으로 바꾼다. */
export type Narrow<T, O> = { [K in keyof Known<T> as K extends keyof O ? never : K]: Known<T>[K] } & O;

/** T 의 K 필드를 필수로 본다(타입은 스키마 그대로 — 서버가 기본값을 늘 채우는 응답 필드). */
export type WithRequired<T, K extends keyof Known<T>> = { [P in keyof Known<T> as P extends K ? never : P]: Known<T>[P] } & {
  [P in K]-?: Known<T>[P];
};
