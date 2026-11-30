"""0007_facts_and_finance: financial facts and calculation results.

Sealed v0.9.3 DDL (E §3.7), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.3/sql/0007_facts_and_finance.sql`` and must not be edited.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0007"
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0007_facts_and_finance.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0007_facts_and_finance has no reviewed downgrade script; this migration is forward-only"
    )
