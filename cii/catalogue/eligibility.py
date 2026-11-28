"""Deterministic eligibility rules engine and ``EligibilityService`` (ADR-0007; G §4.7, §4.8).

Rules come from ``config/eligibility_rules.v1.2.yaml`` (``cii.catalogue.rules``). The
engine is a pure function of the issuer's observed SEC data; no model is ever asked (F §1).

Order of evaluation (every step is recorded in ``rule_trace``):

1. discovery scope (SIC range minus hard exclusions, supplemental SICs, nomination);
2. hard rules ``HR_SIC_PHARMA`` (SIC 2833-2836 -> excluded) and ``HR_NON_OPERATING``
   (``entityType`` reported and not ``operating`` -> excluded). A missing entity type is ambiguous:
   it never excludes, it blocks auto-approval (``ENTITY_TYPE_UNKNOWN``);
3. SIC default (``sic_defaults`` / ``other_in_range``); a SIC outside the range or missing is
   ``review_required`` with category ``unknown``;
4. keyword signals over the conformed name (and the Item 1 excerpt when one is supplied); they only
   raise a review flag or suggest a category, they never exclude. Patterns are stems
   (``biotechnolog``), so the word boundary is enforced at the start of a pattern only;
5. auto-approval: SIC default ``core``/``adjacent``, no review flag, entity type ``operating``;
   otherwise ``review_required`` (an in-range SIC is never classified research-eligible by itself);
6. spot check: a deterministic 10 % sample of auto-approved decisions, seeded by the discovery
   run id (``SPOT_CHECK``), exported for review;
7. sticky manual decisions: a manual decision is kept until a material-change trigger fires; then
   the issuer returns to ``review_required`` (``MATERIAL_CHANGE``) unless a hard rule applies.

Decisions are append-only: a new decision supersedes the current one; ``evaluate`` returns ``None``
when nothing would change. Review CSV import is all-or-nothing and idempotent (G §4.8).
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from cii.catalogue.models import (
    REASON_ENTITY_TYPE_UNKNOWN,
    REASON_SIC_MISSING,
    REASON_SIC_OUTSIDE_RANGE,
    DecisionWrite,
    IssuerRecord,
)
from cii.catalogue.repo import CatalogueRepository
from cii.catalogue.rules import EligibilityRules, HardRule
from cii.contracts.base import JsonScalar
from cii.contracts.enums import (
    BusinessCategory,
    DecisionBasis,
    DiscoveryPresence,
    ErrorCode,
    FormFamily,
    IndustryClassification,
    RelationshipStatus,
    RelationshipType,
)
from cii.contracts.errors import CIIError, StorageError, ToolInputError
from cii.contracts.filing import FilingQuery
from cii.contracts.ids import CIK_RE, cik10
from cii.contracts.issuer import (
    EligibilityDecision,
    EvidenceRef,
    ManualDecisionCommand,
    ReviewImportSummary,
    RuleTraceEntry,
)
from cii.platform.clock import Clock, SystemClock
from cii.registry.api import FilingRegistry

RESEARCH_CLASSES = (IndustryClassification.core, IndustryClassification.adjacent)
MANUAL_TRACE_RULE = "MANUAL_DECISION"
SPOT_CHECK_CODE = "SPOT_CHECK"
MATERIAL_CHANGE_CODE = "MATERIAL_CHANGE"
_SPOT_CHECK_BUCKETS = 10_000

REVIEW_COLUMNS = (
    "cik",
    "name",
    "current_sic",
    "sic_description",
    "entity_type",
    "current_classification",
    "suggested_category",
    "reason_codes",
    "latest_10k_url",
    "item1_excerpt_artifact_id",
    "spot_check",
    "decision_classification",
    "decision_business_category",
    "rationale",
    "evidence_note",
)
_DECISION_COLUMNS = REVIEW_COLUMNS[-4:]


@dataclass(frozen=True)
class EligibilityInputs:
    issuer_id: UUID
    cik: str
    conformed_name: str
    sic: str | None
    sic_description: str | None
    entity_type: str | None
    nominated: bool
    item1_excerpt: str | None = None
    snapshot_artifact_id: UUID | None = None


@dataclass(frozen=True)
class RuleOutcome:
    classification: IndustryClassification
    business_category: BusinessCategory
    reason_codes: tuple[str, ...]
    rule_trace: tuple[RuleTraceEntry, ...]
    evidence: tuple[EvidenceRef, ...]
    suggested_category: BusinessCategory | None
    auto_approved: bool
    spot_check: bool


def spot_check_selected(seed: str, cik: str, fraction: Decimal) -> bool:
    """Deterministic sample: ``sha256(seed|cik)`` bucket below ``fraction`` of 10,000 buckets."""
    digest = hashlib.sha256(f"{seed}|{cik}".encode()).hexdigest()
    bucket = int(digest[:16], 16) % _SPOT_CHECK_BUCKETS
    return Decimal(bucket) < fraction * _SPOT_CHECK_BUCKETS


def _keyword_regex(pattern: str) -> re.Pattern[str]:
    body = r"\s+".join(re.escape(part) for part in pattern.split())
    return re.compile(r"(?<![0-9A-Za-z])" + body, re.IGNORECASE)


def _dedupe(codes: Iterable[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for code in codes:
        if code not in seen:
            seen.append(code)
    return tuple(seen)


def _entity_operating(entity_type: str | None) -> bool | None:
    """True/False when reported; None when missing (ambiguous, never an exclusion)."""
    if entity_type is None or not entity_type.strip():
        return None
    return entity_type.strip().lower() == "operating"


def evaluate_rules(
    inputs: EligibilityInputs,
    rules: EligibilityRules,
    *,
    spot_check_seed: str,
    material_change: str | None = None,
) -> RuleOutcome:
    """The ADR-0007 rules for one issuer (pure; see the module docstring for the order)."""
    trace: list[RuleTraceEntry] = []
    codes: list[str] = []
    sic = inputs.sic
    in_range = rules.sic_in_range(sic)
    supplemental = sic is not None and sic in rules.supplemental_sics
    evidence: list[EvidenceRef] = [
        EvidenceRef(
            kind="sic",
            note=f"SIC {sic or 'not reported'}: {inputs.sic_description or 'no description'}"[:500],
        )
    ]
    if inputs.snapshot_artifact_id is not None:
        evidence.append(
            EvidenceRef(
                kind="submissions_snapshot",
                artifact_id=inputs.snapshot_artifact_id,
                note="SEC submissions snapshot the inputs were read from",
            )
        )
    trace.append(
        RuleTraceEntry(
            rule_id="DISCOVERY_SCOPE",
            inputs={"sic": sic, "nominated": inputs.nominated, "supplemental": supplemental},
            outcome="in_range"
            if in_range
            else ("supplemental" if supplemental else "out_of_range"),
        )
    )
    if inputs.nominated:
        codes.append("NOMINATED")
    if supplemental and not in_range:
        codes.append("SUPPLEMENTAL_SIC")

    # Hard rules (first firing rule decides; every rule is traced).
    operating = _entity_operating(inputs.entity_type)
    fired: HardRule | None = None
    for hard in rules.hard_rules:
        outcome: str
        if hard.rule_id == "HR_SIC_PHARMA":
            hit = sic is not None and sic in rules.hard_exclusions
            outcome = "fired" if hit else "not_fired"
            hard_inputs: dict[str, JsonScalar] = {"sic": sic}
        else:  # HR_NON_OPERATING
            hit = operating is False
            outcome = (
                "fired" if hit else ("entity_type_missing" if operating is None else "not_fired")
            )
            hard_inputs = {"entity_type": inputs.entity_type}
        trace.append(RuleTraceEntry(rule_id=hard.rule_id, inputs=hard_inputs, outcome=outcome))
        if hit and fired is None:
            fired = hard

    default = rules.sic_default(sic) if sic is not None else None
    trace.append(
        RuleTraceEntry(
            rule_id="SIC_DEFAULT",
            inputs={"sic": sic},
            outcome=(
                f"{default.default.value}:{default.business_category.value}"
                if default is not None
                else ("sic_missing" if sic is None else "outside_range")
            ),
        )
    )

    # Keyword signals: flag or suggest only.
    texts = {"conformed_name": inputs.conformed_name, "item1_excerpt": inputs.item1_excerpt or ""}
    review_flag = False
    suggestion: BusinessCategory | None = None
    keyword_codes: list[str] = []
    for signal in rules.keyword_signals:
        hit_at: tuple[str, str] | None = None
        for scope in rules.keyword_scope:
            text = texts.get(scope, "")
            for pattern in signal.patterns:
                if text and _keyword_regex(pattern).search(text):
                    hit_at = (scope, pattern)
                    break
            if hit_at:
                break
        if hit_at is None:
            continue
        scope, pattern = hit_at
        keyword_codes.append(signal.signal_id)
        if signal.effect == "review_flag":
            review_flag = True
        if signal.suggest is not None and suggestion is None:
            suggestion = signal.suggest
        effect = signal.effect + (f":{signal.suggest.value}" if signal.suggest else "")
        trace.append(
            RuleTraceEntry(
                rule_id=signal.signal_id,
                inputs={"scope": scope, "pattern": pattern},
                outcome=effect,
            )
        )
        evidence.append(EvidenceRef(kind="keyword", note=f"'{pattern}' in {scope}"[:500]))

    auto_approved = False
    if fired is not None:
        classification, category = fired.classification, fired.business_category
        codes.append(fired.rule_id)
        approval = "hard_rule"
    elif default is None:
        classification, category = IndustryClassification.review_required, BusinessCategory.unknown
        codes.append(REASON_SIC_MISSING if sic is None else REASON_SIC_OUTSIDE_RANGE)
        approval = "no_sic_default"
    else:
        category = default.business_category
        if default.default is IndustryClassification.core:
            codes.append("SIC_DEFAULT_CORE")
        elif default.default is IndustryClassification.adjacent:
            codes.append("SIC_DEFAULT_ADJACENT")
        if default.reason:
            codes.append(default.reason)
        if operating is None:
            codes.append(REASON_ENTITY_TYPE_UNKNOWN)
        mapped = rules.category_to_classification.get(category)
        if default.default not in RESEARCH_CLASSES:
            approval = "sic_default_not_research_class"
        elif review_flag:
            approval = "review_flag_fired"
        elif operating is not True:
            approval = "entity_type_not_operating"
        elif mapped is not default.default:
            approval = "category_mapping_disagrees"
        else:
            auto_approved = True
            approval = "approved"
        classification = (
            default.default if auto_approved else IndustryClassification.review_required
        )
    codes.extend(keyword_codes)
    trace.append(
        RuleTraceEntry(
            rule_id="AUTO_APPROVAL",
            inputs={"review_flag": review_flag, "entity_type": inputs.entity_type},
            outcome=approval,
        )
    )

    if material_change is not None:
        codes.append(MATERIAL_CHANGE_CODE)
        if fired is None:
            classification = IndustryClassification.review_required
            auto_approved = False
        trace.append(
            RuleTraceEntry(
                rule_id="STICKY_MANUAL",
                inputs={"triggers": material_change},
                outcome="superseded_by_material_change",
            )
        )

    spot = False
    if auto_approved:
        spot = spot_check_selected(spot_check_seed, inputs.cik, rules.spot_check_fraction)
        trace.append(
            RuleTraceEntry(
                rule_id="SPOT_CHECK",
                inputs={"seed": spot_check_seed, "fraction": str(rules.spot_check_fraction)},
                outcome="selected" if spot else "not_selected",
            )
        )
        if spot:
            codes.append(SPOT_CHECK_CODE)
    return RuleOutcome(
        classification=classification,
        business_category=category,
        reason_codes=_dedupe(codes),
        rule_trace=tuple(trace),
        evidence=tuple(evidence),
        suggested_category=suggestion,
        auto_approved=auto_approved,
        spot_check=spot,
    )


def _invalid_issuer(issuer_ref: str) -> ToolInputError:
    return ToolInputError(
        ErrorCode.INPUT_INVALID_ISSUER,
        retryable=False,
        user_message="The issuer is not in the catalogue.",
        details={"issuer": issuer_ref[:64]},
    )


def _input_invalid(message: str, **details: JsonScalar) -> ToolInputError:
    return ToolInputError(
        ErrorCode.TOOL_INPUT_INVALID, retryable=False, user_message=message, details=details
    )


def _reviewer_id(reviewer: str) -> str:
    reviewer = reviewer.strip()
    return reviewer if reviewer.startswith("reviewer:") else f"reviewer:{reviewer}"


def _comparable(codes: Sequence[str]) -> tuple[str, ...]:
    return tuple(sorted(c for c in codes if c != SPOT_CHECK_CODE))


class RuleBasedEligibilityService:
    """``EligibilityService`` (F §2.1) over a ``CatalogueRepository``."""

    def __init__(
        self,
        repo: CatalogueRepository,
        rules: EligibilityRules,
        *,
        clock: Clock | None = None,
        filings: FilingRegistry | None = None,
        item1_excerpts: Callable[[UUID], str | None] | None = None,
        id_factory: Callable[[], UUID] = uuid4,
    ) -> None:
        self._repo = repo
        self._rules = rules
        self._clock = clock or SystemClock()
        self._filings = filings
        self._item1 = item1_excerpts
        self._new_id = id_factory

    @property
    def rules(self) -> EligibilityRules:
        return self._rules

    # --- rule evaluation ------------------------------------------------------------------

    def evaluate(
        self, issuer_id: UUID, *, rules_version: str | None = None
    ) -> EligibilityDecision | None:
        return self.evaluate_issuer(issuer_id, rules_version=rules_version)

    def evaluate_issuer(
        self,
        issuer_id: UUID,
        *,
        rules_version: str | None = None,
        run_id: UUID | None = None,
        triggers: frozenset[str] = frozenset(),
        nomination_note: str | None = None,
    ) -> EligibilityDecision | None:
        """Evaluate the rules; append and return a decision only when the outcome changed."""
        if rules_version is not None and rules_version != self._rules.version:
            raise _input_invalid(
                "Only the loaded eligibility rules version can be applied.",
                requested=rules_version[:40],
            )
        issuer = self._repo.get_issuer(issuer_id)
        if issuer is None:
            raise _invalid_issuer(str(issuer_id))
        current = (
            self._repo.get_decision(issuer.current_decision_id)
            if issuer.current_decision_id is not None
            else None
        )
        material: str | None = None
        if (
            current is not None
            and current.decision_basis is DecisionBasis.manual
            and self._rules.sticky_manual
        ):
            detected = self._material_changes(issuer, current) | set(triggers)
            relevant = sorted(detected & self._rules.material_change_triggers)
            if not relevant:
                return None
            material = ",".join(relevant)
        inputs = EligibilityInputs(
            issuer_id=issuer.issuer_id,
            cik=issuer.cik,
            conformed_name=issuer.current_name,
            sic=issuer.current_sic,
            sic_description=issuer.current_sic_description,
            entity_type=issuer.entity_type,
            nominated=issuer.discovery_presence is DiscoveryPresence.nominated,
            item1_excerpt=self._item1(issuer.issuer_id) if self._item1 else None,
            snapshot_artifact_id=issuer.latest_submissions_artifact_id,
        )
        seed = str(run_id or issuer.last_seen_run_id or self._rules.version)
        outcome = evaluate_rules(
            inputs, self._rules, spot_check_seed=seed, material_change=material
        )
        if (
            current is not None
            and current.decision_basis is DecisionBasis.rule
            and material is None
            and current.classification is outcome.classification
            and current.business_category is outcome.business_category
            and current.rules_version == self._rules.version
            and _comparable(current.reason_codes) == _comparable(outcome.reason_codes)
        ):
            return None
        evidence = list(outcome.evidence)
        if nomination_note:
            evidence.append(EvidenceRef(kind="reviewer_note", note=nomination_note[:500]))
        decision = EligibilityDecision(
            decision_id=self._new_id(),
            issuer_id=issuer.issuer_id,
            classification=outcome.classification,
            business_category=outcome.business_category,
            decision_basis=DecisionBasis.rule,
            rules_version=self._rules.version,
            rule_trace=list(outcome.rule_trace),
            reason_codes=list(outcome.reason_codes),
            evidence=evidence,
            rationale=None,
            decided_by=self._rules.decided_by,
            decided_at=self._clock.now(),
            supersedes_decision_id=current.decision_id if current is not None else None,
        )
        self._repo.append_decisions([DecisionWrite(decision=decision, discovery_run_id=run_id)])
        return decision

    def _material_changes(self, issuer: IssuerRecord, manual: EligibilityDecision) -> set[str]:
        changes: set[str] = set()
        recorded = next((e for e in manual.rule_trace if e.rule_id == MANUAL_TRACE_RULE), None)
        if recorded is not None:
            if "sic" in recorded.inputs and recorded.inputs["sic"] != issuer.current_sic:
                changes.add("sic_changed")
            if (
                "entity_type" in recorded.inputs
                and recorded.inputs["entity_type"] != issuer.entity_type
            ):
                changes.add("entity_type_changed")
        for rel in self._repo.list_relationships(issuer.issuer_id):
            if (
                rel.subject_issuer_id == issuer.issuer_id
                and rel.status is RelationshipStatus.confirmed
                and rel.recorded_at > manual.decided_at
            ):
                if rel.relationship_type is RelationshipType.merged_into:
                    changes.add("relationship_merged_into")
                elif rel.relationship_type is RelationshipType.duplicate_of:
                    changes.add("relationship_duplicate_of")
        return changes

    # --- manual decisions -----------------------------------------------------------------

    def record_manual_decision(self, cmd: ManualDecisionCommand) -> EligibilityDecision:
        issuer = self._repo.get_issuer(cmd.issuer_id)
        if issuer is None:
            raise _invalid_issuer(str(cmd.issuer_id))
        decision = self._manual_decision(issuer, cmd)
        self._repo.append_decisions([DecisionWrite(decision=decision)])
        return decision

    def _manual_decision(
        self, issuer: IssuerRecord, cmd: ManualDecisionCommand
    ) -> EligibilityDecision:
        if len(cmd.rationale) < self._rules.rationale_min_chars:
            raise _input_invalid(
                "A manual decision needs a longer rationale.",
                min_chars=self._rules.rationale_min_chars,
            )
        if len(cmd.evidence) < self._rules.evidence_min_items:
            raise _input_invalid(
                "A manual decision needs evidence.", min_items=self._rules.evidence_min_items
            )
        if not self._rules.manual_outcome_allowed(cmd.business_category, cmd.classification):
            raise _input_invalid(
                "That classification is not a permitted outcome for the business category.",
                classification=cmd.classification.value,
                business_category=cmd.business_category.value,
            )
        return EligibilityDecision(
            decision_id=self._new_id(),
            issuer_id=issuer.issuer_id,
            classification=cmd.classification,
            business_category=cmd.business_category,
            decision_basis=DecisionBasis.manual,
            rules_version=self._rules.version,
            rule_trace=[
                RuleTraceEntry(
                    rule_id=MANUAL_TRACE_RULE,
                    inputs={
                        "sic": issuer.current_sic,
                        "entity_type": issuer.entity_type,
                        "previous_classification": issuer.classification.value,
                    },
                    outcome=cmd.classification.value,
                )
            ],
            reason_codes=[],
            evidence=list(cmd.evidence),
            rationale=cmd.rationale,
            decided_by=_reviewer_id(cmd.reviewer),
            decided_at=self._clock.now(),
            supersedes_decision_id=issuer.current_decision_id,
        )

    # --- review CSV (G §4.8) --------------------------------------------------------------

    def export_review_queue(self, out_path: Path, *, include_spot_check: bool = True) -> int:
        rows: list[dict[str, str]] = []
        for issuer in self._repo.list_issuers():
            current = (
                self._repo.get_decision(issuer.current_decision_id)
                if issuer.current_decision_id
                else None
            )
            spot = bool(
                current is not None
                and current.decision_basis is DecisionBasis.rule
                and SPOT_CHECK_CODE in current.reason_codes
            )
            if issuer.classification is not IndustryClassification.review_required and not (
                include_spot_check and spot
            ):
                continue
            rows.append(self._review_row(issuer, current, spot))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(REVIEW_COLUMNS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        out_path.write_text(buffer.getvalue(), encoding="utf-8")
        return len(rows)

    def _review_row(
        self, issuer: IssuerRecord, current: EligibilityDecision | None, spot: bool
    ) -> dict[str, str]:
        suggested = issuer.business_category.value
        if current is not None:
            for entry in current.rule_trace:
                if ":" in entry.outcome and entry.rule_id.startswith("KW_"):
                    suggested = entry.outcome.split(":", 1)[1]
                    break
        return {
            "cik": issuer.cik,
            "name": issuer.current_name,
            "current_sic": issuer.current_sic or "",
            "sic_description": issuer.current_sic_description or "",
            "entity_type": issuer.entity_type or "",
            "current_classification": issuer.classification.value,
            "suggested_category": suggested,
            "reason_codes": ";".join(current.reason_codes) if current else "",
            "latest_10k_url": self._latest_10k_url(issuer.issuer_id),
            "item1_excerpt_artifact_id": "",
            "spot_check": "true" if spot else "false",
            "decision_classification": "",
            "decision_business_category": "",
            "rationale": "",
            "evidence_note": "",
        }

    def _latest_10k_url(self, issuer_id: UUID) -> str:
        if self._filings is None:
            return ""
        found: str | None = None
        try:
            filings = self._filings.list_filings(
                FilingQuery(issuer_ids=[issuer_id], form_families=[FormFamily.form_10k], limit=1)
            )
            found = filings[0].sec_primary_document_url if filings else None
        except CIIError:
            found = None
        return found or ""

    def import_reviews(self, csv_path: Path, reviewer: str) -> ReviewImportSummary:
        if not reviewer.strip():
            raise _input_invalid("A reviewer identifier is required.")
        text_value: str | None = None
        try:
            text_value = csv_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            text_value = None
        if text_value is None:
            raise _input_invalid("The review file could not be read.")
        reader = csv.DictReader(io.StringIO(text_value))
        header = reader.fieldnames or []
        missing = [c for c in ("cik", *_DECISION_COLUMNS) if c not in header]
        if missing:
            return ReviewImportSummary(
                rows_read=0,
                imported=0,
                skipped=0,
                errors=[f"missing columns: {', '.join(missing)}"],
            )
        decided_by = _reviewer_id(reviewer)
        errors: list[str] = []
        planned: list[DecisionWrite] = []
        planned_issuers: set[UUID] = set()
        rows_read = skipped = 0
        for line, row in enumerate(reader, start=2):
            rows_read += 1
            classification_raw = (row.get("decision_classification") or "").strip()
            if not classification_raw:
                skipped += 1  # not reviewed in this file
                continue
            problem, write = self._review_write(row, line, reviewer, decided_by)
            if problem is not None:
                errors.append(problem)
                continue
            if write is None:
                skipped += 1  # identical to the current manual decision (idempotent re-import)
                continue
            if write.decision.issuer_id in planned_issuers:
                errors.append(f"row {line}: issuer listed twice")
                continue
            planned_issuers.add(write.decision.issuer_id)
            planned.append(write)
        if errors:
            return ReviewImportSummary(
                rows_read=rows_read, imported=0, skipped=skipped, errors=errors
            )
        failure: StorageError | None = None
        try:
            self._repo.append_decisions(planned)
        except StorageError as exc:
            failure = exc
        if failure is not None:
            raise failure
        return ReviewImportSummary(
            rows_read=rows_read, imported=len(planned), skipped=skipped, errors=[]
        )

    def _review_write(
        self, row: dict[str, str], line: int, reviewer: str, decided_by: str
    ) -> tuple[str | None, DecisionWrite | None]:
        raw_cik = (row.get("cik") or "").strip()
        cik: str | None = None
        try:
            cik = cik10(raw_cik)
        except ValueError:
            cik = None
        if cik is None or not CIK_RE.fullmatch(cik):
            return f"row {line}: invalid CIK", None
        issuer = self._repo.find_issuer_by_cik(cik)
        if issuer is None:
            return f"row {line}: CIK {cik} is not catalogued", None
        try:
            classification = IndustryClassification(row["decision_classification"].strip())
        except ValueError:
            return f"row {line}: unknown classification", None
        try:
            category = BusinessCategory((row.get("decision_business_category") or "").strip())
        except ValueError:
            return f"row {line}: unknown business category", None
        if not self._rules.manual_outcome_allowed(category, classification):
            problem = (
                f"row {line}: {classification.value} is not a permitted outcome for "
                f"{category.value}"
            )
            return problem, None
        rationale = (row.get("rationale") or "").strip()
        if len(rationale) < self._rules.rationale_min_chars:
            return (
                f"row {line}: rationale shorter than {self._rules.rationale_min_chars} characters",
                None,
            )
        note = (row.get("evidence_note") or "").strip()
        if not note:
            return f"row {line}: evidence note required", None
        current = (
            self._repo.get_decision(issuer.current_decision_id)
            if issuer.current_decision_id
            else None
        )
        evidence = [EvidenceRef(kind="reviewer_note", note=note[:500])]
        if (
            current is not None
            and current.decision_basis is DecisionBasis.manual
            and current.classification is classification
            and current.business_category is category
            and current.rationale == rationale
            and current.decided_by == decided_by
            # a corrected evidence note is a new decision too: the record must show the evidence
            # the reviewer relies on now (append-only; it supersedes the previous decision)
            and list(current.evidence) == evidence
        ):
            return None, None
        cmd = ManualDecisionCommand(
            issuer_id=issuer.issuer_id,
            classification=classification,
            business_category=category,
            rationale=rationale,
            evidence=evidence,
            reviewer=reviewer,
        )
        return None, DecisionWrite(decision=self._manual_decision(issuer, cmd))


__all__ = [
    "REVIEW_COLUMNS",
    "EligibilityInputs",
    "RuleBasedEligibilityService",
    "RuleOutcome",
    "evaluate_rules",
    "spot_check_selected",
]
