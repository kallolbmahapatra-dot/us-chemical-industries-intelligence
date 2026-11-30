"""Single-request queue and bounded retry for the shared IIT chat key (ADR-0013; ADR-0017 D-06).

What the service documents (Track B inference API guide): one active request per group key
across everyone who uses that key, 60 requests per minute per key, and ``429`` for a second
concurrent request; for temporary ``429`` or ``503`` errors, retry with increasing delays such as
2, 4 and 8 seconds and stop after the retry limit.

What this module does about it. ``QueuedChatModel`` wraps any ``ChatModel``:

* **One request at a time.** Every call passes a first-in-first-out gate. Wrappers that are built
  for the same service and key share one gate (``gate_for``), so two components of one process can
  never issue parallel requests with the same key.
* **Pacing.** Request starts are spaced so that the documented per-minute limit is not exceeded.
* **Bounded retry of temporary failures only.** An error is retried when the adapter classified it
  as retryable (``429``, ``5xx``, timeout, connection). Authentication failures, rejected
  requests, context overflow, TLS failures and malformed or refused responses are never retried.
  The delays are 2, 4 and 8 seconds by default.
* **A bounded total.** The caller accepts waiting ``queue_wait_s`` for its turn plus one request
  timeout. A retry happens only if its delay still fits in that envelope, and each attempt's
  timeout is cut to what remains, so a call never runs past ``queue_wait_s + timeout_s``.
  A request that cannot start in time fails with ``LLM_RATE_LIMITED`` (retryable) without
  reaching the provider.

Limits of this module, stated plainly: the gate is per process. Two processes (or two people) that
share the key are not coordinated by it; the service then answers ``429`` and the retry policy
above applies. Run a single API process per key, or expect retries.

Nothing here logs prompts, completions, keys or headers; log records carry counts and codes only.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ModelError
from cii.contracts.model_gateway import ChatRequest, ChatResponse
from cii.platform.models.gateway import ChatModel

_log = logging.getLogger(__name__)

DEFAULT_RETRY_DELAYS_S: tuple[float, ...] = (2.0, 4.0, 8.0)
_MIN_ATTEMPT_TIMEOUT_S = 1.0
_PROVIDER = "iit_chat"


def gate_identity(base_url: str, api_key: str) -> str:
    """An opaque identifier of one service-and-key pair; the key cannot be recovered from it."""
    return hashlib.sha256(f"{base_url}\x00{api_key}".encode()).hexdigest()


class FifoGate:
    """A mutual-exclusion gate that admits waiters strictly in arrival order.

    ``threading.Lock`` makes no ordering promise, so a busy system could starve an early request.
    Here every waiter owns an event and is woken only when it reaches the head of the queue.
    """

    def __init__(self) -> None:
        self._mutex = threading.Lock()
        self._waiters: deque[threading.Event] = deque()
        self._held = False

    def acquire(self, timeout_s: float) -> bool:
        """Wait up to ``timeout_s`` for a turn; ``False`` means the turn never came."""
        ticket = threading.Event()
        with self._mutex:
            if not self._held and not self._waiters:
                self._held = True
                return True
            self._waiters.append(ticket)
        if ticket.wait(timeout=max(0.0, timeout_s)):
            return True
        with self._mutex:
            if ticket.is_set():  # granted between the timeout and taking the mutex
                return True
            self._waiters.remove(ticket)
            return False

    def release(self) -> None:
        with self._mutex:
            if not self._held:
                raise RuntimeError("release of a gate that is not held")
            if self._waiters:
                self._waiters.popleft().set()  # ownership passes directly to the next waiter
            else:
                self._held = False

    @property
    def waiting(self) -> int:
        with self._mutex:
            return len(self._waiters)


@dataclass
class _SharedState:
    gate: FifoGate
    last_start: float | None = None


_registry_lock = threading.Lock()
_registry: dict[str, _SharedState] = {}


def _shared_state(identity: str) -> _SharedState:
    with _registry_lock:
        state = _registry.get(identity)
        if state is None:
            state = _registry[identity] = _SharedState(gate=FifoGate())
        return state


def gate_for(identity: str) -> FifoGate:
    """The process-wide gate of one service-and-key pair (see ``gate_identity``)."""
    return _shared_state(identity).gate


def reset_gates_for_tests() -> None:
    """Forget every shared gate. Tests only: production code never drops a gate."""
    with _registry_lock:
        _registry.clear()


@dataclass(frozen=True, slots=True)
class QueuePolicy:
    """Retry and pacing bounds. Defaults follow the service guide."""

    retry_delays_s: Sequence[float] = DEFAULT_RETRY_DELAYS_S
    max_retries: int = 3
    queue_wait_s: float = 120.0
    requests_per_minute: int = 60

    def __post_init__(self) -> None:
        if not 0 <= self.max_retries <= len(self.retry_delays_s):
            raise ValueError("max_retries must be between 0 and the number of retry delays")
        if any(delay <= 0 for delay in self.retry_delays_s):
            raise ValueError("retry delays must be positive")
        if not 0 < self.queue_wait_s <= 600:
            raise ValueError("queue_wait_s must be greater than 0 and at most 600")
        if not 1 <= self.requests_per_minute <= 60:
            raise ValueError("requests_per_minute must be between 1 and 60")

    @property
    def min_start_interval_s(self) -> float:
        return 60.0 / self.requests_per_minute


def _queue_timeout() -> ModelError:
    return ModelError(
        ErrorCode.LLM_RATE_LIMITED,
        retryable=True,
        user_message="The model service is busy; the request could not start in time.",
        details={"provider": _PROVIDER, "failure": "queue_timeout"},
    )


class QueuedChatModel:
    """``ChatModel`` that serializes, paces and (boundedly) retries calls to a shared key."""

    def __init__(
        self,
        inner: ChatModel,
        *,
        identity: str,
        policy: QueuePolicy | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._inner = inner
        self._policy = policy or QueuePolicy()
        self._state = _shared_state(identity)
        self._clock = clock
        self._sleep = sleep

    def __repr__(self) -> str:
        return f"QueuedChatModel(policy={self._policy!r})"

    @property
    def policy(self) -> QueuePolicy:
        return self._policy

    def _pace(self) -> None:
        """Hold the gate until the per-minute spacing since the previous start has passed."""
        previous = self._state.last_start
        if previous is not None:
            wait = previous + self._policy.min_start_interval_s - self._clock()
            if wait > 0:
                self._sleep(wait)
        self._state.last_start = self._clock()

    def complete(self, req: ChatRequest) -> ChatResponse:
        started = self._clock()
        envelope_end = started + self._policy.queue_wait_s + req.timeout_s
        if not self._state.gate.acquire(self._policy.queue_wait_s):
            _log.warning("iit_chat queue wait exceeded purpose=%s", req.purpose.value)
            raise _queue_timeout()
        try:
            return self._attempts(req, envelope_end)
        finally:
            self._state.gate.release()

    def _attempts(self, req: ChatRequest, envelope_end: float) -> ChatResponse:
        failures = 0
        while True:
            self._pace()
            remaining = envelope_end - self._clock()
            if remaining < _MIN_ATTEMPT_TIMEOUT_S:
                raise _queue_timeout()
            attempt = (
                req
                if remaining >= req.timeout_s
                else req.model_copy(update={"timeout_s": remaining})
            )
            error: ModelError | None = None
            try:
                return self._inner.complete(attempt)
            except ModelError as exc:
                error = exc
            failures += 1
            if not error.retryable or failures > self._policy.max_retries:
                raise error
            delay = self._policy.retry_delays_s[failures - 1]
            if self._clock() + delay + _MIN_ATTEMPT_TIMEOUT_S > envelope_end:
                raise error  # the next attempt would not fit in the caller's envelope
            _log.info(
                "iit_chat retry attempt=%d delay_s=%.0f code=%s purpose=%s",
                failures,
                delay,
                error.code.value,
                req.purpose.value,
            )
            self._sleep(delay)


__all__ = [
    "DEFAULT_RETRY_DELAYS_S",
    "FifoGate",
    "QueuePolicy",
    "QueuedChatModel",
    "gate_for",
    "gate_identity",
    "reset_gates_for_tests",
]
