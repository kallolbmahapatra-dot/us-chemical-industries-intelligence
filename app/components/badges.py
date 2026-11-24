"""Status badges as Streamlit Markdown directives. Every badge carries text — colour is never the only
signal (J §1 principle 4). Labels are code constants; the one data-derived label (the SEC form type in
`form_badge`) is Markdown-escaped so it cannot add directives, icons or nested badges."""

from __future__ import annotations

from cii.contracts.enums import CalcStatus, CitationValidationStatus, PublishedTier, RunStatus, StageStatus

from .safe import plain

TIER: dict[PublishedTier | None, str] = {
    PublishedTier.A: ":green-badge[A · Ready]",
    PublishedTier.B: ":orange-badge[B · Partial]",
    PublishedTier.C: ":red-badge[C · Unavailable]",
    PublishedTier.REVIEW_REQUIRED: ":gray-badge[Review required]",
    None: ":gray-badge[Not assessed]",
}
TIER_TEXT: dict[PublishedTier | None, str] = {
    PublishedTier.A: "A Ready",
    PublishedTier.B: "B Partial",
    PublishedTier.C: "C Unavailable",
    PublishedTier.REVIEW_REQUIRED: "Review required",
    None: "Not assessed",
}
READINESS: dict[str, str] = {
    "indexed": ":violet-badge[:material/library_books: Indexed]",
    "facts_only": ":blue-badge[:material/functions: Facts only]",
    "metadata_only": ":gray-badge[:material/description: Metadata only]",
}
READINESS_TEXT = {"indexed": "Indexed", "facts_only": "Facts only", "metadata_only": "Metadata only"}

RUN: dict[RunStatus, str] = {
    RunStatus.COMPLETED: ":green-badge[:material/check: Completed]",
    RunStatus.ABSTAINED: ":orange-badge[:material/do_not_disturb_on: Abstained]",
    RunStatus.REFUSED: ":gray-badge[:material/block: Refused]",
    RunStatus.NEEDS_CLARIFICATION: ":blue-badge[:material/help: Needs clarification]",
    RunStatus.FAILED: ":red-badge[:material/error: Failed]",
    RunStatus.TIMED_OUT: ":red-badge[:material/timer_off: Timed out]",
    RunStatus.BUDGET_EXHAUSTED: ":orange-badge[:material/hourglass_disabled: Limit reached]",
}
CALC: dict[CalcStatus, str] = {
    CalcStatus.OK: ":green-badge[OK]",
    CalcStatus.OK_WITH_WARNINGS: ":orange-badge[OK · with warnings]",
    CalcStatus.NOT_COMPUTABLE: ":red-badge[Not computable]",
    CalcStatus.NOT_MEANINGFUL: ":gray-badge[Not meaningful]",
    CalcStatus.CONFLICT: ":red-badge[Conflict]",
}
CITATION: dict[CitationValidationStatus, str] = {
    CitationValidationStatus.VALID: ":green-badge[:material/verified: Verified]",
    CitationValidationStatus.WEAK_SUPPORT: ":orange-badge[:material/rule: Weak support]",
    CitationValidationStatus.INVALID: ":red-badge[:material/gpp_bad: Failed validation]",
}
STAGE: dict[StageStatus, str] = {
    StageStatus.SUCCEEDED: ":green-badge[Succeeded]",
    StageStatus.FAILED: ":red-badge[Failed]",
    StageStatus.RUNNING: ":blue-badge[Running]",
    StageStatus.PENDING: ":gray-badge[Pending]",
    StageStatus.SKIPPED: ":gray-badge[Skipped]",
    StageStatus.NOT_REQUESTED: ":gray-badge[Not requested]",
}
DEMO = ":violet-badge[:material/science: Synthetic demo]"


def form_badge(form: str | None) -> str:
    if not form:
        return ":gray-badge[Catalogue]"
    if form.endswith("/A"):
        return f":orange-badge[{plain(form.removesuffix('/A'), 20)}/A · amended]"
    return f":blue-badge[{plain(form, 20)}]"
