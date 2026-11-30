"""0015_backend_runtime_additions: anonymous-session acceptance, dense units and index-generation identity (ADR-0017).

Additive migration owned by the implementation (not part of the sealed v0.9.3 package).
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0015"
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0015_backend_runtime_additions.sql"))


def downgrade() -> None:
    """Development only; never run against a database that holds data."""
    execute_script(op.get_bind(), migration_sql("0015_backend_runtime_additions.down.sql"))
