"""Agent orchestration module ``cii.agents`` (F §1 module 9; M §1), pre-gate skeleton only.

O §2 allows the agent *skeleton* before the M6/M7 baseline gate: state model, graph wiring with stub
nodes, JSON extraction utilities and unit tests. This package holds exactly that:

* ``json_extract`` — strict JSON-object extraction for structured model outputs;
* ``state`` — the I §3 plan and control models whose contracts exist (``Plan`` = ``plan.v1``);
* ``graph`` — the I §2/§5 routing table (edges, conditions, terminal statuses), no runner.

Real nodes, tools, prompts, retrieval, SEC access, model calls and full agent execution stay gated
on the M6 and M7 exits ("Do not start full agent orchestration before the baseline and retrieval
gates"). ``tests/unit/agents/test_skeleton_boundary.py`` enforces that this package imports no
provider adapter and contains no node, tool or prompt module. See
``docs/implementation/m8-agent-skeleton.md``.
"""

__all__: list[str] = []
