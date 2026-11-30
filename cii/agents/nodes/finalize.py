"""``finalize`` (I §4.7, §5): always produces the ``AnswerEnvelope``.

The terminal status was set by the node that ended the run; a run that reaches ``finalize``
still ``running`` is a defect and ends as ``failed``. Persisting the run (``query_run`` final
columns, ``answer_evidence``) is done by ``ResearchAgentImpl`` right after the graph returns, on
the same code path that closes runs ended outside the graph (step limit, loop).
"""

from __future__ import annotations

from typing import Any

from cii.agents.answer import build_envelope
from cii.agents.nodes.common import AgentServices
from cii.agents.runtime import RunContext
from cii.contracts.agent import AgentState
from cii.contracts.enums import RunStatus


def finalize(state: AgentState, services: AgentServices, run: RunContext) -> dict[str, Any]:
    status = RunStatus.failed if state.status == "running" else RunStatus(state.status)
    if state.status == "running":
        run.terminal_template = "failed"
    envelope, error = build_envelope(
        state, run, services.templates, status=status, metric_names=run.metric_names
    )
    run.error_payload = error
    return {"final": envelope, "status": status}


__all__ = ["finalize"]
