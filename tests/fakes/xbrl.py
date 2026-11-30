"""Synthetic Company Facts documents and SEC envelopes for ``cii.xbrl`` and catalogue tests.

Everything here is synthetic: CIKs, accessions and values are invented; no SEC data is used.
Numbers are kept as ``Decimal`` or as JSON text so that no value passes through a float.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from cii.contracts.ids import canonical_json, cik_int, sha256_hex
from cii.contracts.sec_payloads import CompanyFactsDoc, SecDownload, SecJson

RETRIEVED_AT = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


@dataclass
class FactItem:
    taxonomy: str
    tag: str
    unit: str
    end: date
    val: Decimal | int | str
    accn: str
    filed: date
    form: str = "10-K"
    start: date | None = None
    fy: int | None = None
    fp: str | None = None
    frame: str | None = None

    def as_json(self) -> dict[str, Any]:
        item: dict[str, Any] = {
            "end": self.end.isoformat(),
            "val": self.val if isinstance(self.val, int) else Decimal(str(self.val)),
            "accn": self.accn,
            "form": self.form,
            "filed": self.filed.isoformat(),
        }
        if self.start is not None:
            item["start"] = self.start.isoformat()
        if self.fy is not None:
            item["fy"] = self.fy
        if self.fp is not None:
            item["fp"] = self.fp
        if self.frame is not None:
            item["frame"] = self.frame
        return item


@dataclass
class CompanyFactsBuilder:
    cik: str
    entity_name: str = "Synthetic Chemical Co"
    items: list[FactItem] = field(default_factory=list)

    def add(self, *items: FactItem) -> CompanyFactsBuilder:
        self.items.extend(items)
        return self

    def payload(self) -> dict[str, Any]:
        facts: dict[str, dict[str, Any]] = {}
        for item in self.items:
            concept = facts.setdefault(item.taxonomy, {}).setdefault(
                item.tag, {"label": item.tag, "description": None, "units": {}}
            )
            concept["units"].setdefault(item.unit, []).append(item.as_json())
        return {"cik": int(cik_int(self.cik)), "entityName": self.entity_name, "facts": facts}

    def json_text(self) -> str:
        """JSON text with every Decimal written as an exact JSON number."""
        return _dumps_decimal(self.payload())

    def doc(self) -> CompanyFactsDoc:
        return CompanyFactsDoc.model_validate(self.payload())


_DECIMAL_MARK = "__decimal__"
_DECIMAL_TOKEN = re.compile('"' + _DECIMAL_MARK + r'([-0-9.Ee+]+)"')


def _dumps_decimal(obj: Any) -> str:
    """``json.dumps`` that writes each ``Decimal`` as the exact JSON number of its text."""

    def encode(value: Any) -> Any:
        if isinstance(value, Decimal):
            return f"{_DECIMAL_MARK}{value}"
        if isinstance(value, dict):
            return {k: encode(v) for k, v in value.items()}
        if isinstance(value, list):
            return [encode(v) for v in value]
        return value

    return _DECIMAL_TOKEN.sub(r"\1", json.dumps(encode(obj)))


def sec_download(url: str, payload: Any, *, staging_dir: Path | None = None) -> SecDownload:
    body = canonical_json(payload).encode("utf-8")
    return SecDownload(
        url=url,
        http_status=200,
        retrieved_at=RETRIEVED_AT,
        etag=None,
        last_modified=None,
        content_type="application/json",
        byte_size=len(body),
        sha256=sha256_hex(body),
        staging_path=(staging_dir or Path("/nonexistent")) / sha256_hex(body),
    )


def companyfacts_json(
    doc: CompanyFactsDoc, *, snapshot_artifact_id: UUID | None
) -> SecJson[CompanyFactsDoc]:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{doc.cik}.json"
    return SecJson[CompanyFactsDoc](
        download=sec_download(url, doc.model_dump(mode="json")),
        from_cache=False,
        snapshot_artifact_id=snapshot_artifact_id,
        parsed=doc,
    )


__all__ = ["RETRIEVED_AT", "CompanyFactsBuilder", "FactItem", "companyfacts_json", "sec_download"]
