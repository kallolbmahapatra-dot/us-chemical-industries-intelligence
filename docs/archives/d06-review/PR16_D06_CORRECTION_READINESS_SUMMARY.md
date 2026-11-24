# PR #16 D06 Correction Review — Readiness Summary

**Disposition: NOT READY TO APPLY.** This is an offline correction-baseline summary, not an approval of D06 or the proposed patch.

## Provenance
- PR #16 reviewed head: `8b0382bc0a6601c54db3d403c67f9c518fc2a9b8`
- Supplied `PR16_D06_REVIEW_PACKAGE.zip` SHA-256: `f1bc99ed367163173655d3222aa6303c9c76db5d70ae8ce2a9a39c3a7749b219`
- Reconstructed patch SHA-256: `593121d6fa2756c80a86d1f8a4cf126882763b4c725b6ca49f271fa20837a250`
- Package contains correction review, reconstructed patch, correction specification, acceptance tests, baseline runs, independent evidence and Sonnet material.
- The ZIP and raw evidence are not included in this Git commit; hashes are retained for integrity/provenance.

## Correction specification
The supplied specification enumerates 22 corrections:
- 5 blocking;
- 7 should-fix;
- 10 minor.

It defines 49 tests:
- 31 must-pass-after-correction tests fail against the baseline;
- 18 pinned-contract/constraint/known-limit tests pass against the baseline;
- the same stated outcome is reported for Python 3.12.3 and 3.13.18.

These are baseline findings, not proof that the reconstructed patch fixes them.

## Principal blocking themes

1. **Comparator cross-check is incorrectly framed.** The test compares too many identifiers while requesting a smaller k. Correct the test's comparison scope rather than weakening the comparator; preserve the `TOO_MANY_RESULTS` constraint.
2. **Mutation audit validity is insufficient.** The audit needs an unmutated control and mutants retargeted to the actual implementation. A sandbox that does not validate the real comparator cannot establish mutation resistance.
3. **New modules lack sufficient in-tree tests.** Tests should directly import the new modules and port the required reviewed test cases into the repository.
4. **Plan/specification wording and tolerance readiness need correction.** Resolve the named B-4 issue rather than silently changing the tolerance or treating it as ready.
5. **Remaining owner questions are not closed.** The review identifies three approval questions: scope/evidence for the HNSW acceleration claim (S-7); whether replan checking and pinned sealing are mandatory (S-4); and tolerance value/name readiness wording (B-4).

## Additional technical review points
- Row-to-unit binding is not represented adequately in the original conformance contract.
- Duplicate-vector handling and comparator validation require stronger logic; NaN, reversed ordering, extra results and invalid tolerance cases were identified.
- An HNSW proof must establish that ANN was actually used; recall=1 alone cannot distinguish an exact scan. Relevant configuration/optimizer/segment evidence must be accounted for.
- A reconstructed patch must be built against the exact PR #16 head, not an inferred or moved head.
- No Qdrant server/client integration test or real retrieval evaluation is evidenced by this package. Synthetic and offline tests are mechanism evidence only.

## Required next action

1. Preserve this package unchanged.
2. Build a corrected patch on exact PR #16 head `8b0382bc0a6601c54db3d403c67f9c518fc2a9b8`, implementing the correction specification's blocking items.
3. Run the specified tests and reproduce the claimed results from the corrected tree.
4. Obtain independent review before touching PR #16.
5. Keep D06 open; no owner decision or physical-layout approval is implied.
