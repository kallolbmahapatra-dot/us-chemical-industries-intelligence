# 05 — Deployment, deployed revision and live verification

Mandate §9. Release path per ADR-0019:

1. merge the PR into `main` after CI;
2. fast-forward the deploy branch `claude/zen-pascal-ay5u12` to the merge commit;
3. create a Render deploy of exactly that commit (`POST /v1/services/srv-dc4p0q4ipgvc738euof0/deploys
   {"commitId": "<sha>"}`). Auto-deploy stays off.

Nothing else on the service (plan, environment, role, region, instance count) was changed.

## Deploys

| Step | #61 (remediation) | #62 (wording follow-up) | #63 (phone label follow-up) |
|---|---|---|---|
| Tested PR head (CI) | `ba3f867` (run 47001402301) | `d17e561` (run 47004936091) | `c2069a8` (run 47006425222) |
| Merge commit on `main` (same tree as the tested head) | `57477a894458d897776e675e5751fc35d9cc1cc1` | `d5d8f5c4bf0297f17399e1de6a907cf8cb4a2f2a` | `a9a47c547b09e0b030788f38a109a08b70245a72` |
| Deploy branch fast-forward | `05524f6` → `57477a8` | `57477a8` → `d5d8f5c` | `d5d8f5c` → `a9a47c5` |
| Render deploy (trigger `api`) | `dep-dc8batuq1p3s73d6i1t0`, created 00:19:03Z, **live 00:21:25Z** | `dep-dc8bmoh5efls73dpvqb0`, created 00:44:19Z, **live 00:45:40Z** | `dep-dc8brrec6qcc739hmga0`, created 00:55:09Z, **live 00:56:41Z** |
| Build log | "Checking out commit 57477a89… in branch claude/zen-pascal-ay5u12" | "Checking out commit d5d8f5c4… in branch claude/zen-pascal-ay5u12" | "Checking out commit a9a47c54… in branch claude/zen-pascal-ay5u12" |
| Health after deploy | `ok` (HTTP 200) | HTTP 200 | HTTP 200 |
| Rollback target | `dep-dc89f5om7kps73dhovmg` (`05524f6`, the starting revision) | `dep-dc8batuq1p3s73d6i1t0` (`57477a8`) | `dep-dc8bmoh5efls73dpvqb0` (`d5d8f5c`) |

Each fast-forward was checked first: the previous deploy-branch head is an ancestor of the new merge commit. The
REST ref-update path is refused by this session's GitHub proxy, so each fast-forward was a plain (non-force) `git push
<merge-sha>:refs/heads/claude/zen-pascal-ay5u12`, which git refuses unless it is a fast-forward.

On the free plan, the #62 deploy stopped the previous instance at 00:44:23Z, before the new one went live at
00:45:40Z: about 78 seconds without a serving instance. The #61 deploy switched over without a gap (old instance
stopped at 00:21:24Z, new live at 00:21:25Z). The #63 deploy also switched over without a gap (old instance stopped at 00:56:40Z, new live at 00:56:41Z).

Deployed revision now: **`a9a47c547b09e0b030788f38a109a08b70245a72`** (deploy `dep-dc8brrec6qcc739hmga0`, live since
00:56:41Z). The documentation PR that adds this report changes no application file and is not deployed. The Render deploy API reports its commit id, and the deploy's build log shows the
checkout.

## Live tests (production model, public UI, visitor session)

Every question went through the public page at `https://cii-web.onrender.com/`, with the visitor advisory accepted,
using Playwright (Chromium). Each answer is a stored production run. Read-only SQL on `cii.query_run` /
`cii.query_step` confirms each one:

* the model is `Qwen/Qwen3-8B`, called once for synthesis with real (not estimated) token counts;
* every graph node `succeeded`.

So these are real model answers, not a mock or a stand-in.

| # | Test | Run | Viewport | Result |
|---|---|---|---|---|
| L1 | Dow + LyondellBasell, "revenue, net income, operating margin and debt" | `cf02547e` (35 s server, 43 s on page) | desktop 1366 px | **Pass.** Details below. |
| L2 | Same question | `81ce35a3` | iPhone 13 (390 px) | **Pass.** One notice. The key-metrics table becomes one card per metric with "Issuer · Period" labels. The caption sits below the table. No clipped values. |
| L3 | Single company: "What were LyondellBasell's revenue and operating margin in fiscal 2025?" | `9ffe5cc8` | desktop | **Pass.** One notice naming one issuer and its time ("…for LyondellBasell Industries N.V. was last checked on 2026-11-30 00:07 UTC…"). One value column. Revenue 30,153.0; operating margin −1.4. |
| L4 | Single company, GAAP boundary: "What was Dow's operating margin in fiscal 2025?", every expander opened | `eff51900` | desktop | **Pass for content**: operating margin not available with the reason; pre-tax margin −6.3 % shown as a separate measure; the trace lists the filed inputs. **Two wording defects found** ("Applies to: DOW INC..", "Not computable (not computable)"), fixed in #62. See L5. |
| L5 | L4 again after #62, every expander opened | `13d2ada6` | iPhone 13 (390 px) | **Pass for #62**: "Applies to: DOW INC." (one full stop); the trace says "Not computable. No value is shown; the reason is listed below." The page is 390 px wide in a 390 px viewport, and no element of the answer extends past it. **One layout flaw found**: in the stacked input card the label broke mid-word ("XBRL conc ept") beside a long concept name. Fixed in #63; see L5b. |
| L5b | L4 again after #63, every expander opened | `be54a1b6` | iPhone 13 (390 px) | **Pass.** The input labels ("XBRL concept", "Value as filed") stay whole beside the long concept name, which wraps. One full stop after "DOW INC."; the not-computable wording is unchanged from L5. The page is 390 px wide, nothing extends past it, and the browser console is empty. |
| L1b | L1 again on the final revision `a9a47c5` | `e99ddf8f` (31 s server, 39 s on page) | desktop 1366 px | **Pass.** One availability notice with both issuers' times; the stored run has one warning (`STALE_AVAILABILITY`). 10 calculation details with 10 distinct titles. Key metrics as in L1: revenue 39,968.0 / 30,153.0, net income −2,444.0 / −738.0, operating margin not available / −1.4, total debt not available / not available, pre-tax margin −6.3 / −2.4. Browser console empty. |
| L6 | Different timestamps | L1, L2 | — | **Pass.** Dow (00:12 UTC) and LyondellBasell (00:07 UTC) are named with their own times in one sentence; the shared date is stated once. |
| L7 | No overdue notice when checks are fresh | — | — | **Blocked.** Every production issuer's last check is older than 48 hours (`03_AVAILABILITY_REFRESH.md`), and a refresh needs owner authorization. Covered by tests only (`test_no_notice_when_no_availability_check_is_overdue`, `test_without_an_overdue_issuer_nothing_is_added`). |
| L8 | A failed refresh leaves the warning visible | — | — | **Not run live.** Producing a failed refresh means running a refresh against production, which needs authorization. No failed run exists (`availability_run`: 138 succeeded, 0 failed). Covered by `test_a_scheduled_refresh_whose_sec_request_fails_does_not_clear_the_overdue_check`. The warning stays visible on every live answer above. |
| L9 | Logs | Render logs API, 00:19–01:03 UTC | — | **Pass.** 245 lines: build, then the server and UI starting at 00:21:12–20 and the old instance stopping at 00:21:24. No error or warning lines while L1–L4 ran. After #62 (00:44–00:55 UTC), 127 lines: checkout of `d5d8f5c`, startup and live; no error or warning lines while L5 ran. After #63 (00:55–01:03 UTC), 127 lines: checkout of `a9a47c5`, startup, switch-over, live; no error or warning lines while L5b and L1b ran. |

### L1 in detail: before and after

| Check | Before (`6c659a08`, on `05524f6`) | After (`cf02547e`, on `57477a8`) |
|---|---|---|
| Availability notices on the page | 2 (one per issuer, differing only in time and latest 10-Q date) | **1**, naming both issuers with their own times |
| `STALE_AVAILABILITY` warnings in the stored run | 2 | **1** |
| Each figure stated | twice (the model's sentence and an engine line) | **once** in the summary. The key-metrics table holds one cell per figure, and Calculation details lists 10 calculations under 10 distinct titles. |
| Debt | silently dropped | **stated**: "Total debt … not available" for both issuers, with the missing XBRL inputs named |
| Layout | cards only | summary → one notice → key metrics (units, Reported/Calculated, true minus sign) → missing evidence and caveats → sources by company and filing → calculation details |
| Figures | match truth | match truth (`02_METRIC_VALIDATION.md`) |

Screenshots (`screenshots/`):

* `before_live_dow_lyb_desktop.png`;
* `after_live_dow_lyb_desktop.png` (L1);
* `after_live_dow_lyb_phone.png` (L2);
* `after_live_dow_single_expanded_desktop.png` (L4);
* `after62_live_dow_single_expanded_phone.png` (L5);
* `after63_live_dow_single_expanded_phone.png` (L5b);
* `final_live_dow_lyb_desktop.png` (L1b, final revision);
* `after_harness_*` (the local harness with the truth-table fixture).

Page texts are next to them (`after_live_*.txt`).

### Observed but not changed

* L1: the model wrote one sentence that combined LyondellBasell's operating margin with Dow's missing one. The
  verifier showed it as an **unverified statement**, as designed.
* L3: the model's labelled interpretation phrased the negative margin loosely ("operating expenses exceeded its
  operating income").

Both are model-output quality; no figure or notice depends on them (`02_METRIC_VALIDATION.md`).
