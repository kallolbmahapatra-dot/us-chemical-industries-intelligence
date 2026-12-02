# 09 — Remaining limitations and open decisions

## Owner decisions (not taken; papers in `decisions/`)

| Paper | Question | Current behaviour | Recommendation |
|---|---|---|---|
| D-19/A | Total debt when issuers tag finance-lease-inclusive debt | v1 unchanged: not available for Dow, LyondellBasell, Air Products; DuPont, Tronox, RPM shown with an "understated" limitation | `total_debt_v2` including finance-lease obligations, v1 retained |
| D-19/B | Consolidated vs parent-attributable net income | parent (`NetIncomeLoss`), else consolidated (`ProfitLoss`), named "including noncontrolling interests" (5 of 17 issuers) | parent, else `ProfitLoss − NCI` as formula version 2 |
| D-19/C | Cash and cash equivalents metric | no cash metric; filing text only | new group with restricted-cash variant, labelled; net debt after D-19/A |
| D-19/D | Pre-tax substitutes when operating income is not reported | automatic, labelled, `implementation_addition_pending_owner_approval` | approve as a separately named pair, labelling mandatory |

## Functional limitations

* **Model wording.** The production model (Qwen3-8B, IIT) writes the narrative. The critic removes prompt-talk,
  unsupported claims (V8 < 0.08) and restated unavailability, and qualifies weakly supported ones (0.08–0.15). It cannot make
  a vague but supported sentence more specific. Observed live quality is in `06_PRODUCTION_MODEL_VALIDATION.md`.
* **Substitute and NCI figures may be stated twice.** A model sentence plus the engine line that names the figure correctly
  (deliberate; see #56).
* **Weak-support qualifications vary with the model's wording.** When the model writes long compound sentences citing
  several passages (live Run D, Dow risks), parts match only one passage each and the sentence is shown "weakly
  supported" though each part is in the filing; with shorter sentences (Runs B and C) the same question had none.
* **Engine-only answers.** When neither model draft keeps a valid citation, a calculation question is answered from the
  engine's results alone, with a note (live: Scenario 5 turns 2 and 4 in all four runs; Celanese cash conversion in Runs A
  and C; Dow operating margin in Run C). The figures are correct; the wording is plainer.
* **Qualitative calculated statements.** A model sentence that cites a calculation but states no figure ("Eastman had the
  higher margin") is shown as unverified; only figure-bearing sentences are matched to their calculation (11-30 rule).
* **Comparisons across fiscal year-ends** use the same fiscal-year label (Linde FY2025 ending December vs Air Products FY2025
  ending September), with the "non-aligned fiscal periods" warning; the later Air Products FY2026 is not used then.
* **Outside-company recognition** uses a dated SEC registrant snapshot (2026-12-02, 7,965 names) and conservative rules: a
  one-word company name without a cue (possessive, suffix, "of", camel case) or a ticker without an explicit form (`$X`,
  `(X)`, `ticker X`, `NYSE: X`) is not recognised, and such a question is treated as industry research. Registrants that
  file only under other names, and private companies, are not in the snapshot. `tools/refresh_sec_registrants.py`
  regenerates it.
* **Filing evidence quotes** depend on retrieval returning the passage that states the figures (BM25 plus dense); when it
  does not, the answer says so instead of quoting.
* **Data freshness.** Production data was last refreshed 2026-11-30 (latest filing date 2026-11-27). The availability check
  is overdue (more than 48 hours) and every answer says so, with what that can miss. No production refresh was run in this
  task (mandate §3).
* **Coverage gaps reported as not available, never derived:** `Liabilities` not tagged by 8 of 17 representative issuers;
  operating income missing for 6 of 17; gross profit missing for 5 of 17.
* **Free hosting.** Cold starts of about 60 s after idle; answers with the production model take tens of seconds to minutes.
* **Migration 0019 and retention jobs** remain not run and not enabled while production is at revision 0018 (unchanged by
  this task).
