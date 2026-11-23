# IIT Track B Requirements Traceability

| Requirement | CII design response | Evidence artifact | Gate |
|---|---|---|---|
| Hosted OpenAI-compatible chat endpoint backed by shared <=8B instruct model | IIT endpoint adapter; model ID/config pinned; no direct model weights/logits | endpoint contract test, config, trace metadata | M1 |
| Hosted embeddings endpoint | IIT embeddings adapter; dimensions and normalization validated | embedding smoke test and index manifest | M1 |
| Written specification before coding | Project specification and ADRs | docs/PROJECT_SPECIFICATION.md | M0 |
| 60–100 realistic evaluation queries | Frozen 80-query v0.2.0 set | evaluation/evaluation_dataset.json | M0 |
| Three prompting strategies | Baseline protocol comparing three controlled prompt strategies | reports/BASELINE_PROTOCOL.md | M6 |
| 500–2,000 source documents (if rubric requirement applies) | Multi-year unique filing corpus; actual unique-source count | source manifest and corpus report | M5 |
| Chunking experiments | At least three chunking configurations | retrieval experiment report | M6 |
| Hybrid BM25 + dense retrieval | Dense + BM25 + RRF; reranking feasibility tested | retrieval metrics | M6 |
| Recall@k separate from answer quality | Recall@5/10 and end-to-end metrics | evaluation report | M6 |
| Multi-agent/tool layer with >=3 tools | LangGraph planner/executor/critic and typed tools | graph tests and traces | M8 |
| Persistent state and error handling | bounded retries, timeouts, loop detection, malformed-output handling | resilience test suite | M8 |
| Observability | Langfuse or approved alternative, redacted traces | trace dashboard/export | M9 |
| Streamlit or React frontend | Streamlit searchable multi-select issuer catalogue | demo | M9 |
| Containerization, rate limiting, caching | Docker, SEC request limiter, API caching | deployment checklist | M9 |
| Responsible AI | scope gate, investment advice refusal, injection defense, abstention | safety evaluation results | M8 |
| Technical report and demo | 12-page report and 10-minute demo | final submission package | M10 |

**Important:** The 500-document target is retained as a project target from the supplied capstone context; verify the exact rubric wording with the mentor. Never count chunks as documents.
