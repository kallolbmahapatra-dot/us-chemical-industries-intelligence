"""Industry research over a catalogue larger than the scope cap: which issuers concern the question?

A research run covers at most ``INDUSTRY_SCOPE_MAX_ISSUERS`` issuers (D-37), and a retrieval filter
names at most 12 (H §4.3). With a dozen research-ready issuers the owner-approved order (ADR-0017
D-04: the visitor's selection, then the most recent filings) covered nearly all of them. With a
hundred, filling the scope by filing date answers an industry question from whichever companies
filed last, whatever the question is about.

``rank_by_relevance`` therefore asks the retriever, before the plan is made, which research-ready
issuers' indexed filings match the question: one lexical retrieval per batch of 12 issuers (no
embedding call, no model call), keeping every issuer's best passage score. The planner puts the best
matches after the visitor's own selection; D-04's recency order still fills what is left and is the
whole answer when the catalogue fits the cap, the question matches nothing or retrieval fails.
The cap, the retrieval contract and the session filters are unchanged.

A company occupies one position. Issuers that are one company (``CatalogueQuery.
research_ready_companies``: co-registrants of one 10-K, an approved relationship, a confirmed
same-company record) are grouped before the limit is applied; the company keeps the place of its
best-matching issuer, and that issuer, whose filings matched, is the one that enters the scope. Its
passages are still cited to their own issuer and filing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from uuid import UUID

from cii.contracts.agent import QueryFilters
from cii.contracts.errors import CIIError
from cii.contracts.retrieval import RetrievalFilters, RetrievalRequest
from cii.retrieval.api import HybridRetriever

RETRIEVAL_BATCH = 12  # RetrievalFilters.issuer_ids holds at most 12 issuers
QUERY_MAX_CHARS = 300


def rank_by_relevance(
    retriever: HybridRetriever,
    query_text: str,
    candidates: Sequence[UUID],
    filters: QueryFilters,
    *,
    limit: int,
    company_of: Mapping[UUID, UUID] | None = None,
) -> list[UUID]:
    """Up to ``limit`` of ``candidates`` whose indexed filings match ``query_text`` best, at most
    one per company.

    Issuers without any matching passage are not returned. Ties keep the candidates' order (the
    caller passes them in D-04 order, so the more recent filer wins a tie); between two issuers of
    one company the company's representative wins a tie. ``company_of`` maps an issuer to the issuer
    representing its company; an issuer it does not name is a company of its own. The limit is
    applied after grouping. A batch whose retrieval fails is skipped: relevance is an improvement
    over the default order, never a new way to fail.
    """
    text = query_text.strip()[:QUERY_MAX_CHARS]
    if limit < 1 or not text or not candidates:
        return []
    order = {issuer_id: position for position, issuer_id in enumerate(dict.fromkeys(candidates))}
    ids = list(order)
    best: dict[UUID, float] = {}
    for start in range(0, len(ids), RETRIEVAL_BATCH):
        batch = ids[start : start + RETRIEVAL_BATCH]
        request = RetrievalRequest(
            query_text=text,
            filters=RetrievalFilters(
                issuer_ids=batch,
                form_families=filters.form_families,
                include_amendments=filters.include_amendments,
                filing_date_from=filters.filing_date_from,
                filing_date_to=filters.filing_date_to,
                fiscal_years=filters.fiscal_years or None,
            ),
            mode="lexical",
            final_k=min(2 * len(batch), 24),
            per_issuer_min=1,
        )
        try:
            result = retriever.retrieve(request)
        except CIIError:
            continue
        for item in result.items:
            issuer_id = item.issuer.issuer_id
            if issuer_id not in order:
                continue
            score = item.scores.lexical_score
            value = float(score) if score is not None else float(item.scores.rrf_score)
            if value > best.get(issuer_id, 0.0):
                best[issuer_id] = value
    groups = company_of or {}

    def company(issuer_id: UUID) -> UUID:
        return groups.get(issuer_id, issuer_id)

    def within_company(issuer_id: UUID) -> tuple[float, bool, int]:
        # best passage first; a tie inside a company goes to its representative, then D-04 order
        return (-best[issuer_id], company(issuer_id) != issuer_id, order[issuer_id])

    chosen: dict[UUID, UUID] = {}  # company -> its best-matching issuer
    for issuer_id in best:
        current = chosen.get(company(issuer_id))
        if current is None or within_company(issuer_id) < within_company(current):
            chosen[company(issuer_id)] = issuer_id
    ranked = sorted(chosen.values(), key=lambda issuer_id: (-best[issuer_id], order[issuer_id]))
    return ranked[:limit]


__all__ = ["QUERY_MAX_CHARS", "RETRIEVAL_BATCH", "rank_by_relevance"]
