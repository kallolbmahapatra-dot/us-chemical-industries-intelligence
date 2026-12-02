"""``ingress`` (I §4.2, §5): validated input, selection, issuer mentions, session rate limit.

* The question was normalized and checked once at run start (``InputGuard.check``) so the run row
  could store only the redacted text; ingress adopts that ``InputCheck``. ``INPUT_EMPTY`` /
  ``INPUT_TOO_LONG`` end the run as ``failed`` with the input template.
* Session rate limit: more than ``session_questions_per_hour`` runs of the session in the last hour
  ends the run as ``budget_exhausted`` with ``SESSION_RATE_LIMITED`` (I §5).
* Selection: every selected issuer must exist and be selectable (``INPUT_INVALID_ISSUER``); the UI
  selection holds at most five issuers (D-35, ``INPUT_TOO_MANY_ISSUERS``).
* Issuer mentions are resolved by deterministic alias matching (``CatalogueQuery.resolve_mentions``
  over the whole catalogue: ``within=[]``).
* Nothing selected and the question names research-ready issuers (each name one company, at most
  five): those issuers are the question's selection, so "What does Dow say about tariffs?" needs no
  detour through the catalogue. A name that is ambiguous or not research-ready adopts nothing; the
  scope policy then asks for clarification.
* Nothing selected and the question follows up an earlier one of the session (conversation context):
  a question that names no company is about the previous answer's companies ("What was its operating
  income?"), and one that compares named companies with them adds them ("Compare that with
  Eastman Chemical"); see ``cii.agents.conversation.inherited_targets``.
No model call; ~1 s budget.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from cii.agents.conversation import inherited_targets
from cii.agents.nodes.common import (
    RESEARCH_READY,
    AgentServices,
    add_error,
    remember_entries,
    terminal,
)
from cii.agents.runtime import RunContext
from cii.contracts.agent import SELECTION_MAX_ISSUERS, AgentState, InputCheck
from cii.contracts.app_views import ProgressStage
from cii.contracts.enums import ErrorCode, RunStatus
from cii.contracts.errors import CIIError
from cii.contracts.issuer import CatalogueEntry, IssuerMention, IssuerRef, RegistrantMention

_INPUT_TEMPLATES = {
    ErrorCode.INPUT_EMPTY: "input_empty",
    ErrorCode.INPUT_TOO_LONG: "input_too_long",
    ErrorCode.INPUT_INVALID_ISSUER: "input_invalid_issuer",
    ErrorCode.INPUT_TOO_MANY_ISSUERS: "input_too_many_issuers",
}


def _invalid(
    state: AgentState, services: AgentServices, run: RunContext, check: InputCheck | None,
    code: ErrorCode, message: str,
) -> dict[str, Any]:
    terminal(run, _INPUT_TEMPLATES[code])
    run.progress.emit(ProgressStage.checking_scope, "failed", "input rejected")
    result: dict[str, Any] = {
        "status": RunStatus.failed,
        "errors": add_error(state, services, "ingress", code, message),
    }
    if check is not None:
        result["input_check"] = check
        result["user_text"] = check.normalized_text
    return result


def _named_entries(services: AgentServices, mentions: list[IssuerMention]) -> list[CatalogueEntry]:
    """The issuers a question names, when every name is one research-ready issuer (else nothing)."""
    spans: dict[tuple[int, int], set[Any]] = {}
    for mention in mentions:
        spans.setdefault((mention.char_start, mention.char_end), set()).add(mention.issuer.issuer_id)
    if any(len(issuers) > 1 for issuers in spans.values()):
        return []
    issuer_ids = list(dict.fromkeys(mention.issuer.issuer_id for mention in mentions))
    if not issuer_ids or len(issuer_ids) > SELECTION_MAX_ISSUERS:
        return []
    entries: list[CatalogueEntry] = []
    for issuer_id in issuer_ids:
        try:
            entry = services.tools.catalogue.get_entry(issuer_id)
        except CIIError:
            return []
        if entry is None or not entry.selectable or entry.research_readiness not in RESEARCH_READY:
            return []
        entries.append(entry)
    return entries


def _outside_registrants(services: AgentServices, text: str) -> list[RegistrantMention]:
    """SEC registrants outside the catalogue named in ``text`` (none without a directory)."""
    directory = services.tools.registrants
    if directory is None:
        return []
    try:
        return directory.find(text)
    except (CIIError, ValueError, OSError):
        return []  # recognition is an aid: without it the question is handled as before


def _inside_a_longer_name(mention: IssuerMention, outside: list[RegistrantMention]) -> bool:
    size = mention.char_end - mention.char_start
    return any(
        other.char_start <= mention.char_start
        and mention.char_end <= other.char_end
        and other.char_end - other.char_start > size
        for other in outside
    )


def _research_ready(services: AgentServices, refs: list[IssuerRef]) -> list[CatalogueEntry]:
    """Catalogue entries of inherited issuers, when every one is still research-ready (else none)."""
    entries: list[CatalogueEntry] = []
    for ref in refs:
        try:
            entry = services.tools.catalogue.get_entry(ref.issuer_id)
        except CIIError:
            return []
        if entry is None or not entry.selectable or entry.research_readiness not in RESEARCH_READY:
            return []
        entries.append(entry)
    return entries


def make_ingress(check: InputCheck) -> Any:
    def ingress(state: AgentState, services: AgentServices, run: RunContext) -> dict[str, Any]:
        run.progress.emit(ProgressStage.checking_scope, "started")
        run.node.error_code = check.error_code
        if check.error_code is not None:
            return _invalid(state, services, run, check, check.error_code, "The question was rejected.")

        req = run.request
        if req.session_id is not None:
            since = services.clock.now() - timedelta(hours=1)
            count = 0
            try:
                count = services.repo.count_since(req.session_id, since)
            except CIIError:
                count = 0  # the limiter fails open: persistence trouble must not block research
            if count > services.config.session_questions_per_hour:
                terminal(run, "session_rate_limited")
                run.node.error_code = ErrorCode.SESSION_RATE_LIMITED
                run.progress.emit(ProgressStage.checking_scope, "failed", "rate limited")
                return {
                    "status": RunStatus.budget_exhausted,
                    "input_check": check,
                    "user_text": check.normalized_text,
                    "errors": add_error(
                        state, services, "ingress", ErrorCode.SESSION_RATE_LIMITED,
                        "Session question limit reached.",
                    ),
                }

        if req.origin == "ui" and len(req.issuer_ids) > SELECTION_MAX_ISSUERS:
            run.node.error_code = ErrorCode.INPUT_TOO_MANY_ISSUERS
            return _invalid(
                state, services, run, check, ErrorCode.INPUT_TOO_MANY_ISSUERS, "Too many issuers."
            )
        entries: list[CatalogueEntry] = []
        for issuer_id in dict.fromkeys(req.issuer_ids):
            entry: CatalogueEntry | None = None
            try:
                entry = services.tools.catalogue.get_entry(issuer_id)
            except CIIError:
                entry = None
            if entry is None or not entry.selectable:
                run.node.error_code = ErrorCode.INPUT_INVALID_ISSUER
                return _invalid(
                    state, services, run, check, ErrorCode.INPUT_INVALID_ISSUER,
                    "A selected issuer is not available.",
                )
            entries.append(entry)
        run.selected_entries = entries
        remember_entries(run, entries)

        try:
            run.mentions = services.tools.catalogue.resolve_mentions(check.normalized_text, [])
        except CIIError:
            run.mentions = []
        run.external_mentions = _outside_registrants(services, check.normalized_text)
        if run.external_mentions:
            # "Eastman Kodak" is the registrant named, not the catalogue's "Eastman" inside it
            run.mentions = [
                mention for mention in run.mentions if not _inside_a_longer_name(mention, run.external_mentions)
            ]
        if not entries:
            entries = _named_entries(services, run.mentions)
            # a company named but not adoptable (ambiguous, not research-ready) is never replaced by
            # the previous answer's company: the scope policy asks which one is meant
            # nor by it when the question names a company outside the catalogue ("What about Apple?")
            inherited = (
                inherited_targets(check.normalized_text, run.conversation, [entry.issuer for entry in entries])
                if (entries or not run.mentions) and not (run.external_mentions and not entries)
                else []
            )
            if inherited:
                carried = _research_ready(services, inherited)
                if carried:
                    entries = carried
                    run.scope_inherited = True
            run.selected_entries = entries
            remember_entries(run, entries)
        return {
            "input_check": check,
            "user_text": check.normalized_text,
            "scope": [entry.issuer for entry in entries],
        }

    return ingress


__all__ = ["make_ingress"]
