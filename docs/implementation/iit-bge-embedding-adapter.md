# IIT BGE Embedding Adapter

**Status:** Implemented offline adapter candidate; automated CI and live endpoint compatibility remain unverified  
**Provider:** IIT BAAI bge-small-en-v1.5  
**Endpoint:** `https://103.42.50.41:1035/v1/embeddings`  
**Model dimensions:** 384  
**Documented service limits:** 16 texts per request; 512 model tokens per input

## Responsibility split

- IIT generates dense embeddings.
- CII validates response schema, model identity, vector count/order, numeric values, finite values and vector dimensions.
- CII passes validated vectors to the Qdrant adapter/indexing layer.
- Qdrant stores and retrieves the supplied vectors. Qdrant does not perform dense inference.
- Qdrant full-text BM25 over `lexical_text` remains the lexical retrieval path.

## Wire contract expected by this adapter

The adapter currently expects an OpenAI-compatible request:

```json
{"model":"BAAI/bge-small-en-v1.5","input":["preprocessed text"]}
```

and a response containing the requested `model` plus `data` items with `index` and `embedding` fields. Results are reordered by the explicit index to preserve request order. A missing, duplicate, out-of-range or malformed item fails closed.

**Important:** this wire-level schema is an implementation assumption based on the documented embeddings operation and owner-confirmed service compatibility. It has not been confirmed by a live port-1035 call in this work. The opt-in owner-run check below is the validation gate.

## Input contract and D06 boundary

The adapter accepts final, already-preprocessed strings. It does not add a query/document prefix, tokenize, truncate, split canonical chunks, or decide dense-unit boundaries. Apply the owner-confirmed BGE preprocessing exactly once upstream.

The provider documents a 512-model-token input limit. Until D06 pins the tokenizer/checkpoint and exact serializer, this adapter does not claim client-side token counting. The service's rejection is surfaced as a non-retryable embedding failure; no truncation is attempted.

Batch size is enforced at 1–16. Response dimensions are enforced at 384. Vectors are not renormalized by the adapter; it preserves the service-returned numeric values after finite-value validation.

## Security and failure behaviour

- TLS verification is mandatory: system roots plus the configured IIT CA bundle.
- No ambient proxy settings; redirects disabled.
- API key is sent as a bearer header and excluded from repr/log output.
- Responses are identity-encoded and bounded to 2 MiB.
- SDK/client retries are not automatic; retryability is surfaced in the CII error.
- Upstream response bodies, request headers and credentials are not exposed in errors or logs.
- 429 and 5xx are retryable; authentication, invalid request, malformed response and dimension errors are not.
- A model/dimension mismatch between IIT and Qdrant configuration prevents adapter construction.

## Configuration

```dotenv
CII_IIT_EMBEDDING_BASE_URL=https://103.42.50.41:1035/v1
CII_IIT_EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
CII_IIT_EMBEDDING_DIMENSIONS=384
CII_IIT_EMBEDDING_TIMEOUT_SECONDS=30
CII_IIT_API_KEY=
CII_IIT_CA_BUNDLE_PATH=
CII_QDRANT_DENSE_MODEL=BAAI/bge-small-en-v1.5
CII_QDRANT_DENSE_DIMENSIONS=384
```

The chat service retains its separate port-1034 base URL and Qwen/Qwen3-8B model. The API key and CA bundle settings are shared by the two IIT services per the owner-provided service setup; keep both local and never commit credentials or certificates.

## Offline tests and opt-in live check

Unit tests use `httpx.MockTransport`; they do not contact IIT.

To perform one owner-authorized synthetic embedding call from the owner's machine:

```bash
uv run python -m cii.live_checks iit-embeddings --allow-iit-embedding-quota
```

The command sends one synthetic sentence, reports only model match, dimensions, count and latency, and never prints vector values. It is deliberately excluded from the default `all` read-only checks because it performs a POST and may use service quota. This work did not run it.

## D06 and indexing integration still outstanding

The adapter does not implement the D06 dense-unit planner, tokenizer pin, serializer, table/header handling, overflow/readiness policy, Qdrant physical layout, MaxSim query, canonical-chunk roll-up, RRF or index-generation manifest. Those remain separate approved contracts and implementation tasks. This adapter alone does not authorize embedding a corpus, creating a collection, writing vectors, running a canary or deploying.
