// v0.26.0 화면용 경고·사유 문구(esl_simple_screens.md §5 S5): 원시 코드·설정 키·덧붙인 영어 문장을 뺀다.
// 표시만 바꾼다 — 코어 산출물·보고서의 문자열은 그대로.
import { CODE_TEXT } from "../api/client";

export const PLAIN_FALLBACK = "확인이 필요한 경고가 있습니다";

const CODE = "[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+";
/** 앞의 `CODE:`·`CODE —` (CODE_TEXT 를 찾는 용도) */
const HEAD = new RegExp(`^\\s*(${CODE})\\s*(?:[:—-]\\s*|$)`);
/** 글 안의 `CODE: ` */
const INLINE_CODE = new RegExp(`(?<![A-Za-z0-9_/\\\\])${CODE}\\s*:\\s+`, "g");
/** 괄호 안에서 지우는 것: 코드(대문자·밑줄, 소문자 밑줄 사유값) · 설정 키(점이 있는 영문 식별자, `=값` 포함) */
const INNER_TOKEN = new RegExp(`\\b${CODE}\\b|\\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\\b|\\b[a-z][a-z0-9_]*(?:\\.[a-z][a-z0-9_]*)+(?:=\\w+)?`, "g");
const FILE_EXT = /\.(?:npz|json|html|csv|txt|rad|inc|h3d|fem|yaml|exe|py|tcl|step|stp)\b/i;
/** 괄호 밖에 그대로 놓인 설정 키(점 2개 이상 — 파일 경로는 건드리지 않음) */
const BARE_KEY = /(?<![A-Za-z0-9_./\\])[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){2,}(?![A-Za-z0-9_/\\])/g;

/** 문장 끝의 영어 괄호(한글이 없는 설명 문장)를 뺀다. 안에 괄호가 겹쳐 있어도 짝을 맞춘다 */
function dropEnglishTail(s: string): string {
  if (!s.endsWith(")")) return s;
  let depth = 0;
  for (let i = s.length - 1; i >= 0; i--) {
    if (s[i] === ")") depth++;
    else if (s[i] === "(" && --depth === 0) {
      const inner = s.slice(i + 1, -1).trim();
      const sentence = /^[A-Z]/.test(inner) && !/[가-힣]/.test(inner) && (inner.endsWith(".") || inner.split(/\s+/).length >= 3);
      return sentence ? s.slice(0, i).trimEnd() : s;
    }
  }
  return s;
}

function cleanParens(s: string): string {
  return s.replace(/\s*\(([^()]*)\)/g, (all: string, inner: string) => {
    if (/[/\\]/.test(inner) || FILE_EXT.test(inner)) return all;
    const rest = inner.replace(INNER_TOKEN, "");
    if (rest === inner) return all;
    // 코드·키를 뺀 뒤 구분 기호나 단계 이름(영문 소문자·숫자)만 남으면 괄호째 제거
    if (!/[가-힣A-Z]/.test(rest)) return "";
    return all.replace(inner, rest.replace(/\s{2,}/g, " ").trim());
  });
}

function clean(s: string): string {
  return cleanParens(dropEnglishTail(s.trim()).replace(INLINE_CODE, ""))
    .replace(BARE_KEY, "설정")
    .replace(/설정(?:\s+설정)+/g, "설정")
    .trim();
}

export function plainText(raw: string): string {
  const head = HEAD.exec(raw);
  if (!head) return clean(raw) || PLAIN_FALLBACK;
  const rest = clean(raw.slice(head[0].length));
  const known = CODE_TEXT[head[1]];
  if (known) return rest ? `${clean(known)} (${rest})` : clean(known);
  return rest || PLAIN_FALLBACK;
}
