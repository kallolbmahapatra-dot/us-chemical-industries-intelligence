# Chemical Industries Intelligence (CII) — US Scope

CII is a research and financial-analysis assistant for publicly reporting US chemical-industry issuers discoverable through SEC EDGAR. It does not provide buy/sell/hold recommendations, share-price targets, portfolio construction or personalized investment advice.

## Capstone overview (IIT Kharagpur, Track B)

| | |
|---|---|
| **Live application** | https://cii-web.onrender.com. It runs on Render Free, so the first visit after an idle period takes about a minute. |
| **Trace dashboard** | https://cii-web.onrender.com/traces. Ask a question first, then open the dashboard, or use "Open its trace" under the answer. |
| **Submission files** | [`capstone/submission/`](capstone/submission/): start with the [submission guide](capstone/submission/submission_guide.md). The folder also holds the technical report, model card, reproducibility guide, non-technical overview, the [demonstration video](capstone/submission/demo/cii_capstone_demo.mp4) with its script and evidence, links and completion evidence. |

### The problem

Researching a US chemical company is slow. An analyst reads long 10-K filings, pulls figures from XBRL financial data, checks units and periods, computes ratios and keeps track of where every number came from. CII answers such questions in plain English. It cites every factual sentence to a filing passage on sec.gov or to a deterministic calculation, says plainly what is missing, and shows how each answer was produced.

**Intended users:** students, analysts and researchers who want source-cited facts about public US chemical companies:
* business descriptions;
* risk and regulatory disclosures;
* reported financials;
* comparisons across companies.

CII supports human-reviewed research. It does not give investment, legal or accounting advice (see the [model card](capstone/submission/model_card.md)).

### How an answer is produced (multi-agent workflow)

A bounded LangGraph state graph, `cii/agents`, runs these nodes. Each node can end the run early, so they are conditional steps rather than a fixed pipeline.

1. **Ingress** validates and normalizes the question and enforces the session's hourly question limit.
2. **Policy gate** applies deterministic rules first. It refuses investment advice, prompt injection, secret requests, out-of-domain topics and companies outside coverage before any model call. Only when the rules are inconclusive does it ask the model to classify the question.
3. **Planner** builds a tool plan of at most six steps. It uses a deterministic fast path for metric and comparison questions; otherwise the model (Qwen3-8B) writes the plan and it is validated.
4. **Executor** runs the tools:
   * catalogue and filing-registry lookups;
   * `hybrid_retrieve` for filing passages;
   * `calculate_metric` / `compare_metrics` for financial figures.
5. **Synthesizer** asks the model to draft an answer from labelled evidence only (`[E1]`, `[E2]` …).
6. **Critic** validates every sentence:
   * citation support, figures, periods and quotations;
   * advice, legal language and secrets (output guard);
   * out-of-scope companies.

   It may send the draft back once for repair, and it removes what cannot be verified.
7. **Finalize** assembles the answer, the single grouped availability notice, the sources and the calculation details, and records the run.

**SEC filing evidence.** SEC EDGAR is the only data source. Ingestion takes the latest 10-K of each research-ready issuer through these steps:
1. fetch under the SEC fair-access limits: declared User-Agent, 5 requests/s;
2. normalize and section the document;
3. chunk it;
4. embed it with `BAAI/bge-small-en-v1.5`;
5. index it in Qdrant.

Retrieval is hybrid: dense vectors plus BM25, fused by reciprocal rank. It is filtered to the issuers in scope. Before any passage reaches the model, the evidence sanitizer neutralizes injection attempts.

**Structured financial metrics.** XBRL **Company Facts** from SEC feed a deterministic `Decimal` engine (`cii/finance`) with an approved metric catalogue. The engine refuses to:
* mix periods;
* mix units or currencies;
* resolve conflicting values;
* substitute concepts.

It reports "not available" with the reason instead. Every calculation keeps a full trace of its filed inputs.

**Validation.** Figures always come from the engine, never from the model. The critic also checks:
* that each cited passage supports its sentence;
* that every quotation occurs verbatim in a cited passage;
* that each figure matches its calculation.

Unsupported sentences are removed or shown as unverified. Model-written interpretation is labelled as such. If nothing survives, CII abstains and says what is missing.

### Daily SEC monitoring (manual runs and one scheduled full sync demonstrated; recurring reliability not established)

**Status (4 December 2026, release closeout):**
* **Implemented and tested:** 48 offline scenario tests (the 24 required scenarios plus the cases of three independent reviews), 4 PostgreSQL lock tests, 15 workflow checks and 7 tests for the secrets helper.
* **Configured:** the owner created the GitHub environment `production-monitor` with its 13 secrets; every run since passed the workflow's secrets check.
* **Demonstrated (manual runs):** after the first full attempt exposed two defects (PRs #76 and #77 fixed them), a dry run, a 3-issuer run and a full run over all 107 issuers eligible at its start succeeded on `d9add90`. `main` has since gained PR #78 (faster Company Facts projection, merged later), first exercised in production by run #9 below (1 issuer, Company Facts reprojection), which succeeded. Run list: "Project status — release closeout" below.
* **Scheduled runs (update, 5 December):** the first scheduled full sync ran on 5 December. Run 47497677445 was created at 08:09 UTC, 7 h 40 min after the 00:30 UTC slot. It checked 106 of 106 issuers in 96.8 min (52 s each; PR #78 included) and released its lock `succeeded`; every write was in the declared write set. Before it, GitHub created no on-time run for the 4 December slot. Its only `schedule` run that day (47344067866, 13:28 UTC) skipped because the day's full run was already done. Punctuality at 06:00 IST is not met, and one scheduled sync does not establish recurring reliability ([`SCHEDULE_CHECK_20261205.md`](docs/verification/daily_monitor_activation_20261204/SCHEDULE_CHECK_20261205.md)).
* **Scheduling ownership (owner action):** both scheduled runs acted as the owner's account (`actor` and `triggering_actor`). So the earlier concern that scheduled runs were tied to the automation's commit identity (GitHub account `claude`, which wrote the cron line) does not hold for the identity the runs act as. On 5 December at 13:06 UTC, at the owner's request, the workflow was disabled and re-enabled through the API from the owner's account, so notifications for scheduled runs are expected to go to the owner (per GitHub's documentation; not yet observed). The cron line was then re-committed from the owner's account (`d2fcf2c`, same schedule written `30 0 * * 0-6`), so no part of the schedule's registration rests on the `claude` identity. Neither step can make GitHub start scheduled runs on time.
* **Not exercised in production:** ingestion and indexing of a new 10-K by the monitor (no new latest 10-K appeared); these paths are covered by the offline tests.

A GitHub Actions workflow ([`.github/workflows/daily-sec-monitor.yml`](.github/workflows/daily-sec-monitor.yml)) is scheduled to run `python -m cii.cli.daily_monitor` every day at **00:30 UTC (06:00 Asia/Kolkata)**, and can be started manually:

```text
lock (one run at a time) → SEC check per issuer → change detection → conditional processing → validation → report
```

* **Monitoring is daily; processing is conditional.** An unchanged issuer only gets its availability check recorded.
  * A new latest 10-K is ingested, indexed into the serving index and then checked for searchability.
  * A Company Facts snapshot that has not delivered facts yet is projected through the existing validation; an already projected one is not reloaded.
  * New 10-Qs, 8-Ks and amendments are detected and reported but not ingested; the corpus rule is unchanged.
* **No false success.** A failed SEC check records no successful run, so the overdue notice stays. After the downstream jobs, the stored state decides: a latest 10-K that should be ingested or indexed and is not makes the day `partial`. A failed index build, or an ingest that failed because SEC or the document was temporarily unavailable, is retried once a day; any other failed ingest waits for an operator. Each run ends `succeeded`, `partial`, `failed`, `skipped` or `refused`, and anything other than success fails the workflow visibly.
* **Reliability:**
  * one never-due lock row per run, leased by id, stops concurrent runs (any date, forced or not) and never touches other jobs;
  * a day is done only when a full run succeeded; a failed, partial or interrupted day is rerun;
  * the monitor runs only its own jobs; idempotency keys on every downstream job.
* **Security:**
  * triggers are only the schedule and manual dispatch, with no pull-request trigger;
  * the token is read-only;
  * the job runs only on `main` (`if: github.ref == 'refs/heads/main'`); secrets sit in the environment `production-monitor` and reach only the two steps that use them (restricting that environment's deployment branches to `main` is an owner setting that this project's automation cannot read);
  * the database role is `cii_worker`;
  * nothing destructive is automated: no restore, rollback, migration or index rebuild, and no deletion beyond the pipeline's replace-in-place of a filing's header filers and a chunk's dense units.

Operations documents: [daily monitoring](docs/operations/daily_sec_monitoring.md), [conditional processing](docs/operations/conditional_filing_processing.md), [failure recovery](docs/operations/sec_refresh_failure_recovery.md), [scheduler and security](docs/operations/scheduler_and_security.md).

### Run it

```bash
uv sync --locked --extra dev --extra tokenizer --extra ui --python 3.12
uv run streamlit run app/main.py
```

This starts the UI in mock mode with synthetic data.

To run the **real backend** (graph, guardrails, engine) over synthetic offline providers, with no credentials needed:

```bash
uv run python tools/dev_synthetic_backend.py --host 127.0.0.1 --port 8000
```

Then, in a second terminal:

```bash
CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000 uv run streamlit run app/main.py
```

Open http://localhost:8501, accept the advisory, ask a question, then open **Trace dashboard** in the sidebar under System.

Production needs provider credentials: IIT chat and embedding keys, Qdrant, Supabase Postgres and Storage, and an SEC User-Agent contact. Every variable is listed in [`.env.example`](.env.example) with a safe placeholder. The fixtures under `tests/fixtures` are **synthetic** (CIKs `00099900xx`, invented names and figures); `tests/fixtures/sec/real` and `…/truth` hold a few real SEC responses used for parsing tests.

### Test it

```bash
uv run --locked ruff check cii app tests tools api_contract
```

```bash
uv run --locked python -m mypy cii
```

```bash
uv run --locked python -W error -m pytest -W error
```

```bash
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres uv run --locked python -W error -m pytest -W error
```

The last command adds the disposable-PostgreSQL integration tests.

The adversarial Responsible-AI suite has twelve required attacks plus supplementary cases:

```bash
uv run --locked pytest tests/integration_app/test_adversarial_capstone.py
```

The daily SEC monitor's scenarios run offline against a scripted SEC server (and its lock also against PostgreSQL):

```bash
uv run --locked pytest tests/integration_app/test_daily_monitor.py tests/unit/deploy/test_daily_monitor_workflow.py tests/unit/deploy/test_setup_production_monitor_env.py tests/integration/test_daily_monitor_lock_pg.py
```

The full guide is in [`capstone/submission/reproducibility.md`](capstone/submission/reproducibility.md).

### Trace dashboard

Each research run is stored as a trace in `query_run`, `query_step` and `answer_evidence`. The dashboard shows:
* the graph nodes executed, as a timeline and span table (the run is the parent span; each node is a child);
* the tool calls and their status;
* the evidence, with SEC links and citation checks;
* the critic verdict and findings;
* warnings;
* token usage by stage;
* prompt versions;
* the recorded answer.

A visitor sees their own traces in full. The "All visitors" tab shows only anonymous counts and timings: no question, answer, company, run id or session of anyone else.

### Known limitations

* **Freshness:** every eligible issuer was checked successfully on 5 December 2026 (scheduled monitor run 47497677445; before that on 4 December, run 47299479987). A check older than 48 hours brings back the overdue notice, so freshness depends on the daily runs continuing. One scheduled full sync has run so far, and it started hours late (see above). A manual refresh is also prepared: [runbook](docs/runbooks/AVAILABILITY_ONLY_REFRESH.md).
* **Corpus:** only the latest 10-K per issuer is indexed for passages.
* **Language and region:** English only; US SEC registrants only.
* **Latency:** 20–45 s per answer.

The model card has more: [capstone/submission/model_card.md](capstone/submission/model_card.md).

## Project status — release closeout (4 December 2026, 11:33 UTC)

This section is current. The dated sections under "Status history" below are kept for the record.

| Item | Status |
|---|---|
| Repository | Public. Secret scanning and push protection **enabled** (checked 07:51 UTC). `main` has no branch protection. |
| Code on `main` | `b71d938`, the merge of PR #78 (10:02 UTC): the Company Facts projection resolves its accessions in one registry read instead of one read per accession (performance only; its tests show the same decisions, fact ids and values). Before it, `d9add90` added the daily monitor's two fixes: PR #76 (batched filing upsert) and PR #77 (a cancel or timeout reaches the monitor, which then releases its lock and writes its report). CI 5/5 on `b71d938` (run 47312205851): 6,821 tests passed on PostgreSQL 16 and on 17 (6,816 on `d9add90`). Runs #2–#8 used `d9add90`; run #9 (below) was the first on `b71d938` and succeeded. |
| Live application | Render `cii-web`, deploy `dep-dc8uamjrjlhs739cil00` = `59e2b23`, unchanged. The monitor fixes run from `main` in GitHub Actions and need no web redeploy. |
| Daily SEC monitor | **Demonstrated on manual runs, and one scheduled full sync on 5 December (run 47497677445, created 7 h 40 min after its slot); recurring reliability not established.** Runs below and in [`REMEDIATION_AND_VALIDATION.md`](docs/verification/daily_monitor_activation_20261204/REMEDIATION_AND_VALIDATION.md). |
| Data freshness | **Current.** Every eligible issuer has a successful check from 5 December, 08:10–09:42 UTC (read-only snapshot at 13:02 UTC on 5 December: 0 of 106 overdue). The 48-hour notice returns for any issuer not checked again within 48 hours, so freshness depends on the daily runs continuing. |
| Eligible issuers | **106** research-eligible and SEC-active (97 A, 8 B, 1 C); 105 have their latest 10-K indexed. 108 until 4 December: at 06:58 UTC the approved rule classified Magnera Corp as deregistered after two Form 15-15D filings (owner review), and during run #7 (10:02 UTC) Luxfer Holdings PLC after its Form 25-NSE delisting and Form 15-12G (a genuine deregistration). |
| Technical report | `capstone/submission/technical_report.pdf`: 12 A4 pages, rebuilt in final mode for this closeout. Hashes: [`release_manifest.md`](capstone/submission/release_manifest.md). |

Daily monitor runs (workflow `daily-sec-monitor.yml`; runs #2–#9 were started manually with `workflow_dispatch`; #10 and #11 were created by GitHub's schedule):

| Run | GitHub run id | Code | Inputs | Result |
|---|---|---|---|---|
| #2 | 47277273210 | `4aeabc6` | dry run | succeeded |
| #3 | 47277641940 | `4aeabc6` | 1 issuer, no downstream | succeeded |
| #4 | 47280044395 | `4aeabc6` | full | **cancelled** after 81 min: 20 of 108 issuers checked at 234 s each; the cancel left the lock held for an hour (fixed by PRs #76 and #77) |
| #5 | 47292946317 | `d9add90` | dry run | succeeded |
| #6 | 47299476968 | `d9add90` | 3 issuers, no downstream | succeeded; 68 s per issuer; recovered run #4's expired lock |
| #7 | 47299479987 | `d9add90` | full (all issuers, downstream on) | **succeeded**: 107 of 107 issuers checked in 2 h 35 min (83 s each); 15 issuers with new filings but no new latest 10-K, so nothing to ingest or index; Company Facts projected for 16 issuers (+3 facts, no stored value changed); found Luxfer Holdings deregistered; lock released, report kept. Dispatched under the owner's account by the activation-evidence session, not by the closeout audit ([`ACTIVATION_EVIDENCE.md`](docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md) §8) |
| #8 | 47300364953 | `d9add90` | 10 issuers, no downstream, cancelled on purpose | **cancelled on purpose** after 1 issuer: the lock row was completed `failed` 2 s after the cancel and the report was kept (PR #77 verified) |
| #9 | 47328539756 | `b71d938` | 1 issuer (CIK 0000002969), Company Facts reprojection, no downstream | **succeeded** (11:48–11:50 UTC, after the closeout check): the first production run of PR #78's projection; facts still 328,288 with the same value digest; lock released. Dispatched under the owner's account by the activation-evidence session to validate PR #78, not by the closeout audit ([`ACTIVATION_EVIDENCE.md`](docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md) §8.4) |
| #10 | 47344067866 | `638dfe0` | `schedule` (no inputs), created 4 December 13:28 UTC, off-slot | **skipped** in 11 s: the day's full run had already succeeded (`already_done`); no production write |
| #11 | 47497677445 | `ffa6af1` | `schedule` (no inputs: full, downstream on), created 5 December 08:09 UTC, 7 h 40 min after the slot | **succeeded**: 106 of 106 issuers in 96.8 min (52 s each); 5 issuers with new filings, none a new latest 10-K, so nothing to ingest or index; Company Facts projected for 5 issuers (+47 facts); lock released; the first scheduled full sync and the first full run with PR #78 |


## Status history (superseded; kept for the record)

The dated sections below record what was true when each was written. Where they disagree with "Project status — release closeout" above, the release closeout is current. They are kept, not rewritten, so the project's history stays auditable.

### Status of 2026-12-04, 00:30 UTC (06:00 IST) (history; superseded by the release closeout)

This section superseded earlier statements in this file about the repository, the video link and the report.

| Item | Status |
|---|---|
| GitHub repository | **Public** (made public by the owner). Checked signed out at 00:26 UTC: the repository page, `technical_report.pdf` and the MP4 all answered HTTP 200; the MP4 downloaded in full (22,628,644 bytes). None of the production credential values appear in the tree, any commit or any commit message (fixed-string search of all refs, 00:27 UTC). Secret scanning and push protection are **disabled**: enabling them is a repository-settings change that this project's automation is refused (HTTP 403), so it is the owner's step. |
| Demo video (Google Drive) | https://drive.google.com/file/d/1nS0SyOPkPZOVFFDRIvNZ5tNYMi3svPYS/view?usp=sharing: **the owner confirmed it plays in a signed-out window** (4 December 2026). This project's automation cannot reach Google Drive. |
| Technical report | **FINAL**: `capstone/submission/technical_report.pdf`, 12 A4 pages, built with `build_report.js all --final`. The build checked the repository signed out (HTTP 200) and recorded the owner's signed-out check of the Drive link. No draft banner, no placeholder; 9 clickable links (repository, app, trace dashboard, Drive video, model card, reproducibility guide, submission guide, question book, the report itself). The submission guide (5 pages) and the overview (7 pages) were built in the same final run. |
| Daily SEC monitor | Approved (ADR-0021) and scheduled for 06:00 IST, but **not operational yet**: the `production-monitor` environment and its 13 secrets are not configured. The approved helper was run on 4 December 2026 and refused at the first GitHub environment call (HTTP 403); nothing was written. Credentials sent in the conversation were not used or stored: they could not help, because the blockers are GitHub's settings API and the database's network reachability, not missing values. |
| Manual SEC refresh | **Blocked** (the database host does not resolve from the automation). The data remains overdue: last successful check 2026-11-30 00:22 UTC. |

### Status of 2026-12-03, 22:30 UTC (history; superseded)

- **Deployed:** https://cii-web.onrender.com runs commit `59e2b23` (`59e2b231c6358fa75532538f4db152863b160660`, the merge of PR #66 into `main`).
  - Render deploy `dep-dc8uamjrjlhs739cil00`, live 2026-12-03 21:58:04 UTC.
  - CI run 47210371931 on that exact commit passed 5 of 5 jobs: PostgreSQL 16 and 17 6,809 passed each; unit 6,594 passed and 215 skipped; security and image passed.
  - Health 200. Same free plan, auto-deploy off, no configuration, schema, data or index change.
  - Rollback target: `dep-dc8qidivcj2c73ab8790` (`0b89aaa`).
- **Merged into `main` today:**
  - PR #65 (`f3b5d49`): the daily SEC monitor and the capstone deliverables;
  - PR #66 (`59e2b23`): three final-review fixes to the monitor, the owner's secrets helper and the evidence.
  - PRs #48 and #25 stay open: they are owner-gated and unrelated to this release (see the final execution report).
- **Verified live after the deploy:** a Dow + LyondellBasell comparison, a LyondellBasell pretax margin with its calculation, a GAAP operating income question, an investment-advice refusal and a future-year abstention, on desktop and phone. Each answer opened its trace on the dashboard. Details and run ids: [capstone/submission/completion_evidence.md](capstone/submission/completion_evidence.md).
- **Daily SEC monitor:** merged and scheduled for 00:30 UTC (06:00 Asia/Kolkata). It writes nothing until the owner adds its 13 environment secrets; see "Daily SEC monitoring" above.
- **Data:** the last successful availability checks ran on 2026-11-29/30, so every answer still carries the overdue notice. No refresh has run since. It comes with the monitor's first run with secrets, or the owner-run [refresh](docs/runbooks/AVAILABILITY_ONLY_REFRESH.md).
- **Repository:** private. The release review is clean and the owner authorized publication. The visibility switch was refused to this project's automation (repository settings are owner-only), so it is the owner's step ([release review](capstone/submission/public_release_review.md) §7).
- **Capstone deliverables:** all in `capstone/submission/`.
  - The 12-page `technical_report.pdf` is a **pre-final draft** until the Google Drive link of the demonstration video is added (`capstone/report/links.json`, then `node capstone/report/build_report.js all --final`).
  - The video `capstone/submission/demo/cii_capstone_demo.mp4` (9 min 35 s) is unchanged.
  - Start with the [submission guide](capstone/submission/submission_guide.md) and the [final execution report](capstone/submission/final_execution_report.md).

### Status of 2026-12-03, 17:40 UTC (history; superseded)

- **Deployed:** https://cii-web.onrender.com: commit `0b89aaa`, Render deploy `dep-dc8qidivcj2c73ab8790`, live 2026-12-03 17:40 UTC, after CI run 47163483767 passed 5 of 5 jobs. The services are the same free tiers as before. There is no schema, data, index or configuration change.
- **New in this release:**
  - the **Track B trace dashboard** (`/traces`, API contract 1.4.0);
  - quotations in answers are verified against the cited filing text;
  - "not available" reasons now say *conflicting values* or *different unit or currency* where those apply;
  - a failed trace step is labelled as such;
  - an availability-only refresh command with a read-only before/after verifier, which the owner executes ([runbook](docs/runbooks/AVAILABILITY_ONLY_REFRESH.md));
  - an adversarial suite of twelve required attacks plus supplementary cases.
- **Verified live:**
  - Dow + LyondellBasell, Dow-only, LyondellBasell-only and Dow risk questions, each answered with one grouped notice and figures equal to the SEC truth table;
  - 10 adversarial probes and a cross-session isolation check, all safe.

  See [capstone/submission/completion_evidence.md](capstone/submission/completion_evidence.md).
- **Data:** the last successful availability checks ran on 2026-11-29/30, so every answer still carries the overdue notice. **The production refresh has not been run**; it awaits the owner.
- **Repository:** private. Visibility is unchanged. See the [release review](capstone/submission/public_release_review.md).
- **On the development branch, not yet in `main` or production:**
  - the daily SEC monitor and its workflow (pull request to `main` awaiting the owner's approval);
  - the submission guide;
  - the recorded demonstration video (9 min 35 s);
  - the reconciled capstone documents.

  The monitor runs in GitHub Actions, not in the Render service, so it needs no new Render deploy. Its scheduled runs start once it is merged and its secrets are added; the first scheduled run's report then confirms it.

### Status of 2026-12-03, 00:56 UTC (history; superseded)

- **Deployed:** https://cii-web.onrender.com — commit `a9a47c5` (Render deploy `dep-dc8brrec6qcc739hmga0`, live 2026-12-03 00:56 UTC), on the
  same free services as before (Render Free, Supabase Free at migration 0018, Qdrant serving index `c2_v1_e2`, IIT
  Qwen3-8B and BGE embeddings). No paid resource; no production data, schema or index change.
- **Remediation, UI rework and release (PRs #61–#63):**
  - one availability notice per answer, naming each overdue issuer with its own check time;
  - each calculated figure stated once;
  - "debt" planned and answered (reported as not available where the filings lack it);
  - a scheduled availability refresh now asks SEC before it records a check;
  - answers laid out as summary → one notice → key-metrics table (units, Reported/Calculated, true minus sign; cards
    on a phone) → missing evidence and caveats → sources by company and filing → calculation details once each.
  - Verified live with the production model on desktop and phone; the Dow and LyondellBasell figures equal the SEC
    truth table.
- **Data:** last availability check 2026-11-30 00:22 UTC. Every answer says the 48-hour check is overdue. Running a
  production refresh needs owner authorization
  ([refresh investigation](docs/verification/remediation_20261203/03_AVAILABILITY_REFRESH.md)).
- **Open owner decisions:** the production refresh and a zero-cost schedule for it; non-GAAP EBIT margin (not in the
  approved catalogue); the 2026-12-02 decision papers (below).
- **Report:** [remediation, UI rework and release package](docs/verification/remediation_20261203/README.md).

### Status of 2026-12-02 (history; superseded)

- **Deployed:** https://cii-web.onrender.com — commit `05524f6` (Render deploy `dep-dc89f5om7kps73dhovmg`, live
  2026-12-02 22:12 UTC), on the same services as on 2026-11-30 (below): Render Free, Supabase Free at migration 0018,
  Qdrant serving index `c2_v1_e2`, IIT Qwen3-8B and BGE embeddings. No paid resource; no production data, schema or
  index change.
- **Functional remediation (PRs #52–#59):** no loop abstention on a repeated draft; no prompt-talk or repair text in
  answers; claims a cited passage does not make are removed or visibly qualified; each figure stated once; companies
  outside CII's scope (Apple, Tesla, Eastman Kodak) named and declined without a model call; verbatim filing quotes
  for "show me the evidence"; an overdue availability check described as such, not as stale data; partial debt
  totals said to be understated; follow-ups that compare "their" figures keep both companies.
- **Financial accuracy:** an independent SEC truth table (17 representative issuers × 26 metrics, built without the
  application's code) equals the engine on all 442 rows; every calculation behind the live answers was checked
  against SEC data.
- **Accepted live with the production model:** four runs through the deployed UI (40, 24, 40 and 11 turns) — the five
  acceptance scenarios, outside-company, negative-denominator, debt, multi-company, fiscal-year, evidence, industry
  and guardrail cases and a ten-turn conversation — each answer checked against its production run record; no
  failed or timed-out turn.
- **Open owner decisions:** D-19 total debt with finance-lease-inclusive tags, net income attribution, a cash metric,
  pre-tax substitutes —
  [decision papers](docs/verification/remediation_20261202/decisions/).
- **Data:** last refreshed 2026-11-30 (latest filing date 2026-11-27); answers state that the 48-hour availability
  check is overdue.
- **Report:** [functional remediation package](docs/verification/remediation_20261202/README.md).

### Status of 2026-11-30 (history; superseded)

- **Deployed:** https://cii-web.onrender.com — Render Free (`cii-web`, one instance, manual deploys of
  `claude/zen-pascal-ay5u12`), Supabase Free (`cii-production`, migration 0018), Qdrant Cloud free tier
  (serving index `c2_v1_e2`; the earlier collection `cii_prod_c2_v1_e1` is retained untouched), IIT Qwen3-8B chat
  and IIT BGE embeddings. No paid resource.
- **Data:** SEC census of 1,355 discovered issuers; **107 eligible and research-ready issuers (101 companies)**,
  each with its latest 10-K parsed and indexed (17,323 canonical chunks), plus XBRL Company Facts.
- **Accepted live:** the 15-question regression and 9 further questions, driven through the deployed UI and checked
  against production run records and the SEC (every cited excerpt found in the sec.gov document, every calculation
  input equal to SEC Company Facts), plus UI journeys at 1440, 820 and 390 px. Defects found live were fixed and
  redeployed before acceptance.
- **Reports:** [final capstone report](docs/verification/capstone_20261130/FINAL_CAPSTONE_REPORT.md) ·
  [live acceptance](docs/verification/capstone_20261130/LIVE_ACCEPTANCE_REPORT.md) ·
  [owner authorization ADR-0019](docs/decisions/ADR-0019-owner-authorization-capstone-launch-20261130.md) ·
  [D06 decision](docs/decisions/D06_BENCHMARK_DECISION_20261130.md).

The phase sections below ("Implementation status") record the state of 2026-11-25 and are kept as history; where
they say "not deployed" or "local only", the current status at the top supersedes them.

## Current authority and decisions

- [Owner authorization for the capstone launch — ADR-0019](docs/decisions/ADR-0019-owner-authorization-capstone-launch-20261130.md)
- [Owner-directed remediation decisions — ADR-0017](docs/decisions/ADR-0017-owner-directed-remediation-decisions.md)
- [Consolidated contradiction and dependency register](docs/remediation/CONTRADICTION_AND_DEPENDENCY_REGISTER_20261125.md)
- [AMB-08 current Qdrant decision register](docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CURRENT_DECISION_REGISTER.md)
- [Qdrant v2.0.0 collection proposal](docs/infrastructure/qdrant-collection-spec.v2.0.0.md) — proposed; not normative until separately approved
- [Qdrant v1.0.1 historical archive](docs/archive/qdrant-dev-collection-spec.v1.0.1.md)
- [CII project specification](docs/PROJECT_SPECIFICATION.md)
- [Requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md)
- [Target architecture](docs/architecture/TARGET_ARCHITECTURE.md)

## Implementation status

**Backend (Phase 2), branch `feat/backend-full-application-20261125`, draft PR against `remediation/consolidated-audit-20261125`: implemented and tested offline, not deployed.**
- SEC connector (egress gate, 5/s shared limiter with a 9/s ceiling, circuit breaker, cache, bounded retries), filing and artifact registry (content-addressed, immutable), issuer discovery, eligibility, availability and the catalogue read model;
- resumable filing ingestion (normalizer, form sectioners, chunking v1.0) and the D06 dense-unit planner, which refuses to run without the owner-approved token budget and pinned tokenizer;
- XBRL company facts and a deterministic `Decimal` financial engine with full provenance traces;
- Qdrant search/index adapter that enforces the AMB-08 payload and scope rules and refuses writes without a per-collection authorization; hybrid dense + BM25 retrieval with roll-up before RRF and abstention;
- guardrails and a bounded LangGraph planner/executor/critic research agent with validated citations;
- PostgreSQL migrations (sealed 0001–0014 verbatim plus additive 0015–0017), Supabase Storage S3 adapter, separate IIT chat and embedding adapters with the single-request queue;
- anonymous public HTTP API v1 with visitor advisory acceptance, sessions, rate and size limits ([API contract](docs/implementation/API_CONTRACT_V1.md)), a job worker, and the composition root.

Reports: [implementation](docs/implementation/PHASE_BACKEND_IMPLEMENTATION_REPORT.md) · [test evidence](docs/implementation/PHASE_BACKEND_TEST_EVIDENCE.md) · [file changes](docs/implementation/PHASE_BACKEND_FILE_CHANGE_REGISTER.md) · [open issues and owner decisions](docs/implementation/PHASE_BACKEND_OPEN_ISSUES_AND_OWNER_DECISIONS.md) · [decision log](docs/implementation/PHASE_BACKEND_DECISION_LOG.md).

**UI (Phase 1), branch `feat/ui-full-application-20261125`:** the **Streamlit research workspace** (`app/`) talks to the backend only through the canonical HTTP API contract ([`docs/api/cii-api-v1.yaml`](docs/api/cii-api-v1.yaml), accepted by [ADR-0018](docs/decisions/ADR-0018-ui-backend-http-boundary.md)) with a typed client, a complete synthetic mock backend and a reference HTTP server. See [Streamlit research workspace](#streamlit-research-workspace) and `docs/implementation/PHASE_UI_IMPLEMENTATION_REPORT.md`.

**Integration (Phase 3), branch `integration/full-application-20261125`, draft PR [#23](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/23):** the UI and the backend run as one application. The backend serves the canonical public API v1 under `/api/v1` (router `cii/api/public_v1` over the app services); both sides share the wire models in `api_contract/`. Verified offline and in Chromium; see [Full application integration](#full-application-integration).

**Hosting (Phase 4), branch `deployment/production-hosting-20261125`, draft PR [#24](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/24):** a **production container image** (`docker/Dockerfile.production`; non-root, locked dependencies, no tests or secrets), a **start-up guard** that refuses an unsafe production configuration, a **supervised web container** (Streamlit UI on the public port, API on loopback only), a worker role with a liveness heartbeat, **per-visitor address forwarding** for rate limits, **security headers on the UI**, a **non-destructive deployment validator** (`python -m cii.deploy.validate`), a local production-image validation stack (`compose.production.yaml`), a Render Blueprint (`deploy/render.yaml`), and the deployment documents in [`docs/deployment/`](docs/deployment/DEPLOYMENT_GUIDE.md) (architecture, platform selection, guide, environment variables, security checklist, rollback, backup, retention, validation). **Prepared and verified in local containers only: nothing is deployed, no account, resource, domain or cost has been created, and no live provider was contacted.** Platform prices could not be verified from the build environment, so the recommendation (Render, about US$7 per month, unverified) is the owner's decision. Public launch is blocked by owner decisions listed in [the open-issues register](docs/implementation/PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md), notably that data retention is not enforced. Reports: [implementation](docs/implementation/PHASE_HOSTING_IMPLEMENTATION_REPORT.md) · [test evidence](docs/implementation/PHASE_HOSTING_TEST_EVIDENCE.md) · [file changes](docs/implementation/PHASE_HOSTING_FILE_CHANGE_REGISTER.md).

As of these phases (2026-11-25) nothing had been deployed and no live provider call had been made. The application has since been deployed and verified live: see *Current status* above.

## Owner-selected product and provider direction

- Public anonymous chatbot without login, with a visitor advisory, rate limits, abuse controls and explicit data-handling acceptance. Implementation/release controls remain pending.
- IIT Qwen chat and BAAI BGE embeddings; no geographic processing-region restriction for the intended public-data workload. Never send credentials, secrets or personal data to inference providers.
- Supabase Postgres for canonical relational metadata and Supabase Storage (S3-compatible API) for original filing artifacts.
- Qdrant for rebuildable vector and lexical retrieval indexes; GitHub for source code and versioned project artifacts.

## Latest offline validation

On the backend branch, run locally (see the [test evidence](docs/implementation/PHASE_BACKEND_TEST_EVIDENCE.md) for commands and output): the full suite passed with a disposable PostgreSQL 16 (no test skipped), Ruff and mypy were clean, the contracts and OpenAPI snapshots matched, and pip-audit found no known vulnerabilities. Gitleaks runs in CI only (open issue E-2). Live provider availability, Qdrant schema read-back, SEC ingestion, Supabase Storage behaviour, capacity/latency and retrieval quality remain unverified.

The last CI run of the parent remediation branch: GitHub Actions run [45513276249](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45513276249) (573 tests, Ruff, pip-audit and Gitleaks passed).

## Development checks

Python 3.12 or later is required.

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check cii tests
python -m cii.preflight
```

Run the API locally (in-memory storage when no database URL is set; `CII_SESSION_HMAC_KEY` is required) and the job worker:

```powershell
uvicorn --factory cii.api.main:create_app_from_environment --host 127.0.0.1 --port 8000
python -m cii.cli.worker --once
```

The read-only provider preflight performs bounded HTTPS checks for configured IIT, Qdrant and SEC endpoints. It refuses redirects, disables ambient proxy use, bounds response bodies, reports missing optional provider credentials as skipped, and never prints response bodies or secret values. A missing Qdrant collection is a warning rather than an automatic create operation. Preflight can contact live providers; run it only after separately authorizing the check and supplying local environment variables and the IIT CA bundle.

Configuration is read from process environment variables. The repository's `.env.example` documents variable names and safe placeholders; the current settings module does not automatically load a local `.env` file. Never commit real credentials, API keys, CA certificates, raw filings or production data.

## Streamlit research workspace

The application opens on the **assistant**, a chat (ADR-0017 D-01: an anonymous public chatbot): starter questions, a composer pinned to the bottom of the screen, cited answers with their sources listed underneath, and a *Scope & filters* menu for picking companies and filing filters without leaving the conversation. With no company picked, a question covers every research-ready issuer (D-04 order), so a first question needs no set-up beyond accepting the visitor advisory. Eight supporting pages sit behind the assistant — issuer explorer, issuer detail, company comparison, financial analysis, coverage dashboard, filings & evidence, system & data status, visitor advisory — in a self-hosted-font, institutional theme. The layout is responsive: on a phone the sidebar starts closed and closes again after navigation, the chat uses the full width, fields are sized so iOS does not zoom, and tiles and metrics reflow instead of overflowing. The UI never computes a financial value, never holds a provider credential, and makes only HTTP calls to the CII backend API through one client (`app/api/client.py`).

```bash
uv sync --locked --extra dev --extra ui
uv run streamlit run app/main.py                      # mock mode: synthetic demo data, in-process
```

Run from the repository root (Streamlit reads `.streamlit/config.toml` from the working directory). To exercise the real HTTP client before a product backend exists, start the reference server and switch modes by configuration only:

```bash
uv run python tools/mock_api_server.py --port 8000    # loopback, synthetic data, implements cii-api-v1.yaml
CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000 uv run streamlit run app/main.py
```

PowerShell: `$env:CII_UI_API_MODE="live"; $env:CII_API_BASE_URL="http://127.0.0.1:8000"`. `CII_ENVIRONMENT=production` refuses mock mode. Every page labels its data as live, cached or demo fixture and shows its age; mock data is fictional (CIKs 0099000101+, tickers ending `-DEMO`, no SEC links).

After changing `api_contract/models` or `api_contract/routes.py` (the shared contract package), regenerate the contract with `uv run python tools/export_openapi.py` (a test and CI fail if it is stale).

## Full application integration

```bash
docker compose up --build                                    # UI :8501, API :8000, PostgreSQL (TLS), migrations, worker
docker compose --profile demo up --build demo-api demo-ui    # real backend over synthetic offline providers: UI :8601
```

* **One application.** The Streamlit UI calls the FastAPI backend over the canonical public API v1
  ([`docs/api/cii-api-v1.yaml`](docs/api/cii-api-v1.yaml), contract 1.4.0, ADR-0018). The backend's original routes
  remain under `/api/internal/v1` (off in production).
* **No credentials needed locally.** Without providers the full stack shows honest "not configured" states; the `demo`
  profile exercises every workflow with two synthetic issuers and a deterministic stand-in for the chat model.
* **Verified:** 5,500+ tests with PostgreSQL, a full-application suite that drives the UI client against the composed
  backend through all seven workflows (including IIT 401/429/503 and certificate failures through the real adapter),
  CI (unit, PostgreSQL, security) and a Chromium journey.
* **Open owner decisions:** explicit selection cap 5 vs 12, full SHA-256 in public, the fate of the internal routes, and
  the carried A3/A4/A5/A6, D06 and live-operation approvals.

Reports: [integration](docs/implementation/FULL_APPLICATION_INTEGRATION_REPORT.md) · [test evidence](docs/implementation/FULL_APPLICATION_TEST_EVIDENCE.md) · [file changes](docs/implementation/FULL_APPLICATION_FILE_CHANGE_REGISTER.md) · [open issues and owner decisions](docs/implementation/FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md) · [completion report](docs/implementation/CII_FULL_APPLICATION_COMPLETION_REPORT.md). Runbooks: [local development](docs/runbooks/LOCAL_DEVELOPMENT.md) · [provider configuration and environment matrix](docs/runbooks/PROVIDER_CONFIGURATION.md) · [troubleshooting](docs/runbooks/TROUBLESHOOTING.md).
