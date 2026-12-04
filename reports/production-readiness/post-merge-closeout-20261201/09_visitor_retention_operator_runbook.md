# 09. Visitor-history retention: operator runbook and production preflight

**Status:** the implementation at `main` `3b8d7f4c` is unchanged from PR #42. The CLI execution path was validated
end to end on disposable PostgreSQL 17.12 over `verify-full` TLS (22/22 checks). **No production preview or apply
has been authorized or run.** No worker, scheduler or job was created.

This complements `docs/deployment/DATA_RETENTION_AND_LOGGING.md` §5 (merged in #46), which remains the policy and
prerequisites record.

## 1. Implementation facts (re-read at `3b8d7f4c`)

- **Entry point:** `python -m cii.cli.retention [--apply --confirm "<phrase>"] [--batch-size N]`. Default `100`;
  allowed range 1–1000.
- **Phrase:** `DELETE VISITOR HISTORY OLDER THAN 3 DAYS`. The match is exact and case-sensitive; checked before
  anything connects.
- **Scope:** `user_ref LIKE 'anon:%'` sessions with `last_active_at <= cutoff`, where `cutoff = clock.now() − 3 days`
  and `clock` is the **operator machine's clock**. A session is retained whole if any of its runs:
  - is not `ui` origin;
  - is `running`;
  - was created or completed after the cutoff;
  - is protected by the 0019 function (evaluation-linked, `evaluation_result`-referenced or
    `model_usage_ledger`-referenced).

  Runs with no session are never deleted.
- **Preview:** SELECTs only, in a `READ ONLY` transaction. Prints `counts` and `retained_sessions`.
- **Apply:** works in batches. Each batch locks sessions (`FOR UPDATE SKIP LOCKED`), re-checks them, locks the runs,
  re-checks again, deletes runs and then sessions, and writes one `cii.ingestion_event` audit event (stage `gc`,
  details `rule: visitor_history`, `scope: batch`), all in **one transaction**. A run summary event follows. CLI runs
  have `job_id` NULL; a run is identified by its `cutoff`.
- **The worker path is untouched.** A worker job deletes only when JSON `dry_run` is `false`. The sealed contract
  default and the dead `_drain_jobs` path are unchanged (F-15). Production `cii.ingestion_job` has **0 rows**
  (VERIFIED read-only 22:38:56Z), so no queued `retention_gc` job exists.

## 2. Operator runbook

| # | Item | Requirement |
|---|---|---|
| 1 | Database role | `cii_worker` only. `cii_app` fails closed (no EXECUTE on the 0019 function; rehearsed, server log `permission denied for function`). Never `cii_migrator`: as table owner it would bypass RLS |
| 2 | Connection | `CII_DATABASE_URL=postgresql://cii_worker:<password>@<session-pooler-host>:5432/postgres`. Use the session pooler or a direct connection, not the transaction pooler. Read the password from the secret manager into the environment; never type it into a shared shell history |
| 3 | TLS / CA | `CII_DATABASE_SSL_ROOT_CERT=<path to the Supabase CA file>`. TLS is always `verify-full`. The CLI does not read `*_PEM` variables. Rehearsed: a wrong CA is refused before any query (`tlsv1 alert unknown ca`) |
| 4 | NTP | **Mandatory.** The cutoff comes from the operator machine's clock, so a clock running fast deletes sessions inactive for less than 3 days. Before apply, compare the host clock with the database (`SELECT now()` through the same connection, or the read-only endpoint) and **abort if the skew is over 60 s**. The rehearsal measured skew under 5 s |
| 5 | Network | Outbound TCP 5432 to the Supabase pooler host (ap-southeast-1); nothing else. No SEC, IIT or Qdrant traffic: the CLI builds the application but makes no provider call |
| 6 | Other env | `CII_SEC_USER_AGENT_ORG` and `CII_SEC_USER_AGENT_EMAIL` are required by settings, or the CLI exits 2 (`ConfigurationError`). No other `CII_*` variable is needed. Start from a clean environment |
| 7 | Code | A checkout of the **approved** commit (`main` `3b8d7f4c` or later approved), `uv sync --locked`, Python 3.12 (as CI) |
| 8 | Preview | `uv run --locked python -m cii.cli.retention`. Exit 0, JSON on stdout |
| 9 | Expected output | `{"batches": 0, "counts": {"answer_evidence": n, "chat_session": n, "query_run": n, "query_step": n}, "cutoff": "...", "dry_run": true, "pending_sessions": 0, "retained_sessions": n, "started_at": "..."}` |
| 10 | Review and approval | Save the preview JSON. The owner reviews `counts` and `retained_sessions` against production totals (today: `chat_session` 98, `query_run` 128, `query_step` 904, `answer_evidence` 939). Counts must be ≤ totals, and `retained_sessions` explains the history kept. The owner approves the apply **explicitly**, naming the preview's `cutoff`. The apply must start within 1 hour of the reviewed preview |
| 11 | Apply confirmation | `uv run --locked python -m cii.cli.retention --apply --confirm "DELETE VISITOR HISTORY OLDER THAN 3 DAYS"`. Exit 0 |
| 12 | Audit verification | Read-only: `SELECT details->>'scope', count(*) FROM cii.ingestion_event WHERE stage='gc' AND details->>'rule'='visitor_history' AND (details->>'cutoff')::timestamptz = '<cutoff from the report>'::timestamptz GROUP BY 1`. Compare as timestamps: the report prints the cutoff with a space separator (`str(datetime)`), while the event stores ISO 8601 with `T`. Expect `batch` = the report's `batches` and `run` = 1. Deleted counts must equal the preview, unless visitors became active in between, which can only lower them. `pending_sessions` should be 0 |
| 13 | Failure recovery | Exit 1 with `Retention operation failed: <Type>` (the type only). Committed batches stay deleted, each with its audit event; there is no summary event. **A rerun is safe** and continues with what is still eligible (rehearsed idempotent). Exit 2 means nothing connected. If the failure is a connection or TLS error, fix the environment and re-run the preview first. Never edit rows by hand |

## 3. Production preflight checklist

- [ ] Revision-0018 backup exported and **restore-verified** (05, 06). The backup retention decision is recorded (ADR-0020).
- [ ] Migration 0019 applied with approval (07). Post-checks returned the expected values.
- [ ] `main` deployed (08). Recommended, not strictly required: the old build is safe alongside apply (08 §1).
- [ ] Operator environment exists and is approved. Items 1–7 hold, including the clock-skew check.
- [ ] `cii.ingestion_job` still has no queued `retention_gc` rows (read-only count).
- [ ] Production preview run and its JSON saved. **Owner approval of the preview** (separate gate).
- [ ] First apply approved naming the cutoff (separate gate). Audit verification per item 12.
- [ ] Visitor advisory wording updated only after the mechanism and backup retention are verified (ADR-0020 precondition 4).
- [ ] Recurring retention stays **off**. No worker, cron or keep-awake. A $0-compliant scheduler is a separate decision.

## 4. CLI rehearsal (VERIFIED, disposable PostgreSQL 17.12, TLS verify-full)

`scripts/rehearse_retention_cli_pg17.py` → `evidence/rehearsals/rehearsal_retention_cli_pg17.json`. Synthetic rows
are dated relative to the real clock. The real CLI process, with a clean environment, connected as `cii_worker`
through `localhost` with a throwaway CA.

| Check | Result |
|---|---|
| 0019 applied with the production payload | pass |
| host and DB clock skew < 5 s | pass |
| refusals, all exit 2: `--apply` without `--confirm`; wrong-case phrase; `--confirm` without `--apply`; `--batch-size 0`; `--batch-size 1001` | 5 × pass |
| untrusted CA refused (exit 1; server log `tlsv1 alert unknown ca`) | pass |
| `cii_app` fails closed (exit 1; server log `permission denied for function visitor_retention_session_protected`) | pass |
| preview exit 0: 3 sessions (one with no runs), 2 runs, 2 steps, 2 evidence; 2 retained (eval-linked, running); 0 pending | pass |
| preview wrote nothing (all 46 table checksums unchanged; no audit event) | pass |
| without 0019, the preview fails closed (exit 1; server log `function … does not exist`) | pass |
| apply exit 0: counts equal the preview, 1 batch, 0 pending | pass |
| only the 3 eligible sessions and their 2 runs were deleted; recent, eval-linked, running and `user:` sessions and runs kept | 2 × pass |
| audit: 1 `batch` event and 1 `run` summary in `cii.ingestion_event` | pass |
| rerun: nothing more deleted, 0 batches, 2 still retained | pass |

The CLI prints only `StorageError` for TLS, privilege and missing-function failures alike, by design: no detail
leaks. Diagnose with the database log or a read-only check, not with the CLI message.
