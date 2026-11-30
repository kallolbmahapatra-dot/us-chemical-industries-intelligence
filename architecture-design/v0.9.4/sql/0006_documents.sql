-- GENERATED from E_DATA_MODEL.md §3.6 by tools/extract_sql.py — do not edit; edit E instead.
CREATE TABLE cii.chunker_config (
  chunker_id   text PRIMARY KEY CHECK (chunker_id ~ '^[a-z0-9_]+$'),
  strategy     text NOT NULL CHECK (strategy IN ('fixed_window','section_recursive','section_paragraph_table_aware')),
  params       jsonb NOT NULL,          -- target_tokens, overlap_tokens, header_template, table_rows_per_chunk ...
  version      text NOT NULL,
  config_hash  char(64) NOT NULL UNIQUE,
  status       text NOT NULL CHECK (status IN ('experimental','selected','retired')),
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cii.document_section (
  section_id              uuid PRIMARY KEY,            -- uuid5(normalized_artifact_id, ordinal)
  filing_id               uuid NOT NULL REFERENCES cii.filing(filing_id),
  source_artifact_id      uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- original document
  normalized_artifact_id  uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- normalized document
  section_code            text NOT NULL,               -- e.g. '10K.ITEM_1A', '10Q.P2_ITEM_1A', '8K.ITEM_2_02', 'EX99.BODY'
  section_title           text CHECK (section_title IS NULL OR length(section_title) <= 300),
  ordinal                 integer NOT NULL CHECK (ordinal >= 0),
  char_start              integer NOT NULL CHECK (char_start >= 0),
  char_end                integer NOT NULL,
  anchor_id               text,                        -- nearest HTML id/name anchor, if any
  page_hint               text,                        -- best-effort, labelled approximate in UI
  heading_path            text[] NOT NULL DEFAULT '{}',
  text_sha256             char(64) NOT NULL,
  char_count              integer NOT NULL,
  token_estimate          integer NOT NULL,
  extraction_method       text NOT NULL CHECK (extraction_method IN ('item_heading_regex','toc_anchor','heading_fallback','unsectioned')),
  extraction_confidence   text NOT NULL CHECK (extraction_confidence IN ('high','medium','low')),
  flags                   text[] NOT NULL DEFAULT '{}', -- incorporated_by_reference, stub, table_heavy, duplicate_heading
  parser_name             text NOT NULL,
  parser_version          text NOT NULL,
  status                  text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded')),
  created_at              timestamptz NOT NULL DEFAULT now(),
  CHECK (char_end > char_start),
  UNIQUE (normalized_artifact_id, ordinal)
);
CREATE INDEX ix_section_filing ON cii.document_section (filing_id, section_code);

CREATE TABLE cii.document_chunk (
  chunk_id                uuid PRIMARY KEY,           -- uuid5(normalized_artifact_id, chunker_id, char_start, char_end)
  section_id              uuid NOT NULL REFERENCES cii.document_section(section_id),  -- section containing char_start
  filing_id               uuid NOT NULL REFERENCES cii.filing(filing_id),
  source_artifact_id      uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),
  normalized_artifact_id  uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),
  chunk_set_artifact_id   uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- JSONL holding the text
  chunker_id              text NOT NULL REFERENCES cii.chunker_config(chunker_id),
  ordinal_in_section      integer NOT NULL,
  char_start              integer NOT NULL,           -- offsets in normalized text (document-level)
  char_end                integer NOT NULL,
  content_type            text NOT NULL CHECK (content_type IN ('narrative','table','mixed')),
  text_sha256             char(64) NOT NULL,          -- of the quoted chunk text
  embed_text_sha256       char(64) NOT NULL,          -- of the text actually embedded (contextual header + text)
  token_estimate          integer NOT NULL,
  locator                 jsonb NOT NULL,             -- {section_code, heading_path, anchor_id, page_hint, table_index, crosses_section}
  duplicate_of_chunk_id   uuid REFERENCES cii.document_chunk(chunk_id),
  status                  text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded')),
  created_at              timestamptz NOT NULL DEFAULT now(),
  CHECK (char_end > char_start),
  UNIQUE (section_id, chunker_id, ordinal_in_section)
);
CREATE INDEX ix_chunk_filing ON cii.document_chunk (filing_id, chunker_id);
CREATE INDEX ix_chunk_text   ON cii.document_chunk (text_sha256);
