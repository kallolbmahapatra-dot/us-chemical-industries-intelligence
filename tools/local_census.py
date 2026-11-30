"""Run the whole CII pipeline locally over real SEC data, then serve or report on the result.

    python tools/local_census.py bootstrap --db cii_census --work /path/to/work [--census-zip FILE]
    python tools/local_census.py refresh   --db cii_census --work /path/to/work --cik 0001026655
    python tools/local_census.py serve     --db cii_census --work /path/to/work --port 8000
    python tools/local_census.py coverage  --db cii_census --out-dir docs/verification/coverage_x

This is the verification harness behind docs/verification (the census run, the coverage reports and
the local end-to-end workflows). It is a local-development tool: it refuses any database that is not
on a loopback address and never runs with ``CII_ENVIRONMENT=production``.

What is real
    * SEC EDGAR: live HTTP through the application's fair-access client (``--census-zip`` replays a
      copy of SEC's ``submissions.zip`` that was downloaded earlier, so a rerun does not fetch
      1.5 GB again; every other request goes to sec.gov / data.sec.gov);
    * PostgreSQL with every migration; the local-filesystem object store adapter;
    * the composition root and every domain module: discovery, eligibility, classification review
      import, availability with Company Facts, ingestion, sectioning, chunking, dense-unit planning
      with the pinned BGE tokenizer, index build / verify / activate, retrieval, finance, the
      research agent with its guardrails, and the public API v1.

What is a local stand-in (NOT the production provider, and never evidence about it)
    * Qdrant: an in-process implementation of the Qdrant HTTP API (``tests/fakes/qdrant_search``
      with an equivalent, faster scorer), kept in a file between ``bootstrap`` and ``serve``;
    * embeddings: a local ONNX sentence-embedding model (``--embedder onnx --model-dir DIR``, the
      384-dimension all-MiniLM-L6-v2, which reads the first 256 word pieces of a text) or
      deterministic hash vectors (``--embedder hash``). The production index uses the IIT BGE
      service, which is reachable only from the deployment;
    * chat: ``SyntheticChatModel`` of tools/dev_synthetic_backend.py. It is not a language model: it
      plans one retrieval and answers with the first sentence of the best passage, cited. Answers
      show the mechanics (scope, retrieval, citations, critic), not answer quality.

SEC fair access: set ``CII_SEC_USER_AGENT_ORG`` and ``CII_SEC_USER_AGENT_EMAIL`` to your own contact
details before running against SEC.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import pickle
import ssl
import sys
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cii.contracts.model_gateway import EmbeddingRequest, EmbeddingResponse, TokenUsage
from tests.fakes.qdrant_search import FakeCollection, FakeQdrantServer, analyze, filter_matches

LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
ADMIN_URL = "postgresql://postgres@127.0.0.1:5432/postgres"
BULK_PATH = "/Archives/edgar/daily-index/bulkdata/submissions.zip"
TOKENIZER = ROOT / "config" / "models" / "bge-small-en-v1.5" / "tokenizer.json"
TOKENIZER_SHA256 = "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"
STORE_FILE = "local_qdrant.pickle"
HASH_MODEL_ID = "local-stand-in/sha256-hash-vectors"
ONNX_MODEL_ID = "local-stand-in/all-MiniLM-L6-v2-onnx"


# --- SEC transport: the sandbox proxy, plus an optional replay of the census ZIP -------------------


class _FileStream(httpx.SyncByteStream):
    def __init__(self, path: Path) -> None:
        self._path = path

    def __iter__(self) -> Iterator[bytes]:
        with self._path.open("rb") as handle:
            while chunk := handle.read(1 << 20):
                yield chunk


class SecTransport(httpx.BaseTransport):
    """Real HTTPS to SEC (through ``HTTPS_PROXY`` when set); the census ZIP may come from disk."""

    def __init__(self, census_zip: Path | None, *, archive_outage: bool = False) -> None:
        # archive_outage simulates SEC's document archive answering 503 (refresh command: failure handling)
        self._archive_outage = archive_outage
        ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
        context = ssl.create_default_context(cafile=ca) if ca and Path(ca).exists() else ssl.create_default_context()
        self._real = httpx.HTTPTransport(proxy=os.environ.get("HTTPS_PROXY") or None, verify=context, retries=2)
        self._zip = census_zip

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self._zip is not None and request.url.path == BULK_PATH:
            stat = self._zip.stat()
            modified = time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(stat.st_mtime))
            headers = {"content-type": "application/zip", "content-length": str(stat.st_size), "last-modified": modified}
            return httpx.Response(200, headers=headers, stream=_FileStream(self._zip), request=request)
        if self._archive_outage and request.url.path.startswith("/Archives/edgar/data/"):
            return httpx.Response(503, headers={"content-type": "text/plain"}, content=b"simulated outage", request=request)
        return self._real.handle_request(request)

    def close(self) -> None:
        self._real.close()


# --- embeddings ------------------------------------------------------------------------------------


class OnnxEmbeddingModel:
    """A local sentence-embedding model (mean-pooled, L2-normalised); a stand-in for the IIT service."""

    model_id = ONNX_MODEL_ID
    dimension = 384

    def __init__(self, model_dir: Path, *, threads: int | None = None) -> None:
        import numpy
        import onnxruntime
        from tokenizers import Tokenizer

        self._np = numpy
        self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tokenizer.enable_truncation(max_length=256)  # the model's own sequence length
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads or os.cpu_count() or 1
        self._session = onnxruntime.InferenceSession(str(model_dir / "model.onnx"), options, providers=["CPUExecutionProvider"])

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        np = self._np
        started = time.monotonic()
        encoded = self._tokenizer.encode_batch(list(request.inputs))
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        hidden = self._session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        weights = mask[..., None].astype(np.float32)
        pooled = (hidden * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
        pooled = pooled / np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12, None)
        return EmbeddingResponse(
            vectors=[[float(v) for v in row] for row in pooled],
            model_id=self.model_id,
            dimension=self.dimension,
            latency_ms=int((time.monotonic() - started) * 1000),
            usage=TokenUsage(prompt_tokens=int(mask.sum()), completion_tokens=0, estimated=False),
        )


def build_embedder(kind: str, model_dir: Path | None) -> Any:
    from cii.platform.models.embedding_batch import BatchingEmbedder

    if kind == "onnx":
        if model_dir is None or not (model_dir / "model.onnx").is_file():
            raise SystemExit("--embedder onnx needs --model-dir with model.onnx and tokenizer.json")
        return BatchingEmbedder(OnnxEmbeddingModel(model_dir), dimension=384, request_timeout_s=120.0)
    from tests.fakes.embeddings import FakeEmbeddingModel

    return BatchingEmbedder(FakeEmbeddingModel(model_id=HASH_MODEL_ID), dimension=384, request_timeout_s=30.0)


# --- Qdrant stand-in: the test double's API and semantics, with an indexed scorer -----------------


class LocalQdrant(FakeQdrantServer):
    """``FakeQdrantServer`` whose queries use numpy and a cached lexical index.

    Scores are the same formulas as the double's (cosine, max-sim over a point's rows, BM25 with the
    double's analyzer); only the evaluation is faster. Requests are not retained, so a census-sized
    build does not keep every upsert body in memory.
    """

    def __init__(self) -> None:
        super().__init__()
        self._cache: dict[str, tuple[int, dict[str, Any]]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        response = super().handler(request)
        self.requests.clear()
        return response

    def save(self, path: Path) -> None:
        temporary = path.with_suffix(".tmp")
        with temporary.open("wb") as handle:
            pickle.dump(self.collections, handle, protocol=pickle.HIGHEST_PROTOCOL)
        temporary.replace(path)

    def load(self, path: Path) -> bool:
        if not path.is_file():
            return False
        with path.open("rb") as handle:
            self.collections = pickle.load(handle)
        return True

    def _prepared(self, name: str, collection: FakeCollection) -> dict[str, Any]:
        import numpy as np

        size = len(collection.points)
        cached = self._cache.get(name)
        if cached is not None and cached[0] == size:
            return cached[1]
        ids = sorted(collection.points)
        rows: list[list[float]] = []
        starts: list[int] = []
        for point_id in ids:
            stored = collection.points[point_id]["vector"][collection.vector_name]
            starts.append(len(rows))
            rows.extend(stored if collection.multivector else [stored])
        matrix = np.asarray(rows, dtype=np.float32) if rows else np.zeros((0, collection.size), dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        matrix = matrix / np.clip(norms, 1e-12, None)
        tokens = [Counter(analyze(str(collection.points[p]["payload"].get("lexical_text", "")))) for p in ids]
        lengths = np.asarray([sum(c.values()) for c in tokens], dtype=np.float32)
        postings: dict[str, list[tuple[int, int]]] = {}
        for index, counter in enumerate(tokens):
            for term, count in counter.items():
                postings.setdefault(term, []).append((index, count))
        prepared = {
            "ids": ids,
            "position": {p: i for i, p in enumerate(ids)},
            "matrix": matrix,
            "starts": np.asarray(starts, dtype=np.int64),
            "lengths": lengths,
            "average": float(lengths.mean()) if size else 1.0,
            "postings": postings,
        }
        self._cache[name] = (size, prepared)
        return prepared

    def _query(self, name: str, collection: FakeCollection, body: dict[str, Any]) -> httpx.Response:
        import numpy as np

        query, limit = body["query"], body["limit"]
        prepared = self._prepared(name, collection)
        ids: list[str] = prepared["ids"]
        allowed = np.fromiter(
            (
                isinstance(collection.points[p]["payload"], dict)
                and filter_matches(collection.points[p]["payload"], body.get("filter"))
                for p in ids
            ),
            dtype=bool,
            count=len(ids),
        )
        scores = np.zeros(len(ids), dtype=np.float64)
        if isinstance(query, dict):
            assert body["using"] == "lexical_text"
            text = query["text"]
            k, b = text["scoring"]["bm25"]["k"], text["scoring"]["bm25"]["b"]
            total = len(ids) or 1
            for term in sorted(set(analyze(text["query"]))):
                posting = prepared["postings"].get(term)
                if not posting:
                    continue
                idf = math.log(1 + (total - len(posting) + 0.5) / (len(posting) + 0.5))
                index = np.asarray([i for i, _ in posting], dtype=np.int64)
                tf = np.asarray([c for _, c in posting], dtype=np.float64)
                scores[index] += idf * tf * (k + 1) / (tf + k * (1 - b + b * prepared["lengths"][index] / prepared["average"]))
            allowed &= scores > 0
        else:
            assert body["using"] == collection.vector_name
            is_matrix = bool(query) and isinstance(query[0], list)
            if is_matrix != collection.multivector:
                return self._bad("query shape does not match the vector configuration")
            q = np.asarray(query if is_matrix else [query], dtype=np.float32)
            q = q / np.clip(np.linalg.norm(q, axis=1, keepdims=True), 1e-12, None)
            if len(ids):
                similarity = q @ prepared["matrix"].T  # (query rows) x (stored rows)
                best = np.maximum.reduceat(similarity, prepared["starts"], axis=1)  # max over a point's rows
                scores = best.sum(axis=0).astype(np.float64)
        order = sorted((i for i in np.flatnonzero(allowed)), key=lambda i: (-scores[i], ids[i]))[:limit]
        points = [
            {"id": ids[i], "version": 1, "score": float(scores[i]), "payload": collection.points[ids[i]]["payload"]}
            for i in order
        ]
        return self._ok({"points": points})


# --- application -----------------------------------------------------------------------------------


def _admin_url() -> Any:
    from sqlalchemy.engine import make_url

    url = make_url(os.environ.get("CII_LOCAL_DB_ADMIN_URL", ADMIN_URL))
    if url.host not in LOOPBACK:
        raise SystemExit("refusing: the local census harness only uses a loopback PostgreSQL server")
    if os.environ.get("CII_ENVIRONMENT", "local").strip().lower() == "production":
        raise SystemExit("refusing: the local census harness never runs with CII_ENVIRONMENT=production")
    return url.set(drivername="postgresql+psycopg")


def ensure_database(name: str) -> Any:
    """Create ``name`` (roles, grants, every migration) if it is missing; return the harness handle."""
    from sqlalchemy import create_engine, text

    from cii.platform.migrations import upgrade
    from tests.integration import pg

    admin_url = _admin_url()
    if not name.replace("_", "").isalnum():
        raise SystemExit("the database name may only contain letters, digits and underscores")
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as admin:
            pg.ensure_roles(admin)
            if admin.execute(text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": name}).first() is None:
                admin.execute(text(f"CREATE DATABASE {name}"))
                admin.execute(text(f"GRANT CREATE ON DATABASE {name} TO cii_migrator"))
                admin.execute(text(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC"))
                admin.execute(text(f"GRANT CONNECT ON DATABASE {name} TO cii_migrator, cii_worker, cii_app, cii_eval"))
    finally:
        engine.dispose()
    target = create_engine(admin_url.set(database=name))
    try:
        with target.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            upgrade(connection)
    finally:
        target.dispose()
    return pg.PgDatabase(name=name, superuser_url=admin_url)


def settings_env(work: Path, *, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        "CII_ENVIRONMENT": "local",
        "CII_SEC_USER_AGENT_ORG": os.environ.get("CII_SEC_USER_AGENT_ORG", "research-client"),
        "CII_SEC_USER_AGENT_EMAIL": os.environ.get("CII_SEC_USER_AGENT_EMAIL", "admin@example.com"),
        "CII_SEC_EGRESS_AUTHORIZED": "true",
        "CII_DENSE_LAYOUT": "multivector_maxsim",
        "CII_DENSE_UNIT_TOKEN_BUDGET": "480",  # the production budget (deploy/render.yaml)
        "CII_BGE_TOKENIZER_PATH": str(TOKENIZER),
        "CII_BGE_TOKENIZER_SHA256": TOKENIZER_SHA256,
        "CII_IIT_CHAT_MAX_CONTEXT_TOKENS": "8192",
        "CII_SESSION_HMAC_KEY": "local-census-harness-session-key-not-a-secret",
        "CII_API_REQUESTS_PER_MINUTE": "6000",
        "CII_API_SESSION_QUESTIONS_PER_HOUR": "500",
        "CII_WORK_DIR": str(work / "work"),
    }
    # Free-tier capacity settings (2026-11-30): pass through when the operator sets them, so a
    # local run can measure the storage the production configuration would use.
    for key in ("CII_INGEST_CHUNKERS", "CII_DISCOVERY_TRACK_INACTIVE_FILINGS"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    env.update(extra or {})
    return env


def build(db: Any, work: Path, *, role: str, embedder_kind: str, model_dir: Path | None, census_zip: Path | None,
          chat: bool, candidate_ciks: Sequence[str] = (), archive_outage: bool = False) -> tuple[Any, LocalQdrant]:
    from cii.app_services.composition import ObjectStoreBinding, Overrides, build_application
    from cii.app_services.providers import StorageTarget
    from cii.config import Settings
    from cii.platform.objectstore.local import LocalObjectStore

    work.mkdir(parents=True, exist_ok=True)
    qdrant = LocalQdrant()
    qdrant.load(work / STORE_FILE)
    model_id = ONNX_MODEL_ID if embedder_kind == "onnx" else HASH_MODEL_ID
    settings = Settings.from_env(settings_env(work, extra={"CII_IIT_EMBEDDING_MODEL": model_id}))
    chat_model = None
    if chat:
        from tools.dev_synthetic_backend import SyntheticChatModel

        chat_model = SyntheticChatModel()
    overrides = Overrides(
        database=db.database(role),
        sec_transport=SecTransport(census_zip, archive_outage=archive_outage),
        chat=chat_model,
        embedder=build_embedder(embedder_kind, model_dir),
        vector_store=qdrant.store(authorized=True),
        object_store=ObjectStoreBinding(
            store=LocalObjectStore(work / "objects"),
            target=StorageTarget("local", "cii-artifacts"),
            writes_authorized=True,
        ),
        candidate_ciks=tuple(candidate_ciks),
    )
    return build_application(settings, overrides=overrides), qdrant


def cmd_bootstrap(args: argparse.Namespace) -> int:
    from cii.cli.bootstrap import (
        BootstrapPlan,
        load_bootstrap_nominations,
        load_seed_ciks,
        run_bootstrap,
    )
    from cii.contracts.enums import FormFamily

    work = Path(args.work)
    db = ensure_database(args.db)
    seeds: Sequence[str] = load_seed_ciks() if args.seed else ()
    app, qdrant = build(db, work, role="cii_worker", embedder_kind=args.embedder,
                        model_dir=Path(args.model_dir) if args.model_dir else None,
                        census_zip=Path(args.census_zip) if args.census_zip else None, chat=False,
                        candidate_ciks=seeds)
    log = (work / "bootstrap.jsonl").open("a", encoding="utf-8")

    def progress(event: dict[str, Any]) -> None:
        line = json.dumps(event, default=str)
        log.write(line + "\n")
        log.flush()
        if event["event"] not in ("availability_evaluated", "filing_ingested") or args.verbose:
            print(line, flush=True)

    forms = tuple(FormFamily(part.strip()) for part in args.forms.split(",") if part.strip())
    plan = BootstrapPlan(census=not args.seed, forms=forms, per_form=args.per_form, max_issuers=args.max_issuers,
                         build_index=not args.skip_index, index_id=args.index_id)
    try:
        report = run_bootstrap(app, plan, seed_ciks=seeds, progress=progress, nominations=load_bootstrap_nominations())
    finally:
        qdrant.save(work / STORE_FILE)
        log.close()
        app.close()
    print(json.dumps({"event": "local_census_finished", "report": report.as_dict()}, default=str))
    return 0 if not report.errors else 1


def cmd_refresh(args: argparse.Namespace) -> int:
    """The refresh chain on real data: availability_refresh -> filing_ingest -> index_build.

    Imports the committed review decisions first (so a newly reviewed issuer can become eligible),
    queues an availability refresh per ``--cik`` exactly as the API's refresh request does, then runs
    the real worker until the queue is idle and prints one line per job run. ``--only`` restricts the
    job types this run handles; ``--simulate-archive-outage`` makes SEC's document archive answer 503,
    to show that a failed ingest is reported as failed and retried (60 s back-off) rather than hidden.
    """
    from cii.app_services.jobs import job_handlers
    from cii.cli.bootstrap import import_classification_reviews
    from cii.contracts.enums import JobSubjectType, JobType
    from cii.contracts.ids import issuer_id_for
    from cii.contracts.jobs import JobSpec
    from cii.platform.jobs.worker import Worker

    work = Path(args.work)
    db = ensure_database(args.db)
    app, qdrant = build(db, work, role="cii_worker", embedder_kind=args.embedder,
                        model_dir=Path(args.model_dir) if args.model_dir else None, census_zip=None, chat=False,
                        archive_outage=args.simulate_archive_outage)
    try:
        reviews = import_classification_reviews(app)
        print(json.dumps({"event": "reviews_imported", "errors": reviews.errors}), flush=True)
        for raw in args.cik or []:
            cik = raw.strip().zfill(10)
            ref = app.jobs.enqueue(JobSpec(
                job_type=JobType.availability_refresh, subject_type=JobSubjectType.issuer, subject_key=cik,
                idempotency_key=f"local-refresh:{cik}:{int(time.time()) // 60}", requested_by="local-census",
                payload={"issuer_ids": [str(issuer_id_for(cik))], "download_test": True},
            ))
            print(json.dumps({"event": "refresh_requested", "cik": cik, "job_id": str(ref.job_id), "deduplicated": ref.deduplicated}), flush=True)
        for accession in args.ingest_accession or []:
            filing = app.filings.get_filing(accession.strip())
            ref = app.jobs.enqueue(JobSpec(
                job_type=JobType.filing_ingest, subject_type=JobSubjectType.filing, subject_key=filing.accession_number,
                idempotency_key=f"filing_ingest:{filing.accession_number}", requested_by="local-census",
                payload={"filing_id": str(filing.filing_id)},
            ))
            print(json.dumps({"event": "ingest_requested", "accession": filing.accession_number, "form": filing.form,
                              "job_id": str(ref.job_id), "deduplicated": ref.deduplicated}), flush=True)
        handlers = dict(job_handlers(app))
        if args.only:
            wanted = {JobType(name.strip()) for name in args.only.split(",") if name.strip()}
            handlers = {job_type: handler for job_type, handler in handlers.items() if job_type in wanted}
        worker = Worker(app.jobs, handlers, worker_id="local-census", events=app.job_events)
        runs = worker.run_until_idle(max_jobs=args.max_jobs)
        for run in runs:
            error = run.outcome.error
            print(json.dumps({
                "event": "job_run", "job_type": run.job.job_type.value, "subject": run.job.subject_key,
                "attempt": run.job.attempts, "outcome": run.outcome.outcome,
                "error_code": error.code.value if error else None, "retryable": error.retryable if error else None,
                "retry_after_s": run.outcome.retry_after_s,
            }), flush=True)
        jobs = app.jobs.list_jobs(requested_by=None, limit=20)
        print(json.dumps({"event": "queue_after", "jobs": [
            {"job_type": j.job_type.value, "subject": j.subject_key, "status": j.status.value, "attempts": j.attempts,
             "last_error": j.last_error.code.value if j.last_error else None} for j in jobs
        ]}), flush=True)
    finally:
        qdrant.save(work / STORE_FILE)
        app.close()
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from cii.api.app import create_app
    from cii.app_services.composition import build_container

    work = Path(args.work)
    db = ensure_database(args.db)
    app, qdrant = build(db, work, role="cii_app", embedder_kind=args.embedder,
                        model_dir=Path(args.model_dir) if args.model_dir else None, census_zip=None, chat=True)
    points = {name: len(collection.points) for name, collection in qdrant.collections.items()}
    print(json.dumps({"event": "local_census_serving", "host": args.host, "port": args.port, "index_points": points}), flush=True)
    uvicorn.run(create_app(build_container(app, expose_docs=True)), host=args.host, port=args.port,
                proxy_headers=False, server_header=False, access_log=False)
    return 0


def cmd_coverage(args: argparse.Namespace) -> int:
    from cii.cli.coverage import (
        RELATIONSHIPS_FILE,
        build_report,
        load_relationships,
        render_markdown,
        sqlalchemy_query,
    )

    db = ensure_database(args.db)
    url = db.superuser_url.set(database=args.db)
    run, close = sqlalchemy_query(url.render_as_string(hide_password=False))
    try:
        report = build_report(run, relationships=load_relationships(RELATIONSHIPS_FILE))
    finally:
        close()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage.json").write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    (out / "coverage.md").write_text(render_markdown(report, title=args.title), encoding="utf-8")
    print(json.dumps(report["funnel"], default=str))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--db", default="cii_census", help="local database name (created and migrated if missing)")

    def providers(p: argparse.ArgumentParser) -> None:
        p.add_argument("--work", required=True, help="directory for SEC cache, artifacts, the local index and logs")
        p.add_argument("--embedder", choices=("onnx", "hash"), default="hash")
        p.add_argument("--model-dir", default=None, help="directory with model.onnx and tokenizer.json (onnx embedder)")

    boot = sub.add_parser("bootstrap", help="discover, classify, evaluate, ingest and index")
    common(boot)
    providers(boot)
    boot.add_argument("--census-zip", default=None, help="a copy of SEC's submissions.zip to replay instead of downloading")
    boot.add_argument("--seed", action="store_true", help="use the seed CIK list instead of the census")
    boot.add_argument("--forms", default="10-K")
    boot.add_argument("--per-form", type=int, default=1)
    boot.add_argument("--max-issuers", type=int, default=None)
    boot.add_argument("--skip-index", action="store_true")
    boot.add_argument("--index-id", default="c2_v1_e2")
    boot.add_argument("--verbose", action="store_true")
    boot.set_defaults(run=cmd_bootstrap)

    refresh = sub.add_parser("refresh", help="run the refresh -> ingest -> index job chain for issuers")
    common(refresh)
    providers(refresh)
    refresh.add_argument("--cik", action="append", help="issuer to refresh (repeatable)")
    refresh.add_argument("--ingest-accession", action="append", help="queue the ingestion of this tracked filing (repeatable)")
    refresh.add_argument("--only", default=None, help="comma-separated job types this run handles (default: all)")
    refresh.add_argument("--simulate-archive-outage", action="store_true", help="SEC document archive answers 503")
    refresh.add_argument("--max-jobs", type=int, default=200)
    refresh.set_defaults(run=cmd_refresh)

    serve = sub.add_parser("serve", help="serve the public API over the local database and index")
    common(serve)
    providers(serve)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(run=cmd_serve)

    coverage = sub.add_parser("coverage", help="write coverage.json and coverage.md")
    common(coverage)
    coverage.add_argument("--out-dir", required=True)
    coverage.add_argument("--title", default="CII corpus coverage")
    coverage.set_defaults(run=cmd_coverage)

    args = parser.parse_args(argv)
    result: int = args.run(args)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
