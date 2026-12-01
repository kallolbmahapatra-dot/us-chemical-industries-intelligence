"""0019_visitor_retention_protection: the session-protection check of the visitor-history retention job.

Additive migration owned by the implementation (not part of the sealed v0.9.3 package). ADR-0020.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0019_visitor_retention_protection.sql"))


def downgrade() -> None:
    """Development only."""
    execute_script(op.get_bind(), migration_sql("0019_visitor_retention_protection.down.sql"))
