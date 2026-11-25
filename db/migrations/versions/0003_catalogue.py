"""0003_catalogue: catalogue tables.

Sealed v0.9.3 DDL (E §3.3), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.3/sql/0003_catalogue.sql`` and must not be edited.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0003"
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0003_catalogue.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0003_catalogue has no reviewed downgrade script; this migration is forward-only"
    )
