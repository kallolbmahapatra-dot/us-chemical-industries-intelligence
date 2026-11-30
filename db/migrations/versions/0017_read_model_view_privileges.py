"""0017_read_model_view_privileges: caller-rights read-model views and their SELECT grants.

Additive migration owned by the implementation (not part of the sealed v0.9.3 package).
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0017_read_model_view_privileges.sql"))


def downgrade() -> None:
    """Development only."""
    execute_script(op.get_bind(), migration_sql("0017_read_model_view_privileges.down.sql"))
