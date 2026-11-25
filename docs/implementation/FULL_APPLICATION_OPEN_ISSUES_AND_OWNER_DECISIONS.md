# Full application — open issues and owner decisions (Phase 3)

Branch `integration/full-application-20261125`, draft PR
[#23](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/23). Each decision states the
interim behaviour actually implemented, so nothing waits silently on an answer.

## A. Decisions raised by the integration (new)

| # | Question | Interim behaviour (implemented) | Options | Recommendation |
|---|---|---|---|---|
| **OD-INT-1** | **How many issuers may a visitor select explicitly: 5 or 12?** The sealed architecture caps an explicit selection at 5 (D-35: `chat_session` CHECK, agent ingress `SELECTION_MAX_ISSUERS`, `ComparisonRequest` 2–5). ADR-0017 D-04 keeps "the existing maximum of 12 research-ready issuers" for the research context, and the UI phase and the brief let a visitor pick 12. | The backend enforces 5 explicit issuers per question and per comparison (422 `INPUT_TOO_MANY_ISSUERS`) and reports it as `Capabilities.max_selected_issuers = 5`; the UI's picker and comparison now honour it. The D-04 research context (selected first, then recency, then CIK) stays capped at 12. | (a) Keep 5 explicit / 12 context. (b) Raise the explicit cap to 12 for questions and comparisons by an additive ADR amending D-35 (two constants and their tests; the persisted `chat_session` selection, used only by the internal routes, can stay at 5). (c) 12 for questions, 5 for comparisons. | **(b)**: the industry path already plans for 12 issuers (`industry_final_k`), the UI is built for 12 and the brief says 12. Until then (a) is what runs. |
| **OD-INT-2** | **May the public API show an artifact's full SHA-256?** J §8 keeps full hashes admin-only (the internal routes send a 12-character prefix). ADR-0018 accepted the UI schemas as canonical, and `ArtifactView.sha256` there is a required full digest. | Full SHA-256 of **original** artifacts is shown on the filing page (the later ADR-0018 schema). Derived artifacts are not listed. | (a) Confirm full digests in public (they are hashes of public SEC documents; they make the provenance chain verifiable by anyone). (b) Amend the contract to a prefix. | **(a)**, recorded as an ADR-0018 addendum. |
| **OD-INT-3** | **What happens to the backend's original routes?** They collide with the canonical paths, so they moved to `/api/internal/v1`. | Mounted outside production, **off in production** unless `CII_API_INTERNAL_ROUTES_ENABLED=true`. Same middleware and session controls; a pending public session cannot use them. | (a) Retire them now. (b) Keep them internal (off in production) until the SSE stream or jobs view is wanted in v2. | **(b)**, with a removal date chosen when v2 is planned. |
| **OD-INT-4** | **Approve contract 1.1.0** (additive: the ADR-0018 session path, documented 422s, optional `max_selected_issuers`). | Served and generated. | approve; amend | Approve. |
| **OD-INT-5** | **Local-development choices.** Trust authentication and a throwaway CA for the compose PostgreSQL (port not published); one development image that contains the synthetic test fixtures; `tools/dev_synthetic_backend.py` imports test fakes and has no language model. | As described; documented as local only; the synthetic backend refuses production. | approve; change | Approve as development tooling only. |
| **OD-INT-6** | **Advisory structure.** The canonical advisory needs headings, processors and collected data. They were added to `config/visitor_advisory.v1.yaml` as a restatement of the existing draft statements (no new claim). | Draft; all verification flags false. | review with A5 | Review together with A5 before any public release. |

## B. Product values still open (carried, not inferred)

| # | Item | Interim behaviour |
|---|---|---|
| A3 | `capex_to_revenue_fy` formula, period basis, units and provenance | Not in the metric catalogue; requesting it returns 422 `CALC_UNKNOWN_METRIC`. |
| A4 | Comparison thresholds and FX policy | No numeric threshold: periods are "aligned" only when the resolved period ends are equal; `comparable` = aligned periods, consistent units and currency. Backend non-comparability warnings and alignment notes are passed through. |
| A5 | Visitor advisory wording; provider logging, retention and processor sharing | Draft notice; `retention_verified=false`; not for public release. |
| A6 | Session TTL and rate-limit values and scope | Configurable defaults (24 h, 60 requests/min per client, 20 questions/h and 1 active per session). The contract has no per-hour field, so `ServiceLimits.queries_per_minute` reports 1. |
| D06 | Dense-unit token budget, pinned tokenizer, physical layout | No defaults; index builds and research stay unavailable until set. |
| — | Chat context window (`CII_IIT_CHAT_MAX_CONTEXT_TOKENS`) | No default; research unavailable until set. The owner-supplied IIT guide documents **8,192 combined tokens** per call (and ≤ 1,024 output tokens, which CII respects); recommendation: set 8192, optionally confirmed by the preflight. |

## C. Live-operation approvals and live checks

SEC egress; migrations on Supabase; Supabase Storage bucket and uploads; writes to one named Qdrant collection. All
gates are off by default; none was set in this phase.

Live checks: the owner supplied the chat CA (`vm04-ca.crt`), the embedding access bundle (CA, quickstart, shared
embedding key) and the IIT Track B guide. **The chat (group) API key was not included**, so a live chat check also needs
it. The read-only checks cannot run from the Claude Code cloud session: a direct TLS handshake to `103.42.50.41:1034`
and `:1035` was refused immediately (no key sent), and the session proxy does not carry non-443 HTTPS. The embedding
live check was attempted once with the supplied key and reported `EMBED_FAILED / connection` without sending anything.
The commands to run on the owner's machine are in `docs/runbooks/PROVIDER_CONFIGURATION.md`.

## D. Carried from the phase registers

* UI: approval of the new UI dependencies and fonts (UI O-7); archive the earlier UI branch `claude/clever-noether-d0dzb6`
  (UI O-8); selection and conversation do not survive a browser reload (UI limitation 3); no admin page (UI O-5).
* Backend: bulk submissions discovery, Rule 12b-25 (NT) assessment, `CorpusService`, canary re-embedding, agent tracing,
  retention GC job and the evaluation runner are not implemented; ingestion goldens are synthetic
  (`PHASE_BACKEND_OPEN_ISSUES_AND_OWNER_DECISIONS.md`).
* Secret scanning: the historical synthetic test strings are allowlisted per exact commit and path (owner remediation on
  PR #22). CI's `security-scans` passed on this PR.

## E. Known limitations of the integrated application

1. **No live provider has been contacted** by this phase; every workflow ran against fakes or synthetic data.
2. **Not production-ready.** No deployment, hosting, TLS termination for the UI/API, backup, monitoring or retention job.
3. Aggregate research activity on the dashboard is `unavailable`; issuer `business_description` and
   `latest_reporting_period` are not provided by the backend yet.
4. `scope: "industry"` is advisory: the agent's planner decides the scope from the question's intent; the answer's
   `context` reports the scope actually used. `conversation_id` and `follow_up_of` are accepted and ignored.
5. The visitor's full selection for the answer's `context` is kept in process memory; after an API restart (or with
   several API processes) `user_selected` falls back to the research-ready issuers the runner received.
6. Catalogue list views read issuer profiles one by one (cached 5 minutes) — fine for a few hundred issuers.
7. Rate limits are in-process; several API processes multiply them.
8. Quarterly series step through Q1–Q3; Q4 is not computed separately (the 10-K covers the year).
9. Browser verification covered Chromium at 1440 px in this phase (the UI phase covered 820 px); no screen-reader or
   keyboard-only walkthrough.
