"""Typed views of the catalogue rule files (ADR-0007, ADR-0015).

* ``config/eligibility_rules.v1.2.yaml`` -> ``EligibilityRules`` (the owner decisions of 2026-11-28
  applied to the sealed proposal ``config/eligibility_rules.v1.1.proposed.yaml``, which is kept
  unchanged as the baseline and still loads with the same code)
* ``config/availability_rules.v1.1.yaml`` -> ``AvailabilityRules``
* ``config/issuer_nominations.v1.csv`` -> ``Nomination`` rows (issuers outside every discovery SIC)

Guarantees: every value the catalogue uses is read from the file (nothing is duplicated in code);
values that the engine cannot interpret safely (an unknown hard-rule id, an unknown keyword
effect, an unknown category) fail loudly at load time with ``ConfigurationError``. The ``when``
expressions of ``hard_rules`` and ``auto_approval.requires`` are not evaluated as code: the engine
implements the rules by id and checks that the file lists exactly those ids and requirements.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from cii.config import ConfigurationError
from cii.contracts.enums import BusinessCategory, IndustryClassification

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPOSITORY_ROOT / "config"
DEFAULT_ELIGIBILITY_RULES_PATH = CONFIG_DIR / "eligibility_rules.v1.2.yaml"
# The sealed proposal the current rules derive from (a byte-for-byte copy of the specification).
BASELINE_ELIGIBILITY_RULES_PATH = CONFIG_DIR / "eligibility_rules.v1.1.proposed.yaml"
DEFAULT_AVAILABILITY_RULES_PATH = CONFIG_DIR / "availability_rules.v1.1.yaml"

KNOWN_HARD_RULES = ("HR_SIC_PHARMA", "HR_NON_OPERATING")
KNOWN_AUTO_APPROVAL_REQUIREMENTS = (
    "sic_default in (core, adjacent)",
    "no review_flag fired",
    "entity_type == 'operating'",
)
KEYWORD_EFFECTS = frozenset({"review_flag", "suggest"})


def _read_yaml(path: Path) -> Any:
    data: Any = None
    readable = True
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        readable = False
    if not readable or not isinstance(data, dict):
        raise ConfigurationError(f"cannot read the rules file {path.name}")
    return data


# The sealed eligibility rules (config is a byte-for-byte copy of the spec) define domicile as the
# incorporation code. The implementation also reads that code from the issuer's own SGML filing
# header when SEC's submissions document leaves ``stateOfIncorporation`` empty (observed for Mosaic,
# Kronos, Coty and others). The suffix records that in every issuer's ``domicile_rule_version``
# without editing the sealed configuration.
DOMICILE_IMPLEMENTATION = "+header_fallback"


@dataclass(frozen=True)
class SicDefault:
    business_category: BusinessCategory
    default: IndustryClassification
    reason: str | None
    candidate: IndustryClassification | None


@dataclass(frozen=True)
class HardRule:
    rule_id: str
    classification: IndustryClassification
    business_category: BusinessCategory


@dataclass(frozen=True)
class KeywordSignal:
    signal_id: str
    patterns: tuple[str, ...]
    effect: str  # review_flag | suggest
    suggest: BusinessCategory | None


@dataclass(frozen=True)
class EligibilityRules:
    version: str
    sic_from: int
    sic_to: int
    hard_exclusions: frozenset[str]
    supplemental_sics: frozenset[str]
    include_known_issuers: bool
    sic_defaults: dict[str, SicDefault]
    other_in_range: SicDefault
    category_to_classification: dict[BusinessCategory, IndustryClassification]
    hard_rules: tuple[HardRule, ...]
    keyword_scope: tuple[str, ...]
    keyword_signals: tuple[KeywordSignal, ...]
    spot_check_fraction: Decimal
    rationale_min_chars: int
    evidence_min_items: int
    sticky_manual: bool
    material_change_triggers: frozenset[str]
    domicile_rule_version: str
    reason_codes: frozenset[str]
    # Outcomes a manual review may record per category (v1.2, D-03). None: the rules file does not
    # restrict manual decisions (v1.1 and earlier).
    manual_review_outcomes: dict[BusinessCategory, tuple[IndustryClassification, ...]] | None = None
    # Repository-relative CSV of nominated issuers (v1.2); None when the file names no such list.
    nominations_file: str | None = None

    @property
    def decided_by(self) -> str:
        return f"system:rules@{self.version}"

    def manual_outcome_allowed(
        self, category: BusinessCategory, classification: IndustryClassification
    ) -> bool:
        """Whether a manual review may record ``classification`` for ``category`` (D-03)."""
        if self.manual_review_outcomes is None:
            return True
        return classification in self.manual_review_outcomes.get(category, ())

    def sic_in_range(self, sic: str | None) -> bool:
        """``2800 <= int(sic) <= 2899 and sic not in hard_exclusions`` (G §4.1)."""
        if sic is None or not sic.isdigit():
            return False
        return self.sic_from <= int(sic) <= self.sic_to and sic not in self.hard_exclusions

    def is_discovery_candidate(self, sic: str | None) -> bool:
        """The SIC part of the G §4.1 predicate (known CIKs and nominations are added by callers)."""
        return self.sic_in_range(sic) or (sic is not None and sic in self.supplemental_sics)

    def sic_default(self, sic: str) -> SicDefault | None:
        if sic in self.sic_defaults:
            return self.sic_defaults[sic]
        if sic.isdigit() and self.sic_from <= int(sic) <= self.sic_to:
            return self.other_in_range
        return None


def _sic_default(raw: Any) -> SicDefault:
    candidate = raw.get("candidate")
    return SicDefault(
        business_category=BusinessCategory(raw["business_category"]),
        default=IndustryClassification(raw["default"]),
        reason=raw.get("reason"),
        candidate=IndustryClassification(candidate) if candidate else None,
    )


def eligibility_rules_from_mapping(raw: Any) -> EligibilityRules:
    rules: EligibilityRules | None = None
    problem = "invalid eligibility rules"
    try:
        discovery = raw["discovery"]
        defaults_raw = dict(raw["sic_defaults"])
        other = _sic_default(defaults_raw.pop("other_in_range"))
        mapping: dict[BusinessCategory, IndustryClassification] = {}
        for classification, categories in raw["category_to_classification"].items():
            for category in categories:
                mapping[BusinessCategory(category)] = IndustryClassification(classification)
        hard_rules = tuple(
            HardRule(
                rule_id=str(rule["id"]),
                classification=IndustryClassification(rule["then"]["classification"]),
                business_category=BusinessCategory(rule["then"]["business_category"]),
            )
            for rule in raw["hard_rules"]
        )
        signals = tuple(
            KeywordSignal(
                signal_id=str(signal["id"]),
                patterns=tuple(str(p) for p in signal["patterns"]),
                effect=str(signal["effect"]),
                suggest=BusinessCategory(signal["suggest"]) if signal.get("suggest") else None,
            )
            for signal in raw["keyword_signals"]["signals"]
        )
        auto = raw["auto_approval"]
        manual = raw["manual_decisions"]
        outcomes: dict[BusinessCategory, tuple[IndustryClassification, ...]] | None = None
        if raw.get("manual_review_outcomes") is not None:
            outcomes = {
                BusinessCategory(category): tuple(IndustryClassification(v) for v in values)
                for category, values in raw["manual_review_outcomes"].items()
            }
        nominations = discovery.get("nominations_file")
        rules = EligibilityRules(
            version=str(raw["version"]),
            sic_from=int(discovery["sic_range"]["from"]),
            sic_to=int(discovery["sic_range"]["to"]),
            hard_exclusions=frozenset(str(s) for s in discovery["hard_exclusions"]),
            supplemental_sics=frozenset(str(s) for s in discovery.get("supplemental_sics") or []),
            include_known_issuers=bool(discovery.get("include_known_issuers", True)),
            sic_defaults={str(sic): _sic_default(value) for sic, value in defaults_raw.items()},
            other_in_range=other,
            category_to_classification=mapping,
            hard_rules=hard_rules,
            keyword_scope=tuple(str(s) for s in raw["keyword_signals"]["scope"]),
            keyword_signals=signals,
            spot_check_fraction=Decimal(str(auto["spot_check_fraction"])),
            rationale_min_chars=int(manual["rationale_min_chars"]),
            evidence_min_items=int(manual["evidence_min_items"]),
            sticky_manual=bool(manual["sticky"]),
            material_change_triggers=frozenset(str(t) for t in manual["material_change_triggers"]),
            domicile_rule_version=f'{raw["domicile"]["rule_version"]}{DOMICILE_IMPLEMENTATION}',
            reason_codes=frozenset(str(c) for c in raw["reason_codes"]),
            manual_review_outcomes=outcomes,
            nominations_file=str(nominations) if nominations else None,
        )
        if outcomes is not None and (
            set(outcomes) != set(BusinessCategory) or any(not v for v in outcomes.values())
        ):
            problem = "manual_review_outcomes must list at least one outcome for every category"
            rules = None
        elif tuple(r.rule_id for r in hard_rules) != KNOWN_HARD_RULES:
            problem = "eligibility hard_rules must be exactly HR_SIC_PHARMA, HR_NON_OPERATING"
            rules = None
        elif tuple(auto["requires"]) != KNOWN_AUTO_APPROVAL_REQUIREMENTS:
            problem = "eligibility auto_approval.requires is not the implemented requirement set"
            rules = None
        elif any(s.effect not in KEYWORD_EFFECTS for s in signals):
            problem = "unknown keyword signal effect"
            rules = None
        elif not Decimal(0) <= Decimal(str(auto["spot_check_fraction"])) <= Decimal(1):
            problem = "spot_check_fraction must lie in [0, 1]"
            rules = None
    except (KeyError, TypeError, ValueError, AttributeError):
        rules = None
    if rules is None:
        raise ConfigurationError(problem)
    return rules


def load_eligibility_rules(path: Path | None = None) -> EligibilityRules:
    return eligibility_rules_from_mapping(_read_yaml(path or DEFAULT_ELIGIBILITY_RULES_PATH))


# --- nominations -----------------------------------------------------------------------------

NOMINATION_COLUMNS = (
    "cik",
    "name",
    "sec_sic",
    "rationale",
    "evidence_accession",
    "evidence_url",
    "evidence_quote",
    "reviewer",
    "date",
)


@dataclass(frozen=True)
class Nomination:
    """One issuer nominated for evaluation although its SEC SIC is outside every discovery range.

    A nomination only makes the issuer a candidate (G §4.1): the eligibility rules still route it to
    review, and its classification is decided from its own filing like any other issuer's.
    """

    cik: str
    name: str
    sec_sic: str
    rationale: str
    evidence_accession: str
    evidence_url: str
    evidence_quote: str
    reviewer: str
    date: str


def load_nominations(rules: EligibilityRules, *, root: Path | None = None) -> tuple[Nomination, ...]:
    """The nominated issuers of the rules' ``nominations_file`` (empty when there is none).

    Fails loudly on an unreadable file, a missing column, an invalid or repeated CIK, or a row
    without rationale and evidence: a nomination that cannot be traced must not create a candidate.
    """
    if rules.nominations_file is None:
        return ()
    path = (root or REPOSITORY_ROOT) / rules.nominations_file
    if not path.is_file():
        return ()
    rows: list[dict[str, str]] | None = None
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if set(NOMINATION_COLUMNS) <= set(reader.fieldnames or ()):
                rows = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error):
        rows = None
    if rows is None:
        raise ConfigurationError(f"cannot read the nominations file {path.name}")
    nominations: list[Nomination] = []
    seen: set[str] = set()
    for line, row in enumerate(rows, start=2):
        values = {column: (row.get(column) or "").strip() for column in NOMINATION_COLUMNS}
        cik = values["cik"]
        if not cik.isdigit() or len(cik) > 10:
            raise ConfigurationError(f"{path.name} row {line}: a CIK must be up to ten digits")
        values["cik"] = cik.zfill(10)
        if values["cik"] in seen:
            raise ConfigurationError(f"{path.name} row {line}: issuer nominated twice")
        if any(not values[c] for c in ("rationale", "evidence_url", "evidence_quote", "reviewer")):
            raise ConfigurationError(f"{path.name} row {line}: rationale and evidence are required")
        seen.add(values["cik"])
        nominations.append(Nomination(**values))
    return tuple(nominations)


# --- availability ----------------------------------------------------------------------------


@dataclass(frozen=True)
class AvailabilityRules:
    version: str
    timezone: str
    window_start_offset_days: int
    annual_originals: frozenset[str]
    annual_amendments: frozenset[str]
    quarterly_originals: frozenset[str]
    quarterly_amendments: frozenset[str]
    current_forms: frozenset[str]
    late_notice_forms: frozenset[str]
    unsupported_periodic: frozenset[str]
    deregistration_forms: frozenset[str]
    delisting_forms: frozenset[str]
    eight_k_items: frozenset[str]
    business_calendar_path: Path
    deadlines_days: dict[str, dict[str, int]]
    nt_extension_days: dict[str, int]
    operational_grace_calendar_days: int
    nt_target_form_family: dict[str, str]
    nt_period_tolerance_days: int
    representation_classes: dict[str, frozenset[str]]
    nt_availability_reason: dict[str, str]
    single_box_auto_accept: bool
    period_matching_tolerance_days: int
    filer_category_mapping: tuple[tuple[str | None, str], ...]  # (contains | None=default, class)
    active_if_periodic_within_dates: int
    anchor_tolerance_days: int
    fy_duration_days: tuple[int, int]
    quarter_duration_days: tuple[int, int]
    monetary_unit: str
    required_groups: tuple[str, ...]
    optional_groups: tuple[str, ...]
    stale_after_hours: int
    failure_reason_texts: dict[str, str]

    @property
    def tracked_forms(self) -> frozenset[str]:
        """Every form any availability rule reads (the registry's ``tracked_forms``)."""
        return (
            self.annual_originals
            | self.annual_amendments
            | self.quarterly_originals
            | self.quarterly_amendments
            | self.current_forms
            | self.late_notice_forms
            | self.unsupported_periodic
            | self.deregistration_forms
            | self.delisting_forms
        )


def availability_rules_from_mapping(raw: Any) -> AvailabilityRules:
    rules: AvailabilityRules | None = None
    try:
        tracked = raw["tracked_forms"]
        due = raw["due_date_rules"]
        notices = raw["late_filing_notices"]
        classification = notices["classification"]
        facts = raw["companyfacts"]
        mapping: list[tuple[str | None, str]] = []
        for entry in raw["filer_category_mapping"]:
            if "default" in entry:
                mapping.append((None, str(entry["default"])))
            else:
                mapping.append((str(entry["contains"]).lower(), str(entry["class"])))
        rules = AvailabilityRules(
            version=str(raw["version"]),
            timezone=str(raw["window"]["timezone"]),
            window_start_offset_days=int(raw["window"]["start_offset_days"]),
            annual_originals=frozenset(tracked["annual_originals"]),
            annual_amendments=frozenset(tracked["annual_amendments"]),
            quarterly_originals=frozenset(tracked["quarterly_originals"]),
            quarterly_amendments=frozenset(tracked["quarterly_amendments"]),
            current_forms=frozenset(tracked["current"]),
            late_notice_forms=frozenset(tracked["late_notices"]),
            unsupported_periodic=frozenset(tracked["unsupported_periodic"]),
            deregistration_forms=frozenset(tracked["deregistration"]),
            delisting_forms=frozenset(tracked["delisting"]),
            eight_k_items=frozenset(str(i) for i in raw["eight_k_selection"]["items"]),
            business_calendar_path=REPOSITORY_ROOT / str(raw["business_calendar"]),
            deadlines_days={
                str(form): {str(k): int(v) for k, v in classes.items()}
                for form, classes in raw["deadlines_days"].items()
            },
            nt_extension_days={str(k): int(v) for k, v in due["nt_extension_days"].items()},
            operational_grace_calendar_days=int(due["operational_grace_calendar_days"]),
            nt_target_form_family={
                str(k): str(v) for k, v in notices["target_form_family"].items()
            },
            nt_period_tolerance_days=int(notices["period_matching_tolerance_days"]),
            representation_classes={
                str(k): frozenset(str(s) for s in v)
                for k, v in classification["representation_classes"].items()
            },
            nt_availability_reason={
                str(k): str(v) for k, v in classification["availability_reason"].items()
            },
            single_box_auto_accept=bool(notices["representation_parser"]["single_box_auto_accept"]),
            period_matching_tolerance_days=int(raw["period_matching_tolerance_days"]),
            filer_category_mapping=tuple(mapping),
            active_if_periodic_within_dates=int(
                raw["sec_reporting_status"]["active_if_periodic_within_dates"]
            ),
            anchor_tolerance_days=int(facts["anchor_tolerance_days"]),
            fy_duration_days=(int(facts["fy_duration_days"][0]), int(facts["fy_duration_days"][1])),
            quarter_duration_days=(
                int(facts["quarter_duration_days"][0]),
                int(facts["quarter_duration_days"][1]),
            ),
            monetary_unit=str(facts["monetary_unit"]),
            required_groups=tuple(str(g) for g in facts["required_groups"]),
            optional_groups=tuple(str(g) for g in facts["optional_groups"]),
            stale_after_hours=int(raw["staleness"]["stale_after_hours"]),
            failure_reason_texts={str(k): str(v) for k, v in raw["failure_reason_codes"].items()},
        )
    except (KeyError, TypeError, ValueError, IndexError):
        rules = None
    if rules is None:
        raise ConfigurationError("invalid availability rules")
    return rules


def load_availability_rules(path: Path | None = None) -> AvailabilityRules:
    return availability_rules_from_mapping(_read_yaml(path or DEFAULT_AVAILABILITY_RULES_PATH))


__all__ = [
    "BASELINE_ELIGIBILITY_RULES_PATH",
    "DEFAULT_AVAILABILITY_RULES_PATH",
    "DEFAULT_ELIGIBILITY_RULES_PATH",
    "NOMINATION_COLUMNS",
    "AvailabilityRules",
    "EligibilityRules",
    "HardRule",
    "KeywordSignal",
    "Nomination",
    "SicDefault",
    "availability_rules_from_mapping",
    "eligibility_rules_from_mapping",
    "load_availability_rules",
    "load_eligibility_rules",
    "load_nominations",
]
