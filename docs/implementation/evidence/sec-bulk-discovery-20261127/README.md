# SEC bulk discovery evidence (2026-11-27)

## `synthetic/`: SYNTHETIC TEST DATA

Everything in `synthetic/` is synthetic:

* the archive `synthetic_submissions.zip`;
* the eight catalogue outputs generated from it.

The CIKs (`00099910xx`), names, tickers and filings are invented by `tests/fakes/bulk_zip.py`.
Nothing was downloaded from SEC, so these files are **not an SEC census** and prove nothing about
the real issuer universe. They show the mechanics: the ZIP accounting, the reconciliation
identities, every eligibility tier, a hard-excluded SIC listing, an identical duplicate entry, an
invalid record, and the CSV/JSON read-back checks.

Regenerate them with:

```bash
python tools/synthetic_bulk_census.py OUT_DIR
```

Run ids, timestamps and the random 10 % spot-check sample differ between runs. The candidate set,
the master CIK set (`master_cik_set_sha256`) and the counts do not.

## Real SEC census: not produced

Live SEC egress is not authorized: owner decision A-5 is open, and the D-32 contact address is not
configured. When it is, follow `docs/runbooks/SEC_BULK_CENSUS.md`. Keep the live outputs in the
operator's evidence store, not in git.
