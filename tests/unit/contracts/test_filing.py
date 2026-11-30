"""Filing, artifact, storage and corpus contracts (F §4.3, §4.3a; conventions §3.3; E §3.4)."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from cii.contracts.enums import ArchiveCikStatus, ErrorCode, FormFamily, StageStatus
from cii.contracts.filing import (
    FORM_FAMILY_MEMBERS,
    ArchiveCandidatePlan,
    ArchiveCikResolution,
    ArtifactVerification,
    CorpusManifestRecord,
    CorpusSelectionRules,
    Filing,
    FilingQuery,
    FilingRef,
    ProcessingVersions,
    SourceArtifact,
    StageStatusSet,
    StorageLocation,
    archive_directory_url,
    form_family_of,
    is_amendment_form,
)
from cii.contracts.ids import filing_id_for, issuer_id_for
from tests.unit.contracts.builders import (
    ACCESSION,
    AGENT_CIK,
    CIK_A,
    CIK_B,
    DIRECTORY,
    DOC_URL,
    INDEX_URL,
    NOW,
    SHA,
    SHA2,
    U1,
    U2,
    U3,
    issuer_ref,
)
from tests.unit.contracts.spec_readers import conventions_row_tokens, read

# --- form families (conventions §3.3) ----------------------------------------------------------

# Every form string the FormFamily row of conventions §3.3 lists, with "/A" spelled out where
# the row says "and /A".
SECTION_3_3_FORMS = {
    "10-K": "10-K", "10-K/A": "10-K", "10-KT": "10-K", "10-KT/A": "10-K",
    "10-K405": "10-K", "10-K405/A": "10-K",
    "10-Q": "10-Q", "10-Q/A": "10-Q", "10-QT": "10-Q", "10-QT/A": "10-Q",
    "8-K": "8-K", "8-K/A": "8-K",
    "NT 10-K": "NT", "NT 10-K/A": "NT", "NT 10-Q": "NT", "NT 10-Q/A": "NT",
    "20-F": "20-F", "40-F": "40-F", "6-K": "6-K", "DEF14A": "DEF14A",
    "15-12B": "DEREG", "15-12B/A": "DEREG", "15-12G": "DEREG", "15-12G/A": "DEREG",
    "15-15D": "DEREG", "15-15D/A": "DEREG",
    "25": "DELIST", "25/A": "DELIST", "25-NSE": "DELIST", "25-NSE/A": "DELIST",
}  # fmt: skip


@pytest.mark.parametrize(("form", "family"), sorted(SECTION_3_3_FORMS.items()))
def test_form_family_of_every_form_listed_in_conventions_3_3(form: str, family: str) -> None:
    assert form_family_of(form) is FormFamily(family)
    assert form_family_of(form).value == family


def test_the_table_above_is_the_form_family_row_of_the_conventions() -> None:
    row = next(
        line
        for line in read("00_CONVENTIONS_AND_GLOSSARY.md").splitlines()
        if line.startswith("| `FormFamily` |")
    )
    cell = row.split("|")[2]
    assert set(conventions_row_tokens("FormFamily")) == {f.value for f in FormFamily}
    # "`10-K` (10-K, 10-K/A, ...)": the parenthesized list after each family value.
    for family, listed in re.findall(r"`([^`]+)` \(([^)]*)\)", cell):
        forms = [part.strip() for part in listed.replace(" and /A", "").split(",")]
        for form in forms:
            assert SECTION_3_3_FORMS[form] == family, form
            assert form_family_of(form).value == family
            if "and /A" in listed:
                assert SECTION_3_3_FORMS[form + "/A"] == family
    listed_forms = {
        part.strip()
        for _, listed in re.findall(r"`([^`]+)` \(([^)]*)\)", cell)
        for part in listed.replace(" and /A", "").split(",")
    }
    assert listed_forms <= set(SECTION_3_3_FORMS)


@pytest.mark.parametrize(
    ("form", "family"),
    [
        # Families the row names without a list: the form of that name and its amendment
        # (availability_rules.v1.1 tracked_forms.unsupported_periodic lists 20-F/A and 40-F/A).
        ("20-F/A", "20-F"),
        ("40-F/A", "40-F"),
        ("6-K/A", "6-K"),
        ("DEF 14A", "DEF14A"),  # the spelling EDGAR reports
        ("  10-K  ", "10-K"),  # surrounding whitespace is ignored
    ],
)
def test_form_family_of_documented_interpretations(form: str, family: str) -> None:
    assert form_family_of(form).value == family


@pytest.mark.parametrize(
    "form",
    ["", "S-1", "10-k", "10K", "10-K405/B", "NT 10-D", "NT10-K", "DEFA14A", "PRE 14A", "4",
     "15", "25-NSE/B", "11-K", "8-K12B", "10-KSB", "20FR12B", "SC 13D"],
)  # fmt: skip
def test_everything_else_is_other(form: str) -> None:
    assert form_family_of(form) is FormFamily.OTHER


def test_the_membership_table_is_a_partition_and_never_contains_other() -> None:
    assert FormFamily.OTHER not in FORM_FAMILY_MEMBERS
    assert set(FORM_FAMILY_MEMBERS) == set(FormFamily) - {FormFamily.OTHER}
    all_forms = [form for forms in FORM_FAMILY_MEMBERS.values() for form in forms]
    assert len(all_forms) == len(set(all_forms))
    assert set(SECTION_3_3_FORMS) <= set(all_forms)
    assert FORM_FAMILY_MEMBERS[FormFamily.form_10k] == {
        "10-K", "10-K/A", "10-KT", "10-KT/A", "10-K405", "10-K405/A"
    }  # fmt: skip


@pytest.mark.parametrize(
    ("form", "expected"),
    [("10-K/A", True), ("NT 10-Q/A", True), ("25-NSE/A", True), (" 8-K/A ", True),
     ("10-K", False), ("10-KT", False), ("S-1", False), ("", False), ("/AB", False)],
)  # fmt: skip
def test_is_amendment_form_is_the_slash_a_suffix(form: str, expected: bool) -> None:
    assert is_amendment_form(form) is expected


def test_amendments_and_originals_share_a_family() -> None:
    for forms in FORM_FAMILY_MEMBERS.values():
        for form in forms:
            if is_amendment_form(form):
                assert form[:-2] in forms


# --- StageStatusSet ----------------------------------------------------------------------------


def test_stage_status_set_keeps_the_field_named_validate() -> None:
    stages = StageStatusSet(
        fetch="succeeded", parse="succeeded", validate="failed", index="not_requested"
    )
    assert stages.validate is StageStatus.failed  # the field, not BaseModel.validate
    assert stages.model_dump(mode="json") == {
        "fetch": "succeeded",
        "parse": "succeeded",
        "validate": "failed",
        "index": "not_requested",
    }
    assert StageStatusSet.model_validate(stages.model_dump()) == stages
    with pytest.raises(ValidationError):
        StageStatusSet(fetch="succeeded", parse="succeeded", validate="done", index="skipped")


# --- archive-CIK resolution (G §2.1, C-07) -----------------------------------------------------


def _plan(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "rule_version": "archive_candidates@2.0.0",
        "submitter_cik": AGENT_CIK,
        "candidates": [
            {"ordinal": 1, "cik": CIK_A, "source": "catalogued_link"},
            {"ordinal": 2, "cik": CIK_B, "source": "catalogued_link"},
            {"ordinal": 3, "cik": AGENT_CIK, "source": "submitter_unlinked_probe"},
        ],
        "excluded": [],
    }
    values.update(overrides)
    return values


def _probe(ordinal: int, cik: str, outcome: str, http_status: int | None = 200) -> dict[str, Any]:
    return {
        "ordinal": ordinal,
        "cik": cik,
        "http_status": http_status,
        "outcome": outcome,
        "at": NOW,
    }


def _resolution(**overrides: Any) -> ArchiveCikResolution:
    values: dict[str, Any] = {
        "accession_number": ACCESSION,
        "submitter_cik": AGENT_CIK,
        "status": "verified",
        "archive_cik": CIK_B,
        "submitter_is_filer": False,
        "header_artifact_id": U1,
        "plan": _plan(),
        "probes": [_probe(1, CIK_A, "not_found", 404), _probe(2, CIK_B, "accepted")],
        "error_code": None,
    }
    values.update(overrides)
    return ArchiveCikResolution(**values)


def test_archive_candidate_plan_ordinals_are_one_to_n() -> None:
    plan = ArchiveCandidatePlan(**_plan())
    assert [c.ordinal for c in plan.candidates] == [1, 2, 3]
    assert plan.selected is None
    ArchiveCandidatePlan(**_plan(candidates=[]))  # no candidates is a valid (unresolvable) plan
    for candidates in (
        [{"ordinal": 2, "cik": CIK_A, "source": "catalogued_link"}],
        [
            {"ordinal": 1, "cik": CIK_A, "source": "catalogued_link"},
            {"ordinal": 1, "cik": CIK_B, "source": "catalogued_link"},
        ],
        [
            {"ordinal": 2, "cik": CIK_A, "source": "catalogued_link"},
            {"ordinal": 1, "cik": CIK_B, "source": "catalogued_link"},
        ],
    ):
        with pytest.raises(ValidationError, match="ordinals must be 1..n"):
            ArchiveCandidatePlan(**_plan(candidates=candidates))
    with pytest.raises(ValidationError):
        ArchiveCandidatePlan(**_plan(rule_version="archive_candidates@1.0.0"))


def test_a_verified_resolution_ends_with_the_accepted_probe() -> None:
    resolution = _resolution()
    assert resolution.status is ArchiveCikStatus.verified
    assert resolution.probes[-1].outcome == "accepted"
    assert resolution.archive_cik == resolution.probes[-1].cik


@pytest.mark.parametrize(
    "overrides",
    [
        {"archive_cik": None},
        {"header_artifact_id": None},
        {"probes": []},
        {"probes": [_probe(1, CIK_A, "not_found", 404)]},  # last probe is not accepted
        {"probes": [_probe(1, CIK_A, "header_mismatch"), _probe(2, CIK_B, "transient", 503)]},
        {"archive_cik": CIK_A},  # not the CIK of the accepted probe
    ],
)
def test_verified_needs_archive_cik_header_and_an_accepted_last_probe(
    overrides: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        _resolution(**overrides)


def test_unverified_resolutions() -> None:
    all_rejected = _resolution(
        status="failed",
        archive_cik=None,
        header_artifact_id=None,
        submitter_is_filer=None,
        probes=[
            _probe(1, CIK_A, "not_found", 404),
            _probe(2, CIK_B, "header_mismatch"),
            _probe(3, AGENT_CIK, "not_found", 404),
        ],
        error_code=ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED,
    )
    assert all_rejected.error_code is ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED
    retry = _resolution(
        status="unresolved",
        archive_cik=None,
        header_artifact_id=None,
        submitter_is_filer=None,
        probes=[_probe(1, CIK_A, "not_found", 404), _probe(2, CIK_B, "transient", 503)],
        error_code=ErrorCode.SEC_HTTP_5XX,
    )
    assert retry.probes[-1].outcome == "transient"


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "failed"},  # keeps archive_cik, header and the accepted probe
        {"status": "unresolved", "archive_cik": None, "header_artifact_id": None},  # accepted probe
        {"status": "failed", "header_artifact_id": None, "probes": [_probe(1, CIK_A, "not_found")]},
        {"status": "failed", "archive_cik": None, "probes": [_probe(1, CIK_A, "not_found")]},
    ],
)
def test_archive_evidence_is_set_only_when_verified(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _resolution(**overrides)


@pytest.mark.parametrize(
    "probes",
    [
        # a transient probe aborts the attempt: nothing may follow it
        [_probe(1, CIK_A, "transient", 503), _probe(2, CIK_B, "accepted")],
        # an accepted probe ends the attempt
        [_probe(1, CIK_A, "accepted"), _probe(2, CIK_B, "accepted")],
        [_probe(1, CIK_A, "accepted"), _probe(2, CIK_B, "not_found", 404)],
    ],
)
def test_only_the_last_probe_may_be_accepted_or_transient(probes: list[dict[str, Any]]) -> None:
    with pytest.raises(ValidationError, match="before the last one"):
        _resolution(probes=probes)


# --- Filing ------------------------------------------------------------------------------------


def _filing(**overrides: Any) -> Filing:
    values: dict[str, Any] = {
        "filing_id": filing_id_for(ACCESSION),
        "accession_number": ACCESSION,
        "form": "10-K",
        "form_family": "10-K",
        "is_amendment": False,
        "filing_date": date(2026, 2, 5),
        "report_date": date(2025, 12, 31),
        "items": [],
        "primary_document": "dow-20251231.htm",
        "primary_doc_description": "10-K",
        "is_xbrl": True,
        "is_inline_xbrl": True,
        "submitter_cik": AGENT_CIK,
        "submitter_is_filer": False,
        "archive_cik": CIK_A,
        "archive_cik_status": "verified",
        "linked_issuers": [
            {
                "issuer_id": issuer_id_for(CIK_A),
                "cik": CIK_A,
                "evidence": "submissions_and_header",
                "header_filer_ordinal": 1,
            }
        ],
        "header_filers": [],
        "sec_filing_index_url": INDEX_URL,
        "sec_primary_document_url": DOC_URL,
        "sec_filing_directory_url": DIRECTORY,
        "sec_presence": "listed",
        "amends_filing_id": None,
        "stage_status": {
            "fetch": "succeeded",
            "parse": "succeeded",
            "validate": "succeeded",
            "index": "pending",
        },
        "last_successful_stage": "validate",
        "last_error_code": None,
        "processing_versions": {
            "parser": "html_normalizer@1.0.0",
            "chunkers": ["c2_section_recursive_v1"],
        },
    }
    values.update(overrides)
    return Filing(**values)


UNRESOLVED = {
    "archive_cik": None,
    "archive_cik_status": "unresolved",
    "sec_filing_index_url": None,
    "sec_primary_document_url": None,
    "sec_filing_directory_url": None,
    "submitter_is_filer": None,
}


def test_a_verified_filing_has_urls_in_the_archive_cik_directory() -> None:
    filing = _filing()
    assert filing.form_family is FormFamily.form_10k
    assert filing.sec_filing_directory_url == archive_directory_url(CIK_A, ACCESSION) == DIRECTORY
    assert filing.processing_versions == ProcessingVersions(
        parser="html_normalizer@1.0.0", chunkers=["c2_section_recursive_v1"]
    )
    # The primary document URL may be unknown while the filing is verified.
    assert _filing(sec_primary_document_url=None).sec_primary_document_url is None


def test_an_unresolved_filing_has_no_archive_cik_and_no_urls() -> None:
    filing = _filing(**UNRESOLVED)
    assert filing.archive_cik is None and filing.sec_filing_index_url is None
    assert _filing(**{**UNRESOLVED, "archive_cik_status": "failed"}).archive_cik is None
    assert ProcessingVersions() == ProcessingVersions(
        parser=None, sectioner=None, chunkers=[], serving_index=None
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"archive_cik": None},  # verified without archive_cik
        {"archive_cik_status": "unresolved"},  # archive_cik without verified
        {**UNRESOLVED, "sec_filing_index_url": INDEX_URL},  # URL without archive CIK
        {**UNRESOLVED, "sec_filing_directory_url": DIRECTORY},
        {**UNRESOLVED, "sec_primary_document_url": DOC_URL},
        {"sec_filing_index_url": None},  # verified needs the index URL
        {"sec_filing_directory_url": None},
        # URLs built from the filing agent's CIK (the accession prefix) are rejected.
        {
            "sec_filing_directory_url": DIRECTORY.replace("/29915/", "/1193125/"),
            "sec_filing_index_url": INDEX_URL.replace("/29915/", "/1193125/"),
            "sec_primary_document_url": DOC_URL.replace("/29915/", "/1193125/"),
        },
        {"sec_primary_document_url": DOC_URL.replace("/29915/", "/1193125/")},
        {"sec_filing_index_url": INDEX_URL.replace("000119312526352325", "000119312526352326")},
        {"archive_cik": CIK_B},  # URLs belong to another CIK's directory
        {"submitter_cik": CIK_A},  # not the accession prefix
    ],
)
def test_filing_archive_constraints_mirror_the_ddl(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _filing(**overrides)


def test_filing_ref_defaults_and_filing_query() -> None:
    ref = FilingRef(
        filing_id=filing_id_for(ACCESSION),
        accession_number=ACCESSION,
        form="10-K",
        filing_date=date(2026, 2, 5),
        report_date=None,
        archive_cik=None,
        sec_primary_document_url=None,
        sec_filing_index_url=None,
    )
    assert ref.joint_filers == []
    assert FilingRef(**{**ref.model_dump(), "joint_filers": [issuer_ref(CIK_B)]}).joint_filers
    query = FilingQuery()
    assert query.issuer_ids == [] and query.form_families is None and query.limit is None
    with pytest.raises(ValidationError):
        FilingQuery(limit=0)


# --- artifacts and storage ---------------------------------------------------------------------

HTTP = {
    "sec_source_url": DOC_URL,
    "retrieved_at": NOW,
    "http_status": 200,
    "etag": None,
    "last_modified": None,
    "content_type": "text/html",
}
PRODUCER = {
    "producer_name": "cii.ingestion.html_normalizer",
    "producer_version": "1.0.0",
    "producer_config_hash": SHA2,
}


def _artifact(**overrides: Any) -> SourceArtifact:
    values: dict[str, Any] = {
        "artifact_id": U1,
        "artifact_class": "original",
        "artifact_type": "primary_document",
        "filing_id": filing_id_for(ACCESSION),
        "issuer_id": None,
        "document_name": "dow-20251231.htm",
        "sec_document_type": "10-K",
        "http": HTTP,
        "producer": None,
        "derived_from_artifact_id": None,
        "mime_type": "text/html",
        "byte_size": 1024,
        "sha256": SHA,
        "revision": 1,
        "supersedes_artifact_id": None,
        "status": "verified",
        "primary_location": None,
    }
    values.update(overrides)
    return SourceArtifact(**values)


DERIVED = {
    "artifact_class": "derived",
    "artifact_type": "normalized_document",
    "http": None,
    "producer": PRODUCER,
    "derived_from_artifact_id": U1,
    "mime_type": "text/plain",
}


def test_original_and_derived_artifacts_carry_their_own_provenance() -> None:
    assert _artifact().http is not None
    derived = _artifact(**DERIVED)
    assert derived.producer is not None and derived.http is None
    # Parentless derived types (corpus manifest, evidence pack, ...) need no parent.
    _artifact(**{**DERIVED, "artifact_type": "corpus_manifest", "derived_from_artifact_id": None})


@pytest.mark.parametrize(
    "overrides",
    [
        {"http": None},  # original without HTTP provenance
        {"producer": PRODUCER},  # original with producer provenance
        {**DERIVED, "producer": None},  # derived without producer
        {**DERIVED, "http": HTTP},  # derived with HTTP provenance
        {**DERIVED, "derived_from_artifact_id": None},  # DDL ck_derived_parent
        {**DERIVED, "artifact_type": "chunk_set", "derived_from_artifact_id": None},
        {"byte_size": -1},
        {"revision": 0},
        {"sha256": "xyz"},
    ],
)
def test_source_artifact_provenance_rules(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _artifact(**overrides)


def _location(**overrides: Any) -> StorageLocation:
    key = f"blobs/sha256/ab/{SHA}.gz"
    values: dict[str, Any] = {
        "location_id": U2,
        "artifact_id": U1,
        "provider": "s3",
        "bucket": "cii-artifacts",
        "object_key": key,
        "storage_uri": f"s3://cii-artifacts/{key}",
        "codec": "gzip",
        "stored_byte_size": 512,
        "is_primary": True,
        "retention_class": "permanent_source",
        "status": "active",
        "checksum_verified_at": None,
    }
    values.update(overrides)
    return StorageLocation(**values)


def test_storage_uri_is_the_generated_column_expression() -> None:
    location = _location()
    assert location.storage_uri == f"s3://cii-artifacts/blobs/sha256/ab/{SHA}.gz"
    assert _artifact(primary_location=location).primary_location == location
    for overrides in (
        {"provider": "local"},  # uri says s3
        {"bucket": "other-bucket"},
        {"storage_uri": DOC_URL},  # never an SEC URL
        {"status": "archived"},
    ):
        with pytest.raises(ValidationError):
            _location(**overrides)


def test_artifact_verification_is_consistent() -> None:
    ok = ArtifactVerification(
        artifact_id=U1,
        location_id=U2,
        expected_sha256=SHA,
        actual_sha256=SHA,
        ok=True,
        verified_at=NOW,
        error_code=None,
    )
    assert ok.ok
    ArtifactVerification(
        artifact_id=U1,
        location_id=U2,
        expected_sha256=SHA,
        actual_sha256=SHA2,
        ok=False,
        verified_at=NOW,
        error_code=ErrorCode.STORE_HASH_MISMATCH,
    )
    ArtifactVerification(
        artifact_id=U1,
        location_id=None,
        expected_sha256=SHA,
        actual_sha256=None,
        ok=False,
        verified_at=NOW,
        error_code=ErrorCode.STORE_NOT_FOUND,
    )
    for overrides in (
        {"actual_sha256": SHA2},  # ok with different hashes
        {"error_code": ErrorCode.STORE_HASH_MISMATCH},  # ok with an error code
        {"ok": False},  # failed without an error code although the hashes are equal
    ):
        with pytest.raises(ValidationError):
            ArtifactVerification(**{**ok.model_dump(), **overrides})


# --- corpus ------------------------------------------------------------------------------------


def _rules(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "rules_version": "1.0.0",
        "corpus_start": date(2021, 11, 26),
        "corpus_end": date(2026, 11, 24),
        "classification_in": ["core", "adjacent"],
        "published_tier_in": ["A", "B"],
        "forms": ["10-K", "10-Q", "8-K"],
        "eight_k_items": ["2.02", "8.01"],
        "exhibit_type_patterns": [r"^EX-99(\.[0-9]+)?$"],
        "verified_documents_min": 500,
        "verified_documents_max": 2000,
        "planning_safety_margin": "0.20",
        "min_normalized_chars": 1000,
        "min_normalized_chars_8k_primary": 2000,
    }
    values.update(overrides)
    return values


def test_corpus_selection_rules() -> None:
    rules = CorpusSelectionRules(**_rules())
    assert rules.planning_safety_margin == Decimal("0.20")
    assert (rules.corpus_end - rules.corpus_start).days == 1824  # 1,825 calendar dates
    for overrides in (
        {"corpus_end": date(2021, 11, 25)},
        {"verified_documents_max": 499},
        {"forms": []},
        {"classification_in": ["excellent"]},
    ):
        with pytest.raises(ValidationError):
            CorpusSelectionRules(**_rules(**overrides))


def _manifest(**overrides: Any) -> CorpusManifestRecord:
    values: dict[str, Any] = {
        "corpus_manifest_id": U3,
        "name": "capstone",
        "version": "1",
        "status": "draft",
        "selection_rules": _rules(),
        "planned_document_count": 612,
        "verified_document_count": None,
        "counts_breakdown": None,
        "manifest_artifact_id": None,
        "frozen_at": None,
        "frozen_by": None,
        "created_at": NOW,
    }
    values.update(overrides)
    return CorpusManifestRecord(**values)


FROZEN = {
    "status": "frozen",
    "verified_document_count": 540,
    "manifest_artifact_id": U1,
    "frozen_at": NOW,
    "frozen_by": "cli:owner",
}


def test_a_frozen_corpus_manifest_is_complete() -> None:
    assert _manifest().status == "draft"
    assert _manifest(**FROZEN).verified_document_count == 540
    for missing in ("verified_document_count", "manifest_artifact_id", "frozen_at", "frozen_by"):
        with pytest.raises(ValidationError, match="frozen corpus manifest"):
            _manifest(**{**FROZEN, missing: None})
