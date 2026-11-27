"""Build a SYNTHETIC bulk ``submissions.zip`` and run the offline census CLI over it.

Usage::

    python tools/synthetic_bulk_census.py OUT_DIR

Writes ``OUT_DIR/synthetic_submissions.zip`` and the eight catalogue outputs of
``python -m cii.cli.discovery census-file ... --label synthetic_test_data`` into ``OUT_DIR``.

Everything is synthetic: the CIKs (``00099910xx``), names, tickers and filings are invented by
``tests/fakes/bulk_zip.py``; nothing is downloaded and no SEC request is possible (the offline
census builds its SEC client with egress refused). The archive deliberately contains one
identical duplicate entry, one invalid JSON record and page entries, so the outputs show the
accounting of those cases; the run status is therefore ``partial``. These files demonstrate the
mechanics of the census and prove nothing about the real SEC universe.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from cii.cli.discovery import main as discovery_cli
from tests.fakes.bulk_zip import periodic_filings, scik, standard_census


def build(path: Path) -> None:
    builder = standard_census(
        extra=[
            (
                scik(11),
                {
                    "name": "Synthetic Adhesives Inc",
                    "sic": "2891",
                    "sic_description": "Adhesives & Sealants",
                    "filings": periodic_filings(),
                    "former_names": [
                        {
                            "name": "Synthetic Glue Co",
                            "from": "2004-01-01T00:00:00.000Z",
                            "to": "2019-06-30T00:00:00.000Z",
                        }
                    ],
                },
            ),
            (
                scik(12),
                {
                    "name": "Synthetic Detergents Corp",
                    "sic": "2840",
                    "sic_description": "Soap, Detergents, Cleang Preparations, Perfumes, Cosmetics",
                    "filings": periodic_filings(),
                },
            ),
            (
                scik(13),
                {
                    "name": "Synthetic Biologics Inc",
                    "sic": "2836",
                    "sic_description": "Biological Products (No Diagnostic Substances)",
                    "filings": periodic_filings(),
                },
            ),
        ]
    )
    # An identical duplicate of scik(10)'s entry (same bytes, so same CRC-32 and size).
    duplicate_name, duplicate_bytes = builder.entries[9][0].filename, builder.entries[9][1]
    builder.raw(duplicate_name, duplicate_bytes)
    builder.raw(f"CIK{scik(14)}.json", b'{"cik": "0009991014", "sic": "2821", ')  # invalid JSON
    builder.page(scik(2), 1).page(scik(2), 2)
    path.write_bytes(builder.build())


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    archive = out / "synthetic_submissions.zip"
    build(archive)
    return discovery_cli(
        ["census-file", str(archive), "--out", str(out), "--label", "synthetic_test_data"]
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
