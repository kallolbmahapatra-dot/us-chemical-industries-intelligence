-- DOWNGRADE 0019_visitor_retention_protection (development only).
DROP FUNCTION IF EXISTS cii.visitor_retention_session_protected(uuid);
