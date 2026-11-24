# IIT BGE and Qdrant BM25 — Reconciliation Status

**Status:** Superseded by the current owner-directed ADR and AMB-08 decision register  
**Date:** 2026-11-25

The owner has selected IIT BAAI bge-small-en-v1.5 as the dense embedding provider. The application obtains and validates document/query vectors; Qdrant stores and retrieves those vectors. Qdrant full-text BM25 over lexical_text is the lexical retrieval mechanism, and RRF remains the initial hybrid fusion strategy subject to evaluation.

Use these current documents:
- [ADR-0004 — IIT Inference and Qdrant Retrieval](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/blob/docs%2Fiit-inference-authoritative-cleanup-20261125/docs/decisions/ADR-0004-iit-inference-and-qdrant-retrieval.md)
- [Qdrant Collection Specification v2.0.0](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/blob/docs%2Fiit-inference-authoritative-cleanup-20261125/docs/infrastructure/qdrant-collection-spec.v2.0.0.md)
- [AMB-08 Current Decision Register](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/blob/docs%2Fiit-inference-cleanup-amb08-20261125/docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CURRENT_DECISION_REGISTER.md)

D06 remains open for tokenizer/checkpoint pinning, serialization, accepted budget, table handling, physical layout, completeness/readiness, overflow handling and score aggregation. The owner-directed investigation is multivector/MaxSim first, minimum splitting and explicit reason-coded over-limit handling. These are not final layout approval.

No live IIT/Qdrant request, embedding generation, collection creation, upsert, canary, migration or deployment is authorized by this status note. The previous detailed report is recoverable from Git history but is no longer current implementation guidance.
