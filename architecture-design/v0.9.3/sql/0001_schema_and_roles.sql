-- GENERATED from E_DATA_MODEL.md §3.1 by tools/extract_sql.py — do not edit; edit E instead.
CREATE SCHEMA IF NOT EXISTS cii;
COMMENT ON SCHEMA cii IS 'CII application schema. Not exposed through the Supabase Data API.';
-- Roles are created by the platform owner once per environment (passwords outside git):
--   cii_migrator (owns schema objects), cii_worker (pipeline read/write), cii_app (UI read + session/query writes).
-- gen_random_uuid() is built into PostgreSQL >= 13; deterministic UUIDv5 values are computed in Python.
