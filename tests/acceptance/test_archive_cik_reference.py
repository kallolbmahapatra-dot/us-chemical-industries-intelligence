"""R-33 acceptance port of ``architecture-design/v0.9.3/tests/test_archive_cik.py`` (C-07; SEC-U-08 (e)-(k)).

Every case and expectation below is the reference test, unchanged. Only the import differs: the names the
reference imports from ``cii_ref.archive_cik`` are bound by the adapter block to the implementation in
``cii.registry.archive`` (``plan_archive_candidates`` / ``select_archive_cik``), which records probe timestamps
from an injected clock (a fixed clock here; the reference provenance carries no timestamps).

Original docstring:

C-07 — deterministic archive-CIK candidate ordering and selection (SEC-U-08 (e)–(k); G §2.1).

Uses the real CIKs observed in evidence E-30/E-31 (Dow Inc. 0001751788, The Dow Chemical Company 0000029915,
filing agent prefix 0001193125) plus synthetic co-registrants. Probe responses are SIMULATED (this environment
cannot reach sec.gov); recorded fixtures replace them at M1 (P-SEC-07).
"""

import itertools
import random
from datetime import UTC, datetime

import pytest

from cii.platform.clock import FixedClock
from cii.registry.archive import ArchiveProbeResult as Probe
from cii.registry.archive import ArchiveSelection as Resolution
from cii.registry.archive import normalize_candidate_cik as normalize_cik
from cii.registry.archive import plan_archive_candidates, select_archive_cik

_CLOCK = FixedClock(datetime(2026, 11, 25, 12, 0, tzinfo=UTC))


def order_archive_candidates(submitter_cik, linked_ciks, *, submitter_known_non_filer=False):
    return plan_archive_candidates(submitter_cik, linked_ciks,
                                   submitter_known_non_filer=submitter_known_non_filer)


def resolve_archive_cik(accession, plan, probe, *, stored=None):
    return select_archive_cik(accession, plan, probe, clock=_CLOCK, stored=stored)


assert Resolution is not None  # imported by the reference test module as well

AGENT = "0001193125"          # filing-agent accession prefix (E-30)
DOW_INC = "0001751788"        # E-31
DOW_CHEM = "0000029915"       # E-31
SYN_C = "0000100000"          # synthetic co-registrant (numeric order differs from unpadded string order vs 99999)
SYN_D = "0000099999"
ACC_AGENT_MULTI = "0001193125-26-900001"   # SYNTHETIC: agent-filed, three co-registrant filers
ACC_SELF_MULTI = "0001751788-26-000147"    # E-31: submitter Dow Inc., filers Dow Inc. + Dow Chemical


def server(accession, filers, *, serving=None, transient=()):
    """Simulated SEC archive: every filer directory serves the header (E-31) unless `serving` restricts it."""
    serving = set(filers) if serving is None else set(serving)
    calls = []

    def probe(cik):
        calls.append(cik)
        if cik in transient:
            return Probe(503, transient=True)
        if cik in serving:
            return Probe(200, accession, tuple(filers))
        return Probe(404)
    probe.calls = calls
    return probe


# (e) deterministic selection with >= 2 valid candidates, database order permuted -----------------------
def test_e_multi_candidate_selection_independent_of_return_order():
    linked = [DOW_CHEM, DOW_INC, SYN_C]
    results = set()
    for perm in itertools.permutations(linked):
        plan = order_archive_candidates(AGENT, list(perm))
        assert [c.cik for c in plan.candidates] == [DOW_CHEM, SYN_C, DOW_INC, AGENT]
        res = resolve_archive_cik(ACC_AGENT_MULTI, plan, server(ACC_AGENT_MULTI, linked))
        results.add((res.archive_cik, tuple(sorted(res.provenance().items(), key=str)).__repr__()))
    assert len(results) == 1                                   # same CIK and identical provenance for all 6 orders
    assert next(iter(results))[0] == DOW_CHEM                  # lowest integer CIK among accepted catalogued filers


def test_e2_randomised_orders_with_duplicates_and_padding():
    linked = [DOW_CHEM, DOW_INC, SYN_C, SYN_D]
    variants = linked + ["29915", 1751788, " 0000100000 ", DOW_CHEM]   # duplicates in other spellings
    rng = random.Random(20261123)
    selected = set()
    for _ in range(200):
        rng.shuffle(variants)
        plan = order_archive_candidates(AGENT, variants)
        selected.add((tuple(c.cik for c in plan.candidates), tuple(map(str, plan.excluded))))
        assert resolve_archive_cik(ACC_AGENT_MULTI, plan, server(ACC_AGENT_MULTI, linked)).archive_cik == DOW_CHEM
    assert len(selected) == 1


def test_e3_submitter_linked_first_then_ascending():
    plan = order_archive_candidates(DOW_INC, [DOW_INC, DOW_CHEM][::-1])
    assert [(c.cik, c.source) for c in plan.candidates] == [(DOW_INC, "submitter_linked"), (DOW_CHEM, "catalogued_link")]
    res = resolve_archive_cik(ACC_SELF_MULTI, plan, server(ACC_SELF_MULTI, [DOW_INC, DOW_CHEM]))
    assert res.archive_cik == DOW_INC and res.submitter_is_filer is True


# (f) submitting agent excluded -------------------------------------------------------------------------
def test_f_agent_never_selected_even_if_its_path_serves_the_header():
    linked = [DOW_CHEM, DOW_INC]
    # hypothetical: the agent path also returns the header (200), but the agent is not a FILER
    probe = server(ACC_AGENT_MULTI, linked, serving=[AGENT])
    res = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, linked), probe)
    assert res.status == "unresolved" and res.archive_cik is None
    assert [a["outcome"] for a in res.attempts] == ["not_found", "not_found", "header_mismatch"]


def test_f2_agent_is_last_and_never_reached_when_a_filer_is_accepted():
    linked = [DOW_INC, DOW_CHEM]
    probe = server(ACC_AGENT_MULTI, linked)
    res = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, linked), probe)
    assert res.archive_cik == DOW_CHEM and AGENT not in probe.calls and res.submitter_is_filer is False


def test_f3_known_non_filer_submitter_is_excluded_from_candidates():
    plan = order_archive_candidates(AGENT, [DOW_CHEM], submitter_known_non_filer=True)
    assert [c.cik for c in plan.candidates] == [DOW_CHEM]
    assert {"value": AGENT, "reason": "known_non_filer_submitter", "role": "submitter"} in plan.excluded


# (g) duplicate candidates ------------------------------------------------------------------------------
def test_g_duplicates_collapsed_and_recorded():
    plan = order_archive_candidates(AGENT, [DOW_CHEM, "29915", 29915, DOW_INC, DOW_INC])
    assert [c.cik for c in plan.candidates] == [DOW_CHEM, DOW_INC, AGENT]
    assert sum(1 for e in plan.excluded if e["reason"] == "duplicate") == 3


# (h) empty candidate set ---------------------------------------------------------------------------------
def test_h_empty_candidate_set_no_probe():
    plan = order_archive_candidates("not-a-cik", [])
    calls = []
    res = resolve_archive_cik(ACC_AGENT_MULTI, plan, lambda cik: calls.append(cik))
    assert res.status == "no_candidates" and calls == [] and res.archive_cik is None


def test_h2_no_catalogued_link_only_submitter_probe():
    plan = order_archive_candidates(AGENT, [])
    assert [(c.cik, c.source) for c in plan.candidates] == [(AGENT, "submitter_unlinked_probe")]
    res = resolve_archive_cik("0001193125-15-118890", plan, server("0001193125-15-118890", ["0001122304"]))
    assert res.status == "unresolved"            # E-30: agent path returns a client error


# (i) invalid candidates ------------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", ["", "0", "0000000000", "12345678901", "12a45", "-29915", None, 3.0, True, "２９９１５"])
def test_i_invalid_candidates_excluded_not_probed(bad):
    assert normalize_cik(bad) is None
    plan = order_archive_candidates(AGENT, [bad, DOW_CHEM])
    assert [c.cik for c in plan.candidates] == [DOW_CHEM, AGENT]
    assert any(e["reason"] == "invalid_cik" for e in plan.excluded)


# (j) tie-breaking and ordering semantics ------------------------------------------------------------------
def test_j_numeric_not_string_ordering():
    # unpadded strings sort '100000' < '99999' lexically; the rule orders by integer value
    plan = order_archive_candidates(AGENT, ["100000", "99999"])
    assert [c.cik for c in plan.candidates[:2]] == [SYN_D, SYN_C]


def test_j2_first_rejected_second_accepted_is_deterministic():
    linked = [DOW_CHEM, DOW_INC]
    probe = server(ACC_AGENT_MULTI, linked, serving=[DOW_INC])   # Dow Chemical path 404, Dow Inc. path 200
    for perm in itertools.permutations(linked):
        res = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, list(perm)), probe)
        assert res.archive_cik == DOW_INC and res.selected.ordinal == 2


def test_j3_transient_failure_aborts_instead_of_skipping():
    linked = [DOW_CHEM, DOW_INC]
    probe = server(ACC_AGENT_MULTI, linked, transient=[DOW_CHEM])
    res = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, linked), probe)
    assert res.status == "retry" and res.archive_cik is None and probe.calls == [DOW_CHEM]   # Dow Inc. NOT probed
    retry = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, linked), server(ACC_AGENT_MULTI, linked))
    assert retry.archive_cik == DOW_CHEM                       # same answer as an undisturbed run


def test_j4_header_mismatch_is_definitive_rejection():
    linked = [DOW_CHEM, DOW_INC]

    def probe(cik):
        if cik == DOW_CHEM:
            return Probe(200, "0000000000-00-000000", (DOW_CHEM,))   # wrong accession in header
        return Probe(200, ACC_AGENT_MULTI, tuple(linked))
    res = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, linked), probe)
    assert res.archive_cik == DOW_INC and res.attempts[0]["outcome"] == "header_mismatch"


# (k) idempotence and provenance ---------------------------------------------------------------------------
def test_k_verified_result_is_never_reprobed_or_changed():
    linked = [DOW_CHEM, DOW_INC]
    first = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, linked), server(ACC_AGENT_MULTI, linked))
    calls = []
    again = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, linked + [SYN_D]),
                                lambda c: calls.append(c), stored=first)
    assert again is first and calls == []


def test_k2_provenance_records_rule_candidates_attempts_and_selection():
    linked = [DOW_INC, DOW_CHEM, "bad"]
    res = resolve_archive_cik(ACC_AGENT_MULTI, order_archive_candidates(AGENT, linked), server(ACC_AGENT_MULTI, linked[:2]))
    p = res.provenance()
    assert p["rule_version"] == "archive_candidates@2.0.0"
    assert p["selected"] == {"cik": DOW_CHEM, "ordinal": 1, "source": "catalogued_link",
                             "basis": "first_accepted_in_canonical_order"}
    assert [c["cik"] for c in p["candidates"]] == [DOW_CHEM, DOW_INC, AGENT]
    assert p["excluded"] == [{"value": "bad", "reason": "invalid_cik", "role": "catalogued_link"}]
    assert p["attempts"] == [{"ordinal": 1, "cik": DOW_CHEM, "http_status": 200, "outcome": "accepted"}]


def test_regression_v092_test_e_did_not_exercise_ordering():
    """0.9.2 SEC-U-08 (e) used the self-filed submission (b): the submitter is first by rule (1), so reversing the
    two rows could not reveal an ordering defect. Here the reversed rows of (b) give the same answer even with the
    ascending sort removed — proving that test alone was insufficient — while (e) above fails without the sort."""
    def unsorted_plan(sub, linked):
        rest = [c for c in linked if c != sub]
        return [sub] + rest if sub in linked else rest + [sub]
    assert unsorted_plan(DOW_INC, [DOW_CHEM, DOW_INC])[0] == unsorted_plan(DOW_INC, [DOW_INC, DOW_CHEM])[0]
    assert unsorted_plan(AGENT, [DOW_INC, DOW_CHEM])[0] != unsorted_plan(AGENT, [DOW_CHEM, DOW_INC])[0]
