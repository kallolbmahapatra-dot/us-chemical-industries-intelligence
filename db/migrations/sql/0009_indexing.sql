-- GENERATED from E_DATA_MODEL.md §3.9 by tools/extract_sql.py — do not edit; edit E instead.
CREATE TABLE cii.index_manifest (
  index_id                text PRIMARY KEY CHECK (index_id ~ '^[a-z0-9_]+$'),
  qdrant_collection       text NOT NULL UNIQUE,     -- 'cii_{env}_{index_id}'
  purpose                 text NOT NULL CHECK (purpose IN ('serving','experiment')),
  chunker_id              text NOT NULL REFERENCES cii.chunker_config(chunker_id),
  corpus_manifest_id      uuid REFERENCES cii.corpus_manifest(corpus_manifest_id),
  embedding_model_id      text NOT NULL,            -- as configured and confirmed by preflight
  embedding_dim           integer NOT NULL CHECK (embedding_dim > 0),   -- measured at preflight, never assumed
  embedding_canary_hash   char(64) NOT NULL,        -- detects embedding-model changes
  distance                text NOT NULL CHECK (distance IN ('cosine','dot','euclid')),
  lexical_mode            text NOT NULL CHECK (lexical_mode IN ('qdrant_fulltext_bm25','qdrant_sparse_idf')),
  lexical_config          jsonb NOT NULL,           -- tokenizer, stemmer, stopwords, k, b, term hash
  payload_schema_version  text NOT NULL,            -- 'payload.v1'
  qdrant_server_version   text NOT NULL,
  status                  text NOT NULL CHECK (status IN ('building','ready','failed','retired')),
  is_serving_active       boolean NOT NULL DEFAULT false,
  point_count             integer,
  corpus_documents_total  integer,                  -- verified documents of corpus_manifest_id when coverage was measured
  corpus_documents_ready  integer,                  -- of those, documents with >= 1 upserted point in this index (G §6.5)
  coverage_measured_at    timestamptz,              -- set by IndexService.verify
  created_at              timestamptz NOT NULL DEFAULT now(),
  ready_at                timestamptz,
  retired_at              timestamptz,
  CHECK (NOT is_serving_active OR (status = 'ready' AND purpose = 'serving')),
  CHECK (corpus_documents_ready IS NULL OR (corpus_documents_total IS NOT NULL AND corpus_documents_ready BETWEEN 0 AND corpus_documents_total))
);
CREATE UNIQUE INDEX ux_one_serving_index ON cii.index_manifest ((true)) WHERE is_serving_active;

CREATE TABLE cii.chunk_index_entry (
  index_id     text NOT NULL REFERENCES cii.index_manifest(index_id),
  chunk_id     uuid NOT NULL REFERENCES cii.document_chunk(chunk_id),
  point_id     uuid NOT NULL,                       -- = chunk_id
  status       text NOT NULL CHECK (status IN ('pending','embedded','upserted','failed','deleted')),
  attempts     smallint NOT NULL DEFAULT 0,
  error_code   text,
  indexed_at   timestamptz,
  PRIMARY KEY (index_id, chunk_id)
);
CREATE INDEX ix_cie_status ON cii.chunk_index_entry (index_id, status);
