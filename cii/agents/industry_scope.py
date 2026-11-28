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
"""

from __future__ import annotations

from collections.abc import Sequence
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
) -> list[UUID]:
    """Up to ``limit`` of ``candidates`` whose indexed filings match ``query_text`` best.

    Issuers without any matching passage are not returned. Ties keep the candidates' order (the
    caller passes them in D-04 order, so the more recent filer wins a tie). A batch whose retrieval
    fails is skipped: relevance is an improvement over the default order, never a new way to fail.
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
    ranked = sorted(best, key=lambda issuer_id: (-best[issuer_id], order[issuer_id]))
    return ranked[:limit]


__all__ = ["QUERY_MAX_CHARS", "RETRIEVAL_BATCH", "rank_by_relevance"]
