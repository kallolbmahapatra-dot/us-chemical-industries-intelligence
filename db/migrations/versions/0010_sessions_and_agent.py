"""0010_sessions_and_agent: sessions, query runs, steps and answer evidence.

Sealed v0.9.3 DDL (E §3.10), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.3/sql/0010_sessions_and_agent.sql`` and must not be edited.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0010"
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0010_sessions_and_agent.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0010_sessions_and_agent has no reviewed downgrade script; this migration is forward-only"
    )
