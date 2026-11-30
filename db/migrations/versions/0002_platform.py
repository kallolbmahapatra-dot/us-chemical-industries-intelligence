"""0002_platform: platform tables (jobs, events, SEC request log, preflight, usage ledger, heartbeat).

Sealed v0.9.3 DDL (E §3.2), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.3/sql/0002_platform.sql`` and must not be edited.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0002"
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0002_platform.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0002_platform has no reviewed downgrade script; this migration is forward-only"
    )
