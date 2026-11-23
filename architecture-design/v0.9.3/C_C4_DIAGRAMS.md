# C — C4 Diagrams

**Status:** PROPOSED. Notation: C4 model (person, software system, container, component) drawn as Mermaid flowcharts. Solid arrows = runtime calls; dotted arrows = optional or asynchronous.

---

## C.1 System context

```mermaid
flowchart TB
  classDef person fill:#08427b,color:#ffffff,stroke:#052e56
  classDef system fill:#1168bd,color:#ffffff,stroke:#0b4884
  classDef external fill:#8a8a8a,color:#ffffff,stroke:#5e5e5e

  analyst["Research analyst / evaluator<br/>[Person]<br/>Selects issuers, asks research and<br/>financial-analysis questions"]:::person
  operator["Operator / reviewer<br/>[Person]<br/>Runs discovery, adjudicates eligibility,<br/>monitors jobs and quota"]:::person
  mentor["Capstone mentor<br/>[Person]<br/>Reviews evaluation reports and demo"]:::person

  cii["Chemical Industries Intelligence - CII<br/>[Software system]<br/>Dynamic US chemical issuer catalogue, filing<br/>registry with lineage, cited RAG answers,<br/>deterministic financial analysis"]:::system

  sec["SEC EDGAR<br/>[External system]<br/>www.sec.gov archives and bulk ZIPs<br/>data.sec.gov submissions and XBRL APIs"]:::external
  iit["IIT model endpoints<br/>[External system]<br/>OpenAI-compatible chat, shared model up to 8B<br/>OpenAI-compatible embeddings"]:::external
  supa["Supabase<br/>[External managed service]<br/>PostgreSQL and Storage via S3 API"]:::external
  qdrant["Qdrant Cloud<br/>[External managed service]<br/>Vector and BM25 index"]:::external
  lf["Langfuse Cloud<br/>[External managed service, optional - D-16]<br/>Redacted traces"]:::external

  analyst -->|"HTTPS browser session"| cii
  operator -->|"CLI and admin page"| cii
  mentor -->|"reports and demo"| cii
  cii -->|"HTTPS GET, max 5 req/s, declared User-Agent"| sec
  cii -->|"HTTPS with IIT CA bundle and API key"| iit
  cii -->|"SQL over TLS, S3 API over HTTPS"| supa
  cii -->|"HTTPS with API key"| qdrant
  cii -.->|"HTTPS, redacted spans"| lf
```

**Scope boundary.** CII does not trade, submit filings, give personalised investment advice or cover issuers outside the US chemical universe. SEC is the only content source in MVP (D-12). The IIT model-size limit (at most 8B parameters) and the endpoint types are baseline requirements **[B]**; their other capabilities are measured at preflight (ADR-0013).

Job handlers (`cii.app_services.jobs`) and preflight (`cii.app_services.preflight`) sit in the application-service layer because they compose several modules (e.g. SEC client → artifact registry → fact service).

---

## C.2 Containers

```mermaid
flowchart TB
  classDef person fill:#08427b,color:#ffffff,stroke:#052e56
  classDef container fill:#438dd5,color:#ffffff,stroke:#2e6295
  classDef store fill:#2f6f5e,color:#ffffff,stroke:#1f4b40
  classDef external fill:#8a8a8a,color:#ffffff,stroke:#5e5e5e

  analyst["Analyst / evaluator<br/>[Person]"]:::person
  operator["Operator / reviewer<br/>[Person]"]:::person

  subgraph HOST["CII deployment - Docker Compose on one host, one image"]
    app["app<br/>[Container: Python 3.12 + Streamlit]<br/>UI pages, session context, research chat,<br/>financial views; enqueues jobs; NO SEC access"]:::container
    worker["worker<br/>[Container: same image, CLI entry point]<br/>Job runner and scheduler; sole SEC egress<br/>holder of the SEC advisory lock"]:::container
    migrate["migrate<br/>[Container: one-shot]<br/>Alembic migrations"]:::container
  end

  pg[("PostgreSQL - schema cii<br/>[Supabase managed]<br/>catalogue, registry, facts, section and chunk<br/>metadata, index manifests, jobs, sessions,<br/>query runs, evaluation")]:::store
  os[("Object storage<br/>[Supabase Storage S3 API, local FS in dev]<br/>original SEC bytes and derived artifacts,<br/>content-addressed by SHA-256")]:::store
  qd[("Qdrant Cloud<br/>[one collection per index version]<br/>dense vectors, BM25 index, payload")]:::store
  sec["SEC EDGAR"]:::external
  iit["IIT chat and embeddings"]:::external
  lf["Langfuse Cloud or local trace sink"]:::external

  analyst -->|"HTTPS :8501 behind access gate"| app
  operator -->|"admin page"| app
  operator -->|"docker compose exec worker cii ..."| worker

  app -->|"read catalogue, registry, facts; write sessions, query runs, jobs"| pg
  app -->|"dense + BM25 queries with filters"| qd
  app -->|"chat completions; query embeddings"| iit
  app -->|"read artifacts for lineage view - admin"| os
  app -.->|"spans"| lf

  worker -->|"bulk ZIP, submissions, Company Facts, archives"| sec
  worker -->|"jobs, registry, facts, availability, events"| pg
  worker -->|"put/get blobs"| os
  worker -->|"create collections, upsert points"| qd
  worker -->|"embeddings for indexing; chat for evaluation runs"| iit
  worker -.->|"spans"| lf
  migrate -->|"DDL"| pg
```

### C.2.1 Data ownership

| Store | Owns (authoritative) | Never holds |
|---|---|---|
| SEC EDGAR | Filings, SEC metadata (external authority) | — |
| PostgreSQL `cii` | All CII metadata, provenance, identifiers, hashes, statuses, workflow state, facts, calculations, sessions, evaluation records | Raw filing bytes; chunk text; vectors |
| Object storage | Immutable original SEC bytes, derived artifacts (normalized documents, section manifests, chunk sets, manifests, evidence packs, evaluation results) | Metadata that must be queried relationally |
| Qdrant | Rebuildable retrieval index: vectors, BM25 index, payload copy of chunk text and filter metadata | The only copy of anything — every point is rebuildable from object storage + PostgreSQL |
| Langfuse / local sink | Redacted operational traces | Secrets, CA material, hidden reasoning, unredacted personal data |

---

## C.3 Components of the modular monolith

Arrows show permitted dependencies (enforced by `import-linter`, M §3). Every module also depends on `contracts` and may use `observability`; those edges are omitted for readability.

```mermaid
flowchart TB
  classDef entry fill:#6a4c93,color:#ffffff,stroke:#4a3566
  classDef svc fill:#1168bd,color:#ffffff,stroke:#0b4884
  classDef dom fill:#438dd5,color:#ffffff,stroke:#2e6295
  classDef plat fill:#2f6f5e,color:#ffffff,stroke:#1f4b40

  subgraph ENTRY["Entry points"]
    ui["app/ Streamlit pages"]:::entry
    cli["cii.cli Typer commands + worker loop"]:::entry
  end

  appsvc["cii.app_services<br/>Catalogue, Research, Finance, Admin, Evaluation facades"]:::svc

  subgraph DOMAIN["Domain modules"]
    cat["1 cii.catalogue<br/>discovery, identity, eligibility, availability"]:::dom
    sec["2 cii.sec<br/>SEC client, limiter, cache, URL builder"]:::dom
    ing["3 cii.ingestion<br/>fetch, normalize, sectionize, chunk, validate"]:::dom
    reg["4 cii.registry<br/>filings, artifacts, storage, lineage, corpus"]:::dom
    xbrl["5 cii.xbrl<br/>Company Facts projection, fact store, selector"]:::dom
    fin["6 cii.finance<br/>metric catalogue, calculation engine"]:::dom
    ret["7 cii.retrieval<br/>dense, BM25, RRF, sufficiency, citations"]:::dom
    idx["8 cii.indexing<br/>collections, embedding, upsert, manifests"]:::dom
    agt["9 cii.agents<br/>LangGraph state, nodes, tools, prompts"]:::dom
    grd["10 cii.guardrails<br/>input, scope, advice, injection, output"]:::dom
    evl["11 cii.evaluation<br/>datasets, bindings, runners, metrics"]:::dom
    obs["12 cii.observability<br/>tracing facade, redaction, logging"]:::dom
  end

  subgraph PLATFORM["Platform and shared kernel"]
    plat["cii.platform<br/>config, db, object store, model gateway,<br/>vector-store adapter, job queue, clock"]:::plat
    con["cii.contracts<br/>ids, enums, Pydantic models, errors"]:::plat
  end

  ui --> appsvc
  cli --> appsvc
  appsvc --> cat
  appsvc --> reg
  appsvc --> fin
  appsvc --> agt
  appsvc --> evl
  appsvc --> ing
  appsvc --> idx

  agt --> grd
  agt --> ret
  agt --> fin
  agt --> xbrl
  agt --> cat
  agt --> reg
  evl --> agt
  evl --> ret
  evl --> fin
  evl --> reg

  cat --> sec
  cat --> reg
  cat --> xbrl
  cat --> ing
  ing --> sec
  ing --> reg
  xbrl --> sec
  xbrl --> reg
  fin --> xbrl
  fin --> reg
  ret --> idx
  ret --> reg
  ret --> grd
  idx --> reg
  idx --> ing
  evl --> cat

  cat --> plat
  sec --> plat
  ing --> plat
  reg --> plat
  xbrl --> plat
  fin --> plat
  idx --> plat
  ret --> plat
  agt --> plat
  grd --> plat
  evl --> plat
  obs --> plat
  plat --> con
```

| # | Module | Why it exists (one sentence) |
|---|---|---|
| 1 | `catalogue` | Owns *who* is in scope: issuer identity, observations, eligibility decisions and availability tiers. |
| 2 | `sec` | The only code that speaks HTTP to SEC, so compliance (rate, User-Agent, caching, back-off) is enforced in one place. |
| 3 | `ingestion` | Turns SEC documents into normalized text, sections and chunks deterministically and reproducibly. |
| 4 | `registry` | Owns provenance: filings, artifacts, storage locations, corpus manifests and the lineage read model. |
| 5 | `xbrl` | Owns financial facts: projection from Company Facts (later filing-level XBRL), identity, restatement handling and selection. |
| 6 | `finance` | Owns metric definitions and deterministic arithmetic with traces; the LLM's only access to numbers. |
| 7 | `retrieval` | Owns query-time evidence: hybrid search, fusion, filters, sufficiency and citation construction/validation. |
| 8 | `indexing` | Owns the rebuildable Qdrant indexes: collections, embeddings, upserts, manifests, activation and rollback. |
| 9 | `agents` | Owns orchestration only: typed state, graph, tool dispatch and prompts; delegates every deterministic task. |
| 10 | `guardrails` | Owns policy: domain restriction, advice refusal, injection defence, output checks. |
| 11 | `evaluation` | Owns measurement: frozen datasets, bindings, golds, runners, metrics and reports. |
| 12 | `observability` | Owns tracing, structured logging and redaction behind a vendor-neutral facade. |

---

## C.4 Deployment

```mermaid
flowchart LR
  classDef infra fill:#f2f2f2,color:#000000,stroke:#666666
  classDef container fill:#438dd5,color:#ffffff,stroke:#2e6295
  classDef external fill:#8a8a8a,color:#ffffff,stroke:#5e5e5e
  classDef secret fill:#b03a2e,color:#ffffff,stroke:#7b281f

  subgraph VM["Deployment host - D-23 profile H1 Windows 11 + WSL 2 + Docker Desktop, H2 WSL 2 + Docker Engine, or H3 Linux + Docker Engine"]
    direction TB
    subgraph NET["compose network"]
      app["app :8501<br/>streamlit run app/main.py"]:::container
      worker["worker<br/>python -m cii.cli worker run"]:::container
      migrate["migrate - one-shot<br/>python -m cii.cli db migrate"]:::container
    end
    secrets["Secrets mount, read-only: run/secrets<br/>IIT CA bundle, key files"]:::secret
    env["Env file outside the repository<br/>credentials, endpoints"]:::secret
    tmp["Staging volume: var/lib/cii/tmp<br/>download staging, size-capped"]:::infra
    gate["Access gate + TLS termination<br/>passcode gate in app, or reverse proxy - D-22"]:::infra
  end

  users["Browsers - localhost unless TLS and gate"] -->|"HTTPS"| gate
  gate --> app
  secrets --> app
  secrets --> worker
  env --> app
  env --> worker
  tmp --> worker

  worker -->|"443"| sec["SEC EDGAR"]:::external
  app -->|"443, custom CA"| iit["IIT endpoints, institute network or VPN"]:::external
  worker -->|"443, custom CA"| iit
  app -->|"5432 session mode, TLS"| pg["Supabase PostgreSQL"]:::external
  worker -->|"5432 session mode, TLS"| pg
  migrate -->|"5432 direct or session, TLS"| pg
  worker -->|"443 S3 API"| st["Supabase Storage"]:::external
  app -->|"443 S3 API - lineage view"| st
  app -->|"443"| qd["Qdrant Cloud"]:::external
  worker -->|"443"| qd
  app -.->|"443"| lf["Langfuse Cloud - optional"]:::external
  worker -.->|"443"| lf
```

On profiles H1 and H2 all container egress leaves through the Windows host's network stack (Docker Desktop backend, E-36) or the WSL 2 network (NAT or mirrored mode, E-37), so the institute VPN, proxy and firewall of the workstation apply; P-HOST-05/06 measure it from inside a container before M1 (ADR-0016 §9).

### C.4.1 Environments

| Environment | PostgreSQL | Object store | Qdrant | Model endpoints | Tracing | SEC |
|---|---|---|---|---|---|---|
| `dev` (Windows workstation, H1/H2) | `postgres:16` container | local FS volume | Qdrant Cloud dev cluster, or `qdrant/qdrant` container | IIT (if reachable, P-HOST-05) | local sink | real SEC, worker only, dev User-Agent |
| `ci` | `postgres:16` service | local FS (tmp) | `qdrant/qdrant` container | deterministic fake LLM / fake embeddings | local sink | recorded fixture server — **no live SEC calls in CI** |
| `prod` (demo, D-23 profile H1, H2 or H3) | Supabase project | Supabase Storage bucket `cii-prod-artifacts` | Qdrant Cloud cluster | IIT | Langfuse Cloud or local sink (D-16) | real SEC, worker only |

Container image versions, Python packages and the Qdrant/PostgreSQL server versions are recorded in every preflight report and every index manifest.
