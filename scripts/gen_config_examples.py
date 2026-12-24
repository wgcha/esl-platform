"""설정 예시 2개(config/esl_platform.example.yaml·esl_platform.prod.example.yaml)를 틀 1개와 코드 기본값에서 생성(D-0.26.1-2).

사용: python scripts/gen_config_examples.py [--check]   (--check: 파일이 최신이 아니면 종료코드 1)

코드 기본값 = backend pydantic Settings 의 기본값(bead_doe·opt_run 등은 코어 DEFAULTS 를 읽는다). 새 설정 키는 코드에만 더하고 이
스크립트를 실행하면 두 예시의 그 절 끝에 들어간다. 설명 주석이 필요하면 틀에 `키: @   # 설명` 줄을 더한다.

틀(config/esl_platform.example.tmpl.yaml) 문법 — 들여쓰기 블록 YAML + 아래 표시. 그 밖의 줄은 그대로 나간다.
  키: @                그 키의 코드 기본값(목록·묶음은 한 줄 흐름 표기)
  # 키: @              선택 키 — 주석으로만 보임(값 = 코드 기본값)
  #- 키1, 키2          예시에 싣지 않는 키(코드 기본값만) — 이 줄은 출력하지 않음
  #@dev · #@prod · #@all   다음 줄부터 그 예시에만 / 둘 다
코드 기본값과 같은 값을 틀에 직접 적으면 오류(값은 코드 한 곳). 환경별로 일부러 다른 값·코드 기본값이 없는 필수 키만 값을 적는다.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any, get_args

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join("config", "esl_platform.example.tmpl.yaml")
OUTPUTS = {"dev": os.path.join("config", "esl_platform.example.yaml"),
           "prod": os.path.join("config", "esl_platform.prod.example.yaml")}
COMMENT_COL = 38
_KEY = re.compile(r"^(?P<ind> *)(?P<opt># )?(?P<key>[A-Za-z_]\w*):(?P<rest>(?: .*)?)$")
_COMMENT = re.compile(r"""^(?P<val>(?:"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^"'#]|(?<! )#)*?)(?P<com> +#.*)?$""")
_PLAIN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$|^\.[a-z0-9]+$")


class TemplateError(ValueError):
    pass


# ---------------------------------------------------------------- 코드 기본값
def model_defaults(model: Any) -> dict[str, Any]:
    """pydantic 모델 → {키: 기본값}. 필수 키는 빠지고, 필수·null 인 하위 묶음은 그 안의 기본값만."""
    from pydantic import BaseModel

    out: dict[str, Any] = {}
    for name, f in model.model_fields.items():
        sub = next((a for a in (f.annotation, *get_args(f.annotation))
                    if isinstance(a, type) and issubclass(a, BaseModel)), None)
        v = None if f.is_required() else f.get_default(call_default_factory=True)
        if isinstance(v, BaseModel):
            v = v.model_dump(by_alias=True)
        elif v is None and sub is not None:
            v = model_defaults(sub) or None
        if v is not None or not f.is_required():
            out[f.alias or name] = v
    return out


def code_defaults() -> dict[str, Any]:
    for p in (ROOT, os.path.join(ROOT, "worker"), os.path.join(ROOT, "backend")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from esl_platform.core.config import Settings

    return model_defaults(Settings)


# ---------------------------------------------------------------- 값 → YAML 한 줄
def quoted(v: str) -> str:
    if "\n" in v:
        raise TemplateError(f"여러 줄 문자열은 예시에 쓸 수 없습니다: {v!r}")
    return "'" + v.replace("'", "''") + "'" if "\\" in v or '"' in v else f'"{v}"'


def scalar(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        s = repr(v)
        if "e" in s:                              # YAML 1.1 은 소수점·지수 부호가 있어야 숫자로 읽음(1e-06 → 1.0e-6)
            m, e = s.split("e")
            s = f"{m if '.' in m else m + '.0'}e{'-' if e[0] == '-' else '+'}{e.lstrip('+-').lstrip('0')}"
        return s
    if not isinstance(v, str):
        raise TemplateError(f"예시에 쓸 수 없는 값 형: {type(v).__name__}")
    if _PLAIN.match(v) and yaml.safe_load(v) == v:
        return v
    return quoted(v)


def flow(v: Any) -> str:
    if isinstance(v, dict):
        return "{" + ", ".join(f"{scalar(str(k))}: {flow(x)}" for k, x in v.items()) + "}"
    if isinstance(v, (list, tuple)):
        if v and all(isinstance(x, str) for x in v) and any(scalar(x) != x for x in v):
            return "[" + ", ".join(quoted(x) for x in v) + "]"          # 하나라도 따옴표가 필요하면 모두
        return "[" + ", ".join(flow(x) for x in v) + "]"
    return scalar(v)


# ---------------------------------------------------------------- 틀 → 예시
class _Section:
    def __init__(self, path: str, indent: int, tree: dict[str, Any], end: int) -> None:
        self.path, self.indent, self.tree, self.end = path, indent, tree, end
        self.seen: set[str] = set()
        self.child_indent: int | None = None


def render(template: str, profile: str, defaults: dict[str, Any]) -> str:
    if profile not in OUTPUTS:
        raise TemplateError(f"모르는 예시 이름: {profile}")
    out: list[str] = []
    stack = [_Section("", -1, defaults, 0)]
    on = True

    def close() -> None:
        s = stack.pop()
        ind = " " * (s.child_indent if s.child_indent is not None else s.indent + 2)
        extra = [f"{ind}{k}: {flow(v)}" for k, v in s.tree.items() if k not in s.seen]
        out[s.end:s.end] = extra
        for up in stack:
            up.end = max(up.end, s.end) + len(extra)

    for no, line in enumerate(template.splitlines(), 1):
        def bad(msg: str) -> TemplateError:
            return TemplateError(f"{TEMPLATE}:{no}: {msg}")

        body = line.strip()
        ind = len(line) - len(line.lstrip(" "))
        if body.startswith("#@"):
            if body not in ("#@dev", "#@prod", "#@all"):
                raise bad(f"모르는 표시 {body}")
            on = body in ("#@all", f"#@{profile}")
            continue
        if not on or body.startswith("#!"):       # #! = 틀에만 두는 설명
            continue
        omit = body.startswith("#-")
        m = None if omit else _KEY.match(line)
        val = com = ""
        if m:
            c = _COMMENT.match(m["rest"])
            if c is None:
                raise bad("값·주석을 나눌 수 없습니다")
            val, com = c["val"].strip(), (c["com"] or "").strip()
            if m["opt"] and val != "@":
                m = None                           # 보통 주석
        if omit or m:
            while ind <= stack[-1].indent:
                close()
            s = stack[-1]
        if omit:
            for k in (x.strip() for x in body[2:].split(",")):
                if k not in s.tree or k in s.seen:
                    raise bad(f"생략 키가 코드 기본값에 없거나 두 번 나옵니다: {s.path}{k}")
                s.seen.add(k)
            continue
        if m:
            key, path = m["key"], s.path + m["key"]
            if key in s.seen:
                raise bad(f"키가 두 번 나옵니다: {path}")
            s.seen.add(key)
            if s.child_indent is None:
                s.child_indent = ind
            elif s.child_indent != ind:
                raise bad(f"들여쓰기가 다릅니다: {path}")
            if val == "@":
                if key not in s.tree:
                    raise bad(f"코드 기본값이 없는 키: {path}")
                line = f"{m['ind']}{m['opt'] or ''}{key}: {flow(s.tree[key])}"
                if com:
                    line = line.ljust(COMMENT_COL) if len(line) <= COMMENT_COL - 2 else line + "   "
                    line += com
            elif val and key in s.tree and flow(yaml.safe_load(val)) == flow(s.tree[key]):
                raise bad(f"코드 기본값과 같은 값을 틀에 적었습니다 — '@' 로 바꾸세요: {path}")
        out.append(line.rstrip())
        # 이 줄까지가 자기보다 덜 들여쓴 모든 절의 끝(주석은 들여쓰기로만 판단)
        for s in stack:
            if body and ind > s.indent:
                s.end = len(out)
        if m and not val:                          # 하위 묶음 시작(목록 블록이면 코드 값이 dict 가 아니라 그대로 둠)
            sub = stack[-1].tree.get(m["key"])
            stack.append(_Section(path + ".", ind, sub if isinstance(sub, dict) else {}, len(out)))
    while stack:
        close()
    return "\n".join(out) + "\n"


def render_all(defaults: dict[str, Any] | None = None, template: str | None = None) -> dict[str, str]:
    if template is None:
        with open(os.path.join(ROOT, TEMPLATE), encoding="utf-8") as fh:
            template = fh.read()
    d = code_defaults() if defaults is None else defaults
    return {name: render(template, name, d) for name in OUTPUTS}


def main(argv: list[str]) -> int:
    stale = []
    for name, text in render_all().items():
        path = os.path.join(ROOT, OUTPUTS[name])
        try:
            with open(path, encoding="utf-8") as fh:
                cur = fh.read()
        except OSError:
            cur = ""
        if cur == text:
            continue
        stale.append(OUTPUTS[name])
        if "--check" not in argv:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            print(f"wrote {path}")
    if "--check" in argv and stale:
        print(f"{', '.join(stale)} 가 최신이 아닙니다: python scripts/gen_config_examples.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
