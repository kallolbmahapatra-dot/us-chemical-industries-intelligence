"""Coverage report (Fix 1): the company funnel, distinct companies, filings, periods and failures."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from cii.cli.coverage import Query, Relationship, build_report, load_relationships, render_markdown


def _issuer(cik: str, name: str, *, cls: str = "core", status: str = "active", tier: str | None = "A",
            readiness: str = "indexed", us: bool | None = True, entity: str = "operating") -> dict[str, Any]:
    return {
        "issuer_id": uuid4(), "cik": cik, "current_name": name, "classification": cls, "business_category": "specialty_chemicals",
        "us_domiciled": us, "incorporation_jurisdiction": "Delaware" if us else None, "sec_reporting_status": status,
        "published_tier": tier, "tickers": [], "latest_tracked_filing_date": None, "tenk_count": 1, "tenq_count": 3,
        "research_readiness": readiness, "indexed_filing_count": 1 if readiness == "indexed" else 0, "active_fact_count": 10,
        "failure_reasons": [], "entity_type": entity, "current_sic": "2890", "current_sic_description": None,
        "discovery_presence": "present", "last_periodic_filing_date": None,
    }


def _filing(issuer: Mapping[str, Any], accession: str, *, form: str = "10-K", parsed: bool = True,
            filing_id: UUID | None = None, report: date = date(2025, 12, 31), error: str | None = None,
            ordinal: int = 1) -> dict[str, Any]:
    return {
        "filing_id": filing_id or uuid4(), "accession_number": accession, "form": form, "form_family": form, "is_amendment": False,
        "filing_date": date(2026, 2, 1), "report_date": report, "fetch_status": "succeeded",
        "parse_status": "succeeded" if parsed else "not_requested", "index_status": "succeeded" if parsed else "not_requested",
        "last_error_code": error, "quarantined": False, "issuer_id": issuer["issuer_id"], "header_filer_ordinal": ordinal,
    }


def _world() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    dow = _issuer("0001751788", "DOW INC.")
    tdcc = _issuer("0000029915", "DOW CHEMICAL CO", tier="B")
    ucc = _issuer("0000100790", "UNION CARBIDE CORP")
    linde = _issuer("0001707925", "LINDE PLC", us=False)
    facts_only = _issuer("0000000001", "FACTS ONLY CO", readiness="facts_only")
    tier_c = _issuer("0000000002", "TIER C CO", tier="C", readiness="metadata_only")
    review = _issuer("0000000003", "REVIEW CO", cls="review_required", tier="REVIEW_REQUIRED", readiness="metadata_only")
    gone = _issuer("0000000004", "GONE CO", status="deregistered", tier=None, readiness="metadata_only")
    shell = _issuer("0000000005", "SHELL LP", cls="excluded", tier=None, readiness="metadata_only", entity="other")
    catalogue = [dow, tdcc, ucc, linde, facts_only, tier_c, review, gone]
    issuers = [*catalogue, shell]
    combined = uuid4()
    filings = [
        _filing(dow, "0001751788-26-000018", filing_id=combined),
        _filing(tdcc, "0001751788-26-000018", filing_id=combined, ordinal=2),  # one combined 10-K, two filers
        _filing(ucc, "0000100790-26-000004"),
        _filing(linde, "0001707925-26-000007"),
        _filing(facts_only, "0000000001-26-000001", parsed=False, error="FETCH_FAILED"),
        _filing(dow, "0001751788-26-000050", form="10-Q", report=date(2026, 9, 30)),
    ]
    decisions = [
        {"issuer_id": shell["issuer_id"], "decision_basis": "rule", "reason_codes": ["HR_NON_OPERATING"], "decided_by": "rules"},
    ]
    return catalogue, issuers, filings, decisions


def _query(catalogue: list[dict[str, Any]], issuers: list[dict[str, Any]], filings: list[dict[str, Any]],
           decisions: list[dict[str, Any]], chunks: list[dict[str, Any]]) -> Query:
    def run(sql: str, params: Mapping[str, Any]) -> Sequence[Mapping[str, Any]]:
        if "FROM cii.v_catalogue" in sql:
            return catalogue
        if "issuer_eligibility_decision" in sql:
            return decisions
        if "FROM cii.issuer" in sql:
            return issuers
        if "FROM cii.filing f" in sql:
            return filings
        if "index_manifest" in sql:
            return [{"index_id": "c2_v1_e2", "chunker_id": "c2_section_recursive_v1"}]
        if "document_chunk" in sql:
            assert params == {"index_id": "c2_v1_e2", "chunker_id": "c2_section_recursive_v1"}
            return chunks
        raise AssertionError(sql)

    return run


def test_the_funnel_counts_each_step_separately_and_never_mixes_them() -> None:
    catalogue, issuers, filings, decisions = _world()
    report = build_report(_query(catalogue, issuers, filings, decisions, []))
    funnel = report["funnel"]
    assert funnel["discovered"] == 9 and funnel["active_operating"] == 7
    # tier C and review-required issuers are not eligible; the deregistered one is not active
    assert funnel["eligible"] == 5
    assert funnel["eligible_by_domicile"] == {"us": 4, "foreign": 1}
    assert funnel["ingested"] == 4  # FACTS ONLY CO has no parsed filing
    assert funnel["searchable"] == 4
    assert report["exclusions"]["not_active"] == {"deregistered": 1}
    assert report["exclusions"]["not_operating_entity"] == 1
    assert report["exclusions"]["core_adjacent_not_tier_ab"] == {"C": 1}
    assert report["failures"]["filings_with_error"] == {"FETCH_FAILED": 1}


def test_co_registrants_count_once_and_subsidiaries_only_with_evidence() -> None:
    catalogue, issuers, filings, decisions = _world()
    plain = build_report(_query(catalogue, issuers, filings, decisions, []))
    assert plain["funnel"]["distinct_eligible_companies"] == 4  # Dow Inc. + Dow Chemical file one 10-K
    [dup] = plain["same_company"]
    assert (dup["name"], dup["same_company_as"], dup["basis"]) == ("DOW CHEMICAL CO", "DOW INC.", "co_registrant")
    evidenced = Relationship("0000100790", "0000029915", "subsidiary_of", "https://www.sec.gov/x.htm", "a wholly owned subsidiary of TDCC")
    with_rel = build_report(_query(catalogue, issuers, filings, decisions, []), relationships=[evidenced])
    assert with_rel["funnel"]["distinct_eligible_companies"] == 3
    assert with_rel["same_company"][1]["evidence"].startswith('"a wholly owned subsidiary of TDCC"')
    # a relationship to an issuer outside the eligible set changes nothing
    stray = Relationship("0000100790", "0009999999", "subsidiary_of", "u", "q")
    assert build_report(_query(catalogue, issuers, filings, decisions, []), relationships=[stray])["funnel"]["distinct_eligible_companies"] == 4


def test_filing_index_states_come_from_the_serving_index_entries() -> None:
    catalogue, issuers, filings, decisions = _world()
    ucc_filing = next(f for f in filings if f["accession_number"].startswith("0000100790"))
    combined = next(f for f in filings if f["accession_number"] == "0001751788-26-000018")
    chunks = [
        {"filing_id": ucc_filing["filing_id"], "status": "upserted", "error_code": None},
        {"filing_id": ucc_filing["filing_id"], "status": "failed", "error_code": "over_limit_no_safe_split"},
        {"filing_id": combined["filing_id"], "status": "upserted", "error_code": None},
    ]
    report = build_report(_query(catalogue, issuers, filings, decisions, chunks))
    # 5 parsed filings of eligible issuers: combined 10-K (complete), UCC (partial), Linde + Dow 10-Q (no entries)
    assert report["filings"]["ingested_eligible"] == 4
    assert report["filings"]["index_states_of_ingested"] == {"complete": 1, "partial": 1, "not_started": 2}
    periods = report["filings"]["reporting_periods_ingested"]
    assert periods["10-K"]["filings"] == 3 and periods["10-Q"]["latest_period_end"] == "2026-09-30"
    ucc = next(c for c in report["companies"] if c["cik"] == "0000100790")
    assert ucc["index_states"] == {"partial": 1}


def test_markdown_shows_every_funnel_step_and_the_company_table() -> None:
    catalogue, issuers, filings, decisions = _world()
    text = render_markdown(build_report(_query(catalogue, issuers, filings, decisions, [])), title="T")
    for label in ("| **Eligible** | **5**", "| **Ingested** | **4**", "| **Searchable** | **4**", "| **Distinct eligible companies** | **4**"):
        assert label in text
    assert "| Distinct companies, searchable | 3 |" in text  # FACTS ONLY CO is eligible but not searchable
    assert "| 0000000003 | REVIEW CO |" in text  # review-required issuers are listed, marked not eligible
    assert "GONE CO" not in text  # not SEC-active


def test_relationships_file_is_read_with_padded_ciks(tmp_path: Path) -> None:
    path = tmp_path / "rel.csv"
    path.write_text(
        "subject_cik,object_cik,relationship_type,evidence_url,evidence_quote\n100790,29915,subsidiary_of,https://x,quote\n",
        encoding="utf-8",
    )
    assert load_relationships(path) == [Relationship("0000100790", "0000029915", "subsidiary_of", "https://x", "quote")]
    assert load_relationships(tmp_path / "missing.csv") == []


def test_co_registrants_across_years_are_counted_once_and_keep_the_first_header_filer() -> None:
    # Huntsman Corp and Huntsman International file combined 10-Ks through a filing agent, so no
    # CIK prefixes the accession; the first filer in the SEC header represents the company.
    parent = _issuer("0001307954", "Huntsman CORP")
    sub = _issuer("0001089748", "HUNTSMAN INTERNATIONAL LLC")
    y25, y26 = uuid4(), uuid4()
    filings = [
        _filing(parent, "0001437749-25-004205", filing_id=y25, ordinal=2),
        _filing(sub, "0001437749-25-004205", filing_id=y25, ordinal=1),
        _filing(parent, "0001437749-26-004524", filing_id=y26, ordinal=1),
        _filing(sub, "0001437749-26-004524", filing_id=y26, ordinal=2),
    ]
    filings[2]["filing_date"] = filings[3]["filing_date"] = date(2026, 2, 18)
    filings[0]["filing_date"] = filings[1]["filing_date"] = date(2025, 2, 18)
    report = build_report(_query([parent, sub], [parent, sub], filings, [], []))
    assert report["funnel"]["distinct_eligible_companies"] == 1
    [dup] = report["same_company"]
    assert (dup["name"], dup["same_company_as"]) == ("HUNTSMAN INTERNATIONAL LLC", "Huntsman CORP")
    assert "0001437749-26-004524" in dup["evidence"]  # the latest combined report is cited


def test_distinct_companies_are_split_by_classification_source_and_searchability() -> None:
    """The core versus adjacent breakdown counts a company once, by the issuer that represents it."""
    parent = _issuer("0000059255", "VALHI INC", cls="core")
    kronos = _issuer("0001257640", "KRONOS WORLDWIDE INC", cls="core")
    paint = _issuer("0000089800", "SYNTHETIC PAINT CO", cls="adjacent")
    paint.update(current_sic="5200", discovery_presence="nominated", business_category="paints_coatings")
    molder = _issuer("0001026655", "SYNTHETIC COMPOUNDS INC", cls="adjacent", readiness="facts_only")
    molder.update(current_sic="3089", business_category="plastics_conversion")
    catalogue = [parent, kronos, paint, molder]
    filings = [
        _filing(parent, "0000059255-26-000010"), _filing(kronos, "0001257640-26-000011"),
        _filing(paint, "0000089800-26-000008"), _filing(molder, "0001026655-26-000009", parsed=False),
    ]
    relationship = Relationship("0001257640", "0000059255", "subsidiary_of", "https://www.sec.gov/x.htm", "majority-owned subsidiary")
    report = build_report(_query(catalogue, catalogue, filings, [], []), relationships=[relationship])
    funnel = report["funnel"]
    assert (funnel["eligible"], funnel["distinct_eligible_companies"]) == (4, 3)
    assert funnel["eligible_by_classification"] == {"adjacent": 2, "core": 2}
    assert funnel["distinct_by_classification"] == {"adjacent": 2, "core": 1}  # Valhi and Kronos are one core company
    assert (funnel["distinct_ingested_companies"], funnel["distinct_searchable_companies"]) == (2, 2)
    assert funnel["eligible_by_discovery_source"] == {"sic_2800_2899": 2, "nominated": 1, "supplemental_sic": 1}
    assert funnel["eligible_by_business_category"]["adjacent/paints_coatings"] == 1
    rows = {c["cik"]: c for c in report["companies"]}
    assert rows["0001257640"]["same_company_as"] == "VALHI INC" and rows["0000059255"]["same_company_as"] is None
    assert rows["0000089800"]["discovery_source"] == "nominated" and rows["0001026655"]["discovery_source"] == "supplemental_sic"
    text = render_markdown(report, title="T")
    assert "| adjacent / plastics_conversion | 1 |" in text and "| VALHI INC |" in text
