// check:api 강화 회귀: 중첩 객체 키·배열 원소 타입까지 대조하는지 (vitest, node 환경)
// @vitest-environment node
import { spawnSync } from "node:child_process";
import { appendFileSync, copyFileSync, cpSync, mkdtempSync, readFileSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { generate } from "./gen-api.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const OPENAPI = path.join(ROOT, "..", "docs", "contracts", "openapi_p1b.json");

describe("check:api 강화", () => {
  const run = (types, historyTs) => {
    const dir = mkdtempSync(path.join(tmpdir(), "chkapi-"));
    // check-api.mjs 가 types.ts 옆에서 읽는 파일 전부(경로 대조 + history·doe·library 의 interface 대조)
    for (const f of ["endpoints.ts", "p3.ts", "history.ts", "opt.ts", "doe.ts", "library.ts", "generated.ts"])
      copyFileSync(path.join(ROOT, "src", "api", f), path.join(dir, f));
    writeFileSync(path.join(dir, "types.ts"), types);
    if (historyTs !== undefined) writeFileSync(path.join(dir, "history.ts"), historyTs);
    return spawnSync(process.execPath, [path.join(ROOT, "scripts", "check-api.mjs"), OPENAPI, path.join(dir, "types.ts")],
      { encoding: "utf8" });
  };
  const real = readFileSync(path.join(ROOT, "src", "api", "types.ts"), "utf8");

  // v0.10.0: 백엔드(MR2 openapi)·프런트(MR4 types.ts·library.ts) 병합 후 — 조건부 건너뜀 제거, 항상 대조
  it("현재 types.ts 는 통과", () => {
    const r = run(real);
    expect(r.status, r.stderr).toBe(0);
  });

  it("중첩 객체 배열 원소 타입 불일치(errors: string[])를 잡음", () => {
    const bad = real.replace(
      "export type StatusOut = Gen.StatusOut;",
      "export type StatusOut = Narrow<Gen.StatusOut, { config: { ok: boolean; errors: string[] } }>;",
    );
    expect(bad).not.toBe(real);
    const r = run(bad);
    expect(r.status).toBe(1);
    expect(r.stderr).toContain("StatusOut.config.errors[]");
  });

  it("중첩 interface 원시 타입·키 불일치를 잡음", () => {
    const bad = real
      .replace(
        "export type ToolsStatus = Gen.ToolsStatus;",
        "export type ToolsStatus = Narrow<Gen.ToolsStatus, { solver_backends_available: number[] }>;",
      )
      .replace("export type ConfigIssue = Gen.ConfigIssue;", "export type ConfigIssue = Narrow<Gen.ConfigIssue, { extra: string }>;");
    const r = run(bad);
    expect(r.status).toBe(1);
    expect(r.stderr).toContain("ToolsStatus.solver_backends_available[]: 타입 불일치");
    expect(r.stderr).toContain("ConfigIssue.extra: 스키마에 없는 키");
  });

  const hist = readFileSync(path.join(ROOT, "src", "api", "history.ts"), "utf8");

  it("history.ts 의 타입도 대조(키 누락·null 허용·원시 타입)", () => {
    const edits = [
      [/(export type HistoryItem = Narrow<[\s\S]*?\{\n)/, "$1  duration_s: number;\n"],
      [/export type ReviewFingerprint = [^;]+;/, "export type ReviewFingerprint = Narrow<Gen.ReviewFingerprint, { mtime?: string | null }>;"],
      [/export type HistoryPage = Narrow<[\s\S]*?\}>;/, "export type HistoryPage = { items: HistoryItem[] };"],
    ];
    const bad = edits.reduce((text, [from, to]) => {
      expect(text).toMatch(from);
      return text.replace(from, to);
    }, hist);
    const r = run(real, bad);
    expect(r.status).toBe(1);
    expect(r.stderr).toContain("HistoryItem.duration_s: null 허용 불일치");
    expect(r.stderr).toContain("ReviewFingerprint.mtime: 타입 불일치");
    expect(r.stderr).toContain("HistoryPage.has_more: types.ts 에 없음");
  });

  it("history.ts 호출 경로가 openapi 에 없으면 잡음", () => {
    const bad = hist.replace('"/history"', '"/histories"');
    expect(bad).not.toBe(hist);
    const r = run(real, bad);
    expect(r.status).toBe(1);
    expect(r.stderr).toContain("history.ts GET /histories: openapi 에 없는 경로");
  });

  it("generated.ts 가 openapi 와 다르면 잡음", () => {
    const dir = mkdtempSync(path.join(tmpdir(), "chkapi-"));
    cpSync(path.join(ROOT, "src", "api"), dir, { recursive: true });
    appendFileSync(path.join(dir, "generated.ts"), "export type Extra = string;\n");
    const r = spawnSync(process.execPath, [path.join(ROOT, "scripts", "check-api.mjs"), OPENAPI, path.join(dir, "types.ts")],
      { encoding: "utf8" });
    expect(r.status).toBe(1);
    expect(r.stderr).toContain("npm run gen:api");
  });
});

describe("gen:api", () => {
  it("결정적 출력: 스키마·속성 순서가 달라도 같고, 버전은 넣지 않음", () => {
    const spec = JSON.parse(readFileSync(OPENAPI, "utf8"));
    const reverse = (o) => Object.fromEntries(Object.entries(o).reverse());
    const shuffled = { info: { version: "9.9.9-probe" }, components: { schemas: reverse(spec.components.schemas) } };
    for (const s of Object.values(shuffled.components.schemas)) if (s.properties) s.properties = reverse(s.properties);
    expect(generate(shuffled)).toBe(generate(spec));
    expect(generate(shuffled)).not.toContain("9.9.9-probe");
  });

  it("required·nullable·enum·anyOf·배열·additionalProperties·$ref·description", () => {
    const out = generate({ components: { schemas: { A: { type: "object", description: "설명 */ 끝", required: ["r"], properties: {
      r: { $ref: "#/components/schemas/B" },
      n: { anyOf: [{ type: "integer" }, { type: "null" }] },
      e: { type: "array", items: { type: "string", enum: ["x", "y"] } },
      m: { type: "object", additionalProperties: { type: "number" } },
      f: { type: "string", nullable: true },
    } } } } });
    for (const line of ["/** 설명 *\\/ 끝 */", "  r: B;", "  n?: number | null;", '  e?: ("x" | "y")[];',
      "  m?: Record<string, number>;", "  f?: string | null;"]) expect(out).toContain(line);
    expect(() => generate({ components: { schemas: { A: { allOf: [] } } } })).toThrow("allOf");
  });

  // 스키마에 필드 1개를 더하면 gen:api 만으로(손 타입 수정 없이) check:api·typecheck 통과
  it("스키마 필드 추가 → gen:api 만으로 check:api·typecheck 통과", () => {
    // src 가 저장소 루트의 resources/ 를 읽으므로 같은 배치(임시루트/frontend, 임시루트/resources)로 만든다
    const tmp = mkdtempSync(path.join(tmpdir(), "genapi-"));
    const dir = path.join(tmp, "frontend");
    cpSync(path.join(ROOT, "..", "resources"), path.join(tmp, "resources"), { recursive: true });
    cpSync(path.join(ROOT, "src"), path.join(dir, "src"), { recursive: true });
    for (const f of ["tsconfig.json", "vite.config.ts"]) copyFileSync(path.join(ROOT, f), path.join(dir, f));
    symlinkSync(path.join(ROOT, "node_modules"), path.join(dir, "node_modules"), "junction");

    const spec = JSON.parse(readFileSync(OPENAPI, "utf8"));
    // 손 파일이 좁혀 쓰는 타입(CaseOut)에 더한다
    spec.components.schemas.CaseOut.properties.probe_field = { anyOf: [{ type: "string" }, { type: "null" }] };
    const openapi = path.join(dir, "openapi.json");
    writeFileSync(openapi, JSON.stringify(spec));
    writeFileSync(path.join(dir, "src", "probe.ts"),
      'import type { CaseOut } from "./api/types";\nexport const probe = (c: CaseOut): string | null | undefined => c.probe_field;\n');

    const node = (script, ...args) => spawnSync(process.execPath, [script, ...args], { cwd: dir, encoding: "utf8" });
    const scripts = (f) => path.join(ROOT, "scripts", f);
    const types = path.join(dir, "src", "api", "types.ts");
    const generated = path.join(dir, "src", "api", "generated.ts");
    expect(node(scripts("check-api.mjs"), openapi, types).status).toBe(1); // 생성 전: 낡은 생성물
    const gen = node(scripts("gen-api.mjs"), "--openapi", openapi, "--out", generated);
    expect(gen.status, gen.stderr).toBe(0);
    const chk = node(scripts("check-api.mjs"), openapi, types);
    expect(chk.status, chk.stderr).toBe(0);
    const tsc = node(path.join(ROOT, "node_modules", "typescript", "bin", "tsc"), "--noEmit", "-p", "tsconfig.json");
    expect(tsc.status, tsc.stdout).toBe(0);
  }, 120_000);
});
