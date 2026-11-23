# B — Architecture Decision Records

Numbering continues the baseline (`../../docs/decisions/ADR-0001…0003`). Baseline ADRs are not modified; new ADRs state whether they implement, refine or depend on them. All new ADRs are **Proposed** until the owner approves them in `../Q_ARCHITECTURE_APPROVAL_CHECKLIST.md`. Package 0.9.1 amended ADR-0008 (archive-CIK resolution), ADR-0012 (held-out discipline and freezes), ADR-0015 (365-date window, Rule 12b-25 validation) and ADR-0016 (host profiles); package 0.9.2 amended ADR-0008 and ADR-0015; package 0.9.3 amended ADR-0005 (role `cii_eval`), ADR-0008 (C-07), ADR-0012 (C-08 database-enforced freeze) and ADR-0015 (C-05, C-06). Each amended ADR says so in its status line.

| ADR | Title | Master prompt topic | Relation to baseline | Owner decisions |
|---|---|---|---|---|
| ADR-0001 | US chemical issuer scope (baseline, Accepted) | §1 | — | — |
| ADR-0002 | Source and storage registry (baseline, Proposed) | §5 | implemented by 0005, 0008 | — |
| ADR-0003 | Dynamic issuer catalogue (baseline, Accepted) | §4 | implemented by 0006, 0007 | — |
| [ADR-0004](ADR-0004-modular-monolith.md) | Modular monolith, two processes, DB-backed job queue | Modular monolith vs microservices | refines Target Architecture component 2 | D-01, D-33 |
| [ADR-0005](ADR-0005-database-and-object-storage.md) | PostgreSQL for metadata/state; content-addressed object storage | Database and object storage | implements ADR-0002 | D-14, D-29, D-34 |
| [ADR-0006](ADR-0006-sec-discovery-strategy.md) | Bulk submissions ZIP census + submissions API refresh | SEC discovery strategy | implements ADR-0003 | D-06, D-32 |
| [ADR-0007](ADR-0007-issuer-eligibility.md) | SIC default → business category → classification + adjudication | Issuer eligibility | refines ADR-0001 rules; new rules file proposed | D-02…D-08, D-31 |
| [ADR-0008](ADR-0008-source-registry-and-lineage.md) | Source registry and end-to-end lineage; archive CIK verified from header evidence | Source registry and lineage | implements ADR-0002; corrects draft data model | D-29 |
| [ADR-0009](ADR-0009-xbrl-facts-and-calculation-engine.md) | Company Facts projection + deterministic calculation engine | XBRL and financial facts | new | D-19, D-20, D-21, D-36 |
| [ADR-0010](ADR-0010-rag-and-qdrant.md) | Section-aware chunks, dense + BM25, client-side RRF on Qdrant | RAG and Qdrant | new | D-17, D-18 |
| [ADR-0011](ADR-0011-agent-orchestration.md) | Bounded LangGraph Planner → Executor → Synthesizer → Critic | Agent orchestration | new | D-27, D-28, D-35, D-37 |
| [ADR-0012](ADR-0012-evaluation-and-observability.md) | Evaluation before agents; frozen inputs; dev-only selection and freezes; tracing facade | Evaluation and observability | implements Baseline Protocol | D-16, D-24, D-25, D-26 |
| [ADR-0013](ADR-0013-model-gateway-and-preflight.md) | IIT model gateway, capability flags, preflight | (cross-cutting: §2 constraints) | new | D-23, D-30 |
| [ADR-0014](ADR-0014-sec-access-compliance.md) | Single SEC egress, rate limit, caching, back-off | (cross-cutting: §6 access rules) | implements Spec §7.3 | D-32 |
| [ADR-0015](ADR-0015-availability-tiering.md) | Availability tiers by expected-report coverage; Rule 0-3 / Rule 12b-25 deadline arithmetic | (§6 availability) | refines Spec §5 | D-09, D-10, D-13 |
| [ADR-0016](ADR-0016-deployment-topology.md) | Docker Compose on one host + managed services; host profiles H1–H3 | (§2 Docker) | new | D-14, D-15, D-16, D-22, D-23 |
