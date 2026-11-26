"""Evaluation harness (F §2.9 row 11; L §1-§6; N EV-U-01 … EV-U-07).

Pure, deterministic building blocks of the M6/M8 evaluation protocols:

* ``dataset``: the frozen 80-case dataset and the owner-approved errata overlay, applied at load
  time (the base file is never edited; its SHA-256 is recorded);
* ``metrics``: Recall@k, MRR@10, any-hit@10 (span overlap and quote containment, L §5), refusal
  precision/recall (incl. the CII-US-078 rule), calculation accuracy, citation validity, Wilson
  intervals, paired bootstrap and the exact sign test;
* ``freeze``: the runner's fail-fast pre-checks of the held-out lock and the freeze (EV-U-05) and
  the mapping of the database SQLSTATEs ``CIE01`` … ``CIE06`` to ``EVAL_*`` codes. The database
  guards of migration 0014 remain the enforcement boundary;
* ``selection``: the pre-registered dev-only selection rules (H §2.2 step 5 for the chunker and
  retriever; L §3.2 for the prompting strategy) that never read held-out metrics (EV-U-06) and
  refuse robustness runs (EV-U-07, QU-D-11 rule H9);
* ``retrieval_experiment``: the chunker x retriever grid runner of L §3.1 over any ranked
  retriever, and the selection report;
* ``robustness``: the custody and partition controls of the owner-selected 220-case robustness
  suite (QU-D-11; allocation 28 / 60 / 132), which never replaces the 80-case core evaluation.

Nothing here calls a model, an index or the network, and nothing here may score held-out cases
outside a freeze. Results computed by these functions on synthetic fixtures are harness tests,
never corpus-quality evidence.
"""
