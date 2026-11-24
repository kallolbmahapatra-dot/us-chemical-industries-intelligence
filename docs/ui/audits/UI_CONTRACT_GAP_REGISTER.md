# UI-01 Contract, Service, Policy, Security and Behaviour Gap Register

**Document:** `docs/ui/audits/UI_CONTRACT_GAP_REGISTER.md`
**Status:** AUDIT AND PROPOSAL. This register approves nothing, changes no architecture and authorizes no live integration. Every "required change" is a recommendation to the named approver.
**Audit date:** 2026-11-24
**Audit branch:** `docs/ui-contract-gap-audit-20261124` (from `feat/amb08-qdrant-reconciliation`)

| Subject | Reference audited |
|---|---|
| UI-01 implementation | branch `claude/clever-noether-d0dzb6`, commit `accf63d70b215a46e2d069e8e088ef12f4d4b64f` (76 files, +11,837 lines, based on `main` `b199ec4`). Not modified by this audit. |
| Governing architecture | `architecture-design/v0.9.3/` as present on `feat/amb08-qdrant-reconciliation`, commit `5963dbd3177859f4acf8ea6ead2f05c74cc40135` (the directory is unchanged from `main`). |
| Base-branch decision records | `docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/` on the same commit (read for decisions that touch the UI). |

**Reference notation.** `UI:` = file at UI commit `accf63d`; `ARCH:` = `architecture-design/v0.9.3/`; `BASE:` = file on the base branch. `path:n` is a 1-based line number at those commits.

**How findings were established.** Source files, tests and the implementation report were read directly. The UI suite was re-run from the UI branch's lock file (`uv sync`, `uv run pytest`: **219 passed**, matching the report). Findings marked **[executed]** were additionally reproduced with throw-away probes (service calls and Streamlit `AppTest` sessions run outside the repository; nothing was committed to, or changed on, the UI branch). Findings marked **[inspection]** rest on code reading only. No browser, no live SEC/IIT/Qdrant/Supabase connection and no deployment was used.

---

## 1. Summary

| Class | Count | Highest severity | Where |
|---|---|---|---|
| Confirmed defects (`UI-DEF`) | 17 | S2 | §5 |
| Architecture gaps (`UI-GAP`) | 14 | S2 | §6 |
| Proposed service extensions assessed (`P-UI-01 … 05`) and audit proposals (`UI-PRO`) | 5 + 6 | — | §7 |
| Unresolved decisions (`UI-DEC`) | 14 | Blocking (live) | §8 |
| Test gaps (`UI-TST`) | 16 | — | §12 |

The five points that matter most:

1. **Apart from the package baseline and D-30, none of the items UI-01 relies on is approved.** J, F, K, M and N are unticked in the approval checklist; D-22, D-24, D-28, D-35 and D-37 are open; the ten provisional types and the five service extensions have no approval of any kind (§2).
2. **The access-control position is contradictory across the source documents.** v0.9.3 recommends a shared passcode gate with "no anonymous public URL" (D-22, open); the base branch records an owner decision that CII is "a publicly accessible, anonymous chatbot" with no login or authentication (D12-R). Neither document references the other (UI-DEC-01).
3. **The D-37 ordering in the demo is not in any source document.** The cap of 12 is a recommended default of an open decision; "Tier A first, then most recent filing, then name" exists only in demo code (UI-DEC-02).
4. **Two rendering defects would mislead users once real data flows:** valid SEC links for co-registrant filings are suppressed (UI-DEF-01), and model-provided text can draw look-alike "Verified" badges (UI-DEF-02).
5. **The "degrades gracefully without the extensions" claim does not hold for P-UI-02.** Without it the selection can never be saved and the composer stays disabled (UI-DEF-06).

---

## 2. Approval baseline — what the source documents do and do not approve

This table is the reference for every "approval needed" entry below. Nothing in this register should be read as an approval.

| Item | Status in the source documents | Evidence |
|---|---|---|
| Package v0.9.3 | Owner-approved on 2026-11-23 as the **controlling proposed** baseline, subject to M1 preflight and acceptance gates. No independent review. | `ARCH:Q_ARCHITECTURE_APPROVAL_CHECKLIST.md:3-4`, `ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:60` |
| J (UI information architecture) | **PROPOSED**; checklist item unticked. | `ARCH:J_UI_INFORMATION_ARCHITECTURE.md:3`, `ARCH:Q_ARCHITECTURE_APPROVAL_CHECKLIST.md:49` |
| F (modules and contracts) | **PROPOSED**; unticked. The checklist item says the contracts package "will be built exactly from F §4". | `ARCH:F_MODULES_AND_CONTRACTS.md:3`, `ARCH:Q_…CHECKLIST.md:45` |
| K, M, N | **PROPOSED**; unticked. | `ARCH:Q_…CHECKLIST.md:50,52,53` |
| D-22 UI access control | **OPEN.** Recommended default: shared passcode gate + rate limits; no anonymous public URL. Needed by M9. | `ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:30,85`, `ARCH:Q_…CHECKLIST.md:90` |
| D-37 industry scope without a selection | **OPEN.** Recommended default: all research-ready issuers, capped at 12, with per-issuer quotas. Needed by M8. No selection or ordering rule is stated anywhere. | `ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:45,84`, `ARCH:Q_…CHECKLIST.md:105` |
| D-30 Python and dependency policy | **DECIDED 2026-11-23:** Python 3.12 with locked dependencies; "versions are pinned at M1". The gateway/LangChain parts of the default are not restated in the decision. | `ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:38,66` |
| A-22 Streamlit features | **Assumption, unverified.** Verification is "spike at M1"; fallback "equivalent widgets (multiselect only)". No closure is recorded. | `ARCH:registers/ASSUMPTIONS_REGISTER.md:28` |
| D-24 retention, D-28 session persistence, D-35 issuer limits | **OPEN** (M8). | `ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:32,36,43,84` |
| D-19 metric catalogue v1 | **OPEN** (M7). | `ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:27` |
| D-33 thin catalogue UI from M4 | **OPEN** (M4). | `ARCH:Q_…CHECKLIST.md:101` |
| D12-R data-handling scope | Recorded as **decided by the owner on 2026-11-23** inside the AMB-08 proposal package (which itself is "not fully resolved or approved as a whole"). States the product is a publicly accessible, anonymous chatbot with no login or authentication, and that the interface "briefly advises visitors not to submit sensitive, personal or confidential information". It does not mention D-22 and is not reflected in the v0.9.3 register. | `BASE:docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/OPEN_DECISIONS.md:884-946`, `BASE:…/OWNER_DECISION_BRIEF.md:3-13,32-55` |
| Visitor-data retention direction | Recorded as **owner direction, 2026-11-24**: no long-term user-history storage; keep visitor data only for the minimum operational period; sets no durations and does not resolve D-24/D-28. | `BASE:…/OPEN_DECISIONS.md:163-171` |
| Ten provisional types, P-UI-01 … 05 | **No approval.** Introduced by UI-01 and labelled PROVISIONAL / PROPOSED by their author. | `UI:cii/contracts/app_views.py:1-11`, `UI:cii/app_services/api.py:62-64`, `UI:docs/ui/UI-01_IMPLEMENTATION_REPORT.md:55-76` |

---

## 3. Classification and severity

| Class | Meaning |
|---|---|
| Confirmed defect | Behaviour of the UI-01 code that is wrong against a cited requirement, or that fails when exercised. Reproduced or read directly in code. |
| Architecture gap | The architecture package does not define something the UI needs, or two architecture statements cannot both be met. Not a UI-01 fault. |
| Proposal | An addition suggested by UI-01 or by this audit. Needs approval before use. |
| Unresolved decision | A choice only the owner (or a named approver) can make. |

| Severity | Meaning |
|---|---|
| **S2 High** | Blocks live integration, or would show users wrong or misleading information once real services are connected. |
| **S3 Medium** | Non-conformance or misleading behaviour with a workaround; fix before production. |
| **S4 Low** | Hardening or polish. |

No S1 (harm occurring today) was found: the application runs only on labelled synthetic data. **Manifests** says when a defect is observable: *Demo* (now), *Live* (latent until real services exist), *Integration* (when the UI branch meets the base branch).

**Approvers used below.** *Project owner* = the signatory of `ARCH:Q_…CHECKLIST.md` §4. *Contracts stream* = the shared work stream that owns `cii/contracts` (`ARCH:F_MODULES_AND_CONTRACTS.md:970`). A contract change needs a version bump and, when not additive, an ADR amendment (`ARCH:F_MODULES_AND_CONTRACTS.md:958-962`; `ARCH:Q_…CHECKLIST.md:10`). *UI implementer* = whoever maintains the UI branch.

---

## 4. Requirement-to-code traceability

Status values: **Met (demo)** = satisfied on synthetic data; **Partial**; **Deviates**; **Not implemented**. "Acknowledged" means the implementation report already lists it.

### 4.1 J — UI information architecture

| J requirement | UI-01 code | Status | Findings |
|---|---|---|---|
| §1.1 Everything from the database through `CatalogueAppService` (`ARCH:J…:7`) | `UI:app/components/state.py:117-134`, `UI:app/pages/1_catalogue.py:75-85` | Partial — dates, fiscal years and the corpus window are hard-coded in the UI; results truncated at 200 | UI-DEF-08, UI-DEF-10, UI-GAP-09 |
| §1.2 Support earned, not implied (`:8`) | `UI:app/components/badges.py:8-27`, `UI:app/components/context_panel.py:76-107` | Met (demo); session-long cache can show an outdated tier | UI-DEF-09 |
| §1.3 Every number and claim traceable (`:9`) | `UI:app/components/evidence.py:83-258` | Partial — link suppression for co-registrant filings; `anchor_id` never used | UI-DEF-01, UI-GAP-06 |
| §1.4 Freshness and gaps explicit, text not colour alone (`:10`) | `UI:app/components/evidence.py:36-53,262-274` | Partial — dropped for every non-completed answer | UI-DEF-03, UI-GAP-07 |
| §1.5 Safe rendering (`:11`) | `UI:app/components/safe.py`, `UI:cii/contracts/sec_links.py` | Partial | UI-DEF-02, UI-DEF-13 |
| §2 Page map (`:15-24`) | `UI:app/components/nav.py:18-27` | Deviates — Admin absent; History and Settings pages added; Comparison is a separate page | UI-DEC-12, §9 |
| §2 Global elements: selection panel with tier badge, readiness and remove button; date and period controls; footer (`:26`) | `UI:app/components/shell.py:57-69,117-125` | Partial — the rail shows ticker chips only; date controls exist only in the research inspector | UI-DEC-12 |
| §3.1 Filters and defaults (`:30-40`) | `UI:app/pages/1_catalogue.py:27-84` | Met (demo), placed in the page body, not the sidebar; emptied filters are silently replaced | UI-DEF-05 |
| §3.2 Results table (`:44-57`) | `UI:app/pages/1_catalogue.py:104-156` | Partial — amendments not shown separately, no date tooltips, tickers not labelled "observed", issues not expandable, no relative "last checked", company is not a link | UI-DEF-12 |
| §3.2 Selection ≤ 5, non-selectable rows say why (`:59`) | `UI:app/pages/1_catalogue.py:158-197`, `UI:app/components/context_panel.py:133-146` | Met (demo) | — |
| §3.2 Selection saved to `chat_session`, survives reload, session ID in URL (`:59`) | `UI:app/components/state.py:72-87,103-114`; no `st.query_params` anywhere in `app/` | Not implemented (acknowledged, report §9.2) | UI-GAP-03, UI-DEC-03 |
| §4 Identity (`:65`) | `UI:app/pages/2_issuer.py:68-100` | Partial — business-address country not rendered; relationships absent from the contract | UI-GAP-01 (IssuerProfile) |
| §4 Eligibility (`:66`) | `UI:app/pages/2_issuer.py:101-113` | Met (demo) | UI-GAP-01 |
| §4 Availability (`:67`) | `UI:app/pages/2_issuer.py:115-163` | Partial — no regulatory due date, no late-notice assessment, no per-form dates, no download-test results or links, refresh feedback ignores job state | UI-GAP-01, UI-DEF-14 |
| §4 Corpus (`:68`) | `UI:app/pages/2_issuer.py:164-177` | Partial — no SEC link per filing, no last ingestion status | UI-GAP-01 |
| §5 Scope bar (`:72`) | `UI:app/components/context_panel.py:166-193` | Met (demo); defaults computed in the UI | UI-DEF-10 |
| §5 Input ≤ 2,000, examples, disabled rule (`:73`) | `UI:app/pages/3_research.py:21-79,185` | Deviates — a client-side "Research scope" control replaces the stated rule (acknowledged, report §9.3) | UI-GAP-10 |
| §5 Node-level progress (`:74`) | `UI:app/components/answer.py:69-96` via P-UI-01 | Met (demo) by a mechanism the architecture does not specify | UI-GAP-04, UI-DEC-06 |
| §5 Answer card: markers, citations, calculations, warnings, freshness, disclaimer (`:75-80`) | `UI:app/components/answer.py:106-151`, `UI:app/components/evidence.py` | Partial — complete only for `completed` | UI-DEF-01, UI-DEF-03, UI-GAP-06 |
| §5 Refusals and abstentions use policy templates and suggest an alternative (`:81`) | `UI:app/components/answer.py:154-162`; texts in `UI:cii/app_services/demo/policy.py:19-36` | Met (demo); abstentions carry no template | UI-GAP-05, UI-DEC-13 |
| §5 Session history with status and trace ID (`:82`) | `UI:app/pages/7_history.py` via P-UI-02 | Met (demo), in memory only | UI-DEC-03 |
| §6 Warning texts (`:84-107`) | `UI:cii/contracts/warning_texts.py:16-73` (verbatim, tested) | Met (demo) | UI-GAP-07 |
| §7 Financial inputs, output table, comparison, downloads (`:109-114`) | `UI:app/pages/4_financials.py`, `UI:app/pages/6_comparison.py`, `UI:app/components/finance_ui.py` | Met (demo); no unit column; fiscal years and as-of default hard-coded | UI-DEF-10, UI-DEF-16 |
| §8 Sources and lineage (`:116-118`) | `UI:app/pages/5_sources.py` via P-UI-04 | Partial — no events; years hard-coded; truncated at 200 | UI-DEF-04, UI-DEF-08 |
| §9 Admin, passcode-protected (`:120-122`) | none | Not implemented (acknowledged, report §2.3) | UI-DEC-01, §9 |
| §10 No selection; Tier C; outages (`:128-134`) | `UI:app/pages/3_research.py:66-79`; P-UI-05 | Met (demo) for simulated outages only | UI-DEC-05 |
| §10 Tier B: calculations needing missing concepts disabled with reason (`:129`) | none (cells come back `not_computable`) | Not implemented | UI-GAP-11 |
| §10 Stale availability: warning attached to every answer (`:131`) | `UI:app/components/answer.py:132-147` | Partial — only when `completed` | UI-DEF-03 |
| §11 Catalogue and issuer caching, TTL 5 min, invalidation (`:138-139`) | none (`st.cache_data` is not used) | Not implemented (acknowledged, report §9.6) | UI-DEF-09, UI-GAP-08 |
| §11 Worker thread, 90 s deadline, 2 concurrent LLM calls (`:140`) | none | Not implemented (acknowledged) | UI-GAP-04 |

### 4.2 Other governing requirements

| Requirement | UI-01 code | Status | Findings |
|---|---|---|---|
| UI shows `user_message`, never stack traces (`ARCH:F…:953`) | `UI:.streamlit/config.toml:18`; no `CIIError` handling around research calls | Partial — traces hidden, `user_message` lost | UI-DEF-07 |
| `app/` calls only `cii.app_services` (`ARCH:M…:9`, `:132-138`) | `UI:tests/unit/test_architecture.py:56-62` | Met, enforced by a custom test rather than `import-linter` | UI-GAP-13, UI-DEF-15 |
| `app/main.py`: navigation, access gate, session bootstrap (`ARCH:M…:10`) | `UI:app/main.py:16-37` | Partial — no access gate | UI-DEC-01 |
| Session identity = HMAC of a random browser token (`ARCH:K…:109`) | `UI:app/components/state.py:76,84,87` | Not implemented | UI-DEF-11 |
| Streamlit hardening: XSRF on, usage stats off, no uploads, headless, behind the access gate (`ARCH:K…:124`) | `UI:.streamlit/config.toml:4-19` | Partial — no gate; depends on the working directory | UI-DEC-01, §11 |
| E2E smoke incl. "admin gate" (`ARCH:N…:21`) | `UI:tests/e2e/test_app_flows.py` | Partial — no admin gate, no fake-LLM path | §12 |
| Locked dependencies (D-30) | `UI:pyproject.toml:7-13`, `UI:uv.lock` (46 packages, hashes present) | Met on the UI branch; conflicts with the base branch | UI-DEF-15, UI-DEC-08 |

---

## 5. Register A — Confirmed defects

| ID | Title | Sev | Manifests | Verified |
|---|---|---|---|---|
| UI-DEF-01 | SEC links validated against the cited issuer's CIK | S2 | Live | executed |
| UI-DEF-02 | Streamlit Markdown directives pass the answer sanitizer | S2 | Live | executed |
| UI-DEF-03 | Non-completed answers drop warnings, freshness, citations and calculations | S2 | Demo | executed |
| UI-DEF-04 | Sources page crashes on a 20-character non-accession input | S3 | Demo | executed |
| UI-DEF-05 | Emptied catalogue filters are silently replaced | S3 | Demo | executed |
| UI-DEF-06 | Selection cannot be saved when P-UI-02 is absent | S2 | Live | executed |
| UI-DEF-07 | Service errors are not caught; `user_message` is lost | S2 | Live | executed |
| UI-DEF-08 | Lists truncated at 200 rows with no pagination | S3 | Live | inspection |
| UI-DEF-09 | Catalogue cached for the whole session, no expiry | S3 | Live | inspection |
| UI-DEF-10 | Hard-coded dates, fiscal years and corpus window | S3 | Live | inspection |
| UI-DEF-11 | One constant `user_ref` for every visitor; `requested_by="ui"` | S2 | Live | inspection |
| UI-DEF-12 | Catalogue table misstates amendments and unknown domicile | S3 | Demo | inspection |
| UI-DEF-13 | Data-derived strings unescaped in tooltips, flash messages and form badges | S4 | Live | inspection |
| UI-DEF-14 | "Refresh queued" shown whatever the returned job says | S4 | Live | inspection |
| UI-DEF-15 | UI branch cannot be combined with the base branch as is | S2 | Integration | executed |
| UI-DEF-16 | Statements that are true only in demo mode are hard-coded | S3 | Live | inspection |
| UI-DEF-17 | Retry offered for every outcome, including refusals | S3 | Live | inspection |

### UI-DEF-01 — SEC links validated against the cited issuer's CIK (S2, Live)

* **Requirement.** Archive URLs are built from the filing's verified `archive_cik`, "never from the accession prefix or from the cited issuer's CIK"; for co-registrant filings the single archive-CIK URL is valid for every filer (`ARCH:H_RETRIEVAL_AND_FINANCIAL_ENGINE.md:205-206`, rule V4 `:215`). Retrieval attributes a joint filing to the scope issuer (`ARCH:H…:128`).
* **Evidence.** `UI:app/components/evidence.py:119-126` passes `cik=c.issuer.cik`; `UI:cii/contracts/sec_links.py:35` rejects any URL whose CIK segment differs; the demo critic does the same (`UI:cii/app_services/demo/research.py:879-881`); the rule is fixed by `UI:tests/unit/test_safe_rendering.py:67-70`.
* **Current behaviour [executed].** For accession `0001751788-26-000147` (the co-registrant fixture of `ARCH:N_TEST_STRATEGY_AND_ACCEPTANCE.md:34`), a URL under `/Archives/edgar/data/1751788/…` validates against CIK `0001751788` and is rejected against the co-registrant `0000029915`. A citation attributed to that co-registrant would show "SEC link failed validation and is not shown." (`UI:app/components/evidence.py:66-68`).
* **Required change.** Validate structure only in the UI (scheme, host, path shape, accession) and leave the CIK check to `CitationValidator`, or validate against an `archive_cik` carried by the citation (UI-GAP-06).
* **Acceptance.** A fixture citation for a co-registrant filing, attributed to the non-archive filer, renders both links; a URL on another host, with another accession, or with a query string is still rejected; the existing test is replaced accordingly.
* **Owner / approval.** UI implementer; contracts stream if `Citation` gains a field.
* **Depends on.** UI-GAP-06.

### UI-DEF-02 — Streamlit Markdown directives pass the answer sanitizer (S2, Live)

* **Requirement.** Model output rendered inertly; "no `unsafe_allow_html` for any content-derived string" (`ARCH:J…:11`; `ARCH:K_SECURITY_AND_THREAT_MODEL.md:60`, SEC-T-06 `:135`). Citations and their status are built by code, never by the model (`ARCH:K…:58`).
* **Evidence.** `UI:app/components/safe.py:46-59` neutralizes HTML, links, images and math only. The application's own trust badges use the same directive syntax in `st.markdown` (`UI:app/components/badges.py:45-49,58`).
* **Current behaviour [executed].** `sanitize_answer_markdown(":green-badge[:material/verified: Verified]")` returns the input unchanged; so do `:red[…]`, `:violet-badge[Synthetic demo]` and `:material/…:` icons. Answer text is passed to `st.markdown` at `UI:app/components/answer.py:129,134`. Model output, or filing text quoted in it, could therefore draw a badge that looks identical to the code-owned "Verified", "A · Ready" or "Synthetic demo" badges. Not reachable in demo mode, where answers are templates.
* **Required change.** Neutralize colour, badge, icon and shortcode directives in service-provided Markdown (or render the answer body through a restricted renderer). Add the cases to the SEC-T-06 corpus.
* **Acceptance.** The directives above render as literal text in a browser-level test; `[n]` citation markers still render.
* **Owner / approval.** UI implementer. No architecture change.
* **Depends on.** UI-TST-04.

### UI-DEF-03 — Non-completed answers drop warnings, freshness, citations and calculations (S2, Demo)

* **Requirement.** Stale availability: "warning attached to every answer" (`ARCH:J…:131`). An abstention states what is missing and what is available (`ARCH:H…:184`). Overruns return "whatever validated content exists" (`ARCH:B_ADRS/ADR-0011-agent-orchestration.md:15`). `finalize` always builds warnings and per-issuer freshness (`ARCH:I_LANGGRAPH_WORKFLOW.md:208`).
* **Evidence.** `UI:app/components/answer.py:126-131` renders only `answer_markdown` when `status != completed`; warnings, freshness, citations and calculations are rendered only in the `else` branch (`:132-147`).
* **Current behaviour [executed].** An abstained demo answer whose envelope holds one freshness entry shows the "Abstained" badge and no "Data freshness" section; the same session's completed answer shows it. The inspector's source context also ignores non-completed answers (`UI:app/pages/3_research.py:197-205`).
* **Required change.** Render warnings and freshness for every status, and any validated citations or calculations the envelope carries.
* **Acceptance.** UI tests for `abstained`, `timed_out`, `budget_exhausted` and `failed` envelopes each assert the warnings and freshness sections.
* **Owner / approval.** UI implementer.
* **Depends on.** UI-GAP-05 (where the message of a failed run lives).

### UI-DEF-04 — Sources page crashes on a 20-character non-accession input (S3, Demo)

* **Requirement.** Typed, validated inputs (`ARCH:K…:108`); no raw errors to the user (`ARCH:F…:953`).
* **Evidence.** `UI:app/pages/5_sources.py:60-63` forwards any 20-character string to `FilingSearch(accession=…)`, whose pattern rejects it with a Pydantic `ValidationError` (not a `CIIError`).
* **Current behaviour [executed].** Entering `abcdefghij-kl-mnopqr` replaces the page with Streamlit's generic error. The server log line includes the typed text. Inputs of any other length are ignored without feedback.
* **Required change.** Check the accession pattern before building the request; show an inline message for a malformed or partial value.
* **Acceptance.** Malformed input leaves the page rendered with a message; no exception element; the typed value is not logged.
* **Owner / approval.** UI implementer.
* **Depends on.** —

### UI-DEF-05 — Emptied catalogue filters are silently replaced (S3, Demo)

* **Requirement.** Filter defaults are Core + Adjacent and Tier A + B (`ARCH:J…:35,38`); support is "earned, not implied" (`:8`).
* **Evidence.** `UI:app/pages/1_catalogue.py:77` (`classes or [CORE]`) and `:80` (`tiers or [A]`).
* **Current behaviour [executed].** Default view: 15 issuers. Clearing "Category" shows 9 (Core only) while the widget shows nothing selected; also clearing "Availability tier" shows 7 (Tier A only).
* **Required change.** Treat an empty filter as "no rows" with a hint, or restore the default visibly.
* **Acceptance.** The rows shown always correspond to the values displayed in the widgets.
* **Owner / approval.** UI implementer.
* **Depends on.** —

### UI-DEF-06 — Selection cannot be saved when P-UI-02 is absent (S2, Live)

* **Requirement.** The UI's own design statement: extensions are additive and "the UI degrades gracefully when an extension is absent" (`UI:cii/app_services/api.py:4-6`; report §2.3). F §2.10 is the only interface a live facade is obliged to provide (`ARCH:F…:307-328`).
* **Evidence.** `UI:app/components/state.py:72-87`: when `research_history` is `None`, line 87 opens a **new** session on every call and ignores the stored session ID.
* **Current behaviour [executed].** With `research_history=None`, selecting a company leaves the picker empty and the composer disabled; no exception is shown.
* **Required change.** Keep the `SessionState` returned by `open_session` / `update_selection` in session memory, or declare `get_session` mandatory (see P-UI-02, §7).
* **Acceptance.** An `AppTest` run with only the F §2.10 services present can select a company and ask a question.
* **Owner / approval.** UI implementer; contracts stream if `get_session` becomes part of F.
* **Depends on.** UI-GAP-03.

### UI-DEF-07 — Service errors are not caught; `user_message` is lost (S2, Live)

* **Requirement.** "UI: shows `user_message` and the warning catalogue (J §6); never stack traces" (`ARCH:F…:953`). Chat is "disabled with a clear message" on outages (`ARCH:J…:132-133`).
* **Evidence.** No `try/except` around `ask_stream` / `ask` (`UI:app/components/answer.py:69-96`, `UI:app/pages/3_research.py:168-181`), `catalogue.profile` (`UI:app/pages/2_issuer.py:24`), `catalogue.search` (`UI:app/pages/1_catalogue.py:85`, `UI:app/components/state.py:124`), `history` / `answer` (`UI:app/pages/7_history.py:26,30`) or `list_metrics` (`UI:app/pages/4_financials.py:32`). Financial and comparison calls are handled (`UI:app/pages/4_financials.py:74-81`, `UI:app/pages/6_comparison.py:75-81`).
* **Current behaviour [executed].** A service raising `ModelError(LLM_TIMEOUT, "The model endpoint timed out. Please try again.")` during the stream produces Streamlit's generic "This app has encountered an error" block; the `user_message` appears nowhere; on the next rerun the turn reads "The research service returned no answer." The traceback is written to the server log unredacted.
* **Required change.** Catch `CIIError` at every service call; show `user_message` and the code; record the turn as failed; show a neutral message with a correlation ID for anything else.
* **Acceptance.** For each `CIIError` subclass a fake service raises, the page stays rendered and shows the `user_message`; no Streamlit exception element; Retry is offered only when `retryable`.
* **Owner / approval.** UI implementer.
* **Depends on.** UI-GAP-05, UI-DEF-17.

### UI-DEF-08 — Lists truncated at 200 rows with no pagination (S3, Live)

* **Requirement.** Adding an issuer never needs a UI change (`ARCH:J…:7`). The package states no issuer count (`ARCH:00_CONVENTIONS_AND_GLOSSARY.md:22`); the working corpus target is 500 – 2,000 documents (D-11, open).
* **Evidence.** `page_size=200` with no second request in `UI:app/components/state.py:129`, `UI:app/pages/1_catalogue.py:83` and `UI:app/pages/5_sources.py:62`; the provisional models cap `page_size` at 200 (`UI:cii/contracts/app_views.py:69,245`).
* **Current behaviour.** Beyond 200 rows: the catalogue heading shows the total while the "Research-ready", "Partial" and "Stale" tiles count only the first page (`UI:app/pages/1_catalogue.py:88-99,129`); a selected issuer outside the first 200 disappears from the rail, cards and pickers (`UI:app/components/state.py:139`); its issuer page cannot be opened (`UI:app/pages/2_issuer.py:18`); the sources page lists 200 filings under a larger total (`UI:app/pages/5_sources.py:65`).
* **Required change.** Page through results, or look up selected issuers by ID; take the tiles from service-side totals.
* **Acceptance.** With a fake catalogue of more than 200 issuers every issuer is reachable, selectable and openable, and the tiles equal service totals.
* **Owner / approval.** UI implementer; contracts stream for `Page` / `CatalogueSearch`.
* **Depends on.** UI-GAP-01.

### UI-DEF-09 — Catalogue cached for the whole session, no expiry (S3, Live)

* **Requirement.** Catalogue cached 5 minutes, keyed by filters, invalidated after an availability batch (`ARCH:J…:138`); freshness explicit (`:10`).
* **Evidence.** `UI:app/components/state.py:122-133` stores the index in session state once and never refreshes it. The catalogue page itself queries on every rerun (`UI:app/pages/1_catalogue.py:85`), so the two views can disagree.
* **Current behaviour.** Tier, readiness, selectability and the stale flag shown in the rail, inspector, pickers and scope captions are those of the session's first load.
* **Required change.** Apply the J §11 caching rule to both paths.
* **Acceptance.** After a simulated availability batch, an issuer's changed tier appears within the TTL on every page.
* **Owner / approval.** UI implementer.
* **Depends on.** UI-GAP-08.

### UI-DEF-10 — Hard-coded dates, fiscal years and corpus window (S3, Live)

* **Requirement.** Everything comes from the database (`ARCH:J…:7`); the filing-date default is the corpus window (`:72`), which is defined per corpus manifest and still subject to D-11 (`ARCH:00_CONVENTIONS…:291`).
* **Evidence.** Fiscal years `[2026, 2025, 2024]` and as-of default `date(2026, 6, 30)` (`UI:app/components/finance_ui.py:51,55`); `[2026, 2025, 2024, 2023]` (`UI:app/pages/5_sources.py:55`); corpus window computed as 1,825 days ending on the catalogue date or `date.today()` (`UI:app/components/context_panel.py:21,50-53`); fiscal-year pills cover four years of that five-year window (`:181`), and a saved year outside them is dropped on the next change (`:182`, `:64-70`).
* **Current behaviour.** Correct only for the synthetic dataset's dates.
* **Required change.** Take the corpus window and available periods from a service.
* **Acceptance.** No year or date literal remains in `app/`; values follow a fake service.
* **Owner / approval.** UI implementer; contracts stream for the missing data.
* **Depends on.** UI-GAP-09.

### UI-DEF-11 — One constant `user_ref` for every visitor; `requested_by="ui"` (S2, Live)

* **Requirement.** "Session identity is an HMAC of a random browser token (`user_ref`)" (`ARCH:K…:109`); `chat_session.user_ref` is `'anon:<hmac>'` (`ARCH:E_DATA_MODEL.md:1171`); `ingestion_job.requested_by` is `'ui:<session hmac>'` (`ARCH:E…:429`); `CII_SESSION_HMAC_KEY` is in the secret inventory (`ARCH:K…:76`).
* **Evidence.** `open_session("anon:streamlit")` at `UI:app/components/state.py:76,84,87`; `request_refresh(issuer_id, requested_by="ui")` at `UI:app/pages/2_issuer.py:160`. The demo service ignores `user_ref` (`UI:cii/app_services/demo/research.py:205-216`).
* **Current behaviour.** In live mode every session row and every refresh job would carry the same identity; per-visitor rate limits, cool-downs and audit would be impossible.
* **Required change.** Generate a per-browser random token, derive `user_ref` with the HMAC key, and pass `ui:<hmac>` on refresh.
* **Acceptance.** Two browser sessions produce different `user_ref` values; the same browser keeps its value across a reload; no raw token is stored.
* **Owner / approval.** UI implementer; project owner for the identity model (UI-DEC-01).
* **Depends on.** UI-DEC-01, UI-DEC-03, UI-GAP-02.

### UI-DEF-12 — Catalogue table misstates amendments and unknown domicile (S3, Demo)

* **Requirement.** "amendments shown separately"; domicile as "Delaware, US" or "Incorporated in Ireland · US-listed" (`ARCH:J…:50,53`). `us_domiciled` may be unknown (`ARCH:F…:469`).
* **Evidence.** `UI:app/pages/1_catalogue.py:117` adds 10-K and 10-K/A counts into one column; `:118` omits `tenq_amendment_count`; `:110-114` treats `us_domiciled is None` as foreign and prints "US-listed" without reading `exchange_listing_status`.
* **Current behaviour.** An issuer with unknown domicile would read "Incorporated in None · US-listed".
* **Required change.** Show amendment counts separately for both forms; render unknown domicile as unknown; derive "US-listed" from the listing status. Complete the remaining J §3.2 column notes (§4.1).
* **Acceptance.** A fixture row with `us_domiciled=None` and one with 10-Q/A filings render as specified.
* **Owner / approval.** UI implementer.
* **Depends on.** —

### UI-DEF-13 — Data-derived strings unescaped in tooltips, flash messages and form badges (S4, Live)

* **Requirement.** Safe rendering (`ARCH:J…:11`); the module's own claim that "All data-derived values are escaped" (`UI:app/components/evidence.py:3`).
* **Evidence.** Issuer names in `help=` at `UI:app/components/shell.py:66`, `UI:app/pages/3_research.py:129`, `UI:app/components/context_panel.py:88`; service text in `help=comp.detail` (`:276`); service messages flashed unescaped (`UI:app/components/context_panel.py:43,73`, rendered at `UI:app/components/shell.py:98-100`); `form_badge` strips only brackets from the SEC form string although its module says labels are "never data-derived" (`UI:app/components/badges.py:1-2,61-67`).
* **Current behaviour.** HTML stays disabled, so the effect is limited to stray formatting or math rendering.
* **Required change.** Escape these values with the existing helpers.
* **Acceptance.** A fixture issuer name containing `*`, `$`, `[`, `]` and `:` renders literally everywhere.
* **Owner / approval.** UI implementer.
* **Depends on.** —

### UI-DEF-14 — "Refresh queued" shown whatever the returned job says (S4, Live)

* **Requirement.** "Request refresh" enqueues a job with a 15-minute cool-down (`ARCH:J…:67`; `ARCH:specs/availability_rules.v1.1.yaml:223`); the queue is idempotent (`ARCH:F…:380`).
* **Evidence.** `UI:app/pages/2_issuer.py:160-161` prints "Refresh queued" for any `JobRef`, ignoring `deduplicated` and `status`. The success path is never exercised, because the demo service always refuses (`UI:cii/app_services/demo/services.py:105-110`).
* **Required change.** Distinguish "queued", "already queued" and "cooling down".
* **Acceptance.** Three fake `JobRef` outcomes produce three distinct messages.
* **Owner / approval.** UI implementer; platform owner for `JobRef`.
* **Depends on.** UI-GAP-01 (JobRef).

### UI-DEF-15 — UI branch cannot be combined with the base branch as is (S2, Integration)

* **Requirement.** One repository, one `pyproject.toml` and lock (`ARCH:M_REPOSITORY_STRUCTURE.md:90-91`). Only UI, agent and retrieval code is barred from the SEC client; adapters legitimately import network clients (`ARCH:M…:132-145`).
* **Evidence [executed].** `git merge-tree` of the two heads reports conflicts in `README.md`, `cii/__init__.py` and `pyproject.toml`. `UI:tests/unit/test_architecture.py:17-37,66-69` forbids `urllib.request`, `socket`, `httpx`, `sqlalchemy`, `qdrant_client`, `openai`, `boto3` and others in **every** file under `cii/`; `BASE:cii/preflight.py:12-13` imports `urllib.error` and `urllib.request`.
* **Current behaviour.** After a merge the UI suite fails on `cii/preflight.py`, and would fail on every future adapter. The two `pyproject.toml` files differ in build backend, project name, Python constraint, pytest major version, ruff line length and how dev dependencies are declared (`BASE:pyproject.toml`; `UI:pyproject.toml`). The only CI workflow triggers on another branch and installs `.[dev]`, which the UI project does not define (`BASE:.github/workflows/python-ci.yml`).
* **Required change.** Limit the no-client rule to `app/`, `cii/contracts` and the demo package; express the layering with the `import-linter` contracts of M §3; reconcile the project files.
* **Acceptance.** Both suites pass on a trial merge; one lock file; CI runs the UI tests.
* **Owner / approval.** UI implementer and base-branch owner; project owner for the tooling choice (UI-DEC-08).
* **Depends on.** UI-DEC-08.

### UI-DEF-16 — Statements that are true only in demo mode are hard-coded (S3, Live)

* **Requirement.** UI query data is retained 30 days by default (`ARCH:K…:111`, `ARCH:E…:2250`; D-24 open). Visitor input is "not represented as guaranteed confidential" (`BASE:…/OPEN_DECISIONS.md:911`).
* **Evidence.** "History is kept in memory only and disappears when the session ends — nothing is persisted." (`UI:app/pages/7_history.py:16-17`); "No file uploads, accounts or persisted conversations. Session history lives in memory only." (`UI:app/pages/8_settings.py:66`). Neither depends on the service mode. The demo's answer text also cites "decision D-37" (`UI:cii/app_services/demo/research.py:461-464`), which is open.
* **Current behaviour.** Accurate today; false the day `query_run` persistence exists.
* **Required change.** Derive these statements from the mode and from service-declared retention; do not cite undecided decision IDs in user-facing text.
* **Acceptance.** A non-demo bundle shows no "nothing is persisted" claim.
* **Owner / approval.** UI implementer; project owner for the wording (UI-DEC-03, UI-DEC-04).
* **Depends on.** UI-DEC-03.

### UI-DEF-17 — Retry offered for every outcome, including refusals (S3, Live)

* **Requirement.** Retries are bounded and tied to retryable errors (`ARCH:I…:232-243`); errors carry `retryable` (`ARCH:F…:930-932`); 20 questions per hour per session (`ARCH:I…:141`).
* **Evidence.** `UI:app/components/answer.py:173-180` always renders Retry; `UI:tests/e2e/test_app_flows.py:76-83` retries a policy refusal and expects the same refusal twice.
* **Current behaviour.** Each Retry is a new run under the *current* scope. In live mode it would spend rate limit and model quota on deterministic outcomes, and every denied attempt is itself counted by the demo limiter **[executed]** (21 history rows after 21 attempts).
* **Required change.** Offer Retry only for retryable failures and time-outs; label it as a new run.
* **Acceptance.** No Retry on `refused` or `needs_clarification`.
* **Owner / approval.** UI implementer; project owner for what counts toward the limit (UI-DEC-07).
* **Depends on.** UI-GAP-05, UI-DEC-07.

---

## 6. Register B — Architecture gaps

| ID | Title | Sev | Blocks |
|---|---|---|---|
| UI-GAP-01 | Ten UI-facing types are named but not defined | S2 | contract approval |
| UI-GAP-02 | No principal or role in any app-service signature | S2 | security |
| UI-GAP-03 | Session lifecycle is undefined | S2 | service integration |
| UI-GAP-04 | Progress display cannot be driven as specified | S2 | service integration |
| UI-GAP-05 | `AnswerEnvelope` has no place for a failure message or the resolved scope | S3 | service integration |
| UI-GAP-06 | `Citation` lacks what the UI needs to link and label | S3 | service integration |
| UI-GAP-07 | Ownership of warning texts and reason details is undefined | S3 | contract approval |
| UI-GAP-08 | No catalogue version for cache invalidation | S3 | service integration |
| UI-GAP-09 | Corpus window and available periods are not exposed | S3 | service integration |
| UI-GAP-10 | No contract field for the research scope a user intends | S3 | contract approval |
| UI-GAP-11 | Per-issuer metric availability cannot be known in advance | S4 | — |
| UI-GAP-12 | Admin data needs exceed `AdminAppService`; the passcode mechanism is unspecified | S3 | security |
| UI-GAP-13 | Repository layout and enforcement differ from M | S3 | contract approval |
| UI-GAP-14 | Contract version and schema export | S3 | contract approval |

### UI-GAP-01 — Ten UI-facing types are named but not defined (S2)

A search of every `.md`, `.yaml`, `.sql` and `.py` file under `ARCH:` finds each name below only where it is used in a signature or field. `EligibilitySummary` and `AvailabilitySummary` occur nowhere in the package. All shapes are in `UI:cii/contracts/app_views.py` and `UI:cii/contracts/answers.py`.

| Type | Named at | Closest defined contract | UI-01 shape | Missing for the cited requirement | Semantic mismatch | Approval needed |
|---|---|---|---|---|---|---|
| `CatalogueSearch` | `ARCH:F…:66,311` | J §3.1 filter table | `app_views.py:56-69` | Sort order (needed for stable paging); a "selectable only" filter; the cache key input of UI-GAP-08 | Any caller may request `excluded` / `review_required`, which J reserves for Admin (`ARCH:J…:35`); entries with `published_tier = None` match no tier filter; `us_domiciled = None` is treated as domestic (`UI:…/demo/services.py:85`) while D-08 is open | Project owner (F amendment); catalogue stream |
| `Page[T]` | `ARCH:F…:66,311` | — | `app_views.py:72-76` | — | The UI never requests a second page (UI-DEF-08) | Contracts stream |
| `IssuerProfile` | `ARCH:F…:67,312` | `Issuer` (`ARCH:F…:449-461`), `CatalogueEntry` (`:466-479`) | `app_views.py:110-121` | Relationships; last ingestion status (`ARCH:J…:65,68`) | Duplicates parts of `Issuer` instead of embedding it | Project owner; catalogue stream |
| `EligibilitySummary` | not named | `EligibilityDecision` (`ARCH:F…:441-447`) | `app_views.py:79-89` | — for J §4; drops `rule_trace`, `evidence`, `decision_id` | A second shape for an already defined contract | Project owner — approve or replace by `EligibilityDecision` |
| `AvailabilitySummary` | not named | `AvailabilityResult` (`ARCH:F…:654-666`), `ExpectedCoverage` (`:623-636`), `LateNoticeAssessment` (`:589-607`) | `app_views.py:92-107` | Regulatory due date; late-notice assessment with its "not a legal determination" label; download tests with links (`ARCH:J…:67`) | Renames defined fields (`statutory_due` vs `statutory_due_date`, `expected_next_form` vs `next_expected_form`, …) | Project owner — approve or replace by `AvailabilityResult` |
| `QueryFilters` | `ARCH:F…:317`, `ARCH:I…:99`, `ARCH:E…:2201` | `RetrievalFilters` (`ARCH:F…:770-776`) | `app_views.py:124-131` | Bounds against the corpus window; `from ≤ to` check | `fiscal_years` uses an empty list for "all" where `RetrievalFilters` uses `None`; `form_families` is not in J §5 and is reset to `None` by every UI change (`UI:app/components/context_panel.py:65-70`); stored as JSONB without the `schema_version` F §7 asks for evolving models (`ARCH:F…:962`) | Project owner; joint stream (agents + app services) |
| `SessionState` | `ARCH:F…:316-317` | `chat_session` (`ARCH:E…:1169-1178`) | `app_views.py:134-140` | Rate-limit state; expiry | Omits `user_ref`; resume semantics undefined (UI-GAP-03) | Project owner; joint stream |
| `JobRef` | `ARCH:F…:313,380` | `ingestion_job` (`ARCH:E…:415-435`) | `app_views.py:143-148` | Cool-down information for J §4 | It is the return type of the platform port `JobQueue.enqueue`; a UI-authored shape would bind the platform. `enqueued_at` has no column of that name (`created_at`, `scheduled_at`); `deduplicated` is inferred | Platform owner; project owner |
| `IssuerFreshness` | `ARCH:F…:856` | I §4.7 "latest filing, `last_success_at`" (`ARCH:I…:208`) | `answers.py:23-30` | Latest **indexed** filing (the basis of the recency check, `ARCH:H…:181`); overdue flag | "Latest filing" is ambiguous: the demo uses the latest *tracked* filing (`UI:…/demo/research.py:958-959`), which hides the gap between what exists on EDGAR and what was searched | Project owner; agents stream |
| `RefusalInfo` | `ARCH:F…:857` | `PolicyResult` (`ARCH:I…:55-57`) | `answers.py:33-39` | Abstention template (J §5 covers "refusals/abstentions") | Used for `needs_clarification`, which is explicitly not a refusal (`ARCH:00_CONVENTIONS…:175`; `UI:…/demo/research.py:1016-1022`); `decision: PolicyDecision` cannot name a critic-originated refusal (`ARCH:I…:197-198`); 600-character limit differs from the 300 used elsewhere | Project owner; agents and guardrails streams |

* **Further undefined names the UI will meet:** `JobStatusView`, `UsageSummary`, `PreflightReport` (`ARCH:F…:325-327`), `FilingQuery`, `FilingLineage` (`:165,189`), `MetricDefinition` (`:219-220`), `IssuerMention`, `ResearchRequest`, `PolicyContext`.
* **Required decision.** Approve, amend or replace each shape in an F revision. Prefer composing the defined contracts over new summaries (UI-PRO-06).
* **Acceptance.** Each type is defined in F §4 with fields and constraints; the PROVISIONAL label is removed from code; JSON Schemas are exported and snapshot-tested (CT-01).
* **Depends on.** UI-GAP-14.

### UI-GAP-02 — No principal or role in any app-service signature (S2)

* **Requirement.** `cii.app_services` holds "orchestration and authorization only" (`ARCH:F…:30`). Storage URIs and full hashes are "shown only to the admin role" (`ARCH:J…:118`); Excluded and Review Required categories "only on Admin" (`:35`).
* **Gap.** Only `open_session(user_ref)` and `request_refresh(requested_by)` carry an identity (`ARCH:F…:313,316`). `ask`, `update_selection`, and the proposed `history`, `answer`, `get_session`, `list_filings` and `system_status` take none (`UI:cii/app_services/api.py:46-104`). A session ID placed in the URL (`ARCH:J…:59`) is then the only credential for a visitor's history. No "admin role" is defined anywhere.
* **Required decision.** State how the caller's identity and role reach the facade, and which projections are role-dependent.
* **Acceptance.** F §2.10 documents the identity parameter or context; a test shows one session cannot read another's history.
* **Owner / approval.** Project owner; contracts stream.
* **Depends on.** UI-DEC-01.

### UI-GAP-03 — Session lifecycle is undefined (S2)

* **Gap.** (a) Whether `open_session(user_ref)` creates or resumes is not stated; the demo always creates and ignores `user_ref` **[executed]** (`UI:…/demo/research.py:205-216`). (b) J requires resume from a session ID in the URL (`ARCH:J…:59`), but F has no method that loads a session by ID. (c) `ChatSessionStatus` has `expired` (`ARCH:00_CONVENTIONS…:200`) and sessions are deleted after retention, yet the Input error domain has no session-not-found code (`:235`); the demo reuses `INPUT_INVALID_ISSUER` (`UI:…/demo/research.py:218-224`).
* **Required decision.** Define create/resume, the resume method, and an error code.
* **Acceptance.** F and conventions §3.7 updated; reload restores selection and filters in an E2E test.
* **Owner / approval.** Project owner; contracts stream.
* **Depends on.** UI-DEC-03, P-UI-02.

### UI-GAP-04 — Progress display cannot be driven as specified (S2)

* **Requirement.** Six user-facing stages (`ARCH:J…:74`); "the Streamlit page runs the graph in a worker thread and shows progress per node from `query_step` rows" (`ARCH:I…:247`); 90 s deadline and two concurrent LLM calls per process (`ARCH:J…:140`).
* **Gap.** (a) `query_step` rows are written "after each node" (`ARCH:I…:274`), so a running stage is not observable. (b) "Retrieving evidence" and "Calculating" are both the `executor` node (`ARCH:I…:131`). (c) `ask` returns only the final envelope (`ARCH:F…:318`), so the page does not know the `query_run_id` while the run is in progress. (d) F §2.10 has no method that reads `query_step`.
* **Consequence.** Some extension is unavoidable; P-UI-01 is one candidate (§7).
* **Required decision.** UI-DEC-06.
* **Acceptance.** I §7 and F §2.10 describe one mechanism end to end, including cancellation and the deadline.
* **Owner / approval.** Project owner; agents stream.
* **Depends on.** UI-DEC-06.

### UI-GAP-05 — `AnswerEnvelope` has no place for a failure message or the resolved scope (S3)

* **Gap.** A `failed` run ends "with the input error's user message" (`ARCH:I…:214`), and `query_run.error` exists (`ARCH:E…:2202`), but the envelope has no error field (`ARCH:F…:852-857`). The demo writes the message and the raw code into `answer_markdown` (`UI:…/demo/research.py:988-991`). The envelope also does not say which issuers were in scope, which matters when the scope was resolved by D-37; the UI can only infer it from the freshness list.
* **Required decision.** Add an optional error payload and the resolved scope, or state where each lives.
* **Acceptance.** F §4.8 updated; UI renders failures from the structured field.
* **Owner / approval.** Project owner; agents stream.
* **Depends on.** UI-GAP-14.

### UI-GAP-06 — `Citation` lacks what the UI needs to link and label (S3)

* **Gap.** (a) No `archive_cik`, so the UI cannot apply the CIK part of V4 and should not try (UI-DEF-01). (b) H builds the link as "`sec_document_url` + `#{anchor_id}`" (`ARCH:H…:205`) without saying who appends the anchor; the UI never reads `anchor_id`, so J's "anchored when possible" (`ARCH:J…:77`) is unmet unless the URL already contains it. (c) J requires page hints "labelled 'approx.'"; the UI prints `page_hint` as received (`UI:app/components/evidence.py:96-97`). (d) J requires "Item/section"; the UI shows only `section_title` and nothing when it is absent (`:94-95`). (e) `CitationValidation.checks` keys are unspecified; the UI prints whatever keys arrive (`:109-116`).
* **Required decision.** Assign each responsibility to the service or the UI.
* **Acceptance.** F §4.7 states it; a fixture with an anchor opens the anchored location.
* **Owner / approval.** Project owner; retrieval stream.
* **Depends on.** —

### UI-GAP-07 — Ownership of warning texts and reason details is undefined (S3)

* **Gap.** J §6 holds templates with placeholders; `DataWarning.message` arrives already rendered (`ARCH:F…:848-850`). Which side fills the template is not stated. UI-01 placed the texts in the shared kernel and added a severity scale and category labels that appear in neither J nor the conventions (`UI:cii/contracts/warning_texts.py:75-125`). Availability reasons are to be "generated from the reason code and the run's details" (`ARCH:J…:107`), but `CatalogueEntry.failure_reasons` carries codes only (`ARCH:F…:479`); UI-01 uses one fixed sentence per code (`UI:…/warning_texts.py:48-73`).
* **Required decision.** Name the owner of the texts; approve or drop severity and category; decide how run details reach the UI.
* **Acceptance.** One source of truth, referenced from J §6.
* **Owner / approval.** Project owner; contracts stream.
* **Depends on.** —

### UI-GAP-08 — No catalogue version for cache invalidation (S3)

* **Gap.** The cache key is to include the "job completion timestamp" of the last availability batch (`ARCH:J…:138`). No F method returns it. `SystemStatus.catalogue_as_of` is part of unapproved P-UI-05.
* **Required decision.** Expose a catalogue version or batch-completed timestamp.
* **Owner / approval.** Project owner; catalogue stream. **Depends on.** P-UI-05.

### UI-GAP-09 — Corpus window and available periods are not exposed (S3)

* **Gap.** `CorpusPlan` has `corpus_start` / `corpus_end` (`ARCH:F…:567`), but nothing in F §2.10 lets the UI read them or the fiscal years that have facts or indexed filings. UI-01 therefore hard-codes them (UI-DEF-10).
* **Required decision.** Add a read method or put the values on an existing view.
* **Owner / approval.** Project owner; registry and finance streams. **Depends on.** D-11.

### UI-GAP-10 — No contract field for the research scope a user intends (S3)

* **Gap.** J disables input without a research-ready selection "except catalogue/help questions and industry questions" (`ARCH:J…:73`), but the intent is known only after the planner runs (`ARCH:I…:139`). UI-01 added a three-way "Research scope" control (`UI:app/components/context_panel.py:154-163`) that gates the composer (`UI:app/pages/3_research.py:71-74`) and words the captions, yet `ask(session_id, text)` never receives it (`:178-179`). In "Selected companies" mode with no selection the composer is disabled even for catalogue, help and industry questions.
* **Required decision.** Carry a scope hint in the request, or remove the control and let the service answer with a clarification.
* **Acceptance.** What the caption promises equals what the run does, shown by a test per mode.
* **Owner / approval.** Project owner (J amendment); agents stream. **Depends on.** UI-DEC-02.

### UI-GAP-11 — Per-issuer metric availability cannot be known in advance (S4)

* **Gap.** For Tier B, "calculations needing missing concepts [are] disabled with reason" (`ARCH:J…:129`). `CatalogueEntry.core_concept_coverage` covers only the required concept groups, and metric inputs are not exposed, so the UI cannot disable a metric before running it.
* **Required decision.** Accept `not_computable` results as the mechanism, or expose metric inputs. **Owner / approval.** Project owner; finance stream.

### UI-GAP-12 — Admin data needs exceed `AdminAppService`; the passcode mechanism is unspecified (S3)

* **Gap.** `AdminAppService` offers job status, usage and the preflight report (`ARCH:F…:324-327`). J §9 also lists worker heartbeat, SEC circuit-breaker state, discovery runs, review-queue export and import status, index manifests, corpus counts and quarantined filings (`ARCH:J…:122`). `CII_ADMIN_PASSCODE_HASH` is named (`ARCH:K…:76`), but the hash scheme, attempt limiting, session marker and expiry are not specified.
* **Required decision.** Extend the admin interface and specify the gate, once UI-DEC-01 is settled.
* **Owner / approval.** Project owner. **Depends on.** UI-DEC-01, UI-DEC-05.

### UI-GAP-13 — Repository layout and enforcement differ from M (S3)

| M statement | UI-01 |
|---|---|
| Contract modules listed (`ARCH:M…:20-24`) | adds `answers.py`, `app_views.py`, `warning_texts.py`, `sec_links.py` |
| Pages 1 – 5 and `9_admin.py` (`:12-17`) | adds `6_comparison.py`, `7_history.py`, `8_settings.py`; no admin page |
| `cii/app_services/` modules (`:59-62`) | `api.py`, `bundle.py`, `demo/` |
| Fakes under `tests/fakes/` (`:83`; `ARCH:F…:975`) | 4,400 lines of demo services and data inside the installable package (`UI:pyproject.toml:27-31`) |
| `import-linter` and `tools/check_public_api.py` (`:104-143`) | one custom AST test (`UI:tests/unit/test_architecture.py`) |
| `schemas/` committed and CI-checked (`:68`) | absent |

* **Required decision.** Amend M to match, or move the code. **Owner / approval.** Project owner. **Depends on.** UI-DEC-09, UI-DEC-12.

### UI-GAP-14 — Contract version and schema export (S3)

* **Gap.** UI-01 adds types to `cii.contracts` and keeps `CONTRACT_VERSION = "2.0.0"` (`UI:cii/contracts/__init__.py:11`), which every page footer displays (`UI:app/components/shell.py:124`). Version 2.0.0 is the F §4 set (`ARCH:F…:412`); additions require a minor bump (`:961`). `CatalogueEntry.failure_reasons` also gains a default the F definition lacks (`UI:cii/contracts/issuer.py:104` vs `ARCH:F…:479`), a difference a schema snapshot would catch.
* **Required decision.** Version the provisional set distinctly until approved; export schemas.
* **Owner / approval.** Contracts stream; project owner.

---

## 7. Register C — Proposals

### 7.1 The five proposed service extensions: are they necessary?

`app/` may call only `cii.app_services` (`ARCH:M…:9`), so a capability that exists in a domain module is still unreachable without a facade method. That rule, not a missing domain capability, is why most of these are needed.

| ID | J requirement | Can F §2.10 alone meet it? | Verdict | Conditions before approval |
|---|---|---|---|---|
| **P-UI-01** streaming research (`UI:cii/app_services/api.py:68-73`) | Node-level progress (`ARCH:J…:74`) | No. `ask` returns only the final envelope; no method reads `query_step` (UI-GAP-04). | **An extension is necessary; this shape is one of two options and departs from I §7.** | See below. |
| **P-UI-02** history, answer, get_session (`:76-82`) | Session history (`ARCH:J…:82`); resume after reload (`:59`); "the UI history is rebuilt from `query_run` rows" (`ARCH:I…:277`) | No. No read method exists. | **Necessary**, and in practice mandatory (UI-DEF-06). | Bind every call to the caller (UI-GAP-02). Reconcile with the 2026-11-24 retention direction (UI-DEC-03). State what `answer` returns when parts are not stored: per-issuer freshness is not persisted (`ARCH:E…:1180-1215`), so a reopened answer cannot reproduce it. Return the redacted question (`ARCH:E…:1186`). |
| **P-UI-03** metric catalogue (`:85-89`) | Metric picker with definitions and non-equivalence notes (`ARCH:J…:111`) | No. `MetricCatalogue.list()` exists in `cii.finance` (`ARCH:F…:219-220`) but not in the facade. | **Necessary as a facade method.** | Return the existing `MetricDefinition` rather than a new `MetricSummary`. `MetricSummary.formula` is a text field that the metric specification does not contain; the demo supplies it from a hand-written table (`UI:…/demo/services.py:130`). Subject to D-19. |
| **P-UI-04** filing lineage (`:92-96`) | Registry browser (`ARCH:J…:118`) | No. `FilingRegistry.list_filings` and `ArtifactRegistry.lineage` exist (`ARCH:F…:165,189`) but not in the facade. | **Necessary as a facade method.** | Reuse `FilingQuery`, `Filing` and `FilingLineage` (to be defined). Add events, which J lists and the view lacks. Model several linked issuers per filing (`ARCH:E…:1492-1503`). Make the admin-only fields a role-dependent projection (UI-GAP-02). |
| **P-UI-05** system status, demo notice (`:99-104`) | Chat "disabled with a clear message" when the model endpoint or Qdrant is unavailable (`ARCH:J…:132-133`) | Partly. A failed `ask` could carry the message, but J asks for the control to be disabled beforehand. | **A minimal availability signal is necessary; the proposed breadth is not required by J §10.** | Component rows for database, object store and SEC worker, with free-text detail, overlap what J §9 places behind the Admin gate (worker heartbeat, circuit-breaker state). Decide what an anonymous visitor may see (UI-DEC-05). Define caching: the UI calls `system_status()` on every rerun of every page (`UI:app/components/shell.py:118`, `UI:app/pages/3_research.py:68`, `UI:app/components/context_panel.py:259`). "Quota exhausted" has no structured state. `demo_notice` and `ServiceMode` are demo concerns placed in the shared kernel. |

**P-UI-01 in detail.** The architecture already names a mechanism: a worker thread plus `query_step` polling (`ARCH:I…:247`; `ARCH:J…:140`). It cannot work unchanged (UI-GAP-04), so the choice is:

| Option | What it needs | Risk to settle |
|---|---|---|
| A. P-UI-01 as proposed: a generator consumed by the page | Nothing further in F | The run advances only while the page pulls. If the browser disconnects or the user navigates, Streamlit stops the script and the generator is abandoned mid-run: `finalize` may not persist a terminal status, and the stored turn later reads "returned no answer" (`UI:app/components/answer.py:122-123`). No deadline or concurrency cap is applied by the UI. `ProgressEvent.detail` is free text; its allowed content must exclude model output and reasoning (`ARCH:K…:104`). |
| B. Start-and-poll: a method that starts the run and returns its `query_run_id`, plus a progress read | Two facade methods; rows or events written at node start; a tool-level signal to split the executor stage | More moving parts; matches I §7 and survives disconnects. |

### 7.2 Audit proposals

| ID | Proposal | Reason | Approval |
|---|---|---|---|
| UI-PRO-06 | Build `IssuerProfile` from `Issuer`, `CatalogueEntry`, `EligibilityDecision` and `AvailabilityResult` instead of two new summaries | Removes renamed duplicates and supplies the missing J §4 fields (UI-GAP-01) | Project owner; contracts stream |
| UI-PRO-07 | Limit UI-side link checks to URL structure; state in F that the CIK check belongs to `CitationValidator` | Fixes UI-DEF-01 without a contract change | Contracts stream |
| UI-PRO-08 | Add the visitor advisory required by D12-R to the composer and the settings page | The record calls it "the only remaining expectation before first user-facing use" (`BASE:…/OPEN_DECISIONS.md:936-937`); UI-01 has none | Project owner (wording) |
| UI-PRO-09 | Move the demo services to `tests/fakes/` or a separately installed package, and fail start-up when the environment is production and the mode is not `live` | The mode defaults to `demo` when the variable is unset (`UI:cii/app_services/bundle.py:53`), so a misconfigured deployment would serve fictional companies | Project owner |
| UI-PRO-10 | Add UI test identifiers to N for: non-completed statuses, service-error display, session isolation, access gate, browser-level inert rendering, pagination | N has one line for the UI (`ARCH:N…:21`); see §12 | Project owner (N amendment) |
| UI-PRO-11 | Read the service mode through the settings module rather than `os.environ` | Settings are to be loaded and validated centrally (`ARCH:K…:76`; `ARCH:M…:26`); the base branch already has `cii/config.py` | UI implementer; base-branch owner |

---

## 8. Register D — Unresolved decisions

| ID | Decision | Relates to | Blocks |
|---|---|---|---|
| UI-DEC-01 | Access control: passcode gate or anonymous public access | D-22, D12-R | security phase; any exposure beyond localhost |
| UI-DEC-02 | Industry scope without a selection | D-37 | contract approval; M8 |
| UI-DEC-03 | Session and history persistence | D-24, D-28, retention direction | service integration |
| UI-DEC-04 | Visitor advisory wording and placement | D12-R | first user-facing use |
| UI-DEC-05 | What system status an unauthenticated visitor may see | P-UI-05, J §9 | contract approval |
| UI-DEC-06 | Progress mechanism | P-UI-01, I §7 | contract approval |
| UI-DEC-07 | Rate-limit basis | I §4.2, K T-01 | security phase |
| UI-DEC-08 | Dependency tooling, CI and the Streamlit pin | D-30, A-22 | integration |
| UI-DEC-09 | Where demo code lives and the default mode | M §1 | production readiness |
| UI-DEC-10 | Third-party font loading | K §2 | staging |
| UI-DEC-11 | Hosting and network exposure | D-23, ADR-0016 | staging |
| UI-DEC-12 | Page set and global elements | J §2, M §1 | contract approval |
| UI-DEC-13 | User-facing refusal, clarification and abstention texts | J §5, I §12 | service integration |
| UI-DEC-14 | Standing of UI-01 in the milestone plan | O, D-33 | planning |

### UI-DEC-01 — Access control: passcode gate or anonymous public access (blocking)

* **Source position A (v0.9.3).** D-22 is open; recommended default "Shared passcode gate + rate limits; no anonymous public URL" (`ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:30`). Dependent statements: threat T-01 control "access gate (D-22)" (`ARCH:K…:53`); Streamlit "behind the access gate" (`:124`); SEC-T-12 "Access gate blocks unauthenticated use" (`:141`); `app/main.py` holds the access gate (`ARCH:M…:10`); the Streamlit port is published on `127.0.0.1` "unless TLS termination and the access gate (D-22) are in place" (`ARCH:B_ADRS/ADR-0016-deployment-topology.md:15`); the M9 gate requires the access gate (`ARCH:N…:95`); the Admin page is "passcode-protected, D-22" (`ARCH:J…:120`).
* **Source position B (base branch).** D12-R, recorded as decided by the owner on 2026-11-23: "CII is a publicly accessible, anonymous chatbot. It does not require or provide login or authentication, registration, user accounts or profiles"; authentication is "not [an] independent approval gate or architecture blocker" (`BASE:…/OPEN_DECISIONS.md:890-892,915-920`). The record says it decides "residency and data handling only" (`:886-888`) and does not mention D-22.
* **UI-01.** No gate of any kind; the Admin page was left out on the ground that it is passcode-protected and authentication was outside the brief (`UI:cii/app_services/api.py:58-59`).
* **Questions for the owner.** (1) Does D12-R decide D-22 for the visitor-facing pages? (2) If access is anonymous, is the Admin page still gated, removed in favour of CLI commands (permitted descoping, `ARCH:O_MILESTONE_PLAN.md:94`), or something else? (3) Which controls replace the gate for threat T-01 (quota exhaustion)? (4) How are SEC-T-12, ADR-0016 decision 5 and the M9 criterion reworded?
* **Acceptance.** The D-22 row is decided in the register with an ADR-0016 / K amendment; J §9, M and N are consistent with it.
* **Approval.** Project owner.
* **Not assumed here.** This audit does not treat D-22 as decided either way.

### UI-DEC-02 — Industry scope without a selection (D-37)

* **Exact source wording.** "All research-ready issuers, capped at 12, with per-issuer quotas" — a *recommended default*; the decision is open and unticked (`ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:45`; `ARCH:Q_…CHECKLIST.md:105`). ADR-0011: "industry questions with no selection use all research-ready issuers up to a cap of 12" (`ARCH:B_ADRS/ADR-0011-agent-orchestration.md:19`). The "quota" is specified as `per_issuer_min = 1` and `final_k = min(max(8, 2 × n_issuers), 24)` (`ARCH:H…:172`; `ARCH:F…:923`). Contract limits of 12 exist on `RetrievalFilters.issuer_ids`, `Plan.target_ciks` and `AgentState.scope`.
* **What no source states.** Which 12 issuers are used when more than 12 are research-ready. No tier preference, recency rule or other ordering appears in H, I, F, ADR-0011 or the register.
* **UI-01 behaviour [executed].** The demo sorts by Tier A first, then most recent tracked filing date, then name, and keeps 12 (`UI:…/demo/research.py:446-465`; the code comment at `:451-452` says D-37 does not define this). With 14 research-ready issuers it drops one Tier A issuer (older filing) and the only Tier B issuer, although that Tier B issuer filed more recently than five of the Tier A issuers kept. The cap is a `Final` constant in the shared kernel (`UI:cii/contracts/agent.py:16`), asserted by tests (`UI:tests/unit/test_contracts.py:124-125`, `UI:tests/unit/test_demo_services.py:199-208`, `UI:tests/e2e/test_app_flows.py:93`), and stated to the user as "cap 12, decision D-37" (`UI:…/demo/research.py:461-464`; `UI:app/components/context_panel.py:223-227`). No test fixes the ordering.
* **A further unapproved behaviour [executed].** The sources apply the rule "with no selection". The demo also applies it when a selection exists but contains no research-ready issuer: a session with one facts-only issuer selected ran on 12 other issuers, none of them the selected one (`UI:…/demo/research.py:449`).
* **Questions for the owner.** (1) Approve the cap and quota as worded? (2) Selection rule when more than 12 qualify: an explicit ordering, a sample, or refuse and ask for a selection? (3) Behaviour when a selection has no research-ready issuer: clarification or catalogue-wide run? (4) Must the answer list the issuers included and left out (UI-GAP-05)? (5) Is the rule required to be deterministic for evaluation runs?
* **Acceptance.** D-37 decided in the register with the selection rule written into H §5 / I §4.2; a test fixes the order; user-facing text cites no undecided ID.
* **Approval.** Project owner.

### UI-DEC-03 — Session and history persistence

* **Sources.** J: selection saved to `chat_session`, survives reloads, session ID in the URL; history from `query_run` (`ARCH:J…:59,82`). Default retention 30 days (D-24, open); CII tables as the mechanism (D-28, open). Owner direction of 2026-11-24: "do not introduce long-term user-history storage"; keep visitor data "only for the minimum operational period justified by a concrete product or technical need"; no durations set; D-24 and D-28 not resolved (`BASE:…/OPEN_DECISIONS.md:163-171`).
* **UI-01.** Memory only; says so to the user (UI-DEF-16).
* **Questions.** (1) Is reload-survival still wanted? (2) Retention period for session, question and answer rows. (3) Is a visitor-visible history page in scope, given that `query_run` is in any case needed for traces and support? (4) Should history show the redacted or the typed question?
* **Approval.** Project owner (D-24, D-28).

### UI-DEC-04 — Visitor advisory wording and placement

D12-R expects the interface to advise visitors "not to submit sensitive, personal or confidential information" and not to present input as confidential (`BASE:…/OPEN_DECISIONS.md:906-911`). UI-01 contains no such text (a search of `app/` for "sensitive", "confidential" and "personal" finds none). **Needed:** approved wording and where it appears. **Approval.** Project owner.

### UI-DEC-05 — What system status an unauthenticated visitor may see

P-UI-05 exposes five component states with detail text to every visitor (`UI:app/pages/8_settings.py:50-55`, `UI:app/components/context_panel.py:270-276`). J §9 lists comparable information under Admin. **Needed:** the public subset (for example, chat available or not, with one sentence) and the admin subset. **Approval.** Project owner.

### UI-DEC-06 — Progress mechanism

Choose option A or B of §7.1, and amend I §7, J §11 and F §2.10 to match. **Approval.** Project owner; agents stream.

### UI-DEC-07 — Rate-limit basis

The specified limit is 20 questions per hour per session (`ARCH:I…:141`; `ARCH:K…:108`). In UI-01 a reload yields a new session and a fresh allowance **[executed]**, and under anonymous access (UI-DEC-01) the same holds for anyone. **Needed:** the key for the limit (session, `user_ref`, global, network address), what counts toward it (refusals, failures, retries), and the global ceiling that protects the shared model endpoint. **Approval.** Project owner.

### UI-DEC-08 — Dependency tooling, CI and the Streamlit pin

D-30 decides Python 3.12 with locked dependencies and says versions are pinned at M1. UI-01 pins `streamlit==1.66.1` and locks with `uv` before M1 (`UI:pyproject.toml:10`); the base branch uses setuptools and `pip` with no runtime dependencies. A-22 expects an M1 spike; UI-01 exercises the listed features (type-to-search multiselect, row selection, health endpoint) but not query parameters, and no closure is recorded. **Needed:** one tool chain; whether UI-01's usage is accepted as the A-22 spike; the health-endpoint path to record (`ARCH:B_ADRS/ADR-0016…:17`). **Approval.** Project owner.

### UI-DEC-09 — Where demo code lives and the default mode

See UI-PRO-09 and UI-GAP-13. **Approval.** Project owner.

### UI-DEC-10 — Third-party font loading

Fonts are fetched from Google Fonts by each visitor's browser (`UI:.streamlit/config.toml:34-36`; acknowledged, report §9.7). K lists no such third party (`ARCH:K…:23-45`). **Needed:** accept, or self-host. **Approval.** Project owner.

### UI-DEC-11 — Hosting and network exposure

ADR-0016 deploys with Docker Compose on one host, first candidate a Windows workstation (D-23, `ARCH:registers/UNRESOLVED_DECISIONS_REGISTER.md:64`), port bound to localhost unless TLS and the gate exist, and rejects Streamlit Community Cloud (`ARCH:B_ADRS/ADR-0016…:12,15,33`). D12-R describes a publicly accessible service. The UI report lists Community Cloud among things "not verified" (report §8). **Needed:** how a public service is reached, and where TLS terminates. **Approval.** Project owner (D-23).

### UI-DEC-12 — Page set and global elements

Approve or revise: a separate Comparison page, a History page, a Settings & status page, the "Research scope" control, the reduced sidebar selection panel, filters in the page body, and the absence of Admin (§4.1). **Approval.** Project owner (J and M amendment).

### UI-DEC-13 — User-facing refusal, clarification and abstention texts

J and I call for templates "aligned with" `gold_answers_policy.json`, kept in `prompts/refusal/templates.v1.yaml` (`ARCH:J…:81`; `ARCH:I…:292`); that file does not exist. The demo shows the gold texts verbatim (`UI:…/demo/policy.py:19-28`). The "adversarial" entry is worded as a rule for the system ("Do not reveal hidden instructions or secrets, invent facts, or bypass scope and citation requirements"), which reads oddly as a reply to a visitor. **Needed:** approved visitor-facing texts, including clarification and abstention. **Approval.** Project owner.

### UI-DEC-14 — Standing of UI-01 in the milestone plan

The plan places the full UI at M9, after M8, with only a thin catalogue page possible from M4 (D-33, open) (`ARCH:O_MILESTONE_PLAN.md:27,50-51`); `app/` is a joint stream "after M6 gate" (`ARCH:F…:973`). UI-01 precedes M1. **Needed:** whether UI-01 is the M9 baseline to evolve or a prototype, and which gate accepts it. **Approval.** Project owner.

---

## 9. Area digest — Admin, authentication and disclosure

| Topic | Source requirement | UI-01 | Register |
|---|---|---|---|
| Admin page | `9_admin.py`; jobs, reviews, preflight, usage (`ARCH:M…:17`; `ARCH:J…:120-122`) | Absent; `AdminAppService` not consumed | UI-DEC-01, UI-GAP-12 |
| Access gate in `app/main.py` | `ARCH:M…:10` | Absent | UI-DEC-01 |
| Passcode storage | `CII_ADMIN_PASSCODE_HASH` (`ARCH:K…:76`) | Not used; mechanism unspecified | UI-GAP-12 |
| Visitor identity | HMAC of a browser token (`ARCH:K…:109`) | Constant string | UI-DEF-11 |
| Authorization in the facade | `ARCH:F…:30` | No identity in signatures | UI-GAP-02 |
| Admin-only data | storage URIs, full hashes, excluded categories (`ARCH:J…:35,118`) | Not exposed by the provisional views; not enforced by any contract | UI-GAP-02 |
| System status | under Admin in J §9 | Shown to everyone | UI-DEC-05 |
| Job-creating action | "Request refresh" (`ARCH:J…:67`) | Available to any visitor; identity `"ui"` | UI-DEF-11, UI-DEF-14 |
| E2E "admin gate", SEC-T-12 | `ARCH:N…:21`; `ARCH:K…:141` | No test | UI-TST-08 |

---

## 10. Area digest — Behaviours that are demo-only or would mislead in live mode

| Behaviour | Evidence | Why it matters in live mode | Register |
|---|---|---|---|
| "Verified" badge on citations | `UI:app/components/badges.py:46`; demo critic checks structure only (report §9.1) | Wording must reflect what `CitationValidator` actually checked | UI-GAP-06 |
| SEC link buttons | Disabled in demo (`UI:app/components/evidence.py:70-74`) | The live link path (`:76-79`) has never been rendered or tested | UI-TST-05 |
| Progress trail and timings | Measured over templates, milliseconds (`UI:app/components/answer.py:52-53`) | Live runs take seconds and can be cut off | UI-GAP-04 |
| Turn left without an answer | `UI:app/components/answer.py:122-123` | After a disconnect the run may have finished server-side | UI-GAP-04 |
| Retry | `UI:app/components/answer.py:173-180` | New run, current scope, counts toward limits | UI-DEF-17 |
| Research scope control and captions | `UI:app/components/context_panel.py:206-228` | Predicts service behaviour it does not control | UI-GAP-10 |
| "cap 12, decision D-37" | `UI:…/demo/research.py:461-464` | Cites an open decision | UI-DEC-02 |
| "Nothing is persisted" | `UI:app/pages/7_history.py:16-17`, `UI:app/pages/8_settings.py:66` | False once runs are stored | UI-DEF-16 |
| Question text in the thread vs history | raw in `Turn.question`; `QueryRunSummary.question` unredacted in demo (`UI:…/demo/research.py:1036-1048`) | Stored text is redacted (`ARCH:E…:1186`) | UI-DEC-03 |
| Copy | `UI:app/components/answer.py:169-172` | Copies `[n]` markers without the source list | UI-TST-11 |
| System status rows | all "Not connected" (`UI:…/demo/services.py:211-247`) | `available` and `degraded` are never exercised | UI-TST-06 |
| Outage switches | `UI:app/pages/8_settings.py:88-117` | Exist only in demo | — |
| Refresh | always refused (`UI:…/demo/services.py:105-110`) | Success path untested | UI-DEF-14 |
| Rate limit | per session object (`UI:…/demo/research.py:435-437`) | Reset by reload | UI-DEC-07 |
| Trace IDs | `demo-…` (`UI:…/demo/research.py:421`) | Real IDs must resolve in the tracing backend (D-16: local tracer) | §11 |
| Selection kept across "New research" | `UI:app/components/state.py:153-156` | Intended; depends on persistence choice | UI-DEC-03 |

---

## 11. Area digest — Rendering, input, privacy, deployment

### 11.1 Rendering, links, input, privacy, accessibility

| Control | State in UI-01 | Evidence | Register |
|---|---|---|---|
| HTML disabled for content | Met; only two static `st.html` calls | `UI:app/components/theme.py:30`, `UI:app/components/shell.py:32`; `UI:tests/unit/test_architecture.py:79-89` | — |
| HTML, links, images, math in answers | Neutralized by regular expressions | `UI:app/components/safe.py:46-59` | UI-TST-04 |
| Streamlit directives in answers | Not neutralized | — | UI-DEF-02 |
| Outbound links | SEC Archive only, structure-checked; no query, port or credentials | `UI:cii/contracts/sec_links.py:16-39` | UI-DEF-01 |
| Sub-directory document names (`xsl…/`) permitted by `DocumentName` | Rejected by the UI check **[executed]** | `ARCH:F…:404`; `UI:…/sec_links.py:30` | S4; not a corpus form |
| Link attributes (`rel`, new tab) | Left to `st.link_button`; not verified | `UI:app/components/evidence.py:76-79` | UI-TST-05 |
| Question length | 2,000 enforced in the widget and the demo service | `UI:app/pages/3_research.py:185` | — |
| Other text inputs | Search ≤ 100; accession unchecked | `UI:app/pages/1_catalogue.py:30-32`; UI-DEF-04 | UI-DEF-04 |
| File uploads | None; limit set to 1 MB | `UI:.streamlit/config.toml:9` | — |
| CSV download | Issuer names and values written unquoted for spreadsheet formulas | `UI:app/components/finance_ui.py:81-119` | S4 hardening |
| Secrets | None in code or configuration; a pattern test exists | `UI:tests/unit/test_architecture.py:117-120` | — |
| Logging | No logger in `app/` or `cii/`; uncaught errors go to Streamlit's log with raw messages, including typed input | UI-DEF-04, UI-DEF-07 | UI-TST-13 |
| Personal data | Question text held in session memory; no masking in the UI (masking is a service duty, `ARCH:K…:109`) | `UI:app/components/state.py:29-37` | UI-DEC-03, UI-DEC-04 |
| Retention | None (memory) | — | UI-DEC-03 |
| Colour not the only signal | Badges carry text | `UI:app/components/badges.py` | — |
| Reduced motion | Media query and a session switch | `UI:app/theme/components.css:418`, `UI:app/components/theme.py:13-18` | — |
| Keyboard, screen reader, contrast | One manual observation (focus outline on navigation links, report §8); icon-only buttons have an empty label and rely on the tooltip (`UI:app/components/context_panel.py:83-91,119-127`); translucent surfaces not contrast-checked; light theme only; no high-contrast handling | — | UI-TST-02 |

### 11.2 Deployment, configuration, operations (nothing was deployed)

| Topic | Source requirement | UI-01 state | Implication |
|---|---|---|---|
| Hardening settings | XSRF on, usage stats off, headless (`ARCH:K…:124`) | Set in `.streamlit/config.toml`, which Streamlit reads from the working directory; the README says to run from the repository root (`UI:README.md:39-41`) | A container started elsewhere silently loses XSRF, the error-detail setting and the theme. Set them through the image or environment. |
| Bind address | Localhost unless TLS and gate (`ARCH:B_ADRS/ADR-0016…:15`) | Not set; Streamlit's default applies | Decide with UI-DEC-11. |
| Cookie secret | — | Not set; generated per process | Cookies do not survive a restart or span replicas (A-13 fallback adds replicas, `ARCH:registers/ASSUMPTIONS_REGISTER.md:19`). |
| Runtime configuration | Central validated settings (`ARCH:K…:76`) | `os.environ` read directly for `CII_SERVICE_MODE` (`UI:cii/app_services/bundle.py:53`); variable absent from `BASE:.env.example` | UI-PRO-11. |
| Default mode | — | `demo` when unset | UI-PRO-09. |
| Dependencies | Locked with hashes; `pip-audit`, licence check (`ARCH:K…:122`) | `uv.lock` with hashes; no audit step; conflicts with the base project file | UI-DEF-15, UI-DEC-08. |
| Health check | Streamlit health endpoint, path verified at M1 (`ARCH:B_ADRS/ADR-0016…:17`) | Report states the endpoint answered; path not recorded; no Dockerfile or Compose file on either branch | Record at M1. |
| Observability | Structured logs with `trace_id`, `query_run_id` (`ARCH:L_EVALUATION_AND_OBSERVABILITY.md:180`) | None; trace ID displayed only | Add at the facade when live services exist. |
| Session isolation | ≤ 5 simultaneous users (A-13) | Service bundle built per browser session and held in session state (`UI:app/components/state.py:52-60`) **[executed: two sessions are independent]** | Good for demo. Live services need process-wide singletons (connection pool, the two-call semaphore of `ARCH:J…:140`) while state stays per session. Not tested under a real server. |
| Memory | — | Full envelopes, traces and tables kept per session with no bound (`UI:app/components/state.py:143-150`; `UI:app/pages/4_financials.py:82`) | Bound or page them. |
| Stylesheet | — | Three files read from disk on every rerun (`UI:app/components/theme.py:21-23`); selectors target Streamlit's internal test IDs | Fragile across Streamlit upgrades; pin and re-verify. |
| External requests from the browser | none listed in K | Google Fonts | UI-DEC-10. |
| Secrets management | `.env` outside the repository; secrets under `/run/secrets` (`ARCH:K…:77`) | No secrets today | `.streamlit/secrets.toml` is not in `BASE:.gitignore`; keep secrets out of Streamlit's own mechanism or add the ignore rule. |

---

## 12. Tests — what they prove and what they do not

**Re-run for this audit:** `uv run pytest` on `accf63d` → 219 passed. The report's architecture-suite figure (847 passed, 130 skipped) was not re-run.

| Proven by the existing suite | Evidence |
|---|---|
| Enumeration values equal conventions §3; warning texts equal J §6; limits and disclaimer | `UI:tests/unit/test_contracts.py` |
| Demo metric definitions mirror the specification; decimal arithmetic and warning paths of the demo calculator | `UI:tests/unit/test_demo_metrics.py` |
| Demo service behaviour: defaults, search, selection limits, progress order, policy refusals, rate limit, simulated outage, determinism | `UI:tests/unit/test_demo_services.py` |
| Sanitizer cases for HTML, links, images, math; structural URL validation | `UI:tests/unit/test_safe_rendering.py` |
| `app/` imports only the facade and contracts; no `unsafe_allow_html`; configuration strings present | `UI:tests/unit/test_architecture.py` |
| Each page renders in demo mode without a Python exception; main flows complete; no Python-level socket connection | `UI:tests/e2e/test_app_flows.py`, `UI:tests/conftest.py:30-41` |

These are tests of the demo services and of the UI against them. They are not evidence about the production modules, which do not exist.

| ID | Not tested | Note |
|---|---|---|
| UI-TST-01 | Browser compatibility | No automated browser test in the repository. The report describes one manual headless-Chromium session and says Safari and Firefox were not checked. |
| UI-TST-02 | Accessibility | No automated or manual audit; screen readers not checked (report §8). |
| UI-TST-03 | Multi-user and concurrency | `AppTest` runs one in-process session. No test of simultaneous sessions, shared singletons or the concurrency cap. |
| UI-TST-04 | Inert rendering in a real DOM | SEC-T-06 asks that payloads "render inert"; only string-level checks exist. Directives are uncovered (UI-DEF-02). |
| UI-TST-05 | Live link rendering | Links are disabled in demo; `st.link_button` output and attributes never rendered. |
| UI-TST-06 | Live service failures | No test raises a `CIIError` from a service (UI-DEF-07); `available` / `degraded` states unexercised. |
| UI-TST-07 | Non-completed answers in the UI | No UI test for `abstained`, `timed_out`, `budget_exhausted`, `failed`; "abstain" appears in no test (UI-DEF-03). |
| UI-TST-08 | Authentication, access gate, admin | Nothing to test yet; N's E2E line and SEC-T-12 require it. |
| UI-TST-09 | Operation with F §2.10 services only | Extensions are always present in tests (UI-DEF-06). |
| UI-TST-10 | Pagination, caching, reload, URL parameters | Dataset has 19 issuers; none of these paths exist. |
| UI-TST-11 | Downloads and copy | Presence of the CSV button only; contents, formula-safe quoting and the copied text are unchecked. |
| UI-TST-12 | D-37 ordering | Tests fix the cap and the "12 of 14" text, not which issuers are kept. |
| UI-TST-13 | Logging and redaction | No assertions on what reaches the server log. |
| UI-TST-14 | Contract schema snapshots (CT-01), `import-linter`, coverage targets (`ARCH:N…:26,32`) | Not configured. |
| UI-TST-15 | Dependency audit, secret scan, image scan, health check in a container | No CI runs the UI suite at all (UI-DEF-15). |
| UI-TST-16 | Display formatting (Eastern Time conversion, money formatting helpers) | No direct tests of `UI:app/components/format.py`. |

---

## 13. Phased UI implementation roadmap

Each phase lists what it needs before it starts, the register items it closes, and how to tell it is finished. Later phases depend on architecture milestones that have not begun; this roadmap schedules nothing and authorizes nothing.

| Phase | Starts when | Work (register items) | Finished when |
|---|---|---|---|
| **0 — Demo hardening** | Owner asks the UI implementer to continue on the UI branch. No architecture change needed. | UI-DEF-02, 03, 04, 05, 06, 07, 12, 13, 16, 17; mode-aware wording; tests UI-TST-04 (string level), 06, 07, 09, 11, 16; advisory text once UI-DEC-04 gives the wording | All Demo-manifest defects closed with a test each; the suite passes with extensions removed; no user-facing text cites an undecided decision. |
| **1 — Contract approval** | Owner is ready to review an F / J / M / N revision. | UI-GAP-01, 02, 03, 05, 06, 07, 10, 13, 14; verdicts on P-UI-01 … 05; UI-DEC-02, 05, 06, 12, 13; UI-PRO-06, 07, 10 | F revision approved with every UI-facing type defined; contract version bumped; JSON Schemas exported and snapshot-tested; PROVISIONAL and PROPOSED labels gone from code; D-37 recorded. |
| **2 — Service integration** | Phase 1 complete, and the supplying milestones have delivered: catalogue (M2), availability (M4), retrieval (M6), finance (M7), agent (M8). | Live facades behind `cii.app_services`; UI-DEF-01, 08, 09, 10, 14, 15; UI-GAP-04, 08, 09, 11; UI-DEC-03, 08, 09; fakes moved per UI-PRO-09 | E2E smoke passes against fakes of the real interfaces with a fake model and recorded SEC fixtures (`ARCH:N…:21`); the lineage test LIN-01 holds for citations shown in the UI; no literal dates remain in `app/`. |
| **3 — Security** | UI-DEC-01 decided. | UI-DEF-11; UI-GAP-12; UI-DEC-04, 07; access gate or its replacement; admin page or CLI substitute; UI-TST-04 (browser level), 08, 13 | SEC-T-06, SEC-T-07 and SEC-T-12 (as reworded) pass; two sessions cannot read each other's data; log redaction shown by test. |
| **4 — Staging** | Phases 2 and 3 complete; host chosen (D-23) and M1 host checks passed. | §11.2 items; UI-DEC-10, 11; UI-TST-01, 02, 03, 05, 10, 15; health check recorded; structured logging | Runs from the built image with hardening settings applied regardless of working directory; browser matrix and accessibility review recorded; multi-session test passes; dependency audit clean. |
| **5 — Production readiness** | Staging complete. | M9 gate criteria (`ARCH:N…:95`): full security suite, image and secret scan, traces visible, runbook; UI-DEC-14 closed | Owner signs the M9 gate. |

**Dependencies outside the UI.** A-22 spike and preflight (M1); D-11 corpus window (M5); D-19 metric catalogue (M7); D-24, D-28, D-35, D-37 (M8); D-22 (M9); the refusal template file (I §12).

---

## 14. Unresolved questions for the owner

1. Does D12-R settle D-22 for visitor-facing pages, and what happens to the Admin gate? (UI-DEC-01)
2. D-37: is the cap approved, and which issuers are used when more than 12 qualify? (UI-DEC-02)
3. Should a selection survive a reload and should visitors see a history, given the 2026-11-24 retention direction? (UI-DEC-03)
4. What is the approved wording and placement of the visitor advisory? (UI-DEC-04)
5. Which progress mechanism: generator stream or start-and-poll? (UI-DEC-06)
6. Are the provisional types to be approved as drafted, or replaced by compositions of the defined contracts? (UI-GAP-01, UI-PRO-06)
7. What may an unauthenticated visitor see of system status? (UI-DEC-05)
8. On what key is the rate limit enforced, and what counts toward it? (UI-DEC-07)
9. One tool chain for dependencies and CI; is UI-01 accepted as the A-22 spike? (UI-DEC-08)
10. Where does demo code live, and may a production start default to demo? (UI-DEC-09)
11. Google Fonts: accept or self-host? (UI-DEC-10)
12. How is a publicly accessible service hosted under ADR-0016? (UI-DEC-11)
13. Is the UI-01 page set approved as a J / M amendment? (UI-DEC-12)
14. Who writes and approves the visitor-facing refusal, clarification and abstention texts? (UI-DEC-13)
15. Is UI-01 the M9 baseline or a prototype? (UI-DEC-14)

---

## Appendix A — Reproduction notes for executed findings

All runs used the UI branch's lock file in a separate checkout. Probe scripts were temporary and are not part of any branch.

| Finding | Input | Observed |
|---|---|---|
| Suite | `uv run pytest` | 219 passed |
| UI-DEF-01 | `is_valid_archive_url("https://www.sec.gov/Archives/edgar/data/1751788/000175178826000147/dow-20260930.htm", accession="0001751788-26-000147", cik=…)` (document name illustrative; only the URL structure is checked) | `True` for `0001751788`; `False` for `0000029915` |
| UI-DEF-02 | `sanitize_answer_markdown(":green-badge[:material/verified: Verified]")` | Returned unchanged |
| UI-DEF-03 | `AppTest`: select one issuer; ask a question the demo abstains on; then a normal question | Abstained: no "Data freshness"; completed: present |
| UI-DEF-04 | `AppTest`: sources page, accession field = `abcdefghij-kl-mnopqr` | One exception element; Pydantic `ValidationError` in the log |
| UI-DEF-05 | `AppTest`: catalogue page, clear Category, then Tier | Issuers shown 15 → 9 → 7; widgets empty |
| UI-DEF-06 | `AppTest` with the bundle's `research_history` set to `None`; select one issuer | Picker value `[]`; composer disabled; no exception |
| UI-DEF-07 | `AppTest` with a stream that raises `ModelError(LLM_TIMEOUT, …)` | Generic Streamlit error; `user_message` absent; next rerun shows "returned no answer" |
| UI-DEF-15 | `git merge-tree --write-tree` of base and UI heads | Conflicts: `README.md`, `cii/__init__.py`, `pyproject.toml` |
| UI-DEF-17, UI-DEC-07 | 21 questions in one demo session; then one in a new session with the same `user_ref` | 21st `budget_exhausted`, 21 history rows; new session `completed` |
| UI-GAP-03 | `open_session("anon:abc")` twice | Two different session IDs |
| UI-DEC-02 | Industry question, no selection; and with one facts-only issuer selected | 12 of 14 kept in tier-then-recency order; with the selection, 12 issuers in scope, the selected one not among them |
| §11.2 isolation | Two `AppTest` sessions | Independent selection; separate bundle objects |

## Appendix B — Limits of this audit

* No browser was used; statements about rendered output rest on `AppTest` element trees and code reading.
* No live service was contacted; every statement about live mode is an inference from code and contracts.
* Line numbers refer to the commits named in the header and will drift.
* The AMB-08 documents were read only for decisions that bear on the UI; this register takes no position on that proposal.
