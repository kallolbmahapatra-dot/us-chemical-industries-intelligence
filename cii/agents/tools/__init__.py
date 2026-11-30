"""Agent tools (F §5): one module per tool converting planner arguments into tool requests.

The executor calls ``build`` (planner args -> validated tool args, scope-checked) and ``run`` (the
domain Protocol call) through ``Dispatcher.dispatch``, which applies the per-tool timeout and wraps
every outcome in a ``ToolResponse``.
"""

from __future__ import annotations

from cii.agents.tools import (
    calculate_metric,
    catalogue_lookup,
    compare_metrics,
    filing_registry_lookup,
    financial_fact_lookup,
    hybrid_retrieve,
    validate_citations,
)
from cii.agents.tools.base import (
    CallRunner,
    Dispatcher,
    InlineCallRunner,
    ThreadedCallRunner,
    ToolTimeout,
)
from cii.agents.tools.context import ToolDeps, ToolScope

__all__ = [
    "CallRunner",
    "Dispatcher",
    "InlineCallRunner",
    "ThreadedCallRunner",
    "ToolDeps",
    "ToolScope",
    "ToolTimeout",
    "calculate_metric",
    "catalogue_lookup",
    "compare_metrics",
    "filing_registry_lookup",
    "financial_fact_lookup",
    "hybrid_retrieve",
    "validate_citations",
]
