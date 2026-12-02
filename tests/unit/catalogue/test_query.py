"""``CatalogueQuery``: flags, search, profile, mention resolution and ADR-0017 D-04 ordering."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from cii.catalogue.models import (
    AliasRecord,
    StoredAvailabilityRun,
    TickerObservationRecord,
    TickerPlan,
)
from cii.catalogue.normalize import normalized_name
from cii.catalogue.query import RESEARCH_READY_MAX
from cii.contracts.app_views import CatalogueSearch
from cii.contracts.enums import (
    BusinessCategory,
    IndustryClassification,
    PublishedTier,
    SecReportingStatus,
)
from cii.contracts.errors import ToolInputError
from cii.contracts.filing import FilingRef
from cii.contracts.ids import filing_id_for, issuer_id_for
from cii.platform.clock import FixedClock
from cii.xbrl.concept_groups import default_projection
from tests.fakes.catalogue import FilingSpec, accession_for, make_filing
from tests.fakes.xbrl import CompanyFactsBuilder, FactItem, companyfacts_json
from tests.unit.catalogue.support import (
    GROUPS,
    NOW,
    World,
    availability_result,
    cik,
    issuer_record,
    make_world,
)

C = IndustryClassification


def add(
    world: World,
    n: int,
    name: str,
    *,
    classification: C = C.core,
    tier: PublishedTier | None = PublishedTier.A,
    status: SecReportingStatus = SecReportingStatus.active,
    us: bool | None = True,
    indexed: bool = False,
    facts: bool = False,
    tracked: date | None = date(2026, 11, 1),
    tickers: tuple[str, ...] = (),
    former: tuple[str, ...] = (),
    category: BusinessCategory = BusinessCategory.plastics_resins_elastomers,
    checked: timedelta = timedelta(hours=1),
) -> UUID:
    c = cik(n)
    rec = issuer_record(
        c,
        name,
        classification=classification,
        sec_reporting_status=status,
        us_domiciled=us,
        business_category=category,
    )
    world.repo.save_issuer(rec)
    issuer_id = rec.issuer_id
    if tier is not None:
        result = availability_result(
            issuer_id, c, run_id=UUID(int=10_000 + n), check_time=NOW - checked, tier=tier
        )
        if tracked is not None:
            ref = FilingRef(
                filing_id=filing_id_for(accession_for(c, 99)),
                accession_number=accession_for(c, 99),
                form="10-Q",
                filing_date=tracked,
                report_date=None,
                archive_cik=None,
                sec_primary_document_url=None,
                sec_filing_index_url=None,
            )
            result = result.model_copy(update={"latest_tracked": ref})
        world.repo.save_availability(StoredAvailabilityRun(result=result))
    if indexed:
        world.filings.add(
            make_filing(
                issuer_id,
                c,
                FilingSpec("10-K", date(2026, 2, 20), date(2025, 12, 31)),
                indexed=True,
            )
        )
    if facts:
        doc = (
            CompanyFactsBuilder(c)
            .add(
                FactItem(
                    "us-gaap",
                    "Assets",
                    "USD",
                    date(2025, 12, 31),
                    Decimal(1),
                    accession_for(c, 1),
                    date(2026, 2, 20),
                )
            )
            .doc()
        )
        world.facts.load_companyfacts(
            issuer_id,
            companyfacts_json(doc, snapshot_artifact_id=UUID(int=n)),
            default_projection(GROUPS),
        )
    if tickers:
        world.repo.apply_ticker_plan(
            issuer_id,
            TickerPlan(
                touch=(),
                close=(),
                observed_at=NOW,
                insert=tuple(
                    TickerObservationRecord(
                        observation_id=UUID(int=50_000 + n * 10 + i),
                        issuer_id=issuer_id,
                        ticker=t,
                        exchange="NYSE",
                        source="submissions_api",
                        first_observed_at=NOW,
                        last_observed_at=NOW,
                        is_current=True,
                    )
                    for i, t in enumerate(tickers)
                ),
            ),
        )
    names = [("current_name", name), *(("former_name", f) for f in former)]
    world.repo.save_aliases(
        [
            AliasRecord(
                issuer_id=issuer_id,
                alias_type=kind,
                name=value,
                normalized_name=normalized_name(value),
                sec_valid_from=date(2000, 1, 1) if kind == "former_name" else None,
                sec_valid_to=None,
                source="submissions_api",
                first_observed_at=NOW,
                last_observed_at=NOW,
            )
            for kind, value in names
        ]
    )
    return issuer_id


# --- flags --------------------------------------------------------------------------------------


def test_flags_follow_the_glossary_definitions() -> None:
    world = make_world()
    ready = add(world, 1, "Ready Resins Inc", indexed=True, facts=True)
    facts_only = add(world, 2, "Facts Only Corp", facts=True, tier=PublishedTier.B)
    tier_c = add(world, 3, "Tier C Corp", tier=PublishedTier.C, indexed=True)
    inactive = add(world, 4, "Dormant Corp", status=SecReportingStatus.inactive, indexed=True)
    review = add(world, 5, "Unclear Corp", classification=C.review_required, indexed=True)
    stale = add(world, 6, "Stale Corp", indexed=True, checked=timedelta(hours=49))
    entries = {
        e.issuer.issuer_id: e
        for e in (
            world.query.get_entry(i) for i in (ready, facts_only, tier_c, inactive, review, stale)
        )
    }
    r = entries[ready]
    assert (r.selectable, r.chat_enabled, r.calc_enabled, r.research_readiness) == (
        True,
        True,
        True,
        "indexed",
    )
    assert not r.is_stale and r.last_attempt_status == "succeeded"
    f = entries[facts_only]
    assert (f.selectable, f.chat_enabled, f.calc_enabled, f.research_readiness) == (
        True,
        False,
        True,
        "facts_only",
    )
    for blocked in (tier_c, inactive, review):
        assert not entries[blocked].selectable and not entries[blocked].chat_enabled
    s = entries[stale]
    assert s.is_stale and s.selectable  # stale issuers stay selectable (G §5.8)
    never = add(world, 7, "Never Checked Corp", tier=None)
    n = world.query.get_entry(never)
    assert n.is_stale and n.published_tier is None and not n.selectable
    assert n.research_readiness == "metadata_only"


def test_get_entry_by_cik_and_unknown_issuers() -> None:
    world = make_world()
    issuer_id = add(world, 42, "Answer Chemicals Inc")
    assert world.query.get_entry("42").issuer.issuer_id == issuer_id
    assert world.query.get_entry(cik(42)) == world.query.get_entry(issuer_id)
    with pytest.raises(ToolInputError):
        world.query.get_entry("43")
    with pytest.raises(ToolInputError):
        world.query.get_entry("not-a-cik")
    with pytest.raises(ToolInputError):
        world.query.get_profile(UUID(int=1))


# --- search -------------------------------------------------------------------------------------


def search_world() -> World:
    world = make_world()
    add(world, 1, "beta Polymers Inc", tickers=("BETA",))
    add(
        world,
        2,
        "Alpha Coatings Corp",
        classification=C.adjacent,
        tier=PublishedTier.B,
        category=BusinessCategory.paints_coatings,
        former=("Old Paint Co",),
    )
    add(world, 3, "Alpha Coatings Corp", classification=C.adjacent)  # same name: CIK breaks the tie
    add(world, 4, "Gamma Pharma Corp", classification=C.excluded)
    add(
        world,
        5,
        "Delta Unclear Corp",
        classification=C.review_required,
        tier=PublishedTier.REVIEW_REQUIRED,
    )
    add(world, 6, "Epsilon Foreign Plc", us=None)
    add(world, 7, "Zeta Dormant Corp", status=SecReportingStatus.inactive)
    add(world, 8, "Eta Tier C Corp", tier=PublishedTier.C)
    add(world, 9, "Theta Indexed Corp", indexed=True)
    return world


def ciks(page) -> list[str]:  # type: ignore[no-untyped-def]
    return [e.issuer.cik for e in page.items]


def test_default_search_and_stable_name_then_cik_order() -> None:
    world = search_world()
    page = world.query.search(CatalogueSearch())
    assert ciks(page) == [cik(2), cik(3), cik(1), cik(9)]
    assert page.total == 4 and page.page == 1


def test_excluded_and_review_required_only_when_requested() -> None:
    world = search_world()
    everything = CatalogueSearch(
        classifications=list(C),
        tiers=list(PublishedTier),
        include_inactive=True,
        include_foreign_domiciled=True,
    )
    assert world.query.search(everything).total == 9
    review = world.query.search(
        CatalogueSearch(classifications=[C.review_required], tiers=[PublishedTier.REVIEW_REQUIRED])
    )
    assert ciks(review) == [cik(5)]
    excluded = world.query.search(CatalogueSearch(classifications=[C.excluded]))
    assert ciks(excluded) == [cik(4)]


def test_search_filters() -> None:
    world = search_world()
    q = world.query.search
    assert ciks(q(CatalogueSearch(include_foreign_domiciled=True))) == [
        cik(2),
        cik(3),
        cik(1),
        cik(6),
        cik(9),
    ]
    assert cik(7) in ciks(q(CatalogueSearch(include_inactive=True)))
    assert ciks(q(CatalogueSearch(tiers=[PublishedTier.C]))) == [cik(8)]
    assert ciks(q(CatalogueSearch(business_categories=[BusinessCategory.paints_coatings]))) == [
        cik(2)
    ]
    assert ciks(q(CatalogueSearch(readiness=["indexed"]))) == [cik(9)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("alpha", [cik(2), cik(3)]),
        ("old paint", [cik(2)]),
        ("beta", [cik(1)]),
        ("BET", [cik(1)]),
        ("3", [cik(3)]),
        ("0000000009", [cik(9)]),
        ("nothing", []),
    ],
)
def test_text_search_over_names_former_names_tickers_and_cik(
    text: str, expected: list[str]
) -> None:
    assert ciks(search_world().query.search(CatalogueSearch(text=text))) == expected


def test_pagination() -> None:
    world = search_world()
    first = world.query.search(CatalogueSearch(page_size=3))
    second = world.query.search(CatalogueSearch(page_size=3, page=2))
    beyond = world.query.search(CatalogueSearch(page_size=3, page=3))
    assert ciks(first) == [cik(2), cik(3), cik(1)] and ciks(second) == [cik(9)]
    assert beyond.items == [] and beyond.total == 4


# --- profile ------------------------------------------------------------------------------------


def test_profile_combines_entry_observations_decisions_and_availability() -> None:
    world = make_world()
    issuer_id = add(
        world, 11, "Profile Resins Inc", indexed=True, tickers=("PRI",), former=("Prior Name Inc",)
    )
    other = add(world, 12, "Joint Filer Inc")
    world.filings.add(
        make_filing(
            issuer_id,
            cik(11),
            FilingSpec("8-K", date(2026, 6, 1), None, ("2.02",)),
            index=7,
            indexed=True,
            linked=[(other, cik(12))],
        )
    )
    world.eligibility.evaluate(issuer_id)
    profile = world.query.get_profile(issuer_id)
    assert profile.entry.issuer.issuer_id == issuer_id
    assert [a.name for a in profile.former_names] == ["Prior Name Inc"]
    assert [t.ticker for t in profile.ticker_observations] == ["PRI"]
    assert profile.eligibility is not None and profile.eligibility.classification is C.core
    assert profile.availability is not None
    assert profile.availability.expected_coverage_status.value == "current"
    assert profile.indexed_document_count == 2
    joint = next(f for f in profile.indexed_filings if f.form == "8-K")
    assert [j.cik for j in joint.joint_filers] == [cik(12)]


# --- mentions -----------------------------------------------------------------------------------


def mention_world() -> tuple[World, dict[str, UUID]]:
    world = make_world()
    ids = {
        "norden": add(world, 4001, "Norden Inc", tickers=("NRD",)),
        "nordenchem": add(world, 4002, "The Norden Chemical Company", tickers=("NRDC",)),
        "valoris": add(
            world, 4003, "Valoris Corp /DE/", tickers=("VX",), former=("Kestrel Valoris Corp",)
        ),
        "a": add(world, 1, "A Corp", tickers=("A",)),
        "twin1": add(world, 2, "Twin Materials Inc"),
        "twin2": add(world, 3, "Twin Materials LLC"),
    }
    return world, ids


def spans(mentions) -> list[tuple[str, str]]:  # type: ignore[no-untyped-def]
    return [(m.matched_text, m.issuer.cik) for m in mentions]


def test_names_tickers_and_ciks_are_resolved_deterministically() -> None:
    world, _ids = mention_world()
    text = "Compare Norden Chemical with VX and CIK 4001."
    assert spans(world.query.resolve_mentions(text, [])) == [
        ("Norden Chemical", cik(4002)),
        ("VX", cik(4003)),
        ("CIK 4001", cik(4001)),
    ]
    assert world.query.resolve_mentions(text, []) == world.query.resolve_mentions(text, [])


def test_former_names_and_the_longest_span_win() -> None:
    world, _ids = mention_world()
    assert spans(world.query.resolve_mentions("What did Kestrel Valoris report?", [])) == [
        ("Kestrel Valoris", cik(4003)),
    ]
    assert spans(world.query.resolve_mentions("norden inc and Norden", [])) == [
        ("norden", cik(4001)),
        ("Norden", cik(4001)),
    ]


def test_ambiguous_span_yields_one_mention_per_issuer() -> None:
    world, _ids = mention_world()
    mentions = world.query.resolve_mentions("How is Twin Materials doing?", [])
    assert spans(mentions) == [("Twin Materials", cik(2)), ("Twin Materials", cik(3))]
    assert mentions[0].char_start == mentions[1].char_start


def test_scope_limits_the_candidates_and_short_tickers_need_a_dollar() -> None:
    world, ids = mention_world()
    assert spans(world.query.resolve_mentions("Twin Materials", [ids["twin2"]])) == [
        ("Twin Materials", cik(3))
    ]
    assert world.query.resolve_mentions("A good year for resins", []) == []
    assert spans(world.query.resolve_mentions("What about $A?", [])) == [("$A", cik(1))]
    assert world.query.resolve_mentions("vx nrd", [ids["valoris"]]) == []  # tickers are upper case


# --- ADR-0017 D-04 ------------------------------------------------------------------------------


def d04_world() -> tuple[World, list[UUID]]:
    world = make_world()
    ids = [
        add(
            world,
            100 + n,
            f"Ready {n:02d} Corp",
            indexed=True,
            tracked=date(2026, 1, 1) + timedelta(days=n),
        )
        for n in range(15)
    ]
    return world, ids


def test_selected_issuers_come_first_in_the_users_order() -> None:
    world, ids = d04_world()
    selected = [ids[3], ids[0], ids[7]]
    scope = world.query.research_ready_scope(selected)
    assert [e.issuer.issuer_id for e in scope[:3]] == selected
    assert len(scope) == RESEARCH_READY_MAX == 12
    rest = [e.issuer.issuer_id for e in scope[3:]]
    assert rest == [ids[n] for n in (14, 13, 12, 11, 10, 9, 8, 6, 5)]  # most recent first


def test_ties_break_by_cik_and_missing_dates_go_last() -> None:
    world = make_world()
    late = add(world, 300, "Same Day B Corp", indexed=True, tracked=date(2026, 5, 1))
    early = add(world, 200, "Same Day A Corp", indexed=True, tracked=date(2026, 5, 1))
    undated = add(world, 100, "No Date Corp", indexed=True, tracked=None)
    newest = add(world, 400, "Newest Corp", indexed=True, tracked=date(2026, 6, 1))
    scope = world.query.research_ready_scope([])
    assert [e.issuer.issuer_id for e in scope] == [newest, early, late, undated]


def test_non_research_ready_issuers_are_excluded_even_when_selected() -> None:
    world, ids = d04_world()
    not_indexed = add(world, 900, "Facts Only Corp", facts=True, tracked=date(2026, 12, 1))
    tier_c = add(
        world, 901, "Tier C Corp", indexed=True, tier=PublishedTier.C, tracked=date(2026, 12, 1)
    )
    review = add(world, 902, "Review Corp", indexed=True, classification=C.review_required)
    scope = world.query.research_ready_scope([not_indexed, tier_c, review, ids[1], ids[1]], limit=3)
    assert [e.issuer.issuer_id for e in scope] == [ids[1], ids[14], ids[13]]
    assert all(e.chat_enabled for e in scope)


def test_limit_is_capped_at_twelve_and_must_be_positive() -> None:
    world, _ids = d04_world()
    assert len(world.query.research_ready_scope([], limit=50)) == 12
    assert len(world.query.research_ready_scope([], limit=2)) == 2
    with pytest.raises(ToolInputError):
        world.query.research_ready_scope([], limit=0)


def test_clock_drives_staleness_in_entries() -> None:
    world = make_world()
    issuer_id = add(world, 1, "Clocked Corp", checked=timedelta(hours=1))
    assert not world.query.get_entry(issuer_id).is_stale
    assert isinstance(world.clock, FixedClock)
    world.clock.advance(timedelta(hours=48))
    assert world.query.get_entry(issuer_id).is_stale
    assert issuer_id == issuer_id_for(cik(1))


def test_every_research_ready_issuer_is_listed_without_the_cap_in_recency_order() -> None:
    """The pool an industry question chooses from when there are more issuers than the cap."""
    world, ids = d04_world()
    add(world, 900, "Facts Only Corp", facts=True, tracked=date(2026, 12, 1))
    add(world, 901, "Tier C Corp", indexed=True, tier=PublishedTier.C, tracked=date(2026, 12, 1))
    add(world, 902, "Review Corp", indexed=True, classification=C.review_required)
    entries = world.query.research_ready_entries()
    assert [e.issuer.issuer_id for e in entries] == list(reversed(ids))  # all 15, most recent first
    assert len(entries) > RESEARCH_READY_MAX
    # the capped scope is a prefix of it when nothing is selected
    assert world.query.research_ready_scope([]) == entries[:RESEARCH_READY_MAX]


def test_a_namesake_that_no_longer_reports_neither_shadows_a_live_name_nor_is_replaced() -> None:
    """A census catalogue holds deregistered namesakes; they must not make a live name ambiguous.

    But a company the question names by its own name is that company, even when it no longer
    reports: it stays a mention (the question is then clarified), and is never replaced by a live
    issuer whose name is a prefix of it. (Closure pass 2026-11-29: this test previously expected
    "Halden Gases" and "CIK 5002" to resolve to Halden plc, which answered about the wrong company.)
    """
    world = make_world()
    live = add(world, 5001, "Halden plc", tickers=("HLD",))
    deregistered = add(world, 5002, "Halden Inc", status=SecReportingStatus.deregistered)
    gases = add(world, 5003, "Halden Gases Co", status=SecReportingStatus.inactive)
    never = add(world, 5004, "Orrin Fertilizers Inc", status=SecReportingStatus.never_periodic)
    add(world, 5005, "Orrin Fertilizers Holdings Inc")
    # the shared short name: the deregistered "Halden Inc" gives way to the reporting "Halden plc"
    assert spans(world.query.resolve_mentions("How does Halden supply gases?", [])) == [("Halden", cik(5001))]
    assert spans(world.query.resolve_mentions("What does HLD report?", [])) == [("HLD", cik(5001))]
    # the longer name and the CIK the question uses are their own (non-reporting) issuers
    named = world.query.resolve_mentions("Halden Gases and CIK 5002", [])
    assert [(m.matched_text, m.issuer.issuer_id) for m in named] == [("Halden Gases", gases), ("CIK 5002", deregistered)]
    assert live not in {m.issuer.issuer_id for m in named}
    # words that begin a reporting issuer's name are never taken as the non-reporting issuer they also
    # name in full. They are the short name of the reporting issuer: "Orrin Fertilizers" names the
    # reporting "Orrin Fertilizers Holdings". (Changed 2026-12-02: this asserted that nobody is named,
    # and a question that named nobody was answered without the company it asked about: live, "Compare
    # Dow and Eastman" covered Dow alone.)
    assert spans(world.query.resolve_mentions("What does Orrin Fertilizers produce?", [])) == [
        ("Orrin Fertilizers", cik(5005))
    ]
    # census case (EDGAR, 2026-11-29): the former "Eastman Co" (core name "Eastman") next to the
    # reporting "Eastman Chemical Co": "Eastman" never resolves to the former company, and is the
    # short name of the reporting one
    add(world, 5006, "Eastman Chemical Co")
    add(world, 5007, "Eastman Co", status=SecReportingStatus.inactive)
    assert spans(world.query.resolve_mentions("What does Eastman say about PFAS?", [])) == [("Eastman", cik(5006))]
    assert spans(world.query.resolve_mentions("What does Eastman Chemical say?", [])) == [("Eastman Chemical", cik(5006))]
    # an explicit scope is matched as given, whatever the issuers' reporting status
    assert spans(world.query.resolve_mentions("Orrin Fertilizers", [never])) == [("Orrin Fertilizers", cik(5004))]


def test_possessives_and_short_names_of_reporting_issuers_are_mentions() -> None:
    """Live acceptance 2026-12-02: "Compare Dow and Eastman Chemical's revenue" covered Dow alone and
    "Evaluate LyondellBasell's financial health" was answered about twelve other companies: the
    possessive was read as part of the name (CHEMICALS, LYONDELLBASELLS) and a company's everyday
    short name never matched its legal name."""
    world = make_world()
    add(world, 6001, "Dow Inc.")
    add(world, 6002, "Eastman Chemical Co")
    add(world, 6003, "LyondellBasell Industries N.V.")
    add(world, 6004, "DuPont de Nemours, Inc.")
    add(world, 6005, "Air Products & Chemicals, Inc.")
    add(world, 6006, "McDonald's Corp")
    q = world.query
    assert spans(q.resolve_mentions("Compare Dow and Eastman Chemical's revenue", [])) == [
        ("Dow", cik(6001)),
        ("Eastman Chemical", cik(6002)),
    ]
    assert spans(q.resolve_mentions("Evaluate LyondellBasell's financial health", [])) == [
        ("LyondellBasell", cik(6003))
    ]
    assert spans(q.resolve_mentions("LyondellBasell’s debt and DuPont's segments", [])) == [
        ("LyondellBasell", cik(6003)),
        ("DuPont", cik(6004)),
    ]
    assert spans(q.resolve_mentions("How do Air Products' gases ship?", [])) == [("Air Products", cik(6005))]
    assert spans(q.resolve_mentions("Dow's revenue", [])) == [("Dow", cik(6001))]
    # a name whose own spelling ends in 's still matches as written
    assert spans(q.resolve_mentions("What did McDonald's report?", [])) == [("McDonald's", cik(6006))]


def test_short_names_need_a_proper_noun_and_a_distinctive_word() -> None:
    world = make_world()
    add(world, 6101, "Minerals Technologies Inc")
    add(world, 6102, "Origin Materials, Inc.")
    add(world, 6103, "Kronos Worldwide Inc")
    q = world.query
    assert q.resolve_mentions("Which critical minerals and technologies matter?", []) == []
    assert q.resolve_mentions("Origin of the raw materials", []) == []  # generic first word
    assert q.resolve_mentions("what does kronos make?", []) == []  # not written as a name
    assert spans(q.resolve_mentions("What does Kronos make?", [])) == [("Kronos", cik(6103))]
    assert spans(q.resolve_mentions("Minerals Technologies revenue", [])) == [
        ("Minerals Technologies", cik(6101))
    ]


def test_a_short_name_two_reporting_issuers_share_is_ambiguous_and_an_exact_name_wins() -> None:
    world = make_world()
    add(world, 6201, "Westlake Corp")
    add(world, 6202, "Westlake Chemical Partners LP")
    add(world, 6203, "Halcyon Polymers Inc")
    add(world, 6204, "Halcyon Resins Inc")
    q = world.query
    # "Westlake" is Westlake Corp's own core name: the exact name wins over the partnership's prefix
    assert spans(q.resolve_mentions("What does Westlake say?", [])) == [("Westlake", cik(6201))]
    # "Halcyon" begins two reporting issuers' names: both are mentioned (ambiguous, clarified later)
    assert spans(q.resolve_mentions("What does Halcyon say?", [])) == [
        ("Halcyon", cik(6203)),
        ("Halcyon", cik(6204)),
    ]
    # an explicit scope is matched by full names only
    assert q.resolve_mentions("What does Halcyon say?", [issuer_id_for(cik(6203))]) == []


def test_production_namesakes_do_not_turn_common_words_into_companies() -> None:
    """Names from the production census catalogue (2026-12-02) that a looser short-name rule would
    have matched: a former name ("China Green Agriculture"), common words and places ("Union",
    "Gulf", "Standard"), and a former DuPont name held by another issuer (EIDP)."""
    world = make_world()
    add(world, 7001, "Enlightify Inc.", former=("China Green Agriculture, Inc.",))
    add(world, 7002, "UNION CARBIDE CORP /NEW/")
    add(world, 7003, "GULF RESOURCES, INC.")
    add(world, 7004, "STANDARD LITHIUM LTD.")
    add(world, 7005, "DuPont de Nemours, Inc.")
    add(world, 7006, "EIDP, Inc.", former=("DUPONT E I DE NEMOURS & CO",))
    add(world, 7007, "Eastman Chemical Co")
    add(world, 7008, "Eastman Co", status=SecReportingStatus.inactive)
    add(world, 7009, "Dow Inc.")
    add(world, 7010, "Dow Chemical Co /DE/")
    q = world.query
    assert q.resolve_mentions("What do companies say about China tariffs and the European Union?", []) == []
    assert q.resolve_mentions("How do Gulf Coast producers describe natural gas costs?", []) == []
    assert q.resolve_mentions("What does a Standard grade mean here?", []) == []
    assert spans(q.resolve_mentions("Show the latest annual filing for DuPont.", [])) == [("DuPont", cik(7005))]
    assert spans(q.resolve_mentions("How is Union Carbide related to Dow?", [])) == [
        ("Union Carbide", cik(7002)),
        ("Dow", cik(7009)),
    ]
    assert spans(q.resolve_mentions("Compare the operating margins of Dow and Eastman.", [])) == [
        ("Dow", cik(7009)),
        ("Eastman", cik(7007)),
    ]
    # the former name is still matched in full
    assert spans(q.resolve_mentions("What did China Green Agriculture sell?", [])) == [
        ("China Green Agriculture", cik(7001))
    ]
