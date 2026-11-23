"""Connect-time database failures as the real driver raises them (review finding F-02).

libpq reports a connection that fails *while connecting* as ``psycopg.OperationalError`` whose
``sqlstate`` is ``None``: the SQLSTATE the server sent is only inside the message text. A test
that raises ``psycopg.errors.InvalidCatalogName`` (SQLSTATE 3D000) therefore exercises a path the
driver never takes for a missing database. The cases here are recorded from the real
libpq 18 -> psycopg 3.3.9 -> SQLAlchemy 2.0 stack by ``tests/tools/record_libpq_connect_errors.py``
(loopback wire-protocol stand-in, no provider) and replayed without any socket.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import psycopg
import psycopg.errors
import pytest
from sqlalchemy.exc import OperationalError as SAOperationalError

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import StorageError
from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase, translate_database_error
from tests.fakes.sqlalchemy_stub import DIRECT_URL
from tests.helpers import DB_TEST_PASSWORD

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "postgres" / "libpq_connect_errors.json"
RECORDED = json.loads(FIXTURE.read_text(encoding="utf-8"))
CASES: dict[str, dict[str, Any]] = {case["name"]: case for case in RECORDED["cases"]}

# case name -> (failure, retryable). Every recorded case must appear here.
EXPECTED: dict[str, tuple[str, bool]] = {
    # nonexistent database: permanent, never retried
    "nonexistent_database": ("database_missing", False),
    "nonexistent_database_named_like_a_marker": ("database_missing", False),
    # bad credentials: permanent
    "bad_credentials": ("authentication", False),
    "bad_credentials_role_named_like_a_marker": ("authentication", False),
    "role_missing": ("authentication", False),
    # connection refused: the server may be restarting, so retryable
    "connection_refused": ("unavailable", True),
    # connection timeout: retryable
    "connect_timeout": ("connect_timeout", True),
    # transient connection drops and capacity / start-up conditions: retryable
    "transient_drop_before_startup": ("unavailable", True),
    "transient_drop_during_startup": ("unavailable", True),
    "server_starting_up": ("unavailable", True),
    "too_many_connections": ("unavailable", True),
    # permanent configuration failures: never retried
    "permanent_pooler_rejects_startup_parameter": ("configuration", False),
    "permanent_unusable_root_certificate": ("tls", False),
    "permanent_server_has_no_tls": ("tls", False),
}

_DRIVER_CLASSES: dict[str, type[psycopg.Error]] = {
    "psycopg.OperationalError": psycopg.OperationalError,
    "psycopg.errors.ConnectionTimeout": psycopg.errors.ConnectionTimeout,
}


def _driver_error(case: dict[str, Any]) -> psycopg.Error:
    return _DRIVER_CLASSES[case["driver_class"]](case["message"])


def _as_sqlalchemy_raises_it(case: dict[str, Any]) -> SAOperationalError:
    assert case["wrapper"] == "sqlalchemy.exc.OperationalError"
    return SAOperationalError("SELECT 1", {"password": DB_TEST_PASSWORD}, _driver_error(case))


def test_every_recorded_case_has_an_expectation_and_the_fixture_is_the_pinned_stack() -> None:
    assert set(CASES) == set(EXPECTED)
    provenance = RECORDED["provenance"]
    assert (provenance["psycopg"], provenance["sqlalchemy"]) == (psycopg.__version__, "2.0.58")
    assert provenance["libpq"] == 180006


def test_the_premise_connect_time_failures_carry_no_sqlstate() -> None:
    """If a driver upgrade starts supplying SQLSTATE here, the recording must be refreshed."""
    for name, case in CASES.items():
        assert case["sqlstate"] is None, name
        assert _driver_error(case).sqlstate is None, name


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_recorded_driver_errors_are_classified(name: str) -> None:
    failure, retryable = EXPECTED[name]
    for raised in (_driver_error(CASES[name]), _as_sqlalchemy_raises_it(CASES[name])):
        error = translate_database_error(raised, operation="read")
        assert (error.details["failure"], error.retryable) == (failure, retryable), name
        assert error.code is ErrorCode.STORE_READ_FAILED
        assert error.details["sqlstate"] is None  # reported only when the driver supplied it
        rendered = error.to_payload().model_dump_json()
        assert "127.0.0.1" not in rendered and "cii_app" not in rendered
        assert DB_TEST_PASSWORD not in rendered


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_health_check_reports_recorded_failures_without_chaining(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through the real SQLAlchemy engine: what psycopg.connect raises is what reaches CII."""
    raised = _driver_error(CASES[name])

    def failing_connect(*_args: Any, **_kwargs: Any) -> Any:
        raise raised

    monkeypatch.setattr(psycopg, "connect", failing_connect)
    database = SqlAlchemyDatabase(DatabaseConfig(url=DIRECT_URL))
    try:
        with pytest.raises(StorageError) as caught:
            database.health_check()
    finally:
        database.dispose()
    failure, retryable = EXPECTED[name]
    assert (caught.value.details["failure"], caught.value.retryable) == (failure, retryable)
    assert caught.value.__cause__ is None and caught.value.__context__ is None


# --- the message must not be steered by identifiers it merely quotes ------------------------


_CONNECT = 'connection failed: connection to server at "h" failed: FATAL:  '


@pytest.mark.parametrize(
    ("server_text", "failure", "retryable"),
    [
        # A database, role or relation whose NAME looks like an error phrase.
        ('database "timeout expired" does not exist', "database_missing", False),
        ('database "statement timeout" does not exist', "database_missing", False),
        ('database "server closed the connection unexpectedly" does not exist',
         "database_missing", False),
        ('role "authentication failed" does not exist', "authentication", False),
        ('no pg_hba.conf entry for host "10.0.0.1", user "u", database "d", SSL encryption',
         "authentication", False),
    ],
)
def test_quoted_identifiers_cannot_steer_the_classification(
    server_text: str, failure: str, retryable: bool
) -> None:
    error = translate_database_error(
        psycopg.OperationalError(_CONNECT + server_text), operation="read"
    )
    assert (error.details["failure"], error.retryable) == (failure, retryable)


def test_a_query_time_error_naming_a_relation_like_a_timeout_is_not_a_timeout() -> None:
    error = translate_database_error(
        psycopg.errors.UndefinedTable('relation "timeout expired" does not exist'),
        operation="read",
    )
    assert (error.details["failure"], error.retryable) == ("database_error", False)
    assert error.details["sqlstate"] == "42P01"


def test_sqlstate_wins_over_words_in_the_message_when_the_driver_supplies_it() -> None:
    error = translate_database_error(
        psycopg.errors.InvalidCatalogName('database "certificate" does not exist'),
        operation="read",
    )
    assert (error.details["failure"], error.retryable) == ("database_missing", False)
    assert error.details["sqlstate"] == "3D000"


def test_a_server_answer_outranks_a_transport_failure_in_a_combined_message() -> None:
    """libpq concatenates one line per address it tried; a definite server rejection on any of
    them decides the outcome, because retrying cannot change it."""
    message = (
        'connection failed: connection to server at "h" (::1), port 5432 failed: '
        "Connection refused\n\tIs the server running on that host and accepting TCP/IP "
        'connections?\nconnection to server at "h" (10.0.0.1), port 5432 failed: FATAL:  '
        'database "d" does not exist'
    )
    error = translate_database_error(psycopg.OperationalError(message), operation="read")
    assert (error.details["failure"], error.retryable) == ("database_missing", False)


def test_unrecognised_connect_failures_stay_retryable_and_unlabelled() -> None:
    """Documented limit: messages are matched in English only; anything not recognised is a
    retryable availability failure, and a caller's bounded retry budget ends the retrying."""
    error = translate_database_error(
        psycopg.OperationalError('connection failed: connection to server at "h" failed: '
                                 "FATAL:  <a message this classifier has never seen>"),
        operation="read",
    )
    assert (error.details["failure"], error.retryable) == ("unavailable", True)
