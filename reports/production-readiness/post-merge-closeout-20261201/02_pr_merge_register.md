# 02. PR merge register

VERIFIED with `gh api repos/kallolbmahapatra-dot/us-chemical-industries-intelligence/pulls/{n}` and
`git fetch origin main` on 2026-12-01 at about 22:11Z.

| PR | Purpose | State | Merged at (UTC) | Merge commit | Head at merge |
|---|---|---|---|---|---|
| [#43](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/43) | Negative migration 0019 guard regression tests | merged | 2026-12-01 20:31:26 | `e59d978af11539452dd140959df02fdbfb1019a1` | `aeb8fc0f` |
| [#44](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/44) | Main-branch CI and PostgreSQL 17 coverage | merged | 20:31:48 | `26178edd67f6c1e5fc4143829ea4fab95f1f83b6` | `4cdd91eb` |
| [#45](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/45) | Missing `.env.example` settings | merged | 20:32:10 | `adfe8aa7305448e519400cd9831e09d97caeecb4` | `36dc81a1` |
| [#46](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/46) | Retention, backup and rollback documentation | merged | 20:32:34 | `0f98aa80f841831c928f6af2898d8ca689451e0a` | `e03563d0` |
| [#47](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/47) | Final engineering stabilization report | merged | 20:32:57 | `3b8d7f4c88c4945e6e9d38a3882e333ab157aff1` | `262fdbb9` |

- **`main` HEAD:** `3b8d7f4c88c4945e6e9d38a3882e333ab157aff1` (`git rev-parse origin/main`). This equals the expected
  value. `git log origin/main` shows no commit after the #47 merge.
- **First-parent history:** `3b8d7f4` → `0f98aa8` → `adfe8aa` → `26178ed` → `e59d978`, in merge order, with no
  unexpected commits.
- **[PR #25](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/25) untouched:** open,
  `draft: true`, head `a93abf0709b32eab1aad0c72fc5dcb3bb1a234c9` (36 commits). Its last commit is dated
  2026-11-30T21:17:24Z and `updated_at` is 2026-11-30T21:17:27Z, both before any of the merges above. This closeout
  did not touch it.
- **Branches:** the merged heads (`test/0019-…`, `ci/validate-main-…`, `fix/env-example-…`, `docs/retention-backup-…`,
  `claude/zen-bardeen-bfjsyz`) still exist at their final heads. The Render-tracked branch `claude/zen-pascal-ay5u12`
  is at `53eba097`. That is five commits (four plus their merge) beyond the deployed `43322c9d`. They change only
  `docs/`, `README.md` and a comment block in `deploy/render.yaml`, no runtime code
  (`git diff --name-only 43322c9d origin/claude/zen-pascal-ay5u12`). They were never deployed (`autoDeploy: no`; see 08).
