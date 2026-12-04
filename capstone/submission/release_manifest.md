# Release manifest — CII capstone final submission

**Prepared:** 4 December 2026, 11:45 UTC (release closeout).
**Scope:** the final submission files as committed on branch `claude/nice-clarke-q1298i`, which is based on `main` at `b71d938`. The hashes below are of those exact files. A merge into `main` leaves them unchanged.

| Field | Value |
|---|---|
| Project | Chemical Industries Intelligence (CII), IIT Kharagpur capstone, Track B (multi-agent system with trace dashboard) |
| Repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence (public) |
| Default branch | `main` |
| Base commit | `b71d938ec6c356df97f89e0913c378dbef4e8090`: `main` when this release was prepared (merge of PR #78) |
| Release commit | The merge commit of this branch's pull request into `main`. A commit cannot record its own hash, so the pull request records it. |
| Live application | https://cii-web.onrender.com, Render deploy `dep-dc8uamjrjlhs739cil00` = `59e2b23`, unchanged by this release |

## Submission files

| File | Pages | Bytes | SHA-256 |
|---|---|---|---|
| `capstone/submission/technical_report.pdf` (the file to upload) | **12** (A4) | 1,867,803 | `0c027ed20fa1c486ebedb05277badc333304f2804ab213cc6c9aab38f179d3f6` |
| `capstone/submission/submission_guide.pdf` | 5 (A4) | 1,393,892 | `44f2d822e7d3da4b6909deec4ebb0860268ca0790d05b6c2fdb88e9d842dc5e1` |
| `capstone/submission/submission_guide.md` | — | 7,720 | `38daa913836b1db419cec9c12e323716a66e3db49b611753533cb2d1f3513748` |
| `capstone/submission/project_overview_non_technical.pdf` | 7 (A4) | 868,418 | `7b97dc1699d76ca1c20ab7ce4d571154bd49e9d1c39e61897ecf444b3dcaa442` |
| `capstone/submission/project_overview_non_technical.md` | — | 6,016 | `fcce581511ebb6eeeedcaeb583c4e61a2ceae49339f5bfe306de30f809441fc4` |
| `capstone/submission/model_card.md` | — | 27,285 | `00d3d6daa8d7840c49bd77dcefc70cc86973854512e19baf4998a9b1ab2549d1` |
| `capstone/submission/reproducibility.md` | — | 13,729 | `c344913876ae40df035e6902bb4c65216cbea7aaf429ffb03728f3caf201c514` |
| `capstone/submission/demo/cii_capstone_demo_final.mp4` (unchanged) | 9 min 35 s | 22,628,644 | `e43cc6d4ffcf634019c284f924e88f91234d6049bfc441e6ac69e66efc557f62` |
| `capstone/report/technical_report.html` (report source) | — | — | `8403cc49f1ba2d7ce79edbd2103bd58bca19cd20fe2b24c8c49d2b27873e36ab` |

**Update, 4 December 2026, 12:25 UTC (pull request #80).** Four rows above changed after this manifest was first prepared:
* the technical report and submission guide were rebuilt in final mode (12 and 5 A4 pages, no overflow or placeholder);
* the guide's Markdown and the report's HTML source changed with them.

The edits are these:
* PR #78 is now recorded as having run in a one-issuer production check (run #9, 47328539756);
* the report's R10 row no longer says production is overdue;
* report pages 5 and 10 show `<|im_start|>` literally (monospace ligatures are off).

The overview files, model card, reproducibility guide and MP4 are unchanged. The previous values, from pull request #79, were:

| File | Bytes | SHA-256 |
|---|---|---|
| `technical_report.pdf` | 1,868,337 | `506fdaf6d4442e4170e03b9ac33a5b08d312cd84a0496886999dd60a75ff916a` |
| `submission_guide.pdf` | 1,393,878 | `4ded4f392d91f4b6499a8393b7ee75a75514a5e68603d4f2706a9bd3e0301e7e` |
| `submission_guide.md` | 7,514 | `033557f8bdcc55319ff17ac1c43cc732343028c59e18d133f736bd102c7ef49e` |
| `technical_report.html` | — | `7cd66256e30ba93964e8c1778b4e9a6c022edf1d4c39dc56d4884c52056cefc5` |

To check a file: `sha256sum capstone/submission/technical_report.pdf`.

## PDF verification

* **Build.** `node capstone/report/build_report.js all --final --attest-signed-out=<Drive link>`. The final mode refuses placeholder text, missing images, overflowing pages and page counts outside 12–12 (report), 5–7 (overview) and 4–6 (guide). It found the repository public (HTTP 200, signed out). Google Drive cannot be reached from the build machine, so the Drive link rests on the owner's signed-out check.
* **Independent checks** (pypdf, pdffonts, pdftotext). All pages are A4 (210 × 297 mm) and every font is embedded. No placeholder tokens remain (`@@`, `{{`, pending, TBD, INSERT LINK, TO BE UPDATED, "not yet operational"). Link annotations: report 16, overview 5, guide 11.
* **Visual inspection.** All 24 pages (12 + 7 + 5) were rendered and inspected one by one. After the last source edits, each rebuilt page was compared pixel by pixel with the inspected render, and every changed page was inspected again. One pre-existing defect was fixed: on report page 3, a diagram label crossed a container border. Page fit was kept without shrinking fonts, adding whitespace or removing content; the minimum spare height on any report page is 9 px.
* **Reproducibility note.** A rebuild produces pixel-identical pages but a different file hash, because Chromium embeds the creation time and a document id. The guide was rebuilt twice from the same source: same byte count, different hash, identical pages. Verify these files by the hashes above, not by rebuilding.

## Links (signed out, 4 December 2026, 11:32 UTC)

HTTP 200 for each of the following:

* the application, `/_stcore/health` (`ok`) and `/traces`;
* the repository;
* the five repository files the report links to (model card, question book, reproducibility guide, submission guide, report PDF);
* the demo MP4, both the blob page and the raw download. The downloaded MP4's SHA-256 equals the value above.

The Google Drive link cannot be reached from this automation; the owner confirmed signed-out playback.

## CI status

* **`main` at `b71d938`:** CI run 47312205851 passed 5 of 5 jobs.
  * PostgreSQL 16: 6,821 passed.
  * PostgreSQL 17: 6,821 passed.
  * Unit: 6,601 passed, 220 skipped (database-only tests).
  * Security scans and the production image also passed.
* **This release's pull request:** documentation, evidence and PDFs only, with no application code. Its own CI result is recorded on the pull request.

## Daily SEC monitor (ADR-0021)

| Item | Status |
|---|---|
| Implementation | Implemented and tested: 48 offline scenarios, 4 PostgreSQL lock tests, 15 workflow checks, 7 secrets-helper tests |
| Production configuration | Environment `production-monitor`: 13 secrets present (presence check passed in runs #2–#8). This automation cannot read the environment's branch restriction. |
| Activation | **Demonstrated on manual runs** (`workflow_dispatch`) on `d9add90`: dry run 47292946317; 3 issuers, 47299476968; full run 47299479987 over all 107 issuers eligible at its start (107 succeeded, 2 h 35 min, 83 s per issuer); deliberate cancel 47300364953 (lock released in 2 s, report kept) |
| Scheduled execution | **Not observed.** GitHub has created no `schedule` run (the first slot, 4 December 00:30 UTC, passed without one). Next slot: 5 December 00:30 UTC. |
| Recurring reliability | **Not established** |
| Code on `main` since the runs | PR #78 (`b71d938`, a faster Company Facts projection). *(Update, 11:52 UTC: run #9 (47328539756, `b71d938`, 11:48 UTC: 1 issuer, Company Facts reprojected) exercised it: Air Products' 4,385 facts in 58.9 s with every filing link correct, against 159–162 s for similar projected issuers on `d9add90`; not yet in a full run.)* |

## Production refresh

Run 47299479987 checked every eligible issuer with the approved availability rules. A read-only snapshot at 11:21 UTC found 0 of 106 eligible issuers overdue, against all overdue before (last checks: 30 November).

What the run changed:

* No new latest 10-K appeared, so nothing was ingested or indexed. The serving index `c2_v1_e2` (17,323 points) is unchanged.
* Company Facts were projected for 16 issuers: three new facts, and no stored value changed (value digest of the earlier 328,285 facts unchanged).
* The approved rules deregistered Luxfer Holdings PLC (Form 25-NSE, then Form 15-12G).

The eligible set is now 106 issuers (97 A, 8 B, 1 C), of which 105 are indexed and chat-enabled. Earlier on 4 December, Magnera Corp left the eligible set under the same rule; that case is flagged for owner review.

Write sets and comparisons: `docs/verification/daily_monitor_activation_20261204/REMEDIATION_AND_VALIDATION.md`.

## Remaining owner actions

1. Upload `capstone/submission/technical_report.pdf` to the capstone portal (and add a full name or enrolment number only if the programme requires it).
2. Disable and re-enable the Daily SEC monitor workflow from your own account (the cron line was committed under the automation's identity, so scheduled-run notifications would not reach you), then confirm runs with event `schedule` from 5 December 00:30 UTC.
3. Confirm that the `production-monitor` environment's deployment branches are restricted to `main`.
4. Review the repository's secret-scanning alerts, which this automation cannot read.
5. Review the deregistration rule's effect on Magnera Corp (Form 15-15D filed with S-8 post-effective amendments).
6. Rotate credentials that were exposed in earlier conversation messages.
7. Optional hardening: branch protection on `main` and Dependabot alerts.
