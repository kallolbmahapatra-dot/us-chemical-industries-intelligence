# ADR-0004: Modular Monolith with Two Processes and a Database-Backed Job Queue

**Status:** Proposed (2026-11-23) · **Relates to:** master prompt §2–§3, Target Architecture §"Logical components" · **Decisions:** D-01, D-33

## Context

CII must be delivered by a very small team (two coding agents plus the owner) under severe time pressure. It has two kinds of workload: interactive research (Streamlit) and long-running, rate-limited batch work (SEC discovery, availability checks, ingestion, indexing, evaluation). The master prompt forbids microservices, message brokers, Kubernetes and unnecessary distributed infrastructure, and requires the UI and the ingestion CLI/worker to reuse the same application and domain services. The baseline "API/application service" component (V-21) could be misread as a separate HTTP service.

## Decision

1. **One Python codebase, one Docker image, two long-running processes**:
   * `app` — `streamlit run app/main.py`; serves users; never calls SEC.
   * `worker` — `python -m cii.cli worker run`; executes queued jobs and scheduled tasks; the **only** process allowed to call SEC (ADR-0014).
   * A one-shot `migrate` process (`python -m cii.cli db migrate`) runs before both.
2. **Application-service layer (`cii.app_services`)** is the only entry point for UI pages and CLI commands. It is in-process Python, not HTTP. No FastAPI/REST layer in MVP.
3. **Twelve domain modules** with explicit public interfaces (F §2), a `platform` layer for adapters and a shared `contracts` package for identifiers, enums and Pydantic models. Import rules are enforced by `import-linter` in CI (M §3).
4. **Job queue = PostgreSQL table `cii.ingestion_job`** polled with `SELECT … FOR UPDATE SKIP LOCKED`, leases with expiry, bounded attempts and exponential back-off (G §11). The scheduler is a loop inside the worker. No Celery, Redis, RabbitMQ or cron container.
5. The UI enqueues jobs (e.g. "refresh this issuer") and polls their status; it never performs batch work inline.
6. Exactly **one worker replica** in every environment (enforced by the SEC egress advisory lock).

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Microservices (catalogue, ingestion, RAG, agent services) | Explicitly forbidden; adds network contracts, deployment and auth overhead with no benefit at this scale. |
| FastAPI backend + Streamlit frontend | Doubles the surface (HTTP contracts, auth between tiers) for one UI consumer. Can be added later behind `app_services` without touching domain modules. |
| Celery/RQ + Redis for jobs | Adds a broker; job volume is bounded by SEC fair access (≤ 5 req/s) and by the corpus size (planning formulas in G §3.3, measured at M3), which a table queue with `SKIP LOCKED` handles comfortably. |
| Everything inside Streamlit (no worker) | Streamlit reruns scripts per interaction; long SEC jobs would block sessions, and the global SEC rate limit could not be guaranteed across sessions. |

## Consequences

* Positive: one build, one dependency lock, one set of contracts; modules can be implemented in parallel by different agents behind stable interfaces; local development is `docker compose up`.
* Positive: the SEC rate limit is enforceable because only one process egresses to SEC.
* Negative: horizontal scaling of the worker is intentionally impossible in MVP (acceptable; SEC fair access is the real throughput limit).
* Negative: Streamlit concurrency limits the number of simultaneous chat users (R-15); acceptable for evaluation and demo scale.

## Baseline impact

Refines Target Architecture component 2 ("API/application service") into an in-process layer. No scope change.

## Verification

* CI `import-linter` layer contracts pass and the public-API check script (M §3) finds no cross-module internal imports.
* Integration test: UI-triggered refresh creates a job row and never opens an SEC connection (network mocked to fail on any SEC host from the `app` process).
* M9 deployment checklist: `docker compose ps` shows exactly `app` and `worker` running and `migrate` exited 0.
