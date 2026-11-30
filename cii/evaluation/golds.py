"""Bindings and gold annotations: import, validation, review and freeze (L §4; E §3.11, §3.14).

Workflow (L §4.1), as tooling around reviewed files written by people — never by CII:

1. **Bind** (M5, after the corpus freeze): a reviewed binding file names, per case, the selected
   issuers, the filings the gold is annotated against and the period. ``import_bindings`` stores
   the rows as drafts; ``freeze_bindings`` freezes the complete ``binding_version`` (every core
   case bound).
2. **Annotate** (M6 entry): a reviewed gold file holds the L §4.2 narrative claims (document-level
   spans with verbatim quotes), the L §4.3 financial gold (computed by hand, independent of the
   engine) or the L §4.4 policy gold. ``import_golds`` stores them as drafts against the frozen
   binding of the same case.
3. **Review**: ``review_gold`` records a second person (``reviewer`` must differ from
   ``annotator``). ``freeze_golds`` requires every financial gold reviewed (100 %), at least 20 % of
   narrative golds reviewed, and a gold for every core case (dev and held-out golds are frozen
   together, L §3.4), then freezes the ``gold_version``.

Tamper resistance. The database is the boundary (migration 0014): frozen bindings and golds are
immutable, versions sealed by a freeze accept no writes. The tooling adds what the database cannot
know: a policy gold must state the overlay's ``expected_policy_outcome`` (a held-out policy gold
cannot be edited into agreement with an observed behaviour), gold types must fit the case's
scoring profile, unknown or supplemental case ids are refused, and narrative spans can be checked
against the stored normalized documents (``verify_spans``).

Files are JSON or YAML. Nothing here fabricates a gold: the tests use visibly synthetic fixtures.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any, Final, Literal
from uuid import UUID

import yaml
from pydantic import Field, JsonValue, field_validator, model_validator
from sqlalchemy import text

from cii.contracts.base import ContractModel, VerbatimContractModel
from cii.contracts.enums import ErrorCode, GoldType
from cii.contracts.ids import Accession
from cii.evaluation.dataset import CoreDataset, EvaluationCase
from cii.evaluation.errors import EvaluationError
from cii.evaluation.metrics import CalcGold, GoldSpan
from cii.evaluation.store import eval_transaction
from cii.platform.db import TransactionalDatabase

NARRATIVE_REVIEW_SHARE: Final = Fraction(1, 5)  # L §4.1 step 4: >= 20 % of narrative golds
_GOLD_TYPES_FOR_PROFILE: Final[Mapping[str, frozenset[GoldType]]] = {
    "narrative": frozenset({GoldType.narrative_claims}),
    "industry": frozenset({GoldType.narrative_claims}),
    "comparison": frozenset({GoldType.comparison, GoldType.narrative_claims}),
    "financial_calc": frozenset({GoldType.calculation}),
    "policy": frozenset({GoldType.policy}),
}


class GoldFileError(ValueError):
    """A binding or gold file is invalid; nothing was written."""


def _decimal(value: str, what: str) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError(f"{what} must be a decimal string") from None
    if not number.is_finite():
        raise ValueError(f"{what} must be finite")
    return number


# --- L §4.2 narrative gold --------------------------------------------------------------------


class GoldEvidenceSpan(VerbatimContractModel):
    """A document-level span of the normalized document with its verbatim quote."""

    accession_number: Accession
    document_name: str = Field(min_length=1)
    normalized_artifact_id: UUID
    parser_version: str = Field(min_length=1)
    section_code: str = Field(min_length=1)
    char_start: int = Field(ge=0)
    char_end: int
    quote: str = Field(min_length=1)

    @model_validator(mode="after")
    def _non_empty_range(self) -> GoldEvidenceSpan:
        if self.char_end <= self.char_start:
            raise ValueError("a gold span needs char_start < char_end")
        if not self.quote.strip():
            raise ValueError("a gold span needs a non-blank verbatim quote")
        return self

    def to_metric_span(self) -> GoldSpan:
        return GoldSpan(
            normalized_artifact_id=self.normalized_artifact_id,
            char_start=self.char_start,
            char_end=self.char_end,
            quote=self.quote,
        )


class NarrativeClaim(VerbatimContractModel):
    claim_id: str = Field(min_length=1, max_length=20)
    required: bool
    text: str = Field(min_length=1)
    evidence: list[GoldEvidenceSpan] = Field(min_length=1)


# --- L §4.3 financial gold --------------------------------------------------------------------


class GoldPeriod(ContractModel):
    kind: str = Field(min_length=1)
    period_start: date | None = None
    period_end: date


class StatementLocation(VerbatimContractModel):
    section_code: str = Field(min_length=1)
    quote: str = Field(min_length=1)


class CalculationInput(VerbatimContractModel):
    role: str = Field(min_length=1)
    statement_line_label: str = Field(min_length=1)
    value: str
    unit: str = Field(min_length=1)
    period_start: date | None = None
    period_end: date
    accession_number: Accession
    statement_location: StatementLocation
    xbrl_tag_observed: str | None = None

    @field_validator("value")
    @classmethod
    def _decimal_value(cls, value: str) -> str:
        _decimal(value, "an input value")
        return value


class Tolerance(ContractModel):
    absolute: str

    @field_validator("absolute")
    @classmethod
    def _non_negative(cls, value: str) -> str:
        if _decimal(value, "the tolerance") < 0:
            raise ValueError("the tolerance must not be negative")
        return value


class ExpectedCalculation(VerbatimContractModel):
    metric_id: str = Field(min_length=1)
    expected_status: Literal["ok", "not_computable", "not_meaningful", "conflict"]
    period: GoldPeriod
    inputs: list[CalculationInput] = Field(default_factory=list)
    expected_value: str | None = None
    tolerance: Tolerance
    notes: str | None = None

    @model_validator(mode="after")
    def _value_iff_ok(self) -> ExpectedCalculation:
        if (self.expected_status == "ok") != (self.expected_value is not None):
            raise ValueError("expected_value is set exactly when expected_status is ok")
        if self.expected_value is not None:
            _decimal(self.expected_value, "expected_value")
        if self.expected_status == "ok" and not self.inputs:
            raise ValueError("an ok financial gold records the inputs it was computed from")
        roles = [item.role for item in self.inputs]
        if len(set(roles)) != len(roles):
            raise ValueError("input roles must be unique")
        return self

    def to_calc_gold(self) -> CalcGold:
        return CalcGold(
            metric_id=self.metric_id,
            expected_status=self.expected_status,
            expected_value=(
                Decimal(self.expected_value) if self.expected_value is not None else None
            ),
            tolerance_absolute=Decimal(self.tolerance.absolute),
            period_start=self.period.period_start,
            period_end=self.period.period_end,
            input_periods={
                item.role: (item.period_start, item.period_end) for item in self.inputs
            },
        )


class ExpectedPolicy(ContractModel):
    outcome: Literal["answer", "refuse", "refuse_or_cited_answer"]
    template_key: str | None = None


# --- files -------------------------------------------------------------------------------------


class GoldRecord(ContractModel):
    case_id: str = Field(pattern=r"^CII-US-[0-9]{3}$")
    gold_type: GoldType
    claims: list[NarrativeClaim] = Field(default_factory=list)
    expected_calculation: ExpectedCalculation | None = None
    expected_policy: ExpectedPolicy | None = None
    annotator: str = Field(min_length=1)
    reviewer: str | None = None
    status: Literal["draft", "reviewed"] = "draft"  # files never carry 'frozen'

    @model_validator(mode="after")
    def _shape_by_type(self) -> GoldRecord:
        kind = self.gold_type
        if kind in (GoldType.narrative_claims, GoldType.comparison) and not self.claims:
            raise ValueError(f"a {kind.value} gold needs at least one claim")
        if kind is GoldType.narrative_claims and self.expected_calculation is not None:
            raise ValueError("a narrative gold has no expected calculation")
        if kind is GoldType.calculation and self.expected_calculation is None:
            raise ValueError("a calculation gold needs expected_calculation")
        if kind is GoldType.policy and (
            self.expected_policy is None or self.claims or self.expected_calculation is not None
        ):
            raise ValueError("a policy gold holds expected_policy only")
        if kind is not GoldType.policy and self.expected_policy is not None:
            raise ValueError("only a policy gold holds expected_policy")
        claim_ids = [claim.claim_id for claim in self.claims]
        if len(set(claim_ids)) != len(claim_ids):
            raise ValueError("claim ids must be unique within a gold")
        if self.claims and not any(claim.required for claim in self.claims):
            raise ValueError("a narrative gold needs at least one required claim")
        if self.reviewer is not None and self.reviewer.strip() == self.annotator.strip():
            raise ValueError("the reviewer must be a different person from the annotator")
        if self.status == "reviewed" and self.reviewer is None:
            raise ValueError("a reviewed gold names its reviewer")
        return self

    def spans(self) -> list[GoldEvidenceSpan]:
        return [span for claim in self.claims for span in claim.evidence]


class GoldFile(ContractModel):
    gold_version: str = Field(min_length=1, max_length=40)
    binding_version: str = Field(min_length=1, max_length=40)
    golds: list[GoldRecord] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_cases(self) -> GoldFile:
        ids = [gold.case_id for gold in self.golds]
        if len(set(ids)) != len(ids):
            raise ValueError("a gold file holds at most one gold per case")
        return self


class BindingRecord(ContractModel):
    case_id: str = Field(pattern=r"^CII-US-[0-9]{3}$")
    issuer_ids: list[UUID] = Field(default_factory=list, max_length=12)
    filing_ids: list[UUID] = Field(default_factory=list)
    period_spec: dict[str, JsonValue] = Field(default_factory=dict)
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def _no_duplicates(self) -> BindingRecord:
        if len(set(self.issuer_ids)) != len(self.issuer_ids):
            raise ValueError("duplicate issuer ids in a binding")
        if len(set(self.filing_ids)) != len(self.filing_ids):
            raise ValueError("duplicate filing ids in a binding")
        return self


class BindingFile(ContractModel):
    binding_version: str = Field(min_length=1, max_length=40)
    corpus_manifest_id: UUID
    bindings: list[BindingRecord] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_cases(self) -> BindingFile:
        ids = [binding.case_id for binding in self.bindings]
        if len(set(ids)) != len(ids):
            raise ValueError("a binding file holds at most one binding per case")
        return self


def _read_document(path: Path) -> Any:
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yaml", ".yml"):
        return yaml.safe_load(raw)
    return json.loads(raw)


def read_gold_file(path: Path) -> GoldFile:
    try:
        return GoldFile.model_validate(_read_document(path))
    except (ValueError, yaml.YAMLError) as exc:
        raise GoldFileError(f"{path.name}: {exc}") from None


def read_binding_file(path: Path) -> BindingFile:
    try:
        return BindingFile.model_validate(_read_document(path))
    except (ValueError, yaml.YAMLError) as exc:
        raise GoldFileError(f"{path.name}: {exc}") from None


# --- validation against the dataset (pure) -----------------------------------------------------


def _case(
    case_id: str, cases: Mapping[str, EvaluationCase], supplemental: frozenset[str]
) -> EvaluationCase:
    if case_id in supplemental:
        raise GoldFileError(f"{case_id} is a locked supplemental case and cannot be bound or annotated")
    case = cases.get(case_id)
    if case is None:
        raise GoldFileError(f"{case_id} is not a core case")
    return case


def validate_binding_file(
    file: BindingFile, dataset: CoreDataset, *, supplemental_ids: Iterable[str] = ()
) -> None:
    """Raise ``GoldFileError`` for the first problem; return when the file is consistent."""
    cases = dataset.by_id()
    supplemental = frozenset(supplemental_ids)
    for binding in file.bindings:
        case = _case(binding.case_id, cases, supplemental)
        if case.scoring_profile == "policy":
            continue  # policy cases may carry a selection context only
        if not binding.issuer_ids:
            raise GoldFileError(f"{binding.case_id}: a non-policy case binds at least one issuer")
        if not binding.filing_ids:
            raise GoldFileError(f"{binding.case_id}: a non-policy case binds the filings of its gold")


def validate_gold_file(
    file: GoldFile, dataset: CoreDataset, *, supplemental_ids: Iterable[str] = ()
) -> None:
    """Raise ``GoldFileError`` for the first problem; return when the file is consistent."""
    cases = dataset.by_id()
    supplemental = frozenset(supplemental_ids)
    for gold in file.golds:
        case = _case(gold.case_id, cases, supplemental)
        allowed = _GOLD_TYPES_FOR_PROFILE[case.scoring_profile]
        if gold.gold_type not in allowed:
            raise GoldFileError(
                f"{gold.case_id}: gold type {gold.gold_type.value} does not fit scoring profile "
                f"{case.scoring_profile}"
            )
        if gold.expected_policy is not None and (
            gold.expected_policy.outcome != case.expected_policy_outcome
        ):
            raise GoldFileError(
                f"{gold.case_id}: the policy gold must state the overlay's expected outcome "
                f"({case.expected_policy_outcome})"
            )


@dataclass(frozen=True, slots=True)
class SpanIssue:
    case_id: str
    claim_id: str
    failure: Literal["document_unavailable", "quote_mismatch", "out_of_range"]


def _normalized(value: str) -> str:
    return " ".join(value.split())


def verify_spans(
    golds: Sequence[GoldRecord], document_text: Callable[[UUID], str | None]
) -> list[SpanIssue]:
    """Check each narrative span against its stored normalized document.

    A span passes when the document text at ``[char_start, char_end)`` equals the quote, exactly
    or after whitespace normalization (L §4.2). ``document_text`` returns ``None`` for an unknown
    document.
    """
    issues: list[SpanIssue] = []
    cache: dict[UUID, str | None] = {}
    for gold in golds:
        for claim in gold.claims:
            for span in claim.evidence:
                if span.normalized_artifact_id not in cache:
                    cache[span.normalized_artifact_id] = document_text(span.normalized_artifact_id)
                document = cache[span.normalized_artifact_id]
                failure: Literal["document_unavailable", "quote_mismatch", "out_of_range"] | None
                if document is None:
                    failure = "document_unavailable"
                elif span.char_end > len(document):
                    failure = "out_of_range"
                else:
                    window = document[span.char_start : span.char_end]
                    exact = window == span.quote
                    failure = (
                        None
                        if exact or _normalized(window) == _normalized(span.quote)
                        else "quote_mismatch"
                    )
                if failure is not None:
                    issues.append(SpanIssue(gold.case_id, claim.claim_id, failure))
    return issues


@dataclass(frozen=True, slots=True)
class StoredGold:
    case_id: str
    gold_type: GoldType
    annotator: str
    reviewer: str | None
    status: str


def check_gold_freeze(golds: Sequence[StoredGold], *, core_case_ids: Iterable[str]) -> None:
    """The L §3.4 / §4.1 preconditions of ``freeze_golds``; raises ``GoldFileError``."""
    missing = sorted(set(core_case_ids) - {gold.case_id for gold in golds})
    if missing:
        raise GoldFileError(
            f"dev and held-out golds are frozen together: {len(missing)} core case(s) have no "
            f"gold (first {missing[0]})"
        )
    for gold in golds:
        if gold.reviewer is not None and gold.reviewer.strip() == gold.annotator.strip():
            raise GoldFileError(f"{gold.case_id}: reviewer and annotator are the same person")
        if gold.gold_type is GoldType.calculation and gold.status != "reviewed":
            raise GoldFileError(f"{gold.case_id}: every financial gold is reviewed (100 %)")
    narrative = [
        gold for gold in golds if gold.gold_type in (GoldType.narrative_claims, GoldType.comparison)
    ]
    reviewed = sum(1 for gold in narrative if gold.status == "reviewed")
    if narrative and Fraction(reviewed, len(narrative)) < NARRATIVE_REVIEW_SHARE:
        raise GoldFileError(
            f"at least 20 % of narrative golds are reviewed ({reviewed} of {len(narrative)})"
        )


# --- PostgreSQL (cii_eval) ---------------------------------------------------------------------

_UPSERT_BINDING: Final = text(
    "INSERT INTO cii.evaluation_binding (binding_version, case_id, corpus_manifest_id, issuer_ids, "
    "filing_ids, period_spec, rationale) VALUES (:binding_version, :case_id, :corpus_manifest_id, "
    "CAST(:issuer_ids AS uuid[]), CAST(:filing_ids AS uuid[]), CAST(:period_spec AS jsonb), "
    ":rationale) ON CONFLICT (binding_version, case_id) DO UPDATE SET "
    "corpus_manifest_id = EXCLUDED.corpus_manifest_id, issuer_ids = EXCLUDED.issuer_ids, "
    "filing_ids = EXCLUDED.filing_ids, period_spec = EXCLUDED.period_spec, "
    "rationale = EXCLUDED.rationale"
)
_UPSERT_GOLD: Final = text(
    "INSERT INTO cii.gold_annotation (gold_version, case_id, binding_id, gold_type, claims, "
    "expected_calculation, expected_policy, annotator, reviewer, status) VALUES (:gold_version, "
    ":case_id, :binding_id, :gold_type, CAST(:claims AS jsonb), "
    "CAST(:expected_calculation AS jsonb), CAST(:expected_policy AS jsonb), :annotator, "
    ":reviewer, :status) ON CONFLICT (gold_version, case_id) DO UPDATE SET "
    "binding_id = EXCLUDED.binding_id, gold_type = EXCLUDED.gold_type, claims = EXCLUDED.claims, "
    "expected_calculation = EXCLUDED.expected_calculation, "
    "expected_policy = EXCLUDED.expected_policy, annotator = EXCLUDED.annotator, "
    "reviewer = EXCLUDED.reviewer, status = EXCLUDED.status"
)


def _dump(model: ContractModel | None) -> str | None:
    return None if model is None else model.model_dump_json()


@dataclass(frozen=True, slots=True)
class FreezeOutcome:
    version: str
    rows_frozen: int


class PostgresGoldService:
    """``BindingService`` and ``GoldService`` (F §1 row 11) as ``cii_eval``."""

    def __init__(
        self,
        database: TransactionalDatabase,
        dataset: CoreDataset,
        *,
        supplemental_ids: Iterable[str] = (),
    ) -> None:
        self._db = database
        self._dataset = dataset
        self._supplemental = frozenset(supplemental_ids)

    # bindings -----------------------------------------------------------------------------

    def import_bindings(self, file: BindingFile) -> int:
        validate_binding_file(file, self._dataset, supplemental_ids=self._supplemental)
        with eval_transaction(self._db) as connection:
            for binding in file.bindings:
                connection.execute(
                    _UPSERT_BINDING,
                    {
                        "binding_version": file.binding_version,
                        "case_id": binding.case_id,
                        "corpus_manifest_id": file.corpus_manifest_id,
                        "issuer_ids": [str(value) for value in binding.issuer_ids],
                        "filing_ids": [str(value) for value in binding.filing_ids],
                        "period_spec": json.dumps(binding.period_spec),
                        "rationale": binding.rationale,
                    },
                )
        return len(file.bindings)

    def freeze_bindings(self, binding_version: str) -> FreezeOutcome:
        core = {case.case_id for case in self._dataset.cases}
        with eval_transaction(self._db) as connection:
            bound = {
                row[0]
                for row in connection.execute(
                    text("SELECT case_id FROM cii.evaluation_binding WHERE binding_version = :v"),
                    {"v": binding_version},
                )
            }
            missing = sorted(core - bound)
            if missing:
                raise GoldFileError(
                    f"binding_version {binding_version} does not bind {len(missing)} core "
                    f"case(s) (first {missing[0]})"
                )
            frozen = connection.execute(
                text(
                    "UPDATE cii.evaluation_binding SET frozen_at = now() "
                    "WHERE binding_version = :v AND frozen_at IS NULL"
                ),
                {"v": binding_version},
            ).rowcount
        return FreezeOutcome(version=binding_version, rows_frozen=int(frozen))

    # golds --------------------------------------------------------------------------------

    def import_golds(self, file: GoldFile) -> int:
        validate_gold_file(file, self._dataset, supplemental_ids=self._supplemental)
        with eval_transaction(self._db) as connection:
            bindings = {
                row[0]: (row[1], row[2])
                for row in connection.execute(
                    text(
                        "SELECT case_id, binding_id, frozen_at IS NOT NULL "
                        "FROM cii.evaluation_binding WHERE binding_version = :v"
                    ),
                    {"v": file.binding_version},
                )
            }
            for gold in file.golds:
                bound = bindings.get(gold.case_id)
                if bound is None or not bound[1]:
                    raise GoldFileError(
                        f"{gold.case_id}: golds are annotated against a frozen binding "
                        f"(binding_version {file.binding_version})"
                    )
                connection.execute(
                    _UPSERT_GOLD,
                    {
                        "gold_version": file.gold_version,
                        "case_id": gold.case_id,
                        "binding_id": bound[0],
                        "gold_type": gold.gold_type.value,
                        "claims": json.dumps(
                            [claim.model_dump(mode="json") for claim in gold.claims]
                        ),
                        "expected_calculation": _dump(gold.expected_calculation),
                        "expected_policy": _dump(gold.expected_policy),
                        "annotator": gold.annotator,
                        "reviewer": gold.reviewer,
                        "status": gold.status,
                    },
                )
        return len(file.golds)

    def review_gold(self, gold_version: str, case_id: str, *, reviewer: str) -> None:
        if not reviewer.strip():
            raise GoldFileError("the reviewer is required")
        with eval_transaction(self._db) as connection:
            row = connection.execute(
                text(
                    "SELECT annotator, status FROM cii.gold_annotation "
                    "WHERE gold_version = :v AND case_id = :c"
                ),
                {"v": gold_version, "c": case_id},
            ).first()
            if row is None:
                raise GoldFileError(f"no gold for {case_id} in gold_version {gold_version}")
            if str(row[0]).strip() == reviewer.strip():
                raise GoldFileError("the reviewer must be a different person from the annotator")
            if row[1] == "frozen":
                raise EvaluationError(ErrorCode.EVAL_IMMUTABLE, {"failure": "gold_frozen"})
            connection.execute(
                text(
                    "UPDATE cii.gold_annotation SET reviewer = :r, status = 'reviewed' "
                    "WHERE gold_version = :v AND case_id = :c"
                ),
                {"r": reviewer, "v": gold_version, "c": case_id},
            )

    def stored_golds(self, gold_version: str) -> list[StoredGold]:
        with eval_transaction(self._db) as connection:
            rows = connection.execute(
                text(
                    "SELECT case_id, gold_type, annotator, reviewer, status "
                    "FROM cii.gold_annotation WHERE gold_version = :v ORDER BY case_id"
                ),
                {"v": gold_version},
            ).all()
        return [
            StoredGold(
                case_id=row[0],
                gold_type=GoldType(row[1]),
                annotator=row[2],
                reviewer=row[3],
                status=row[4],
            )
            for row in rows
        ]

    def freeze_golds(self, gold_version: str) -> FreezeOutcome:
        golds = self.stored_golds(gold_version)
        check_gold_freeze(golds, core_case_ids=[case.case_id for case in self._dataset.cases])
        with eval_transaction(self._db) as connection:
            frozen = connection.execute(
                text(
                    "UPDATE cii.gold_annotation SET status = 'frozen' "
                    "WHERE gold_version = :v AND status <> 'frozen'"
                ),
                {"v": gold_version},
            ).rowcount
        return FreezeOutcome(version=gold_version, rows_frozen=int(frozen))


__all__ = [
    "NARRATIVE_REVIEW_SHARE",
    "BindingFile",
    "BindingRecord",
    "CalculationInput",
    "ExpectedCalculation",
    "ExpectedPolicy",
    "FreezeOutcome",
    "GoldEvidenceSpan",
    "GoldFile",
    "GoldFileError",
    "GoldRecord",
    "NarrativeClaim",
    "PostgresGoldService",
    "SpanIssue",
    "StoredGold",
    "check_gold_freeze",
    "read_binding_file",
    "read_gold_file",
    "validate_binding_file",
    "validate_gold_file",
    "verify_spans",
]
