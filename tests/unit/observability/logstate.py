"""Save and restore the logging configuration that ``configure_logging`` changes.

``configure_logging`` stops the ``cii`` logger from propagating and, in production mode, pins SDK
loggers. Tests that call it must leave no trace of that, or ``caplog``-based tests elsewhere would
stop seeing ``cii.*`` records.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from cii.observability.logging import ROOT_LOGGER_NAME, SDK_LOGGERS

TEST_LOGGERS = ("cii.obs_test", "cii.obs_test.child", "cii.obs_test.other")


@contextmanager
def preserved_logging() -> Iterator[None]:
    names = (ROOT_LOGGER_NAME, *SDK_LOGGERS, *TEST_LOGGERS)
    root = logging.getLogger()
    saved_root = (root.level, list(root.handlers), list(root.filters))
    saved = {}
    for name in names:
        logger = logging.getLogger(name)
        saved[name] = (
            logger.level,
            logger.propagate,
            logger.disabled,
            list(logger.handlers),
            list(logger.filters),
        )
    try:
        yield
    finally:
        for name, (level, propagate, disabled, handlers, filters) in saved.items():
            logger = logging.getLogger(name)
            logger.setLevel(level)
            logger.propagate = propagate
            logger.disabled = disabled
            logger.handlers[:] = handlers
            logger.filters[:] = filters
        root.setLevel(saved_root[0])
        root.handlers[:] = saved_root[1]
        root.filters[:] = saved_root[2]
