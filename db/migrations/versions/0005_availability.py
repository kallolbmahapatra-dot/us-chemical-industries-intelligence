"""0005_availability: availability runs and late-filing notices.

Sealed v0.9.3 DDL (E §3.5), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.3/sql/0005_availability.sql`` and must not be edited.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0005"
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0005_availability.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0005_availability has no reviewed downgrade script; this migration is forward-only"
    )
