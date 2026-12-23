// 생성 타입(generated.ts)을 손 타입이 더 좁게 쓸 때의 도우미.
// Omit 과 달리 색인 시그니처([key: string]: unknown)가 있는 타입도 이름 있는 속성을 잃지 않는다.

/** T 에서 O 에 적은 필드만 O 의 타입(선택 여부 포함)으로 바꾼다. */
export type Narrow<T, O> = { [K in keyof T as K extends keyof O ? never : K]: T[K] } & O;

/** T 의 K 필드를 필수로 본다(타입은 스키마 그대로 — 서버가 기본값을 늘 채우는 응답 필드). */
export type WithRequired<T, K extends keyof T> = { [P in keyof T as P extends K ? never : P]: T[P] } & {
  [P in K]-?: T[P];
};
