"""One availability notice per answer (remediation 2026-12-02, "repeated availability warning").

Production run 103a7999 ("Compare Dow and LyondellBasell on revenue, net income, operating margin and debt")
carried one STALE_AVAILABILITY warning per issuer whose texts differed only in the check minute (00:12 and
00:07 UTC) and the latest 10-Q date, so the UI could not merge them and repeated the paragraph per company.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from cii.agents.availability_notice import (
    MESSAGE_LIMIT,
    group_availability_warnings,
    grouped_text,
    overdue_check_warning,
)
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import WarningCode
from tests.fakes.agents import DOW, LYB, Harness, entry, issuer

CHECK_DOW = datetime(2026, 11, 30, 0, 12, 4, tzinfo=UTC)
CHECK_LYB = datetime(2026, 11, 30, 0, 7, 51, tzinfo=UTC)


def _stale(ref, checked, form="10-Q", filed=date(2026, 10, 23)):  # type: ignore[no-untyped-def]
    return entry(ref, stale=True).model_copy(
        update={"last_success_at": checked, "latest_tracked_form": form, "latest_tracked_filing_date": filed}
    )


def _stale_codes(warnings: list[DataWarning]) -> list[DataWarning]:
    return [w for w in warnings if w.code is WarningCode.STALE_AVAILABILITY]


# 1. two or more issuers with the same overdue condition: one shared warning, the time stated once
def test_issuers_checked_at_the_same_minute_share_one_notice_with_one_time() -> None:
    same = datetime(2026, 11, 30, 0, 12, 50, tzinfo=UTC)
    warnings = [overdue_check_warning(_stale(DOW, CHECK_DOW)), overdue_check_warning(_stale(LYB, same, filed=date(2026, 10, 30)))]
    grouped = group_availability_warnings(warnings)
    assert len(grouped) == 1 and grouped[0].issuer_id is None
    text = grouped[0].message
    assert text == (
        "SEC filing availability for Dow Inc. and LyondellBasell Industries N.V. was last checked on 2026-11-30 00:12 "
        "UTC, more than 48 hours ago, so a filing made since then would not be included yet. The figures and passages "
        "shown come from the filings already loaded."
    )
    assert text.count("2026-11-30 00:12") == 1 and text.count("48 hours") == 1


# 2. different timestamps: each issuer's own time, in the same grouped notice
def test_issuers_checked_at_different_times_are_listed_with_their_own_times_in_one_notice() -> None:
    warnings = [overdue_check_warning(_stale(DOW, CHECK_DOW)), overdue_check_warning(_stale(LYB, CHECK_LYB, filed=date(2026, 10, 30)))]
    (notice,) = group_availability_warnings(warnings)
    assert notice.message == (
        "SEC filing availability was last checked on 2026-11-30, for Dow Inc. (00:12 UTC) and LyondellBasell "
        "Industries N.V. (00:07 UTC), more than 48 hours ago, so a filing made since then would not be included yet. "
        "The figures and passages shown come from the filings already loaded."
    )
    # the records the notice was written from stay on it, per issuer
    assert notice.details[f"last_success_at:{DOW.issuer_id}"] == "2026-11-30T00:12:04+00:00"
    assert notice.details[f"last_success_at:{LYB.issuer_id}"] == "2026-11-30T00:07:51+00:00"
    assert notice.details[f"latest_filing_date:{LYB.issuer_id}"] == "2026-10-30"
    assert notice.details[f"latest_form:{DOW.issuer_id}"] == "10-Q"
    other_day = [overdue_check_warning(_stale(DOW, CHECK_DOW - timedelta(days=2))), overdue_check_warning(_stale(LYB, CHECK_LYB))]
    (notice,) = group_availability_warnings(other_day)
    assert "Dow Inc. (2026-11-28 00:12 UTC) and LyondellBasell Industries N.V. (2026-11-30 00:07 UTC)" in notice.message


# 3. one affected issuer: one concise notice
def test_a_single_overdue_issuer_has_one_notice() -> None:
    (notice,) = group_availability_warnings([overdue_check_warning(_stale(DOW, CHECK_DOW))])
    assert notice.message.startswith("SEC filing availability for Dow Inc. was last checked on 2026-11-30 00:12 UTC")


# 4. no overdue issuer: no notice, and nothing else changes
def test_without_an_overdue_issuer_nothing_is_added() -> None:
    others = [DataWarning(code=WarningCode.FACTS_MISSING, message="Gross profit is not reported.", issuer_id=DOW.issuer_id)]
    assert group_availability_warnings(others) == others
    assert group_availability_warnings([]) == []


# 7. issuer-specific warnings keep their issuer and their place
def test_missing_evidence_and_conflicts_stay_with_their_issuer() -> None:
    missing = DataWarning(code=WarningCode.FACTS_MISSING, message="Operating income is not reported.", issuer_id=DOW.issuer_id)
    conflict = DataWarning(code=WarningCode.GROSS_PROFIT_MISMATCH, message="Reported gross profit differs from revenue less cost of sales.", issuer_id=LYB.issuer_id)
    warnings = [missing, overdue_check_warning(_stale(DOW, CHECK_DOW)), conflict, overdue_check_warning(_stale(LYB, CHECK_LYB))]
    grouped = group_availability_warnings(warnings)
    assert [w.code for w in grouped] == [WarningCode.FACTS_MISSING, WarningCode.STALE_AVAILABILITY, WarningCode.GROSS_PROFIT_MISMATCH]
    assert grouped[0] is missing and grouped[2] is conflict


def test_grouping_is_idempotent_and_an_issuer_warned_twice_counts_once() -> None:
    dow = overdue_check_warning(_stale(DOW, CHECK_DOW))
    once = group_availability_warnings([dow, dow, overdue_check_warning(_stale(LYB, CHECK_LYB))])
    assert group_availability_warnings(once) == once
    assert once[0].message.count("Dow Inc.") == 1


def test_a_long_scope_stays_within_the_message_limit_and_never_invents_a_time() -> None:
    refs = [issuer(f"Specialty Chemicals Holding Company Number {n} Incorporated", f"{1000000 + n:010d}") for n in range(12)]
    warnings = [overdue_check_warning(_stale(ref, CHECK_DOW - timedelta(hours=n))) for n, ref in enumerate(refs)]
    (notice,) = group_availability_warnings(warnings)
    assert len(notice.message) <= MESSAGE_LIMIT
    assert "12 companies" in notice.message and "between 2026-11-29 13:12 and 2026-11-30 00:12 UTC" in notice.message
    # a warning stored before its check time was recorded names the issuers without a time
    legacy = [DataWarning(code=WarningCode.STALE_AVAILABILITY, message="old text", issuer_id=r.issuer_id) for r in (DOW, LYB)]
    (old,) = group_availability_warnings(legacy, {DOW.issuer_id: "Dow Inc.", LYB.issuer_id: "LyondellBasell"})
    assert old.message.startswith("The SEC filing availability checks for Dow Inc. and LyondellBasell were last run more than 48 hours")
    assert "UTC" not in old.message
    assert grouped_text([("Dow Inc.", None)]) == "SEC filing availability has never been checked for Dow Inc."


def test_the_notice_describes_an_overdue_check_not_stale_data() -> None:
    (notice,) = group_availability_warnings([overdue_check_warning(_stale(DOW, CHECK_DOW))])
    assert "stale" not in notice.message.lower() and "would not be included yet" in notice.message
    assert "come from the filings already loaded" in notice.message


# the agent: one notice per answer, in the envelope (persisted with the run and served by the API)
def test_an_answer_about_two_overdue_issuers_carries_one_grouped_notice() -> None:
    h = Harness(
        chat_script=["Dow's gross margin was 23.4% and LyondellBasell's was 23.4% in FY2025 [E1][E2]."],
        entries=[_stale(DOW, CHECK_DOW), _stale(LYB, CHECK_LYB, filed=date(2026, 10, 30))],
    )
    env = h.run("Compare the gross margin of Dow and LyondellBasell.", (DOW, LYB))
    notices = _stale_codes(env.warnings)
    assert len(notices) == 1 and notices[0].issuer_id is None
    assert "Dow Inc. (00:12 UTC) and LyondellBasell Industries N.V. (00:07 UTC)" in notices[0].message
    # the per-issuer freshness the UI lists stays per issuer
    assert {(f.issuer.name, f.is_stale) for f in env.freshness} == {("Dow Inc.", True), ("LyondellBasell Industries N.V.", True)}
    # the narrative does not repeat the notice
    assert "availability" not in (env.answer_markdown or "").lower()
    # the stored run (served again in a conversation's history) carries the same single notice
    stored = h.repo.get(env.query_run_id)
    assert stored is not None and [w.message for w in _stale_codes(list(stored.warnings))] == [notices[0].message]


# 5. a fresh availability check removes the notice
def test_issuers_checked_within_the_window_get_no_notice() -> None:
    h = Harness(chat_script=["Dow's gross margin was 23.4% in FY2025 [E1]."], entries=[entry(DOW), entry(LYB)])
    env = h.run("What was Dow's gross margin?")
    assert _stale_codes(env.warnings) == []


def test_only_the_overdue_issuer_of_a_comparison_is_named() -> None:
    h = Harness(
        chat_script=["Dow's gross margin was 23.4% and LyondellBasell's was 23.4% in FY2025 [E1][E2]."],
        entries=[_stale(DOW, CHECK_DOW), entry(LYB)],
    )
    env = h.run("Compare the gross margin of Dow and LyondellBasell.", (DOW, LYB))
    (notice,) = _stale_codes(env.warnings)
    assert "Dow Inc." in notice.message and "LyondellBasell" not in notice.message


# a run stored before this change (one per-issuer warning each, no recorded check times) is served with one notice
def test_a_stored_run_with_per_issuer_warnings_is_served_with_one_notice() -> None:
    from uuid import uuid4

    from cii.app_services.research import ResearchRunner
    from cii.contracts.agent import AnswerEnvelope, IssuerFreshness
    from cii.contracts.enums import RunStatus

    run_id = uuid4()
    legacy_text = "SEC filing availability was last checked on 2026-11-30 {} UTC, more than 48 hours ago."
    envelope = AnswerEnvelope(
        query_run_id=run_id,
        status=RunStatus.completed,
        answer_markdown="Dow's revenue was USD 39,968.0 million [1].",
        citations=[],
        calculations=[],
        warnings=[
            DataWarning(code=WarningCode.STALE_AVAILABILITY, message=legacy_text.format("00:12"), issuer_id=DOW.issuer_id),
            DataWarning(code=WarningCode.FACTS_MISSING, message="Debt is not reported.", issuer_id=LYB.issuer_id),
            DataWarning(code=WarningCode.STALE_AVAILABILITY, message=legacy_text.format("00:07"), issuer_id=LYB.issuer_id),
        ],
        freshness=[
            IssuerFreshness(issuer=ref, latest_filing_form="10-Q", latest_filing_date=date(2026, 10, 23), last_success_at=at, is_stale=True)
            for ref, at in ((DOW, CHECK_DOW), (LYB, CHECK_LYB))
        ],
        refusal=None,
        disclaimer="Factual analysis of SEC filings. Not investment advice.",
        trace_id=None,
    )

    class _Runs:
        def answer(self, session_id, query_run_id):  # type: ignore[no-untyped-def]
            return envelope if query_run_id == run_id else None

        def progress(self, session_id, query_run_id):  # type: ignore[no-untyped-def]
            return []

    runner = ResearchRunner(agent=None, runs=_Runs(), workers=1)  # type: ignore[arg-type]
    try:
        view = runner.view(uuid4(), run_id)
    finally:
        runner.shutdown()
    assert view is not None
    warnings = list(view.answer.warnings)
    assert [w.code for w in warnings] == [WarningCode.STALE_AVAILABILITY, WarningCode.FACTS_MISSING]
    # the check times come from the run's own freshness records
    assert warnings[0].issuer_id is None and warnings[0].message.startswith(
        "SEC filing availability was last checked on 2026-11-30, for Dow Inc. (00:12 UTC) and LyondellBasell Industries N.V. (00:07 UTC)"
    )
    assert warnings[1].issuer_id == LYB.issuer_id
