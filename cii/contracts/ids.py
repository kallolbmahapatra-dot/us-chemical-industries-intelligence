"""Canonical identifier types (F §4.1; conventions §2).

The regular expressions are copied verbatim from F §4.1. They are normative and must not be
redefined in any other module.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import StringConstraints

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

__all__ = [
    "CIK",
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
]
