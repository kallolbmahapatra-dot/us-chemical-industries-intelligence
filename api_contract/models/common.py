"""Shared building blocks of the CII API v1 contract (``docs/api/cii-api-v1.yaml``).

Every type here is a *wire* model: it describes JSON exchanged between the Streamlit UI and the CII backend.
Pydantic is used so the UI rejects a malformed response in one place (the API client) instead of failing deep
inside a page. Two base classes encode the compatibility policy:

* ``ApiModel`` — responses. Unknown fields are ignored so the backend can add fields without breaking an
  older UI (tolerant reader); every declared field is validated strictly.
* ``RequestModel`` — requests. Unknown fields are forbidden, so a typo cannot silently drop a filter.

Money and ratios travel as **decimal strings** (never floats) so the UI cannot introduce rounding drift; the UI
only formats them. The UI never computes a financial value (see ``docs/api/cii-api-v1.yaml``, info).

Identifier patterns are copied from ``cii/contracts/ids.py`` (F §4.1) so both sides validate the same shapes;
``app`` deliberately does not import ``cii`` (the UI/backend boundary is the HTTP API).
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

CIK = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}$")]
Accession = Annotated[str, StringConstraints(pattern=r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
SIC = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]
EvidenceLabel = Annotated[str, StringConstraints(pattern=r"^E[0-9]{1,3}$")]
# A decimal value serialized as a string, e.g. "1234500000" or "0.2431". Never a JSON float.
DecimalStr = Annotated[str, StringConstraints(pattern=r"^-?[0-9]+(\.[0-9]+)?$", max_length=40)]
# Opaque server identifiers (query, session, request ids): bounded, URL-safe.
OpaqueId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_\-]{8,64}$")]


class ApiModel(BaseModel):
    """Base of every response model: immutable, validated, tolerant of additional backend fields."""

    model_config = ConfigDict(frozen=True, extra="ignore", str_strip_whitespace=True)


class RequestModel(BaseModel):
    """Base of every request body / query model: immutable and strict."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


class Provenance(StrEnum):
    """Where the numbers in a response came from. The UI labels every page with this (never hides it)."""

    LIVE = "live"  # computed from the system of record at ``generated_at``
    CACHED = "cached"  # served from a server-side cache; ``as_of`` says how old the data is
    DEMO_FIXTURE = "demo_fixture"  # synthetic development data; never real filings


class Availability(StrEnum):
    """Whether a single value is known. ``unavailable`` is shown as such, never as zero."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class RateLimit(ApiModel):
    limit: int = Field(ge=0, description="Requests allowed per window.")
    remaining: int = Field(ge=0)
    resets_at: datetime = Field(description="When the window resets (UTC).")


class ResponseMeta(ApiModel):
    api_version: str = Field(description="Contract version served, e.g. '1.0.0'.")
    request_id: OpaqueId = Field(description="Correlation id quoted in support requests; never a secret.")
    provenance: Provenance
    generated_at: datetime = Field(description="When the server produced this response (UTC).")
    as_of: datetime | None = Field(
        default=None, description="Snapshot time of the underlying data; absent when not applicable."
    )
    notice: str | None = Field(
        default=None,
        max_length=300,
        description="Human-readable provenance notice, e.g. why the data is synthetic.",
    )
    rate_limit: RateLimit | None = None


class Envelope(ApiModel):
    """Every successful response is ``{"meta": ..., "data": ...}``; subclasses declare ``data``."""

    meta: ResponseMeta


class ErrorBody(ApiModel):
    """Error detail. ``code`` is an open vocabulary; unknown codes are shown with their ``message``."""

    code: str = Field(max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")
    message: str = Field(max_length=300, description="Safe to show verbatim. Never contains secrets.")
    retryable: bool = False
    retry_after_seconds: int | None = Field(default=None, ge=0, le=86_400)
    request_id: OpaqueId | None = None
    details: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class ErrorEnvelope(ApiModel):
    error: ErrorBody


class Page(ApiModel):
    """Cursor pagination fields shared by list responses."""

    total: int | None = Field(default=None, ge=0, description="Total matches when cheap to compute.")
    next_cursor: str | None = Field(default=None, max_length=200)


class FormCode(StrEnum):
    """SEC form types in scope for the research corpus (10-K, 10-Q and selected 8-K; amendments as /A)."""

    F_10K = "10-K"
    F_10K_A = "10-K/A"
    F_10Q = "10-Q"
    F_10Q_A = "10-Q/A"
    F_8K = "8-K"
    F_8K_A = "8-K/A"


class PeriodRef(ApiModel):
    """A reporting period. Instants (balance sheet) have ``start`` None."""

    start: date | None = None
    end: date
    fiscal_year: int | None = Field(default=None, ge=1990, le=2100)
    fiscal_period: Literal["FY", "Q1", "Q2", "Q3", "Q4", "H1", "H2"] | None = None
    label: str = Field(max_length=40, description="Display label such as 'FY2025' or 'Q3 2026'.")


class DataWarning(ApiModel):
    """A user-facing data warning from the warning catalogue (J §6). ``message`` is final display text."""

    code: str = Field(max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")
    message: str = Field(max_length=400)
    severity: Literal["info", "caution", "critical"] = "caution"
    cik: CIK | None = None


class Measure(ApiModel):
    """An integer KPI that may be unknown. ``value`` is None exactly when ``availability`` is unavailable."""

    value: int | None = Field(default=None, ge=0)
    availability: Availability = Availability.AVAILABLE
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("reason")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v or None


def unavailable(reason: str) -> Measure:
    return Measure(value=None, availability=Availability.UNAVAILABLE, reason=reason)


def available(value: int) -> Measure:
    return Measure(value=value)
