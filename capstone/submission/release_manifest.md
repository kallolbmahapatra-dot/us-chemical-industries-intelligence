# Release manifest — CII capstone final submission

**Prepared:** 4 December 2026, 11:45 UTC (release closeout); revised 12:01 UTC after monitor run #9; report PDF and source revised 12:20 UTC (pull request #80, R10 wording).
**Scope:** the final submission files as committed on branch `claude/nice-clarke-q1298i`, which is based on `main` at `a515bd5` (the release closeout, PR #79). The hashes below are of those exact files. A merge into `main` leaves them unchanged. This revision supersedes the hashes recorded at `a515bd5`.

| Field | Value |
|---|---|
| Project | Chemical Industries Intelligence (CII), IIT Kharagpur capstone, Track B (multi-agent system with trace dashboard) |
| Repository | https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence (public) |
| Default branch | `main` |
| Base commit | `a515bd54bf4190ff7ee5a268460eac023d784be8`: `main` after the release closeout (merge of PR #79; application code as at `b71d938`, the merge of PR #78) |
| Release commit | The merge commit of this revision's pull request into `main`. A commit cannot record its own hash, so the pull request records it. |
| Live application | https://cii-web.onrender.com, Render deploy `dep-dc8uamjrjlhs739cil00` = `59e2b23`, unchanged by this release |

## Submission files

| File | Pages | Bytes | SHA-256 |
|---|---|---|---|
| `capstone/submission/technical_report.pdf` (the file to upload) | **12** (A4) | 1,867,881 | `6b2fe418864974c33d9a836d3a2b79f45bbee41997805c566fbee0ee66f521d9` |
| `capstone/submission/submission_guide.pdf` | 5 (A4) | 1,393,854 | `5e107ad9300bee40349c643c5146de423f72c33be51f0667b9c837351cc27751` |
| `capstone/submission/submission_guide.md` | — | 7,583 | `7375581551055668f7f698e6e44c341b2306081a4df41864e02ed865905a5807` |
| `capstone/submission/project_overview_non_technical.pdf` | 7 (A4) | 868,418 | `2f95d799410ea9c6d8ecfd0b15d698179a4aef64a8cca4882ba7dab2cae0c22b` |
| `capstone/submission/project_overview_non_technical.md` | — | 6,016 | `fcce581511ebb6eeeedcaeb583c4e61a2ceae49339f5bfe306de30f809441fc4` |
| `capstone/submission/model_card.md` | — | 27,285 | `00d3d6daa8d7840c49bd77dcefc70cc86973854512e19baf4998a9b1ab2549d1` |
| `capstone/submission/reproducibility.md` | — | 13,792 | `68c19bd3c701eaf103a1021d357041cc34067432996acd6339c20a8b3ec79faa` |
| `capstone/submission/demo/cii_capstone_demo_final.mp4` (unchanged) | 9 min 35 s | 22,628,644 | `e43cc6d4ffcf634019c284f924e88f91234d6049bfc441e6ac69e66efc557f62` |
| `capstone/report/technical_report.html` (report source) | — | — | `1ddc1315a29e3b9ba30aab2b960ad284f237db32e0132d3145264685db739247` |

To check a file: `sha256sum capstone/submission/technical_report.pdf`.

**Update, 12:20 UTC (pull request #80).** The report's R10 row (page 10) said "A refresh is needed to clear it (production is overdue)". That has been untrue since the 4 December full run refreshed every check (read-only snapshot at 11:21 UTC: 0 of 106 overdue). It now reads "A successful check clears it, as the 4 December run did". Only the report was rebuilt (`build_report.js technical_report --final`). Its text differs from the 12:01 file only in that cell, and page 10 was inspected. The other files above are unchanged from `main` at `d77ea61` (pull request #81). Superseded values, kept for audit: report PDF 1,867,880 bytes `58159c6af18766da978d47d4383a6a17a76c7f9593b4ac68eea1dd34c95d6b48`; report HTML `be9849b2e4790ea94f0dcced59fb264be451a9d98a522090ea8c9ea5ab64deff`.

## PDF verification

* **Build.** `node capstone/report/build_report.js all --final --attest-signed-out=<Drive link>`. The final mode refuses placeholder text, missing images, overflowing pages and page counts outside 12–12 (report), 5–7 (overview) and 4–6 (guide). It found the repository public (HTTP 200, signed out). Google Drive cannot be reached from the build machine, so the Drive link rests on the owner's signed-out check.
* **Independent checks** (pypdf, pdffonts, pdftotext). All pages are A4 (210 × 297 mm) and every font is embedded. No placeholder tokens remain (`@@`, `{{`, pending, TBD, INSERT LINK, TO BE UPDATED, "not yet operational"). Link annotations: report 16, overview 5, guide 11.
* **Visual inspection.** All 24 pages (12 + 7 + 5) were rendered and inspected one by one. After the last source edits, each rebuilt page was compared pixel by pixel with the inspected render, and every changed page was inspected again. One pre-existing defect was fixed: on report page 3, a diagram label crossed a container border. The 12:01 revision changed report page 11 and guide page 5 (run #9). It also turns off the monospace font's ligatures in the report: JetBrains Mono had drawn `<|im_start|>` as triangle glyphs and `--`, `://` and `<…>:<…>` as joined glyphs on pages 5, 7, 8 and 10. The release closeout inspection missed this defect; PR #80's description pointed it out. The changed pages were inspected, and every other page is pixel-identical to the inspected renders. Page fit was kept without shrinking fonts, adding whitespace or removing content; the minimum spare height on any report page is 9 px.
* **Reproducibility note.** A rebuild produces pixel-identical pages but a different file hash, because Chromium embeds the creation time and a document id. The guide was rebuilt twice from the same source: same byte count, different hash, identical pages. Verify these files by the hashes above, not by rebuilding.

## Links (signed out, 4 December 2026, 11:32 UTC)

HTTP 200 for each of the following:

* the application, `/_stcore/health` (`ok`) and `/traces`;
* the repository;
* the five repository files the report links to (model card, question book, reproducibility guide, submission guide, report PDF);
* the demo MP4, both the blob page and the raw download. The downloaded MP4's SHA-256 equals the value above.

The Google Drive link cannot be reached from this automation; the owner confirmed signed-out playback.

## CI status

* **`main` at `a515bd5`** (release closeout, PR #79): CI run 47328581660 passed 5 of 5 jobs, with the same totals as below.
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
| Code on `main` since the runs | PR #78 (`b71d938`, a faster Company Facts projection) first ran in production in run #9, 47328539756 (11:48–11:50 UTC; dispatched under the owner's account by the activation-evidence session to validate PR #78, not by the closeout audit; `ACTIVATION_EVIDENCE.md` §8.4): 1 issuer, Company Facts reprojection, no downstream; succeeded, no stored fact value changed |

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
