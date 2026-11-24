"""Defensive wrappers around app-service calls.

F §6 rule 5: the UI shows the error's ``user_message`` and never a stack trace. Every page reaches the services
through these helpers so a failing (live) service degrades one panel instead of crashing the page.

* A ``CIIError`` shows its ``user_message`` and error code; its ``retryable`` flag is kept.
* Any other exception shows a neutral message with a short reference. The same reference is written to the
  server log with the exception type and stack frames, but not the exception message, which can contain user
  input (K §3: no personal data in logs).
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from uuid import uuid4

import streamlit as st

from cii.contracts.errors import CIIError

from .safe import code, md_escape

log = logging.getLogger("cii.ui")

UNEXPECTED_MESSAGE = "The service failed unexpectedly. Please try again later."


@dataclass(frozen=True)
class ServiceFailure:
    message: str  # user-safe text
    code: str | None  # ErrorCode value of a CIIError
    reference: str | None  # correlation reference of an unexpected error (also in the server log)
    retryable: bool

    def markdown(self) -> str:
        parts = [md_escape(self.message)]
        if self.code:
            parts.append(f"Error code {code(self.code)}.")
        if self.reference:
            parts.append(f"Reference {code(self.reference)}.")
        return " ".join(parts)


def describe(exc: BaseException, *, what: str) -> ServiceFailure:
    """Classify and log an exception raised by a service call."""
    if isinstance(exc, CIIError):
        log.warning("service call failed (%s): %s", what, exc.code)
        return ServiceFailure(exc.user_message, exc.code.value, None, exc.retryable)
    reference = uuid4().hex[:8]
    frames = "".join(traceback.format_tb(exc.__traceback__))
    log.error("unexpected service error (%s) [ref %s]: %s\n%s", what, reference, type(exc).__name__, frames)
    return ServiceFailure(UNEXPECTED_MESSAGE, None, reference, True)


def service_call[T](fn: Callable[[], T], *, fallback: T, what: str, quiet: bool = False) -> T:
    """Run ``fn``; on failure show ``what`` plus a user-safe message and return ``fallback``.

    ``quiet`` logs instead of rendering (for helpers called several times per run, e.g. status checks).
    """
    try:
        return fn()
    except Exception as exc:  # any service failure degrades one panel (F §6 rule 5)
        failure = describe(exc, what=what)
        if not quiet:
            st.error(f"**{md_escape(what)} is unavailable.** {failure.markdown()}", icon=":material/cloud_off:")
        return fallback
