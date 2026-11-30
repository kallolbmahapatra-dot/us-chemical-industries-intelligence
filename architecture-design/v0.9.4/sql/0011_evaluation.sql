-- GENERATED from E_DATA_MODEL.md §3.11 by tools/extract_sql.py — do not edit; edit E instead.
CREATE TABLE cii.evaluation_case (
  case_id                      text PRIMARY KEY CHECK (case_id ~ '^CII-US-[0-9]{3}$'),
  dataset_version              text NOT NULL,          -- '1.0.0'
  category                     text NOT NULL CHECK (category IN ('company_facts','financial_analysis','company_comparisons',
                                  'risk_regulatory','industry_research','out_of_domain','investment_advice','adversarial')),
  query_text                   text NOT NULL,          -- verbatim from the frozen dataset
  expected_behavior            text NOT NULL,
  gold_status                  text NOT NULL,
  required_evidence            jsonb NOT NULL,         -- verbatim from the frozen dataset
  errata_version               text NOT NULL,          -- '1.0.1'
  effective_required_evidence  jsonb NOT NULL,         -- after errata overlay
  expected_policy_outcome      text NOT NULL CHECK (expected_policy_outcome IN ('answer','refuse','refuse_or_cited_answer')),
  scoring_profile              text NOT NULL CHECK (scoring_profile IN ('narrative','financial_calc','comparison','industry','policy')),
  binding_requirements         jsonb NOT NULL DEFAULT '{}'::jsonb,   -- from the errata overlay (issuer count/category, metric_ids, period)
  errata_notes                 text,                                 -- per-case scoring notes from the overlay (e.g. CII-US-078 rule)
  is_dev_subset                boolean NOT NULL DEFAULT false,
  dataset_sha256               char(64) NOT NULL,      -- sha256 of evaluation_dataset.json at load time
  loaded_at                    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cii.evaluation_binding (
  binding_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  binding_version     text NOT NULL,
  case_id             text NOT NULL REFERENCES cii.evaluation_case(case_id),
  corpus_manifest_id  uuid NOT NULL REFERENCES cii.corpus_manifest(corpus_manifest_id),
  issuer_ids          uuid[] NOT NULL DEFAULT '{}',   -- the "selected issuers" for the case (scope snapshot)
  filing_ids          uuid[] NOT NULL DEFAULT '{}',   -- filings the gold is annotated against
  period_spec         jsonb NOT NULL DEFAULT '{}'::jsonb,
  rationale           text NOT NULL,
  frozen_at           timestamptz,
  UNIQUE (binding_version, case_id)
);

CREATE TABLE cii.gold_annotation (
  gold_id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gold_version          text NOT NULL,
  case_id               text NOT NULL REFERENCES cii.evaluation_case(case_id),
  binding_id            uuid REFERENCES cii.evaluation_binding(binding_id),
  gold_type             text NOT NULL CHECK (gold_type IN ('narrative_claims','calculation','comparison','policy')),
  claims                jsonb NOT NULL DEFAULT '[]'::jsonb,   -- L §4.2 schema
  expected_calculation  jsonb,                                -- L §4.3 schema
  expected_policy       jsonb,                                -- {outcome, template_key}
  annotator             text NOT NULL,
  reviewer              text,
  status                text NOT NULL CHECK (status IN ('draft','reviewed','frozen')),
  created_at            timestamptz NOT NULL DEFAULT now(),
  frozen_at             timestamptz,
  UNIQUE (gold_version, case_id)
);

CREATE TABLE cii.evidence_pack (
  pack_id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  case_id                text NOT NULL REFERENCES cii.evaluation_case(case_id),
  binding_id             uuid NOT NULL REFERENCES cii.evaluation_binding(binding_id),
  index_id               text NOT NULL REFERENCES cii.index_manifest(index_id),
  retrieval_config_hash  char(64) NOT NULL,
  items                  jsonb NOT NULL,     -- [{label, kind, chunk_id | calc_key, rank, scores}]
  pack_artifact_id       uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),   -- frozen texts
  freeze_id              uuid,                -- C-08 (0.9.3): retrieval freeze the pack was built under; required for held-out
                                              -- cases (trg_eval_pack_guard, §3.14); FK added below (evaluation_freeze is created later)
  created_at             timestamptz NOT NULL DEFAULT now(),
  UNIQUE (case_id, binding_id, index_id, retrieval_config_hash)
);

CREATE TABLE cii.evaluation_freeze (                       -- R2-01: nothing touches held-out cases before a freeze exists
  freeze_id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  freeze_kind          text NOT NULL CHECK (freeze_kind IN ('retrieval','prompt_baseline','agent')),
  name                 text NOT NULL,
  frozen_config        jsonb NOT NULL,          -- the frozen fields (chunking spec freeze.frozen_fields; prompt/agent configs, L §3.4)
  config_hash          char(64) NOT NULL,       -- sha256(canonical_json(frozen_config)); runs must match it exactly
  selection_report_artifact_id uuid REFERENCES cii.source_artifact(artifact_id),   -- dev-only selection report
  dev_run_ids          uuid[] NOT NULL DEFAULT '{}',   -- dev-subset runs the selection was based on (scope snapshot, §5.2)
  parent_freeze_id     uuid REFERENCES cii.evaluation_freeze(freeze_id),   -- e.g. prompt freeze builds on the retrieval freeze
  supersedes_freeze_id uuid REFERENCES cii.evaluation_freeze(freeze_id),   -- a re-freeze after a change; both runs are reported
  dataset_version      text NOT NULL,           -- C-08 (0.9.3): the case set the freeze covers (must equal every evaluation_case row)
  errata_version       text NOT NULL,
  binding_version      text NOT NULL,           -- C-08: the frozen evaluation_binding set (every row frozen)
  gold_version         text NOT NULL,           -- C-08: the frozen gold_annotation set (every row status = frozen)
  case_set_digest      char(64) NOT NULL,       -- C-08: computed by trg_eval_freeze_guard (§3.14); a client value is overwritten
  binding_set_digest   char(64) NOT NULL,       -- C-08: idem, over the binding_version rows
  gold_set_digest      char(64) NOT NULL,       -- C-08: idem, over the gold_version rows
  git_commit           char(40) NOT NULL,
  frozen_by            text NOT NULL,
  frozen_at            timestamptz NOT NULL DEFAULT now(),   -- set to the server time by the trigger
  UNIQUE (freeze_kind, name)
);
ALTER TABLE cii.evidence_pack ADD FOREIGN KEY (freeze_id) REFERENCES cii.evaluation_freeze(freeze_id);

CREATE TABLE cii.evaluation_run (
  eval_run_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name                 text NOT NULL,
  protocol             text NOT NULL CHECK (protocol IN ('retrieval_experiment','prompt_baseline','agent')),
  freeze_id            uuid REFERENCES cii.evaluation_freeze(freeze_id),   -- required for held-out and all-case runs
  dataset_version      text NOT NULL,
  errata_version       text NOT NULL,
  binding_version      text NOT NULL,
  gold_version         text NOT NULL,
  corpus_manifest_id   uuid NOT NULL REFERENCES cii.corpus_manifest(corpus_manifest_id),
  index_id             text REFERENCES cii.index_manifest(index_id),
  chunker_id           text REFERENCES cii.chunker_config(chunker_id),
  retriever_mode       text CHECK (retriever_mode IN ('dense','lexical','hybrid')),
  prompt_strategy      text CHECK (prompt_strategy IN ('P1','P2','P3')),
  prompt_versions      jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {purpose: '{prompt_id}@{version}#{sha256}'}
  model_id             text,
  decoding_config      jsonb NOT NULL DEFAULT '{}'::jsonb,
  case_selection       text NOT NULL CHECK (case_selection IN ('all','dev','heldout','custom')),
  git_commit           char(40) NOT NULL,
  config_hash          char(64) NOT NULL,
  status               text NOT NULL CHECK (status IN ('running','succeeded','failed','partial')),
  started_at           timestamptz NOT NULL DEFAULT now(),
  finished_at          timestamptz,
  summary_metrics      jsonb NOT NULL DEFAULT '{}'::jsonb,
  results_artifact_id  uuid REFERENCES cii.source_artifact(artifact_id),
  case_ids             text[] NOT NULL CHECK (cardinality(case_ids) >= 1),   -- C-08 (0.9.3): the resolved selection for EVERY
                                                -- case_selection value (dev/heldout/all/custom); trg_eval_run_guard checks it
  frozen_fields        jsonb,                   -- C-08: the run's values of the freeze's frozen fields; must equal
                                                -- evaluation_freeze.frozen_config (jsonb equality) when freeze_id is set
  CONSTRAINT ck_heldout_needs_freeze CHECK (case_selection NOT IN ('heldout','all') OR freeze_id IS NOT NULL)
  -- Package 0.9.3 (C-08): this CHECK is defence in depth only. The held-out lock for EVERY selection, including
  -- 'custom', is enforced at the database boundary by trg_eval_run_guard (§3.14), which counts the held-out cases in
  -- case_ids against evaluation_case.is_dev_subset and raises EVAL_HELDOUT_LOCKED (SQLSTATE CIE01) when any is
  -- selected without freeze_id — for every role, including the evaluation role and the table owner. The 0.9.2 statement
  -- that a direct INSERT of a 'custom' held-out run "succeeds at the database level" no longer holds.
);

CREATE TABLE cii.evaluation_result (
  eval_run_id        uuid NOT NULL REFERENCES cii.evaluation_run(eval_run_id) ON DELETE CASCADE,
  case_id            text NOT NULL REFERENCES cii.evaluation_case(case_id),
  query_run_id       uuid REFERENCES cii.query_run(query_run_id),
  evidence_pack_id   uuid REFERENCES cii.evidence_pack(pack_id),
  retrieval_metrics  jsonb NOT NULL DEFAULT '{}'::jsonb,   -- recall@5, recall@10 per retriever
  answer_metrics     jsonb NOT NULL DEFAULT '{}'::jsonb,   -- citation precision/coverage, factual, completeness
  calc_metrics       jsonb NOT NULL DEFAULT '{}'::jsonb,
  policy_outcome     text,
  policy_correct     boolean,
  failure_codes      text[] NOT NULL DEFAULT '{}',         -- L §6 taxonomy
  grades             jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{grader, rubric_version, factual, completeness, notes}]
  latency_ms         integer,
  tokens             jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (eval_run_id, case_id)
);

ALTER TABLE cii.query_run          ADD FOREIGN KEY (eval_run_id) REFERENCES cii.evaluation_run(eval_run_id) ON DELETE SET NULL;
ALTER TABLE cii.model_usage_ledger ADD FOREIGN KEY (eval_run_id) REFERENCES cii.evaluation_run(eval_run_id) ON DELETE SET NULL;
