"""0006_documents: chunker configs, document sections and chunks.

Sealed v0.9.3 DDL (E §3.6), executed verbatim; the file is a byte-identical copy of
``architecture-design/v0.9.3/sql/0006_documents.sql`` and must not be edited.
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0006"
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0006_documents.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0006_documents has no reviewed downgrade script; this migration is forward-only"
    )
