"""Visitor sessions whose row disappears between a request's read and its write (ADR-0020).

The visitor-history retention job deletes eligible sessions. A request's activity update waits for
a batch that holds its session row and, if the batch deletes the row, matches nothing. The session
service must then refuse the request instead of serving it as if the session existed. The real
interleaving on PostgreSQL is in ``tests/integration/test_visitor_retention_race_pg.py``; these
tests pin the repository and service contract without a database.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from cii.app_services.sessions import (
    InMemorySessionRepository,
    SessionAccessError,
    VisitorSessionService,
)
from cii.contracts.agent import QueryFilters
from cii.contracts.enums import ChatSessionStatus
from cii.platform.clock import FixedClock
from tests.fakes.app_services import VanishingSessionRepository

KEY = "session-hmac-key-DO-NOT-LEAK-0123456789abcdef"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
ADVISORY = "advisory.v1"


def _service(
    repository: InMemorySessionRepository, clock: FixedClock | None = None
) -> VisitorSessionService:
    return VisitorSessionService(
        repository, hmac_key=KEY, advisory_version=ADVISORY, ttl=timedelta(hours=720),
        clock=clock or FixedClock(NOW),
    )


def test_saving_reports_a_missing_session_and_never_recreates_it() -> None:
    repository = InMemorySessionRepository()
    opened = _service(repository).open(accepted=True, advisory_version=ADVISORY)
    assert repository.save(replace(opened.record, last_active_at=NOW + timedelta(hours=1))) is True

    stranger = replace(opened.record, session_id=uuid4())
    assert repository.save(stranger) is False
    assert repository.by_id(stranger.session_id) is None  # an update, never an insert


def test_a_request_whose_session_was_deleted_after_it_was_read_is_refused() -> None:
    repository = VanishingSessionRepository()
    clock = FixedClock(NOW)
    service = _service(repository, clock)
    opened = service.open(accepted=True, advisory_version=ADVISORY)
    clock.advance(timedelta(days=4))  # idle past the retention cutoff, still within its lifetime
    assert service.resolve(opened.token).last_active_at == NOW + timedelta(days=4)

    repository.delete_after = "read"  # retention deletes the row before the activity update lands
    with pytest.raises(SessionAccessError) as refused:
        service.resolve_accepted(opened.token)
    assert refused.value.reason == "session_invalid"
    assert repository.count() == 0  # the refused request did not bring the session back

    with pytest.raises(SessionAccessError) as again:  # and the token stays refused afterwards
        service.resolve(opened.token)
    assert again.value.reason == "session_invalid"


def test_later_writes_of_a_request_to_a_deleted_session_are_refused() -> None:
    repository = VanishingSessionRepository()
    service = _service(repository)

    pending = service.create_pending()
    record = service.resolve(pending.token)
    repository.delete_after = "write"
    assert service.resolve(pending.token).session_id == record.session_id  # touched, then deleted
    with pytest.raises(SessionAccessError) as not_accepted:
        service.accept(record, advisory_version=ADVISORY)
    assert not_accepted.value.reason == "session_invalid"  # not "advisory_not_accepted"

    opened = service.open(accepted=True, advisory_version=ADVISORY)
    repository.delete_after = "write"
    record = service.resolve(opened.token)
    with pytest.raises(SessionAccessError) as not_selected:
        service.update_selection(record, [uuid4()], QueryFilters())
    assert not_selected.value.reason == "session_invalid"
    assert repository.count() == 0


def test_closing_a_session_that_is_already_gone_is_not_an_error() -> None:
    repository = VanishingSessionRepository()
    service = _service(repository)
    opened = service.open(accepted=True, advisory_version=ADVISORY)
    repository.delete_after = "write"
    record = service.resolve(opened.token)
    service.close(record)  # nothing left to close
    assert repository.count() == 0


def test_an_expired_session_is_still_refused_when_its_row_is_gone() -> None:
    repository = VanishingSessionRepository()
    clock = FixedClock(NOW)
    service = VisitorSessionService(
        repository, hmac_key=KEY, advisory_version=ADVISORY, ttl=timedelta(hours=24), clock=clock
    )
    opened = service.open(accepted=True, advisory_version=ADVISORY)
    clock.advance(timedelta(days=4))  # expired (24 h) and eligible for retention (3 days)
    repository.delete_after = "read"
    with pytest.raises(SessionAccessError) as refused:
        service.resolve(opened.token)
    assert refused.value.reason == "session_invalid"
    assert repository.count() == 0

    kept = service.open(accepted=True, advisory_version=ADVISORY)
    clock.advance(timedelta(days=2))  # expired; its row is still there and is marked expired
    with pytest.raises(SessionAccessError):
        service.resolve(kept.token)
    stored = service.get(kept.record.session_id)
    assert stored is not None and stored.status is ChatSessionStatus.expired
