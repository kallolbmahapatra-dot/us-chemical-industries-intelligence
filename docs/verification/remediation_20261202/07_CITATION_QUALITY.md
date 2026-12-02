# 07 — Citation quality

## What is checked

Every citation goes through the citation validator (H §8.2, V1–V8) before it is shown:

* V1–V5 label, filing registry, issuer in scope, archive URL verification, chunk text hash;
* V6 every number of a citing sentence equals the cited text or a cited fact / calculation input or output;
* V7 every factual sentence has a valid citation;
* V8 content-word Jaccard between the sentence and the best-matching sentence of the cited passage (below 0.15:
  `weak_support`).

Changes in this remediation (`02_DEFECT_REGISTER.md`):

* the V8 score is carried per citing sentence (`CitationValidation.support`, additive) and used by the critic: below
  0.08 a claim is sent back once and then removed; 0.08–0.15 is kept and visibly qualified; figures checked by V6 are
  exempt (R-03);
* evidence requests quote the verbatim sentence or table row that states the company's figures, validated like any
  sentence; a quote carries its own check (R-08, R-20);
* a calculated figure is stated once, with its calculation summary and trace (R-15).

## Live results (Run A, 40 turns, production model)

From the run records (`cii.answer_evidence`, cited rows only):

| Evidence kind | Cited | Valid | Weak support | Invalid |
|---|---|---|---|---|
| Calculation | 44 | 44 | 0 | 0 |
| Filing text | 16 | 13 | 3 | 0 |

The three weakly supported filing-text citations were shown qualified ("At least one supporting excerpt is only weakly
matched"): two model sentences (Dow risks, Linde revenue evidence) and one verbatim quote whose status came from the
sentence it replaced (fixed, R-20). No invalid citation was shown.

Every calculation behind the live answers was compared with SEC data: 38 distinct results (issuer, metric, period), of
which 36 equal their truth-table row (status and value; amounts exactly, ratios to 1e-20) and 2 lie outside the table and
were recomputed from SEC Company Facts — Linde current ratio at 2026-09-30 (13,416 / 15,643 = 0.8576, 10-Q
0001628280-26-068079) and Air Products FY2025 operating cash-flow margin (3,256.8 / 12,037.3 = 27.06%, 10-K
0000002969-25-000055). No mismatch.

Filing quotes observed live: Dow Item 8 "| Income (loss) before income taxes | (2,511) | 1,600 | 656 |"; Eastman Item 7
"| Sales | $8,752 | $9,382 | (7)% |"; LyondellBasell Item 7 "| Sales and other operating revenues | $30,153 | $33,394 |
$33,336 |"; LyondellBasell MD&A "total debt, including current maturities, was $12,938 million" (model sentence citing the
passage).

Run B results are appended in `06_PRODUCTION_MODEL_VALIDATION.md`.
