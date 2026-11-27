"""The US seed of ``cii.ref_edgar_location_code`` for in-memory catalogue repositories (G §4.6).

PostgreSQL gets the seed from migration ``0016_reference_location_codes_us.sql`` (50 states, DC and
five territories). An ``InMemoryCatalogueRepository`` has no migrations, so without this loader
every incorporation code would be unknown and an offline census would report no US issuer. The
loader reads the **same file** (one source of truth) with a strict pattern; it never contacts a
network and returns an empty tuple when the file is absent. Foreign EDGAR codes are not part of
the seed (owner action, see the migration header), so foreign issuers stay ``us_domiciled = None``.
"""

from __future__ import annotations

import re
from pathlib import Path

from cii.catalogue.models import LocationCode

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SEED_MIGRATION = (
    REPOSITORY_ROOT / "db" / "migrations" / "sql" / "0016_reference_location_codes_us.sql"
)
_ROW = re.compile(
    r"\(\s*'([A-Z0-9]{2})'\s*,\s*'([^']{1,80})'\s*,\s*'([A-Z]{2})'\s*,\s*(true|false)\s*,"
    r"\s*(true|false)\s*\)"
)


def load_seed_location_codes(path: Path | None = None) -> tuple[LocationCode, ...]:
    source = path or SEED_MIGRATION
    text: str | None = None
    try:
        text = source.read_text(encoding="utf-8")
    except OSError:
        text = None
    if text is None:
        return ()
    return tuple(
        LocationCode(
            code=match.group(1),
            name=match.group(2),
            iso_country=match.group(3),
            is_us_state_or_dc=match.group(4) == "true",
            is_us_territory=match.group(5) == "true",
        )
        for match in _ROW.finditer(text)
    )


__all__ = ["SEED_MIGRATION", "load_seed_location_codes"]
