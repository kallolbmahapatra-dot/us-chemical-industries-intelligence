"""Industry research over more research-ready issuers than the scope cap (``cii.agents.industry_scope``).

With a hundred research-ready issuers and a cap of twelve, the issuers of an industry question must
be the ones whose filings match it, not the ones that filed last. The cap, the 12-issuer retrieval
filter and the owner-approved order for a catalogue that fits the cap are unchanged.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from cii.agents.industry_scope import RETRIEVAL_BATCH, rank_by_relevance
from cii.contracts.agent import INDUSTRY_SCOPE_MAX_ISSUERS, QueryFilters
from cii.contracts.enums import ErrorCode, FormFamily, RunStatus
from cii.contracts.errors import IndexingError
from cii.contracts.issuer import IssuerRef
from cii.contracts.retrieval import RetrievalRequest, RetrievalResult, RetrievalScores
from tests.fakes.agents import DOW, LYB, Harness, chunk, entry, issuer, retrieval_result

ISSUERS = [issuer(f"Synthetic Chemical {n:02d} Corp", f"00000010{n:02d}") for n in range(1, 31)]


class ScoringRetriever:
    """Lexical scores per issuer; industry (hybrid) requests return one passage per requested issuer."""

    def __init__(self, scores: dict[UUID, float], *, fail_batches: set[int] | None = None) -> None:
        self.scores = scores
        self.requests: list[RetrievalRequest] = []
        self._fail = fail_batches or set()
        self._refs = {ref.issuer_id: ref for ref in [*ISSUERS, DOW, LYB]}

    def retrieve(self, req: RetrievalRequest) -> RetrievalResult:
        self.requests.append(req)
        lexical = [r for r in self.requests if r.mode == "lexical"]
        if req.mode == "lexical" and len(lexical) in self._fail:
            raise IndexingError(ErrorCode.QDRANT_UNAVAILABLE, retryable=True, user_message="Search is unavailable.")
        items = []
        for issuer_id in req.filters.issuer_ids:
            score = self.scores.get(issuer_id)
            if req.mode == "lexical" and score is None:
                continue  # no passage of this issuer matches the question
            ref = self._refs[issuer_id]
            passage = chunk(ref, f"{ref.name} describes titanium dioxide pigment production.", rank=len(items) + 1)
            scores = RetrievalScores(
                dense_rank=None, dense_score=None, lexical_rank=len(items) + 1, lexical_score=score or 1.0,
                rrf_score=0.01, final_rank=len(items) + 1,
            )
            items.append(passage.model_copy(update={"scores": scores}))
        return retrieval_result(items)


def _ids(refs: list[IssuerRef]) -> list[UUID]:
    return [ref.issuer_id for ref in refs]


def test_issuers_are_ranked_by_their_best_passage_across_batches_of_twelve() -> None:
    scores = {ISSUERS[27].issuer_id: 9.0, ISSUERS[3].issuer_id: 7.5, ISSUERS[14].issuer_id: 7.5, ISSUERS[0].issuer_id: 0.4}
    retriever = ScoringRetriever(scores)
    ranked = rank_by_relevance(retriever, "Which companies make titanium dioxide pigment?", _ids(ISSUERS), QueryFilters(), limit=3)
    # best score first; the 7.5 tie keeps the candidates' (D-04) order; unmatched issuers are never returned
    assert ranked == [ISSUERS[27].issuer_id, ISSUERS[3].issuer_id, ISSUERS[14].issuer_id]
    assert len(retriever.requests) == 3  # 30 candidates, 12 per retrieval filter
    assert [len(r.filters.issuer_ids) for r in retriever.requests] == [RETRIEVAL_BATCH, RETRIEVAL_BATCH, 6]
    for request in retriever.requests:
        assert request.mode == "lexical"  # no embedding call and no model call to choose the scope
        assert request.per_issuer_min == 1 and request.final_k == min(2 * len(request.filters.issuer_ids), 24)
    assert rank_by_relevance(retriever, "pigment", _ids(ISSUERS), QueryFilters(), limit=10) == [
        ISSUERS[27].issuer_id, ISSUERS[3].issuer_id, ISSUERS[14].issuer_id, ISSUERS[0].issuer_id,
    ]


def test_the_visitors_filters_apply_to_the_relevance_search() -> None:
    retriever = ScoringRetriever({ISSUERS[0].issuer_id: 1.0})
    filters = QueryFilters(
        fiscal_years=[2025], form_families=[FormFamily.form_10k], include_amendments=False,
        filing_date_from=date(2026, 1, 1), filing_date_to=date(2026, 6, 30),
    )
    rank_by_relevance(retriever, "pigment", _ids(ISSUERS[:5]), filters, limit=2)
    sent = retriever.requests[0].filters
    assert sent.fiscal_years == [2025] and sent.form_families == [FormFamily.form_10k]
    assert sent.include_amendments is False
    assert (sent.filing_date_from, sent.filing_date_to) == (date(2026, 1, 1), date(2026, 6, 30))


def test_relevance_never_becomes_a_new_way_to_fail() -> None:
    scores = {ISSUERS[2].issuer_id: 3.0, ISSUERS[20].issuer_id: 5.0}
    failing = ScoringRetriever(scores, fail_batches={1})  # the first batch's search is unavailable
    assert rank_by_relevance(failing, "pigment", _ids(ISSUERS), QueryFilters(), limit=5) == [ISSUERS[20].issuer_id]
    nothing = ScoringRetriever({})
    assert rank_by_relevance(nothing, "pigment", _ids(ISSUERS), QueryFilters(), limit=5) == []
    assert rank_by_relevance(nothing, "   ", _ids(ISSUERS), QueryFilters(), limit=5) == []
    assert rank_by_relevance(nothing, "pigment", [], QueryFilters(), limit=5) == []
    assert rank_by_relevance(nothing, "pigment", _ids(ISSUERS), QueryFilters(), limit=0) == []


def test_an_industry_question_is_answered_from_the_issuers_whose_filings_match_it() -> None:
    """30 research-ready issuers, cap 12: the matching issuers lead the scope, recency fills the rest."""
    matching = [ISSUERS[25], ISSUERS[17], ISSUERS[9]]
    retriever = ScoringRetriever({matching[0].issuer_id: 8.0, matching[1].issuer_id: 6.0, matching[2].issuer_id: 2.0})
    answer = "Synthetic Chemical 26 Corp describes titanium dioxide pigment production [E1]."
    h = Harness(chat_script=["not json", "not json", answer], entries=[entry(ref) for ref in ISSUERS], retriever=retriever)  # type: ignore[arg-type]
    env = h.run("What are the common themes across the industry in titanium dioxide pigment production?", [])
    assert env.status is RunStatus.completed
    # the relevance search covered every research-ready issuer, in batches of the retrieval filter's size
    lexical = [r for r in retriever.requests if r.mode == "lexical"]
    assert sum(len(r.filters.issuer_ids) for r in lexical) == len(ISSUERS) and len(lexical) == 3
    # the best matches were put first; the catalogue's own order filled the scope to the cap
    assert h.catalogue.scope_calls == [_ids(matching)]
    industry = next(r for r in retriever.requests if r.mode == "hybrid")
    assert industry.filters.issuer_ids[:3] == _ids(matching)
    assert len(industry.filters.issuer_ids) == INDUSTRY_SCOPE_MAX_ISSUERS
    assert env.citations and env.citations[0].issuer.issuer_id == matching[0].issuer_id


def test_a_catalogue_that_fits_the_cap_keeps_the_owner_approved_order() -> None:
    """Twelve or fewer research-ready issuers: no relevance search, D-04 alone decides (as before)."""
    retriever = ScoringRetriever({ref.issuer_id: 1.0 for ref in ISSUERS})
    h = Harness(
        chat_script=["not json", "not json", "Synthetic Chemical 01 Corp describes titanium dioxide pigment production [E1]."],
        entries=[entry(ref) for ref in ISSUERS[:INDUSTRY_SCOPE_MAX_ISSUERS]],
        retriever=retriever,  # type: ignore[arg-type]
    )
    env = h.run("What are the common themes across the industry?", [])
    assert env.status is RunStatus.completed
    assert h.catalogue.scope_calls == [[]]
    assert [r.mode for r in retriever.requests] == ["hybrid"]


def test_the_visitors_selection_stays_first_and_counts_toward_the_cap() -> None:
    selected = ISSUERS[0]
    retriever = ScoringRetriever({ISSUERS[29].issuer_id: 9.0, selected.issuer_id: 99.0})
    h = Harness(
        chat_script=["not json", "not json", "Synthetic Chemical 01 Corp describes titanium dioxide pigment production [E1]."],
        entries=[entry(ref) for ref in ISSUERS],
        retriever=retriever,  # type: ignore[arg-type]
    )
    env = h.run("How does the industry as a whole describe pigment production?", [selected])
    assert env.status is RunStatus.completed
    # the selected issuer is not searched again and stays first; the best other match follows it
    lexical = [r for r in retriever.requests if r.mode == "lexical"]
    assert all(selected.issuer_id not in r.filters.issuer_ids for r in lexical)
    assert h.catalogue.scope_calls == [[selected.issuer_id, ISSUERS[29].issuer_id]]
