"""시험 도우미: 스터디 단계 코드(esl/doe/stages.py + stage_*.py)를 한 덩어리로 다룬다.

단계 모듈끼리는 이름을 직접 가져와(from … import) 쓰므로, 이름 하나를 바꿔 끼우려면 그 이름을 실제로 찾는 모듈 전부에 걸어야 한다.
"""
from __future__ import annotations

import importlib
import inspect
from pathlib import Path

import esl.doe

FILES = tuple(sorted(p.stem for p in Path(esl.doe.__file__).parent.glob("stage*.py")))      # stages + stage_*


def modules() -> list:
    return [importlib.import_module(f"esl.doe.{n}") for n in FILES]


def patch(mp, name: str, value) -> None:
    """name 을 가진 단계 모듈 전부에 value 를 건다. 아무 데도 없으면 실패(조용히 효과 없는 patch 방지)."""
    hit = [m for m in modules() if hasattr(m, name)]
    assert hit, f"단계 모듈에 {name} 없음"
    for m in hit:
        mp.setattr(m, name, value)


def get(name: str):
    """이름의 정의(어느 단계 모듈이든 같은 객체)."""
    got = [getattr(m, name) for m in modules() if hasattr(m, name)]
    assert got and all(x is got[0] for x in got), name
    return got[0]


def source() -> str:
    """단계 코드 전체 글자(정적 규칙 검사용)."""
    return "\n".join(Path(m.__file__).read_text(encoding="utf-8") for m in modules())


def functions() -> dict:
    """단계 코드에 정의된 최상위 함수 전부 {이름: 함수}."""
    return {n: f for m in modules() for n, f in inspect.getmembers(m, inspect.isfunction) if f.__module__ == m.__name__}
