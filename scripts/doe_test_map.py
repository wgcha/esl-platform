#!/usr/bin/env python3
"""시험 파일별로 실제 실행한 esl/doe 모듈의 표 tests/doe_modules.json 을 만든다(scripts/test_affected.py 가 읽음).

esl/doe 의 stage_* 모듈은 진입점 stages.py 를 거쳐 모두 이어져 있어 import 관계로는 시험을 좁힐 수 없다. 그래서 tests/doe 의
시험 파일을 하나씩 따로 실행하며 어느 모듈의 함수가 실제로 불렸는지 적는다(시험 확인을 겸한다).
- 모듈 최상위(import 때) 실행과 그 안에서 부른 함수는 세지 않는다. 시험 파일의 최상위에서 부른 것은 센다.
- 자식 프로세스(multiprocessing spawn, subprocess)에서 실행된 것도 센다(PYTHONPATH 의 sitecustomize 가 기록기를 켠다).
- 실패한 시험이 있는 파일은 끝까지 가지 못했을 수 있으므로 failed 로 적는다. test_affected.py 는 그 파일을 항상 고른다.

    python scripts/doe_test_map.py [--jobs 4] [시험 파일 ...]      파일을 주면 그 행만 고친다. Python 3.12 이상(sys.monitoring).

종료 코드: 0 모두 통과 / 1 실패한 시험 있음(표는 쓴다) / 2 도구 실패(표를 쓰지 않는다).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACE_ENV = "ESL_DOE_TRACE"           # 기록 파일. 자식 프로세스가 물려받는다


# ---------------------------------------------------------------- 기록기(시험 프로세스와 그 자식 안)
def install_tracer(root: str, out: str) -> None:
    """esl/doe 함수가 처음 불릴 때 '모듈<TAB>함수' 한 줄을 바로 덧붙인다(강제 종료되는 자식도 남도록)."""
    mon = sys.monitoring
    doe = os.path.join(root, "esl", "doe") + os.sep
    prod = (os.path.join(root, "esl") + os.sep, os.path.join(root, "packages") + os.sep)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)

    def on_start(code, _offset):
        fn = code.co_filename
        if not fn.startswith(doe) or not code.co_flags & 0x1:            # 0x1 = CO_OPTIMIZED: 모듈·클래스 본문에는 없다
            return mon.DISABLE
        f = sys._getframe(1)
        while f is not None:                                            # 제품 모듈을 import 하는 중에 불린 것은 세지 않는다(나중 호출은 센다)
            if f.f_code.co_name == "<module>":
                if f.f_code.co_filename.startswith(prod):
                    return None
                break
            f = f.f_back
        os.write(fd, f"{fn[len(doe):-3].replace(os.sep, '.')}\t{code.co_qualname}\n".encode())
        return mon.DISABLE

    mon.use_tool_id(4, "esl_doe_test_map")
    mon.register_callback(4, mon.events.PY_START, on_start)
    mon.set_events(4, mon.events.PY_START)


SITE = """import os, sys
if os.environ.get({env!r}):
    import importlib.util as u
    s = u.spec_from_file_location("_esl_doe_test_map", {me!r})
    m = u.module_from_spec(s)
    s.loader.exec_module(m)
    m.install_tracer({root!r}, os.environ[{env!r}])
"""


# ---------------------------------------------------------------- 표 만들기
def run_file(test: str, tmp: Path, ta, root: Path) -> dict:
    key = test.replace("/", "_").removesuffix(".py")
    trace, log = tmp / f"{key}.trace", tmp / f"{key}.log"
    trace.touch()
    env = ta._env(root)
    env["PYTHONPATH"] = os.pathsep.join([str(tmp / "site"), env["PYTHONPATH"]])
    env[TRACE_ENV] = str(trace)
    env["ESL_SG_CACHE"] = str(tmp / f"{key}.cache")                     # 디스크 캐시로 건너뛴 함수가 표에서 빠지지 않게 빈 폴더로
    t0 = time.monotonic()
    with log.open("wb") as fh:
        rc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-m", "not recorded_golden", test],
                            cwd=root, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
    if rc not in (0, 1, 5):
        raise ta.ToolError(f"{test}: pytest 종료 코드 {rc} — {log}")
    mods = sorted({x.split("\t")[0] for x in trace.read_text(encoding="utf-8").splitlines()})
    return {"digest": ta.test_digest(root, test), "seconds": round(time.monotonic() - t0, 1), **({"failed": True} if rc == 1 else {}),
            "modules": mods}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="시험 파일별로 실행한 esl/doe 모듈 표 만들기")
    ap.add_argument("files", nargs="*")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    ap.add_argument("--keep", type=Path, help="기록·로그를 남길 폴더(기본: 임시 폴더, 실패가 없으면 지움)")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_affected as ta
    if sys.version_info < (3, 12):
        print("도구 실패: Python 3.12 이상 필요(sys.monitoring)", file=sys.stderr)
        return 2
    root = a.root.resolve()
    tests = sorted(p.relative_to(root).as_posix() for p in (root / ta.DOE_TESTS).rglob("test_*.py"))
    todo = a.files or tests
    old = ta.load_doe_map(root) if a.files else None
    if [f for f in todo if f not in tests] or (a.files and old is None):
        print(f"도구 실패: {ta.DOE_TESTS} 의 시험 파일이 아니거나, 고칠 표가 없음", file=sys.stderr)
        return 2
    keep = a.keep or Path(tempfile.mkdtemp(prefix="esl-doe-map-"))
    (keep / "site").mkdir(parents=True, exist_ok=True)
    (keep / "site" / "sitecustomize.py").write_text(SITE.format(env=TRACE_ENV, me=os.path.abspath(__file__), root=str(root)), encoding="utf-8")
    sec = {t: r.get("seconds", 0) for t, r in ((ta.load_doe_map(root) or {}).get("tests") or {}).items()}
    rows: dict[str, dict] = {}
    try:
        with cf.ThreadPoolExecutor(max(1, a.jobs)) as ex:
            futs = {ex.submit(run_file, t, keep, ta, root): t for t in sorted(todo, key=lambda t: -sec.get(t, 1e9))}
            for fu in cf.as_completed(futs):
                t = futs[fu]
                rows[t] = fu.result()
                print(f"{'실패' if rows[t].get('failed') else '통과'} {t} {rows[t]['seconds']:.0f}초 모듈 {len(rows[t]['modules'])}개", flush=True)
    except (ta.ToolError, OSError) as e:
        print(f"도구 실패: {e}", file=sys.stderr)
        return 2
    rows = {**{t: r for t, r in ((old or {}).get("tests") or {}).items() if t in tests}, **rows}
    doc = {"about": "scripts/doe_test_map.py 가 만든다. 손으로 고치지 않는다.", "sources": ta.doe_sources(root), "links": ta.doe_links(root), "tests": dict(sorted(rows.items()))}
    (root / ta.DOE_MAP).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    bad = [t for t in todo if rows[t].get("failed")]
    print(f"{ta.DOE_MAP}: 시험 파일 {len(rows)}개" + (f", 실패 {len(bad)}개 — 기록 {keep}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
