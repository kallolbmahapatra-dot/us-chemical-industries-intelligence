from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from cii.cli import retention
from cii.platform.retention import RetentionCounts, RetentionReport, _refuse_clock_skew


def test_apply_refuses_without_exact_confirmation_before_building_app(monkeypatch) -> None:
    def unexpected(*args, **kwargs):
        raise AssertionError("application must not be initialized for an unconfirmed apply")

    monkeypatch.setattr(retention, "build_application", unexpected)

    assert retention.main(["--apply"]) == 2


def test_confirmation_is_rejected_without_apply(monkeypatch) -> None:
    def unexpected(*args, **kwargs):
        raise AssertionError("application must not be initialized for a stray confirmation")

    monkeypatch.setattr(retention, "build_application", unexpected)

    assert retention.main(["--confirm", retention.CONFIRMATION]) == 2


def test_an_out_of_range_batch_size_is_refused_before_building_app(monkeypatch) -> None:
    def unexpected(*args, **kwargs):
        raise AssertionError("application must not be initialized for an invalid batch size")

    monkeypatch.setattr(retention, "build_application", unexpected)

    assert retention.main(["--batch-size", "0"]) == 2
    assert retention.main(["--batch-size", str(retention.MAX_BATCH_SIZE + 1)]) == 2
    assert retention.main(
        ["--apply", "--confirm", retention.CONFIRMATION, "--batch-size", "0"]
    ) == 2


def test_default_cli_path_is_preview_only_and_closes_application(monkeypatch, capsys) -> None:
    calls: list[bool] = []
    closed: list[bool] = []
    app = SimpleNamespace(
        database=object(),
        job_events=object(),
        clock=object(),
        close=lambda: closed.append(True),
    )

    class FakeStore:
        def __init__(self, database, *, batch_size: int, clock) -> None:
            assert database is app.database
            assert batch_size == 100
            assert clock is app.clock

    class FakeService:
        def __init__(self, store, events, *, clock) -> None:
            assert events is app.job_events
            assert clock is app.clock

        def run(self, *, dry_run: bool):
            calls.append(dry_run)
            return RetentionReport(
                started_at=datetime(2026, 12, 1, tzinfo=UTC),
                cutoff=datetime(2026, 11, 28, tzinfo=UTC),
                dry_run=dry_run,
                counts=RetentionCounts(
                    chat_session=2, query_run=3, query_step=4, answer_evidence=5
                ),
            )

    monkeypatch.setattr(retention.Settings, "from_env", lambda: object())
    monkeypatch.setattr(retention, "build_application", lambda settings: app)
    monkeypatch.setattr(retention, "PostgresVisitorRetentionStore", FakeStore)
    monkeypatch.setattr(retention, "VisitorRetentionService", FakeService)

    assert retention.main([]) == 0
    assert calls == [True]
    assert closed == [True]
    assert '"dry_run": true' in capsys.readouterr().out


def test_apply_cli_requires_phrase_and_runs_only_after_confirmation(monkeypatch, capsys) -> None:
    calls: list[bool] = []
    app = SimpleNamespace(
        database=object(),
        job_events=object(),
        clock=object(),
        close=lambda: None,
    )

    class FakeStore:
        def __init__(self, database, *, batch_size: int, clock) -> None:
            assert batch_size == 100

    class FakeService:
        def __init__(self, store, events, *, clock) -> None:
            pass

        def run(self, *, dry_run: bool):
            calls.append(dry_run)
            return RetentionReport(
                started_at=datetime(2026, 12, 1, tzinfo=UTC),
                cutoff=datetime(2026, 11, 28, tzinfo=UTC),
                dry_run=dry_run,
                counts=RetentionCounts(
                    chat_session=2, query_run=3, query_step=4, answer_evidence=5
                ),
            )

    monkeypatch.setattr(retention.Settings, "from_env", lambda: object())
    monkeypatch.setattr(retention, "build_application", lambda settings: app)
    monkeypatch.setattr(retention, "PostgresVisitorRetentionStore", FakeStore)
    monkeypatch.setattr(retention, "VisitorRetentionService", FakeService)

    assert retention.main(
        ["--apply", "--confirm", retention.CONFIRMATION]
    ) == 0
    assert calls == [False]
    assert '"dry_run": false' in capsys.readouterr().out


def _failing_cli(monkeypatch):
    closed: list[bool] = []
    app = SimpleNamespace(
        database=object(),
        job_events=object(),
        clock=object(),
        close=lambda: closed.append(True),
    )

    class FakeStore:
        def __init__(self, database, *, batch_size: int, clock) -> None:
            pass

    class FailingService:
        def __init__(self, store, events, *, clock) -> None:
            pass

        def run(self, *, dry_run: bool):
            raise ValueError("postgresql://user:secret@db.example/cii row 7 'visitor question'")

    monkeypatch.setattr(retention.Settings, "from_env", lambda: object())
    monkeypatch.setattr(retention, "build_application", lambda settings: app)
    monkeypatch.setattr(retention, "PostgresVisitorRetentionStore", FakeStore)
    monkeypatch.setattr(retention, "VisitorRetentionService", FailingService)
    return closed


def test_a_failed_apply_explains_committed_batches_without_leaking_details(
    monkeypatch, capsys
) -> None:
    closed = _failing_cli(monkeypatch)

    assert retention.main(["--apply", "--confirm", retention.CONFIRMATION]) == 1
    err = capsys.readouterr().err
    assert "Retention operation failed: ValueError" in err
    assert "audit event" in err and "Rerunning is safe" in err
    assert "secret" not in err and "visitor question" not in err and "example" not in err
    assert closed == [True]


def test_a_failed_preview_does_not_mention_deleted_batches(monkeypatch, capsys) -> None:
    closed = _failing_cli(monkeypatch)

    assert retention.main([]) == 1
    err = capsys.readouterr().err
    assert "Retention operation failed: ValueError" in err
    assert "audit event" not in err and "secret" not in err
    assert closed == [True]


def _cli_with_service(monkeypatch, run):
    closed: list[bool] = []
    app = SimpleNamespace(
        database=object(),
        job_events=object(),
        clock=object(),
        close=lambda: closed.append(True),
    )

    class FakeStore:
        def __init__(self, database, *, batch_size: int, clock) -> None:
            pass

    class FakeService:
        def __init__(self, store, events, *, clock) -> None:
            pass

        def run(self, *, dry_run: bool):
            return run(dry_run)

    monkeypatch.setattr(retention.Settings, "from_env", lambda: object())
    monkeypatch.setattr(retention, "build_application", lambda settings: app)
    monkeypatch.setattr(retention, "PostgresVisitorRetentionStore", FakeStore)
    monkeypatch.setattr(retention, "VisitorRetentionService", FakeService)
    return closed


def _refusal(committed_batches: int):
    def run(dry_run: bool):
        assert dry_run is False
        _refuse_clock_skew(
            clock_skew=timedelta(minutes=10),
            cutoff_lead=timedelta(minutes=10),
            committed_batches=committed_batches,
        )
        raise AssertionError("the guard must refuse")

    return run


def test_an_apply_refused_for_clock_skew_says_nothing_was_deleted(monkeypatch, capsys) -> None:
    closed = _cli_with_service(monkeypatch, _refusal(0))

    assert retention.main(["--apply", "--confirm", retention.CONFIRMATION]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Retention refused" in captured.err and "+600.000 s" in captured.err
    assert "limit 60 s" in captured.err
    assert "Nothing was deleted and no audit event was written." in captured.err
    assert "Synchronise this machine's clock" in captured.err
    # Not the generic failure text, which would suggest that a plain rerun helps.
    assert "Rerunning is safe" not in captured.err
    assert closed == [True]


def test_a_clock_skew_refusal_mid_run_names_the_committed_batches(monkeypatch, capsys) -> None:
    _cli_with_service(monkeypatch, _refusal(2))

    assert retention.main(["--apply", "--confirm", retention.CONFIRMATION]) == 1
    err = capsys.readouterr().err
    assert "2 batches committed before the refusal stay deleted" in err
    assert "Nothing was deleted" not in err


def _preview_report(skew_seconds: float):
    def run(dry_run: bool):
        assert dry_run is True
        return RetentionReport(
            started_at=datetime(2026, 12, 1, tzinfo=UTC),
            cutoff=datetime(2026, 11, 28, tzinfo=UTC),
            dry_run=True,
            counts=RetentionCounts(),
            clock_skew_seconds=skew_seconds,
        )

    return run


def test_a_preview_warns_when_an_apply_from_this_machine_would_refuse(monkeypatch, capsys) -> None:
    _cli_with_service(monkeypatch, _preview_report(-75.5))

    assert retention.main([]) == 0  # a preview still succeeds
    captured = capsys.readouterr()
    assert json.loads(captured.out)["clock_skew_seconds"] == -75.5
    assert json.loads(captured.out)["max_clock_skew_seconds"] == 60.0
    assert "-75.500 s" in captured.err and "--apply from this machine would refuse" in captured.err


def test_a_preview_within_the_limit_prints_no_warning(monkeypatch, capsys) -> None:
    _cli_with_service(monkeypatch, _preview_report(0.012))

    assert retention.main([]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["clock_skew_seconds"] == 0.012
    assert captured.err == ""
