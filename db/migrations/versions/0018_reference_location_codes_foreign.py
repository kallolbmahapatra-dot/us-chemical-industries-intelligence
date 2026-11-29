"""0018_reference_location_codes_foreign: Canadian and foreign EDGAR location codes (completes 0016).

Additive migration owned by the implementation (not part of the sealed v0.9.3 package). With only the
US codes of 0016, a foreign-incorporated issuer (Linde plc: L2, Ireland) resolved to ``us_domiciled =
NULL`` and was reported as "domicile not determined" instead of foreign-domiciled (spec §3.3).
"""

from __future__ import annotations

from alembic import op

from cii.platform.migrations import execute_script, migration_sql

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    execute_script(op.get_bind(), migration_sql("0018_reference_location_codes_foreign.sql"))


def downgrade() -> None:
    """Forward-only."""
    raise NotImplementedError(
        "0018_reference_location_codes_foreign has no reviewed downgrade script; this migration is forward-only"
    )
