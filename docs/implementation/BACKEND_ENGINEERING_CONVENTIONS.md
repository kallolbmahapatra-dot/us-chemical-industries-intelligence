# Backend engineering conventions

**Applies to:** every module under `cii/` and every test under `tests/`.
**Authority:** this file restates, for implementers, rules that come from the sealed architecture
(`architecture-design/v0.9.3/`, especially F, M, N, K, G, H, I and `00_CONVENTIONS_AND_GLOSSARY.md`) and from the
later owner decisions (`docs/decisions/ADR-0017-…`, the AMB-08 current decision register, the Qdrant collection
specification v2.0.0). Where a later owner decision conflicts with the sealed text, the later decision governs.
Nothing here changes an approved decision; if a rule below seems to conflict with one, the decision wins and this
file has a defect.

## 1. Layout and layering

Packages follow M §1. A module may import only modules in lower layers (M §3):

```
cii.api                       (HTTP layer; added by the backend phase, above app_services)
cii.cli
cii.app_services              (facades, job handlers, composition root)
cii.evaluation
cii.agents
cii.retrieval | cii.finance | cii.catalogue
cii.indexing  | cii.xbrl    | cii.guardrails
cii.ingestion
cii.registry  | cii.sec
cii.observability
cii.platform
cii.contracts
```

* Modules separated by `|` are independent of each other.
* A module imports another module **only** through `cii.<module>.api` (its public Protocols) or `cii.contracts`.
  Never import another module's internals. `tests/unit/test_architecture.py` enforces layering and this rule.
* `cii.contracts` imports only the standard library, pydantic and itself.
* `cii.sec` is never imported by `cii.agents`, `cii.retrieval`, `cii.api` or the research facade.
* Every identifier, enum and data shape that crosses a module boundary lives in `cii/contracts/` (F golden rule).
  If you need a new cross-module shape, do not define a private copy: report it to the owner of `cii/contracts/`.

## 2. Public interfaces

* Each module has `api.py` with `typing.Protocol` classes whose method names and signatures follow F §2.
  Implementations live in sibling files and are wired only in `cii.app_services.composition`.
* All service methods are synchronous (F §2). Concurrency inside a method is an implementation detail.
* Services raise only `CIIError` subclasses with a conventions §3.7 code. No library exception
  (httpx, psycopg, SQLAlchemy, lxml, openai, json, zipfile, …) crosses a module boundary (F §6 rule 1).
* Raise the translated error **outside** the `except` block (`error = …` inside, `raise error` after), so no
  library exception, request, header or response body is chained to it. See `cii/platform/models/iit_chat.py`.
* `user_message` is safe to show to an anonymous visitor: fixed text, no values from the failing input.
  `details` holds short slugs, counts, codes and identifiers only — never credentials, connection strings,
  headers, URLs with user information, prompts, completions or upstream response bodies.

## 3. Persistence

* Tables are those of `db/migrations/sql/` (the sealed DDL 0001–0014 plus the additive 0015–0016). Column
  names, CHECK value sets and constraints in the SQL are the tie-breaker for any model that mirrors a table.
* **One writer per table** (F §1, E §2). Only the owning module writes a table; others read through the owner's
  interface or the read-model views.
* Each owning module defines a repository `Protocol` in `repo.py` and two implementations:
  * `InMemory…Repository` — plain Python, used by unit tests and by the offline composition;
  * `Postgres…Repository` — SQLAlchemy Core `text()` statements with **bound parameters only**, executed
    inside `TransactionalDatabase.transaction()` (`cii/platform/db.py`). Never build SQL from caller text;
    column and table names are constants in the source.
* Both implementations must pass the **same** conformance tests: write the tests once as a class or
  parametrized fixture and run them against the in-memory implementation always and against PostgreSQL when
  `CII_TEST_DATABASE_URL` is set (fixtures `pg_db` in `tests/integration/conftest.py`; put PostgreSQL-backed
  tests under `tests/integration/`). Connect as the role that owns the write in production
  (`pg_db.database("cii_worker")` for pipeline tables, `"cii_app"` for session/query/calculation tables) so
  that privileges and row-level security are exercised.
* Use `INSERT … ON CONFLICT` for idempotency instead of catching unique-violation exceptions.
* Deterministic identifiers come from `cii.contracts.ids` (conventions §2.2). Never invent another formula.
* Timestamps are timezone-aware UTC (`cii.platform.clock.Clock`); never call `datetime.now()` in domain code.
* Money and ratios are `decimal.Decimal`; no binary floats in facts, calculations or their JSON.

## 4. Live-operation gates (ADR-0017, authority and release gates)

Nothing in the code may contact or change a live service unless the owner has enabled it:

| Operation | Gate | Default |
|---|---|---|
| Any SEC request | `Settings.sec_egress_authorized` (`CII_SEC_EGRESS_AUTHORIZED`) | refused |
| Object-store write | `Settings.object_store_writes_authorized` (bucket named exactly) | refused |
| Qdrant create / index / upsert / delete | `Settings.qdrant_writes_authorized_for(collection)` | refused |
| Database migration | `CII_MIGRATION_CONFIRM_DATABASE` equals the target database name | refused |

* Tests never contact a provider. `tests/conftest.py` blocks sockets, DNS and libpq for every test; use
  `httpx.MockTransport`, the fakes in `tests/fakes/` and synthetic fixtures. Do not add a test that is skipped
  unless a network is present.
* TLS verification is never configurable. Provider clients use `trust_env=False`, `follow_redirects=False`,
  explicit timeouts and bounded response sizes (`cii/platform/httpx_guards.py`, `cii/platform/tls.py`).
* Never print, log or embed a credential, key, CA file content or connection string. Test secrets are obviously
  fake strings containing `DO-NOT-LEAK`; add an assertion that they never appear in `repr`, errors or logs.

## 5. Evidence, numbers and model output

* Retrieved filing text, SEC payloads and model output are untrusted data, never instructions (K §5).
* URLs are built only by `cii.sec` URL builders from validated components and the filing's verified
  `archive_cik` (G §2.1); the model never writes URLs, accession numbers or citations.
* All arithmetic is deterministic Python on `Decimal` (H §11). The model never does arithmetic.
* A missing or ambiguous value is reported as unavailable with a reason code. Nothing is invented, estimated
  or defaulted to zero to complete a table (H §11.3).
* Never truncate an embedding input silently; an over-limit unit gets a reason code (ADR-0017 D-02).
* Open owner gates are not decided in code: the D06 token budget has no default; Qdrant collection writes,
  SEC ingestion at scale and uploads stay behind the gates above.

## 6. Style

* Python 3.12, `from __future__ import annotations`, ruff line length 100, exact-pinned dependencies. Do not
  add a dependency; if one seems necessary, report it instead.
* Module docstrings say what the module guarantees and what it does not, and cite the governing section
  (for example "G §2.1", "ADR-0017 D-02"). Comments explain constraints, not history.
* Frozen dataclasses or `ContractModel` for values; constructor injection for clocks, sleeps, transports and
  repositories (no module-level singletons except documented process-wide gates).
* Enum members are lower-case and equal to their values where the value is an identifier.
* Tests: `pytest`, warnings are errors (`python -W error -m pytest -W error`), no real sleeping, no real time,
  no randomness without a seed. Name tests after the behaviour they prove. Unit tests go under
  `tests/unit/<module>/`, port-conformance suites under `tests/contract/`, PostgreSQL-backed tests under
  `tests/integration/`, security tests under `tests/security/`, shared fakes under `tests/fakes/`, recorded or
  synthetic source fixtures under `tests/fixtures/<module>/` (public or synthetic data only, each directory with
  a README stating whether its files are synthetic).
* A failing test is fixed by fixing the cause. Never delete, skip or weaken an assertion to get green.

## 7. Commands

```bash
.venv/bin/python -W error -m pytest -W error -q                 # unit, contract, security (no database)
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres \
  .venv/bin/python -W error -m pytest -W error tests/integration -q   # disposable loopback PostgreSQL only
.venv/bin/ruff check cii tests db
.venv/bin/python -m mypy cii
.venv/bin/python -m cii.contracts.export --check
```
