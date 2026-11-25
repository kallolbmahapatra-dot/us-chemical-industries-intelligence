# SEC fixtures (synthetic)

Every file in this directory is **synthetic**. The issuers, CIKs (`0009990001`, `0009990002`,
filing agent `0009990099`), accession numbers, names, numbers and document contents are invented
for tests; none of them is an SEC record and none was downloaded from SEC. The files reproduce
only the *shape* of the real EDGAR resources, with the real field names and layout observed in the
architecture evidence (E-16 submissions JSON, E-03/E-04 Company Facts, E-29/E-31 index-headers
pages):

| File | Shape of |
|---|---|
| `submissions_CIK0009990001.json` | `https://data.sec.gov/submissions/CIK##########.json` (10-K, 10-K/A, 10-Q, 8-K items, NT 10-K, an agent-filed 8-K, a co-registrant 8-K, an untracked DEF 14A with an empty `reportDate`) |
| `submissions_CIK0009990002.json` | the co-registrant's submissions (lists the shared 8-K only) |
| `CIK0009990001-submissions-001.json` | a `filings.files[]` page (filings older than one year) |
| `companyfacts_CIK0009990001.json` | an excerpt of `.../api/xbrl/companyfacts/CIK##########.json` |
| `0009990099-26-000040-index-headers.html` | an index-headers page with one FILER (agent-filed: the accession prefix is not a filer) |
| `0009990001-26-000050-index-headers.html` | an index-headers page with two FILER sections (co-registrant submission) |
| `0009990001-26-000010-index-headers.html` | the index-headers page of the 10-K (one FILER; primary document `syn-20251231.htm`) |
| `0009990001-26-000030-index-headers.html` | the index-headers page of the 10-Q (one FILER; primary document `syn-20260331.htm`) |
| `syn-20251231.htm` | a primary document stub |

`tests/e2e_offline` serves the synthetic 10-K and 10-Q of `tests/fixtures/ingestion` as the
primary documents named in the two header pages above (the stub is too short for the quality gates).

The tests that port the architecture reference model (`tests/acceptance/`) use the real CIKs that
the reference tests use (E-30, E-31) with simulated probe responses, exactly as the reference does.
