"""The US location-code seed for in-memory catalogues (same file as migration 0016)."""

from __future__ import annotations

from pathlib import Path

from cii.catalogue.location_codes import SEED_MIGRATION, load_seed_location_codes


def test_the_seed_has_the_states_dc_and_five_territories() -> None:
    codes = {c.code: c for c in load_seed_location_codes()}
    assert len(codes) == 56
    assert sum(c.is_us_state_or_dc for c in codes.values()) == 51
    assert {c for c, v in codes.items() if v.is_us_territory} == {"PR", "GU", "VI", "AS", "MP"}
    assert codes["DE"].name == "Delaware" and codes["DE"].iso_country == "US"
    assert codes["PR"].iso_country == "PR" and not codes["PR"].is_us_state_or_dc
    assert "P7" not in codes  # foreign EDGAR codes are an owner action, not seeded


def test_the_loader_reads_the_migration_file() -> None:
    assert SEED_MIGRATION.name == "0016_reference_location_codes_us.sql"
    assert SEED_MIGRATION.is_file()


def test_a_missing_file_gives_no_codes(tmp_path: Path) -> None:
    assert load_seed_location_codes(tmp_path / "absent.sql") == ()
