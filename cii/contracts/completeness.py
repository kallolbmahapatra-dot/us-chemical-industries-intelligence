"""How completely one filing is indexed in the serving index (Fix 3: accurate filing status).

``filing.index_status = succeeded`` means the index stage has no work left for the filing; it does
not say whether every chunk is searchable. A filing whose chunks are all upserted is *complete*;
one with some chunks the planner could not embed (or that failed) is *partial*, and must never be
shown as fully indexed. The counts here come from ``chunk_index_entry`` of the serving index for
the filing's active chunks of the serving chunker -- the same rows ``verify`` compares with the
Qdrant point count -- so status, chunk counts and the serving index always agree.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

CompletenessState = Literal["complete", "partial", "failed", "in_progress", "not_started"]

# Planner outcomes that depend only on the chunk text (rebuilding cannot embed such a chunk).
UNEMBEDDABLE_REASONS = frozenset(
    {"over_limit_no_safe_split", "over_limit_table_row", "empty_input"}
)


@dataclass(frozen=True, slots=True)
class IndexCompleteness:
    index_id: str | None
    total_chunks: int
    upserted: int
    unembeddable: int  # planner could never embed the text (see UNEMBEDDABLE_REASONS)
    failed: int  # other failures (embedding, storage, configuration): retryable by a rebuild
    pending: int  # queued or embedded but not yet upserted
    reasons: tuple[str, ...] = ()

    @property
    def missing(self) -> int:
        return self.total_chunks - self.upserted

    @property
    def state(self) -> CompletenessState:
        accounted = self.upserted + self.unembeddable + self.failed + self.pending
        if self.total_chunks == 0 or accounted == 0:
            return "not_started"
        if self.upserted == self.total_chunks:
            return "complete"
        if self.pending:
            return "in_progress"
        if self.upserted:
            return "partial"
        return "failed"

    def message(self) -> str:
        if self.state == "not_started":
            return "Not in the serving index."
        text = f"{self.upserted} of {self.total_chunks} chunks are searchable in the serving index"
        details: list[str] = []
        if self.unembeddable:
            details.append(f"{self.unembeddable} could not be embedded")
        if self.failed:
            details.append(f"{self.failed} failed")
        if self.pending:
            details.append(f"{self.pending} pending")
        if details:
            text += " (" + ", ".join(details) + ")"
        if self.reasons:
            text += ": " + ", ".join(self.reasons)
        return (text + ".")[:200]


def completeness_of(
    index_id: str | None,
    total_chunks: int,
    entries: Iterable[tuple[str, str | None]],
) -> IndexCompleteness:
    """Counts from ``(status, error_code)`` pairs of the filing's ``chunk_index_entry`` rows."""
    upserted = unembeddable = failed = pending = 0
    reasons: set[str] = set()
    for status, error_code in entries:
        if status == "upserted":
            upserted += 1
        elif status == "failed":
            if error_code in UNEMBEDDABLE_REASONS:
                unembeddable += 1
            else:
                failed += 1
            if error_code:
                reasons.add(error_code)
        elif status in ("pending", "embedded"):
            pending += 1
    return IndexCompleteness(
        index_id=index_id,
        total_chunks=total_chunks,
        upserted=upserted,
        unembeddable=unembeddable,
        failed=failed,
        pending=pending,
        reasons=tuple(sorted(reasons)),
    )


__all__ = [
    "UNEMBEDDABLE_REASONS",
    "CompletenessState",
    "IndexCompleteness",
    "completeness_of",
]
