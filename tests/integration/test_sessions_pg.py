"""Visitor sessions on PostgreSQL as the UI role (migration 0015 columns, RLS, privileges)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from cii.app_services.sessions import (
    PostgresSessionRepository,
    SessionAccessError,
    VisitorSessionService,
)
from cii.contracts.agent import QueryFilters
from cii.contracts.enums import ChatSessionStatus
from cii.platform.clock import FixedClock
from tests.integration.pg import PgDatabase

KEY = "session-hmac-key-DO-NOT-LEAK-0123456789abcdef"
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def _service(pg_db: PgDatabase, clock: FixedClock) -> tuple[VisitorSessionService, object]:
    database = pg_db.database("cii_app")
    service = VisitorSessionService(
        PostgresSessionRepository(database), hmac_key=KEY, advisory_version="advisory.v1",
        ttl=timedelta(hours=1), clock=clock,
    )
    return service, database


def test_open_resolve_select_and_expire_as_the_ui_role(pg_db: PgDatabase) -> None:
    clock = FixedClock(NOW)
    service, database = _service(pg_db, clock)
    try:
        opened = service.open(accepted=True, advisory_version="advisory.v1")
        resolved = service.resolve(opened.token)
        assert resolved.session_id == opened.record.session_id
        assert resolved.advisory_accepted_at == NOW
        issuer_a, issuer_b = uuid4(), uuid4()
        updated = service.update_selection(
            resolved, [issuer_a, issuer_b, issuer_a], QueryFilters(fiscal_years=[2025])
        )
        again = service.resolve(opened.token)
        assert again.selected_issuer_ids == (issuer_a, issuer_b) == updated.selected_issuer_ids
        assert again.filters.fiscal_years == [2025]
        clock.advance(timedelta(hours=2))
        with pytest.raises(SessionAccessError):
            service.resolve(opened.token)
        stored = service.get(opened.record.session_id)
        assert stored is not None and stored.status is ChatSessionStatus.expired
    finally:
        database.dispose()  # type: ignore[attr-defined]


def test_a_write_to_a_deleted_session_reports_it_and_never_recreates_the_row(
    pg_db: PgDatabase,
) -> None:
    """The UPDATE of a session that was deleted (visitor-history retention, ADR-0020) matches no
    row. The repository reports that; the service refuses the request; nothing is inserted."""
    service, database = _service(pg_db, FixedClock(NOW))
    repository = PostgresSessionRepository(database)  # type: ignore[arg-type]
    engine = pg_db.engine()
    try:
        opened = service.open(accepted=True, advisory_version="advisory.v1")
        assert repository.save(opened.record) is True
        with engine.begin() as connection:  # the UI role cannot delete; retention's role can
            connection.execute(text("DELETE FROM cii.chat_session"))

        assert repository.save(opened.record) is False
        with pytest.raises(SessionAccessError) as refused:
            service.update_selection(opened.record, [uuid4()], QueryFilters())
        assert refused.value.reason == "session_invalid"
        with pytest.raises(SessionAccessError):
            service.resolve(opened.token)
        service.close(opened.record)  # nothing left to close: not an error
        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM cii.chat_session")).scalar_one() == 0
    finally:
        engine.dispose()
        database.dispose()  # type: ignore[attr-defined]


def test_the_database_holds_no_token_and_records_the_advisory(pg_db: PgDatabase) -> None:
    clock = FixedClock(NOW)
    service, database = _service(pg_db, clock)
    try:
        opened = service.open(accepted=True, advisory_version="advisory.v1")
    finally:
        database.dispose()  # type: ignore[attr-defined]
    engine = pg_db.engine()
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT user_ref, advisory_version, advisory_accepted_at, expires_at "
                     "FROM cii.chat_session")
            ).one()
            dump = connection.execute(
                text("SELECT row_to_json(s)::text FROM cii.chat_session s")
            ).scalar_one()
    finally:
        engine.dispose()
    assert row.user_ref.startswith("anon:") and opened.token not in dump
    assert row.advisory_version == "advisory.v1"
    assert row.expires_at == NOW + timedelta(hours=1)


def test_the_advisory_columns_must_be_set_together(pg_db: PgDatabase) -> None:
    engine = pg_db.engine("cii_app")
    try:
        with engine.begin() as connection, pytest.raises(DBAPIError) as excinfo:
            connection.execute(
                text("INSERT INTO cii.chat_session (user_ref, advisory_version) "
                     "VALUES ('anon:x', 'advisory.v1')")
            )
        assert "ck_session_advisory_pair" in str(excinfo.value)
    finally:
        engine.dispose()


def test_one_active_session_per_visitor_reference(pg_db: PgDatabase) -> None:
    engine = pg_db.engine("cii_app")
    insert = text(
        "INSERT INTO cii.chat_session (user_ref, status, advisory_version, advisory_accepted_at) "
        "VALUES ('anon:same', :status, 'advisory.v1', now())"
    )
    try:
        with engine.begin() as connection:
            connection.execute(insert, {"status": "active"})
            connection.execute(insert, {"status": "closed"})
        with engine.begin() as connection, pytest.raises(DBAPIError) as excinfo:
            connection.execute(insert, {"status": "active"})
        assert "ux_chat_session_active_user" in str(excinfo.value)
    finally:
        engine.dispose()


def test_the_ui_role_cannot_delete_sessions(pg_db: PgDatabase) -> None:
    engine = pg_db.engine("cii_app")
    try:
        with engine.begin() as connection, pytest.raises(DBAPIError) as excinfo:
            connection.execute(text("DELETE FROM cii.chat_session"))
        assert "permission denied" in str(excinfo.value).lower()
    finally:
        engine.dispose()
