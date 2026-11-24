"""Base model and canonical identifiers (F §4.1, conventions §2)."""

from __future__ import annotations

import re
from typing import Annotated
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, StringConstraints


class ContractModel(BaseModel):
    """Base of every cross-module data shape: immutable, closed, whitespace-stripped (F §4.1)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


CIK = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}$")]
Accession = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
SIC = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]
Ticker = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9.\-]{1,12}$")]
DocumentName = Annotated[str, StringConstraints(pattern=r"^(xsl[A-Za-z0-9]+/)?[A-Za-z0-9][A-Za-z0-9._\-]{0,199}$")]
IndexId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]+$")]
EvidenceLabel = Annotated[str, StringConstraints(pattern=r"^E[0-9]{1,3}$")]
SecUrl = Annotated[str, StringConstraints(pattern=r"^https://(www|data)\.sec\.gov/")]
ArchiveUrl = Annotated[str, StringConstraints(pattern=r"^https://www\.sec\.gov/Archives/edgar/data/")]
JsonScalar = str | int | float | bool | None

CIK_RE = re.compile(r"^[0-9]{10}$")
ACCESSION_RE = re.compile(r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")

# Fixed CII namespace for deterministic UUID v5 identifiers (conventions §2.2). Never changes.
NS_CII = UUID("6f1c1a52-3c0e-5b7e-9a51-0c11c2e0a000")


def issuer_id_for(cik10: str) -> UUID:
    """`issuer_id = uuid5(NS_CII, "issuer:" + cik10)` (conventions §2.2)."""
    if not CIK_RE.match(cik10):
        raise ValueError("cik10 must be a 10-digit zero-padded string")
    return uuid5(NS_CII, "issuer:" + cik10)


def filing_id_for(accession: str) -> UUID:
    """`filing_id = uuid5(NS_CII, "filing:" + accession)` (conventions §2.2)."""
    if not ACCESSION_RE.match(accession):
        raise ValueError("accession must match NNNNNNNNNN-YY-NNNNNN")
    return uuid5(NS_CII, "filing:" + accession)
