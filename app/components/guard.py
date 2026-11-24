"""Defensive wrappers around app-service calls.

F §6 rule 5: the UI shows the error's ``user_message`` and never a stack trace. Every page reaches the services
through these helpers so a failing (live) service degrades one panel instead of crashing the page.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import streamlit as st

from cii.contracts.errors import CIIError

from .safe import md_escape

log = logging.getLogger("cii.ui")


def service_call[T](fn: Callable[[], T], *, fallback: T, what: str, quiet: bool = False) -> T:
    """Run ``fn``; on ``CIIError`` show ``what`` plus the error's user message and return ``fallback``.

    ``quiet`` logs instead of rendering (for helpers called several times per run, e.g. status checks).
    """
    try:
        return fn()
    except CIIError as exc:
        log.warning("service call failed (%s): %s", what, exc.code)
        if not quiet:
            message = f"**{md_escape(what)} is unavailable.** {md_escape(exc.user_message)}"
            st.error(message, icon=":material/cloud_off:")
        return fallback


def error_message(exc: BaseException) -> str:
    """User-safe text for an exception raised by a service."""
    if isinstance(exc, CIIError):
        return exc.user_message
    return "The research service failed unexpectedly. Please try again."
