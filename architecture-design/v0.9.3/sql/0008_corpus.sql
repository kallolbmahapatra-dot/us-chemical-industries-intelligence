-- GENERATED from E_DATA_MODEL.md §3.8 by tools/extract_sql.py — do not edit; edit E instead.
CREATE TABLE cii.corpus_manifest (
  corpus_manifest_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name                    text NOT NULL,
  version                 text NOT NULL,
  status                  text NOT NULL CHECK (status IN ('draft','ingesting','frozen','retired')),
  selection_rules         jsonb NOT NULL,     -- issuer criteria, forms, windows, 8-K items, exhibit allowlist, min text
  planned_document_count  integer,            -- from the dry-run planner (metadata only, G §6.2)
  verified_document_count integer,            -- unique verified source documents after ingestion + counting rules (G §6.3);
                                              -- independent of any index, so the corpus can be frozen at M5 before M6
  counts_breakdown        jsonb NOT NULL DEFAULT '{}'::jsonb,  -- by form, fiscal year, issuer, role, exclusion reason, co-registrants
  manifest_artifact_id    uuid REFERENCES cii.source_artifact(artifact_id),  -- exported JSON manifest
  frozen_at               timestamptz,
  frozen_by               text,
  created_at              timestamptz NOT NULL DEFAULT now(),
  UNIQUE (name, version),
  CHECK (status <> 'frozen' OR (frozen_at IS NOT NULL AND frozen_by IS NOT NULL AND manifest_artifact_id IS NOT NULL
                                AND verified_document_count IS NOT NULL))
);

CREATE TABLE cii.corpus_document (
  corpus_manifest_id  uuid NOT NULL REFERENCES cii.corpus_manifest(corpus_manifest_id),
  artifact_id         uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- original document artifact
  filing_id           uuid NOT NULL REFERENCES cii.filing(filing_id),
  issuer_id           uuid NOT NULL REFERENCES cii.issuer(issuer_id),   -- attributed corpus issuer: the first of the filing's corpus
                                                                        -- issuers in planner priority (co-registrants: G §6.2)
  document_role       text NOT NULL CHECK (document_role IN ('primary_document','exhibit_99','exhibit_13')),
  sha256              char(64) NOT NULL,
  counted             boolean NOT NULL,   -- counted as a verified unique source document (G §6.3); no index involved
  exclusion_reason    text CHECK (exclusion_reason IN ('duplicate_sha256','below_min_text','parse_failed',
                         'out_of_window','not_verified','superseded_revision','quarantined','manual_exclusion')),
  PRIMARY KEY (corpus_manifest_id, artifact_id),
  CHECK (counted = (exclusion_reason IS NULL))
);
-- A SHA-256 can be counted at most once per corpus: enforces "unique source documents" (content-level dedupe, G §10).
CREATE UNIQUE INDEX ux_corpus_counted_sha ON cii.corpus_document (corpus_manifest_id, sha256) WHERE counted;
