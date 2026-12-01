"""Anonymous visitor sessions (ADR-0017 D-01; E §3.10 ``chat_session`` + migration 0015).

The public API has no login. A visitor opens a session by accepting the current visitor advisory
and data-handling notice; the server then issues a random session token once. CII never stores
that token: the session row holds only ``user_ref = 'anon:' + HMAC-SHA256(server key, token)``
(K §7), so a database reader cannot recover or replay a visitor's token, and nothing in the row
identifies the visitor.

Rules implemented here:

* ``open`` creates a session only with ``accepted=True`` and the advisory version currently in
  force; the accepted version and time are recorded (``advisory_version``, ``advisory_accepted_at``).
* The canonical public API v1 (ADR-0018) uses two steps instead: ``create_pending`` issues a token
  for a session that has not accepted anything yet (both advisory columns NULL, which migration
  0015's ``ck_session_advisory_pair`` allows), and ``accept`` records the acceptance of the current
  version for the session the bearer token identifies. ``resolve_accepted`` refuses a pending
  session with ``advisory_not_accepted``, so no research runs before acceptance.
* A session expires ``ttl`` after its last activity; an expired or closed session is refused.
* The selection holds at most five issuers (D-35; DDL CHECK) and is validated by the caller.
* Tokens are compared only through their keyed hash; a malformed token is refused without a
  database lookup.
* A session row can disappear between a request's read and its write: the visitor-history
  retention of ADR-0020 deletes eligible sessions, and a request's activity update waits for a
  retention batch that holds the row. ``SessionRepository.save`` therefore reports whether the row
  still exists and never re-creates it, and a request whose session is gone is refused with
  ``session_invalid`` exactly like an unknown token. It is never served as if the session existed.

The HMAC key is a deployment secret (``CII_SESSION_HMAC_KEY``). Without it, the composition root
uses a random per-process key outside production (sessions then end with the process) and refuses
to start in production.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text

from cii.contracts.agent import QueryFilters
from cii.contracts.app_views import SessionState
from cii.contracts.enums import ChatSessionStatus, ErrorCode
from cii.contracts.errors import ToolInputError
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import TransactionalDatabase

SESSION_TOKEN_BYTES = 32
MAX_SELECTED_ISSUERS = 5
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{40,64}$")
_USER_REF_PREFIX = "anon:"


class SessionAccessError(Exception):
    """A session condition of the access boundary, not a domain error.

    ``reason`` is ``session_invalid`` (missing, malformed, unknown, closed or expired token) or
    ``advisory_not_accepted``. The conventions §3.7 error-code set has no session code, so the
    HTTP layer maps this to its own boundary codes instead of borrowing an unrelated domain code.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def session_invalid() -> SessionAccessError:
    return SessionAccessError("session_invalid")


@dataclass(frozen=True)
class SessionRecord:
    session_id: UUID
    user_ref: str
    status: ChatSessionStatus
    selected_issuer_ids: tuple[UUID, ...]
    filters: QueryFilters
    advisory_version: str | None  # None until the advisory is accepted (two-step flow)
    advisory_accepted_at: datetime | None
    created_at: datetime
    last_active_at: datetime
    expires_at: datetime

    def state(self) -> SessionState:
        return SessionState(
            session_id=self.session_id,
            status=self.status,
            selected_issuer_ids=list(self.selected_issuer_ids),
            filters=self.filters,
            created_at=self.created_at,
            last_active_at=self.last_active_at,
        )

    @property
    def advisory_accepted(self) -> bool:
        return self.advisory_accepted_at is not None

    @property
    def requester(self) -> str:
        """``requested_by`` value for jobs this session enqueues (G §11: 'ui:<session hmac>')."""
        return "ui:" + self.user_ref.removeprefix(_USER_REF_PREFIX)[:32]


@runtime_checkable
class SessionRepository(Protocol):
    def create(self, record: SessionRecord) -> None: ...

    def by_user_ref(self, user_ref: str) -> SessionRecord | None: ...

    def by_id(self, session_id: UUID) -> SessionRecord | None: ...

    def save(self, record: SessionRecord) -> bool:
        """Update the stored session; ``False`` when its row no longer exists.

        Never inserts: a session deleted since it was read (retention, ADR-0020) stays deleted.
        """
        ...


class InMemorySessionRepository:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_id: dict[UUID, SessionRecord] = {}

    def create(self, record: SessionRecord) -> None:
        with self._lock:
            self._by_id[record.session_id] = record

    def by_user_ref(self, user_ref: str) -> SessionRecord | None:
        with self._lock:
            return next(
                (
                    r
                    for r in self._by_id.values()
                    if r.user_ref == user_ref and r.status is ChatSessionStatus.active
                ),
                None,
            )

    def by_id(self, session_id: UUID) -> SessionRecord | None:
        with self._lock:
            return self._by_id.get(session_id)

    def save(self, record: SessionRecord) -> bool:
        with self._lock:
            if record.session_id not in self._by_id:
                return False
            self._by_id[record.session_id] = record
            return True


_SESSION_COLUMNS = (
    "session_id, user_ref, status, selected_issuer_ids, filters, advisory_version, "
    "advisory_accepted_at, created_at, last_active_at, expires_at"
)


def _record(row: Any) -> SessionRecord:
    return SessionRecord(
        session_id=row.session_id,
        user_ref=row.user_ref,
        status=ChatSessionStatus(row.status),
        selected_issuer_ids=tuple(row.selected_issuer_ids or ()),
        filters=QueryFilters.model_validate(row.filters or {}),
        advisory_version=row.advisory_version,
        advisory_accepted_at=row.advisory_accepted_at,
        created_at=row.created_at,
        last_active_at=row.last_active_at,
        expires_at=row.expires_at,
    )


class PostgresSessionRepository:
    """``cii.chat_session`` (written by the UI role ``cii_app``: E §3.13 grants INSERT/UPDATE)."""

    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def create(self, record: SessionRecord) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                text(
                    f"INSERT INTO cii.chat_session ({_SESSION_COLUMNS}) VALUES (:session_id, "
                    ":user_ref, :status, CAST(:selected AS uuid[]), CAST(:filters AS jsonb), "
                    ":advisory_version, :advisory_accepted_at, :created_at, :last_active_at, "
                    ":expires_at)"
                ),
                self._parameters(record),
            )

    def save(self, record: SessionRecord) -> bool:
        # The UPDATE waits for a transaction that holds the row (a retention batch locks the
        # sessions it is about to delete). If that transaction deleted the row, the UPDATE matches
        # nothing: the row count is the only sign, so it is returned and never ignored.
        with self._database.transaction() as connection:
            updated = connection.execute(
                text(
                    "UPDATE cii.chat_session SET status = :status, "
                    "selected_issuer_ids = CAST(:selected AS uuid[]), "
                    "filters = CAST(:filters AS jsonb), last_active_at = :last_active_at, "
                    "expires_at = :expires_at, advisory_version = :advisory_version, "
                    "advisory_accepted_at = :advisory_accepted_at WHERE session_id = :session_id"
                ),
                self._parameters(record),
            ).rowcount
        return updated == 1

    def by_user_ref(self, user_ref: str) -> SessionRecord | None:
        with self._database.transaction() as connection:
            row = connection.execute(
                text(
                    f"SELECT {_SESSION_COLUMNS} FROM cii.chat_session "
                    "WHERE user_ref = :user_ref AND status = 'active'"
                ),
                {"user_ref": user_ref},
            ).first()
        return _record(row) if row is not None else None

    def by_id(self, session_id: UUID) -> SessionRecord | None:
        with self._database.transaction() as connection:
            row = connection.execute(
                text(f"SELECT {_SESSION_COLUMNS} FROM cii.chat_session WHERE session_id = :id"),
                {"id": session_id},
            ).first()
        return _record(row) if row is not None else None

    @staticmethod
    def _parameters(record: SessionRecord) -> dict[str, Any]:
        return {
            "session_id": record.session_id,
            "user_ref": record.user_ref,
            "status": record.status.value,
            "selected": [str(issuer_id) for issuer_id in record.selected_issuer_ids],
            "filters": json.dumps(record.filters.model_dump(mode="json"), sort_keys=True),
            "advisory_version": record.advisory_version,
            "advisory_accepted_at": record.advisory_accepted_at,
            "created_at": record.created_at,
            "last_active_at": record.last_active_at,
            "expires_at": record.expires_at,
        }


@dataclass(frozen=True, slots=True)
class OpenedSession:
    token: str  # returned to the visitor once; never stored
    record: SessionRecord


class VisitorSessionService:
    def __init__(
        self,
        repository: SessionRepository,
        *,
        hmac_key: str,
        advisory_version: str,
        ttl: timedelta = timedelta(hours=24),
        clock: Clock | None = None,
    ) -> None:
        if len(hmac_key) < 32:
            raise ValueError("the session HMAC key must be at least 32 characters")
        if ttl <= timedelta(0):
            raise ValueError("the session ttl must be positive")
        self._repository = repository
        self._key = hmac_key.encode()
        self._advisory_version = advisory_version
        self._ttl = ttl
        self._clock = clock or SystemClock()

    def __repr__(self) -> str:
        return f"VisitorSessionService(advisory_version={self._advisory_version!r})"

    @property
    def advisory_version(self) -> str:
        return self._advisory_version

    def user_ref_for(self, token: str) -> str:
        digest = hmac.new(self._key, token.encode(), hashlib.sha256).hexdigest()
        return _USER_REF_PREFIX + digest

    def _save(self, record: SessionRecord) -> None:
        """Write ``record``; refuse the request when the session row no longer exists.

        The row was there when this request read it. If it is gone now (deleted by the retention
        job while the write waited for it), the request must not continue as if it had a session.
        """
        if not self._repository.save(record):
            raise session_invalid()

    def open(self, *, accepted: bool, advisory_version: str) -> OpenedSession:
        if not accepted or advisory_version != self._advisory_version:
            raise SessionAccessError("advisory_not_accepted")
        now = self._clock.now()
        token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
        record = SessionRecord(
            session_id=uuid.uuid4(),
            user_ref=self.user_ref_for(token),
            status=ChatSessionStatus.active,
            selected_issuer_ids=(),
            filters=QueryFilters(),
            advisory_version=self._advisory_version,
            advisory_accepted_at=now,
            created_at=now,
            last_active_at=now,
            expires_at=now + self._ttl,
        )
        self._repository.create(record)
        return OpenedSession(token=token, record=record)

    def create_pending(self) -> OpenedSession:
        """A session that has not accepted the advisory yet (canonical API v1, ADR-0018).

        The token is returned once; only its keyed hash is stored. Research is refused until
        ``accept`` records the acceptance of the advisory version in force.
        """
        now = self._clock.now()
        token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
        record = SessionRecord(
            session_id=uuid.uuid4(),
            user_ref=self.user_ref_for(token),
            status=ChatSessionStatus.active,
            selected_issuer_ids=(),
            filters=QueryFilters(),
            advisory_version=None,
            advisory_accepted_at=None,
            created_at=now,
            last_active_at=now,
            expires_at=now + self._ttl,
        )
        self._repository.create(record)
        return OpenedSession(token=token, record=record)

    def accept(self, record: SessionRecord, *, advisory_version: str) -> SessionRecord:
        """Record explicit acceptance of the advisory version in force (idempotent per version).

        A different version than the one in force is refused with ``advisory_not_accepted``.
        Accepting again keeps the first acceptance time.
        """
        if advisory_version != self._advisory_version:
            raise SessionAccessError("advisory_not_accepted")
        if record.advisory_version == advisory_version and record.advisory_accepted_at is not None:
            return record
        updated = replace(
            record,
            advisory_version=advisory_version,
            advisory_accepted_at=self._clock.now(),
        )
        self._save(updated)
        return updated

    def resolve_accepted(self, token: str | None, *, touch: bool = True) -> SessionRecord:
        """``resolve`` plus the advisory gate: the current version must have been accepted."""
        record = self.resolve(token, touch=touch)
        if record.advisory_version != self._advisory_version or record.advisory_accepted_at is None:
            raise SessionAccessError("advisory_not_accepted")
        return record

    def resolve(self, token: str | None, *, touch: bool = True) -> SessionRecord:
        """The active session of ``token``; raises ``session_invalid`` otherwise.

        With ``touch`` the activity update is also the proof that the session still exists: a
        session deleted after it was read is refused here, before the request does anything else.
        A committed touch makes the session recent, so retention leaves it alone for three days.
        """
        if token is None or not _TOKEN.fullmatch(token):
            raise session_invalid()
        record = self._repository.by_user_ref(self.user_ref_for(token))
        now = self._clock.now()
        if record is None or record.status is not ChatSessionStatus.active:
            raise session_invalid()
        if record.expires_at <= now:
            self._repository.save(replace(record, status=ChatSessionStatus.expired))
            raise session_invalid()
        if touch:
            record = replace(record, last_active_at=now, expires_at=now + self._ttl)
            self._save(record)
        return record

    def update_selection(
        self, record: SessionRecord, issuer_ids: list[UUID], filters: QueryFilters
    ) -> SessionRecord:
        unique = list(dict.fromkeys(issuer_ids))
        if len(unique) > MAX_SELECTED_ISSUERS:
            raise ToolInputError(
                ErrorCode.INPUT_TOO_MANY_ISSUERS,
                retryable=False,
                user_message=f"At most {MAX_SELECTED_ISSUERS} companies can be selected.",
                details={"max_issuers": MAX_SELECTED_ISSUERS},
            )
        updated = replace(record, selected_issuer_ids=tuple(unique), filters=filters)
        self._save(updated)
        return updated

    def close(self, record: SessionRecord) -> None:
        # Closing a session whose row is already gone leaves nothing to close: not an error.
        self._repository.save(replace(record, status=ChatSessionStatus.closed))

    def get(self, session_id: UUID) -> SessionRecord | None:
        return self._repository.by_id(session_id)


__all__ = [
    "MAX_SELECTED_ISSUERS",
    "InMemorySessionRepository",
    "OpenedSession",
    "PostgresSessionRepository",
    "SessionAccessError",
    "SessionRecord",
    "SessionRepository",
    "VisitorSessionService",
    "session_invalid",
]
