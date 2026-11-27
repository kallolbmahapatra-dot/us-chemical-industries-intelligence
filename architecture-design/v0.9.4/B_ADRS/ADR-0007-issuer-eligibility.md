# ADR-0007: Issuer Eligibility — SIC Default, Business Category, Classification and Adjudication

**Status:** Proposed (2026-11-23) · **Relates to:** ADR-0001, ADR-0003 (baseline), `config/INDUSTRY_ELIGIBILITY_RULES.json` v1.0.0 · **Decisions:** D-02, D-03, D-04, D-05, D-06, D-07, D-08, D-31

## Context

SIC is a discovery feature, not proof of eligibility (baseline). The baseline rules contain inconsistencies (V-02 … V-05): coatings/soaps appear as both core and adjacent; industrial gases are adjacent although no distinct SEC SIC exists for them; several SEC SIC codes in the family are unmapped; consumer-products SICs (2840/2842/2844) may contain non-chemical manufacturers. Reviewer time is scarce, and the SEC `description` field is often empty (V-32).

## Decision

1. **Three independent axes** are stored separately and never conflated:
   * **Industry classification** (`core | adjacent | excluded | review_required`) — from eligibility decisions;
   * **SEC reporting status** (`active | inactive | deregistered | never_periodic | unknown`) — from filing history;
   * **Availability tier** (A/B/C, published with `REVIEW_REQUIRED`) — from data checks (ADR-0015).
2. **Rule pipeline** (deterministic, versioned in `specs/eligibility_rules.v1.1.proposed.yaml`; the baseline JSON is not modified):
   1. *Hard rules*: SIC in 2833–2836 → `excluded / pharma_biotech_diagnostics` (applies to already-known issuers whose SIC moved); `entityType ≠ operating` → `excluded / non_operating_entity`.
   2. *SIC default*: map SIC → provisional `business_category` and default classification (e.g. 2821 → `plastics_resins_elastomers` → core; 2851 → `paints_coatings` → adjacent; 2800/2840/2842/2844 → `review_required`).
   3. *Keyword signals* on the conformed name and, when available, the Item 1 excerpt of the latest 10-K: they can only **raise a review flag or suggest a category**, never auto-exclude.
   4. *Category → classification* mapping (single table in the rules file; adjacent includes `paints_coatings`, `soaps_detergents_cleaning`, `surface_active_agents`, `industrial_gases`, `specialty_ingredients`).
   5. **Auto-approval**: if the SIC default is core/adjacent, no review flag fired and `entityType = operating`, the rule decision is effective (`decision_basis = rule`). Otherwise `review_required`. A random 10 % spot-check sample of auto-approved issuers is exported for review each discovery run (D-07).
3. **Decisions are append-only** rows in `issuer_eligibility_decision` with `rules_version`, `rule_trace`, `reason_codes`, `evidence` and `decided_by`; `issuer.current_decision_id` points at the effective one. Manual decisions require a rationale (≥ 20 characters, CHECK constraint) and at least one evidence reference.
4. **Manual decisions are sticky**: later rule runs never override them. A *material change* (SIC change, `entityType` change, new `merged_into`/`duplicate_of` relationship) creates a new `review_required` decision that cites the change.
5. **Review workflow (MVP)**: `cii catalogue review export` writes a CSV with issuer facts, rule trace and Item 1 excerpt link; reviewers fill `decision_classification, decision_business_category, rationale, evidence_note` (column list in G §4.8); `cii catalogue review import --reviewer <id>` validates and records decisions in one transaction. CSV files are committed under `data/manifests/catalogue/reviews/` for audit (D-31).
6. **Domicile**: `incorporation_code` (EDGAR `stateOfIncorporation`, as reported), resolved through a reference table snapshot of SEC's EDGAR state/country codes; `us_domiciled = incorporated in a US state or DC`; territories flagged; business-address country stored separately (D-08). A foreign-incorporated issuer is never labelled US-incorporated because of a US listing.
7. **Default catalogue visibility**: research-eligible (`core`/`adjacent`, `active`) and `published_tier ∈ {A, B}`; filters can reveal Tier C; `review_required` and `excluded` issuers are visible only on the admin page.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| SIC-only eligibility | Explicitly rejected by baseline; consumer-products and holding-company noise. |
| Manual review of every candidate | Disproportionate for the time available; replaced by targeted review + spot-check. |
| LLM-based classification | The LLM is not an authority; quota cost. May be added later as a *suggestion* stored with `decided_by = suggestion:llm`, never effective without a reviewer. |
| Editing the baseline rules JSON | Forbidden; a new versioned file is proposed instead. |

## Consequences

* Positive: reproducible decisions with full audit trail; borderline issuers are never discarded silently.
* Negative: SIC 2840/2842/2844 and 2800 candidates need reviewer time before they become selectable.

## Verification

* Unit tests: rule truth tables per SIC code; stickiness of manual decisions; material-change re-review.
* M2 gate: every research-eligible issuer has exactly one effective decision; every manual decision has rationale and evidence; spot-check sample exported.
