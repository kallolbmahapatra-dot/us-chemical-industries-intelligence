"""Error boundary for API calls. Pages call the API only through :func:`call`.

A failing call degrades one panel (an error box with a safe message, never a stack trace) instead of crashing the
page. Unexpected exceptions are logged with a short reference (type and frames only — the message can contain user
input) and shown generically with that reference.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from uuid import uuid4

import streamlit as st

from app.api.errors import ApiError, ApiRateLimitedError

from .safe import code, plain

log = logging.getLogger("cii.ui")
UNEXPECTED = "Something went wrong while loading this section. Please try again."


def describe(exc: Exception) -> tuple[str, str | None]:
    """User-safe markdown for an exception plus the log reference of an unexpected one."""
    if isinstance(exc, ApiError):
        parts = [plain(exc.message)]
        if isinstance(exc, ApiRateLimitedError) and exc.retry_after_seconds:
            parts.append(f"Try again in about {exc.retry_after_seconds} s.")
        elif exc.retryable:
            parts.append("You can try again.")
        if exc.code:
            parts.append(f"Code {code(exc.code)}.")
        if exc.request_id:
            parts.append(f"Request {code(exc.request_id)}.")
        return " ".join(parts), None
    ref = uuid4().hex[:8]
    log.error("unexpected UI error [ref %s]: %s\n%s", ref, type(exc).__name__, "".join(traceback.format_tb(exc.__traceback__)))
    return f"{UNEXPECTED} Reference {code(ref)}.", ref


def show_error(exc: Exception, *, what: str) -> None:
    text, _ = describe(exc)
    st.error(f"**{plain(what)} is unavailable.** {text}", icon=":material/cloud_off:")


def call[T](fn: Callable[[], T], *, what: str, fallback: T | None = None, quiet: bool = False) -> T | None:
    """Run ``fn``; on failure render a safe error (unless ``quiet``) and return ``fallback``."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - this is the error boundary: any failure degrades one panel only
        if isinstance(exc, ApiError):
            log.warning("api call failed (%s): %s status=%s", what, exc.code, exc.status)
        if not quiet:
            show_error(exc, what=what)
        else:
            describe(exc)
        return fallback
