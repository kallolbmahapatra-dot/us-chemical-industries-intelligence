"""The ``bootstrap`` container role: a one-shot corpus load with a small status page.

Why a separate role: the free web instance has 512 MB and 0.15 CPU, and the web role already uses
most of the memory for the UI and the API. Loading the corpus (SEC downloads, HTML normalization,
chunking, embedding, Qdrant upserts) next to them risks an out-of-memory kill of the public site.
This role runs ALONE in the same image, with the whole instance, and then idles until the operator
switches the service back to ``web``.

What it does, in order (each step's result is kept for the status page and printed as JSON lines):

1. read-only provider checks from ``cii.live_checks`` (PostgreSQL health, IIT models, one short IIT
   chat completion, one synthetic IIT embedding) -- the IIT endpoints are only reachable from the
   hosting network, so this is where they can be verified;
2. ``cii.cli.bootstrap.run_bootstrap`` (seed discovery, availability with Company Facts, filing
   ingestion, serving index create/build/verify/activate);
3. the queued jobs (UI refresh requests and the ingest/index jobs they chain), since the Free plan
   runs no background worker;
4. one research question through the real agent (retrieval + chat), recording its outcome.

Status page on ``$PORT``: ``/_stcore/health`` (the platform health check), ``/bootstrap/status``
(JSON) and ``/`` (a short notice). No secret, prompt or document text is ever served; the research
smoke answer is public-filing analysis and is shown truncated.

Configuration: the same variables as the web role, plus ``CII_WORKER_DATABASE_URL`` (the
``cii_worker`` role: ingestion writes tables the ``cii_app`` role may only read) and the optional
``CII_BOOTSTRAP_FORMS`` (default ``10-K``), ``CII_BOOTSTRAP_PER_FORM`` (default 1),
``CII_BOOTSTRAP_MAX_ISSUERS``, ``CII_BOOTSTRAP_SMOKE_QUESTION``.

Stages (``CII_BOOTSTRAP_STAGE``, REQUIRED since 2026-11-30, ADR-0019 §3): each deploy runs exactly one
stage, so the operator inspects the result and decides before the next one. There is no default: an
unset or unknown stage does nothing but report the error.

* ``preflight``: provider checks and the platform's own limits as the container sees them (memory
  and CPU quota from cgroups, free disk of the temporary directory). Writes nothing.
* ``corpus``: nominations, census or seed discovery (``CII_BOOTSTRAP_CENSUS``), classification
  reviews, availability with Company Facts, ingestion, eligibility. No index operation.
* ``index``: create (if missing), build and verify ``CII_BOOTSTRAP_INDEX_ID`` (default ``c2_v1_e2``)
  over the filings already ingested for publishable issuers. The serving index is NOT changed.
* ``probe``: read-only retrieval check of ``CII_BOOTSTRAP_INDEX_ID`` and of the serving index with the
  committed probe queries (``config/acceptance/retrieval_probe_queries.v1.json``): ranked chunk ids,
  issuers, hits of the citations verified on sec.gov, issuer correctness. Writes nothing.
* ``activate``: re-verify and activate the index named by ``CII_BOOTSTRAP_ACTIVATE_INDEX`` (it must
  equal ``CII_BOOTSTRAP_INDEX_ID``), only if its dense generation matches this deployment; then one
  research smoke question. The previous serving index is kept for rollback.
* ``smoke``: the research smoke question only.
* ``availability`` (2026-12-03): the availability-only refresh of ``cii.cli.availability_refresh`` -- SEC submissions
  and the approved availability evaluation for every research-eligible issuer, no ingestion, no job, no index, no
  ``financial_fact`` projection. Needs ``CII_AVAILABILITY_REFRESH_ACKNOWLEDGE_WRITE_SET=true``. Running it on the web
  service is a temporary configuration change that needs the owner's authorization.
"""

from __future__ import annotations

import html
import json
import signal
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

DEFAULT_SMOKE_QUESTION = (
    "What are the main risk factors described in the company's latest annual report on Form 10-K?"
)
DEFAULT_SMOKE_CIK = "0001751788"  # Dow Inc.
_MAX_EVENTS = 500
_PREVIEW_CHARS = 600


class BootstrapState:
    """Thread-safe progress shared by the worker thread and the status server."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.phase = "starting"
        self.started_at = time.time()
        self.finished_at: float | None = None
        self.events: deque[dict[str, Any]] = deque(maxlen=_MAX_EVENTS)
        self.checks: list[dict[str, Any]] = []
        self.report: dict[str, Any] | None = None
        self.smoke: dict[str, Any] | None = None
        self.error: str | None = None

    def add(self, event: dict[str, Any]) -> None:
        print(json.dumps(event, default=str), flush=True)
        with self._lock:
            self.events.append(event)

    def set(self, **fields: Any) -> None:
        with self._lock:
            for key, value in fields.items():
                setattr(self, key, value)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "phase": self.phase,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "elapsed_s": round((self.finished_at or time.time()) - self.started_at, 1),
                "checks": list(self.checks),
                "report": self.report,
                "smoke": self.smoke,
                "error": self.error,
                "events": list(self.events)[-80:],
            }


def route(state: BootstrapState, path: str) -> tuple[int, bytes, str]:
    """``(status, body, content type)`` of a GET on the status server (pure; no socket)."""
    path = path.split("?", 1)[0]
    if path in ("/_stcore/health", "/healthz", "/health/live"):
        return 200, b"ok", "text/plain; charset=utf-8"
    if path == "/bootstrap/status":
        return 200, json.dumps(state.snapshot(), default=str, indent=1).encode("utf-8"), (
            "application/json"
        )
    if path == "/":
        snap = state.snapshot()
        text = (
            "<!doctype html><meta charset='utf-8'><meta http-equiv='refresh' content='20'>"
            "<title>CII is loading data</title><body style='font-family:sans-serif;"
            "max-width:40rem;margin:3rem auto;padding:0 1rem'><h1>CII is loading SEC data</h1>"
            "<p>The research terminal is being prepared and will be back shortly.</p>"
            f"<p>Phase: <b>{html.escape(str(snap['phase']))}</b> · elapsed "
            f"{snap['elapsed_s']} s</p></body>"
        )
        return 200, text.encode("utf-8"), "text/html; charset=utf-8"
    return 404, b"not found", "text/plain; charset=utf-8"


def _handler(state: BootstrapState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "cii-bootstrap"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:
            return  # no access log: it would record client addresses

        def do_HEAD(self) -> None:
            self.do_GET()

        def do_GET(self) -> None:
            status, body, content_type = route(state, self.path)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

    return Handler


def start_status_server(state: BootstrapState, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("0.0.0.0", port), _handler(state))
    threading.Thread(target=server.serve_forever, name="bootstrap-status", daemon=True).start()
    return server


def _run_checks(env: Mapping[str, str], state: BootstrapState) -> None:
    from cii.config import Settings
    from cii.contracts.errors import CIIError
    from cii.live_checks import CHECKS

    settings = Settings.from_env(env)
    for name in ("postgres", "iit-models", "iit-chat", "iit-embeddings"):
        result: dict[str, Any]
        try:
            result = CHECKS[name](settings)
        except CIIError as exc:
            result = {
                "check": name,
                "status": "fail",
                "details": {"code": exc.code.value, "failure": exc.details.get("failure")},
            }
        except Exception as exc:  # noqa: BLE001 - a check must never stop the bootstrap
            result = {"check": name, "status": "error", "details": {"type": type(exc).__name__}}
        state.checks.append(result)
        state.add({"event": "provider_check", **result})


def _qdrant_inventory(env: Mapping[str, str], state: BootstrapState) -> None:
    """Read-only Qdrant capacity view (collections, points, indexed vectors); never a write."""
    from cii.config import Settings
    from cii.platform.vectorstore.qdrant import QdrantConfig, QdrantReadOnlyClient

    try:
        settings = Settings.from_env(env)
        if not settings.qdrant_url:
            result: dict[str, Any] = {"check": "qdrant-inventory", "status": "skipped"}
        else:
            with QdrantReadOnlyClient(QdrantConfig.from_settings(settings)) as client:
                result = {
                    "check": "qdrant-inventory",
                    "status": "info",
                    "details": {"collections": client.collections_inventory("cii_")},
                }
    except Exception as exc:  # noqa: BLE001 - an inventory failure must never stop a stage
        result = {"check": "qdrant-inventory", "status": "error", "details": {"type": type(exc).__name__}}
    state.checks.append(result)
    state.add({"event": "provider_check", **result})


def _smoke_research(
    env: Mapping[str, str], state: BootstrapState, question: str, cik: str
) -> None:
    from cii.app_services.composition import build_application
    from cii.config import Settings
    from cii.contracts.agent import ResearchRequest
    from cii.contracts.ids import issuer_id_for

    app = build_application(Settings.from_env(env))
    try:
        if app.agent is None:
            state.set(smoke={"status": "unavailable", "reason": app.unavailable.get("research")})
            return
        started = time.monotonic()
        envelope = app.agent.run(
            ResearchRequest(
                session_id=None,
                origin="cli",
                text=question,
                issuer_ids=[issuer_id_for(cik.zfill(10))],
            )
        )
        answer = envelope.answer_markdown or ""
        smoke = {
            "question": question,
            "cik": cik,
            "status": envelope.status.value,
            "citations": len(envelope.citations),
            "warnings": [w.code.value for w in envelope.warnings][:10],
            "refusal": envelope.refusal.template_key if envelope.refusal else None,
            "answer_chars": len(answer),
            "answer_preview": answer[:_PREVIEW_CHARS],
            "latency_s": round(time.monotonic() - started, 1),
        }
        state.set(smoke=smoke)
        state.add({"event": "research_smoke", **{k: v for k, v in smoke.items() if k != "answer_preview"}})
    finally:
        app.close()


def _drain_jobs(env: Mapping[str, str], state: BootstrapState, *, max_jobs: int = 500) -> None:
    """Run the queued jobs (UI refresh requests and the refresh chain they start).

    The Free plan has no background worker, so a refresh requested from the UI waits in the
    queue; running this role processes it (availability -> ingest of a new 10-K -> index build).
    """
    import socket

    from cii.app_services.composition import build_application
    from cii.app_services.jobs import job_handlers
    from cii.config import Settings
    from cii.platform.jobs.worker import Worker

    app = build_application(Settings.from_env(env))
    try:
        worker = Worker(
            app.jobs,
            job_handlers(app),
            worker_id=f"bootstrap:{socket.gethostname()}"[:60],
            events=app.job_events,
        )
        runs = worker.run_until_idle(max_jobs=max_jobs)
        summary = {
            "event": "jobs_drained",
            "ran": len(runs),
            "succeeded": sum(1 for r in runs if r.outcome.outcome == "succeeded"),
            "failed": sum(1 for r in runs if r.outcome.outcome == "failed"),
            "retry": sum(1 for r in runs if r.outcome.outcome == "retry"),
        }
        state.add(summary)
    finally:
        app.close()


def _availability_only(env: dict[str, str], state: BootstrapState) -> None:
    """``availability``: the availability-only refresh (``cii.cli.availability_refresh``), nothing else.

    No provider check, no IIT or Qdrant call, no ingestion, no job. Refused unless
    ``CII_AVAILABILITY_REFRESH_ACKNOWLEDGE_WRITE_SET=true`` confirms the command's declared write set.
    """
    from cii.cli import availability_refresh as refresher

    state.set(phase="availability_refresh")
    argv = ["--confirm-production"]
    if env.get("CII_AVAILABILITY_REFRESH_ACKNOWLEDGE_WRITE_SET", "").strip().lower() == "true":
        argv.append("--acknowledge-write-set")
    reports: list[dict[str, Any]] = []
    code = refresher.main(argv, env=env, progress=state.add, on_summary=reports.append)
    if reports:
        state.set(report=reports[-1])
    if code == refresher.EXIT_REFUSED:
        state.set(phase="failed", error="availability refresh refused", finished_at=time.time())
        return
    state.set(phase="finished" if code == refresher.EXIT_OK else "partial", finished_at=time.time())


STAGES = ("preflight", "corpus", "index", "probe", "activate", "smoke", "availability")
PROBE_FILE = "config/acceptance/retrieval_probe_queries.v1.json"
PROBE_FINAL_K = 8


def _probe(env: Mapping[str, str], state: BootstrapState, index_id: str) -> dict[str, Any]:
    """Read-only retrieval check of ``index_id`` (ready, serving or not) and of the serving index.

    Runs the committed probe queries through the real hybrid retriever (IIT query embedding, Qdrant
    dense + BM25, roll-up, RRF) with each query's issuer scope, and reports per query and index the
    ranked chunk ids, issuers and accessions (no document text), hits of the expected chunks (the
    citations verified on sec.gov) and issuer correctness. Writes nothing.
    """
    import json as _json
    from pathlib import Path

    from cii.app_services.composition import build_application
    from cii.cli.bootstrap import REPOSITORY_ROOT
    from cii.config import Settings
    from cii.contracts.ids import issuer_id_for
    from cii.contracts.retrieval import RetrievalFilters, RetrievalRequest

    queries = _json.loads(Path(REPOSITORY_ROOT, PROBE_FILE).read_text(encoding="utf-8"))["queries"]
    app = build_application(Settings.from_env(env))
    try:
        if app.retriever is None or app.index_service is None:
            raise RuntimeError("retrieval is not configured")
        serving = app.index_service.serving_index().index_id
        indexes = list(dict.fromkeys([index_id, serving]))
        summary: dict[str, Any] = {"indexes": indexes, "queries": [], "totals": {}}
        for index in indexes:
            summary["totals"][index] = {"expected": 0, "hit_at_8": 0, "results": 0, "wrong_issuer": 0, "empty": 0}
        for q in queries:
            scope = [issuer_id_for(c) for c in q["issuer_ciks"]]
            allowed = set(q["issuer_ciks"])
            expected = set(q.get("expected_chunk_ids") or [])
            row: dict[str, Any] = {"id": q["id"], "by_index": {}}
            for index in indexes:
                request = RetrievalRequest(
                    query_text=q["query_text"], filters=RetrievalFilters(issuer_ids=scope),
                    final_k=PROBE_FINAL_K, index_id=index,
                )
                result = app.retriever.retrieve(request)
                items = [
                    {
                        "rank": item.scores.final_rank, "chunk_id": str(item.chunk_id), "cik": item.issuer.cik,
                        "accession": item.filing.accession_number, "dense_rank": item.scores.dense_rank,
                        "lexical_rank": item.scores.lexical_rank,
                    }
                    for item in result.items
                ]
                hits = sorted(expected & {i["chunk_id"] for i in items})
                wrong = sum(1 for i in items if i["cik"] not in allowed)
                totals = summary["totals"][index]
                totals["expected"] += len(expected)
                totals["hit_at_8"] += len(hits)
                totals["results"] += len(items)
                totals["wrong_issuer"] += wrong
                totals["empty"] += int(not items)
                row["by_index"][index] = {"items": items, "expected": len(expected), "hits": len(hits), "wrong_issuer": wrong}
            summary["queries"].append(row)
            state.add({"event": "probe_query", "id": q["id"],
                       **{f"{k}_hits": v["hits"] for k, v in row["by_index"].items()},
                       **{f"{k}_results": len(v["items"]) for k, v in row["by_index"].items()},
                       **{f"{k}_wrong_issuer": v["wrong_issuer"] for k, v in row["by_index"].items()}})
        state.add({"event": "probe_finished", "totals": summary["totals"]})
        return summary
    finally:
        app.close()


def platform_limits(temp_dir: str | None = None) -> dict[str, Any]:
    """What the container is actually given (read-only): cgroup memory and CPU limits, total memory,
    CPU count and free disk of the temporary directory. Missing files are reported as None."""
    import os
    import shutil
    import tempfile

    def read(path: str) -> str | None:
        try:
            with open(path, encoding="ascii") as handle:
                return handle.read().strip()[:200]
        except OSError:
            return None

    mem_total = None
    meminfo = read("/proc/meminfo")
    if meminfo:
        for line in meminfo.splitlines():
            if line.startswith("MemTotal:"):
                mem_total = int(line.split()[1]) * 1024
    directory = temp_dir or tempfile.gettempdir()
    usage = shutil.disk_usage(directory)
    return {
        "cgroup_memory_max": read("/sys/fs/cgroup/memory.max") or read("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
        "cgroup_cpu_max": read("/sys/fs/cgroup/cpu.max") or read("/sys/fs/cgroup/cpu/cpu.cfs_quota_us"),
        "mem_total_bytes": mem_total,
        "cpu_count": os.cpu_count(),
        "temp_dir": directory,
        "temp_free_bytes": usage.free,
        "temp_total_bytes": usage.total,
    }


def _plan(env: Mapping[str, str], **overrides: Any) -> Any:
    from cii.cli import bootstrap as loader
    from cii.contracts.enums import FormFamily

    forms = tuple(
        FormFamily(part.strip()) for part in env.get("CII_BOOTSTRAP_FORMS", "10-K").split(",") if part.strip()
    )
    max_issuers = env.get("CII_BOOTSTRAP_MAX_ISSUERS", "").strip()
    return loader.BootstrapPlan(
        census=env.get("CII_BOOTSTRAP_CENSUS", "").strip().lower() in ("1", "true", "yes"),
        forms=forms or (FormFamily.form_10k,),
        per_form=int(env.get("CII_BOOTSTRAP_PER_FORM", "1") or 1),
        max_issuers=int(max_issuers) if max_issuers else None,
        index_id=env.get("CII_BOOTSTRAP_INDEX_ID", "").strip() or loader.DEFAULT_INDEX_ID,
        **overrides,
    )


def _work(env: dict[str, str], state: BootstrapState) -> None:
    from cii.cli import bootstrap as loader

    stage = env.get("CII_BOOTSTRAP_STAGE", "").strip().lower()
    try:
        if stage not in STAGES:
            state.set(phase="failed", error="CII_BOOTSTRAP_STAGE must be one of " + ", ".join(STAGES), finished_at=time.time())
            state.add({"event": "bootstrap_refused", "reason": "stage_not_set", "stage": stage[:40]})
            return
        state.add({"event": "bootstrap_stage", "stage": stage})
        if stage == "availability":
            _availability_only(env, state)
            return
        state.set(phase="provider_checks")
        limits = platform_limits()
        state.checks.append({"check": "platform_limits", "status": "info", "details": limits})
        state.add({"event": "platform_limits", **limits})
        _run_checks(env, state)
        _qdrant_inventory(env, state)
        if stage == "preflight":
            state.set(phase="finished", finished_at=time.time())
            return
        if stage in ("corpus", "index"):
            state.set(phase="loading_corpus" if stage == "corpus" else "building_index")
            app, seeds = loader.build_bootstrap_application(env)
            try:
                plan = (
                    _plan(env, build_index=False)
                    if stage == "corpus"
                    else _plan(env, index_only=True, activate=False)
                )
                report = loader.run_bootstrap(
                    app,
                    plan,
                    seed_ciks=seeds,
                    progress=state.add,
                    nominations=loader.load_bootstrap_nominations() if stage == "corpus" else (),
                )
                state.set(report=report.as_dict())
            finally:
                app.close()
            state.set(phase="finished", finished_at=time.time())
            return
        if stage == "probe":
            state.set(phase="probing_retrieval")
            plan = _plan(env)
            state.set(report=_probe(env, state, plan.index_id))
            state.set(phase="finished", finished_at=time.time())
            return
        if stage == "activate":
            state.set(phase="activating_index")
            plan = _plan(env)
            app, _seeds = loader.build_bootstrap_application(env)
            try:
                selected = [filing_id for _cik, filing_id in loader.ingested_publishable_filings(app, plan)]
                result = loader.activate_verified_index(
                    app,
                    plan.index_id,
                    confirm=env.get("CII_BOOTSTRAP_ACTIVATE_INDEX", "").strip(),
                    progress=state.add,
                    expected_filing_ids=selected,
                )
                state.set(report=result)
            except loader.ActivationRefused as refused:
                state.set(phase="failed", error=f"activation refused: {refused.reason}", finished_at=time.time())
                state.add({"event": "activation_refused", "reason": refused.reason, "message": str(refused)[:200]})
                return
            finally:
                app.close()
        state.set(phase="research_smoke")
        question = env.get("CII_BOOTSTRAP_SMOKE_QUESTION", "").strip() or DEFAULT_SMOKE_QUESTION
        cik = env.get("CII_BOOTSTRAP_SMOKE_CIK", "").strip() or DEFAULT_SMOKE_CIK
        _smoke_research(env, state, question, cik)
        state.set(phase="finished", finished_at=time.time())
    except Exception as exc:  # noqa: BLE001 - reported on the status page, never re-raised
        state.set(phase="failed", error=type(exc).__name__, finished_at=time.time())
        state.add({"event": "bootstrap_crashed", "type": type(exc).__name__, "message": str(exc)[:300]})


def run(env: dict[str, str], *, port: int, wait: Callable[[threading.Event], None] | None = None) -> int:
    worker_url = env.get("CII_WORKER_DATABASE_URL", "").strip()
    if worker_url:
        env["CII_DATABASE_URL"] = worker_url
    state = BootstrapState()
    server = start_status_server(state, port)
    stop = threading.Event()

    def _stop(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    worker = threading.Thread(target=_work, args=(env, state), name="bootstrap", daemon=True)
    worker.start()
    (wait or (lambda event: event.wait()))(stop)
    server.shutdown()
    return 0


__all__ = [
    "DEFAULT_SMOKE_QUESTION",
    "STAGES",
    "BootstrapState",
    "platform_limits",
    "route",
    "run",
    "start_status_server",
]
