"""0016_reference_location_codes_us: US state and territory location codes (partial reference seed).

Additive migration owned by the implementation (not part of the sealed v0.9.3 package).
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0016"
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0016_reference_location_codes_us.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0016_reference_location_codes_us has no reviewed downgrade script; this migration is forward-only"
    )
