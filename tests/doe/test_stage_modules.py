"""강성 스터디 단계 코드의 파일 구조(v0.26.2): 진입점 stages.py + 기능별 stage_*.py — 층 순서·순환 없음·배포 포함."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import stage_patch

ROOT = Path(__file__).resolve().parents[2]
DOE = ROOT / "esl" / "doe"
sys.path.insert(0, str(ROOT / "scripts"))
import test_affected as ta  # noqa: E402

# 층 순서(아래 → 위). 모듈은 자기보다 앞에 적힌 stage_* 만 import 한다. 새 파일은 알맞은 자리에 더하고 AGENTS.md 표에도 적는다.
LAYERS = ("stage_common", "stage_input", "stage_load", "stage_stiffness", "stage_region", "stage_jig",
          "stage_sources", "stage_select", "stage_pos_u", "stage_select_prep", "stage_jig_methods", "stage_jig_grid",
          "stage_nodal", "stage_rank", "stage_design", "stage_scene", "stage_jig_view", "stage_nodal_view",
          "stage_jig_post", "stage_solve", "stage_pos_u_eval", "stage_compare_load", "stage_mesh_ladder",
          "stage_mesh", "stage_post", "stage_compare_post")
# 진입점에 둘 수 있는 정의: 단계 목록·실행 함수·단계(bd_*) 조립
ENTRY = re.compile(r"STAGES|__all__|run_stage|bd_[a-z0-9_]+")
MAX_LINES = 1200


def _tree(name: str) -> ast.Module:
    return ast.parse((DOE / f"{name}.py").read_text(encoding="utf-8"))


def _defined(name: str) -> list[str]:
    out = []
    for n in _tree(name).body:
        if hasattr(n, "name"):
            out.append(n.name)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            out += [x.id for x in ast.walk(n) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)]
    return out


def test_layers_list_every_stage_file():
    assert sorted(LAYERS) == sorted(p.stem for p in DOE.glob("stage_*.py")) == sorted(set(stage_patch.FILES) - {"stages"})


def test_imports_go_down_only():
    """함수 안 지연 import 도 센다. stages.py 를 import 하는 esl/doe 모듈은 없다."""
    links = ta.doe_links(ROOT)
    bad = []
    for i, m in enumerate(LAYERS):
        bad += [(m, x) for x in links[m] if x.startswith("stage") and x not in LAYERS[:i]]
    assert bad == []
    assert [m for m, uses in links.items() if "stages" in uses] == []


def test_no_cycle_through_stage_modules():
    """stage_* 를 지나는 순환이 없다. 예외 하나: step_graph 의 ③ 기준 메시(mesh_mode·mesh0)는 나누기 전에도 단계 코드를 함수 안에서
    불렀다(지금은 stage_common·stage_mesh_ladder 만). 다른 esl/doe 모듈이 단계 코드를 부르거나 step_graph 가 더 부르면 실패."""
    links = ta.doe_links(ROOT)
    outside = {m: [x for x in uses if x.startswith("stage")] for m, uses in links.items() if not m.startswith("stage")}
    assert {m: v for m, v in outside.items() if v} == {"step_graph": ["stage_common", "stage_mesh_ladder"]}
    links["step_graph"] = [x for x in links["step_graph"] if not x.startswith("stage")]
    for m in ("stages", *LAYERS):
        seen, todo = set(), list(links[m])
        while todo:
            if (x := todo.pop()) not in seen:
                seen.add(x)
                todo += links[x]
        assert m not in seen, m


def test_entry_only_assembles_and_files_stay_small():
    assert [n for n in _defined("stages") if not ENTRY.fullmatch(n)] == []
    for m in ("stages", *LAYERS):
        assert len((DOE / f"{m}.py").read_text(encoding="utf-8").splitlines()) <= MAX_LINES, m


def test_each_name_is_defined_once():
    where: dict[str, list[str]] = {}
    for m in ("stages", *LAYERS):
        for n in _defined(m):
            where.setdefault(n, []).append(m)
    assert {n: ms for n, ms in where.items() if len(ms) > 1} == {}


def test_product_names_stay_on_entry():
    """backend·worker 가 esl.doe.stages 에서 읽는 이름."""
    from esl.doe import stages
    text = "\n".join(p.read_text(encoding="utf-8") for r in ("backend/esl_platform", "worker/esl_worker") for p in (ROOT / r).rglob("*.py"))
    used = set(re.findall(r"""["']esl\.doe\.stages["'],\s*["'](\w+)["']""", text))
    for fn in re.findall(r"""S = _mod\("esl\.doe\.stages"\)(.*?)(?=\ndef |\Z)""", text, re.S):
        used |= set(re.findall(r"\bS\.(\w+)", fn))
    assert {"run_stage", "Ctx", "design_sha", "select_prep_info", "jig_tie_ids_at"} <= used
    assert [n for n in sorted(used) if not hasattr(stages, n)] == []


def test_agents_table_lists_every_file():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert [m for m in LAYERS if f"| `{m}.py` |" not in text] == []


def test_deploy_copies_whole_esl_folder():
    """배포 스냅샷은 esl 폴더째 복사한다 — 파일 목록을 따로 고치지 않아도 새 모듈이 들어간다."""
    ps = (ROOT / "deploy" / "install-common.ps1").read_text(encoding="utf-8-sig")
    items = re.search(r"^\$EslAppItems = @\((.*?)\)", ps, re.M)[1]
    assert "'esl'" in items and not re.search(r"stage_\w+\.py", ps)
    assert "cp -r esl '$OUTDIR/app/esl'" in (ROOT / "deploy" / "collect-offline.sh").read_text(encoding="utf-8")
    assert re.search(r"foreach \(\$it in 'esl',", (ROOT / "deploy" / "collect-offline.ps1").read_text(encoding="utf-8-sig"))
