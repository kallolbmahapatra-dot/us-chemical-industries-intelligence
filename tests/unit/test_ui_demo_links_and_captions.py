"""Browser-journey defects D1 and D4 (docs/launch/final-20261126/e2e/README.md): demo data never links to
sec.gov, and a tie in a comparison caption is reported as a tie."""

from __future__ import annotations

import pandas as pd

from app.components.charts import extremes_caption
from app.components.sec_links import (
    is_sec_url,
    is_valid_archive_url,
    outbound_links_enabled,
    set_outbound_links_enabled,
)

DOC = "https://www.sec.gov/Archives/edgar/data/9990001/000999000126000010/syn-20251231.htm"
ACCESSION = "0009990001-26-000010"


def test_outbound_sec_links_are_suppressed_while_demo_data_is_shown() -> None:
    assert outbound_links_enabled()
    assert is_valid_archive_url(DOC, accession=ACCESSION, cik="0009990001")
    assert is_sec_url("https://data.sec.gov/submissions/CIK0009990001.json")
    set_outbound_links_enabled(False)
    assert not is_valid_archive_url(DOC, accession=ACCESSION, cik="0009990001")
    assert not is_sec_url("https://data.sec.gov/submissions/CIK0009990001.json")
    set_outbound_links_enabled(True)
    assert is_valid_archive_url(DOC, accession=ACCESSION, cik="0009990001")


def test_a_tie_is_reported_as_a_tie_and_ranks_name_every_issuer_at_the_extreme() -> None:
    tie = pd.DataFrame({"Issuer": ["A CORP", "B INC"], "Value": [0.25, 0.25]})
    assert extremes_caption("Gross margin", tie, name_col="Issuer", value_col="Value") == (
        "Gross margin: all issuers report the same value. As reported by the backend."
    )
    ranked = pd.DataFrame({"Issuer": ["A CORP", "B INC", "C LLC"], "Value": [9.0, 4.5, 9.0]})
    assert extremes_caption("Total assets", ranked, name_col="Issuer", value_col="Value") == (
        "Total assets: highest A CORP, C LLC, lowest B INC. As reported by the backend."
    )
