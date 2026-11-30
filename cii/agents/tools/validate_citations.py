"""``validate_citations`` (F §5; H §8): critic-only; ``CitationBuilder`` then ``CitationValidator``.

Citations are built from registry data by ``cii.retrieval``, never from model text; violations
are findings in the ``CitationReport``, not tool failures.
"""

from __future__ import annotations

from cii.agents.tools.context import ToolDeps
from cii.contracts.citations import CitationReport
from cii.contracts.enums import ToolName
from cii.contracts.tools import CitationValidationArgs

TOOL = ToolName.validate_citations


def run(args: CitationValidationArgs, deps: ToolDeps) -> CitationReport:
    candidates = deps.citation_builder.build(args.draft, list(args.evidence))
    return deps.citation_validator.validate(
        args.draft,
        candidates,
        list(args.evidence),
        list(args.calculations),
        list(args.scope_issuer_ids),
    )


__all__ = ["TOOL", "run"]
