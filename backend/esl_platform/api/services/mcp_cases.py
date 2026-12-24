"""MCP Case 생성(계약 esl_mcp.md §3.1): list_case_inputs · create_case.

입력 출처는 내 완료된 업로드(upload_id) 또는 허용 폴더(root 번호 + 상대 path) 중 하나뿐이다. rad·h3d·결과 폴더는 서버가 고르고
(경로 문자열로 파일을 지정할 수 없다), 검사·생성은 기존 fsbrowse·uploads·cases 함수를 부른다. 응답에는 상대 이름만 담는다.
업로드 저장소 안의 폴더·파일은 그 업로드가 이 토큰의 프로젝트이고 완료된 것일 때만 쓴다(_guard — 다른 프로젝트·남의 폴더는 없는 폴더와
같은 오류).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from ...core.auth import Principal
from ...core.config import is_within
from ...core.db.tables import uploads as uploads_t
from ...core.errors import DomainError, conflict, not_found, unprocessable
from ...core.uploads import upload_area_segments
from .. import schemas
from ..context import AppContext
from . import cases as cases_svc
from . import fsbrowse, mcp_limits, system
from . import jobs as jobs_svc
from . import uploads as uploads_svc
from .mcp_common import bad, check_text, pick
from .mcp_jobs import problem

SCAN_DIRS_MAX = 100          # h3d·결과를 찾아 들여다볼 하위 폴더 수
SUBFOLDERS_MAX = 200
UPLOADS_MAX = 20
PARTS_MAX = 50


@dataclass(frozen=True)
class Source:
    """서버가 고른 입력. rad·h3d·results = 절대경로(내부용), names = 출처 기준 상대 이름(응답용)."""

    rad: str
    h3d: str | None
    results: str | None
    names: dict[str, str | None]

    @property
    def input_kind(self) -> str:
        return "RESULTS" if self.results else "H3D"


# ---------------------------------------------------------------- 업로드
def _upload_source(up: dict[str, Any]) -> Source:
    """완료된 업로드 → complete 때 inspect_upload 가 고른 파일. 결과 폴더가 있으면 h3d 보다 우선(서버 추출 생략)."""
    res = up.get("result") or {}
    if up["state"] != uploads_svc.COMPLETED or not res.get("ok"):
        raise conflict("INPUT_NOT_READY", "업로드가 아직 완료되지 않았거나 문제가 있습니다", problems=res.get("problems") or [])
    results = res.get("results_dir")
    h3d = None if results else res.get("h3d_path")
    d = up["dir_path"]
    return Source(res["rad_path"], h3d, results, {k: os.path.relpath(v, d).replace(os.sep, "/") if v else None
                                                  for k, v in (("rad", res["rad_path"]), ("h3d", h3d), ("results", results))})


def _in_upload_area(ctx: AppContext, path: str) -> list[str] | None:
    root = ctx.settings.storage.upload_root
    segs = upload_area_segments(root, path)
    if segs is None and root:
        segs = upload_area_segments(os.path.realpath(root), os.path.realpath(path))
    return segs


def _my_uploads(ctx: AppContext, p: Principal) -> list[dict[str, Any]]:
    c = uploads_t.c
    with ctx.engine.connect() as conn:
        return [dict(r) for r in conn.execute(select(c.id, c.dir_path, c.project_id, c.state, c.result)
                                              .where(c.user_id == p.user_id)).mappings()]


def _no_folder() -> DomainError:
    return not_found("PATH_NOT_FOUND", "폴더가 없습니다")         # fsbrowse 의 없는 폴더와 같은 문구


def _guard(ctx: AppContext, p: Principal, path: str, ups: list[dict[str, Any]]) -> None:
    """업로드 저장소 안 경로면 그 업로드가 이 프로젝트의 것(아니면 없음)이고 완료(아니면 409)여야 한다."""
    if _in_upload_area(ctx, path) is None:
        return
    real = os.path.realpath(path)
    up = next((u for u in ups if is_within(path, u["dir_path"]) or is_within(real, os.path.realpath(u["dir_path"]))), None)
    if up is None or up["project_id"] != p.token_project_id:
        raise _no_folder()
    _upload_source(up)


# ---------------------------------------------------------------- 허용 폴더
def _browse(ctx: AppContext, p: Principal, root: int, path: str) -> dict[str, Any]:
    """fsbrowse.browse 의 모든 쪽(입력으로 쓸 수 없는 SPDM 루트는 없는 것으로 본다)."""
    rs = fsbrowse.roots(ctx)
    if not 0 <= root < len(rs) or rs[root]["kind"] == "spdm":
        raise not_found("BROWSE_ROOT_NOT_FOUND", "찾아보기 루트가 없습니다")
    try:
        out = fsbrowse.browse(ctx, root, path, 0, None, p)
    except DomainError as exc:
        raise _no_folder() if exc.code == "UPLOAD_FOLDER_FORBIDDEN" else exc from None
    page = out
    while page["truncated"] and page["entries"]:
        page = fsbrowse.browse(ctx, root, path, len(out["entries"]), None, p)
        out["entries"] = out["entries"] + page["entries"]
    return out


def _one(kind: str, names: list[str]) -> str | None:
    if len(names) > 1:
        raise unprocessable("INPUT_AMBIGUOUS", f"{kind} 후보가 {len(names)}개입니다({', '.join(names[:10])}) — 더 안쪽 폴더를 고르세요")
    return names[0] if names else None


def _pick_files(ctx: AppContext, p: Principal, root: int, cur: dict[str, Any], ups: list[dict[str, Any]]) -> Source:
    """폴더에서 rad 1개(바로 아래·rad/ — *_0000.rad 우선)와 결과 폴더(done.json) 또는 h3d 1개(바로 아래·한 단계 하위)를 고른다."""
    def files(d: dict[str, Any], hint: str, prefix: str = "") -> list[str]:
        return [prefix + e["name"] for e in d["entries"] if e["hint"] == hint]

    dirs = [e["name"] for e in cur["entries"] if e["type"] == "dir"]
    subs: dict[str, dict[str, Any]] = {}

    def sub(name: str) -> dict[str, Any]:
        if name not in subs:
            try:
                subs[name] = _browse(ctx, p, root, "/".join(x for x in (cur["path"], name) if x))
            except DomainError:                    # 읽을 수 없거나 쓸 수 없는 이름의 하위 폴더는 후보가 아니다
                subs[name] = {"entries": [], "hint": None}
        return subs[name]

    rads = files(cur, "rad") + (files(sub("rad"), "rad", "rad/") if "rad" in dirs else [])
    rad = _one("rad", [r for r in rads if r.lower().endswith("_0000.rad")] or rads)
    if rad is None:
        raise unprocessable("PATH_NOT_FOUND", "이 폴더에 rad 파일이 없습니다")
    if len(dirs) > SCAN_DIRS_MAX:
        raise unprocessable("INPUT_AMBIGUOUS", f"하위 폴더가 너무 많습니다({len(dirs)}개) — 더 안쪽 폴더를 고르세요")
    results = (["."] if cur["hint"] == "results" else []) + files(cur, "results")
    if "results" in dirs and "results" not in results:
        results += files(sub("results"), "results", "results/")
    res = _one("추출 결과 폴더", results)
    h3d = None
    if res is None:
        h3d = _one("h3d", files(cur, "h3d") + [f for d in dirs for f in files(sub(d), "h3d", d + "/")])
        if h3d is None:
            raise unprocessable("PATH_NOT_FOUND", "이 폴더에 h3d 파일이나 추출 결과 폴더(done.json)가 없습니다")

    def absolute(rel: str | None) -> str | None:
        if rel is None:
            return None
        full = os.path.normpath(os.path.join(cur["abs_path"], *rel.split("/")))
        _guard(ctx, p, full, ups)
        return full

    return Source(absolute(rad), absolute(h3d), absolute(res), {"rad": rad, "h3d": h3d, "results": res})


def _folder_source(ctx: AppContext, p: Principal, root: int, path: str) -> Source:
    ups = _my_uploads(ctx, p)
    cur = _browse(ctx, p, root, path)
    _guard(ctx, p, cur["abs_path"], ups)
    src = _pick_files(ctx, p, root, cur, ups)
    for inc in system.inspect_rad(ctx, src.rad)["includes"]:
        _guard(ctx, p, inc["path"], ups)
    return src


# ---------------------------------------------------------------- 조회
def _part_title(ctx: AppContext, part_title: str | None) -> str:
    return part_title or ((ctx.config.core or {}).get("case") or {}).get("part_title") or ""


def _parts(ctx: AppContext, parts: list[dict[str, Any]], title: str) -> dict[str, Any]:
    mode = ((ctx.config.core or {}).get("case") or {}).get("part_title_match") or "exact_ci"
    hits = system.match_parts(parts, title, mode) if title else []
    return {"part_title": title, "result": "OK" if len(hits) == 1 else ("PART_AMBIGUOUS" if hits else "PART_NOT_FOUND"),
            "target_part": pick(hits[0], "id", "title") if len(hits) == 1 else None,
            "parts": [pick(x, "id", "title") for x in parts[:PARTS_MAX]], "n_parts": len(parts)}


def _folder(ctx: AppContext, p: Principal, root: int, path: str, title: str) -> dict[str, Any]:
    ups = _my_uploads(ctx, p)
    cur = _browse(ctx, p, root, path)
    segs = _in_upload_area(ctx, cur["abs_path"])
    above = segs is not None and len(segs) < 2     # 업로드 폴더들의 위(루트·내 사용자 폴더) — 목록만
    if not above:
        _guard(ctx, p, cur["abs_path"], ups)
    subs = []
    for e in cur["entries"]:
        if e["type"] != "dir":
            continue
        d = os.path.join(cur["abs_path"], e["name"])
        s = _in_upload_area(ctx, d)
        if s is not None and len(s) > 1:           # 다른 프로젝트·미완료 업로드 폴더 이름은 보이지 않는다
            try:
                _guard(ctx, p, d, ups)
            except DomainError:
                continue
        subs.append(e["name"])
    out: dict[str, Any] = {"root": root, "path": cur["path"], "creatable": False, "problems": [],
                           "subfolders": subs[:SUBFOLDERS_MAX], "n_subfolders": len(subs)}
    if above:
        out["problems"].append({"code": "PATH_NOT_FOUND", "message": "업로드는 하위 폴더나 upload_id 로 고르세요"})
        return out
    try:
        src = _folder_source(ctx, p, root, path)
        out.update(input_kind=src.input_kind, files=src.names)
        info = system.inspect_rad(ctx, src.rad, title or None)
        out["part_check"] = _parts(ctx, info["parts"], title)
        cases_svc._check_part(ctx, src.rad, src.results, title)
        out["creatable"] = out["part_check"]["result"] == "OK"
    except DomainError as exc:
        out["problems"].append(problem(exc))
    return out


def list_case_inputs(ctx: AppContext, p: Principal, root: int | None, path: str | None, part_title: str | None
                     ) -> dict[str, Any]:
    check_text([path, part_title])
    title = _part_title(ctx, part_title)
    if root is not None:
        return {"folder": _folder(ctx, p, root, path or "", title)}
    if path:
        raise bad("path 는 root 와 함께 써야 합니다")
    rows = []
    ups = uploads_svc.list_uploads(ctx, p, uploads_svc.COMPLETED)
    for up in ups[:UPLOADS_MAX]:
        row = {"upload_id": up["upload_id"], "name": up["name"], "completed_at": up["completed_at"], "creatable": False}
        try:
            src = _upload_source(up)
            chk = _parts(ctx, (up["result"] or {}).get("parts") or [], title)
            row.update(input_kind=src.input_kind, files=src.names, part_check=chk, creatable=chk["result"] == "OK")
        except DomainError as exc:
            row["problems"] = [problem(exc)]
        rows.append(row)
    return {"uploads": rows, "truncated": len(ups) > UPLOADS_MAX,
            "roots": [{"root": r["index"], "label": r["label"], "kind": r["kind"]} for r in fsbrowse.roots(ctx)
                      if r["kind"] != "spdm"],
            "default_part_title": _part_title(ctx, None),
            "next": "업로드는 upload_id 로, 폴더는 root(와 path)로 list_case_inputs 를 다시 불러 확인한 뒤 create_case 를 부른다."}


# ---------------------------------------------------------------- 생성
def create_case(ctx: AppContext, p: Principal, title: str, folder_name: str, part_title: str | None, upload_id: str | None,
                root: int | None, path: str | None) -> dict[str, Any]:
    mcp_limits.hit(p.client_token_id, "cases", ctx.settings.mcp.case_creates_per_min)
    check_text([title, folder_name, part_title, upload_id, path])
    if (upload_id is None) == (root is None) or (upload_id is not None and path is not None):
        raise bad("입력은 upload_id 또는 root(+path) 중 하나로 정하세요")
    if upload_id is not None:
        with ctx.engine.connect() as conn:
            src = _upload_source(uploads_svc._owned(conn, p, upload_id))
    else:
        src = _folder_source(ctx, p, root, path or "")
    body = jobs_svc.parse_params(schemas.CaseCreate, {
        "project_id": p.token_project_id, "folder_name": folder_name, "title": title, "part_title": part_title,
        "rad_path": src.rad, "results_dir": src.results, "h3d_path": src.h3d})
    c = cases_svc.create_case(ctx, p, None, "mcp", body)
    return {"case_id": c["id"], **pick(c, "title", "folder_name", "input_kind", "part_title", "part_id", "status"),
            "files": src.names, "next": "plan_job(kind=case_extract, case_id) 로 추출을 계획한다."}
