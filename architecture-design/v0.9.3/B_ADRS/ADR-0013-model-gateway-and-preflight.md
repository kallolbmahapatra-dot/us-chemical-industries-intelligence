# ADR-0013: IIT Model Gateway, Capability Flags and Integration Preflight

**Status:** Proposed (2026-11-23) · **Relates to:** master prompt §2, traceability rows 1–2 · **Decisions:** D-23, D-30

## Context

The only generative model is the IIT-provided OpenAI-compatible chat-completions endpoint backed by a shared model of at most 8B parameters **[B]**; embeddings come from an IIT OpenAI-compatible embeddings endpoint **[B]**. The master prompt forbids assuming model names, context length, vector dimensions, structured-output support, quota or TLS behaviour. API keys and a CA certificate must be protected. LangChain is to be used "for suitable integrations".

## Decision

1. **Ports** `ChatModel` and `EmbeddingModel` (F §3) are the only way any module calls a model. The default adapter uses the official **OpenAI Python SDK** pointed at `IIT_LLM_BASE_URL` / `IIT_EMBED_BASE_URL` with:
   * an explicit `httpx` client whose SSL context trusts the system/certifi roots **plus** the IIT CA bundle from `IIT_CA_BUNDLE_PATH` (never `verify=False`, never a process-wide `SSL_CERT_FILE` override that would break SEC/Qdrant TLS);
   * `max_retries = 0` in the SDK — CII owns retries, back-off, timeouts and quota accounting;
   * model ID from configuration (`IIT_LLM_MODEL`, `IIT_EMBED_MODEL`), validated against `/models` if that endpoint exists.
   A LangChain `ChatOpenAI` adapter may be provided for interoperability, but the gateway contract is CII's (D-30).
2. **Integration preflight** (`cii preflight run`, M1) measures and records — in `integration_preflight_run` and `reports/preflight/PREFLIGHT_<date>.json` — the checks in `specs/integration_preflight.v1.1.yaml`: TLS chain and expiry, auth behaviour, model listing, basic completion, supported parameters (`temperature`, `top_p`, `seed`, `stop`, `max_tokens`), `response_format` JSON mode, tool calling, streaming, `usage` fields, reasoning-content emission, maximum accepted context (from IIT documentation or a bounded probe), JSON adherence rate, latency distribution, rate-limit headers and 429 behaviour; for embeddings: dimension, normalisation, determinism, maximum batch size, maximum input length and truncation behaviour, latency, and five **canary** embeddings whose hash detects later model changes.
3. **Capability flags** (`runtime_capabilities.json`, generated) drive behaviour: JSON mode on/off, tool calling unused unless proven (the design does not need it), context budget, embedding dimension, batch size, max input tokens, temperature support.
4. **Response sanitation**: strip `<think>…</think>` blocks and ignore `reasoning_content`-style fields before anything is stored, traced or shown; record only a boolean `raw_reasoning_present`.
5. **Quota guard**: every call is recorded in `model_usage_ledger` (endpoint, purpose, request count, tokens/items, latency, status). Daily budgets per purpose come from configuration (set from IIT-communicated quotas when known); a breach raises `LLM_QUOTA_EXCEEDED` and degrades gracefully (UI message; evaluation pauses).
6. **Token accounting**: use `usage` from responses when present; otherwise a deterministic estimate (`ceil(chars / 4)`) flagged as estimated.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| LangChain `ChatOpenAI`/`OpenAIEmbeddings` as the gateway | Hidden retries and tokenizer behaviour (e.g. OpenAI-specific context-length checks) conflict with CII's control of retries, budgets and redaction; acceptable as a secondary adapter. |
| Hard-coding expected capabilities | Explicitly forbidden. |
| Disabling TLS verification for the IIT endpoint | Security violation. |

## Consequences

* Positive: no hidden assumptions; behaviour adapts to measured capabilities; model or endpoint changes are detected (canaries).
* Negative: preflight consumes a small, bounded number of model calls (budgeted ≤ 60 chat calls and ≤ 30 embedding requests).

## Verification

* M1 gate: preflight report complete with every check `passed`, `failed` or `not_supported` (no `unknown`); capability file generated; CA expiry ≥ 30 days or an action recorded.
* Unit tests: SSL context construction never sets `CERT_NONE`; sanitiser removes reasoning blocks; ledger written for every call (including failures).
