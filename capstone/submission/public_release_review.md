# Public-release review: secret scan, private-data review and checklist

**Date:** 2026-12-03.
**Repository:** `kallolbmahapatra-dot/us-chemical-industries-intelligence`.
**Visibility:** private at the time of review (read with the GitHub API).
**Visibility was not changed.** Making the repository public is the owner's decision, and the owner has not authorized it.

## 1. Scope

* **History:** a full mirror clone of 62 branches and 66 pull-request refs, 650 commits in total.
* **Current tree:** the tracked files of branch `claude/fervent-hamilton-nwvhfz`, including the redactions in section 4.
* **Tool:** gitleaks 8.30.1, the release pinned in CI. The SHA-256 of the archive was verified against the CI pin (`551f6fc8…`).
* **Private-data review:** a pattern scan of every unique text blob in the history:
  * email addresses;
  * private keys and certificates;
  * JWTs;
  * database URLs with passwords;
  * cloud resource identifiers;
  * private and public IPv4 addresses;
  * phone numbers;
  * key-shaped tokens;
  * file names that look like secrets;
  * the largest blobs and any data-dump file types;
  * commit author and committer metadata.

## 2. Secret scan results

| Scan | Rules | Commits / files | Findings |
|---|---|---:|---:|
| History, all refs (`--log-opts=--all`) | repository `.gitleaks.toml` (default rules plus narrow allowlists) | 601 non-merge commits | **0** |
| History, all refs, with merge diffs (`--all -m`) | repository config | 644 commits | 12, all false positives (see below) |
| History, all refs | **default rules, no allowlist** | 601 commits | 26, all false positives (see below) |
| Tracked files of the current tree | repository config | every tracked file | **0** |

**Every finding was reviewed and none is a credential:**

* 13 matches are file names next to SHA-256 digests in the sealed `architecture-design/*/MANIFEST.sha256.json` files.
* 9 matches are the public SHA-256 of the committed tokenizer `config/models/bge-small-en-v1.5/tokenizer.json` (`d241a60d…`, recomputed) and the public Hugging Face revision of that file.
* The rest are synthetic test vectors:
  * accession numbers;
  * a `../../etc/passwd` traversal input;
  * a deterministic-id assertion;
  * Streamlit widget keys;
  * one AWS-shaped guardrail canary built from a sequential alphabet (`AKIAABCD…`) that sits beside `sk-abcdefghijklmnopqrstuvwxyz` in a list of key shapes the output guard must block.

The 12 merge-diff matches are those same values, shown again under merge commits. The repository's allowlist pins exact commits, so these show under the merge SHAs.

**Other secret checks:**
* No `.env`, `.pem`, `.key`, `.p12`, credentials or token file was ever committed; `.env.example` is the only env file.
* No JWT appears anywhere in history.
* Every database URL with a password is a test fixture: placeholder passwords such as `{DUMMY}` on `example`, `invalid` or `localhost` hosts.

## 3. Private-data review findings

| # | Finding | Where | Risk if public | Status |
|---|---|---|---|---|
| P1 | **A personal email address** (an `outlook.com` address used as the SEC User-Agent contact) | current tree: `reports/D32_SEC_USER_AGENT_CONTACT_20261123.md` and the default value in `tools/reconcile_financials.py`; also in history | personal data published | **Removed from the current tree** in this branch: redacted in the report, and the tool now requires `CII_SEC_USER_AGENT_EMAIL`. **History still contains it.** Owner decision O2. |
| P2 | **The owner's personal email address** (`gmail.com`) as git author/committer on 608 author/committer fields | commit metadata, all history | personal data published with every commit | Cannot be changed without rewriting history. Owner decision O3. |
| P3 | Supabase project reference (an infrastructure identifier, not a credential) | 5 files under `docs/verification/` | discloses the project's API host name; access still needs keys, and row-level security applies | Owner decision O4 |
| P4 | Render service id (an identifier, not a credential) | `deploy/render.yaml` and 8 files under `docs/verification/` | identifies the service; deploys need the owner's API key | Owner decision O4 |
| P5 | Qdrant Cloud cluster host name | history only: `.env.example` in two commits of 2026-11-25 (`bd93f3b`, `88edbba`); not in the current tree | discloses the cluster host; access needs the API key | Owner decision O3 (history) |
| P6 | IIT inference endpoint (a public IP and ports, course-provided, key-protected) | `.env.example`, the `cii/config.py` default and docs | discloses a course-provided host | Owner decision O5: check the course's policy on publishing it |
| P7 | Phone numbers | SEC submissions fixtures (company business numbers published by SEC), plus `555`-prefixed numbers in redaction tests | none: public SEC data and fictitious test numbers | No action |
| P8 | Visitor data | none found: no visitor IPs, session ids or third-party questions in docs or fixtures. Screenshots under `docs/` were produced by headless-browser automation of the public site. | — | Screenshots were not reviewed one by one (O6) |

## 4. Changes made in this branch

* `reports/D32_SEC_USER_AGENT_CONTACT_20261123.md`: the contact address is replaced by a note that it lives only in the deployment environment.
* `tools/reconcile_financials.py`: there is no longer a default contact address. The tool exits with a clear message unless `CII_SEC_USER_AGENT_EMAIL` is set.

No history was rewritten, no branch was force-pushed and the repository visibility was not changed.

## 5. Owner decisions before making the repository public

| # | Decision | Options |
|---|---|---|
| O1 | Publish at all, and when | keep private and share access with evaluators (no further work), or make public after O2–O6 |
| O2 | The personal SEC contact address in history (P1) | accept it (it is sent to SEC in every request's User-Agent anyway), or rewrite history (for example with `git filter-repo --replace-text`) **before** publishing. Rewriting changes every SHA cited in the reports, breaks open PRs and needs a force-push of every branch. |
| O3 | The personal author email (P2) and the Qdrant host in history (P5) | accept them, or rewrite history (the same costs as O2). For future commits, use GitHub's no-reply address (Settings → Emails → "Keep my email addresses private"). |
| O4 | Infrastructure identifiers in docs (P3, P4) | accept them (they are not credentials), or replace them with placeholders in the current tree; that is a docs-only change |
| O5 | The IIT endpoint (P6) | confirm that the course allows publishing it, or replace it with a placeholder and document it as course-provided |
| O6 | Screenshots | review `docs/**/screenshots/*` and `docs/ui/screenshots/*` by eye for anything personal (browser chrome, notifications) |

## 6. Public-release checklist

- [x] Full-history secret scan with the pinned gitleaks: 0 findings with the repository config; every default-rule finding reviewed and classified as a false positive.
- [x] The tracked current tree scanned: 0 findings.
- [x] CI's security job (gitleaks over history plus working tree, and `pip-audit`) passed on commit `7943bae` (run 47154358769).
- [x] No secret files and no JWTs in history; the database URLs are test fixtures.
- [x] The personal contact address is removed from the current tree.
- [ ] O2 / O3: decide whether to rewrite history for the personal addresses and the Qdrant host. If rewriting: work on a fresh mirror, re-run this review afterwards, and update the SHAs cited in the reports.
- [ ] O4 / O5: decide on the infrastructure identifiers and the IIT endpoint in the current tree.
- [ ] O6: eye-review the screenshots.
- [ ] Confirm that the production credentials have never been in the repository (this review found none). As routine hygiene before publication, consider rotating them: the Supabase database passwords, the S3 keys, the Qdrant API key and the IIT keys.
- [x] Enable GitHub secret scanning and push protection on the repository. These are free for public repositories. *(Done by the owner; verified enabled on 4 December 2026, §9.)*
- [ ] Check the branch protection on `main` before inviting outside contributors.
- [ ] Add a licence file if the code is to be reusable. There is none at present.
- [x] Make the repository public. **Only the owner does this**, after the boxes above are ticked. *(Done by the owner on 4 December 2026, §8.)*

## 7. Re-run of 2026-12-03, 21:10–21:45 UTC (owner authorized publication after a clean review)

The owner's instruction of 2026-12-03 authorizes making the repository public once this review is clean. The review was repeated independently on a fresh mirror clone (130 refs, 668 commits):

| Check | Result |
|---|---|
| gitleaks 8.30.1 (archive SHA-256 verified against the CI pin), full history, repository config | 618 commits scanned, **0 leaks** |
| gitleaks over the tracked tree of `6d806a1` (`git archive`, so no untracked `.venv`) | 11 matches, all public SHA-256 digests: the tokenizer digest (`d241a60d…`, recomputed from `config/models/bge-small-en-v1.5/tokenizer.json`) in the workflow, `tools/local_census.py` and the model README, and file digests in the sealed `architecture-design/*/MANIFEST.sha256.json` |
| **Every production credential value**, read in memory from the Render service and never printed, searched as bytes in all 3,185 blobs of the history and in every commit message: both database passwords and role names, the Qdrant, IIT chat and IIT embedding API keys, both S3 keys, the session HMAC key | **none found** |
| Non-credential identifiers in the same search | the SEC User-Agent contact address (3 history blobs; already removed from the tree, P1), the Qdrant host name (1 history blob, P5), the Supabase project reference (12 blobs, P3) |
| Owner of the personal addresses | the SEC contact address and the commit-author address are both the owner's own (checked by comparing name tokens; the values were not displayed) |
| Screenshots (O6) | a sample of 26 of the 189 tracked images across every evidence folder was inspected: application pages from headless automation only, with no browser chrome, notification, account name or personal data |

**Verdict:** no credential or third-party personal data is exposed. What remains public on release is the owner's own contact addresses and non-credential infrastructure identifiers (P1–P6), which the owner's instruction accepts by authorizing publication without a history rewrite.

**Visibility change: not applied by the agent.** `PATCH /repos/{owner}/{repo}` with `private=false` was refused by this session's GitHub proxy ("Repository settings writes are not permitted through this proxy", HTTP 403). The owner makes the change: Settings → General → Danger Zone → Change repository visibility → Public. After it, enable secret scanning and push protection (Settings → Code security; free for public repositories), and consider rotating the production credentials as routine hygiene.

## 8. Publication-state addendum — 4 December 2026

The repository owner changed repository visibility to public on 4 December 2026. The repository was subsequently verified signed out with HTTP 200. The historical statement in §7 that the agent did not apply the visibility change remains accurate as a record of that earlier action; it does not describe the current visibility.

The security and privacy review in §7 remains the evidence supporting the publication decision. Its scope and limitations should be read precisely:

- The configured gitleaks history scan reported zero findings across 618 commits. The current-tree scan's 11 reported matches were identified as public SHA-256 digests, not credentials.
- Production credential values were searched against all 3,185 blobs and commit messages and were not found in that review.
- The review did identify owner-controlled personal metadata and non-credential infrastructure identifiers in history. The owner's publication decision accepted those residual disclosures; no history rewrite was performed.
- The screenshot review was a sample of 26 of 189 images, not a full review of all screenshots.
- GitHub secret scanning and push protection were still disabled at the last settings check. Enabling both remains an owner action.
- The earlier review recommends routine credential rotation. Any credentials pasted into a conversation should be rotated; this is separate from the finding that no production credential value was found in the searched repository history.

**Current verdict:** repository publication is complete. This does not mean all repository-hardening actions are complete. Turn on secret scanning and push protection, review branch protection before inviting contributors, and add a licence if the code is intended for reuse.

## 9. Release closeout check — 4 December 2026, 07:51 UTC

Read from the repository settings API (`GET /repos/kallolbmahapatra-dot/us-chemical-industries-intelligence`, field `security_and_analysis`), read only:

| Setting | State |
|---|---|
| Visibility | **public** |
| Secret scanning | **enabled** |
| Secret scanning push protection | **enabled** |
| Secret scanning for non-provider patterns | disabled |
| Secret scanning validity checks | disabled |
| Dependabot security updates | disabled (Dependabot alerts are also disabled) |
| Branch protection on `main` | none configured (`GET …/branches/main/protection`: "Branch not protected") |

This supersedes the statements in §7 and §8 that secret scanning and push protection were disabled: the owner has enabled both. The secret-scanning **alert list** cannot be read by this project's automation (the session's GitHub proxy refuses that API path), so whether GitHub raised any alert after enabling scanning is the owner's check: Security → Secret scanning. CI's own security job (gitleaks over the full history plus the working tree, and `pip-audit`) passed on `main` at `d9add90` (run 47292114305).

Remaining optional hardening, not a submission blocker: Dependabot alerts, branch protection on `main` before inviting contributors, and a licence file if the code is meant for reuse.

