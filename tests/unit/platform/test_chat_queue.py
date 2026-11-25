"""Single-request queue, pacing and bounded retry for the shared IIT chat key.

Everything runs against fakes and a fake clock: no provider is contacted and no real time passes
in the retry tests. The concurrency tests use a handful of local threads against a fake model.
"""

from __future__ import annotations

import logging
import threading
import time

import pytest

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ModelError
from cii.contracts.model_gateway import ChatRequest, ChatResponse, TokenUsage
from cii.platform.models.queue import (
    DEFAULT_RETRY_DELAYS_S,
    FifoGate,
    QueuedChatModel,
    QueuePolicy,
    gate_for,
    gate_identity,
    reset_gates_for_tests,
)
from tests.fakes.chat import FakeChatModel
from tests.helpers import IIT_TEST_KEY, chat_request

SECRET_PROMPT = "prompt-text-DO-NOT-LOG-4410"


@pytest.fixture(autouse=True)
def _fresh_gates() -> None:
    reset_gates_for_tests()


class FakeTime:
    """A clock whose ``sleep`` advances it, so retry schedules are observable without waiting."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _error(code: ErrorCode, *, retryable: bool, failure: str) -> ModelError:
    return ModelError(
        code, retryable=retryable, user_message="scripted", details={"failure": failure}
    )


RATE_LIMITED = _error(ErrorCode.LLM_RATE_LIMITED, retryable=True, failure="rate_limited")
UNAVAILABLE = _error(ErrorCode.LLM_HTTP_5XX, retryable=True, failure="unavailable")


def _queued(script, *, policy: QueuePolicy | None = None, identity: str = "k1"):
    fake_time = FakeTime()
    inner = FakeChatModel(script)
    model = QueuedChatModel(
        inner, identity=identity, policy=policy, clock=fake_time.clock, sleep=fake_time.sleep
    )
    return model, inner, fake_time


def test_default_retry_delays_follow_the_service_guide() -> None:
    assert DEFAULT_RETRY_DELAYS_S == (2.0, 4.0, 8.0)
    assert QueuePolicy().max_retries == 3
    assert QueuePolicy().requests_per_minute == 60


def test_temporary_errors_are_retried_with_two_four_and_eight_seconds() -> None:
    model, inner, fake_time = _queued([RATE_LIMITED, UNAVAILABLE, RATE_LIMITED, "answer"])
    response = model.complete(chat_request(timeout_s=60))
    assert response.text == "answer"
    assert len(inner.requests) == 4
    # Each retry delay already exceeds the 1 s pacing interval, so only the delays are slept.
    assert fake_time.sleeps == [2.0, 4.0, 8.0]


def test_retrying_stops_at_the_limit_and_reports_the_last_error() -> None:
    model, inner, fake_time = _queued([RATE_LIMITED, RATE_LIMITED, RATE_LIMITED, UNAVAILABLE])
    with pytest.raises(ModelError) as excinfo:
        model.complete(chat_request(timeout_s=60))
    assert excinfo.value is UNAVAILABLE
    assert len(inner.requests) == 4  # one attempt plus three retries, never more
    assert fake_time.sleeps == [2.0, 4.0, 8.0]


@pytest.mark.parametrize(
    "permanent",
    [
        _error(ErrorCode.LLM_HTTP_4XX, retryable=False, failure="authentication"),
        _error(ErrorCode.LLM_HTTP_4XX, retryable=False, failure="http_client_error"),
        _error(ErrorCode.LLM_CONTEXT_OVERFLOW, retryable=False, failure="context_overflow"),
        _error(ErrorCode.LLM_TLS_ERROR, retryable=False, failure="tls"),
        _error(ErrorCode.LLM_MALFORMED_JSON, retryable=False, failure="malformed_response"),
        _error(ErrorCode.LLM_SCHEMA_INVALID, retryable=False, failure="response_too_large"),
    ],
)
def test_permanent_errors_are_never_retried(permanent: ModelError) -> None:
    model, inner, fake_time = _queued([permanent, "never reached"])
    with pytest.raises(ModelError) as excinfo:
        model.complete(chat_request(timeout_s=60))
    assert excinfo.value is permanent
    assert len(inner.requests) == 1
    assert fake_time.sleeps == []


def test_a_policy_can_disable_retries() -> None:
    model, inner, _time = _queued([RATE_LIMITED, "x"], policy=QueuePolicy(max_retries=0))
    with pytest.raises(ModelError):
        model.complete(chat_request(timeout_s=60))
    assert len(inner.requests) == 1


def test_a_retry_that_does_not_fit_in_the_callers_envelope_is_not_attempted() -> None:
    """Envelope = queue wait + one request timeout. 2 + 4 fit in 9 s; the 8 s delay does not."""
    policy = QueuePolicy(queue_wait_s=4.0)
    model, inner, fake_time = _queued(
        [RATE_LIMITED, RATE_LIMITED, RATE_LIMITED, "late"], policy=policy
    )
    with pytest.raises(ModelError) as excinfo:
        model.complete(chat_request(timeout_s=5))
    assert excinfo.value is RATE_LIMITED
    assert len(inner.requests) == 3
    assert fake_time.sleeps == [2.0, 4.0]
    assert fake_time.now - 1000.0 <= policy.queue_wait_s + 5


def test_an_attempt_timeout_is_cut_to_the_time_left_in_the_envelope() -> None:
    policy = QueuePolicy(queue_wait_s=1.0)
    model, inner, _time = _queued([RATE_LIMITED, "ok"], policy=policy)
    model.complete(chat_request(timeout_s=10))
    assert inner.requests[0].timeout_s == 10
    assert inner.requests[1].timeout_s == pytest.approx(9.0)  # 11 s envelope minus the 2 s delay


def test_request_starts_are_spaced_to_the_per_minute_limit() -> None:
    model, inner, fake_time = _queued(["a", "b", "c"], policy=QueuePolicy(requests_per_minute=30))
    for _ in range(3):
        model.complete(chat_request(timeout_s=30))
    assert len(inner.requests) == 3
    assert fake_time.sleeps == [2.0, 2.0]  # 60 / 30 seconds between consecutive starts


def test_pacing_does_not_wait_when_the_interval_has_already_passed() -> None:
    model, _inner, fake_time = _queued(["a", "b"])
    model.complete(chat_request(timeout_s=30))
    fake_time.now += 5
    model.complete(chat_request(timeout_s=30))
    assert fake_time.sleeps == []


class _SlowModel:
    """Counts overlapping calls; a correct queue never lets two run at once."""

    def __init__(self, hold_s: float = 0.02) -> None:
        self._hold_s = hold_s
        self._lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.order: list[str] = []

    def complete(self, req: ChatRequest) -> ChatResponse:
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.order.append(req.messages[-1].content)
        time.sleep(self._hold_s)
        with self._lock:
            self.active -= 1
        return ChatResponse(
            text="ok", finish_reason="stop", model_id="fake", latency_ms=0,
            usage=TokenUsage(prompt_tokens=0, completion_tokens=0, estimated=True),
            raw_reasoning_present=False,
        )


def _fast_policy() -> QueuePolicy:
    return QueuePolicy(queue_wait_s=10.0)


def _unpaced(inner: _SlowModel, identity: str) -> QueuedChatModel:
    # A frozen clock disables pacing waits, so the test measures the gate alone.
    return QueuedChatModel(
        inner, identity=identity, policy=_fast_policy(), clock=lambda: 0.0, sleep=lambda _s: None
    )


def test_concurrent_callers_never_run_two_requests_at_once() -> None:
    inner = _SlowModel()
    model = _unpaced(inner, "shared-key")
    threads = [
        threading.Thread(
            target=model.complete,
            args=(chat_request(messages=[{"role": "user", "content": f"q{i}"}], timeout_s=30),),
        )
        for i in range(6)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert inner.max_active == 1
    assert sorted(inner.order) == [f"q{i}" for i in range(6)]


def test_two_wrappers_for_the_same_key_share_one_gate() -> None:
    inner = _SlowModel()
    first, second = _unpaced(inner, "same"), _unpaced(inner, "same")
    threads = [
        threading.Thread(target=wrapper.complete, args=(chat_request(timeout_s=30),))
        for wrapper in (first, second, first, second)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert inner.max_active == 1
    assert gate_for("same") is gate_for("same")
    assert gate_for("same") is not gate_for("other")


def test_the_gate_admits_waiters_in_arrival_order() -> None:
    gate = FifoGate()
    assert gate.acquire(1.0)
    admitted: list[int] = []
    threads = []
    for index in range(5):
        thread = threading.Thread(
            target=lambda i=index: (gate.acquire(5.0), admitted.append(i), gate.release())
        )
        threads.append(thread)
        thread.start()
        while gate.waiting != index + 1:  # make the arrival order deterministic
            time.sleep(0.001)
    gate.release()
    for thread in threads:
        thread.join(timeout=10)
    assert admitted == [0, 1, 2, 3, 4]


def test_a_waiter_that_times_out_leaves_the_queue_and_does_not_block_others() -> None:
    gate = FifoGate()
    assert gate.acquire(1.0)
    assert gate.acquire(0.01) is False
    assert gate.waiting == 0
    gate.release()
    assert gate.acquire(0.01) is True
    gate.release()
    with pytest.raises(RuntimeError):
        gate.release()


def test_a_request_that_cannot_start_in_time_fails_without_reaching_the_provider() -> None:
    inner = FakeChatModel(["never"])
    gate_for("busy").acquire(1.0)  # another request holds the key
    model = QueuedChatModel(inner, identity="busy", policy=QueuePolicy(queue_wait_s=0.01))
    with pytest.raises(ModelError) as excinfo:
        model.complete(chat_request(timeout_s=30))
    assert excinfo.value.code is ErrorCode.LLM_RATE_LIMITED
    assert excinfo.value.retryable is True
    assert excinfo.value.details["failure"] == "queue_timeout"
    assert inner.requests == []


def test_the_gate_is_released_after_a_failure() -> None:
    model, _inner, _time = _queued(
        [_error(ErrorCode.LLM_HTTP_4XX, retryable=False, failure="authentication"), "next"]
    )
    with pytest.raises(ModelError):
        model.complete(chat_request(timeout_s=30))
    assert model.complete(chat_request(timeout_s=30)).text == "next"


def test_gate_identity_is_opaque_and_stable() -> None:
    identity = gate_identity("https://103.42.50.41:1034/v1", IIT_TEST_KEY)
    assert IIT_TEST_KEY not in identity
    assert len(identity) == 64
    assert identity == gate_identity("https://103.42.50.41:1034/v1", IIT_TEST_KEY)
    assert identity != gate_identity("https://103.42.50.41:1034/v1", IIT_TEST_KEY + "x")
    assert identity != gate_identity("https://103.42.50.41:1035/v1", IIT_TEST_KEY)


def test_retry_logging_carries_counts_and_codes_but_never_prompt_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    model, _inner, _time = _queued([RATE_LIMITED, "answer"])
    with caplog.at_level(logging.DEBUG, logger="cii.platform.models.queue"):
        model.complete(
            chat_request(messages=[{"role": "user", "content": SECRET_PROMPT}], timeout_s=60)
        )
    assert "LLM_RATE_LIMITED" in caplog.text
    assert SECRET_PROMPT not in caplog.text
    assert SECRET_PROMPT not in repr(model)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_retries": 4},
        {"max_retries": -1},
        {"retry_delays_s": (2.0, 0.0, 8.0)},
        {"queue_wait_s": 0},
        {"queue_wait_s": 601},
        {"requests_per_minute": 0},
        {"requests_per_minute": 61},
    ],
)
def test_policy_bounds_are_enforced(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        QueuePolicy(**kwargs)  # type: ignore[arg-type]
