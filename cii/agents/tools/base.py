"""Tool dispatch: per-tool timeouts and ``ToolResponse`` wrapping (F §5, F §6 rule 3; I §4.4).

``dispatch`` never raises: a ``CIIError`` becomes ``status="error"`` with a ``ToolError`` carrying
the error's code, retryable flag and safe message; an argument validation error becomes
``TOOL_INPUT_INVALID``; a timeout becomes ``TOOL_TIMEOUT`` (retryable); anything else becomes
``TOOL_FAILED`` with a generic message (no library text crosses the boundary).

Timeouts. ``CallRunner`` bounds a call. ``ThreadedCallRunner`` runs the call on a small worker pool
and stops waiting at the timeout (the late result is discarded); ``InlineCallRunner`` runs the call
in the caller's thread. Both also measure the call with the injected ``Clock`` and treat a call
that took longer than its timeout as timed out, so behaviour is identical with a fake clock.
"""

from __future__ import annotations

import concurrent.futures
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import ErrorCode, ToolName
from cii.contracts.errors import CIIError, ToolInputError
from cii.contracts.tools import ToolError, ToolResponse
from cii.platform.clock import Clock

T = TypeVar("T")
TOOL_VERSION = "cii-agent-tools.v1"


class ToolTimeout(Exception):
    """A tool call exceeded its timeout (internal signal of the call runners)."""


class CallRunner(Protocol):
    def run(self, fn: Callable[[], T], timeout_s: float) -> T: ...


class InlineCallRunner:
    """Runs the call in the caller's thread (no preemption; the clock check still applies)."""

    def run(self, fn: Callable[[], T], timeout_s: float) -> T:
        return fn()


class ThreadedCallRunner:
    """Runs the call on a bounded worker pool and stops waiting after ``timeout_s``."""

    def __init__(self, max_workers: int = 2) -> None:
        self._pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="cii-agent-tool"
        )

    def run(self, fn: Callable[[], T], timeout_s: float) -> T:
        future = self._pool.submit(fn)
        timed_out = False
        try:
            return future.result(timeout=timeout_s)
        except concurrent.futures.TimeoutError:
            future.cancel()
            timed_out = True
        if timed_out:
            raise ToolTimeout()
        raise AssertionError("unreachable")  # pragma: no cover

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


@dataclass(frozen=True, slots=True)
class Dispatcher:
    runner: CallRunner
    clock: Clock

    def dispatch(
        self,
        tool: ToolName,
        call_id: str,
        timeout_s: float,
        fn: Callable[[], Any],
        *,
        warnings: Callable[[Any], list[DataWarning]] | None = None,
        partial: Callable[[Any], bool] | None = None,
    ) -> ToolResponse[Any]:
        started = self.clock.now()
        data: Any = None
        error: ToolError | None = None
        try:
            data = self.runner.run(fn, timeout_s)
        except ToolTimeout:
            error = _timeout()
        except CIIError as exc:
            error = ToolError(
                code=exc.code,
                message=exc.user_message[:300],
                retryable=exc.retryable,
                details=dict(exc.details),
            )
        except ValidationError:
            error = ToolError(
                code=ErrorCode.TOOL_INPUT_INVALID,
                message="The tool arguments are invalid.",
                retryable=False,
            )
        except Exception:  # noqa: BLE001 - F §6 rule 3: the executor never raises
            error = ToolError(
                code=ErrorCode.TOOL_FAILED, message="The tool failed unexpectedly.", retryable=False
            )
        elapsed_ms = max(int((self.clock.now() - started).total_seconds() * 1000), 0)
        if error is None and elapsed_ms > timeout_s * 1000:
            data, error = None, _timeout()
        if error is not None:
            return ToolResponse[Any](
                tool=tool,
                call_id=call_id,
                status="error",
                data=None,
                error=error,
                warnings=[],
                duration_ms=elapsed_ms,
                tool_version=TOOL_VERSION,
            )
        found = warnings(data) if warnings is not None else []
        is_partial = partial(data) if partial is not None else False
        return ToolResponse[Any](
            tool=tool,
            call_id=call_id,
            status="partial" if is_partial else "ok",
            data=data,
            error=None,
            warnings=found,
            duration_ms=elapsed_ms,
            tool_version=TOOL_VERSION,
        )


def _timeout() -> ToolError:
    return ToolError(code=ErrorCode.TOOL_TIMEOUT, message="The tool call timed out.", retryable=True)


def input_error(message: str, **details: str | int) -> CIIError:
    """A ``TOOL_INPUT_INVALID`` error for planner arguments that cannot become a tool request."""
    return ToolInputError(
        ErrorCode.TOOL_INPUT_INVALID, retryable=False, user_message=message, details=details
    )


def model_warnings(model: BaseModel) -> list[DataWarning]:
    found = getattr(model, "warnings", None)
    return list(found) if isinstance(found, list) else []


__all__ = [
    "TOOL_VERSION",
    "CallRunner",
    "Dispatcher",
    "InlineCallRunner",
    "ThreadedCallRunner",
    "ToolTimeout",
    "input_error",
    "model_warnings",
]
