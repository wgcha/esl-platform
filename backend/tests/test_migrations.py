"""V-OR-16 migration 0010_opt_runs(계약 esl_opt_run.md §12, OR-D-22) + V-BD-13 0011_bead_doe(esl_bead_doe.md §13,
BD-D-21) + V-SR-12 0012_scx_relay(esl_scx_relay.md §11, SR-D-17): 빈 DB·0008/0010/0011 DB 업그레이드, 멱등, tables.py 일치,
기존 행과 새 CHECK, 0011 고정 상수, 0009 미사용(MCP 예약 해제 — 0018 이 대신), 0018_mcp(esl_mcp.md §3.1)."""

from __future__ import annotations

import importlib.util
import uuid

import pytest
from esl_test_support import REPO
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

OPT_TABLES = {"opt_templates", "opt_keepouts", "opt_runs"}
OPT_INDEXES = {"ix_opt_templates_status", "ux_opt_keepouts_template", "ux_opt_keepouts_topo", "ix_opt_runs_project",
               "ix_opt_runs_template", "ix_library_entries_topo", "ix_jobs_opt_run", "ux_jobs_opt_run_active"}
DOE_TABLES = {"bead_does"}
DOE_INDEXES = {"ix_bead_does_project", "ix_jobs_bead_doe", "ux_jobs_bead_doe_active"}
SCX_TABLES = {"verify_drops", "scx_submissions"}
SCX_INDEXES = {"ix_verify_drops_doe", "ix_verify_drops_batch", "ux_verify_drops_active", "ix_jobs_upload", "ux_jobs_upload_active",
               "ix_jobs_verify_drop", "ux_jobs_verify_drop_active"}
RUN_ALL_INDEXES = {"ux_run_alls_case_running", "ix_run_alls_case_created", "ix_jobs_run_all"}
HEAD = "0018"
MCP_TABLES = {"mcp_plans", "api_audit"}
MCP_INDEXES = {"ix_jobs_client_token", "ix_mcp_plans_expires", "ix_api_audit_occurred"}


def _cfg(db_url, script_location: str | None = None):
    from alembic.config import Config

    cfg = Config(str(REPO / "alembic.ini"))
    cfg.attributes["url"] = db_url
    if script_location:
        cfg.set_main_option("script_location", script_location)
    return cfg


def _state(engine):
    with engine.connect() as c:
        tabs = {r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))}
        idx = {r[0] for r in c.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname='public'"))}
        cons = {r[0]: r[1] for r in c.execute(text("SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint"))}
        cols = {(r[0], r[1]) for r in c.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema='public'"))}
        ver = c.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    return tabs, idx, cons, cols, ver


def _load_0010():
    spec = importlib.util.spec_from_file_location("mig_0010", REPO / "migrations" / "versions" / "0010_opt_runs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"mig_{name[:4]}", REPO / "migrations" / "versions" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _to_0014(engine):
    """0015 이전(0014) 스키마로: bead_does.selection·ck_bead_does_selection 제거, CHECK ('same','mesh','step','compare')."""
    m14 = _load("0014_step_compare.py")
    with engine.begin() as c:
        c.execute(text("ALTER TABLE bead_does DROP CONSTRAINT IF EXISTS ck_bead_does_selection"))
        c.execute(text("ALTER TABLE bead_does DROP COLUMN IF EXISTS selection"))
        c.execute(text("ALTER TABLE bead_does DROP CONSTRAINT IF EXISTS ck_bead_does_scenario"))
        c.execute(text(f"ALTER TABLE bead_does ADD CONSTRAINT ck_bead_does_scenario CHECK ({m14.CK_BEAD_DOES_SCENARIO_0014})"))
        c.execute(text("UPDATE alembic_version SET version_num = '0014'"))


def _to_0013(engine):
    """0014 이전(0013) 스키마로: (0015 되돌린 뒤) bead_does.scenario VARCHAR(4)·CHECK ('same','mesh','step')."""
    _to_0014(engine)
    with engine.begin() as c:
        c.execute(text("ALTER TABLE bead_does DROP CONSTRAINT IF EXISTS ck_bead_does_scenario"))
        c.execute(text("ALTER TABLE bead_does ALTER COLUMN scenario TYPE VARCHAR(4)"))
        c.execute(text("ALTER TABLE bead_does ADD CONSTRAINT ck_bead_does_scenario CHECK (scenario IN ('same','mesh','step'))"))
        c.execute(text("UPDATE alembic_version SET version_num = '0013'"))


def _to_0012(engine):
    """0013 이전(0012) 스키마로: (0014 되돌린 뒤) run_alls·jobs.run_all_id 제거."""
    _to_0013(engine)
    with engine.begin() as c:
        c.execute(text("ALTER TABLE jobs DROP COLUMN IF EXISTS run_all_id"))
        c.execute(text("DROP TABLE IF EXISTS run_alls"))
        c.execute(text("UPDATE alembic_version SET version_num = '0012'"))


def _to_0011(engine):
    """0012 이전(0011) 스키마로: 검증 낙하·제출 테이블, jobs.upload_id·verify_drop_id 제거, 0011 시점 CHECK(고정 상수) 복원."""
    m11 = _load("0011_bead_doe.py")
    _to_0012(engine)
    with engine.begin() as c:
        c.execute(text("ALTER TABLE jobs DROP CONSTRAINT ck_jobs_subject"))
        c.execute(text("ALTER TABLE jobs DROP COLUMN upload_id, DROP COLUMN verify_drop_id"))
        c.execute(text("DROP TABLE scx_submissions, verify_drops"))
        for t, n, sql in (("jobs", "ck_jobs_subject", m11.CK_JOBS_SUBJECT_0011),
                          ("jobs", "ck_jobs_job_type", m11.CK_JOBS_JOB_TYPE_0011),
                          ("jobs", "ck_jobs_stage", m11.CK_JOBS_STAGE_0011),
                          ("jobs", "ck_jobs_lane", "lane IN ('SLOT','LIGHT')"),
                          ("artifacts", "ck_artifacts_kind", m11.CK_ARTIFACTS_KIND_0011)):
            c.execute(text(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS {n}"))
            c.execute(text(f"ALTER TABLE {t} ADD CONSTRAINT {n} CHECK ({sql})"))
        c.execute(text("UPDATE alembic_version SET version_num = '0011'"))


def _to_0010(engine):
    """0011 이전(0010) 스키마로: (0012 제거 후) 비드 DOE 테이블·열·인덱스 제거, 0010 시점 CHECK 복원."""
    _to_0011(engine)
    m10 = _load_0010()
    with engine.begin() as c:
        c.execute(text("ALTER TABLE jobs DROP CONSTRAINT ck_jobs_subject"))
        c.execute(text("ALTER TABLE jobs DROP COLUMN bead_doe_id"))
        c.execute(text("DROP TABLE bead_does"))
        for t, n, sql in (("jobs", "ck_jobs_subject", m10.CK_JOBS_SUBJECT_0010),
                          ("jobs", "ck_jobs_job_type", m10.CK_JOBS_JOB_TYPE_0010),
                          ("jobs", "ck_jobs_stage", m10.CK_JOBS_STAGE_0010),
                          ("artifacts", "ck_artifacts_kind", m10.CK_ARTIFACTS_KIND_0010)):
            c.execute(text(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS {n}"))
            c.execute(text(f"ALTER TABLE {t} ADD CONSTRAINT {n} CHECK ({sql})"))
        c.execute(text("UPDATE alembic_version SET version_num = '0010'"))


def _to_0008(engine):
    """0010 이전(0008) 스키마로: (0011 제거 후) 비드 최적화 테이블·열·인덱스 제거, 옛 CHECK(0004 정의) 복원."""
    from esl_platform.core.db import tables

    _to_0010(engine)
    old_types = ",".join(f"'{t}'" for t in tables.JOB_TYPES if t != "OPT_RUN" and not t.startswith(("DOE_", "SCX_", "VERIFY_")))
    old_kinds = ",".join(f"'{k}'" for k in tables.ARTIFACT_KINDS if not k.startswith(("OPT_", "DOE_", "VERIFY_")))
    with engine.begin() as c:
        c.execute(text("ALTER TABLE jobs DROP CONSTRAINT ck_jobs_subject"))
        c.execute(text("ALTER TABLE jobs DROP COLUMN opt_run_id"))
        c.execute(text("DROP TABLE opt_runs, opt_keepouts, opt_templates"))
        c.execute(text("ALTER TABLE library_entries DROP COLUMN topo_sha256, DROP COLUMN deform_mode"))
        c.execute(text("ALTER TABLE jobs ADD CONSTRAINT ck_jobs_subject CHECK ("
                       "(job_type = 'LIB_ANALYZE' AND case_id IS NULL AND analysis_id IS NOT NULL AND comparison_id IS NULL)"
                       " OR (job_type = 'LIB_COMPARE' AND case_id IS NULL AND analysis_id IS NULL AND comparison_id IS NOT NULL)"
                       " OR (job_type NOT IN ('LIB_ANALYZE','LIB_COMPARE') AND case_id IS NOT NULL AND analysis_id IS NULL"
                       " AND comparison_id IS NULL))"))
        for t, n, sql in (("jobs", "ck_jobs_job_type", f"job_type IN ({old_types})"),
                          ("jobs", "ck_jobs_stage", "stage BETWEEN 1 AND 9"),
                          ("artifacts", "ck_artifacts_kind", f"kind IN ({old_kinds})")):
            c.execute(text(f"ALTER TABLE {t} DROP CONSTRAINT {n}"))
            c.execute(text(f"ALTER TABLE {t} ADD CONSTRAINT {n} CHECK ({sql})"))
        c.execute(text("UPDATE alembic_version SET version_num = '0008'"))


def _seed_old_rows(engine):
    with engine.begin() as c:
        c.execute(text("INSERT INTO cases (id, project_id, folder_name, title, rad_path, results_dir, input_fingerprint,"
                       " part_title, created_by, created_by_name) VALUES ('c1','p-1','f1','t','/r','/s','{}','x','u','u')"))
        c.execute(text("INSERT INTO jobs (id, case_id, project_id, job_type, stage, lane, state, holds_slot, params, "
                       "created_by, created_by_name) VALUES ('j1','c1','p-1','CASE_EXTRACT',1,'SLOT','SUCCEEDED',false,"
                       "'{}','u','u')"))


def test_empty_db_head_and_tables_match(engine):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from esl_platform.core.db.tables import metadata

    tabs, idx, cons, cols, ver = _state(engine)
    assert ver == HEAD and OPT_TABLES <= tabs and OPT_INDEXES <= idx and DOE_TABLES <= tabs and DOE_INDEXES <= idx
    assert SCX_TABLES <= tabs and SCX_INDEXES <= idx and {("jobs", "upload_id"), ("jobs", "verify_drop_id")} <= cols
    assert "run_alls" in tabs and RUN_ALL_INDEXES <= idx and ("jobs", "run_all_id") in cols
    for n in ("ck_run_alls_status", "ck_run_alls_from_step", "ck_run_alls_steps", "ck_run_alls_verdict",
              "ck_run_alls_finished", "fk_jobs_run_all_id_run_alls", "fk_run_alls_cur_job_id_jobs"):
        assert n in cons, n
    assert "SCX_FETCH" in cons["ck_jobs_job_type"] and "VERIFY_POST" in cons["ck_jobs_job_type"] and "13" in cons["ck_jobs_stage"]
    assert "XFER" in cons["ck_jobs_lane"] and "upload_id" in cons["ck_jobs_subject"] and "VERIFY_RESULT" in cons["ck_artifacts_kind"]
    for n in ("ck_verify_drops_phase", "ck_verify_drops_version", "ck_verify_drops_dir_rel", "ck_scx_submissions_state",
              "ck_scx_submissions_attempt", "uq_scx_submissions_drop_attempt", "uq_scx_submissions_scx_job_id",
              "fk_jobs_upload_id_uploads", "fk_jobs_verify_drop_id_verify_drops"):
        assert n in cons, n
    assert {("jobs", "opt_run_id"), ("jobs", "bead_doe_id"), ("library_entries", "topo_sha256"),
            ("library_entries", "deform_mode")} <= cols
    assert "OPT_RUN" in cons["ck_jobs_job_type"] and "DOE_RUN" in cons["ck_jobs_job_type"]
    assert "opt_run_id" in cons["ck_jobs_subject"] and "bead_doe_id" in cons["ck_jobs_subject"]
    assert "OPT_RESULT" in cons["ck_artifacts_kind"] and "DOE_RESULT" in cons["ck_artifacts_kind"]
    for n in ("ck_opt_runs_subject", "ck_opt_runs_load_strategy", "ck_opt_runs_objective_norm", "ck_opt_runs_k",
              "ck_opt_keepouts_key", "ck_opt_templates_archived", "fk_jobs_opt_run_id_opt_runs",
              "ck_bead_does_scenario", "ck_bead_does_phase", "ck_bead_does_base", "ck_bead_does_entry_ids",
              "ck_bead_does_version", "ck_bead_does_dir_rel", "fk_jobs_bead_doe_id_bead_does"):
        assert n in cons, n
    with engine.connect() as c:
        diffs = compare_metadata(MigrationContext.configure(c), metadata)
    flat = repr(diffs)
    for name in (*OPT_TABLES, *OPT_INDEXES, *DOE_TABLES, *DOE_INDEXES, *SCX_TABLES, *SCX_INDEXES, "opt_run_id", "bead_doe_id",
                 "topo_sha256", "deform_mode", "upload_id", "verify_drop_id", "run_alls", "run_all_id", *RUN_ALL_INDEXES):
        assert name not in flat, (name, flat)


def test_upgrade_from_0008_db_idempotent_existing_rows(engine, db_url):
    from alembic import command

    full = _state(engine)
    _seed_old_rows(engine)
    _to_0008(engine)
    tabs, _, _, cols, ver = _state(engine)
    assert ver == "0008" and not (OPT_TABLES & tabs) and not (DOE_TABLES & tabs) and ("jobs", "opt_run_id") not in cols
    command.upgrade(_cfg(db_url), "head")                                    # 0008 → 0010(고정 CHECK) → 0011(고정) → 0012
    after = _state(engine)
    assert after[4] == HEAD and after[0] == full[0] and after[1] == full[1] and after[3] == full[3]
    for n in ("ck_jobs_job_type", "ck_jobs_stage", "ck_jobs_subject", "ck_jobs_lane", "ck_artifacts_kind", "ck_opt_runs_subject",
              "ck_bead_does_base", "ck_verify_drops_phase"):
        assert after[2][n] == full[2][n], n                                  # 같은 정의(create_all = migration)
    # 멱등: 0008 로 표시만 되돌려 다시 적용, head 재실행
    with engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = '0008'"))
    command.upgrade(_cfg(db_url), "head")
    command.upgrade(_cfg(db_url), "head")
    assert _state(engine)[1:] == after[1:]
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM jobs WHERE id='j1' AND opt_run_id IS NULL")).scalar_one() == 1
    with pytest.raises(Exception, match="downgrade"):
        command.downgrade(_cfg(db_url), "0010")


def test_upgrade_from_0010_db_idempotent_existing_rows(engine, db_url):
    """V-BD-13: 0010 DB(비드 최적화 작업 행 포함) → 0011, 기존 행 유지·멱등, tables.py 와 같은 제약."""
    from alembic import command

    full = _state(engine)
    _seed_old_rows(engine)
    with engine.begin() as c:
        c.execute(text("INSERT INTO opt_runs (id, project_id, scenario, entry_ids, base, design, options, dir_rel, "
                       "created_by, created_by_name) VALUES ('r1', 'p-1', 'S1', CAST(:e AS jsonb), '{}', '{}', '{}', "
                       "'_opt/r1', 'u', 'u')"), {"e": '["e1"]'})
        c.execute(text("INSERT INTO jobs (id, opt_run_id, project_id, job_type, stage, lane, state, holds_slot, params, "
                       "created_by, created_by_name) VALUES ('j9', 'r1', 'p-1', 'OPT_RUN', 10, 'SLOT', 'SUCCEEDED', false,"
                       " '{}', 'u', 'u')"))
    _to_0010(engine)
    tabs, _, cons, cols, ver = _state(engine)
    assert ver == "0010" and not (DOE_TABLES & tabs) and ("jobs", "bead_doe_id") not in cols
    assert "DOE_RUN" not in cons["ck_jobs_job_type"]
    command.upgrade(_cfg(db_url), "head")
    after = _state(engine)
    assert after[4] == HEAD and after[0] == full[0] and after[1] == full[1] and after[3] == full[3]
    for n in ("ck_jobs_job_type", "ck_jobs_stage", "ck_jobs_subject", "ck_artifacts_kind", "ck_bead_does_phase"):
        assert after[2][n] == full[2][n], n
    with engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = '0010'"))
    command.upgrade(_cfg(db_url), "head")
    assert _state(engine)[1:] == after[1:]
    with engine.connect() as c:
        n = c.execute(text("SELECT count(*) FROM jobs WHERE id IN ('j1','j9') AND bead_doe_id IS NULL")).scalar_one()
        assert n == 2


def test_new_constraints(engine):
    _seed_old_rows(engine)
    run = ("INSERT INTO opt_runs (id, project_id, scenario, entry_ids, base, template_id, design, options, "
           "load_strategy, objective_norm, k, dir_rel, created_by, created_by_name) VALUES "
           "(:id, 'p-1', :sc, CAST(:e AS jsonb), CAST(:base AS jsonb), :tid, '{}', '{}', :ls, :on, :k, :d, 'u', 'u')")

    def ins(**kw):
        v = {"id": str(uuid.uuid4()), "sc": "S1", "e": '["e1"]', "base": '{"entry_id": "e1"}', "tid": None,
             "ls": "A", "on": "abs", "k": None}
        v.update(kw)
        v["d"] = f"_opt/{v['id']}"
        with engine.begin() as c:
            c.execute(text(run), v)
        return v["id"]

    rid = ins()
    for bad in ({"sc": "S3"}, {"base": None}, {"e": "[]"}, {"ls": "D"}, {"on": "max"}, {"ls": "C", "k": None},
                {"ls": "C", "k": 0}, {"sc": "S2"}):
        with pytest.raises(DBAPIError):
            ins(**bad)
    assert ins(ls="C", k=3)
    with engine.begin() as c:
        c.execute(text("INSERT INTO opt_templates (id, title, format, file_name, sha256, n_nodes, n_elems, \"L_xi\", "
                       "\"L_eta\", z_range, pids, quality, dir_rel, created_by, created_by_name) VALUES ('t1','평판',"
                       "'fem','a.fem',:s,1,1,1,1,'[0,0]','[]','{}','_templates/t1','u','u')"), {"s": "0" * 64})
    assert ins(sc="S2", base=None, tid="t1")
    with pytest.raises(DBAPIError):                                        # 보관 짝
        with engine.begin() as c:
            c.execute(text("UPDATE opt_templates SET status='ARCHIVED' WHERE id='t1'"))
    ko = ("INSERT INTO opt_keepouts (id, template_id, topo_sha256, rects, auto, frame, updated_by, updated_by_name) "
          "VALUES (:i, :t, :h, '[]', '{}', '{}', 'u', 'u')")
    with engine.begin() as c:
        c.execute(text(ko), {"i": "k1", "t": "t1", "h": None})
        c.execute(text(ko), {"i": "k2", "t": None, "h": "a" * 64})
    for t, h in (("t1", None), (None, "a" * 64), (None, None), ("t1", "b" * 64)):
        with pytest.raises(DBAPIError):
            with engine.begin() as c:
                c.execute(text(ko), {"i": str(uuid.uuid4()), "t": t, "h": h})
    # 작업 대상: OPT_RUN 은 opt_run_id 만, 다른 작업은 opt_run_id 없음
    job = ("INSERT INTO jobs (id, case_id, opt_run_id, project_id, job_type, stage, lane, state, holds_slot, params, "
           "created_by, created_by_name) VALUES (:i, :c, :r, 'p-1', :jt, :st, 'SLOT', 'SUCCEEDED', false, '{}', 'u', 'u')")
    with engine.begin() as c:
        c.execute(text(job), {"i": "j2", "c": None, "r": rid, "jt": "OPT_RUN", "st": 10})
    for c_, r_, jt in (("c1", rid, "OPT_RUN"), (None, None, "OPT_RUN"), ("c1", rid, "CASE_EXTRACT")):
        with pytest.raises(DBAPIError):
            with engine.begin() as c:
                c.execute(text(job), {"i": str(uuid.uuid4()), "c": c_, "r": r_, "jt": jt, "st": 10 if jt == "OPT_RUN" else 1})
    # 템플릿 행 삭제 → 세트 함께 삭제(CASCADE)
    with engine.begin() as c:
        c.execute(text("DELETE FROM opt_runs WHERE template_id='t1'"))
        c.execute(text("DELETE FROM opt_templates WHERE id='t1'"))
        assert c.execute(text("SELECT count(*) FROM opt_keepouts")).scalar_one() == 1


def test_bead_doe_constraints(engine):
    """V-BD-13: bead_does CHECK(시나리오·phase·① base·entry_ids·dir_rel), 작업 대상 분기(DOE 3종 = bead_doe_id 만,
    stage 11), 연구당 비종료 작업 1개, 산출물 종류 DOE_RESULT."""
    _seed_old_rows(engine)
    sql = ("INSERT INTO bead_does (id, project_id, scenario, title, entry_ids, base, inputs, phase, dir_rel, created_by,"
           " created_by_name) VALUES (:id, 'p-1', :sc, 't', CAST(:e AS jsonb), CAST(:base AS jsonb), '{}', :ph, :d, 'u',"
           " 'u')")

    def ins(**kw):
        v = {"id": str(uuid.uuid4()), "sc": "same", "e": '["e1"]', "base": '{"entry_id": "e1"}', "ph": "PREP"}
        v.update(kw)
        v.setdefault("d", f"_doe/{v['id']}")
        with engine.begin() as c:
            c.execute(text(sql), v)
        return v["id"]

    sid = ins()
    assert ins(sc="step", base=None) and ins(sc="mesh", base=None, ph="DONE")
    for bad in ({"sc": "S1"}, {"base": None}, {"e": "[]"}, {"ph": "WAIT"}, {"d": "/abs"}, {"d": "_doe/../x"}):
        with pytest.raises(DBAPIError):
            ins(**bad)
    job = ("INSERT INTO jobs (id, case_id, bead_doe_id, project_id, job_type, stage, lane, state, holds_slot, queue_seq, "
           "params, created_by, created_by_name) VALUES (:i, :c, :b, 'p-1', :jt, :st, 'SLOT', :s, false, :q, '{}', 'u', 'u')")
    with engine.begin() as c:
        for jt in ("DOE_PREP", "DOE_PREVIEW", "DOE_RUN"):
            c.execute(text(job), {"i": str(uuid.uuid4()), "c": None, "b": sid, "jt": jt, "st": 11, "s": "SUCCEEDED",
                                  "q": None})
        c.execute(text(job), {"i": "jq", "c": None, "b": sid, "jt": "DOE_RUN", "st": 11, "s": "QUEUED", "q": 1})
    for c_, b_, jt, st in (("c1", sid, "DOE_PREP", 11), (None, None, "DOE_PREP", 11), ("c1", sid, "CASE_EXTRACT", 1),
                           (None, sid, "DOE_PREP", 14)):
        with pytest.raises(DBAPIError):
            with engine.begin() as c:
                c.execute(text(job), {"i": str(uuid.uuid4()), "c": c_, "b": b_, "jt": jt, "st": st, "s": "SUCCEEDED",
                                      "q": None})
    with pytest.raises(DBAPIError):                                         # 연구당 비종료 작업 1개
        with engine.begin() as c:
            c.execute(text(job), {"i": "jq2", "c": None, "b": sid, "jt": "DOE_PREVIEW", "st": 11, "s": "QUEUED", "q": 2})
    with engine.begin() as c:
        c.execute(text("INSERT INTO artifacts (id, case_id, job_id, kind, rel, size) VALUES ('a1', 'c1', 'j1', "
                       "'DOE_RESULT', 'x', 0)"))


def test_upgrade_from_0011_db_idempotent_existing_rows(engine, db_url):
    """V-SR-12: 0011 DB(비드 DOE 작업·업로드 행 포함) → 0012, 기존 행 유지·멱등, tables.py 와 같은 제약."""
    from alembic import command

    full = _state(engine)
    _seed_old_rows(engine)
    with engine.begin() as c:
        c.execute(text("INSERT INTO bead_does (id, project_id, scenario, title, entry_ids, base, inputs, dir_rel, created_by,"
                       " created_by_name) VALUES ('d1','p-1','mesh','t',CAST(:e AS jsonb), NULL, '{}', '_doe/d1', 'u', 'u')"),
                  {"e": '["e1"]'})
        c.execute(text("INSERT INTO jobs (id, bead_doe_id, project_id, job_type, stage, lane, state, holds_slot, params, "
                       "created_by, created_by_name) VALUES ('jd','d1','p-1','DOE_RUN',11,'SLOT','SUCCEEDED',false,'{}','u','u')"))
        c.execute(text("INSERT INTO uploads (id, project_id, user_id, username, name, dir_path, files, total_bytes) "
                       "VALUES ('up1','p-1','u','u','n','/x','[]',0)"))
    _to_0011(engine)
    tabs, _, cons, cols, ver = _state(engine)
    assert ver == "0011" and not (SCX_TABLES & tabs) and ("jobs", "upload_id") not in cols and "XFER" not in cons["ck_jobs_lane"]
    command.upgrade(_cfg(db_url), "head")
    after = _state(engine)
    assert after[4] == HEAD and after[0] == full[0] and after[1] == full[1] and after[3] == full[3]
    for n in ("ck_jobs_job_type", "ck_jobs_stage", "ck_jobs_subject", "ck_jobs_lane", "ck_artifacts_kind"):
        assert after[2][n] == full[2][n], n
    with engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = '0011'"))
    command.upgrade(_cfg(db_url), "head")
    assert _state(engine)[1:] == after[1:]
    with engine.connect() as c:
        n = c.execute(text("SELECT count(*) FROM jobs WHERE id IN ('j1','jd') AND upload_id IS NULL"
                           " AND verify_drop_id IS NULL")).scalar_one()
        assert n == 2


def test_upgrade_from_0012_db_idempotent_existing_rows(engine, db_url):
    """V-RA(0013, esl_run_all.md §2): 0012 DB(작업 행 포함) → 0013, 기존 행 run_all_id NULL·멱등, tables.py(create_all)와 같은
    제약·인덱스, Case 당 RUNNING 체인 1개, 순환 FK(jobs.run_all_id ↔ run_alls.cur_job_id)."""
    from alembic import command

    full = _state(engine)
    _seed_old_rows(engine)
    _to_0012(engine)
    tabs, _, _, cols, ver = _state(engine)
    assert ver == "0012" and "run_alls" not in tabs and ("jobs", "run_all_id") not in cols
    command.upgrade(_cfg(db_url), "head")
    after = _state(engine)
    assert after[4] == HEAD and after[0] == full[0] and after[1] == full[1] and after[3] == full[3]
    for n in ("ck_run_alls_status", "ck_run_alls_from_step", "ck_run_alls_steps", "ck_run_alls_verdict",
              "ck_run_alls_finished", "fk_jobs_run_all_id_run_alls", "fk_run_alls_cur_job_id_jobs",
              "fk_run_alls_case_id_cases", "fk_run_alls_resumed_from_id_run_alls", "pk_run_alls"):
        assert after[2][n] == full[2][n], n
    with engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = '0012'"))
    command.upgrade(_cfg(db_url), "head")
    assert _state(engine)[1:] == after[1:]
    run = ("INSERT INTO run_alls (id, case_id, project_id, from_step, status, cur_job_id, core_settings, created_by, "
           "created_by_name, finished_at) VALUES (:i, 'c1', 'p-1', :f, :s, :j, '{}', 'u', 'u', :fin)")
    with engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM jobs WHERE id='j1' AND run_all_id IS NULL")).scalar_one() == 1
        c.execute(text(run), {"i": "r1", "f": "input", "s": "RUNNING", "j": "j1", "fin": None})
        c.execute(text(run), {"i": "r2", "f": "esl", "s": "STOPPED", "j": None, "fin": "2026-11-04T00:00:00Z"})
        c.execute(text("UPDATE jobs SET run_all_id = 'r1' WHERE id = 'j1'"))
    for bad in ({"s": "RUNNING", "fin": None},                     # Case 당 RUNNING 1개
                {"s": "WAIT", "fin": "2026-11-04T00:00:00Z"},      # status 목록
                {"f": "export", "s": "DONE", "fin": "2026-11-04T00:00:00Z"},   # from_step 목록
                {"s": "DONE", "fin": None},                        # 종료 상태는 finished_at 필수
                {"s": "STOPPED", "fin": "2026-11-04T00:00:00Z", "j": "nope"}):   # FK
        with pytest.raises(DBAPIError):
            with engine.begin() as c:
                c.execute(text(run), {"i": str(uuid.uuid4()), "f": "input", "j": None, **bad})


def test_upgrade_from_0013_db_step_compare(engine, db_url):
    """V-SC-9(0014, esl_step_compare.md §9): 0013 DB(scenario VARCHAR(4)·3종 CHECK, 기존 연구 행) → 0014 — 열 VARCHAR(8)·
    CHECK 4종(tables.py create_all 과 같음), 기존 행 보존, 'compare' 행 삽입, 멱등, 단일 head, downgrade 거부."""
    from alembic import command
    from alembic.script import ScriptDirectory
    from esl_platform.core.db import tables

    ins = ("INSERT INTO bead_does (id, project_id, scenario, title, entry_ids, inputs, dir_rel, created_by, created_by_name)"
           " VALUES (:i, 'p-1', :s, 't', CAST(:e AS jsonb), '{}', :d, 'u', 'u')")

    def put(i, s):
        with engine.begin() as c:
            c.execute(text(ins), {"i": i, "s": s, "e": '["e1"]', "d": f"_doe/{i}"})

    def col_len():
        with engine.connect() as c:
            return c.execute(text("SELECT character_maximum_length FROM information_schema.columns WHERE "
                                  "table_name='bead_does' AND column_name='scenario'")).scalar_one()

    full = _state(engine)
    _seed_old_rows(engine)
    _to_0013(engine)
    put("d1", "step")
    with pytest.raises(DBAPIError):                                        # 0013: 'compare' 거부(길이·CHECK)
        put("d0", "compare")
    assert col_len() == 4 and _state(engine)[4] == "0013"
    command.upgrade(_cfg(db_url), "head")
    after = _state(engine)
    assert after[4] == HEAD and after[2]["ck_bead_does_scenario"] == full[2]["ck_bead_does_scenario"]
    assert col_len() == 8 == tables.bead_does.c.scenario.type.length and after[0] == full[0] and after[1] == full[1]
    assert "compare" in tables.DOE_SCENARIOS
    with engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = '0013'"))
    command.upgrade(_cfg(db_url), "head")                                 # 멱등
    assert _state(engine)[1:] == after[1:] and col_len() == 8
    with engine.connect() as c:
        assert c.execute(text("SELECT scenario FROM bead_does WHERE id='d1'")).scalar_one() == "step"
    put("d2", "compare")
    with pytest.raises(DBAPIError):
        put("d3", "compar2")
    sd = ScriptDirectory(str(REPO / "migrations"))
    assert sd.get_heads() == [HEAD]
    with pytest.raises(Exception):
        command.downgrade(_cfg(db_url), "0013")                            # downgrade 미지원(데이터 보호)
    assert _state(engine)[4] == HEAD


def test_upgrade_from_0014_db_bead_select(engine, db_url):
    """V-BS-16(0015, esl_bead_select.md §15): 0014 DB(selection 열 없음·CHECK 4종, 기존 연구 행) → 0015 — selection JSONB NULL·
    CHECK 5종·ck_bead_does_selection(tables.py create_all 과 같음), 기존 행 보존(selection NULL), 'select' 행·selection CHECK,
    멱등(열·CHECK 가 이미 있어도), 단일 head, downgrade 거부, 고정 상수."""
    from alembic import command
    from alembic.script import ScriptDirectory
    from esl_platform.core.db import tables

    ins = ("INSERT INTO bead_does (id, project_id, scenario, title, entry_ids, inputs, dir_rel, created_by, created_by_name"
           "{extra_cols}) VALUES (:i, 'p-1', :s, 't', CAST(:e AS jsonb), CAST(:inp AS jsonb), :d, 'u', 'u'{extra_vals})")

    def put(i, s, selection=None):
        extra = ("", "") if selection is None else (", selection", ", CAST(:sel AS jsonb)")
        with engine.begin() as c:
            c.execute(text(ins.format(extra_cols=extra[0], extra_vals=extra[1])),
                      {"i": i, "s": s, "e": '["e1"]', "inp": '{"k": 1}', "d": f"_doe/{i}", "sel": selection})

    full = _state(engine)
    assert ("bead_does", "selection") in full[3] and "ck_bead_does_selection" in full[2]
    _seed_old_rows(engine)
    _to_0014(engine)
    put("d1", "compare")
    put("d2", "step")
    with pytest.raises(DBAPIError):                                        # 0014: 'select' 거부
        put("d0", "select")
    st14 = _state(engine)
    assert ("bead_does", "selection") not in st14[3] and "ck_bead_does_selection" not in st14[2] and st14[4] == "0014"
    command.upgrade(_cfg(db_url), "head")
    after = _state(engine)
    assert after[4] == HEAD and after[0] == full[0] and after[1] == full[1] and after[3] == full[3]
    for k in ("ck_bead_does_scenario", "ck_bead_does_selection"):
        assert after[2][k] == full[2][k], k
    assert "select" in tables.DOE_SCENARIOS and "selection" in tables.bead_does.c
    with engine.connect() as c:                                            # 기존 행 보존(selection NULL, 다른 열 그대로)
        rows = {r[0]: (r[1], r[2], r[3]) for r in c.execute(text("SELECT id, scenario, selection, inputs FROM bead_does"))}
    assert rows == {"d1": ("compare", None, {"k": 1}), "d2": ("step", None, {"k": 1})}
    with engine.begin() as c:                                              # 멱등: 0014 로 표시만 되돌려 다시
        c.execute(text("UPDATE alembic_version SET version_num = '0014'"))
    command.upgrade(_cfg(db_url), "head")
    command.upgrade(_cfg(db_url), "head")
    assert _state(engine)[1:] == after[1:]
    put("d3", "select")                                                    # select 행(선택 없음·있음)
    put("d4", "select", '{"rev": 1, "sha256": "x"}')
    with pytest.raises(DBAPIError):                                        # 다른 시나리오에 selection 금지
        put("d5", "step", '{"rev": 1}')
    with pytest.raises(DBAPIError):
        put("d6", "selectx")
    sd = ScriptDirectory(str(REPO / "migrations"))
    assert sd.get_heads() == [HEAD] and sd.get_revision("0015").down_revision == "0014"
    with pytest.raises(Exception):
        command.downgrade(_cfg(db_url), "0014")                            # downgrade 미지원(데이터 보호)
    assert _state(engine)[4] == HEAD
    m15 = _load("0015_bead_select.py")
    src = (REPO / "migrations" / "versions" / "0015_bead_select.py").read_text(encoding="utf-8")
    assert "import" not in src.split("from sqlalchemy import text", 1)[1]                       # 시점 고정 상수만
    assert m15.CK_BEAD_DOES_SCENARIO_0015 == "scenario IN ('same','mesh','step','compare','select')"
    assert m15.CK_BEAD_DOES_SELECTION_0015 == "scenario = 'select' OR selection IS NULL"


def test_scx_constraints(engine):
    """V-SR-12: SCX_FETCH = upload_id 만(stage 12, lane XFER), 업로드당 비종료 1개, 기존 분기에 upload_id 금지, lane·stage 범위."""
    _seed_old_rows(engine)
    with engine.begin() as c:
        c.execute(text("INSERT INTO uploads (id, project_id, user_id, username, name, dir_path, files, total_bytes) "
                       "VALUES ('up1','p-1','u','u','n','/x','[]',0)"))
    job = ("INSERT INTO jobs (id, case_id, upload_id, project_id, job_type, stage, lane, state, holds_slot, queue_seq, params, "
           "failure_code, created_by, created_by_name) VALUES (:i, :c, :u, 'p-1', :jt, :st, :ln, :s, false, :q, '{}', :fc, 'u', 'u')")
    base = {"c": None, "u": "up1", "jt": "SCX_FETCH", "st": 12, "ln": "XFER", "s": "QUEUED", "q": 1, "fc": None}
    with engine.begin() as c:
        c.execute(text(job), {**base, "i": "x1"})
        c.execute(text(job), {**base, "i": "x2", "s": "CANCELED", "q": None, "fc": "CANCELED"})
    for bad in ({"q": 2},                                               # 업로드당 비종료 1개
                {"c": "c1", "s": "SUCCEEDED", "q": None},               # case 와 함께 금지
                {"u": None, "s": "SUCCEEDED", "q": None},               # upload_id 필수
                {"c": "c1", "jt": "CASE_EXTRACT", "st": 1, "ln": "SLOT", "s": "SUCCEEDED", "q": None},   # 기존 분기에 upload_id 금지
                {"st": 14, "s": "SUCCEEDED", "q": None},                # stage 1~13
                {"ln": "FAST", "s": "SUCCEEDED", "q": None},            # lane 목록
                {"jt": "VERIFY_DROP", "st": 13, "s": "SUCCEEDED", "q": None}):   # VERIFY_* 는 verify_drop_id 만
        with pytest.raises(DBAPIError):
            with engine.begin() as c:
                c.execute(text(job), {**base, **bad, "i": str(uuid.uuid4())})
    with engine.begin() as c:
        c.execute(text("INSERT INTO artifacts (id, case_id, job_id, kind, rel, size) VALUES ('a9', 'c1', 'j1', "
                       "'VERIFY_RESULT', 'x', 0)"))


def test_0011_uses_fixed_constants():
    """SR-D-17: 0011 은 tables.CK_*(현재 정의) 대신 0011 시점 고정 상수만 — 0012 열·종류를 참조하지 않음."""
    m11 = _load("0011_bead_doe.py")
    src = (REPO / "migrations" / "versions" / "0011_bead_doe.py").read_text(encoding="utf-8")
    assert "tables.CK_" not in src.split('"""', 2)[2]
    for v in (m11.CK_JOBS_SUBJECT_0011, m11.CK_JOBS_JOB_TYPE_0011, m11.CK_ARTIFACTS_KIND_0011):
        assert "upload_id" not in v and "SCX_FETCH" not in v and "VERIFY" not in v
    assert m11.CK_JOBS_STAGE_0011 == "stage BETWEEN 1 AND 11"


def test_chain_without_0009():
    """단일 head, 0009 는 쓰지 않는다(MCP 예약 해제 — esl_mcp.md §3.1)."""
    from alembic.script import ScriptDirectory

    sd = ScriptDirectory(str(REPO / "migrations"))
    assert sd.get_current_head() == HEAD
    assert sd.get_heads() == [HEAD] and sd.get_revision("0018").down_revision == "0017"
    assert sd.get_revision("0017").down_revision == "0016"
    assert sd.get_revision("0016").down_revision == "0015"
    assert sd.get_revision("0015").down_revision == "0014"
    assert sd.get_revision("0014").down_revision == "0013"
    assert sd.get_revision("0013").down_revision == "0012"
    assert sd.get_revision("0012").down_revision == "0011"
    assert sd.get_revision("0011").down_revision == "0010"
    assert sd.get_revision("0010").down_revision == "0008"
    assert "0009" not in {r.revision for r in sd.walk_revisions()}


def _to_0017(engine):
    """0018 이전(0017) 스키마로: MCP 테이블·열 제거."""
    with engine.begin() as c:
        c.execute(text("DROP TABLE api_audit, mcp_plans"))
        c.execute(text("ALTER TABLE jobs DROP COLUMN client_token_id"))
        c.execute(text("ALTER TABLE client_tokens DROP COLUMN kind"))
        c.execute(text("UPDATE alembic_version SET version_num = '0017'"))


TOKEN = ("INSERT INTO client_tokens (id, token_hash, token_prefix, project_id, user_id, username, display_name, role, device_name, "
         "expires_at{c}) VALUES (:i, :i, 'esl_ct_x', 'p-1', 'u', 'u', 'u', 'power', 'PC', now() + interval '1 day'{v})")


def test_upgrade_from_0017_db_mcp(engine, db_url):
    """esl_mcp.md §5-5(0018): 0017 DB(PC 토큰·작업 행 포함) → 0018 — 기존 행 불변(kind upload·client_token_id NULL), tables.py 와 같은
    정의, 멱등, CHECK."""
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from esl_platform.core.db.tables import metadata

    full = _state(engine)
    assert MCP_TABLES <= full[0] and MCP_INDEXES <= full[1]
    _seed_old_rows(engine)
    _to_0017(engine)
    with engine.begin() as c:
        c.execute(text(TOKEN.format(c="", v="")), {"i": "t1"})
        old = [dict(c.execute(text(f"SELECT * FROM {t}")).mappings().one()) for t in ("client_tokens", "jobs")]
    assert not (MCP_TABLES & _state(engine)[0])
    command.upgrade(_cfg(db_url), "head")
    after = _state(engine)
    assert after[4] == HEAD and after[0] == full[0] and after[1] == full[1] and after[3] == full[3]
    for n in ("ck_client_tokens_kind", "ck_mcp_plans_used"):
        assert after[2][n] == full[2][n], n
    with engine.connect() as c:
        new = [dict(c.execute(text(f"SELECT * FROM {t}")).mappings().one()) for t in ("client_tokens", "jobs")]
        flat = repr(compare_metadata(MigrationContext.configure(c), metadata))
    assert new == [{**old[0], "kind": "upload"}, {**old[1], "client_token_id": None}]
    for name in (*MCP_TABLES, *MCP_INDEXES, "client_token_id", "'kind'"):
        assert name not in flat, (name, flat)
    with engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = '0017'"))
    command.upgrade(_cfg(db_url), "head")
    command.upgrade(_cfg(db_url), "head")
    assert _state(engine)[1:] == after[1:]
    with pytest.raises(DBAPIError):
        with engine.begin() as c:
            c.execute(text(TOKEN.format(c=", kind", v=", 'other'")), {"i": "t2"})


def test_downgrade_0018_only_without_mcp_data(engine, db_url):
    """0017 관례: MCP 자료가 있으면 중단(그대로 보존), 없으면 0017 로 되돌리고 다시 올릴 수 있다."""
    from alembic import command

    full = _state(engine)
    _seed_old_rows(engine)
    with engine.begin() as c:
        c.execute(text(TOKEN.format(c="", v="")), {"i": "keep"})
    for put, undo in ((TOKEN.format(c=", kind", v=", 'mcp'"), "DELETE FROM client_tokens WHERE id = :i"),
                      ("UPDATE jobs SET client_token_id = :i", "UPDATE jobs SET client_token_id = NULL"),
                      ("INSERT INTO mcp_plans (id, confirm_hash, client_token_id, project_id, kind, params_sha256, expires_at) "
                       "VALUES (:i, 'h', 't', 'p-1', 'validate', 's', now())", "DELETE FROM mcp_plans"),
                      ("INSERT INTO api_audit (id, user_id, username, tool, result_code) VALUES (:i, 'u', 'u', 'run_job', 'OK')",
                       "DELETE FROM api_audit")):
        with engine.begin() as c:
            c.execute(text(put), {"i": "m1"})
        with pytest.raises(RuntimeError, match="downgrade 중단"):
            command.downgrade(_cfg(db_url), "0017")
        assert _state(engine) == full
        with engine.begin() as c:
            c.execute(text(undo), {"i": "m1"} if ":i" in undo else {})
    command.downgrade(_cfg(db_url), "0017")
    st = _state(engine)
    assert st[4] == "0017" and not (MCP_TABLES & st[0]) and ("client_tokens", "kind") not in st[3]
    command.upgrade(_cfg(db_url), "head")
    after = _state(engine)
    assert after[:2] == full[:2] and after[3:] == full[3:]
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM client_tokens WHERE id = 'keep' AND kind = 'upload'")).scalar_one() == 1
