# ADR-0004 — IIT Inference Decision Record

**Status:** Superseded by the current ADR-0004 on the owner-directed cleanup branch  
**Date:** 2026-11-25

The authoritative decision is now maintained in [ADR-0004 — IIT Inference and Qdrant Retrieval](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/blob/docs%2Fiit-inference-authoritative-cleanup-20261125/docs/decisions/ADR-0004-iit-inference-and-qdrant-retrieval.md).

The owner-selected architecture is:
- IIT Qwen/Qwen3-8B for chat inference, port 1034.
- IIT BAAI bge-small-en-v1.5 for dense embeddings, port 1035.
- Application-side embedding request/response validation.
- Qdrant for vector storage/search and full-text BM25 over lexical_text.
- RRF as the initial hybrid fusion method, subject to evaluation.

D06 detailed dense-unit planning and physical layout remain open. This note is retained only as a navigation stub; it is not a second decision authority. No live provider or database operation is authorized.
