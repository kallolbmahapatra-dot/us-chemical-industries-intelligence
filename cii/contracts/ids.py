"""Canonical identifier types and deterministic identifiers (F §4.1; conventions §2).

The regular expressions are copied verbatim from F §4.1. They are normative and must not be
redefined in any other module.

The helper functions implement conventions §2.2 exactly: every deterministic identifier is a
UUID version 5 in the fixed namespace ``NS_CII``, so rebuilding the database from manifests
reproduces identical identifiers. They are pure: no I/O, no clock, no randomness.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any
from uuid import UUID, uuid5

from pydantic import BaseModel, StringConstraints

from cii.contracts.base import JsonScalar

CIK = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}$")]
Accession = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
SIC = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]
Ticker = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9.\-]{1,12}$")]
DocumentName = Annotated[
    str, StringConstraints(pattern=r"^(xsl[A-Za-z0-9]+/)?[A-Za-z0-9][A-Za-z0-9._\-]{0,199}$")
]
IndexId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]+$")]
EvidenceLabel = Annotated[str, StringConstraints(pattern=r"^E[0-9]{1,3}$")]
SecUrl = Annotated[str, StringConstraints(pattern=r"^https://(www|data)\.sec\.gov/")]
ArchiveUrl = Annotated[str, StringConstraints(pattern=r"^https://www\.sec\.gov/Archives/edgar/data/")]
StorageUri = Annotated[
    str,
    StringConstraints(
        pattern=r"^(s3|local)://[^/]+/blobs/sha256/[0-9a-f]{2}/[0-9a-f]{64}(\.gz)?$"
    ),
]

# Compiled forms of the conventions §2.1 regexes, for code that validates plain strings. The
# helpers below use ``fullmatch`` because ``$`` also matches before a trailing newline.
CIK_RE = re.compile(r"^[0-9]{10}$")
ACCESSION_RE = re.compile(r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_CIK_DIGITS_RE = re.compile(r"[0-9]{1,10}")
_INVALID_CIK = "a CIK must be a string of 1-10 digits or a positive integer"

# Fixed CII namespace for deterministic UUID v5 identifiers (conventions §2.2). Never changes.
NS_CII = UUID("6f1c1a52-3c0e-5b7e-9a51-0c11c2e0a000")


# --- SEC identifier normalizers (conventions §2.1) ------------------------------------------------


def cik10(value: str | int) -> str:
    """Normalize a CIK to ``cik10``: the 10-digit zero-padded string (conventions §2.1).

    Accepts a positive ``int`` (Company Facts returns the CIK as an integer) or a string of
    1-10 ASCII digits (surrounding whitespace ignored). Zero, negative numbers, booleans and
    anything else raise ``ValueError``.
    """
    text: str | None = None
    if isinstance(value, str):
        text = value.strip()
    elif isinstance(value, int) and not isinstance(value, bool):
        text = str(value)
    if text is None or not _CIK_DIGITS_RE.fullmatch(text) or int(text) == 0:
        raise ValueError(_INVALID_CIK)
    return text.zfill(10)


def cik_int(cik: str) -> int:
    """``cik_int`` of a ``cik10``: the integer without leading zeros used in Archive URLs."""
    return int(_require_cik10(cik))


def accession_nodash(accession: str) -> str:
    """``accession_nodash``: the 18 digits used only in Archive directory URLs."""
    return _require_accession(accession).replace("-", "")


def _require_cik10(cik: str) -> str:
    if not isinstance(cik, str) or not CIK_RE.fullmatch(cik) or int(cik) == 0:
        raise ValueError("cik10 must be a 10-digit zero-padded string that is not all zeros")
    return cik


def _require_accession(accession: str) -> str:
    if not isinstance(accession, str) or not ACCESSION_RE.fullmatch(accession):
        raise ValueError("accession must match NNNNNNNNNN-YY-NNNNNN")
    return accession


def _require_sha256(value: str, name: str) -> str:
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        raise ValueError(f"{name} must be 64 lower-case hexadecimal characters")
    return value


def _text(value: object) -> str:
    """The string a value contributes to an identifier name: enum values, not enum reprs."""
    if isinstance(value, Enum):
        return str(value.value)
    return str(value)


# --- Canonical JSON and hashes (conventions §2.2) -------------------------------------------------


def _canonical(obj: Any) -> Any:
    # bool before int (bool is an int); Enum before str (StrEnum is a str); datetime before date.
    if obj is None or isinstance(obj, bool):
        return obj
    if isinstance(obj, Enum):
        return _canonical(obj.value)
    if isinstance(obj, str | int):
        return obj
    if isinstance(obj, float):
        return obj  # ``allow_nan=False`` below rejects NaN and the infinities
    if isinstance(obj, Decimal):
        if not obj.is_finite():
            raise ValueError("canonical_json does not encode a non-finite Decimal")
        return str(obj)
    if isinstance(obj, datetime | date):
        return obj.isoformat()
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, BaseModel):
        return _canonical(obj.model_dump(mode="python"))
    if isinstance(obj, Mapping):
        out: dict[str, Any] = {}
        for key, value in obj.items():
            name = key if isinstance(key, str) and not isinstance(key, Enum) else _canonical(key)
            if not isinstance(name, str):
                raise TypeError("canonical_json object keys must be strings, enums or UUIDs")
            if name in out:
                raise ValueError(f"canonical_json: duplicate object key {name!r}")
            out[name] = _canonical(value)
        return out
    if isinstance(obj, list | tuple):
        return [_canonical(item) for item in obj]
    raise TypeError(f"canonical_json cannot encode {type(obj).__name__}")


def canonical_json(obj: Any) -> str:
    """Canonical JSON text (conventions §2.2).

    Keys sorted, no insignificant whitespace, non-ASCII characters written as themselves (the
    text is meant to be encoded as UTF-8), ``Decimal`` as its string form, dates and datetimes
    as ISO-8601, UUIDs as strings, enums as their values, contract models as their fields.
    Sets, bytes and non-finite numbers are rejected rather than guessed at.
    """
    return json.dumps(
        _canonical(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def sha256_hex(data: bytes | str) -> str:
    """Lower-case hexadecimal SHA-256; text is hashed as its UTF-8 encoding."""
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def dims_hash(dimensions: Mapping[str, str] | None = None) -> str:
    """``dims_hash = sha256(canonical_json(dimensions))``; for no dimensions ``sha256("{}")``."""
    return sha256_hex(canonical_json(dict(dimensions or {})))


def calc_key(
    *,
    metric_id: str,
    formula_version: str,
    engine_version: str,
    selection_policy: str,
    inputs: Sequence[tuple[str, UUID | str | None]],
    params: Mapping[str, str] | None = None,
) -> str:
    """``calc_key`` (conventions §2.2): SHA-256 of the canonical JSON of what determines a value.

    ``inputs`` are the metric's inputs in definition order, each ``(role, fact_id)`` for a
    concept-group input or ``(role, input calc_key)`` for a metric input. A missing input (no
    selected fact) is passed as ``None`` so that "not computable" results also have a stable key.
    """
    return sha256_hex(
        canonical_json(
            {
                "metric_id": metric_id,
                "formula_version": formula_version,
                "engine_version": engine_version,
                "selection_policy": selection_policy,
                "inputs": [[role, ref] for role, ref in inputs],
                "params": dict(params or {}),
            }
        )
    )


# --- Deterministic identifiers (conventions §2.2) -------------------------------------------------


def issuer_id_for(cik10: str) -> UUID:
    """``issuer_id = uuid5(NS_CII, "issuer:" + cik10)``."""
    return uuid5(NS_CII, "issuer:" + _require_cik10(cik10))


def filing_id_for(accession: str) -> UUID:
    """``filing_id = uuid5(NS_CII, "filing:" + accession)``."""
    return uuid5(NS_CII, "filing:" + _require_accession(accession))


def original_artifact_id(sec_source_url: str, sha256: str) -> UUID:
    """Original and snapshot artifacts: ``uuid5(NS_CII, "artifact:orig:" + url + ":" + sha256)``."""
    return uuid5(NS_CII, f"artifact:orig:{sec_source_url}:{_require_sha256(sha256, 'sha256')}")


def derived_artifact_id(
    derived_from_artifact_id: UUID,
    artifact_type: str,
    producer_name: str,
    producer_version: str,
    producer_config_hash: str,
) -> UUID:
    """Derived artifact with a parent.

    ``uuid5(NS_CII, "artifact:derived:" + derived_from_artifact_id + ":" + artifact_type + ":"
    + producer_name + "@" + producer_version + ":" + producer_config_hash)``.
    """
    config_hash = _require_sha256(producer_config_hash, "producer_config_hash")
    return uuid5(
        NS_CII,
        f"artifact:derived:{derived_from_artifact_id}:{_text(artifact_type)}:"
        f"{producer_name}@{producer_version}:{config_hash}",
    )


def parentless_derived_artifact_id(artifact_type: str, sha256: str) -> UUID:
    """Derived artifact without a parent (corpus manifest, evidence pack, evaluation results).

    ``uuid5(NS_CII, "artifact:derived:none:" + artifact_type + ":" + sha256)``.
    """
    return uuid5(
        NS_CII, f"artifact:derived:none:{_text(artifact_type)}:{_require_sha256(sha256, 'sha256')}"
    )


def section_id_for(normalized_artifact_id: UUID, ordinal: int) -> UUID:
    """``section_id = uuid5(NS_CII, "section:" + normalized_artifact_id + ":" + ordinal)``."""
    return uuid5(NS_CII, f"section:{normalized_artifact_id}:{_require_offset(ordinal, 'ordinal')}")


def chunk_id_for(
    normalized_artifact_id: UUID, chunker_id: str, char_start: int, char_end: int
) -> UUID:
    """``chunk_id`` (= Qdrant ``point_id``).

    ``uuid5(NS_CII, "chunk:" + normalized_artifact_id + ":" + chunker_id + ":" + char_start + ":"
    + char_end)``.
    """
    start = _require_offset(char_start, "char_start")
    end = _require_offset(char_end, "char_end")
    return uuid5(NS_CII, f"chunk:{normalized_artifact_id}:{chunker_id}:{start}:{end}")


def dense_unit_id_for(chunk_id: UUID, planner_version: str, ordinal: int) -> UUID:
    """PROPOSED (ADR-0017 D-02; D06 gates open): dense-unit identity.

    ``uuid5(NS_CII, f"dense_unit:{chunk_id}:{planner_version}:{ordinal}")``.
    """
    return uuid5(
        NS_CII, f"dense_unit:{chunk_id}:{planner_version}:{_require_offset(ordinal, 'ordinal')}"
    )


def fact_id_for(
    cik10: str,
    taxonomy: str,
    tag: str,
    unit: str,
    period_start: date | None,
    period_end: date,
    accession: str,
    dims_hash: str,
) -> UUID:
    """``fact_id`` (conventions §2.2).

    ``uuid5(NS_CII, "fact:" + cik10 + "|" + taxonomy + "|" + tag + "|" + unit + "|"
    + (period_start or "") + "|" + period_end + "|" + accession + "|" + dims_hash)``; dates are
    ISO-8601 (``YYYY-MM-DD``).
    """
    parts = [
        _require_cik10(cik10),
        taxonomy,
        tag,
        unit,
        _iso_date(period_start, "period_start") if period_start is not None else "",
        _iso_date(period_end, "period_end"),
        _require_accession(accession),
        _require_sha256(dims_hash, "dims_hash"),
    ]
    return uuid5(NS_CII, "fact:" + "|".join(parts))


def _require_offset(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _iso_date(value: date, name: str) -> str:
    # A datetime is a date, but its isoformat() carries a time and would change the identifier.
    if type(value) is not date:
        raise ValueError(f"{name} must be a date (not a datetime)")
    return value.isoformat()


__all__ = [
    "ACCESSION_RE",
    "CIK",
    "CIK_RE",
    "NS_CII",
    "SHA256_RE",
    "SIC",
    "Accession",
    "ArchiveUrl",
    "DocumentName",
    "EvidenceLabel",
    "IndexId",
    "JsonScalar",
    "SecUrl",
    "Sha256",
    "StorageUri",
    "Ticker",
    "accession_nodash",
    "calc_key",
    "canonical_json",
    "chunk_id_for",
    "cik10",
    "cik_int",
    "dense_unit_id_for",
    "derived_artifact_id",
    "dims_hash",
    "fact_id_for",
    "filing_id_for",
    "issuer_id_for",
    "original_artifact_id",
    "parentless_derived_artifact_id",
    "section_id_for",
    "sha256_hex",
]
