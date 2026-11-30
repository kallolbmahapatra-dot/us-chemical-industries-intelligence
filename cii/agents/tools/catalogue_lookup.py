"""``catalogue_lookup`` (F §5): catalogue entries of named issuers, or a catalogue search."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cii.agents.tools.context import ToolDeps, ToolScope
from cii.contracts.app_views import CatalogueSearch
from cii.contracts.enums import ToolName
from cii.contracts.tools import (
    CatalogueLookupArgs,
    CatalogueLookupResult,
    PlannerCatalogueLookupArgs,
)

TOOL = ToolName.catalogue_lookup
SEARCH_PAGE_SIZE = 50


def build(args: Mapping[str, Any], scope: ToolScope) -> CatalogueLookupArgs:
    planner = PlannerCatalogueLookupArgs.model_validate(args)
    refs = scope.issuers(planner.issuer_ciks)
    return CatalogueLookupArgs(
        issuer_ids=[ref.issuer_id for ref in refs] or None,
        include_availability=planner.include_availability,
    )


def run(args: CatalogueLookupArgs, deps: ToolDeps) -> CatalogueLookupResult:
    if args.issuer_ids:
        return CatalogueLookupResult(entries=[deps.catalogue.get_entry(i) for i in args.issuer_ids])
    page = deps.catalogue.search(CatalogueSearch(text=args.name_query, page_size=SEARCH_PAGE_SIZE))
    return CatalogueLookupResult(entries=list(page.items))


__all__ = ["TOOL", "build", "run"]
