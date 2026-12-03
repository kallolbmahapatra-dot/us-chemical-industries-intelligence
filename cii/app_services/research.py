"""Research facade: selection, asynchronous research runs, history (F §2.10; I §7, §11).

The research agent (``cii.agents.api.ResearchAgent``) is synchronous and bounded by its own run
deadline. The HTTP API must not hold a request open for a whole run, so ``ResearchRunner`` runs the
agent on a small worker pool and lets clients poll progress or stream it:

* ``start`` validates the question and scope, applies the per-session question limit (I §4.2:
  20 per hour by default), allows one active run per session and a bounded number of runs in the
  process, pre-assigns the ``query_run_id`` and submits the run. It returns at once.
* ``view`` returns progress and, when finished, the answer. Runs still in memory are served from
  memory; finished runs are also served from the persisted ``query_run`` rows through
  ``QueryRunQuery``, which scopes every read to the owning session.
* ``wait`` blocks for new progress (used by the event stream), bounded by a timeout.

A run of another session is indistinguishable from a run that does not exist (``None``): session
isolation is enforced here and again by ``QueryRunQuery``.

The worker pool is small on purpose: every run calls the shared Qwen key, which serves one request
at a time (``cii.platform.models.queue``). More workers would only wait in that queue.
"""

from __future__ import annotations

import logging
import threading
import time
import unicodedata
import uuid
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from cii.agents.api import QueryRunQuery, ResearchAgent
from cii.agents.availability_notice import group_availability_warnings
from cii.app_services.sessions import SessionRecord, VisitorSessionService
from cii.catalogue.api import CatalogueQuery
from cii.contracts.agent import (
    DISCLAIMER,
    QUESTION_MAX_CHARS,
    SELECTION_MAX_ISSUERS,
    AnswerEnvelope,
    QueryFilters,
    ResearchRequest,
)
from cii.contracts.app_views import ProgressEvent, QueryRunSummary, SessionState
from cii.contracts.enums import ErrorCode, RunStatus
from cii.contracts.errors import CIIError, ToolInputError
from cii.platform.ratelimit import FixedWindowLimiter

_log = logging.getLogger(__name__)

RunState = Literal["running", "finished"]


@dataclass(frozen=True, slots=True)
class ResearchRunView:
    query_run_id: UUID
    state: RunState
    progress: tuple[ProgressEvent, ...]
    answer: AnswerEnvelope | None
    # The issuers the visitor asked about, in their order (empty for a run read back from storage
    # after a restart: the persisted scope is the effective one, see ``ResearchAppService.scope_of``).
    requested_issuer_ids: tuple[UUID, ...] = ()
    started_at: datetime | None = None


@dataclass
class _Run:
    query_run_id: UUID
    session_id: UUID
    started: float
    requested: tuple[UUID, ...] = ()
    started_at: datetime | None = None
    events: list[ProgressEvent] = field(default_factory=list)
    answer: AnswerEnvelope | None = None
    condition: threading.Condition = field(default_factory=threading.Condition)

    def add(self, event: ProgressEvent) -> None:
        with self.condition:
            self.events.append(event)
            self.condition.notify_all()

    def finish(self, answer: AnswerEnvelope) -> None:
        with self.condition:
            self.answer = answer
            self.condition.notify_all()

    def view(self) -> ResearchRunView:
        with self.condition:
            return ResearchRunView(
                query_run_id=self.query_run_id,
                state="finished" if self.answer is not None else "running",
                progress=tuple(self.events),
                answer=self.answer,
                requested_issuer_ids=self.requested,
                started_at=self.started_at,
            )


def _failed_envelope(query_run_id: UUID) -> AnswerEnvelope:
    return AnswerEnvelope(
        query_run_id=query_run_id,
        status=RunStatus.failed,
        answer_markdown=None,
        citations=[],
        calculations=[],
        warnings=[],
        freshness=[],
        refusal=None,
        disclaimer=DISCLAIMER,
        trace_id=None,
    )


def _busy(failure: str, message: str, retry_after_s: int | None = None) -> CIIError:
    details: dict[str, str | int] = {"failure": failure}
    if retry_after_s is not None:
        details["retry_after_s"] = retry_after_s
    return CIIError(
        ErrorCode.SESSION_RATE_LIMITED, retryable=True, user_message=message, details=details
    )


def normalize_question(text: str) -> str:
    """NFKC, control characters removed, whitespace collapsed (I §4.2); validated length."""
    normalized = unicodedata.normalize("NFKC", text)
    cleaned = "".join(ch for ch in normalized if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    collapsed = " ".join(cleaned.split())
    if not collapsed:
        raise ToolInputError(
            ErrorCode.INPUT_EMPTY, retryable=False, user_message="The question is empty."
        )
    if len(collapsed) > QUESTION_MAX_CHARS:
        raise ToolInputError(
            ErrorCode.INPUT_TOO_LONG,
            retryable=False,
            user_message=f"The question is longer than {QUESTION_MAX_CHARS} characters.",
            details={"max_length": QUESTION_MAX_CHARS},
        )
    return collapsed


class ResearchRunner:
    def __init__(
        self,
        agent: ResearchAgent,
        runs: QueryRunQuery,
        *,
        questions_per_hour: int = 20,
        max_active_runs: int = 8,
        workers: int = 2,
        retained_runs: int = 1000,
        clock: Callable[[], float] = time.monotonic,
        executor: ThreadPoolExecutor | None = None,
        wall_clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if max_active_runs < 1 or workers < 1 or retained_runs < max_active_runs:
            raise ValueError("invalid research runner limits")
        self._agent = agent
        self._runs_query = runs
        self._limiter = FixedWindowLimiter(questions_per_hour, 3600.0, clock=clock)
        self._max_active = max_active_runs
        self._retained = retained_runs
        self._clock = clock
        self._wall_clock = wall_clock
        self._executor = executor or ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="cii-research"
        )
        self._lock = threading.Lock()
        self._runs: OrderedDict[UUID, _Run] = OrderedDict()

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _active(self) -> list[_Run]:
        return [run for run in self._runs.values() if run.answer is None]

    def start(
        self,
        session: SessionRecord,
        question: str,
        *,
        issuer_ids: list[UUID],
        filters: QueryFilters,
        follow_up_of: UUID | None = None,
    ) -> UUID:
        text = normalize_question(question)
        with self._lock:
            active = self._active()
            if any(run.session_id == session.session_id for run in active):
                raise _busy(
                    "run_in_progress", "A question from this session is still being answered."
                )
            if len(active) >= self._max_active:
                raise CIIError(
                    ErrorCode.LLM_RATE_LIMITED,
                    retryable=True,
                    user_message="The research service is busy. Please retry shortly.",
                    details={"failure": "runner_busy", "retry_after_s": 30},
                )
            decision = self._limiter.check(str(session.session_id))
            if not decision.allowed:
                raise _busy(
                    "questions_per_hour",
                    "This session has reached its question limit. Please retry later.",
                    decision.retry_after_s,
                )
            run = _Run(
                query_run_id=uuid.uuid4(),
                session_id=session.session_id,
                started=self._clock(),
                requested=tuple(issuer_ids),
                started_at=self._wall_clock(),
            )
            self._runs[run.query_run_id] = run
            while len(self._runs) > self._retained:
                oldest_id, oldest = next(iter(self._runs.items()))
                if oldest.answer is None:
                    break  # never forget a run that is still in progress
                del self._runs[oldest_id]
        request = ResearchRequest(
            session_id=session.session_id,
            origin="ui",
            text=text,
            issuer_ids=issuer_ids,
            filters=filters,
            query_run_id=run.query_run_id,
            # the agent reads the earlier run only when it belongs to this session
            follow_up_of=follow_up_of,
        )
        self._executor.submit(self._execute, run, request)
        return run.query_run_id

    def _execute(self, run: _Run, request: ResearchRequest) -> None:
        answer: AnswerEnvelope
        try:
            answer = self._agent.run(request, on_progress=run.add)
        except Exception as exc:  # noqa: BLE001 - the agent contract is "always an envelope"
            _log.error(
                "research run failed outside the agent exception_type=%s", type(exc).__name__
            )
            answer = _failed_envelope(run.query_run_id)
        if answer.query_run_id != run.query_run_id:
            _log.error("research run returned a different query_run_id; answer discarded")
            answer = _failed_envelope(run.query_run_id)
        run.finish(answer)

    def _memory(self, session_id: UUID, query_run_id: UUID) -> _Run | None:
        with self._lock:
            run = self._runs.get(query_run_id)
        return run if run is not None and run.session_id == session_id else None

    def view(self, session_id: UUID, query_run_id: UUID) -> ResearchRunView | None:
        run = self._memory(session_id, query_run_id)
        if run is not None:
            return run.view()
        answer = self._runs_query.answer(session_id, query_run_id)
        if answer is None:
            return None
        # A run stored before 2026-12-02 carries one overdue-availability warning per issuer; it is served
        # with the one grouped notice a new answer carries (idempotent for a run that already has it).
        names = {f.issuer.issuer_id: f.issuer.name for f in answer.freshness}
        checked = {f.issuer.issuer_id: f.last_success_at for f in answer.freshness}
        grouped = group_availability_warnings(answer.warnings, names, checked)
        if grouped != list(answer.warnings):
            answer = answer.model_copy(update={"warnings": grouped})
        progress = self._runs_query.progress(session_id, query_run_id) or []
        return ResearchRunView(
            query_run_id=query_run_id, state="finished", progress=tuple(progress), answer=answer
        )

    def wait(
        self, session_id: UUID, query_run_id: UUID, *, seen: int, timeout_s: float
    ) -> ResearchRunView | None:
        """Block until there are more than ``seen`` events or the run finished (or timeout)."""
        run = self._memory(session_id, query_run_id)
        if run is None:
            return self.view(session_id, query_run_id)
        with run.condition:
            run.condition.wait_for(
                lambda: len(run.events) > seen or run.answer is not None, timeout=timeout_s
            )
        return run.view()

    def history(self, session_id: UUID, *, limit: int = 50) -> list[QueryRunSummary]:
        return self._runs_query.summaries(session_id, limit=limit)


class ResearchUnavailable(Exception):
    """Research chat is not available in this deployment (a provider or gate is missing).

    Raised before any run starts, so no question is accepted that could only fail later. The
    HTTP layer answers ``503 SERVICE_UNAVAILABLE``; ``reason`` is for the status page and logs.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ResearchAppService:
    """Selection and research entry points used by the HTTP layer (F §2.10)."""

    def __init__(
        self,
        sessions: VisitorSessionService,
        catalogue: CatalogueQuery,
        runner: ResearchRunner,
        *,
        unavailable_reason: str | None = None,
    ) -> None:
        self._sessions = sessions
        self._catalogue = catalogue
        self._runner = runner
        self._unavailable_reason = unavailable_reason

    @property
    def unavailable_reason(self) -> str | None:
        """Why research chat cannot run in this deployment (``None`` when it can)."""
        return self._unavailable_reason

    def _validated_issuers(self, issuer_ids: list[UUID]) -> list[UUID]:
        unique = list(dict.fromkeys(issuer_ids))
        if len(unique) > SELECTION_MAX_ISSUERS:
            raise ToolInputError(
                ErrorCode.INPUT_TOO_MANY_ISSUERS,
                retryable=False,
                user_message=f"At most {SELECTION_MAX_ISSUERS} companies can be selected.",
                details={"max_issuers": SELECTION_MAX_ISSUERS},
            )
        for issuer_id in unique:
            entry = self._catalogue.get_entry(issuer_id)
            if not entry.selectable:
                raise ToolInputError(
                    ErrorCode.INPUT_INVALID_ISSUER,
                    retryable=False,
                    user_message="A selected company is not available for research.",
                )
        return unique

    def update_selection(
        self, session: SessionRecord, issuer_ids: list[UUID], filters: QueryFilters
    ) -> SessionState:
        validated = self._validated_issuers(issuer_ids)
        return self._sessions.update_selection(session, validated, filters).state()

    def ask(
        self,
        session: SessionRecord,
        question: str,
        *,
        issuer_ids: list[UUID] | None = None,
        filters: QueryFilters | None = None,
        follow_up_of: UUID | None = None,
    ) -> UUID:
        if self._unavailable_reason is not None:
            raise ResearchUnavailable(self._unavailable_reason)
        scope = (
            self._validated_issuers(issuer_ids)
            if issuer_ids is not None
            else list(session.selected_issuer_ids)
        )
        return self._runner.start(
            session,
            question,
            issuer_ids=scope,
            filters=filters or session.filters,
            follow_up_of=follow_up_of,
        )

    def view(self, session: SessionRecord, query_run_id: UUID) -> ResearchRunView | None:
        return self._runner.view(session.session_id, query_run_id)

    def wait(
        self, session: SessionRecord, query_run_id: UUID, *, seen: int, timeout_s: float
    ) -> ResearchRunView | None:
        return self._runner.wait(session.session_id, query_run_id, seen=seen, timeout_s=timeout_s)

    def history(self, session: SessionRecord, *, limit: int = 50) -> list[QueryRunSummary]:
        return self._runner.history(session.session_id, limit=limit)

    def scope_of(self, session: SessionRecord, query_run_id: UUID) -> QueryRunSummary | None:
        """The persisted summary of one finished run of this session (its effective scope).

        ``query_run.scope_issuer_ids`` holds the scope the agent actually used once a run finishes
        (``cii.agents.agent``), which is what the public answer's ``context`` reports. Only the
        session's most recent runs are searched; an older run reports an unknown scope.
        """
        for summary in self._runner.history(session.session_id, limit=100):
            if summary.query_run_id == query_run_id:
                return summary
        return None

    @property
    def selection_max_issuers(self) -> int:
        """How many issuers a visitor may name explicitly for one question (D-35)."""
        return SELECTION_MAX_ISSUERS


__all__ = [
    "ResearchAppService",
    "ResearchRunView",
    "ResearchRunner",
    "ResearchUnavailable",
    "normalize_question",
]
