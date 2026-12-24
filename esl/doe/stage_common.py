"""강성 스터디 단계 — 공통: 실행 맥락 Ctx(설정·쓰기 보호·진행률), 스냅샷 선택값 읽기(기준 메시 출처·선택 형식·하중 전달 계획·비드 모양 규칙),
스터디 폴더의 문서·이름·경로, 문구 틀, 결과 모으기.
층: 맨 아래(다른 stage_* 를 쓰지 않음).
위(쓰는 곳) = stage_input·stage_load·stage_stiffness·stage_region·stage_jig·stage_sources·stage_select 등 27개. 여기를 고치면 스터디 시험 거의 전부가 관련 시험이다.
계약: esl_bead_doe.md §4·§9, esl_step_compare.md, esl_load_transfer.md, esl_bead_shape_v021.md, esl_bead_select.md, esl_bead_pos_u.md.
"""
from __future__ import annotations

import os
import shutil

from esl.doe import opt_settings, settings
from esl.doe import evaluate as ev
from esl.doe import matrix as mx
from esl.doe import paicad_io as pio
from esl.doe import rank as rk
from esl.doe import scenario as sc
from esl.doe import transfer_plan as tp
from esl.errors import EslError
from esl.fsutil import atomic_replace
from esl.library import _util as U


BASELINE = "d000"
NOISE = "noise"
FAILED_SOLVE_CODES = ("SUPPORT_DEGENERATE", "SOLVER_SINGULAR", "SOLVER_OUT_OF_MEMORY", "NODE_NOT_IN_PART",
                      "MAPPING_DEGENERATE", "INPUT_INVALID", "UNSUPPORTED_ELEMENT")
FAILED_MORPH_CODES = ("MORPH_NODES_MISSING", "RAD_PARSE_ERROR", "PATH_OUTSIDE_ROOT")


# ---------------------------------------------------------------- 공통
class Ctx:
    def __init__(self, spec: dict):
        self.spec = spec
        self.D = spec["doe"]
        self.out = os.path.abspath(spec["out"])
        self.full_cfg = self.D.get("cfg") or {}
        self.cfg = settings({"bead_doe": self.full_cfg.get("bead_doe") or {}})
        self.ocfg = opt_settings(self.full_cfg)
        self.scn = self.D["scenario"]
        self.writer = U.Writer(self.out, inputs=self.inputs())
        self.max_mb = float(self.cfg["limits"]["max_json_mb"])
        self._prog_last = -1

    def inputs(self) -> list:
        ins = [("라이브러리 항목", e["dir"]) for e in self.D.get("entries") or []]
        b = self.D.get("base") or {}
        if b.get("case_dir") or b.get("rad_path"):
            ins.append(("Case 입력", b.get("case_dir") or os.path.dirname(b["rad_path"])))
        m = self.D.get("mesh") or {}
        if m.get("upload_root"):
            ins.append(("업로드", m["upload_root"]))
        st = self.D.get("step") or {}
        if st.get("path"):
            ins.append(("STEP 업로드", os.path.dirname(st["path"])))
        for sh in self.D.get("shapes") or []:          # ④ 형상 STEP 업로드(읽기만)
            if sh.get("source") == "mesh" and sh.get("upload_root"):    # v0.16.0 메시 형상 = 업로드 폴더 전체(주 + include)
                ins.append(("메시 업로드", sh["upload_root"]))
            elif sh.get("path"):
                ins.append(("STEP 업로드", os.path.dirname(sh["path"])))
        ins += [tuple(x) for x in self.D.get("input_roots") or []]
        return ins

    def p(self, *parts) -> str:
        return os.path.join(self.out, *parts)

    def progress(self, pct: float) -> None:
        path = self.spec.get("progress_path")
        v = int(max(0.0, min(100.0, float(pct))))
        if not path or v <= self._prog_last:
            return
        self._prog_last = v
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="ascii") as fh:
            fh.write(str(v))
        atomic_replace(tmp, path)

    def write_json(self, rel: str, obj) -> str:
        p = self.p(rel)
        self.writer.makedirs(os.path.dirname(p))
        U.write_json(self.writer.guard(p), obj)
        return rel

    def fresh(self, rel: str) -> str:
        return self.writer.fresh_dir(self.p(rel), self.out)

    def entries(self, raw: bool = True) -> list:
        from esl.library.entry import load
        return [load(e["dir"], raw=raw) for e in self.D["entries"]]

    def parse_kw(self) -> dict:
        cc = (self.D.get("core") or {}).get("case") or {}
        return {"match": cc.get("part_title_match") or "exact_ci",
                "max_include_depth": int(cc.get("rad_include_max_depth") or 8),
                "include_path_map": cc.get("include_path_map") or None}

    def coord_tol(self) -> float:
        from esl.config import COORD_CHECK_DEFAULTS
        return float(((self.D.get("core") or {}).get("coord_check") or {}).get("max_rel")
                     or COORD_CHECK_DEFAULTS["max_rel"])

    def max_line(self):
        from esl.rad.parser import max_line_bytes_of
        return max_line_bytes_of((self.D.get("core") or {}).get("case"))

    def solver_cfg(self) -> dict:
        return self.ocfg["solver"]

    def mapping_opts(self) -> dict | None:
        return self.D.get("mapping") or None


def _copy_verified(src: str, dst: str, writer: U.Writer, sha: str | None = None) -> str:
    s0 = U.sha256_file(src)
    if sha and s0 != sha:
        raise EslError("STEP_INVALID", "업로드 STEP sha256 이 등록값과 다름")
    writer.makedirs(os.path.dirname(dst))
    shutil.copyfile(src, writer.guard(dst))
    if U.sha256_file(dst) != s0:
        raise EslError("STEP_INVALID", "STEP 복사본 sha256 불일치")
    return s0


# ---------------------------------------------------------------- 1 BD_INPUT
def select_base(c: Ctx) -> str:
    """v0.16.2 AD-D-13: select 기준 메시 출처 ``case``(① Case 제자리, 기본) | ``mesh``(② B 메시 업로드) | v0.18.0 SG-D-1
    ``step``(③ STEP → ④ 사다리 메시). 스펙 ``doe.select_base``(백엔드가 ``inputs.select_base`` 를 그대로 넣음), 없으면 준비 결과
    ``prep/input.json`` 의 값, 그것도 없으면 case."""
    v = c.D.get("select_base")
    if v is None and os.path.isfile(c.p("prep", "input.json")):
        v = U.read_json(c.p("prep", "input.json")).get("select_base")
    return v if v in ("mesh", "step") else "case"


def _is_step_base(c: Ctx) -> bool:
    """v0.18.0 새 ③(select + select_base step — esl_step_graph.md). legacy ``scenario step`` 은 아님."""
    return c.scn == "select" and select_base(c) == "step"


def select_schema(c: Ctx) -> int:
    """v0.17.0 BG-D-35: select 선택 형식 1 | 2(그래프). 스펙 ``doe.select_schema``(백엔드가 ``inputs.select_schema`` 를
    그대로 넣음), 없으면 준비 결과 prep/input.json 의 값, 그것도 없으면 1(키 없음 = 1 — 기존 스터디 불변)."""
    v = c.D.get("select_schema")
    if v is None and os.path.isfile(c.p("prep", "input.json")):
        v = U.read_json(c.p("prep", "input.json")).get("select_schema")
    return 2 if v == 2 else 1


def _is_mesh_base(c: Ctx) -> bool:
    """② B 메시 기준(legacy ``mesh`` 시나리오 또는 select + select_base mesh — AD-D-18)."""
    return c.scn == "mesh" or (c.scn == "select" and select_base(c) == "mesh")


def bead_source(c: Ctx) -> str:
    """v0.16.2 AD-D-1: select 초기 선택 출처 ``auto`` | ``manual``(기본). 스펙 ``doe.bead_source``(백엔드가 ``inputs.bead_source``
    를 그대로 넣음), 없으면 ``prep/input.json`` 의 값."""
    v = c.D.get("bead_source")
    if v is None and os.path.isfile(c.p("prep", "input.json")):
        v = U.read_json(c.p("prep", "input.json")).get("bead_source")
    return "auto" if v == "auto" else "manual"


# ---------------------------------------------------------------- BD_MATRIX
def params_table(c: Ctx) -> list:
    if c.scn == "select":
        return U.read_json(os.path.join(_sel_dir(c, _sel_rev_doc(c)["selection_sha256"]), "params.json"))["params"]
    return U.read_json(c.p("prep", "params.json"))["params"]


# ---------------------------------------------------------------- BD_EVAL (안 1개)
def _matrix(c: Ctx) -> dict:
    return U.read_json(c.p("doe", str(int(c.D["rev"])), "matrix.json"))


def _design_values(c: Ctx, did: str) -> dict:
    if did == NOISE or c.scn == "compare":       # ④ 변수 없음
        return {}
    for x in _matrix(c)["designs"]:
        if x["id"] == did:
            return dict(x["values"]) if did != BASELINE else {}
    raise EslError("INPUT_INVALID", f"행렬에 없는 안: {did}")


def design_dir(c: Ctx, did: str) -> str:
    return c.p("run", "designs", did)


# ---------------------------------------------------------------- BD_POST
def _preview_states(c: Ctx, ids: list[str]) -> dict:
    gd = c.p("doe", str(int(c.D["rev"])), "grid")
    if not os.path.isfile(os.path.join(gd, pio.GRID_MANIFEST)):
        return {}
    g = pio.read_grid(gd, ids, c.max_mb)
    want = set(ids)          # 워커가 넣는 공칭 셀(nominal — 공칭 썸네일용)은 안이 아님
    return {r["id"]: r for r in g["cells"] if r["id"] in want}


def _collect(c: Ctx, m: dict) -> tuple[list[dict], dict]:
    ids = [x["id"] for x in m["designs"]]
    pv = _preview_states(c, [i for i in ids if i != BASELINE])
    out = []
    for x in m["designs"]:
        p = os.path.join(design_dir(c, x["id"]), ev.RESULT_JSON)
        if os.path.isfile(p):
            out.append(U.read_json(p))
            continue
        st = (pv.get(x["id"]) or {}).get("state") or "CANCELED"
        if st == "READY":
            st = "CANCELED"
        out.append(ev.result_doc(x["id"], st, x["values"], code=(pv.get(x["id"]) or {}).get("code")))
    return out, pv


def _annotate(c: Ctx, R: dict, results: list, labels: dict) -> str | None:
    """순위 행 주석(주 순위·v0.23.3 하중 정의 보기 공용): per_esl 라벨, select 경고 행 warn·경고 없는 최상위(SR-D-11),
    극단 요소 경고(AD-D-8). 반환 = best_clean(select 만, 아니면 None)."""
    for x in R["ranking"]:
        for p in x["per_esl"]:
            p["label"] = labels.get(p["entry_id"], p["entry_id"][:8])
    best_clean = None
    if c.scn == "select":                        # v0.16.1 SR-D-11: 경고 안도 순위 그대로 + 행 warn, 경고 없는 최상위
        rw = {r["id"]: [str(w["code"]).replace("SELECT_", "", 1) for w in r.get("select_warnings") or []]
              for r in results}
        for x in R["ranking"]:
            if rw.get(x["id"]):
                x["warn"] = rw[x["id"]]
        best_clean = next((x["id"] for x in R["ranking"] if not x.get("warn")), None)
    mwn = {r["id"]: [str(w["code"]) for w in r.get("morph_warnings") or []] for r in results}
    for x in R["ranking"]:                       # v0.16.2 AD-D-8: 극단 요소 경고 안 ⚠(시나리오 무관 — 없으면 키 없음, 바이트 불변)
        if mwn.get(x["id"]):
            x["warn"] = list(x.get("warn") or []) + [k for k in mwn[x["id"]] if k not in (x.get("warn") or [])]
    return best_clean


def _sens(c: Ctx, m: dict, results: list, score: dict) -> dict:
    """민감도(주 순위·하중 정의 보기 공용): 표본 = OK 이고 score 가 있는 안(베이스라인 = 공칭 값). score = {id: 값 | None}."""
    sp = m["spec"]
    nom = mx.nominal_values(sp, params_table(c))
    samples = [{"values": {**nom, **(r["values"] if r["id"] != BASELINE else {})}, "score": score.get(r["id"])}
               for r in results if r.get("status") == "OK" and score.get(r["id"]) is not None]   # 순위 밖(지표 null) 안 제외
    return rk.sensitivity(samples, sp["params"], method=sp["method"], levels=sp.get("levels"),
                          round_mm=c.cfg["doe"]["round_mm"])


# ---------------------------------------------------------------- ④ 형상 직접 비교 (v0.14.0, esl_step_compare.md §5)
# 폴더: input/shapes/<did>.step · prep/{shapes.json, shapes/<did>/mesh/, base.json, base_mesh.npz, loads.npz, compare.json}
# · run/designs/<did>/ · post/ · best/<did>/(형상 메시 ch_r.rad·ch_r.fem) · report.html. paicad 단계 없음(BD_GEOM SKIPPED).
def _cmp_shapes(c: Ctx) -> list[dict]:
    return list(U.read_json(c.p("prep", sc.SHAPES_JSON))["shapes"])


def _cmp_by(c: Ctx) -> dict:
    if not hasattr(c, "_cmp_by_cache"):
        try:
            c._cmp_by_cache = {s["id"]: s for s in _cmp_shapes(c)}
        except (OSError, ValueError, KeyError):
            c._cmp_by_cache = {}
    return c._cmp_by_cache


def _cmp_name(c: Ctx, did: str) -> str:
    return str((_cmp_by(c).get(did) or {}).get("name") or did)


def _cmp_props(c: Ctx) -> dict:
    p = c.D.get("props")
    if not p:
        raise EslError("INPUT_INVALID", "④ 쉘 물성(props)이 없음")
    return {"t": float(p["t"]), "E": float(p["E"]), "nu": float(p["nu"])}


def _cmp_mesh_dir(c: Ctx, did: str) -> str:
    return c.p("prep", "shapes", did, "mesh")


def _cmp_doc(c: Ctx) -> dict:
    return U.read_json(c.p("prep", sc.COMPARE_JSON))


def _cmp_text(_code: str, /, **kw) -> str:
    """'CODE: 문구'(resources/doe_messages.json 틀 — 자리 표시자 누락은 그대로 둠). 코드는 위치 전용(틀의 {code} 자리 표시자 키워드와 충돌 없음)."""
    from esl.doe import load_messages
    code = _code
    try:
        tpl = str(load_messages()["messages"].get(code) or code)
    except Exception:                                       # noqa: BLE001 - 문구 누락으로 실패하지 않음
        tpl = code

    class _D(dict):
        def __missing__(self, k):
            return "{" + k + "}"
    return f"{code}: {tpl.format_map(_D(kw))}"


# ---------------------------------------------------------------- v0.16.0 메시 방식(esl_compare_mesh_options.md §4A·§7)
MESH_METHODS = ("cad", "refine", "remesh", "fallback", "mesh_input", "defeature")   # v0.16.1 defeature(SR-D-20)


def _cmp_mode(c: Ctx) -> tuple[str, list[str]]:
    """(메시 모드, 사다리). 스냅샷 doe.mesh_mode 가 없으면(v0.15.x 스터디·코어 직접 호출) cad(C2-D-15). auto 사다리 = 스냅샷
    mesh_ladder(백엔드가 '세분화 허용' 반영) → 없으면 설정 compare.mesh.ladder."""
    from esl.doe import mesh_refine as mr
    mode = str(c.D.get("mesh_mode") or "cad")
    if mode != "auto":
        return mode, mr.ladder(c.cfg, mode)
    lad = c.D.get("mesh_ladder")
    if lad is None:
        return mode, mr.ladder(c.cfg, "auto")
    lad = [str(x) for x in lad]
    if any(x not in mr.STAGES for x in lad) or len(set(lad)) != len(lad) or (lad and lad[0] != "cad"):
        raise EslError("CONFIG_INVALID", f"mesh_ladder {lad} — 단계 ⊆ {list(mr.STAGES)}, cad 맨 앞, 중복 금지")
    return mode, lad or ["cad"]


# ---------------------------------------------------------------- v0.20.0 하중 전달 (esl_load_transfer.md — 계획 표 §13.3)
# 공용 모듈 load_transfer(모드 무관) + 계획 표 transfer_plan + ④ 전용 compare_lt. 하중 자리는 ``_plan_loads`` 하나 —
# 시나리오 이름으로 분기하지 않고 계획 필드(reuse·identity·placement·mask)만 읽는다.
LT_JSON = "load_transfer.json"
LT_DIAG_JSON = "load_transfer_diag.json"
LT_REGION_NPZ = "region.npz"
LT_TRANSFER_NPZ = "transfer.npz"
LT_LOADS_ALT = "loads_alt.npz"
LT_CSV_COLS = ["lt_method", "lt_far_frac", "lt_dM_rel", "score_alt"]
LT_SEP = "\x1f"                                 # 진단 풀이 하중 id = entry_id + LT_SEP + variant(결과 per_esl 에는 안 들어감)


def _lt(c: Ctx) -> dict | None:
    """스냅샷 doe.load_transfer(해석된 설정) — 없으면 None(legacy, 각 모드 지금 경로 그대로 LT-11·18)."""
    if c.scn not in ("same", "mesh", "step", "compare", "select"):
        return None
    if not hasattr(c, "_lt_cache"):
        c._lt_cache = tp.resolve(c.D.get("load_transfer"), c.scn)
    return c._lt_cache


def _lt_plan(c: Ctx) -> dict:
    return tp.plan_for(c.scn, select_base(c) if c.scn == "select" else None)


# ---------------------------------------------------------------- v0.21.0 BEAD_SHAPE(esl_bead_shape_v021.md §2) — 계획 열만 읽음
def _shape(c: Ctx) -> dict | None:
    """SH-1: 스냅샷 ``doe.shape_rules`` 해석(``transfer_plan.resolve_shape``). None = 키 없음 = v0.20.0 동작(legacy). 잘못된 블록 =
    CONFIG_INVALID. Ctx 마다 1회."""
    if not hasattr(c, "_shape_rules"):
        d = getattr(c, "D", None)                    # D 없는 최소 Ctx(단위 시험 스텁) = 키 없음 = legacy
        c._shape_rules = tp.resolve_shape(d.get("shape_rules") if isinstance(d, dict) else None, getattr(c, "cfg", None))
    return c._shape_rules


def _ds(c: Ctx) -> tuple[str | None, dict | None]:
    """v0.24.7 DM(§1.1): 스냅샷 ``doe.depth_section``(None = 키 없음 = entry_fixed 옛 동작) + rules(floor_fixed 일 때만 — 스냅샷
    ``depth_section_rules``, 없으면 지금 설정). 모르는 값 = CONFIG_INVALID."""
    from esl.morph import section as sec
    d = getattr(c, "D", None)
    v = d.get("depth_section") if isinstance(d, dict) else None
    if not sec.is_floor(v):
        return v, None
    now = getattr(c, "cfg", {}).get("depth_section_rules") or {}
    r = {**now, **(d.get("depth_section_rules") or {})}       # 개정 전 스냅샷의 빠진 키 = 지금 설정(DM-30·31)
    return v, r


def _bs(c: Ctx, col: str) -> str:
    """SH-2: 계획 표 열(bs_wpart·bs_guard·bs_route·bs_mq) 값. 새 스냅샷이 아니면 none(옛 스터디). 시나리오 이름으로 분기하지 않는다."""
    return str(_lt_plan(c)[col]) if _shape(c) is not None else "none"


# ---------------------------------------------------------------- v0.15.0 비드 직접 선택 select (esl_bead_select.md §8)
# 폴더: prep/{base_mesh.npz, base.json, input.json(STEP 없음), fixed/(워커 fixed-scan, 없을 수 있음), loads.npz, params.json(빈 표),
# plan.json, select/{part.glb, select.bin, select_manifest.json}} · select/<sel_sha12>/{derived.json, derived.npz, basis.npz,
# basis.json, params.json} · doe/<rev>/{matrix.json, …, selection.json, grid/{grid_manifest.json, cells/<id>/thumb.png}} ·
# run/designs/<did>/ · best/<did>/{values.json, selection.json, include/<rel>(/NODE 좌표만 교체), ch_r.rad, ch_r.fem}.
# 코어는 paicad 를 쓰지 않는다(BS-D-15). 선택(SelectionIn)은 spec doe.selection = {rev, sha256, input} 로 받는다.
SEL_REV_JSON = "selection.json"


def _sel_dir(c: Ctx, sha: str) -> str:
    return c.p("select", str(sha)[:12])


def _sel_rev_doc(c: Ctx) -> dict:
    p = c.p("doe", str(int(c.D["rev"])), SEL_REV_JSON)
    if not os.path.isfile(p):
        raise EslError("PREVIEW_NOT_READY", "선택 기저(doe/<rev>/selection.json)가 없음 — 미리보기(행렬) 먼저")
    return U.read_json(p)


def _sel_text(_code: str, /, **kw) -> str:
    """'CODE: 문구'(doe_messages 틀 — 자리 표시자 누락은 그대로)."""
    return _cmp_text(_code, **kw)


# ====================================================================== v0.24.9 PU — 위치 변수 U(esl_bead_pos_u.md)
LF_JSON = "load_follow.json"                    # prep/load_follow.json(spatial 스터디만 — PU-17)


def _lf(c: Ctx) -> dict | None:
    """하중 공간 고정 설정(pos_u 블록 있는 스냅샷만): 스냅샷 doe.load_follow.cell_mm(없으면 설정) + noise_floor_min(해시 밖·설정)."""
    if _pos_u(c) is None:
        return None
    b = (c.D.get("load_follow") if isinstance(c.D, dict) else None) or {}
    cfg = c.cfg["load_follow"]
    return {"cell_mm": float(b.get("cell_mm", cfg["cell_mm"])), "noise_floor_min": float(cfg["noise_floor_min"])}


def _lf_mode(c: Ctx) -> str | None:
    """이 행렬의 load_follow(matrix.json — BD_MATRIX 가 계획 열 load_follow_effective 로 정함). pos_u 없음 = None(키 없음)."""
    if _pos_u(c) is None:
        return None
    try:
        return str(_matrix(c).get("load_follow") or "node")
    except (OSError, KeyError, ValueError, TypeError, EslError):
        return "node"


def _msg_fmt(code: str, **kw) -> str:
    from esl.doe import message
    t = message(code)
    try:
        return t.format(**kw)
    except (KeyError, IndexError, ValueError):
        return t


def _vbm():
    from esl.morph import virtual_bead as vbm
    return vbm


def _vb(c: Ctx) -> dict | None:
    """v0.25.0 VB §7.2: 스냅샷 doe.virtual_bead 블록(없음 = None — 옛 스터디 VB_SCOPE)."""
    d = getattr(c, "D", None)
    v = d.get("virtual_bead") if isinstance(d, dict) else None
    return v if isinstance(v, dict) else None


def _has_vb(c: Ctx) -> bool:
    """선택 문서에 virtual_beads 가 있나(해시 보기 조건)."""
    sel = ((getattr(c, "D", None) or {}).get("selection") or {}).get("input") or {}
    return isinstance(sel, dict) and bool(sel.get("virtual_beads"))


def _pos_u(c: Ctx) -> dict | None:
    """스냅샷 doe.pos_u 블록(없음·꺼짐 = None — 옛 스터디 U 행 없음, U_OFF)."""
    d = getattr(c, "D", None)
    v = d.get("pos_u") if isinstance(d, dict) else None
    return v if isinstance(v, dict) and v.get("enabled", True) is not False else None


def _bgr():
    from esl.doe import bead_graph as bgr
    return bgr


def _sel_warn_text(w: dict) -> str:
    """경고 dict → 'CODE: k=v …' 한 줄(result.json warnings·보고서)."""
    return f"{w['code']}: " + " ".join(f"{k}={v}" for k, v in w.items() if k != "code")


def _sel_msg(code: str | None) -> str | None:
    if not code:
        return None
    from esl.doe import message
    return message(code)
