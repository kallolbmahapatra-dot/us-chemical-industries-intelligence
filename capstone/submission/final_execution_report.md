# Final execution report: CII production refresh and capstone completion

**Date:** 2026-12-03. The detailed matrix is in `completion_evidence.md`.

## Production availability refresh

* **Result: not executed.** Following the owner's decision, the refresh is run by the owner. No refresh is claimed, and no overdue notice has been removed.
* **Issuer counts** (read-only production snapshot, 2026-12-03 16:34 UTC):
  * 108 research-eligible, SEC-active issuers, all with a successful check, all overdue;
  * last successes from 2026-11-29 23:50 to 2026-11-30 00:22 UTC;
  * published tiers: 99 A, 8 B, 1 C;
  * ingestion jobs: 0;
  * schema: 0018;
  * serving index: `c2_v1_e2`, 17,323 points;
  * financial facts: 328,285.
* **Issuer failures:** none recorded, because no refresh ran.
* **Ready for the owner:**
  * the availability-only command (`cii/cli/availability_refresh.py`), tested: no jobs, no ingestion, no Qdrant, no fact projection;
  * the read-only before/after verifier (`tools/availability_refresh_evidence.py`), tested on PostgreSQL;
  * the runbook (`docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`), which covers the preflight checklist, the exact environment, the complete declared write set, execution, verification, and rollback and recovery.

## No filing ingestion or Qdrant writes

I made no production database write, ran no ingestion and wrote nothing to Qdrant.

* **Production database access** was through the Supabase read-only query endpoint only.
* **Production changes** were two Render deploys of CI-tested commits (`6ca0b47`, then `0b89aaa`). There was no configuration, schema, data, index or provider change.
* **Production rows created:** the live verification questions were asked as an ordinary visitor. Each created normal run records (`chat_session`, `query_run`, `query_step`, `answer_evidence`), as any visitor's question does.

## Application regression

| Check | Result |
|---|---|
| Local suite, PostgreSQL 16 | 6,725 passed, 0 failed, 0 skipped |
| CI run 47163483767 on the deployed `0b89aaa` | unit: 6,519 passed and 206 skipped (database tests, by design); PostgreSQL 16: 6,725 passed; PostgreSQL 17: 6,725 passed; production image ✓; security (gitleaks, pip-audit) ✓ |
| Lint, types, contracts | ruff clean; strict mypy clean (252 files); 3 contract checks current |
| Clean checkout | install, lint, types, contracts and 6,712 tests (`6ca0b47`); the app, a sample question, citations and the trace (`0b89aaa`) |
| Adversarial | 19 of 19 offline (R01–R12 required, S01–S07 supplementary); 11 of 11 live checks safe |

**Defects found and fixed during this work:**
1. **CI test isolation:** introduced by my own earlier commit; fixed in `9451f7e`.
2. **Fabricated quotation attached to a calculation** (adversarial R03): fixed in `4102fc6`.
3. **"Not reported" wording** for conflicting or wrong-unit facts: fixed in `4102fc6`.
4. **Critic colour too close to the failure red** in the trace view: fixed in `6647cb5`.

All four fixes are deployed.

## Capstone deliverables

| Deliverable | Status |
|---|---|
| Reproducible repository (README, lockfile, `.env.example`, tests, documentation) | Done. The repository is **private**; visibility is unchanged. |
| Track B trace dashboard | Live at https://cii-web.onrender.com/traces, with real production traces |
| Model card / Responsible AI | `model_card.md` and report pages 10–11 |
| 12-page technical report | `technical_report.pdf`: **12 pages** (pdfinfo); every page inspected |
| 10-minute demo | Script and checklist ready (`demo/demo_script.md`); **no video recorded** |
| Non-technical overview | `project_overview_non_technical.pdf`: **7 pages**, plus `.md` |
| Secret scan and release checklist | `public_release_review.md` |

## Public links and access

| Link | Verified status |
|---|---|
| https://cii-web.onrender.com | Public (health 200; live runs completed) |
| https://cii-web.onrender.com/traces | Public; session-scoped traces plus anonymous aggregates |
| https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence | **Private.** It does not open for an examiner without access. |
| Demo video | **None yet** |

## Remaining manual steps (owner)

1. **Run the production availability refresh** with the runbook. Send `verdict.json`, `verdict.md` and `refresh_summary.json`. Then re-run the A6 live checks.
2. **Repository access:**
   * make the repository public after decisions O1–O6 in `public_release_review.md`;
   * or add the examiners as collaborators.

   Then update pages 1 and 12 of the report.
3. **Demo video:**
   1. Record it (`demo/demo_script.md`).
   2. Upload it with "Anyone with the link can view".
   3. Verify the link while signed out.
   4. Add the link to pages 1 and 12.
4. **Optionally** add a full name and enrolment number to page 1.
5. **Rebuild** with `node capstone/report/build_report.js technical_report` and confirm it reports 12 pages.
6. **Upload only `capstone/submission/technical_report.pdf`** to the portal.
