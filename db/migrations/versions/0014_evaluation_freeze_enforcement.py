"""0014_evaluation_freeze_enforcement: evaluation freeze enforcement.

Sealed v0.9.4 DDL (E §3.14), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.4/sql/0014_evaluation_freeze_enforcement.sql`` and must not be edited.
v0.9.4 (C-14) corrected only the role-membership precondition; the downgrade is unchanged from v0.9.3.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0014"
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0014_evaluation_freeze_enforcement.sql"))


def downgrade() -> None:
    """Development only; never run against a database that holds data."""
    execute_script(op.get_bind(), migration_sql("0014_evaluation_freeze_enforcement.down.sql"))
