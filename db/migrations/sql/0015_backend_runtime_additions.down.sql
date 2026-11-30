-- DOWNGRADE 0015_backend_runtime_additions (development only; never run against a database that holds data).
DROP TABLE IF EXISTS cii.dense_unit;
DROP TABLE IF EXISTS cii.dense_unit_plan;
ALTER TABLE cii.index_manifest DROP COLUMN IF EXISTS dense_config;
DROP INDEX IF EXISTS cii.ux_chat_session_active_user;
ALTER TABLE cii.chat_session
  DROP CONSTRAINT IF EXISTS ck_session_advisory_pair,
  DROP COLUMN IF EXISTS advisory_version,
  DROP COLUMN IF EXISTS advisory_accepted_at,
  DROP COLUMN IF EXISTS expires_at;
