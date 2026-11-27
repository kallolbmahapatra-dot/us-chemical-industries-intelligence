"""Synthetic SEC bulk ``submissions.zip`` archives for tests.

Every CIK (``00099910xx`` range), name, ticker and filing below is **synthetic**: nothing was
downloaded from SEC. The builder reproduces only the *shape* of the census ZIP that ADR-0006 and
assumption A-24 describe: one ``CIK##########.json`` main entry per filer (the submissions JSON,
top-level keys in the order SEC serves them) and ``CIK##########-submissions-NNN.json`` page
entries. Helpers can add unsafe, unexpected, duplicate, encrypted-flagged, over-compressed and
corrupt entries for the G §3.6 safety tests.
"""

from __future__ import annotations

import io
import json
import struct
import warnings
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from tests.fakes.catalogue import FilingSpec, submissions_payload

SYNTHETIC_ZIP_DATE = (2026, 11, 25, 3, 0, 0)


def sec_ordered(payload: dict[str, Any], *, cik_without_zeros: bool = False) -> dict[str, Any]:
    """The submissions keys in SEC's order (``cik, entityType, sic, sicDescription, ... name``)."""
    order = (
        "cik",
        "entityType",
        "sic",
        "sicDescription",
        "name",
        "tickers",
        "exchanges",
        "category",
        "fiscalYearEnd",
        "stateOfIncorporation",
        "stateOfIncorporationDescription",
        "addresses",
        "formerNames",
        "filings",
    )
    out = {key: payload[key] for key in order if key in payload}
    out.update({k: v for k, v in payload.items() if k not in out})
    if cik_without_zeros:
        out["cik"] = str(int(out["cik"]))
    return out


def main_entry_bytes(cik: str, **kwargs: Any) -> bytes:
    zeros = bool(kwargs.pop("cik_without_zeros", False))
    description = kwargs.pop("state_description", None)
    payload = submissions_payload(cik, **kwargs)
    if description is not None:
        payload["stateOfIncorporationDescription"] = description
    return json.dumps(sec_ordered(payload, cik_without_zeros=zeros)).encode("utf-8")


@dataclass
class BulkZipBuilder:
    """Collects entries in order (duplicates allowed) and writes a ZIP."""

    entries: list[tuple[zipfile.ZipInfo, bytes]] = field(default_factory=list)
    flag_patches: list[tuple[str, int]] = field(default_factory=list)

    def raw(
        self,
        name: str,
        data: bytes,
        *,
        compress_type: int = zipfile.ZIP_DEFLATED,
    ) -> BulkZipBuilder:
        info = zipfile.ZipInfo(name, date_time=SYNTHETIC_ZIP_DATE)
        info.compress_type = compress_type
        self.entries.append((info, data))
        return self

    def main(self, cik: str, **kwargs: Any) -> BulkZipBuilder:
        compress_type = kwargs.pop("compress_type", zipfile.ZIP_DEFLATED)
        body = main_entry_bytes(cik, **kwargs)
        return self.raw(f"CIK{cik}.json", body, compress_type=compress_type)

    def page(self, cik: str, number: int = 1) -> BulkZipBuilder:
        body = json.dumps({"accessionNumber": [], "filingDate": [], "form": []}).encode()
        return self.raw(f"CIK{cik}-submissions-{number:03d}.json", body)

    def encrypted_flag(self, name: str) -> BulkZipBuilder:
        """Mark an entry as encrypted in the central directory (its data stays plain)."""
        self.flag_patches.append((name, 0x1))
        return self

    def build(self) -> bytes:
        buffer = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # duplicate names are written on purpose
            with zipfile.ZipFile(buffer, "w") as archive:
                for info, data in self.entries:
                    archive.writestr(info, data)
        data = buffer.getvalue()
        for name, flags in self.flag_patches:
            data = _patch_central_flags(data, name, flags)
        return data


def _patch_central_flags(data: bytes, name: str, flags: int) -> bytes:
    out = bytearray(data)
    target = name.encode("utf-8")
    position = out.find(b"PK\x01\x02")
    while position >= 0:
        name_len = struct.unpack_from("<H", out, position + 28)[0]
        extra_len, comment_len = struct.unpack_from("<HH", out, position + 30)
        entry_name = bytes(out[position + 46 : position + 46 + name_len])
        if entry_name == target:
            current = struct.unpack_from("<H", out, position + 8)[0]
            struct.pack_into("<H", out, position + 8, current | flags)
        position = out.find(b"PK\x01\x02", position + 46 + name_len + extra_len + comment_len)
    return bytes(out)


def periodic_filings(year: int = 2026) -> list[FilingSpec]:
    """A synthetic annual and quarterly history filed within the trailing year of 2026-11-23."""
    return [
        FilingSpec("10-K", date(year, 2, 20), date(year - 1, 12, 31)),
        FilingSpec("10-Q", date(year, 5, 1), date(year, 3, 31)),
        FilingSpec("10-Q", date(year, 8, 1), date(year, 6, 30)),
        FilingSpec("10-Q", date(year, 11, 1), date(year, 9, 30)),
        FilingSpec("8-K", date(year, 3, 3), None, ("2.02", "9.01")),
    ]


def scik(n: int) -> str:
    """A synthetic CIK in the 00099910xx range."""
    return f"{9991000 + n:010d}"


def _row(
    name: str,
    sic: str | None,
    description: str | None,
    *,
    periodic: bool = True,
    **kwargs: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = {"name": name, "sic": sic, "sic_description": description}
    if periodic:
        row["filings"] = periodic_filings()
    else:
        row.update(tickers=(), exchanges=())
    row.update(kwargs)
    return row


def standard_census(extra: Sequence[tuple[str, dict[str, Any]]] = ()) -> BulkZipBuilder:
    """A small mixed census: core, adjacent, review, hard-excluded, outside and no-SIC filers."""
    builder = BulkZipBuilder()
    rows: list[tuple[str, dict[str, Any]]] = [
        (scik(1), _row("Synthetic Resins Inc", "2821", "Plastic Materials, Synth Resins")),
        (
            scik(2),
            _row(
                "Synthetic Coatings Corp",
                "2851",
                "Paints, Varnishes, Lacquers, Enamels & Allied Prods",
                tickers=("SYCO", "SYCP"),
                exchanges=("NYSE", "NYSE"),
            ),
        ),
        (scik(3), _row("Synthetic Generic Chemicals Co", "2800", "Chemicals & Allied Products")),
        (scik(4), _row("Synthetic Pharma Holdings", "2834", "Pharmaceutical Preparations")),
        (scik(5), _row("Synthetic Bank Corp", "6022", "State Commercial Banks")),
        (
            scik(6),
            _row("Synthetic Individual Filer", None, None, entity_type="other", periodic=False),
        ),
        (
            scik(7),
            _row(
                "Synthetic Agrochem NV",
                "2870",
                "Agricultural Chemicals",
                state_of_incorporation="P7",
                state_description="Netherlands",
                business_state="P7",
                business_foreign=1,
            ),
        ),
        (
            scik(8),
            _row(
                "Synthetic Shell Chemicals Trust",
                "2860",
                "Industrial Organic Chemicals",
                entity_type="other",
                periodic=False,
            ),
        ),
        (scik(9), _row("Synthetic Cosmetics Inc", "2844", "Perfumes, Cosmetics & Other Toilet")),
        (
            scik(10),
            _row(
                "Synthetic Gases Co",
                "2810",
                "Industrial Inorganic Chemicals",
                tickers=("SYGA",),
                exchanges=(),
            ),
        ),
    ]
    rows.extend(extra)
    for cik, kwargs in rows:
        builder.main(cik, **kwargs)
    builder.page(scik(1), 1)
    return builder


__all__ = [
    "SYNTHETIC_ZIP_DATE",
    "BulkZipBuilder",
    "main_entry_bytes",
    "periodic_filings",
    "scik",
    "sec_ordered",
    "standard_census",
]
