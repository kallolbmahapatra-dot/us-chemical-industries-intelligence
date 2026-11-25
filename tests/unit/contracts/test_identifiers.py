"""CT-02 (N §3): identifier regexes against valid and invalid tables (F §4.1, conventions §2)."""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from cii.contracts import CONTRACT_VERSION
from cii.contracts.ids import (
    CIK,
    SIC,
    Accession,
    ArchiveUrl,
    DocumentName,
    EvidenceLabel,
    IndexId,
    SecUrl,
    Sha256,
    StorageUri,
    Ticker,
)
from cii.contracts.storage import ObjectKey

SHA = "ab" + "0" * 62

CASES = [
    (CIK, ["0000029915", "0001751788"], ["29915", "00000299150", "000002991a", "０００００２９９１５"]),
    (Accession, ["0001193125-15-118890"], ["000119312515118890", "0001193125-15-11889", "1-15-118890"]),
    (Sha256, [SHA], [SHA.upper(), SHA[:-1], SHA + "0"]),
    (SIC, ["2821", "2800"], ["282", "28210", "28a1"]),
    (Ticker, ["DOW", "BRK.B", "A-B"], ["dow", "TOO-LONG-TICKER", ""]),
    (
        DocumentName,
        ["dow-20251231.htm", "xslF345X05/doc4.xml", "R1.htm"],
        ["../etc/passwd", "a/b.htm", "/abs.htm", ".hidden", "x" * 201],
    ),
    (IndexId, ["c2_v1_e1"], ["C2_v1", "c2-v1", ""]),
    (EvidenceLabel, ["E1", "E999"], ["E0000", "e1", "E"]),
    (
        SecUrl,
        ["https://www.sec.gov/x", "https://data.sec.gov/submissions/CIK0000029915.json"],
        ["http://www.sec.gov/", "https://sec.gov/", "https://evil.example/www.sec.gov/"],
    ),
    (
        ArchiveUrl,
        ["https://www.sec.gov/Archives/edgar/data/29915/000119312526352325/"],
        ["https://data.sec.gov/Archives/edgar/data/1/", "https://www.sec.gov/cgi-bin/browse"],
    ),
    (
        StorageUri,
        [f"s3://cii-dev-artifacts/blobs/sha256/ab/{SHA}.gz", f"local://cii-artifacts/blobs/sha256/ab/{SHA}"],
        [f"https://x/blobs/sha256/ab/{SHA}", f"s3://b/blobs/sha256/ab/{SHA}.zip", "s3://b/raw/file.htm"],
    ),
    (
        ObjectKey,
        [f"blobs/sha256/ab/{SHA}", f"blobs/sha256/ab/{SHA}.gz"],
        [f"/blobs/sha256/ab/{SHA}", f"blobs/sha256/ab/{SHA}.bz2", f"blobs/sha256/AB/{SHA}"],
    ),
]


@pytest.mark.parametrize(("annotated", "valid", "invalid"), CASES)
def test_identifier_regexes(annotated: object, valid: list[str], invalid: list[str]) -> None:
    adapter = TypeAdapter(annotated)
    for value in valid:
        assert adapter.validate_python(value) == value
    for value in invalid:
        with pytest.raises(ValidationError):
            adapter.validate_python(value)


def test_contract_version_is_the_additive_minor_over_package_0_9_3() -> None:
    # F §7: 2.0.0 was the package 0.9.3 major; the domain contracts are additive -> minor bump.
    assert CONTRACT_VERSION == "2.1.0"
