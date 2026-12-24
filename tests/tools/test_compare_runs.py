"""scripts/compare_runs.py 단위 시험: 심은 차이(값·배열·없어진 파일·새 파일·키)를 잡는지, 뺀 항목만 통과하는지, 실패를 같음으로 보지 않는지."""
import json
import os
import shutil
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import compare_runs as C  # noqa: E402

CASE = C.CASES[0]
DOC = {"created_at": "2026-12-23T01:02:03Z", "seconds": 1.5, "C": 12.5, "n": 3, "ok": True, "rows": [{"id": "d001", "umax": 0.25}],
       "none": None, "nan": float("nan")}


def _write(d, doc=DOC, arr=None, stamp="20261223T010203_000001Z"):
    os.makedirs(d / "post" / stamp, exist_ok=True)
    (d / "post" / "result.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    (d / "post" / "rank.csv").write_text(f"id,C\nd001,12.5\n# {d}/x {doc.get('created_at')}\n", encoding="utf-8")
    (d / "post" / stamp / "old.txt").write_text("a\n", encoding="utf-8")
    (d / "run.log").write_text(str(d), encoding="utf-8")
    np.savez(d / "u.npz", u=np.arange(6.0) if arr is None else arr, name=np.array(["a", "b"]))


@pytest.fixture()
def two(tmp_path):
    a, b = tmp_path / "base", tmp_path / "work"
    _write(a)
    _write(b, {**DOC, "created_at": "2027-01-01T00:00:00Z", "seconds": 9.0}, stamp="20270101T000000_5Z")
    return a, b


def _cmp(a, b, **kw):
    return C.Comparer("doe/x/", subst=(((str(a), "<OUT>"),), ((str(b), "<OUT>"),))).tree(str(a), str(b)).diffs


def _edit(b, **kw):
    p = b / "post" / "result.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    p.write_text(json.dumps({**d, **kw}, indent=1), encoding="utf-8")


def test_same_except_volatile(two):
    assert _cmp(*two) == []


@pytest.mark.parametrize("change,where,kind", [
    ({"C": 12.500000000000002}, "C", "value"),                     # 마지막 자리 하나
    ({"rows": [{"id": "d001", "umax": 0.26}]}, "rows.0.umax", "value"),
    ({"rows": []}, "rows", "value"),
    ({"n": 3.0}, "n", "value"),                                    # 정수 → 실수
    ({"ok": 1}, "ok", "value"),
    ({"none": 0}, "none", "value"),
    ({"new": 1}, "new", "new_key"),
    ({"created_at": None}, "created_at", "value"),                 # 시각 자리가 비면 다름
])
def test_json_change_found(two, change, where, kind):
    _edit(two[1], **change)
    assert [(d.where, d.kind) for d in _cmp(*two)] == [(where, kind)]


@pytest.mark.parametrize("key,old,new,found", [
    ("seconds", 1.5, 9, []),                                       # 값은 보지 않음(정수·실수 구분도)
    ("seconds", 1.5, None, [("seconds", "value")]),
    ("seconds", None, 1.5, [("seconds", "value")]),
    ("seconds", 1.5, float("nan"), [("seconds", "value")]),
    ("seconds", 1.5, "1.5", [("seconds", "value")]),
    ("solve_s", {"full": 1.0, "fint": 2.0}, {"full": 3.0, "fint": 4.0}, []),
    ("solve_s", {"full": 1.0, "fint": 2.0}, {"full": 3.0}, [("solve_s.fint", "missing_key")]),
    ("solve_s", {"full": 1.0}, {"full": None, "x": 1.0}, [("solve_s.full", "value"), ("solve_s.x", "new_key")]),
    ("eval_s", [1.0, 2.0], [3.0], [("eval_s", "value")]),
    ("mtime", 1, None, [("mtime", "value")]),
])
def test_volatile_key_value_ignored_but_presence_compared(two, key, old, new, found):
    """시각·소요 시간·메모리 키: 값은 빼되 있는지·null 인지·안쪽 키는 비교한다."""
    _edit(two[0], **{key: old})
    _edit(two[1], **{key: new})
    assert [(d.where, d.kind) for d in _cmp(*two)] == found


def test_volatile_key_or_log_file_removed(two):
    for d, drop in zip(two, ((), ("seconds",))):
        p = d / "post" / "result.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        p.write_text(json.dumps({k: v for k, v in doc.items() if k not in drop}, indent=1), encoding="utf-8")
    assert [(d.where, d.kind) for d in _cmp(*two)] == [("seconds", "missing_key")]
    assert [(d.where, d.kind) for d in _cmp(two[1], two[0])] == [("seconds", "new_key")]
    os.remove(two[1] / "run.log")
    assert ("doe/x/run.log", "missing_file") in [(d.file, d.kind) for d in _cmp(*two)]


def test_json_missing_key_order_and_layout(two):
    p = two[1] / "post" / "result.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    p.write_text(json.dumps({k: v for k, v in d.items() if k != "C"}, indent=1), encoding="utf-8")
    assert [(x.where, x.kind) for x in _cmp(*two)] == [("C", "missing_key")]
    p.write_text(json.dumps(dict(reversed(d.items())), indent=1), encoding="utf-8")
    assert [x.kind for x in _cmp(*two)] == ["key_order"]
    p.write_text(json.dumps(d), encoding="utf-8")
    assert [x.kind for x in _cmp(*two)] == ["text"]


@pytest.mark.parametrize("arr", [np.array([0, 1, 2, 3, 4, 5 + 1e-15 * 8]), np.arange(6.0, dtype=np.float32), np.arange(7.0),
                                 np.arange(6.0).reshape(2, 3), np.array([-0.0, 1, 2, 3, 4, 5])])
def test_array_change_found(two, arr):
    np.savez(two[1] / "u.npz", u=arr, name=np.array(["a", "b"]))
    assert [(d.where, d.kind) for d in _cmp(*two)] == [("u", "array")]


def test_array_same_content_other_compression(two):
    np.savez_compressed(two[1] / "u.npz", name=np.array(["a", "b"]), u=np.arange(6.0))
    assert _cmp(*two) == []


def test_array_missing_added_and_broken(two):
    np.savez(two[1] / "u.npz", u=np.arange(6.0), extra=np.zeros(1))
    assert sorted((d.where, d.kind) for d in _cmp(*two)) == [("extra", "new_key"), ("name", "missing_key")]
    (two[1] / "u.npz").write_bytes(b"broken")
    assert [d.kind for d in _cmp(*two)] == ["bytes"]


def test_missing_and_extra_file(two):
    os.remove(two[1] / "post" / "rank.csv")
    (two[1] / "post" / "new.csv").write_text("x", encoding="utf-8")
    assert sorted((d.file, d.kind) for d in _cmp(*two)) == [("doe/x/post/new.csv", "extra_file"),
                                                            ("doe/x/post/rank.csv", "missing_file")]


def test_text_and_binary_change(two):
    (two[1] / "post" / "rank.csv").write_text("id,C\nd001,12.6\n", encoding="utf-8")
    for d, b in zip(two, (b"\xff\x00\x01", b"\xff\x00\x02")):
        (d / "a.png").write_bytes(b)
    assert sorted(d.kind for d in _cmp(*two)) == ["bytes", "text"]


def test_dropped_items_are_scoped(tmp_path):
    """input_sha256 은 격자 지그 스터디의 done.json 에서만, 전달 캐시는 셋째 값만 뺀다."""
    def run(prefix, name, x, y):
        a, b = tmp_path / prefix / "a", tmp_path / prefix / "b"
        for d, v in ((a, x), (b, y)):
            d.mkdir(parents=True)
            (d / name).write_text(json.dumps(v), encoding="utf-8")
        return C.Comparer(f"doe/{prefix}/").tree(str(a), str(b)).diffs
    x, y = {"input_sha256": "a"}, {"input_sha256": "b"}
    assert not run("cmp_grid", "done.json", x, y)
    assert run("same_lt", "done.json", x, y) and run("cmp_grid_force", "result.json", x, y)
    for k, (m, n) in enumerate((([1.0, 0, 0.1], 0), ([1.5, 0, 0.1], 1))):
        a, b = tmp_path / f"t{k}a" / "p", tmp_path / f"t{k}b" / "p"
        for d, v in ((a, [1.0, 0, 0.9]), (b, m)):
            d.mkdir(parents=True)
            np.savez(d / "transfer.npz", k_meta=np.array(v))
        assert len(C.Comparer("doe/x/").tree(str(a.parent), str(b.parent)).diffs) == n


def test_expect_and_new_keys(two, capsys):
    _edit(two[1], C=99.0, new=1)
    ds = _cmp(*two)
    assert C.apply_expect(ds, ["*/result.json#C", "*/none.json"]) == ["*/none.json"]
    assert [bool(d.allowed) for d in ds] == [True, False]
    C.apply_expect(ds, [], allow_new_keys=True)
    assert all(d.allowed for d in ds)
    assert C.report({CASE: C.Result(ds, 3, 10)}, {}, [], 20) == C.EXIT_SAME
    out = capsys.readouterr().out
    assert "의도한 차이 2건" in out and "--expect */result.json#C" in out and "--allow-new-keys" in out
    ds2 = _cmp(*two)
    C.apply_expect(ds2, [], allow_new_keys=True)                   # 새 키 허용이 바뀐 값까지 덮지 않음
    assert [d.where for d in ds2 if not d.allowed] == ["C"]
    assert C.report({CASE: C.Result(ds2, 3, 10)}, {}, [], 20) == C.EXIT_DIFF


def test_failure_is_never_same(tmp_path, capsys):
    assert C.report({}, {}, [], 20) == C.EXIT_FAILED
    assert C.report({CASE: C.Result([], 3, 10)}, {C.CASES[1]: "기준 쪽 종료코드 1"}, [], 20) == C.EXIT_FAILED
    assert "같음으로 판정할 수 없음" in capsys.readouterr().out
    err, _ = C.run_side("base", str(tmp_path / "no_tree"), CASE, str(tmp_path / "w"), 60)
    assert err.startswith("종료코드")
    assert C.main(["--base", "no-such-ref-xyz", "--case", CASE.name]) == C.EXIT_FAILED


def test_partial_run_says_so(monkeypatch, capsys):
    """--case·--area 로 일부만 돌리면 PR 판정용이 아니라고 적는다. 전체면 적지 않는다."""
    monkeypatch.setattr(C, "_git", lambda *a: "0" * 40)
    monkeypatch.setattr(C, "run_side", lambda *a: ("", 0.0))
    monkeypatch.setattr(C, "compare_case", lambda c, trees, work: C.Result([], 1, 1))
    monkeypatch.setattr(C.subprocess, "run", lambda *a, **k: None)
    note = "일부 사례만 비교"
    for argv, want in ((["--case", CASE.name], True), (["--area", "doe"], True), ([], False)):
        assert C.main(argv) == C.EXIT_SAME
        out = capsys.readouterr().out
        assert (note in out) is want and ("PR 판정에는 전체 실행" in out) is want


def test_empty_output_is_failure(tmp_path):
    """도구가 끝났어도 산출물이 없으면 실패 — 양쪽이 똑같이 비어도 같음이 아니다."""
    tree = tmp_path / "tree"
    for m in ("esl", "packages/beadgraph/src/beadgraph"):
        (tree / m).mkdir(parents=True)
        (tree / m / "__init__.py").write_text("", encoding="utf-8")
    tool = tree / CASE.folder
    tool.mkdir(parents=True)
    (tool / f"{CASE.module}.py").write_text("def compute(case, tmp, mp):\n    return {'x': 1}\n", encoding="utf-8")
    assert C.run_side("base", str(tree), CASE, str(tmp_path / "w1"), 60)[0] == "산출물이 비어 있음"
    (tool / f"{CASE.module}.py").write_text("def compute(case, tmp, mp):\n    return {}\n", encoding="utf-8")
    assert "아무 산출물도" in C.run_side("base", str(tree), CASE, str(tmp_path / "w2"), 60)[0]
    shutil.rmtree(tree / "esl")
    assert C.run_side("base", str(tree), CASE, str(tmp_path / "w3"), 60)[0]


def test_cases_point_to_real_tools():
    assert len({(c.area, c.name) for c in C.CASES}) == len(C.CASES)
    for c in C.CASES:
        assert os.path.isfile(os.path.join(ROOT, c.folder, c.module + ".py")) and c.how in C._RUNNERS
    assert {"doe", "case", "library", "graph", "verify", "mesh", "io", "view3d"} == set(C.AREAS)
    with pytest.raises(ValueError):
        C.select(["nope"], [])


def test_string_array_width_is_not_a_difference_but_text_is(two):
    """글 배열의 폭은 글 길이로 정해짐: 뺀 항목(출력 폴더 경로)의 길이만 다르면 같음, 글이 다르면 다름."""
    a, b = two
    np.savez(a / "s.npz", s=np.array([f"{a}/x"]))
    np.savez(b / "s.npz", s=np.array([f"{b}/x"]))
    assert _cmp(a, b) == []
    np.savez(b / "s.npz", s=np.array([f"{b}/xy"]))
    assert [(d.where, d.kind) for d in _cmp(a, b)] == [("s", "array")]
