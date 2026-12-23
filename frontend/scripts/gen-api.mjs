// openapi components.schemas → src/api/generated.ts (스키마 이름 = 타입 이름). 외부 패키지 없음, 결정적 출력.
// 사용: npm run gen:api [-- --check] [-- --openapi <openapi.json> --out <generated.ts>]
//   --check: 파일을 쓰지 않고, 생성 결과와 다르면 실패(exit 1).
// 버전(info.version)은 출력에 넣지 않는다. 모르는 스키마 키워드는 unknown 으로 뭉개지 않고 실패한다.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const DEFAULT_OPENAPI = path.resolve(root, "..", "docs", "contracts", "openapi_p1b.json");
export const DEFAULT_OUT = path.resolve(root, "src", "api", "generated.ts");

/** 타입에 반영하지 않는 키(주석·값 제약)까지 포함한 허용 목록 */
const KNOWN = new Set([
  "$ref", "additionalProperties", "anyOf", "oneOf", "const", "enum", "items", "properties", "required", "type", "nullable",
  "title", "description", "default", "format", "pattern", "discriminator", "examples", "example", "deprecated",
  "minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
]);

const byCode = (a, b) => (a < b ? -1 : a > b ? 1 : 0); // 로캘과 무관한 정렬
const IDENT = /^[A-Za-z_$][\w$]*$/;
const propKey = (k) => (IDENT.test(k) ? k : JSON.stringify(k));
const union = (parts) => (parts.includes("unknown") ? "unknown" : [...new Set(parts)].join(" | "));

function jsdoc(text, pad) {
  if (!text) return "";
  const lines = String(text).replace(/\*\//g, "*\\/").split(/\r?\n/).map((l) => l.trimEnd());
  if (lines.length === 1) return `${pad}/** ${lines[0]} */\n`;
  return `${pad}/**\n${lines.map((l) => `${pad} *${l ? " " + l : ""}`).join("\n")}\n${pad} */\n`;
}

function typeOf(s, where, pad) {
  if (s === true) return "unknown";
  for (const k of Object.keys(s)) if (!KNOWN.has(k)) throw new Error(`${where}: 지원하지 않는 스키마 키워드 ${k}`);
  const t = baseType(s, where, pad);
  return s.nullable === true ? union([t, "null"]) : t;
}

function baseType(s, where, pad) {
  if (s.$ref) return s.$ref.split("/").pop();
  if ("const" in s) return JSON.stringify(s.const);
  if (s.enum) return union(s.enum.map((v) => JSON.stringify(v)));
  const alts = s.anyOf ?? s.oneOf;
  if (alts) return union(alts.map((x) => typeOf(x, where, pad)));
  if (Array.isArray(s.type)) return union(s.type.map((type) => typeOf({ ...s, type, nullable: false }, where, pad)));
  switch (s.type) {
    case "string":
    case "boolean":
    case "null":
      return s.type;
    case "integer":
    case "number":
      return "number";
    case "array": {
      const el = s.items ? typeOf(s.items, `${where}[]`, pad) : "unknown";
      // 유니온·교차만 괄호(객체 리터럴 `{…}` 안의 | 는 제외)
      const bare = s.items?.properties && !s.items.nullable && !s.items.anyOf && !s.items.oneOf; // 객체 리터럴 하나
      return /[|&]/.test(el) && !bare ? `(${el})[]` : `${el}[]`;
    }
    case "object":
    case undefined: {
      if (s.properties) return `{\n${members(s, where, pad + "  ")}${pad}}`;
      const ap = s.additionalProperties;
      if (ap === false) return "Record<string, never>";
      if (ap && ap !== true) return `Record<string, ${typeOf(ap, `${where}{}`, pad)}>`;
      return s.type === "object" ? "Record<string, unknown>" : "unknown";
    }
    default:
      throw new Error(`${where}: 지원하지 않는 type ${s.type}`);
  }
}

function members(s, where, pad) {
  const required = new Set(s.required ?? []);
  let out = "";
  for (const k of Object.keys(s.properties).sort(byCode)) {
    const p = s.properties[k];
    out += jsdoc(p.description, pad);
    out += `${pad}${propKey(k)}${required.has(k) ? "" : "?"}: ${typeOf(p, `${where}.${k}`, pad)};\n`;
  }
  const ap = s.additionalProperties;
  if (ap) {
    // 이름 있는 속성과 함께면 색인 값은 unknown 이어야 모든 속성과 맞는다
    out += `${pad}[key: string]: unknown;\n`;
  }
  return out;
}

export function generate(spec) {
  const schemas = spec.components?.schemas ?? {};
  let out =
    "// 자동 생성 파일 — 손으로 고치지 않는다. 원본: docs/contracts/openapi_p1b.json(components.schemas)\n" +
    "// 다시 만들기: npm run gen:api (scripts/gen-api.mjs). 더 좁은 타입은 types.ts 등에서 그 필드만 덮어쓴다.\n";
  for (const name of Object.keys(schemas).sort(byCode)) {
    const s = schemas[name];
    if (!IDENT.test(name)) throw new Error(`타입 이름으로 쓸 수 없는 스키마 이름: ${name}`);
    out += "\n" + jsdoc(s.description, "");
    if (s.properties && !s.anyOf && !s.oneOf && !s.enum && !s.nullable)
      out += `export interface ${name} {\n${members(s, name, "  ")}}\n`;
    else out += `export type ${name} = ${typeOf(s, name, "")};\n`;
  }
  return out;
}

/** 생성 결과와 파일이 같은지. CRLF 체크아웃은 같은 것으로 본다. */
export function isFresh(spec, outPath) {
  return existsSync(outPath) && readFileSync(outPath, "utf8").replace(/\r\n/g, "\n") === generate(spec);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  let check = false;
  let openapi = DEFAULT_OPENAPI;
  let outPath = DEFAULT_OUT;
  while (args.length) {
    const a = args.shift();
    if (a === "--check") check = true;
    else if (a === "--openapi" && args.length) openapi = path.resolve(args.shift());
    else if (a === "--out" && args.length) outPath = path.resolve(args.shift());
    else {
      console.error(`gen:api: 알 수 없는 인수 ${a}`);
      process.exit(2);
    }
  }
  const spec = JSON.parse(readFileSync(openapi, "utf8"));
  if (check) {
    if (!isFresh(spec, outPath)) {
      console.error(`gen:api --check 실패: ${path.basename(outPath)} 가 openapi 와 다릅니다. npm run gen:api 로 다시 만드세요.`);
      process.exit(1);
    }
    console.log(`gen:api --check 통과: ${path.basename(outPath)} 최신`);
  } else {
    writeFileSync(outPath, generate(spec));
    console.log(`gen:api: 스키마 ${Object.keys(spec.components?.schemas ?? {}).length}개 → ${outPath}`);
  }
}
