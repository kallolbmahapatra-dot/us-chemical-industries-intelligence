# UI Acceptance Review — 6398000 Evidence Summary

**Disposition: FAIL.** This summary preserves the important findings from the supplied UI QA evidence bundle. It is not a replacement for the raw evidence and does not authorize UI transfer.

## Provenance
- UI branch: `claude/clever-noether-d0dzb6`
- Reviewed head: `63980003289a1841230818b4aa7896958c790241`
- Baseline: `b8b03ec`
- Supplied QA ZIP SHA-256: `24d0f893f1d8d3b35c0c75225392eb770e30dc8dbf68a71778d0d9aa0010a9ab`
- ZIP contains baseline evidence tarball, 6398000 re-verification tarball, original acceptance matrix and 6398000 addendum.
- The archive itself is not included in this Git commit; its exact hash is retained here.

## Blocking findings recorded by the acceptance addendum

1. **Autolinks remain live in model-controlled text.** Underscore-wrapped URLs and bare email addresses can become links. The Markdown escaping path also affects URLs in filing quotes, warnings, refusals and questions, and may mangle code spans. This is a trust-boundary issue: model text must not be able to create app-owned navigation or misleading trusted presentation.
2. **Startup failure is not safely handled.** A startup exception can surface as a generic Streamlit error element.
3. **Session expiry maps to the wrong error.** The UI can display `INPUT_INVALID_ISSUER` instead of a session-expired state.
4. **UI-06 tests are clock/uptime-sensitive.** Six tests fail when monotonic clock is forced below 300 seconds and pass after the assumed uptime threshold. The fixture uses a zero timestamp rather than a controlled relative clock.
5. **Integration conflicts remain.** The reviewed tree still conflicts with the architecture base in `README.md`, `cii/__init__.py`, and `pyproject.toml`.
6. **Identity placeholder remains.** The QA addendum notes `anon:streamlit`; do not treat this as an approved identity model.

## Additional details and limits

- The addendum reports 501 tests passing under normal and shifted-clock runs, but six fail under the low-monotonic-clock condition. The 501 count is not, by itself, independent acceptance.
- Archive CIK validation is mostly exercised, but `validated_sec_url` raises for empty or nonnumeric CIK. Missing archive CIK and failed-validation citations withhold links in the tested cases.
- Legitimate financial dollar values and units pass the recorded tests.
- A status-service failure pauses chat in the observed behavior; this is a reliability/product decision that needs explicit acceptance, not an automatic defect classification.
- Evidence is read-only and does not establish browser compatibility across all engines or accessibility completeness beyond the recorded runs.

## Required disposition

- Keep the UI branch standalone.
- Fix and independently retest the blockers above before proposing transfer.
- Re-run the full suite with a deterministic monotonic-clock fixture, including a low-uptime environment.
- Do not waive the integration conflicts by merging the full UI branch.
- Keep OD-01 and the remaining UI owner decisions open until explicitly resolved.
