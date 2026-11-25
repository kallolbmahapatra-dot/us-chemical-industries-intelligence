# Ingestion fixtures — SYNTHETIC

Every file in this directory is **synthetic**. No company, CIK, accession number, figure or
sentence comes from a real SEC filing; "Synthetic Polymers Corp." is invented.

| File | Imitates | Features exercised |
|---|---|---|
| `synthetic_10k.htm` | inline-XBRL 10-K | `ix:header` inside a `display:none` div, `ix:nonNumeric` to unwrap, script/style/comment, no-break spaces, a hidden paragraph, a 13-line table of contents with hyperlinks, an item heading laid out as a one-row two-cell table, an `<h2>` item heading, an upper-case item heading, a duplicate "(continued)" heading, page breaks with page numbers, data tables with `$`/`)` cells, "Note N —" headings, an Item 10 incorporated-by-reference stub, SIGNATURES |
| `synthetic_10q.htm` | 10-Q | PART I / PART II headings with item numbers restarting in Part II, a data table |
| `synthetic_8k.htm` | 8-K | Items 2.02 and 9.01, a cover page before the first item, a singular "SIGNATURE" heading |
| `synthetic_ex99.htm` | EX-99.1 press release | heading sub-structure and a data table |
| `synthetic_ex13.htm` | EX-13 annual report | MD&A, consolidated statements and notes headings |
| `golden/*.json` | — | ING-G-01..03 golden summaries (normalized text hash, sections, chunk spans per chunker) |

The HTML files are written by `make_synthetic_fixtures.py` (run by hand, never by pytest):

```bash
.venv/bin/python tests/fixtures/ingestion/make_synthetic_fixtures.py          # rewrite
.venv/bin/python tests/fixtures/ingestion/make_synthetic_fixtures.py --check  # verify unchanged
```

The goldens are regenerated after an intended behaviour change with
`CII_UPDATE_INGESTION_GOLDENS=1 .venv/bin/python -W error -m pytest -W error tests/unit/ingestion/test_goldens.py`
and the JSON diff is reviewed before it is committed.

N §3 asks for sectioner goldens on real filings from different filing agents (ING-G-02). Those
need recorded SEC documents (P-SEC-07, live egress gate) and are not part of this directory.
