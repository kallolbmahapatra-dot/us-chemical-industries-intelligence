"""One company, one research-scope position (``cii.catalogue.companies``; PR #31 review, Correction A).

Several SEC registrants can be one company: co-registrants of one combined 10-K (Dow Inc. and The
Dow Chemical Company), or a subsidiary that files its own 10-K and is recorded as part of its parent
in ``config/issuer_relationships.v1.csv``. The coverage report counts such a company once; the
research scope must give it one position, applied before the cap, while every issuer keeps its own
filings and citations. Only confirmed evidence groups issuers: never a similar name, a proposed or
rejected record, or a database ``subsidiary_of`` record.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from uuid import UUID

from cii.catalogue.companies import (
    ApprovedRelationship,
    FilerOfFiling,
    SameCompanyLink,
    approved_links,
    co_registrant_links,
    confirmed_record_links,
    group_companies,
    load_approved_relationships,
)
from cii.catalogue.models import RelationshipRecord
from cii.catalogue.query import RESEARCH_READY_MAX, RepositoryCatalogueQuery, order_research_ready
from cii.catalogue.readmodel import InMemoryCatalogueReadModel
from cii.contracts.enums import RelationshipStatus, RelationshipType
from cii.contracts.filing import FilingIssuerLink
from cii.contracts.issuer import CatalogueEntry
from tests.fakes.catalogue import FilingSpec, make_filing
from tests.unit.catalogue.support import AVAILABILITY_RULES, NOW, World, cik, make_world
from tests.unit.catalogue.test_query import add

HOLDINGS, CHEMICAL = 9100, 9002  # co-registrants; the header names Holdings first


def _query(world: World, approved: tuple[ApprovedRelationship, ...] = ()) -> RepositoryCatalogueQuery:
    return RepositoryCatalogueQuery(
        read_model=InMemoryCatalogueReadModel(world.repo, filings=world.filings, facts=world.facts),
        repo=world.repo,
        filings=world.filings,
        clock=world.clock,
        stale_after_hours=AVAILABILITY_RULES.stale_after_hours,
        approved_relationships=approved,
    )


def _combined_10k(world: World, first: tuple[UUID, int], second: tuple[UUID, int]) -> str:
    """One indexed 10-K filed by both issuers; the SEC header names ``first`` first."""
    filing = make_filing(
        first[0],
        cik(first[1]),
        FilingSpec("10-K", date(2026, 2, 3), date(2025, 12, 31)),
        index=40,
        indexed=True,
        linked=[(second[0], cik(second[1]))],
    )
    links = [
        FilingIssuerLink(
            issuer_id=link.issuer_id, cik=link.cik, evidence=link.evidence, header_filer_ordinal=n
        )
        for n, link in enumerate(filing.linked_issuers, start=1)
    ]
    world.filings.add(filing.model_copy(update={"linked_issuers": links}))
    return filing.accession_number


def _ids(entries: list[CatalogueEntry]) -> list[UUID]:
    return [e.issuer.issuer_id for e in entries]


def _others(world: World, count: int, *, start: int = 100) -> list[UUID]:
    """Stand-alone research-ready issuers, oldest first (each with its own indexed 10-K)."""
    return [
        add(world, start + n, f"Stand Alone {n:02d} Corp", indexed=True, tracked=date(2026, 6, 1 + n))
        for n in range(count)
    ]


def _co_registrant_world(others: int = 13) -> tuple[World, UUID, UUID, list[UUID]]:
    world = make_world()
    holdings = add(world, HOLDINGS, "Halvorsen Holdings Inc.", tracked=date(2026, 11, 20))
    chemical = add(world, CHEMICAL, "Halvorsen Chemical Company", tracked=date(2026, 11, 20))
    _combined_10k(world, (holdings, HOLDINGS), (chemical, CHEMICAL))
    return world, holdings, chemical, _others(world, others)


def _record(
    subject: UUID, obj: UUID, kind: RelationshipType, status: RelationshipStatus, n: int
) -> RelationshipRecord:
    return RelationshipRecord(
        relationship_id=UUID(int=70_000 + n),
        subject_issuer_id=subject,
        object_issuer_id=obj,
        relationship_type=kind,
        status=status,
        basis="manual",
        recorded_by="owner",
        recorded_at=NOW,
    )


# --- the grouping rules -------------------------------------------------------------------------


def test_co_registrants_are_one_company_represented_by_the_first_filer_in_the_sec_header() -> None:
    a, b, c = UUID(int=1), UUID(int=2), UUID(int=3)
    cik_of = {a: "0000000900", b: "0000000100", c: "0000000300"}
    filers = [
        FilerOfFiling("0000000900-26-000001", date(2026, 2, 3), a, 1),
        FilerOfFiling("0000000900-26-000001", date(2026, 2, 3), b, 2),
        FilerOfFiling("0000000300-26-000001", date(2026, 2, 9), c, None),  # filed alone
    ]
    links = co_registrant_links(filers, cik_of)
    # the header order wins over the lower CIK of the second filer
    assert [(link.keep, link.fold, link.basis) for link in links] == [(a, b, "co_registrant")]
    assert "0000000900-26-000001" in links[0].evidence
    company_of, applied = group_companies(cik_of, links)
    assert company_of == {a: a, b: a, c: c}
    assert applied == links


def test_a_parent_its_co_registrant_and_an_approved_subsidiary_are_one_company() -> None:
    """The Dow pattern: Dow Inc. + The Dow Chemical Company (one 10-K) + Union Carbide (own 10-K)."""
    parent, opco, sub = UUID(int=11), UUID(int=12), UUID(int=13)
    cik_of = {parent: "0001751788", opco: "0000029915", sub: "0000100790"}
    filers = [
        FilerOfFiling("0001751788-26-000018", date(2026, 2, 3), parent, 1),
        FilerOfFiling("0001751788-26-000018", date(2026, 2, 3), opco, 2),
    ]
    approved = [
        ApprovedRelationship("0000100790", "0000029915", "subsidiary_of", "https://www.sec.gov/u.htm", "q")
    ]
    links = [
        *co_registrant_links(filers, cik_of),
        *approved_links(approved, {v: k for k, v in cik_of.items()}),
    ]
    company_of, applied = group_companies(cik_of, links)
    assert set(company_of.values()) == {parent}
    assert [link.basis for link in applied] == ["co_registrant", "subsidiary_of"]


def test_only_confirmed_same_company_records_link_issuers() -> None:
    a, b = UUID(int=21), UUID(int=22)
    C, T = RelationshipStatus, RelationshipType
    unconfirmed = [
        _record(a, b, T.duplicate_of, C.proposed, 1),
        _record(a, b, T.co_registrant_with, C.rejected, 2),
    ]
    assert confirmed_record_links(unconfirmed, [a, b]) == []
    # a confirmed subsidiary (or successor, spin-off, merger) is a distinct company
    distinct = [_record(a, b, kind, C.confirmed, 3) for kind in T if kind not in (T.duplicate_of, T.co_registrant_with)]
    assert confirmed_record_links(distinct, [a, b]) == []
    (link,) = confirmed_record_links([_record(a, b, T.duplicate_of, C.confirmed, 4)], [a, b])
    assert (link.keep, link.fold) == (b, a)  # the object of the record represents the company
    # a record that names an issuer outside the considered set links nothing
    assert confirmed_record_links([_record(a, UUID(int=99), T.duplicate_of, C.confirmed, 5)], [a, b]) == []


def test_a_link_between_issuers_already_grouped_is_not_applied_twice() -> None:
    a, b = UUID(int=31), UUID(int=32)
    link = SameCompanyLink(keep=a, fold=b, basis="co_registrant", evidence="e")
    company_of, applied = group_companies([a, b], [link, link, SameCompanyLink(b, a, "duplicate_of", "e")])
    assert company_of == {a: a, b: a} and applied == [link]


def test_the_repository_relationships_file_carries_sec_evidence_for_every_row() -> None:
    rows = load_approved_relationships()
    assert rows, "config/issuer_relationships.v1.csv is the approved list the coverage report uses"
    for row in rows:
        assert row.subject_cik != row.object_cik
        assert row.evidence_url.startswith("https://www.sec.gov/Archives/edgar/data/")
        assert row.evidence_quote


# --- the research scope -------------------------------------------------------------------------


def test_two_co_registrants_cannot_occupy_two_positions_in_one_research_scope() -> None:
    world, holdings, chemical, others = _co_registrant_world()
    query = _query(world)
    assert query.research_ready_companies()[chemical] == holdings
    entries = query.research_ready_entries()
    assert {holdings, chemical} <= set(_ids(entries))  # both stay research-ready issuers

    before = order_research_ready(entries, [], RESEARCH_READY_MAX)  # no grouping (the old order)
    assert {holdings, chemical} <= set(_ids(before))
    assert len({query.research_ready_companies()[i] for i in _ids(before)}) == 11

    scope = query.research_ready_scope([])
    assert len(scope) == RESEARCH_READY_MAX
    assert holdings in _ids(scope) and chemical not in _ids(scope)
    # the cap is applied after grouping: the freed position goes to the next distinct company
    assert _ids(scope) == [holdings, *reversed(others[-11:])]


def test_a_visitor_selected_member_stands_for_its_company() -> None:
    world, holdings, chemical, others = _co_registrant_world()
    scope = _query(world).research_ready_scope([chemical, holdings, others[0]])
    assert _ids(scope)[:2] == [chemical, others[0]]
    assert holdings not in _ids(scope) and len(scope) == RESEARCH_READY_MAX


def test_industry_scopes_hold_every_distinct_company_when_fewer_than_the_cap_exist() -> None:
    """13 issuers that are 11 companies: all 11 companies, no duplicate padding the scope."""
    world = make_world()
    pairs = []
    for n in (1, 2):
        first = add(world, 9100 + n, f"Pair {n} Holdings", tracked=date(2026, 11, 1))
        second = add(world, 9000 + n, f"Pair {n} Operating", tracked=date(2026, 11, 1))
        world.filings.add(
            make_filing(
                first,
                cik(9100 + n),
                FilingSpec("10-K", date(2026, 2, 3), date(2025, 12, 31)),
                index=50 + n,
                indexed=True,
                linked=[(second, cik(9000 + n))],
            )
        )
        pairs.append((first, second))
    _others(world, 9)
    query = _query(world)
    scope = query.research_ready_scope([])
    companies = query.research_ready_companies()
    assert len(query.research_ready_entries()) == 13
    assert len(scope) == 11 == len({companies[i] for i in _ids(scope)})


def test_distinct_subsidiaries_and_namesakes_are_not_collapsed() -> None:
    world = make_world()
    parent = add(world, 7001, "Norrland Chemicals Inc", indexed=True, tracked=date(2026, 10, 1))
    sub = add(world, 7002, "Norrland Chemicals Holdings Inc", indexed=True, tracked=date(2026, 10, 2))
    namesake = add(world, 7003, "Norrland Chemical Corp", indexed=True, tracked=date(2026, 10, 3))
    # a confirmed subsidiary record in the database does not make them one company for research
    world.repo.save_relationship(
        _record(sub, parent, RelationshipType.subsidiary_of, RelationshipStatus.confirmed, 10)
    )
    query = _query(world)
    assert query.research_ready_companies() == {parent: parent, sub: sub, namesake: namesake}
    assert set(_ids(query.research_ready_scope([]))) == {parent, sub, namesake}


def test_unconfirmed_relationship_records_do_not_group_issuers() -> None:
    world = make_world()
    a = add(world, 7101, "Ostmark Polymers Inc", indexed=True, tracked=date(2026, 10, 1))
    b = add(world, 7102, "Ostmark Polymers LLC", indexed=True, tracked=date(2026, 10, 2))
    world.repo.save_relationship(_record(b, a, RelationshipType.duplicate_of, RelationshipStatus.proposed, 20))
    world.repo.save_relationship(
        _record(a, b, RelationshipType.co_registrant_with, RelationshipStatus.rejected, 21)
    )
    assert set(_ids(_query(world).research_ready_scope([]))) == {a, b}
    # once the owner confirms the record, the two issuers are one company
    world.repo.save_relationship(
        replace(_record(b, a, RelationshipType.duplicate_of, RelationshipStatus.confirmed, 20))
    )
    query = _query(world)
    assert query.research_ready_companies()[b] == a
    assert _ids(query.research_ready_scope([])) == [a]


def test_an_approved_subsidiary_with_its_own_10k_yields_its_place_to_the_parent() -> None:
    """The subsidiary filed more recently, so the company takes its place; the parent represents it."""
    world = make_world()
    others = _others(world, 3)
    parent = add(world, 7201, "Lindqvist Group Inc", indexed=True, tracked=date(2026, 7, 1))
    sub = add(world, 7202, "Lindqvist Pigments Inc", indexed=True, tracked=date(2026, 11, 1))
    approved = (
        ApprovedRelationship(cik(7202), cik(7201), "subsidiary_of", "https://www.sec.gov/x.htm", "q"),
    )
    scope = _query(world, approved).research_ready_scope([])
    assert _ids(scope) == [parent, *reversed(others)]
    # without the approved relationship they are two companies
    assert set(_ids(_query(world).research_ready_scope([]))) == {parent, sub, *others}
