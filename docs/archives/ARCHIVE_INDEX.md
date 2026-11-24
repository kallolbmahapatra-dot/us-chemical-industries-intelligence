# Capstone Review Evidence Archive

**Purpose:** Preserve review artifacts and decision context without merging UI implementation code, changing sealed architecture, or implying approval of any proposed design.

**Archive branch:** `archive/capstone-review-evidence-20261125`  
**Base:** `main` at branch creation.  
**Created:** 2026-11-25 (UTC date as recorded in the work session).

## Scope and status

This is a preservation and decision-support branch only. It is not an integration branch and does not approve:
- the Streamlit UI branch or any UI-to-architecture transfer;
- any open owner decision (OD-01 onward);
- D06 dense-unit serialization, physical layout, or Qdrant implementation;
- provider, database, deployment, or production operations.

Existing working branches remain untouched. No PR is opened by this archive action.

## Source snapshots and provenance

### UI workstream
- UI implementation branch: [`claude/clever-noether-d0dzb6`](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/tree/claude/clever-noether-d0dzb6)
- UI-04–06 remediation report at reviewed head: [`63980003289a1841230818b4aa7896958c790241`](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/blob/63980003289a1841230818b4aa7896958c790241/docs/ui/UI-04_TO_UI-06_REMEDIATION_REPORT.md)
- UI development guide: [`DEVELOPMENT.md`](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/blob/claude/clever-noether-d0dzb6/docs/ui/DEVELOPMENT.md)
- Evidence and screenshots remain on the UI branch under `docs/ui/evidence` and `docs/ui/screenshots/ui-04-06`; tests remain under `tests`.
- The separately supplied QA evidence bundle is an external review artifact, not a GitHub branch artifact. Its ZIP SHA-256 is `24d0f893f1d8d3b35c0c75225392eb770e30dc8dbf68a71778d0d9aa0010a9ab`.
- QA bundle contents include the baseline `b8b03ec` and reviewed `6398000` evidence tarballs. The 6398000 acceptance addendum records a **FAIL** verdict; it must not be summarized as a passing UI release.

### UI integration blueprint
- Supplied complete blueprint ZIP SHA-256: `468ce91f0a4bcf848f036583f8ccdcaf6522e6a490aa8fceb132142b46c6c45d`.
- It contains the original v1 blueprint, Addendum 1, preservation archives, manifests, scripts, and evidence-v2.
- Original v1 document SHA-256: `e518cf3d5f2d4956884ba45320a8529345c48410041035a3b3284ad2c06ba984`.
- The original v1 document is immutable historical evidence; Addendum 1 is a dated supplement, not a silent rewrite of v1.

### D06 / PR #16 review package
- Supplied `PR16_D06_REVIEW_PACKAGE.zip` SHA-256: `f1bc99ed367163173655d3222aa6303c9c76db5d70ae8ce2a9a39c3a7749b219`.
- Reconstructed correction patch SHA-256: `593121d6fa2756c80a86d1f8a4cf126882763b4c725b6ca49f271fa20837a250`.
- The package's review conclusion is that the reconstructed patch is a correction baseline, **not ready to apply**. The correction baseline has not been accepted or run as a corrected PR patch. D06 remains open.

## Findings that must remain visible

### UI integration
1. The UI branch is standalone; it is not merged into `main`.
2. Merge-tree collisions remain against the architecture base: `README.md`, `cii/__init__.py`, and `pyproject.toml`.
3. UI QA at `6398000` is **FAIL**, with blockers including Markdown autolink behavior, startup exception handling, incorrect session-expiry error mapping, and monotonic-clock-sensitive tests. The QA report also records identity placeholder and merge-conflict concerns.
4. Earlier integration analysis identifies contract/API mismatches, including CIIError call-shape differences, enum casing, packaging/dependency conflicts, and network-import policy differences.
5. OD-01 (integration base/order), OD-02/OD-25 (provisional UI types and archive CIK ownership), OD-03–08 (kernel conventions, packaging, boundaries and demo placement), and OD-23–29 remain owner decisions. This archive does not close them.

### D06
1. Option B (multivector/MaxSim) is the first investigation direction, not an approved final physical layout.
2. Minimum splitting and explicit over-limit handling are investigation requirements; tokenizer, budget, serializer, boundaries, completeness, and lexical-only eligibility remain unresolved.
3. The reconstructed patch is not to be applied until the exact PR #16 head is used, all blocking corrections are implemented, required tests are run, and independent review passes.
4. No Qdrant integration/live test is evidenced by the offline package.

## Archive limitations

The original ZIP/TAR bundles were supplied as review attachments. Their hashes and contents were inspected in the working session, but this commit does not claim that the binary bundles themselves have been uploaded to GitHub. The UI implementation evidence that already exists on its own branch is linked above. Textual source artifacts and reproducibility materials should be added to this archive branch as separate, provenance-preserving commits; binary bundles should be attached or uploaded separately if byte-for-byte in-repository preservation is required.

## Next action

Resolve OD-01 with an explicit owner decision on the integration base and sequencing of PR #5 / PR #9 before any UI transfer or M2/M3 vertical-slice implementation continues. See `NEXT_STEP_OD01_INTEGRATION_BASE_DECISION.md`.
