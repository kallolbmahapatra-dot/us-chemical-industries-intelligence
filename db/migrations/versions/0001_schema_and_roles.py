"""0001_schema_and_roles: schema.

Sealed v0.9.3 DDL (E §3.1), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.3/sql/0001_schema_and_roles.sql`` and must not be edited.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0001_schema_and_roles.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0001_schema_and_roles has no reviewed downgrade script; this migration is forward-only"
    )
