# 03 — Tests and commands

## Commands (run for every PR, locally, before push)

Environment: disposable PostgreSQL 17.12 container on `127.0.0.1:54329` (never production).

```bash
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres uv run --locked python -W error -m pytest -W error -q -p no:cacheprovider --no-header -rfEs
```

```bash
uv run --locked ruff check cii app tests tools api_contract
```

```bash
uv run --locked mypy cii
```

```bash
uv run --locked python tools/export_openapi.py --check && uv run --locked python -m cii.api.openapi --check && uv run --locked python -m cii.contracts.export --check && uv lock --check
```

## Full-suite results (0 failed, 0 skipped in every run)

| Head | PR | Passed |
|---|---|---|
| `1e0dda4` | #52 (6.1, 6.4, 6.5) | 6,101 |
| `f93f979` | #53 (6.2) | 6,133 |
| `b1299d2` | #54 (6.3, 6.6) | 6,145 |
| `f243f71` | #55 (6.7, 8.3) | 6,594 |
| `45554d5` | #55 (+ R-13) | 6,596 |
| `f7da81d` | #56 (R-15) | 6,608 |
| `3015486` | #57 (R-16 … R-23) | 6,615 |
| `036d7ce` | #58 (R-24, R-25) | 6,615 |
| `8665463` | #59 (R-26) | 6,615 |

CI (GitHub Actions: unit-tests, postgres-tests on PostgreSQL 16 and 17, security-scans, production-image) passed on every
merged PR head and on each merge commit on `main`. One intermediate head failed CI: the first head of #52 (ruff F401, an
unused test import), fixed by `1e0dda4` before the merge (R-14).

## New tests by area (mandate §8)

| Area | Where | What |
|---|---|---|
| Company coverage (8.1) | `tests/unit/finance/test_truth_table_real_sec.py` | 17 representative issuers × 26 metrics on real SEC data |
| Query types (8.2) | `tests/unit/agents/test_research_agent.py`, `tests/unit/catalogue/test_registrants.py` | single metric, multi-metric, comparison, ratio with negative denominator, debt understatement, risk/evidence questions, industry question, outside company (Apple), mixed (Dow + Tesla), name collision (Eastman Kodak), aliases/tickers (`$AAPL`, `NYSE: X`), not-research-ready issuer |
| Conversations (8.3) | `test_research_agent.py` | follow-up, 5-turn Scenario 5 shape, ten-turn conversation with switches and resets, unknown and foreign `follow_up_of`, separate sessions |
| SEC truth table (8.4) | as above | Decimal values, tags, accessions, periods, edge cases (losses, NCI, Part III 10-K/A, 52/53-week year, September/May year ends) |
| Guardrails (8.5) | `tests/unit/guardrails/test_scope_policy.py`, agent tests | outside-scope refusal with no model call; advice and injection rules keep precedence; mixed question note |
| Answer quality | `test_research_agent.py`, `test_drafts.py`, `tests/unit/retrieval/test_citations.py` | identical drafts, meta-language, support tiers, adversarial unsupported claims |
| Evidence | `tests/unit/agents/test_quotes.py`, agent tests | figure formatting, verbatim quotes, no-support statement |
| UI | `tests/unit/test_ui_answer_audit.py`, `tests/unit/test_ui_format.py` | availability-check wording, exact inputs |

## Local real-data acceptance harness

A local stack (real SEC Company Facts and 10-K text for Dow, Eastman, LyondellBasell, Celanese and Westlake, BM25 plus hash
embeddings, a scripted model) runs the same browser driver as the live tests (`drive_live.js`). It was run on `ebfc857`,
`f243f71`, `45554d5` and `f7da81d`; results are in `05_ACCEPTANCE_RESULTS.md`. It checks pipeline behaviour, not model quality; model
quality is checked live (`06_PRODUCTION_MODEL_VALIDATION.md`).
