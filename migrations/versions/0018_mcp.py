"""MCP 연결(계약 esl_mcp.md §3.1, v0.27.0).

- ``client_tokens.kind``(upload | mcp, 기본 upload) + ``ck_client_tokens_kind``, ``jobs.client_token_id``(NULL = 웹·워커가 만든 작업) +
  ``ix_jobs_client_token``, 새 테이블 ``mcp_plans``(확인 토큰 해시)·``api_audit``(사용 기록).
- 번호·체인: down_revision = "0017". MCP 용으로 비워 두었던 0009 는 쓰지 않는다(예약 해제).
- 기존 행은 바꾸지 않는다(kind 는 기본값 upload, client_token_id 는 NULL).
- 멱등: 0001 이 tables.metadata 를 create_all 하므로 새 DB 에는 이미 있다 → checkfirst / IF NOT EXISTS / DROP 후 ADD.
- downgrade: MCP 토큰·MCP 로 만든 작업·계획·기록이 있으면 오류로 중단(데이터 보존 — 0017 선례), 없으면 제거.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-25
"""

from alembic import op
from sqlalchemy import text

from esl_platform.core.db import tables

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in (
        "ALTER TABLE client_tokens ADD COLUMN IF NOT EXISTS kind VARCHAR(8) NOT NULL DEFAULT 'upload'",
        "ALTER TABLE client_tokens DROP CONSTRAINT IF EXISTS ck_client_tokens_kind",
        "ALTER TABLE client_tokens ADD CONSTRAINT ck_client_tokens_kind CHECK (kind IN ('upload','mcp'))",
        "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS client_token_id VARCHAR(36)",
        "CREATE INDEX IF NOT EXISTS ix_jobs_client_token ON jobs (client_token_id) WHERE client_token_id IS NOT NULL",
    ):
        bind.execute(text(stmt))
    tables.mcp_plans.create(bind, checkfirst=True)
    tables.api_audit.create(bind, checkfirst=True)
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_mcp_plans_expires ON mcp_plans (expires_at)"))
    bind.execute(text("CREATE INDEX IF NOT EXISTS ix_api_audit_occurred ON api_audit (occurred_at DESC, id DESC)"))


def downgrade() -> None:
    bind = op.get_bind()
    left = {name: bind.execute(text(sql)).scalar() for name, sql in (
        ("MCP 토큰", "SELECT count(*) FROM client_tokens WHERE kind = 'mcp'"),
        ("MCP 로 만든 작업", "SELECT count(*) FROM jobs WHERE client_token_id IS NOT NULL"),
        ("실행 계획", "SELECT count(*) FROM mcp_plans"), ("사용 기록", "SELECT count(*) FROM api_audit"))}
    if any(left.values()):
        raise RuntimeError("downgrade 중단: MCP 자료가 있습니다(데이터 보존) — "
                           + ", ".join(f"{k} {n}건" for k, n in left.items() if n))
    for stmt in ("DROP TABLE IF EXISTS api_audit", "DROP TABLE IF EXISTS mcp_plans",
                 "DROP INDEX IF EXISTS ix_jobs_client_token", "ALTER TABLE jobs DROP COLUMN IF EXISTS client_token_id",
                 "ALTER TABLE client_tokens DROP CONSTRAINT IF EXISTS ck_client_tokens_kind",
                 "ALTER TABLE client_tokens DROP COLUMN IF EXISTS kind"):
        bind.execute(text(stmt))
