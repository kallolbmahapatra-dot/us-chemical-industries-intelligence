"""0013_security: roles, privileges and row-level security.

Sealed v0.9.3 DDL (E §3.13), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.3/sql/0013_security.sql`` and must not be edited.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0013"
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0013_security.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0013_security has no reviewed downgrade script; this migration is forward-only"
    )
