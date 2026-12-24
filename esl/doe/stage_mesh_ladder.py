"""강성 스터디 단계 — 형상 1개의 메시 만들기: cad → 느슨한 cad → 잘게 → 형상 단순화 → 재메시 순서(사다리)와 시도 기록·이어하기.
층: 아래(쓰는 것) = stage_common.
위(쓰는 곳) = stage_mesh·step_graph. 실제 메싱은 esl.doe.mesh_gmsh 등.
계약: esl_compare_mesh_options.md §4A·§7, esl_step_compare.md §5.
"""
from __future__ import annotations

import os
import shutil
import time

from esl.doe import mesh_gmsh as mg
from esl.doe.stage_common import Ctx, _bs, _cmp_mesh_dir, _cmp_text, _shape
from esl.errors import EslError
from esl.fsutil import atomic_replace
from esl.library import _util as U
from esl.mesh import route as mroute


# ---------------------------------------------------------------- ④ 형상 직접 비교 (v0.14.0, esl_step_compare.md §5)
# 폴더: input/shapes/<did>.step · prep/{shapes.json, shapes/<did>/mesh/, base.json, base_mesh.npz, loads.npz, compare.json}
# · run/designs/<did>/ · post/ · best/<did>/(형상 메시 ch_r.rad·ch_r.fem) · report.html. paicad 단계 없음(BD_GEOM SKIPPED).
def _cmp_mesh_one(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, *, fail_info: bool = False,
                  timeout_s: float | None = None, large: bool = False, mesh_dir: str | None = None) -> dict:
    """형상 1개 gmsh(spawn 격리, ④ 프로필). 반환 {id, status READY|FAILED_MESH, code, message, n_nodes, n_elems, …}.
    fail_info(v0.16.0 auto 사다리) = 실패 시 mesh_error.json 에 실패 면·넓이(세분화 입력) — 성공 결과는 같음."""
    did = row["id"]
    d = mesh_dir or _cmp_mesh_dir(c, did)                  # v0.18.0 SG-D-5 mesh_dir(③ step = prep/mesh0, ④ = None)
    c.writer.makedirs(d)
    kw = {"large": True} if large else {}                  # v0.17.4 C2-D-33(대형 모델만)
    kw.update(_cmp_beat(c, row, "cad"))
    try:
        if fail_info:
            mesh, meta = mg.run_isolated(c.p(row["rel"]), d, h, ccfg, props, opt_cfg=c.ocfg, fail_info=True,
                                         timeout_s=timeout_s, **kw)
        else:
            mesh, meta = mg.run_isolated(c.p(row["rel"]), d, h, ccfg, props, opt_cfg=c.ocfg, timeout_s=timeout_s, **kw)
    except EslError as exc:
        if exc.code == "GMSH_UNAVAILABLE":
            raise
        return {"id": did, "status": "FAILED_MESH", "code": _cad_code(d), "message": exc.message}
    return _cmp_ready(c, did, mesh, meta)


def _cmp_say(c: Ctx, text: str) -> None:
    """v0.17.4 C2-D-39 단계 로그 진행 줄(_cmp_mesh0 이 echo 를 걸어 둔 때만)."""
    echo = getattr(c, "_cmp_echo", None)
    if echo is not None:
        try:
            echo(text)
        except Exception:                                   # noqa: BLE001
            pass


def _cmp_beat(c: Ctx, row: dict, stage: str) -> dict:
    """run_isolated 진행 줄 인자: 하위 프로세스 대기 중 heartbeat_s 마다 '[d001 이름] cad 진행 중 120 s — 마지막 폴백 줄'."""
    if getattr(c, "_cmp_echo", None) is None:
        return {}

    def beat(sec: float, step: str | None) -> None:
        _cmp_say(c, f"[{row['id']} {row.get('name')}] {stage} 진행 중 {sec:.0f} s" + (f" — {step}" if step else ""))
    return {"beat": beat}


def _cad_code(d: str) -> str:
    mj = os.path.join(d, mg.MESH_JSON)
    errs = U.read_json(mj).get("errors") if os.path.isfile(mj) else []
    return "MESH_TOO_LARGE" if any(e.get("code") == "MESH_TOO_LARGE" for e in errs or []) else "MESH_FAILED"


def _cmp_ready(c: Ctx, did: str, mesh: dict, meta: dict) -> dict:
    """성공 메시 → 형상 행(v0.14.0 형식 그대로 — 정상 STEP 은 키·값 불변)."""
    dfi = meta.get("defeature") or {}
    qy = _cmp_quality(c, mesh)
    out = {"id": did, "status": "READY", "code": None, "message": None, "n_nodes": meta["n_nodes"],
           "n_elems": meta["n_elems"], "quad_ratio": meta["quad_frac"], "seconds": meta.get("wall_seconds"),
           "quality": qy, "defeature": dfi or None,
           "warnings": [w.get("message") for w in meta.get("warnings") or []] + list(dfi.get("warnings") or [])}
    fb = meta.get("mesh_fallback")
    if fb:                                               # v0.14.1 면 폴백(정상 형상은 키 없음 — 결과 바이트 불변)
        ids = [int(f["failed_id"]) for f in fb["faces"]]
        qy.update(fallback_faces=len(ids), fallback_face_ids=ids,
                  fallback_stages=[mg.fallback_label(f) for f in fb["faces"]])   # v0.15.1 면마다 쓰인 단계(편차)
        out["mesh_fallback"] = fb
    rx = meta.get("cad_relaxed")
    if rx:                                               # v0.17.4 C2-D-32(정상 형상은 키 없음 — 결과 바이트 불변)
        out["cad_relaxed"] = {k: rx.get(k) for k in ("overrides", "face", "first_error", "fidelity", "seconds",
                                                     "cad_seconds") if rx.get(k) is not None}
        out["mesh_path"] = "cad_relaxed"
    return out


def _cmp_quality(c: Ctx, mesh: dict) -> dict:
    """이슈 #53 criteria 품질 요약(bead_doe.compare.quality) — 차단 안 함."""
    from esl.doe import mesh_quality as mq
    return mq.summarize(mesh, c.cfg["compare"]["quality"])


# ---------------------------------------------------------------- v0.16.0 메시 방식(esl_compare_mesh_options.md §4A·§7)
TRY_PREFIX = "try_"


def _remesh_ready(c: Ctx) -> bool:
    """재메시 가능 = compare.remesh.enabled ∧ gmsh importStl(C2-D-16). 경고는 백엔드가 이미 냄(다시 내지 않음)."""
    from esl.doe import mesh_remesh
    if not ((c.cfg.get("compare") or {}).get("remesh") or {}).get("enabled", True):
        return False
    return bool(mesh_remesh.available()[0])


def _clear_tries(c: Ctx, d: str) -> None:
    if not os.path.isdir(d):
        return
    for x in sorted(os.listdir(d)):
        p = os.path.join(d, x)
        if x.startswith(TRY_PREFIX) and os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(c.writer.guard(p))


def _keep_tries(ccfg: dict) -> bool:
    """compare.mesh.keep_tries(기본 false): true 면 모든 시도 폴더 try_<n>/ 를 남김, false 면 실패 시 마지막 시도만 남김."""
    from esl.doe import DEFAULTS
    v = (ccfg.get("mesh") or {}).get("keep_tries")
    return bool(DEFAULTS["compare"]["mesh"]["keep_tries"] if v is None else v)


def _promote(c: Ctx, td: str, d: str, extra: dict | None = None) -> None:
    """성공한 시도 폴더 → mesh/. extra(mesh_method·cad_error 등)를 시도 폴더 mesh.json 에 먼저 합친 뒤, mesh.json 이 아닌
    파일을 atomic_replace 로 옮기고 이전 실패 기록 mesh_error.json 을 지운 다음 mesh.json 을 맨 마지막에 옮깁니다 — 중간에
    멈추면 mesh/ 에 새 mesh.json 이 없으므로 성공으로 읽히지 않습니다. 빈 시도 폴더는 삭제."""
    if extra:
        _patch_mesh_json(c, td, extra)
    names = sorted(x for x in os.listdir(td) if os.path.isfile(os.path.join(td, x))
                   and not os.path.islink(os.path.join(td, x)))
    for x in [n for n in names if n != mg.MESH_JSON]:
        atomic_replace(c.writer.guard(os.path.join(td, x)), c.writer.guard(os.path.join(d, x)))
    ep = os.path.join(d, mg.MESH_ERROR)
    if os.path.isfile(ep) and mg.MESH_ERROR not in names:
        os.remove(c.writer.guard(ep))
    if mg.MESH_JSON in names:
        atomic_replace(c.writer.guard(os.path.join(td, mg.MESH_JSON)), c.writer.guard(os.path.join(d, mg.MESH_JSON)))
    shutil.rmtree(c.writer.guard(td), ignore_errors=True)


TRY_LOGS = "attempt_logs"                                    # v0.17.4 C2-D-40 지운 시도의 로그·실패 기록 보관(keep_tries 무관)
TRY_LOG_FILES = ("mesh.log", "mesh_error.json")


def _keep_try_logs(c: Ctx, d: str, src_dir: str, label: str) -> None:
    """시도 폴더(또는 cad 의 mesh/)의 mesh.log·mesh_error.json → mesh/attempt_logs/<label>.<파일>(지우기 전에)."""
    if not os.path.isdir(src_dir):
        return
    for x in TRY_LOG_FILES:
        p = os.path.join(src_dir, x)
        if os.path.isfile(p) and not os.path.islink(p):
            dst = os.path.join(d, TRY_LOGS)
            c.writer.makedirs(dst)
            shutil.copyfile(p, c.writer.guard(os.path.join(dst, f"{label}.{x}")))


def _next_try(c: Ctx, d: str, n_try: int, keep: bool) -> str:
    """새 시도 폴더 try_<n>/ (keep_tries false 면 앞 시도 폴더를 먼저 지움 — 마지막 시도 기록만 남음).
    v0.17.4: 지우기 전에 앞 시도의 로그·실패 기록을 attempt_logs/ 에 남김(실패 원인 추적)."""
    if not keep:
        for x in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if x.startswith(TRY_PREFIX) and os.path.isdir(os.path.join(d, x)):
                _keep_try_logs(c, d, os.path.join(d, x), x)
        _clear_tries(c, d)
    td = os.path.join(d, f"{TRY_PREFIX}{n_try}")
    c.writer.fresh_dir(td, c.out)
    return td


LADDER_STAGE_LABEL = {"refine_local": "세분화", "refine_global": "세분화", "defeature": "형상 단순화", "remesh": "재메시",
                      "freeform": "freeform 재메시", "tria": "삼각형 폴백"}   # v0.16.3 += freeform·tria


def _ladder_fail_text(r: dict) -> str:
    """auto 사다리가 모두 실패한 형상의 사용자 문구(Verifier Med 2): CAD 첫 오류 → 시도한 단계의 마지막 오류.
    cad_error 가 없으면 원 message 그대로."""
    ce = r.get("cad_error")
    if not ce:
        return str(r.get("message") or r.get("code") or "")
    cad = ce.get("message") or ce.get("code") or "?"
    tried: list[str] = []
    for a in r.get("attempts") or []:
        lb = LADDER_STAGE_LABEL.get(a.get("stage"))
        if lb and not a.get("skipped") and lb not in tried:
            tried.append(lb)
    if not tried:
        why = sorted({str(a.get("reason")) for a in r.get("attempts") or [] if a.get("skipped") and a.get("reason")})
        return _cmp_text("MESH_LADDER_SKIPPED", cad=cad, reasons=", ".join(why) or "-").split(": ", 1)[1]
    last = r.get("message") or r.get("code") or "?"
    out = _cmp_text("MESH_LADDER_FAILED", cad=cad, stages="·".join(tried), last=last).split(": ", 1)[1]
    if r.get("stage_times"):                                # v0.16.3 C2-D-30 단계 → 결과 → 초(작업 실패 문구 500자 상한 → 앞에)
        from esl.doe import mesh_refine as mr
        out = "[단계별: " + mr.stage_times_text(r["stage_times"]) + "] " + out
    return out


def _bbox_str(k) -> str:
    return ",".join(f"{float(v):g}" for v in (k or []))


def _md(mesh_dir: str | None) -> dict:
    """v0.18.0 SG-D-5: mesh_dir 는 ③ step 일 때만 넘김 — ④ 호출 인자 그대로(대역 함수 시험 포함)."""
    return {"mesh_dir": mesh_dir} if mesh_dir else {}


DIRECT_SKIP_STAGES = ("refine_local", "refine_global")      # v0.21.0 SH-20: 직행 실패 뒤 사다리에서 건너뜀(실패 면 기록 없음)


def _route_of(c: Ctx, row: dict, ccfg: dict, mode: str) -> dict | None:
    """v0.21.0 SH-19: 계획 열 bs_route ∈ {base, shapes} ∧ 메시 모드 auto·cad ∧ STEP 행 → ``route.choose`` 결과(경로 cad|cad_relaxed,
    근거). 그 밖(옛 스냅샷·mesh 형상·freeform·remesh) = None — 지금 경로 그대로. STEP 면 수는 gmsh 없이 본문 세기."""
    if _bs(c, "bs_route") == "none" or row.get("source") == "mesh" or mode not in ("auto", "cad"):
        return None
    src = c.p(row["rel"])
    try:
        n_faces = mg.step_scan(src, ())["n_faces"]
        step_mb = os.path.getsize(src) / 1048576.0
    except OSError:
        return None
    rx = (ccfg.get("mesh") or {}).get("cad_relaxed") or {}
    rule = _shape(c)["mesh_route"]["relaxed_direct"]
    return mroute.choose(n_faces, step_mb, rule, relaxed_enabled=bool(rx.get("enabled")))


def _route_row(rt: dict) -> dict:
    """형상 행·③ 메시 기록 route{path, reason, n_faces, min_faces}(§7)."""
    return {k: rt.get(k) for k in ("path", "reason", "n_faces", "min_faces")}


def _cmp_mesh_shape(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, mode: str, lad: list[str],
                    remesh_ok: bool, avail: int | None, mesh_dir: str | None = None) -> dict:
    """BD_MESH0 ④ 형상 1개 분기(§7): mesh → 메시 입력(in-process), cad → 기존 그대로, remesh → 재메시, auto → cad 를 기존
    경로로 먼저(성공이면 v0.15.x 와 바이트 동일) 실패하면 사다리(C2-D-18) — 시도 폴더 mesh/try_<n>/, 성공본을 mesh/ 로.
    v0.21.0 SH-19~21: 새 스냅샷 ∧ 계획 열 bs_route 가 있으면 STEP 크기로 cad_relaxed 직행 여부를 먼저 정함(행 += route)."""
    rt = _route_of(c, row, ccfg, mode)
    r = _cmp_mesh_shape_run(c, row, h, ccfg, props, mode, lad, remesh_ok, avail, mesh_dir, rt)
    if rt is not None:
        r["route"] = _route_row(rt)
    return r


def _cmp_mesh_shape_run(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, mode: str, lad: list[str],
                        remesh_ok: bool, avail: int | None, mesh_dir: str | None, rt: dict | None) -> dict:
    if row.get("source") == "mesh":
        return _cmp_mesh_input_one(c, row, ccfg, props)
    d = mesh_dir or _cmp_mesh_dir(c, row["id"])           # v0.18.0 SG-D-5(③ step = prep/mesh0)
    _clear_tries(c, d)
    if os.path.isdir(os.path.join(d, TRY_LOGS)):          # v0.17.4 이전 실행의 시도 로그
        shutil.rmtree(c.writer.guard(os.path.join(d, TRY_LOGS)))
    if mode == "remesh":
        c.writer.makedirs(d)
        r = _cmp_remesh_one(c, row, h, ccfg, props, d)
        r["mesh_method"] = "remesh"
        return r
    if mode == "freeform":                              # v0.16.3 C2-D-26: cad 없이 freeform → tria
        c.writer.makedirs(d)
        return _cmp_ladder(c, row, h, ccfg, props, lad, None, 0.0, remesh_ok, avail, **_md(mesh_dir))
    t0 = time.monotonic()
    auto = mode == "auto" and len(lad) > 1
    lg = mg.large_model(c.p(row["rel"]), ccfg["mesh"])   # v0.17.4 C2-D-33 대형 모델(STEP 본문 세기 — 결과와 무관)
    if rt is not None and rt.get("path") == "cad_relaxed":     # v0.21.0 SH-20: cad 세션을 띄우지 않고 완화 메싱 직행
        out = _cmp_relaxed_direct(c, row, h, ccfg, props, mode, lad, remesh_ok, avail, mesh_dir, lg)
        if out is not None:
            return out
    to = None
    if auto:                                            # 사다리 시간 예산(refine.total_timeout_s)은 cad 시도부터 셈
        from esl.doe import mesh_refine as mr           # v0.16.3 C2-D-29: cad 도 자기 몫까지만(뒤 단계 몫 예약)
        to = mr.attempt_timeout(min(float(ccfg["mesh"]["timeout_s"]), mr.stage_cap("cad", lad[1:], ccfg, 0.0)), ccfg, 0.0)
        if lg["large"]:                                 # 대형 모델: cad 몫 = large.cad_share × 예산(뒤 단계로 시간 넘김)
            sh = (ccfg["mesh"].get("large") or {}).get("cad_share")
            if sh is not None:
                to = min(to, float(sh) * float(mr._rcfg(ccfg)["total_timeout_s"]))
    r = _cmp_mesh_one(c, row, h, _relaxed_defer_cfg(ccfg), props,
                      fail_info=auto and bool({"refine_local", "defeature"} & set(lad)),
                      timeout_s=to, **({"large": True} if lg["large"] else {}), **_md(mesh_dir))
    r["mesh_method"] = "cad"
    if r.get("cad_relaxed"):                            # v0.17.4 C2-D-32 cad 자식 안 ③ 옵션 재시도 성공
        _cmp_relaxed_row(r, time.monotonic() - t0, lg)
    if r["status"] == "READY" or r["code"] == "MESH_TOO_LARGE":     # cad 의 사용자 상한 초과는 폴백 없음
        return r
    if not auto:                                        # v0.18.2 C2-D-45 mode cad: 부모 cad_relaxed(자기 세션·예산)만
        return _cmp_relaxed_only(c, row, h, ccfg, props, r, time.monotonic() - t0, lg, mesh_dir)
    out = _cmp_ladder(c, row, h, ccfg, props, lad, r, time.monotonic() - t0, remesh_ok, avail, lg=lg, **_md(mesh_dir))
    if lg["large"]:                                     # v0.17.4 C2-D-33 대형 판정(사다리 행에만 — 정상 형상 키 없음)
        out["large"] = {k: lg.get(k) for k in ("reason", "n_faces", "periodic")}
    return out


def _relaxed_defer_cfg(ccfg: dict) -> dict:
    """v0.18.2 C2-D-45 cad 첫 시도 설정: cad_relaxed.enabled ∧ isolate 면 사본의 cad_relaxed.defer = true(자식은 cad_relaxed 를 돌리지
    않고 첫 실패 면만 기록 → 부모가 자기 세션·cad_relaxed.timeout_s 로). 아니면 그대로(v0.18.1)."""
    rx = (ccfg.get("mesh") or {}).get("cad_relaxed")
    if not isinstance(rx, dict) or not rx.get("enabled") or not rx.get("isolate"):
        return ccfg
    out = dict(ccfg)
    out["mesh"] = dict(ccfg["mesh"], cad_relaxed=dict(rx, defer=True))
    return out


def _relaxed_state(pm: dict) -> str | None:
    """cad 자식의 cad_relaxed 기록 → deferred(부모 몫) | interrupted(자식 안에서 끝나기 전에 끊김) | done(자식이 끝까지) | None."""
    rx = pm.get("cad_relaxed") or {}
    if rx.get("deferred"):
        return "deferred"
    if not rx.get("tried"):
        return None
    if rx.get("interrupted") or (rx.get("seconds") is None and rx.get("error") is None):
        return "interrupted"
    return "done"


def _cmp_relaxed_only(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, r0: dict, t_cad: float, lg: dict,
                      mesh_dir: str | None) -> dict:
    """v0.18.2 C2-D-45 mode cad(사다리 없음): cad 자식이 cad_relaxed 를 부모 몫으로 남겼거나(deferred) 끝내지 못했으면(interrupted)
    부모가 1회. 성공 → READY 행(mesh_method cad), 실패 → cad 실패 행(attempts·stage_times 기록)."""
    from esl.doe import mesh_refine as mr
    d = mesh_dir or _cmp_mesh_dir(c, row["id"])
    pm = mr.read_attempt(d)
    st = _relaxed_state(pm)
    if st not in ("deferred", "interrupted") or not ((ccfg.get("mesh") or {}).get("cad_relaxed") or {}).get("enabled"):
        return r0
    _keep_try_logs(c, d, d, "cad")
    attempts = _relaxed_cad_attempts(pm, r0, h, t_cad)
    infos: list[str] = []
    cad_err = {"code": r0["code"], "message": r0["message"]}
    rr = _cmp_relaxed_parent(c, row, h, ccfg, props, ["cad"], (), t_cad, attempts, infos, _keep_tries(ccfg), 0, cad_err,
                             lg or {}, **_md(mesh_dir), first=pm.get("cad_relaxed") or {})
    rr.pop("_n_try", None)
    el = rr.pop("_elapsed", t_cad)
    if rr.get("status") == "READY":
        return rr
    out = dict(r0, attempts=attempts, stage_times=mr.stage_times(attempts), info=infos, seconds=round(el, 3))
    if lg.get("large"):
        out["large"] = {k: lg.get(k) for k in ("reason", "n_faces", "periodic")}
    return out


def _cmp_relaxed_direct(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, mode: str, lad: list[str], remesh_ok: bool,
                        avail: int | None, mesh_dir: str | None, lg: dict) -> dict | None:
    """v0.21.0 SH-20 큰 모델 직행: cad 세션 없이 ``_cmp_relaxed_parent`` 와 같은 하위 프로세스 1회(isolate — 같은 cad_relaxed 설정,
    direct) — 제한 = min(cad_relaxed.timeout_s(null = mesh.timeout_s), stage_cap(누적 0)). 성공 → READY 행(mesh_method cad, mesh_path
    cad_relaxed, cad_relaxed.direct, attempts [cad SKIPPED relaxed_direct, cad_relaxed READY]). 실패: auto → 사다리를 cad·refine_local·
    refine_global 을 뺀 나머지로 계속(시간 예산은 직행 시도부터 누적), mode cad → 실패 행(``_cmp_relaxed_only`` 실패와 같은 꼴).
    제한 시간이 최소 시도 시간보다 짧으면 None(지금 경로로)."""
    from esl.doe import mesh_refine as mr
    did = row["id"]
    d = mesh_dir or _cmp_mesh_dir(c, did)
    auto = mode == "auto" and len(lad) > 1
    lad2 = [x for x in lad if x not in DIRECT_SKIP_STAGES]
    cap = mr.stage_cap("cad_relaxed", lad2[1:] if auto else [], ccfg, 0.0)
    rxt = ccfg["mesh"]["cad_relaxed"].get("timeout_s")
    tmo = min(mr.attempt_timeout(float(rxt if rxt is not None else ccfg["mesh"]["timeout_s"]), ccfg, 0.0), cap)
    if tmo < mr.min_attempt_s(ccfg):
        return None
    keep = _keep_tries(ccfg)
    rx = dict(ccfg["mesh"]["cad_relaxed"], direct=True)
    rx.pop("defer", None)
    cfg_r = dict(ccfg)
    cfg_r["mesh"] = dict(ccfg["mesh"], cad_relaxed=rx)
    attempts = [{"stage": "cad", "factor": None, "h_mm": h, "status": "SKIPPED", "code": None, "seconds": None,
                 "skipped": True, "reason": "relaxed_direct"}]
    infos: list[str] = []
    _cmp_say(c, f"[{did} {row['name']}] 큰 모델 — cad 없이 cad_relaxed 직행(제한 {tmo:.0f} s)")
    c.writer.makedirs(d)
    td = _next_try(c, d, 1, keep)
    t1 = time.monotonic()
    kw = {"large": True} if lg.get("large") else {}
    try:
        mesh, meta = mg.run_isolated(c.p(row["rel"]), td, h, cfg_r, props, opt_cfg=c.ocfg, timeout_s=tmo, **kw,
                                     **_cmp_beat(c, row, "cad_relaxed"))
    except EslError as exc:
        if exc.code == "GMSH_UNAVAILABLE":
            raise
        dt = time.monotonic() - t1
        code = _cad_code(td)
        attempts.append({"stage": "cad_relaxed", "factor": None, "h_mm": h, "status": "FAILED_MESH", "code": code,
                         "seconds": round(dt, 3), **({"timed_out": True} if mr.timed_out(exc.message) else {})})
        infos.append(f"MESH_CAD_RELAXED_FAILED: {did} {row['name']} — {exc.message[:300]}")
        err = {"code": code, "message": exc.message}
        lgr = {"large": {k: lg.get(k) for k in ("reason", "n_faces", "periodic")}} if lg.get("large") else {}
        if not auto or len(lad2) <= 1:                  # mode cad(또는 뒤 단계 없음): 직행 실패 = 형상 실패 행
            return {"id": did, "status": "FAILED_MESH", "code": code, "message": exc.message, "attempts": attempts,
                    "stage_times": mr.stage_times(attempts), "info": infos, "seconds": round(dt, 3), **lgr}
        attempts += [{"stage": x, "factor": None, "h_mm": h, "status": "SKIPPED", "code": None, "seconds": None,
                      "skipped": True, "reason": "relaxed_direct"} for x in lad if x in DIRECT_SKIP_STAGES]
        out = _cmp_ladder(c, row, h, ccfg, props, lad2, None, dt, remesh_ok, avail, lg=lg, **_md(mesh_dir),
                          direct={"err": err, "attempts": attempts, "infos": infos})
        if lg.get("large"):
            out["large"] = lgr["large"]
        return out
    dt = time.monotonic() - t1
    attempts.append({"stage": "cad_relaxed", "factor": None, "h_mm": h, "status": "READY", "code": None,
                     "seconds": round(dt, 3), "n_elems": int(meta["n_elems"])})
    out = _cmp_ready(c, did, mesh, meta)
    out.update(mesh_method="cad", info=infos,
               cad_relaxed=dict(out.get("cad_relaxed") or {}, direct=True, isolated=True))
    _cmp_relaxed_row(out, dt, lg, attempts=attempts)
    out["seconds"] = round(dt, 3)
    _promote(c, td, d, {"cad_relaxed": dict(meta.get("cad_relaxed") or {}, **out["cad_relaxed"]),
                        "stage_times": out["stage_times"]})
    if not keep:
        _clear_tries(c, d)
    return out


def _relaxed_cad_attempts(pm: dict, r0: dict, h: float, t_cad: float) -> list[dict]:
    """cad 시도 행(+ 자식 안 cad_relaxed 행). interrupted = 자식 감시 타이머가 cad_relaxed 후처리 중 끊음 → 시간 초과 실패(초 =
    자식 기록, 없으면 cad 초 − 첫 세션 초) — v0.18.1 의 '0.0 s 실패' 오기록 대신(C2-D-45)."""
    from esl.doe import mesh_refine as mr
    rx0 = pm.get("cad_relaxed") or {}
    st = _relaxed_state(pm)
    t_rx0 = 0.0
    if st == "done":
        t_rx0 = float(rx0.get("seconds") or 0.0)
    elif st == "interrupted":
        if rx0.get("seconds") is not None:
            t_rx0 = float(rx0["seconds"])
        elif rx0.get("cad_seconds") is not None:
            t_rx0 = max(0.0, float(t_cad) - float(rx0["cad_seconds"]))
    out = [{"stage": "cad", "factor": None, "h_mm": h, "status": "FAILED_MESH", "code": r0["code"],
            "seconds": round(max(0.0, t_cad - t_rx0), 3),
            **({"timed_out": True} if mr.timed_out(str(r0.get("message"))) and st != "interrupted" else {})}]
    if st == "done":
        out.append({"stage": "cad_relaxed", "factor": None, "h_mm": h, "status": "FAILED_MESH", "code": "MESH_FAILED",
                    "seconds": round(t_rx0, 3)})
    elif st == "interrupted":
        out.append({"stage": "cad_relaxed", "factor": None, "h_mm": h, "status": "FAILED_MESH", "code": "MESH_FAILED",
                    "seconds": round(t_rx0, 3), "timed_out": True, "interrupted": True})
    return out


def _cmp_relaxed_row(r: dict, total_s: float, lg: dict, attempts: list | None = None) -> None:
    """v0.17.4 cad_relaxed 성공 행: stage_times(cad 실패 → cad_relaxed 성공 초)·attempts·large(대형 판정) 기록."""
    from esl.doe import mesh_refine as mr
    rx = r["cad_relaxed"]
    if attempts is None:
        t_rx = float(rx.get("seconds") or 0.0)
        t_cad = float(rx.get("cad_seconds") if rx.get("cad_seconds") is not None else max(0.0, total_s - t_rx))
        attempts = [{"stage": "cad", "factor": None, "h_mm": None, "status": "FAILED_MESH", "code": "MESH_FAILED",
                     "seconds": round(t_cad, 3)},
                    {"stage": "cad_relaxed", "factor": None, "h_mm": None, "status": "READY", "code": None,
                     "seconds": round(t_rx, 3)}]
    r["attempts"] = attempts
    r["stage_times"] = mr.stage_times(attempts)
    if lg.get("large"):
        r["large"] = {k: lg.get(k) for k in ("reason", "n_faces", "periodic")}


def _cmp_ladder(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, lad: list[str], r0: dict, t_cad: float,
                remesh_ok: bool, avail: int | None, lg: dict | None = None, mesh_dir: str | None = None,
                direct: dict | None = None) -> dict:
    """C2-D-18~22 사다리 실행기(cad 실패 뒤). 단계마다 ``mesh_refine.plan`` → 시도 직전 ``check_limits`` 재판정 →
    ``run_isolated(kind cad, size_fields·max_elems)`` 또는 재메시. 첫 성공에서 멈춤."""
    from esl.doe import mesh_refine as mr
    did = row["id"]
    d = mesh_dir or _cmp_mesh_dir(c, did)
    src = c.p(row["rel"])
    rc = mr._rcfg(ccfg)
    infos: list[str] = []
    if r0 is None:                                      # v0.16.3 mode freeform: cad 시도 없음
        cad_err = None
        attempts: list[dict] = []
        pm: dict = {}
        if direct is not None:                          # v0.21.0 SH-20: cad_relaxed 직행 실패 뒤 — 직행 시도·오류를 이어받음
            cad_err = direct["err"]
            attempts = list(direct["attempts"])
            infos = list(direct["infos"])
    else:
        cad_err = {"code": r0["code"], "message": r0["message"]}
        _keep_try_logs(c, d, d, "cad")                    # v0.17.4 C2-D-40 cad 로그(성공 시도가 mesh/ 로 덮기 전)
        pm = mr.read_attempt(d)
        attempts = _relaxed_cad_attempts(pm, r0, h, t_cad)  # v0.17.4 cad 자식 안 cad_relaxed — 초를 따로(v0.18.2 끊김 기록)
    pm["wall_seconds"] = round(t_cad, 3)
    ff = mr.face_failure(dict(pm, message=pm.get("message") or (r0 or {}).get("message")), ccfg) if r0 else None
    if ff is None and r0 is not None and mr.timed_out(str(r0.get("message"))):
        ff = _cmp_timeout_face(d, pm, ccfg)            # v0.17.4 C2-D-35 시간 초과 + 로그·부분 기록이 periodic 면
    ff_skip = mr.face_fail_skips(ccfg) if ff else ()
    if ff:                                              # v0.16.3 C2-D-27 결정 기록
        pm["face_fail"] = True
        f0 = ff["face"]
        infos.append(_cmp_text("MESH_FACE_FAIL", face=f0.get("id"), type=f0.get("type"), why=ff["match"],
                               skip="·".join(ff_skip) or "-") + f" — {did} {row['name']}")
    geom0 = pm.get("geom") or {}
    area = geom0.get("area_mm2")
    e_h2 = float(rc["elem_per_h2"])
    pm["n_est"] = mr.estimate_elems(area, h, elem_per_h2=e_h2) if area else None
    faces: list[dict] = []

    def acc(meta: dict) -> bool:
        """새 실패 면 누적(≤ local.max_faces, 각 면 local_area_mm2 = 그 시도 geom.local_area_mm2)."""
        f = meta.get("face")
        if not f or f.get("key") is None:
            return False
        k = tuple(round(float(v), 6) for v in f["key"])
        if any(tuple(round(float(v), 6) for v in x["key"]) == k for x in faces):
            return False
        if len(faces) >= int(rc["local"]["max_faces"]):
            return False
        faces.append({**f, "local_area_mm2": (meta.get("geom") or {}).get("local_area_mm2")})
        return True
    acc(pm)
    pm["faces"] = list(faces)
    elapsed = float(t_cad)
    last = dict(r0 or {"id": did, "status": "FAILED_MESH", "code": None, "message": None})
    n_try = 0
    keep = _keep_tries(ccfg)
    to_cad = float(ccfg["mesh"]["timeout_s"])
    rt = ((ccfg.get("compare") or {}).get("remesh") or {}).get("timeout_s")
    to_remesh = float(rt) if rt is not None else to_cad
    cmp_ = ccfg.get("compare") or {}
    ft = (cmp_.get("freeform") or {}).get("timeout_s")
    tt = mr._tcfg_timeout(ccfg)
    lgt = ((ccfg["mesh"].get("large") or {}).get("tria_timeout_s")) if (lg or {}).get("large") else None
    if lgt is not None:                                 # v0.18.2 C2-D-46 대형 모델 tria(남은 예산 안 — attempt_timeout)
        tt = max(float(tt), float(lgt))
    to_disc = {"remesh": to_remesh, "freeform": float(ft) if ft is not None else to_remesh, "tria": tt}
    last_disc: dict = {}

    def info_skip(a: dict) -> None:
        if a.get("reason") == "no_face":
            infos.append(f"{mr.NO_FACE_INFO}: {did} {row['name']} — "
                         + _cmp_text(mr.NO_FACE_INFO).split(": ", 1)[1])
            return
        infos.append(_cmp_text(mr.SKIP_INFO, stage=a["stage"],
                               factor="—" if a.get("factor") is None else f"{float(a['factor']):g}",
                               n_est="—" if a.get("n_est") is None else a.get("n_est"), bytes_est=_gb(a.get("bytes_est")),
                               reason=a.get("reason")) + f" — {did} {row['name']}")

    def skip(stage: str, reason: str, code=None) -> None:
        attempts.append({"stage": stage, "factor": None, "h_mm": h, "status": "SKIPPED", "code": code, "seconds": None,
                         "skipped": True, "reason": reason})

    rxc = (ccfg.get("mesh") or {}).get("cad_relaxed") or {}
    rst = _relaxed_state(pm) if r0 is not None else None
    # v0.17.4 cad 시간 초과 ∧ 면 실패 → 부모 1회 / v0.18.2 C2-D-45 deferred(isolate)·interrupted(자식이 후처리 중 끊김) → 부모 1회
    if r0 is not None and rxc.get("enabled") and (rst in ("deferred", "interrupted") or (ff and rst is None)):
        rr = _cmp_relaxed_parent(c, row, h, ccfg, props, lad, ff_skip, elapsed, attempts, infos, keep, n_try, cad_err,
                                 lg or {}, **_md(mesh_dir), first=pm.get("cad_relaxed") or {})
        n_try, elapsed = rr.pop("_n_try"), rr.pop("_elapsed")
        if rr.get("status") == "READY":
            return rr
    for si, stage in enumerate(lad):
        if stage == "cad":
            continue
        _cmp_say(c, f"[{did} {row['name']}] 사다리 {stage}" + (" 건너뜀(면 실패)" if stage in ff_skip else " 시작")
                 + f" · 누적 {elapsed:.0f} s")
        if stage in ff_skip:                            # v0.16.3 C2-D-27 면 실패 → 세분화로 안 풀림
            skip(stage, "face_fail")
            continue
        later = [x for x in lad[si + 1:] if x not in ff_skip]
        cap = mr.stage_cap(stage, later, ccfg, elapsed)  # v0.16.3 C2-D-29 단계 몫
        e_start = elapsed
        if stage == "defeature" and "freeform" in lad[:si] and last_disc.get("freeform") != "REMESH_FIDELITY":
            skip(stage, "not_fidelity")                 # v0.16.3 C2-D-26: freeform 이 충실도로 실패했을 때만
            continue
        if stage != "tria" and cap < mr.min_attempt_s(ccfg) and mr.remaining_s(ccfg, elapsed) > 0:
            info_skip({"stage": stage, "factor": None, "n_est": None, "bytes_est": None, "reason": "stage_time"})
            skip(stage, "stage_time", mr.SKIP_INFO)
            continue
        if stage in ("remesh", "freeform", "tria"):     # 이산 단계(gmsh OCC 면 메싱 안 씀)
            if stage == "tria" and not mr._tcfg_enabled(ccfg):
                skip(stage, "disabled")
                continue
            if stage == "freeform" and not ((ccfg.get("compare") or {}).get("freeform") or {}).get("enabled", True):
                skip(stage, "disabled")
                continue
            if stage != "tria" and not remesh_ok:
                skip(stage, "unavailable")
                continue
            if mr.remaining_s(ccfg, elapsed) <= 0:          # 같은 형상 누적 예산(refine.total_timeout_s) 소진
                info_skip({"stage": stage, "factor": None, "n_est": None, "bytes_est": None, "reason": "time"})
                skip(stage, "time", mr.SKIP_INFO)
                continue
            n_try += 1
            td = _next_try(c, d, n_try, keep)
            t1 = time.monotonic()
            tmo = min(mr.attempt_timeout(to_disc[stage], ccfg, elapsed), cap) if stage != "tria" else \
                mr.attempt_timeout(to_disc[stage], ccfg, elapsed)
            rr = _cmp_remesh_one(c, row, h, ccfg, props, td, timeout_s=tmo, kind=stage)
            dt = time.monotonic() - t1
            elapsed += dt
            last_disc[stage] = rr.get("code")
            attempts.append({"stage": stage, "factor": None, "h_mm": h, "status": rr["status"], "code": rr["code"],
                             "seconds": round(dt, 3), **({"n_elems": rr["n_elems"]} if rr.get("n_elems") else {}),
                             **({"timed_out": True} if mr.timed_out(str(rr.get("message"))) else {})})
            if rr["status"] == "READY":
                meth = "fallback" if cad_err else "remesh"
                lw = _ladder_warns(td)
                extra = {"mesh_method": meth, "cad_error": cad_err, "attempts": attempts,
                         "stage_times": mr.stage_times(attempts)}
                _promote(c, td, d, extra)
                if not keep:
                    _clear_tries(c, d)
                rr.update(mesh_method=meth, cad_error=cad_err, attempts=attempts, info=infos, fallback_stage=stage,
                          stage_times=mr.stage_times(attempts), warn_codes=lw)
                rr["seconds"] = round(elapsed, 3)
                return rr
            last = rr
            continue
        if stage == "defeature":                        # v0.16.1 §5A.1 형상 단순화(작은 형상 억제) 단계
            rr = _cmp_defeature_stage(c, row, h, ccfg, props, pm, avail, elapsed, attempts, infos, keep, n_try, cad_err,
                                      cap=cap, **_md(mesh_dir))
            n_try, elapsed = rr.pop("_n_try"), rr.pop("_elapsed")
            if rr.get("status") == "READY":
                return rr
            if rr.get("status") == "FAILED_MESH":
                last = rr
            continue
        queue = mr.plan(stage, pm, h, ccfg, avail, elapsed_s=elapsed)
        while queue:
            a = queue.pop(0)
            if a.get("skipped"):
                info_skip(a)
                attempts.append({"stage": stage, "factor": a.get("factor"), "h_mm": a.get("h_mm"), "status": "SKIPPED",
                                 "code": a.get("info"), "seconds": None, "skipped": True, "reason": a.get("reason")})
                continue
            why = mr.check_limits(a, ccfg, avail, elapsed, pm.get("wall_seconds"), pm.get("n_est"))
            if why:
                a.update(skipped=True, reason=why, info=mr.SKIP_INFO)
                info_skip(a)
                attempts.append({"stage": stage, "factor": a.get("factor"), "h_mm": a.get("h_mm"), "status": "SKIPPED",
                                 "code": mr.SKIP_INFO, "seconds": None, "skipped": True, "reason": why})
                continue
            left = cap - (elapsed - e_start)            # v0.16.3 C2-D-29 단계 몫 안에서만
            if left < mr.min_attempt_s(ccfg):
                attempts.append({"stage": stage, "factor": a.get("factor"), "h_mm": a.get("h_mm"), "status": "SKIPPED",
                                 "code": mr.SKIP_INFO, "seconds": None, "skipped": True, "reason": "stage_time"})
                continue
            n_try += 1
            td = _next_try(c, d, n_try, keep)
            t1 = time.monotonic()
            try:
                mesh, meta = mg.run_isolated(src, td, float(a["mesh_h"]), mr.attempt_cfg(ccfg, a), props, opt_cfg=c.ocfg,
                                             max_elems=a.get("max_elems"), fail_info=True,
                                             timeout_s=min(mr.attempt_timeout(to_cad, ccfg, elapsed), left),
                                             **_cmp_beat(c, row, stage))
            except EslError as exc:
                if exc.code == "GMSH_UNAVAILABLE":
                    raise
                dt = time.monotonic() - t1
                elapsed += dt
                code = _cad_code(td)
                attempts.append({"stage": stage, "factor": a.get("factor"), "h_mm": a.get("h_mm"), "status": "FAILED_MESH",
                                 "code": code, "seconds": round(dt, 3),
                                 **({"timed_out": True} if mr.timed_out(exc.message) else {})})
                last = {"id": did, "status": "FAILED_MESH", "code": code, "message": exc.message}
                nm = mr.read_attempt(td)
                nm["wall_seconds"] = round(dt, 3)
                nm.setdefault("geom", geom0)
                nm["n_est"] = a.get("n_est")
                grew = acc(nm)
                nm["faces"] = list(faces)
                pm = nm
                if stage == "refine_local" and grew:            # 새로 실패한 면 누적 → 남은(더 작은) 배율로 다시 계획
                    f0 = float(a.get("factor") or 1.0)
                    queue = [x for x in mr.plan(stage, pm, h, ccfg, avail, elapsed_s=elapsed)
                             if x.get("factor") is not None and float(x["factor"]) < f0]
                continue
            dt = time.monotonic() - t1
            attempts.append({"stage": stage, "factor": a.get("factor"), "h_mm": a.get("h_mm"), "status": "READY",
                             "code": None, "seconds": round(dt, 3), "n_elems": int(meta["n_elems"])})
            out = _cmp_ready(c, did, mesh, meta)
            sf = meta.get("size_fields") or {}
            fr = [{"bbox_key": _bbox_str(f.get("key")), "type": f.get("type"), "center": f.get("center"),
                   "ring": f.get("ring")} for e in sf.get("entries") or [] for f in e.get("faces") or []]
            n_h = mr.estimate_elems(area, h, elem_per_h2=e_h2) if area else None
            ref = {"kind": a.get("kind"), "stage_index": si, "h_mm": float(a["h_mm"]), "factor": a.get("factor"),
                   "base_h_mm": h, "faces": fr, "n_elems": int(meta["n_elems"]), "n_est": a.get("n_est"),
                   "elem_ratio_h": round(int(meta["n_elems"]) / n_h, 4) if n_h else None, "elem_ratio_ref": None,
                   "attempts": attempts}
            out.update(mesh_method="refine", cad_error=cad_err, refine=ref, attempts=attempts, info=infos,
                       stage_times=mr.stage_times(attempts))
            out["seconds"] = round(elapsed + dt, 3)
            _promote(c, td, d, {"mesh_method": "refine", "cad_error": cad_err, "refine": ref})
            if not keep:
                _clear_tries(c, d)
            return out
    last = {k: v for k, v in last.items() if k in ("id", "status", "code", "message", "fidelity")}
    last.update(status="FAILED_MESH", mesh_method=None, cad_error=cad_err, attempts=attempts, info=infos,
                stage_times=mr.stage_times(attempts))
    if cad_err is None:                                 # mode freeform 실패: 문구는 마지막 오류 + 단계별
        last["message"] = f"[단계별: {mr.stage_times_text(last['stage_times'])}] {last.get('message')}"
    return last


def _cmp_timeout_face(d: str, pm: dict, ccfg: dict) -> dict | None:
    """v0.17.4 C2-D-35 cad 시간 초과를 면 실패로 셈: 부분 기록(mesh_error.json face·log_face) 또는 mesh.log 마지막 면의 종류가
    face_fail.types ∪ fallback.periodic_types 이거나 로그에 face_fail.patterns 문구('periodic surface' 등) → {face, reason
    timeout, match}. face_fail 이 꺼져 있거나 근거가 없으면 None(예전처럼 세분화)."""
    m = ccfg.get("mesh") or {}
    ffc = m.get("face_fail") or {}
    if not ffc.get("enabled", True):
        return None
    f = pm.get("face") or pm.get("log_face") or mg.log_face(os.path.join(d, mg.MESH_LOG))
    if not f:
        return None
    types = [str(x) for x in (ffc.get("types") or [])] + [str(x) for x in ((m.get("fallback") or {}).get("periodic_types")
                                                                          or [])]
    if f.get("type") and str(f["type"]) in types:
        return {"face": f, "reason": "timeout", "match": str(f["type"])}
    txt = f"{f.get('error') or ''} {pm.get('message') or ''}".lower()
    for p in ffc.get("patterns") or []:
        if str(p).lower() in txt:
            return {"face": f, "reason": "timeout", "match": str(p)}
    return None


def _cmp_relaxed_parent(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, lad: list[str], ff_skip, elapsed: float,
                        attempts: list, infos: list, keep: bool, n_try: int, cad_err: dict, lg: dict,
                        mesh_dir: str | None = None, first: dict | None = None) -> dict:
    """v0.17.4 C2-D-32 cad 가 시간 초과(자식 안 cad_relaxed 못 감) ∧ 면 실패 → 부모가 cad_relaxed 1회(direct — 그 세션만, 면 폴백
    없음). v0.18.2 C2-D-45: isolate(기본)면 cad 자식은 cad_relaxed 를 돌리지 않고(deferred) 늘 이 경로 — 자기 하위 프로세스·자기 제한
    = min(cad_relaxed.timeout_s(null = mesh.timeout_s), 남은 예산, 남은 예산 − 뒤 단계(면 실패로 건너뛸 단계 제외) 몫).
    first = cad 자식의 첫 실패 면 기록(first_error·face — mesh.json cad_relaxed 에 그대로). 성공 → mesh_method cad 행."""
    from esl.doe import mesh_refine as mr
    did = row["id"]
    d = mesh_dir or _cmp_mesh_dir(c, did)
    later = [x for x in lad[1:] if x not in ff_skip]
    cap = mr.stage_cap("cad_relaxed", later, ccfg, elapsed)
    rxt = ccfg["mesh"]["cad_relaxed"].get("timeout_s")
    tmo = min(mr.attempt_timeout(float(rxt if rxt is not None else ccfg["mesh"]["timeout_s"]), ccfg, elapsed), cap)
    if tmo < mr.min_attempt_s(ccfg):
        attempts.append({"stage": "cad_relaxed", "factor": None, "h_mm": h, "status": "SKIPPED", "code": mr.SKIP_INFO,
                         "seconds": None, "skipped": True, "reason": "stage_time"})
        return {"status": "SKIPPED", "_n_try": n_try, "_elapsed": elapsed}
    rx = dict(ccfg["mesh"]["cad_relaxed"], direct=True)
    rx.pop("defer", None)
    fr = {k: (first or {}).get(k) for k in ("first_error", "face") if (first or {}).get(k) is not None}
    if fr:
        rx["first"] = fr
    cfg_r = dict(ccfg)
    cfg_r["mesh"] = dict(ccfg["mesh"], cad_relaxed=rx)
    _cmp_say(c, f"[{did} {row['name']}] cad_relaxed(③ 옵션 전체) 시작 · 누적 {elapsed:.0f} s")
    n_try += 1
    td = _next_try(c, d, n_try, keep)
    t1 = time.monotonic()
    kw = {"large": True} if lg.get("large") else {}
    try:
        mesh, meta = mg.run_isolated(c.p(row["rel"]), td, h, cfg_r, props, opt_cfg=c.ocfg, timeout_s=tmo, **kw,
                                     **_cmp_beat(c, row, "cad_relaxed"))
    except EslError as exc:
        if exc.code == "GMSH_UNAVAILABLE":
            raise
        dt = time.monotonic() - t1
        attempts.append({"stage": "cad_relaxed", "factor": None, "h_mm": h, "status": "FAILED_MESH", "code": _cad_code(td),
                         "seconds": round(dt, 3), **({"timed_out": True} if mr.timed_out(exc.message) else {})})
        infos.append(f"MESH_CAD_RELAXED_FAILED: {did} {row['name']} — {exc.message[:300]}")
        return {"status": "FAILED_MESH", "_n_try": n_try, "_elapsed": elapsed + dt}
    dt = time.monotonic() - t1
    attempts.append({"stage": "cad_relaxed", "factor": None, "h_mm": h, "status": "READY", "code": None,
                     "seconds": round(dt, 3), "n_elems": int(meta["n_elems"])})
    out = _cmp_ready(c, did, mesh, meta)
    out.update(mesh_method="cad", info=infos, cad_relaxed=dict(out.get("cad_relaxed") or {},
                                                                after_timeout=bool(mr.timed_out(cad_err.get("message"))),
                                                                isolated=True, cad_error=cad_err))
    _cmp_relaxed_row(out, elapsed + dt, lg, attempts=attempts)
    out["seconds"] = round(elapsed + dt, 3)
    _promote(c, td, d, {"cad_relaxed": dict(meta.get("cad_relaxed") or {}, **out["cad_relaxed"]),   # v0.18.2 자식 기록(ok·
             "stage_times": out["stage_times"]})                                                      # overrides …) 유지
    if not keep:
        _clear_tries(c, d)
    return dict(out, _n_try=n_try, _elapsed=elapsed + dt)


def _ladder_warns(td: str) -> list[dict]:
    """v0.16.3 이산 단계 성공 시도 mesh.json 의 MESH_FREEFORM·MESH_TRIA_FALLBACK·MESH_TRIA_HOLES 경고(형상 경고로 올림)."""
    p = os.path.join(td, mg.MESH_JSON)
    if not os.path.isfile(p):
        return []
    return [{"code": w["code"], "message": w.get("message")} for w in U.read_json(p).get("warnings") or []
            if isinstance(w, dict) and w.get("code") in ("MESH_FREEFORM", "MESH_TRIA_FALLBACK", "MESH_TRIA_HOLES")]


def _defeat_summary(meta: dict) -> dict | None:
    """형상 행 defeature 요약(§5A.5 — mesh.json.defeature_stage 에서): {n, counts, skipped_n, suppressed_max_mm, outside_hausdorff_mm}."""
    ds = meta.get("defeature_stage")
    if not ds:
        return None
    fd = ds.get("fidelity") or {}
    return {"n": ds.get("n"), "counts": ds.get("counts"), "skipped_n": ds.get("skipped_n"),
            "suppressed_max_mm": fd.get("suppressed_max_mm"),
            "outside_hausdorff_mm": (fd.get("outside") or {}).get("hausdorff_mm")}


def _cmp_defeature_stage(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, pm: dict, avail, elapsed: float,
                         attempts: list, infos: list, keep: bool, n_try: int, cad_err: dict, cap: float | None = None,
                         mesh_dir: str | None = None) -> dict:
    """사다리 defeature 단계 시도(최대 2 — compound 켬 → compound 면 실패 때만 끔). 반환 성공 형상 행 | {status FAILED_MESH…}
    | {status SKIPPED} (+ _n_try·_elapsed). 억제 대상 0 = DEFEATURE_NO_FEATURE(메싱 안 함, 2번째 시도도 건너뜀)."""
    from esl.doe import mesh_refine as mr
    did = row["id"]
    d = mesh_dir or _cmp_mesh_dir(c, did)
    src = c.p(row["rel"])
    to_cad = float(ccfg["mesh"]["timeout_s"])
    first = None
    out: dict = {"status": "SKIPPED"}
    e0 = elapsed
    for a in mr.plan("defeature", pm, h, ccfg, avail, elapsed_s=elapsed):
        rec = {"stage": "defeature", "factor": None, "h_mm": h, "compound": bool(a.get("compound"))}
        if a.get("only_if") == "compound_failed" and not mr.compound_failed(first):   # 조건 먼저(한도 판정보다 앞)
            attempts.append({**rec, "status": "SKIPPED", "code": None, "seconds": None, "skipped": True,
                             "reason": "not_compound"})
            continue
        if a.get("skipped"):
            infos.append(_cmp_text(mr.SKIP_INFO, stage="defeature", factor="—", n_est=a.get("n_est") or "—",
                                   bytes_est=_gb(a.get("bytes_est")), reason=a.get("reason")) + f" — {did} {row['name']}")
            attempts.append({**rec, "status": "SKIPPED", "code": mr.SKIP_INFO, "seconds": None, "skipped": True,
                             "reason": a.get("reason")})
            continue
        why = mr.check_limits(a, ccfg, avail, elapsed, pm.get("wall_seconds"), pm.get("n_est"))
        if why:
            attempts.append({**rec, "status": "SKIPPED", "code": mr.SKIP_INFO, "seconds": None, "skipped": True,
                             "reason": why})
            continue
        tmo = mr.attempt_timeout(to_cad, ccfg, elapsed)
        if cap is not None:                             # v0.16.3 C2-D-29 단계 몫
            tmo = min(tmo, cap - (elapsed - e0))
            if tmo < mr.min_attempt_s(ccfg):
                attempts.append({**rec, "status": "SKIPPED", "code": mr.SKIP_INFO, "seconds": None, "skipped": True,
                                 "reason": "stage_time"})
                continue
        n_try += 1
        td = _next_try(c, d, n_try, keep)
        t1 = time.monotonic()
        try:
            mesh, meta = mg.run_isolated(src, td, float(a["mesh_h"]), mr.attempt_cfg(ccfg, a), props, opt_cfg=c.ocfg,
                                         fail_info=True, timeout_s=tmo)
        except EslError as exc:
            if exc.code == "GMSH_UNAVAILABLE":
                raise
            dt = time.monotonic() - t1
            elapsed += dt
            if exc.code == "DEFEATURE_NO_FEATURE":
                attempts.append({**rec, "status": "SKIPPED", "code": "DEFEATURE_NO_FEATURE", "seconds": round(dt, 3),
                                 "skipped": True, "reason": "no_feature"})
                infos.append(_cmp_text("DEFEATURE_NO_FEATURE") + f" — {did} {row['name']}")
                break
            code = exc.code if exc.code == "DEFEATURE_FIDELITY" else _cad_code(td)
            attempts.append({**rec, "status": "FAILED_MESH", "code": code, "seconds": round(dt, 3),
                             **({"timed_out": True} if mr.timed_out(exc.message) else {})})
            first = mr.read_attempt(td) if first is None else first
            out = {"id": did, "status": "FAILED_MESH", "code": code, "message": exc.message}
            continue
        dt = time.monotonic() - t1
        elapsed += dt
        attempts.append({**rec, "status": "READY", "code": None, "seconds": round(dt, 3), "n_elems": int(meta["n_elems"])})
        res = _cmp_ready(c, did, mesh, meta)
        res.update(mesh_method="defeature", cad_error=cad_err, attempts=attempts, info=infos,
                   defeature=_defeat_summary(meta), stage_times=mr.stage_times(attempts))     # §5A.5 형상 행 defeature = 단계 요약(cad 단계 holes 기록 대신)
        res["seconds"] = round(elapsed, 3)
        _promote(c, td, d, {"mesh_method": "defeature", "cad_error": cad_err, "attempts": attempts})
        if not keep:
            _clear_tries(c, d)
        res.update(_n_try=n_try, _elapsed=elapsed)
        return res
    out.update(_n_try=n_try, _elapsed=elapsed)
    return out


def _gb(b) -> str:
    return "—" if b is None else f"{float(b) / 1024 ** 3:.2f} GB"


def _patch_mesh_json(c: Ctx, d: str, extra: dict) -> None:
    p = os.path.join(d, mg.MESH_JSON)
    if os.path.isfile(p):
        U.write_json(c.writer.guard(p), {**U.read_json(p), **extra})


def _cmp_remesh_one(c: Ctx, row: dict, h: float, ccfg: dict, props: dict, out_dir: str,
                    timeout_s: float | None = None, kind: str = "remesh") -> dict:
    """삼각형 재메시 1회(C2-D-11, spawn 격리 run_isolated kind remesh) → 형상 행 + fidelity. 실패 = REMESH_* 코드.
    timeout_s None = remesh.timeout_s(null 이면 mesh.timeout_s), auto 사다리는 남은 예산으로 줄여 넘김."""
    did = row["id"]
    try:
        mesh, meta = mg.run_isolated(c.p(row["rel"]), out_dir, h, ccfg, props, opt_cfg=c.ocfg, kind=kind,
                                     timeout_s=timeout_s,
                                     **({"max_elems": int(mr_max_elems(ccfg))} if kind == "tria" else {}))
    except EslError as exc:
        if exc.code == "GMSH_UNAVAILABLE":
            raise
        keep_codes = ("MESH_TOO_LARGE", "CAD_INVALID", "TRIA_FAILED")
        code = exc.code if exc.code.startswith("REMESH_") or exc.code in keep_codes else \
            ("TRIA_FAILED" if kind == "tria" else "REMESH_FAILED")
        out = {"id": did, "status": "FAILED_MESH", "code": code, "message": exc.message}
        mj = os.path.join(out_dir, mg.MESH_JSON)
        if os.path.isfile(mj) and U.read_json(mj).get("fidelity"):
            out["fidelity"] = U.read_json(mj)["fidelity"]
        return out
    out = _cmp_ready(c, did, mesh, meta)
    if meta.get("fidelity"):
        out["fidelity"] = dict(meta["fidelity"])
    return out


def mr_max_elems(ccfg: dict) -> int:
    """v0.16.3 tria 시도 요소 상한 = refine.max_elems(삼각형이라 같은 h 에서 4각의 약 2배)."""
    from esl.doe import mesh_refine as mr
    return int(mr._rcfg(ccfg)["max_elems"])


def _cmp_mesh_input_one(c: Ctx, row: dict, ccfg: dict, props: dict) -> dict:
    """메시 입력 형상(C2-D-7): read_shape_mesh(in-process, gmsh 없음) → mesh/{mesh.npz, mesh.json, id_map.npz}."""
    from esl.doe import mesh_input as mi
    did = row["id"]
    d = _cmp_mesh_dir(c, did)
    c.writer.makedirs(d)
    for name in (mg.MESH_NPZ, mg.MESH_JSON, mi.ID_MAP_NPZ):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            os.remove(c.writer.guard(p))
    t0 = time.monotonic()
    try:
        mesh, meta = mi.read_shape_mesh(c.p(row["rel"]), row["main_rel"], row.get("part_id"), props, ccfg,
                                        opt_cfg=c.ocfg, out_dir=c.writer.guard(d))
    except EslError as exc:
        return {"id": did, "status": "FAILED_MESH", "code": exc.code, "message": exc.message, "mesh_method": "mesh_input"}
    out = _cmp_ready(c, did, mesh, meta)
    out.update(seconds=round(time.monotonic() - t0, 3), mesh_method="mesh_input", part_id=meta.get("part_id"),
               edge_median_mm=meta.get("edge_median_mm"), n_components=meta.get("n_components"),
               warn_codes=[w for w in meta.get("warnings") or [] if str(w.get("code", "")).startswith("MESH_INPUT_")],
               info=[f"{x['code']}: {did} {row['name']} {x.get('message') or ''}".rstrip() for x in meta.get("infos") or []])
    if meta.get("diag"):                     # v0.16.1 SR-D-24 메시 입력 진단(보고만)
        out["diag"] = meta["diag"]
    return out
