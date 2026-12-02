# 08 — Deployment evidence

## PRs merged in this remediation (kallolbmahapatra-dot/us-chemical-industries-intelligence)

| PR | Content | Tested head | Merge commit on `main` | Merge tree = tested head | CI on head | CI on merge commit |
|---|---|---|---|---|---|---|
| #52 | 6.1, 6.4, 6.5 answer quality | `1e0dda4` | `feefc25` | yes | success | push run 46940566427 success |
| #53 | 6.2 outside-catalogue companies | `f93f979` | `a84986a` | yes | success | dispatch run 46944886758 success; push run 46945274785 success |
| #54 | 6.3 filing evidence, 6.6 freshness wording | `b1299d2` | `fc7140e` | yes | success | push run 46947650682 success |
| #55 | 6.7 truth table, debt understatement, ten-turn test, R-13 | `45554d5` | `316ee36` | yes | dispatch 46948155811, PR 46949244129 success | push run 46950935784 success |
| #56 | 6.5 figures stated once | `f7da81d` | `33333de` | yes | dispatch 46952561008, PR 46952529513 success | push run 46953770553 success (unit, PostgreSQL 16 and 17, security scans, production image) |
| #57 | live defects of `33333de` (R-16 … R-23) | `3015486` | `2debff5` | yes | dispatch 46964329470, PR 46963494320 success | push run 46965397995 success (all five jobs) |
| #58 | live defects of `2debff5` (R-24, R-25) | `036d7ce` | `89b35ff` | yes | dispatch 46970779239, PR 46970785306 success | push run 46971912111 success (all five jobs) |
| #59 | live defect of `89b35ff` (R-26) | `8665463` | `05524f6` | yes | dispatch 46980253990, PR 46980261851 success | push run 46981352443 success (all five jobs) |

Every merge was a merge commit pinned to the tested head SHA. PR #48 was left untouched and PR #25 kept as a draft.

## Deployment gate for deployment 1 (all met before deploying; deployments 2–4 have their own gates below)

* `main` = `33333dee5fcd6a0734785daadcc64491d362881a`, CI green on the merge commit.
* Full suite on the head: 6,608 passed, 0 failed, 0 skipped (PostgreSQL 17.12, `-W error`); ruff, strict mypy, OpenAPI and
  contract snapshot checks, `uv lock --check` pass.
* Local real-data acceptance on the head: all scenarios behave as expected (`05_ACCEPTANCE_RESULTS.md`).
* No change under `db/` since the previously deployed `ebfc857`; no migration runs on deploy; migration 0019 not run.
* No sealed architecture file, ADR, evaluation dataset, concept group or metric definition changed.
* No known unresolved material application defect. Open owner decisions (D-19/A–D) are documented, not defects.

## Deployment 1 (existing Render procedure, ADR-0019)

| Step | Evidence |
|---|---|
| Deploy branch fast-forwarded | `claude/zen-pascal-ay5u12`: `ebfc857` → `33333dee5fcd6a0734785daadcc64491d362881a` (fast-forward) |
| Deploy triggered | 2026-12-02T19:41:52Z, `POST /v1/services/srv-dc4p0q4ipgvc738euof0/deploys {"commitId": "33333de…"}` |
| Deploy | `dep-dc8790e8bjmc73cluadg`, created 19:41:53Z, **live** 19:43:16Z, commit `33333dee5fcd6a0734785daadcc64491d362881a` |
| Rollback target | `dep-dc85086i0phs738evg30` (commit `ebfc857`) |
| Service settings | unchanged: auto-deploy off, free plan, not suspended; no new paid resource |

## Deployment 2 — after PR #57

Gate: `main` = `2debff5b37fa86237ff0ad1ec53d47d03a4fa116`, merge tree equal to the tested head `3015486`; CI green on the
merge commit (run 46965397995); full suite on the head 6,615 passed, 0 failed, 0 skipped; ruff, strict mypy, contract
checks pass; no change under `db/` or to sealed files since `33333de`.

| Step | Evidence |
|---|---|
| Deploy branch fast-forwarded | `claude/zen-pascal-ay5u12`: `33333de` → `2debff5b37fa86237ff0ad1ec53d47d03a4fa116` |
| Deploy triggered | 2026-12-02T20:42:59Z, `POST …/deploys {"commitId": "2debff5…"}` |
| Deploy | `dep-dc885l6tlv9c73endgv0`, created 20:43:00Z, **live** 20:44:19Z, commit `2debff5b37fa86237ff0ad1ec53d47d03a4fa116` |
| Rollback target | `dep-dc8790e8bjmc73cluadg` (`33333de`), then `dep-dc85086i0phs738evg30` (`ebfc857`) |
| Health / logs | HTTP 200 in 0.39 s; no error, exception, traceback or critical lines since 20:44:00Z |
| Database revision / index | `0018`; `c2_v1_e2` active, 17,323 points (unchanged) |

## Deployment 3 — after PR #58

Gate: `main` = `89b35ff278f1ff7e5747faf51dc2a97f7e6fdead`, merge tree equal to the tested head `036d7ce`; CI green on the
merge commit (run 46971912111); full suite on the head 6,615 passed, 0 failed, 0 skipped; ruff, strict mypy, contract
checks pass; no change under `db/` or to sealed files since `2debff5`.

| Step | Evidence |
|---|---|
| Deploy branch fast-forwarded | `claude/zen-pascal-ay5u12`: `2debff5` → `89b35ff278f1ff7e5747faf51dc2a97f7e6fdead` |
| Deploy triggered | 2026-12-02T21:18:54Z, `POST …/deploys {"commitId": "89b35ff…"}` |
| Deploy | `dep-dc88mftg1s2s7393ikig`, created 21:18:55Z, **live** 21:20:25Z, commit `89b35ff278f1ff7e5747faf51dc2a97f7e6fdead` |
| Rollback targets | `dep-dc885l6tlv9c73endgv0` (`2debff5`), `dep-dc8790e8bjmc73cluadg` (`33333de`), `dep-dc85086i0phs738evg30` (`ebfc857`) |
| Health / logs | HTTP 200 in 0.40 s; no error, exception, traceback or critical lines since 21:20:00Z |
| Database revision / index | `0018`; `c2_v1_e2` active, 17,323 points (unchanged) |
| Service settings | branch `claude/zen-pascal-ay5u12`, auto-deploy off, free plan, not suspended (unchanged) |

## Deployment 4 — after PR #59 (the deployed version)

Gate: `main` = `05524f6e906182ad17b21fae51483f217c9d2ddb`, merge tree equal to the tested head `8665463`; CI green on the
merge commit (run 46981352443); full suite on the head 6,615 passed, 0 failed, 0 skipped; ruff, strict mypy, contract
checks pass; no change under `db/` or to sealed files since `89b35ff`.

| Step | Evidence |
|---|---|
| Deploy branch fast-forwarded | `claude/zen-pascal-ay5u12`: `89b35ff` → `05524f6e906182ad17b21fae51483f217c9d2ddb` |
| Deploy triggered | 2026-12-02T22:11:34Z, `POST …/deploys {"commitId": "05524f6…"}` |
| Deploy | `dep-dc89f5om7kps73dhovmg`, created 22:11:35Z, **live** 22:12:59Z, commit `05524f6e906182ad17b21fae51483f217c9d2ddb` |
| Rollback targets | `dep-dc88mftg1s2s7393ikig` (`89b35ff`), `dep-dc885l6tlv9c73endgv0` (`2debff5`), `dep-dc8790e8bjmc73cluadg` (`33333de`), `dep-dc85086i0phs738evg30` (`ebfc857`) |
| Health / logs | HTTP 200 in 0.39 s; no error, exception, traceback or critical lines since 22:12:30Z |
| Database revision / index | `0018`; `c2_v1_e2` active, 17,323 points (unchanged) |
| Service settings | branch `claude/zen-pascal-ay5u12`, auto-deploy off, free plan, not suspended (unchanged) |

## Post-deploy validation of deployment 1 (read-only)

| Check | Result |
|---|---|
| Health | HTTP 200 in 0.43 s |
| Runtime logs since 19:43:00Z | no error, exception, traceback or critical lines |
| Database revision | `0018` (unchanged) |
| Serving index | `c2_v1_e2`, `cii_prod_c2_v1_e2`, active, 17,323 points, `BAAI/bge-small-en-v1.5` (unchanged) |
| Production data | not modified; no refresh, migration, retention job or Qdrant change was run |
| Live application validation | `06_PRODUCTION_MODEL_VALIDATION.md` |
