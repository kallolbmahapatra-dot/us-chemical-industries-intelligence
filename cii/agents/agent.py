"""``ResearchAgentImpl``: the bounded research workflow (F §2.9; I; ADR-0011).

``run`` always returns an ``AnswerEnvelope`` (I §4.7) and never raises for a run-level failure:

1. the run id is ``req.query_run_id`` when the caller pre-allocated one, else a new UUID;
2. the question is normalized and redacted once (``InputGuard``); the ``query_run`` row is inserted
   with the redacted text and the SHA-256 of the normalized text only (I §11 "Run start");
3. the I §2 graph runs in the calling thread with ``recursion_limit = 10``; progress events are
   delivered synchronously from that thread and a listener error never breaks the run;
4. ``GraphRecursionError`` → abstention with ``GRAPH_STEP_LIMIT``; a repeated node digest →
   abstention with ``GRAPH_LOOP_DETECTED``; any other escape → ``failed`` (generic message) — all
   built outside the graph from the last known state (I §5 "any");
5. the run is closed: final ``query_run`` columns and one ``answer_evidence`` row per evidence
   item. A persistence failure is logged and does not change the envelope returned.

The agent never fetches from SEC and never writes facts, filings or artifacts (F §1); it reads
only through the injected Protocols of ``cii.catalogue``, ``cii.registry``, ``cii.retrieval``,
``cii.finance``, ``cii.xbrl`` and ``cii.guardrails``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from uuid import uuid4

from langgraph.errors import GraphRecursionError

from cii.agents.answer import build_envelope, evidence_records
from cii.agents.api import ProgressListener
from cii.agents.conversation import load_context
from cii.agents.graph import LoopDetected, build_graph, instrument, run_graph
from cii.agents.llm import LlmCaller
from cii.agents.models import AgentConfig, QueryRunFinish, QueryRunRecord
from cii.agents.nodes import (
    AgentServices,
    critic,
    executor,
    finalize,
    make_ingress,
    planner,
    policy_gate,
    synthesizer,
)
from cii.agents.prompts import PromptLibrary, RefusalTemplates
from cii.agents.repo import QueryRunRepository
from cii.agents.runtime import CURRENT_RUN, ProgressEmitter, RunContext
from cii.agents.tools.base import CallRunner, Dispatcher, ThreadedCallRunner
from cii.agents.tools.context import ToolDeps
from cii.catalogue.api import CatalogueQuery, RegistrantDirectory
from cii.contracts.agent import (
    DISCLAIMER,
    QUESTION_MAX_CHARS,
    AgentState,
    AnswerEnvelope,
    CapabilityFlags,
    Deadlines,
    InputCheck,
    ResearchRequest,
    TokenBudget,
)
from cii.contracts.enums import ErrorCode, GraphNode, RunStatus
from cii.contracts.errors import CIIError
from cii.contracts.ids import sha256_hex
from cii.finance.api import CalculationEngine, MetricCatalogue, PeriodResolver
from cii.guardrails.api import EvidenceSanitizer, InputGuard, OutputGuard, ScopePolicy
from cii.platform.clock import Clock
from cii.platform.models.gateway import ChatModel
from cii.registry.api import FilingRegistry
from cii.retrieval.api import CitationBuilder, CitationValidator, HybridRetriever
from cii.xbrl.api import FactSelector

_LOG = logging.getLogger("cii.agents")


class ResearchAgentImpl:
    """``ResearchAgent`` (F §2.9). Construct once in the composition root; ``run`` per question."""

    def __init__(
        self,
        *,
        chat: ChatModel,
        catalogue: CatalogueQuery,
        registry: FilingRegistry,
        retriever: HybridRetriever,
        engine: CalculationEngine,
        metrics: MetricCatalogue,
        citation_builder: CitationBuilder,
        citation_validator: CitationValidator,
        input_guard: InputGuard,
        scope_policy: ScopePolicy,
        sanitizer: EvidenceSanitizer,
        output_guard: OutputGuard,
        repo: QueryRunRepository,
        capabilities: CapabilityFlags,
        clock: Clock,
        facts: FactSelector | None = None,
        periods: PeriodResolver | None = None,
        config: AgentConfig | None = None,
        prompts: PromptLibrary | None = None,
        templates: RefusalTemplates | None = None,
        keyword_map: Mapping[str, Sequence[str]] | None = None,
        registrants: RegistrantDirectory | None = None,
        call_runner: CallRunner | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config or AgentConfig()
        if capabilities.chat.max_context_tokens is None and self._config.max_context_tokens is None:
            raise ValueError(
                "the model context limit must be measured (preflight) or configured (H §7)"
            )
        self._clock = clock
        self._capabilities = capabilities
        self._repo = repo
        self._input_guard = input_guard
        self._prompts = prompts or PromptLibrary()
        self._templates = templates or RefusalTemplates()
        context = capabilities.chat.max_context_tokens or self._config.max_context_tokens or 0
        self._max_total_tokens = self._config.max_total_tokens or 3 * context  # I §10
        tools = ToolDeps(
            catalogue=catalogue,
            registry=registry,
            retriever=retriever,
            engine=engine,
            metrics=metrics,
            citation_builder=citation_builder,
            citation_validator=citation_validator,
            facts=facts,
            periods=periods,
            registrants=registrants,
        )
        self._services = AgentServices(
            tools=tools,
            input_guard=input_guard,
            scope_policy=scope_policy,
            sanitizer=sanitizer,
            output_guard=output_guard,
            prompts=self._prompts,
            templates=self._templates,
            llm=LlmCaller(
                chat, clock=clock, sleep=sleep, config=self._config, capabilities=capabilities
            ),
            dispatcher=Dispatcher(runner=call_runner or ThreadedCallRunner(), clock=clock),
            repo=repo,
            clock=clock,
            config=self._config,
            capabilities=capabilities,
            keyword_map=dict(keyword_map or {}),
        )

    def __repr__(self) -> str:
        return f"ResearchAgentImpl(graph_version={self._config.graph_version!r})"

    def run(
        self, req: ResearchRequest, *, on_progress: ProgressListener | None = None
    ) -> AnswerEnvelope:
        query_run_id = getattr(req, "query_run_id", None) or uuid4()
        started = self._clock.now()
        deadline_s = (
            self._config.eval_run_deadline_s if req.origin == "eval" else self._config.run_deadline_s
        )
        strategy = req.prompt_strategy or self._config.default_prompt_strategy
        run = RunContext(
            query_run_id=query_run_id,
            request=req,
            started_at=started,
            deadline=started + timedelta(seconds=deadline_s),
            progress=ProgressEmitter(on_progress, self._clock, started),
            budget=TokenBudget(max_total_tokens=self._max_total_tokens),
        )
        check = self._check(req.text)
        run.redacted_text = self._input_guard.redact(check.normalized_text)
        run.conversation = load_context(
            self._repo,
            self._services.tools.catalogue,
            session_id=req.session_id,
            follow_up_of=req.follow_up_of,
        )
        self._start(run, check, strategy)
        state = AgentState(
            query_run_id=query_run_id,
            session_id=req.session_id,
            origin=req.origin,
            graph_version=self._config.graph_version,
            prompt_strategy=strategy,
            capabilities=self._capabilities,
            user_text="",
            scope=[],
            filters=req.filters,
            deadlines=Deadlines(
                run_deadline=run.deadline,
                llm_timeout_s=dict(self._config.llm_timeout_s),
                tool_timeout_s=dict(self._config.tool_timeout_s),
            ),
            budget=run.budget,
        )
        run.last_state = state
        impls = {
            GraphNode.ingress: make_ingress(check),
            GraphNode.policy_gate: policy_gate,
            GraphNode.planner: planner,
            GraphNode.executor: executor,
            GraphNode.synthesizer: synthesizer,
            GraphNode.critic: critic,
            GraphNode.finalize: finalize,
        }
        nodes = {node: instrument(node, impl, self._services, run) for node, impl in impls.items()}
        token = CURRENT_RUN.set(run)
        final_state: AgentState | None = None
        outside: tuple[RunStatus, ErrorCode, str] | None = None
        try:
            final_state = run_graph(build_graph(nodes), state)
        except GraphRecursionError:
            outside = (RunStatus.abstained, ErrorCode.GRAPH_STEP_LIMIT, "abstain_step_limit")
        except LoopDetected:
            outside = (RunStatus.abstained, ErrorCode.GRAPH_LOOP_DETECTED, "abstain_loop")
        except Exception as exc:  # noqa: BLE001 - run() never raises for a run-level failure
            _LOG.error("research run failed", extra={"error_type": type(exc).__name__})
            outside = (RunStatus.failed, ErrorCode.TOOL_FAILED, "failed")
        finally:
            CURRENT_RUN.reset(token)

        if final_state is not None and final_state.final is not None:
            envelope = final_state.final
        else:
            status, code, template = outside or (RunStatus.failed, ErrorCode.TOOL_FAILED, "failed")
            final_state = run.last_state
            run.terminal_template = template
            if code not in run.abstain_reasons and status is RunStatus.abstained:
                run.abstain_reasons.insert(0, code)
            try:
                envelope, run.error_payload = build_envelope(
                    final_state,
                    run,
                    self._templates,
                    status=status,
                    metric_names=run.metric_names,
                    template_key=template,
                )
            except Exception as exc:  # noqa: BLE001 - the envelope is always returned
                _LOG.error("envelope fallback", extra={"error_type": type(exc).__name__})
                envelope = AnswerEnvelope(
                    query_run_id=run.query_run_id,
                    status=RunStatus.failed,
                    answer_markdown=None,
                    citations=[],
                    calculations=[],
                    warnings=[],
                    freshness=[],
                    refusal=None,
                    disclaimer=DISCLAIMER,
                    trace_id=None,
                )
        self._finish(run, final_state, envelope)
        return envelope

    def _check(self, text: str) -> InputCheck:
        try:
            return self._input_guard.check(text)
        except CIIError:
            return InputCheck(normalized_text="", error_code=ErrorCode.INPUT_EMPTY)

    def _start(self, run: RunContext, check: InputCheck, strategy: object) -> None:
        req = run.request
        record = QueryRunRecord(
            query_run_id=run.query_run_id,
            session_id=req.session_id,
            origin=req.origin,
            eval_run_id=req.eval_run_id,
            case_id=req.case_id,
            query_text_redacted=run.redacted_text[:QUESTION_MAX_CHARS] or None,
            query_sha256=sha256_hex(check.normalized_text),
            scope_issuer_ids=list(req.issuer_ids),
            filters=req.filters,
            prompt_strategy=strategy,
            graph_version=self._config.graph_version,
            status="running",
            created_at=run.started_at,
        )
        try:
            self._repo.start(record)
        except (CIIError, ValueError):
            _LOG.warning("query_run start not persisted")

    def _finish(self, run: RunContext, state: AgentState | None, envelope: AnswerEnvelope) -> None:
        try:
            self._persist(run, state, envelope)
        except (CIIError, ValueError):
            _LOG.warning("query_run finish not persisted")

    def _persist(self, run: RunContext, state: AgentState | None, envelope: AnswerEnvelope) -> None:
        now = self._clock.now()
        prompt_versions = {**run.prompt_versions, "refusal": self._templates.ref}
        fin = QueryRunFinish(
            status=envelope.status,
            scope_issuer_ids=[ref.issuer_id for ref in state.scope] if state else [],
            policy_decision=state.policy.decision if state and state.policy else None,
            intent=state.plan.intent if state and state.plan else None,
            plan=state.plan if state else None,
            plan_source=state.plan_source if state else None,
            prompt_strategy=state.prompt_strategy if state else None,
            prompt_versions=prompt_versions,
            model_id=run.model_id,
            index_id=run.index_id,
            step_count=min(state.step_count if state else 0, 10),
            repair_count=min(state.repairs if state else 0, 1),
            tool_call_count=min(state.tool_calls_used if state else 0, 8),
            token_usage=dict(run.token_usage),
            latency_ms=max(int((now - run.started_at).total_seconds() * 1000), 0),
            answer_markdown=envelope.answer_markdown,
            warnings=list(envelope.warnings),
            critic_report=state.critic if state else None,
            error=run.error_payload,
            trace_id=envelope.trace_id,
            completed_at=now,
        )
        rows = (
            evidence_records(run.query_run_id, list(state.evidence), state.critic, envelope.citations)
            if state is not None
            else []
        )
        self._repo.finish(run.query_run_id, fin, rows)


__all__ = ["ResearchAgentImpl"]
