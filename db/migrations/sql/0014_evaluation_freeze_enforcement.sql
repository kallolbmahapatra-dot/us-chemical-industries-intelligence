-- GENERATED from E_DATA_MODEL.md §3.14 by tools/extract_sql.py — do not edit; edit E instead.
-- Package 0.9.3 (C-08): evaluation freeze enforced at the database boundary.
-- Depends on 0011 (evaluation tables incl. the 0.9.3 columns) and 0013 (roles, RLS, grants). Runs as cii_migrator.
-- Error contract (SQLSTATE -> ErrorCode, conventions §3.7): CIE01 EVAL_HELDOUT_LOCKED, CIE02 EVAL_FREEZE_MISMATCH,
-- CIE03 EVAL_IMMUTABLE, CIE04 EVAL_CASES_SEALED, CIE05 EVAL_FREEZE_TAMPERED, CIE06 EVAL_SELECTION_INVALID.
-- All trigger functions are SECURITY DEFINER (owner cii_migrator) with a fixed search_path and fully qualified names,
-- so their checks do not depend on the caller's privileges or search_path; EXECUTE is revoked from PUBLIC.

-- 0. Preconditions (fail the migration rather than install a partial guard)
DO $$
BEGIN
  IF (SELECT count(*) FROM pg_roles WHERE rolname IN ('cii_migrator','cii_worker','cii_app','cii_eval')) <> 4 THEN
    RAISE EXCEPTION '0014: roles cii_migrator, cii_worker, cii_app, cii_eval must exist (P-PG-04)';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('cii_worker','cii_app','cii_eval')
             AND (rolsuper OR rolbypassrls OR rolcreaterole)) THEN
    RAISE EXCEPTION '0014: application roles must not be SUPERUSER, BYPASSRLS or CREATEROLE';
  END IF;
  -- Reject a CII role inheriting another CII role, including through intermediary roles.
  -- Do not reject the inverse administrative grants used by Supabase: e.g. `postgres` may
  -- be a member of cii_migrator/cii_worker/cii_app/cii_eval. In pg_auth_members, `member`
  -- inherits `roleid`, so traversal starts at CII roles and follows member -> granted role.
  IF EXISTS (
    WITH RECURSIVE cii_membership_path(member_oid, granted_oid, visited) AS (
      SELECT m.member, m.roleid, ARRAY[m.member, m.roleid]
      FROM pg_auth_members m
      JOIN pg_roles member_role ON member_role.oid = m.member
      WHERE member_role.rolname IN ('cii_migrator','cii_worker','cii_app','cii_eval')
      UNION ALL
      SELECT path.member_oid, m.roleid, path.visited || m.roleid
      FROM cii_membership_path path
      JOIN pg_auth_members m ON m.member = path.granted_oid
      WHERE NOT m.roleid = ANY(path.visited)
    )
    SELECT 1
    FROM cii_membership_path path
    JOIN pg_roles granted_role ON granted_role.oid = path.granted_oid
    WHERE granted_role.rolname IN ('cii_migrator','cii_worker','cii_app','cii_eval')
  ) THEN
    RAISE EXCEPTION '0014: a CII role must not inherit another CII role, directly or through intermediary roles';
  END IF;
  IF EXISTS (SELECT 1 FROM cii.evaluation_run) OR EXISTS (SELECT 1 FROM cii.evaluation_freeze) THEN
    RAISE EXCEPTION '0014: must be applied before the first evaluation run or freeze (M6 entry gate)';
  END IF;
END $$;

-- 1. Append-only audit log of every successful write to a protected table
CREATE TABLE cii.evaluation_audit_log (
  audit_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  logged_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  txid             bigint NOT NULL DEFAULT txid_current(),
  session_role     text NOT NULL DEFAULT session_user,     -- the login role, even inside SECURITY DEFINER triggers
  table_name       text NOT NULL,
  operation        text NOT NULL CHECK (operation IN ('INSERT','UPDATE','DELETE')),
  row_key          jsonb NOT NULL,
  changed_columns  text[] NOT NULL DEFAULT '{}',
  row_digest       char(64) NOT NULL                       -- sha256 of the new row (old row for DELETE), jsonb text form
);
ALTER TABLE cii.evaluation_audit_log ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON cii.evaluation_audit_log FROM PUBLIC, cii_worker, cii_app, cii_eval;
GRANT SELECT ON cii.evaluation_audit_log TO cii_eval;
CREATE POLICY p_eval_read ON cii.evaluation_audit_log FOR SELECT TO cii_eval USING (true);

-- 2. Digests (computed by the database on both sides of the comparison, so canonicalisation is identical)
CREATE FUNCTION cii.eval_case_set_digest() RETURNS char(64)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT encode(sha256(convert_to(coalesce(string_agg(jsonb_build_array(
           c.case_id, c.dataset_version, c.category, c.query_text, c.expected_behavior, c.gold_status, c.required_evidence,
           c.errata_version, c.effective_required_evidence, c.expected_policy_outcome, c.scoring_profile,
           c.binding_requirements, c.errata_notes, c.is_dev_subset, c.dataset_sha256)::text,
         E'\n' ORDER BY c.case_id COLLATE "C"), ''), 'UTF8')), 'hex')
  FROM cii.evaluation_case c
$$;
CREATE FUNCTION cii.eval_binding_set_digest(p_version text) RETURNS char(64)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT encode(sha256(convert_to(coalesce(string_agg(jsonb_build_array(
           b.binding_id, b.case_id, b.corpus_manifest_id, b.issuer_ids, b.filing_ids, b.period_spec, b.rationale,
           b.frozen_at)::text, E'\n' ORDER BY b.case_id COLLATE "C", b.binding_id), ''), 'UTF8')), 'hex')
  FROM cii.evaluation_binding b WHERE b.binding_version = p_version
$$;
CREATE FUNCTION cii.eval_gold_set_digest(p_version text) RETURNS char(64)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT encode(sha256(convert_to(coalesce(string_agg(jsonb_build_array(
           g.gold_id, g.case_id, g.binding_id, g.gold_type, g.claims, g.expected_calculation, g.expected_policy,
           g.annotator, g.reviewer, g.status, g.frozen_at)::text, E'\n' ORDER BY g.case_id COLLATE "C", g.gold_id), ''),
         'UTF8')), 'hex')
  FROM cii.gold_annotation g WHERE g.gold_version = p_version
$$;
CREATE FUNCTION cii.eval_linked_query(p_query_run_id uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (SELECT 1 FROM cii.query_run q WHERE q.query_run_id = p_query_run_id AND q.eval_run_id IS NOT NULL)
$$;

-- 3. Guard trigger functions
CREATE FUNCTION cii.tg_eval_no_truncate() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  RAISE EXCEPTION 'EVAL_IMMUTABLE: TRUNCATE of cii.% is not allowed', TG_TABLE_NAME USING ERRCODE = 'CIE03';
END $$;

CREATE FUNCTION cii.tg_eval_case_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation_case rows are never deleted (%)', OLD.case_id USING ERRCODE = 'CIE03';
  END IF;
  IF EXISTS (SELECT 1 FROM cii.evaluation_freeze) OR EXISTS (SELECT 1 FROM cii.evaluation_run) THEN
    RAISE EXCEPTION 'EVAL_CASES_SEALED: the case set and the dev/held-out split are sealed once an evaluation run or freeze exists'
      USING ERRCODE = 'CIE04';
  END IF;
  IF TG_OP = 'UPDATE' AND (NEW.case_id, NEW.dataset_version, NEW.category, NEW.query_text, NEW.expected_behavior,
                           NEW.gold_status, NEW.required_evidence, NEW.dataset_sha256)
                IS DISTINCT FROM (OLD.case_id, OLD.dataset_version, OLD.category, OLD.query_text, OLD.expected_behavior,
                           OLD.gold_status, OLD.required_evidence, OLD.dataset_sha256) THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: verbatim dataset fields of % cannot change', OLD.case_id USING ERRCODE = 'CIE03';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_binding_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP IN ('UPDATE', 'DELETE') THEN
    IF OLD.frozen_at IS NOT NULL THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: binding % is frozen', OLD.binding_id USING ERRCODE = 'CIE03';
    END IF;
    IF EXISTS (SELECT 1 FROM cii.evaluation_freeze f WHERE f.binding_version = OLD.binding_version) THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: binding_version % is sealed by a freeze', OLD.binding_version USING ERRCODE = 'CIE03';
    END IF;
  END IF;
  IF TG_OP IN ('INSERT', 'UPDATE') AND EXISTS (SELECT 1 FROM cii.evaluation_freeze f WHERE f.binding_version = NEW.binding_version) THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: binding_version % is sealed by a freeze', NEW.binding_version USING ERRCODE = 'CIE03';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE FUNCTION cii.tg_eval_gold_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP IN ('UPDATE', 'DELETE') THEN
    IF OLD.status = 'frozen' THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: gold % is frozen', OLD.gold_id USING ERRCODE = 'CIE03';
    END IF;
    IF EXISTS (SELECT 1 FROM cii.evaluation_freeze f WHERE f.gold_version = OLD.gold_version) THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: gold_version % is sealed by a freeze', OLD.gold_version USING ERRCODE = 'CIE03';
    END IF;
  END IF;
  IF TG_OP IN ('INSERT', 'UPDATE') THEN
    IF EXISTS (SELECT 1 FROM cii.evaluation_freeze f WHERE f.gold_version = NEW.gold_version) THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: gold_version % is sealed by a freeze', NEW.gold_version USING ERRCODE = 'CIE03';
    END IF;
    IF NEW.status = 'frozen' THEN
      NEW.frozen_at := coalesce(NEW.frozen_at, now());
    END IF;
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE FUNCTION cii.tg_eval_pack_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_dev boolean; v_freeze record; v_bind_version text;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evidence packs are insert-only' USING ERRCODE = 'CIE03';
  END IF;
  SELECT c.is_dev_subset INTO v_dev FROM cii.evaluation_case c WHERE c.case_id = NEW.case_id;
  IF v_dev IS NULL THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: unknown case %', NEW.case_id USING ERRCODE = 'CIE06';
  END IF;
  IF NOT v_dev THEN
    IF NEW.freeze_id IS NULL THEN
      RAISE EXCEPTION 'EVAL_HELDOUT_LOCKED: evidence pack for held-out case % requires a retrieval freeze', NEW.case_id
        USING ERRCODE = 'CIE01';
    END IF;
    SELECT f.freeze_kind, f.binding_version INTO v_freeze FROM cii.evaluation_freeze f WHERE f.freeze_id = NEW.freeze_id;
    SELECT b.binding_version INTO v_bind_version FROM cii.evaluation_binding b WHERE b.binding_id = NEW.binding_id;
    IF v_freeze IS NULL OR v_freeze.freeze_kind <> 'retrieval' OR v_bind_version IS DISTINCT FROM v_freeze.binding_version THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: held-out evidence pack must reference a retrieval freeze and its binding_version'
        USING ERRCODE = 'CIE02';
    END IF;
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_freeze_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_bad int;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation freezes are insert-only; a change is a new freeze with supersedes_freeze_id'
      USING ERRCODE = 'CIE03';
  END IF;
  LOCK TABLE cii.evaluation_case, cii.evaluation_binding, cii.gold_annotation IN SHARE MODE;  -- no concurrent writer
  IF NOT EXISTS (SELECT 1 FROM cii.evaluation_case)
     OR EXISTS (SELECT 1 FROM cii.evaluation_case c
                WHERE c.dataset_version <> NEW.dataset_version OR c.errata_version <> NEW.errata_version) THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: dataset/errata version % / % does not match the loaded cases',
      NEW.dataset_version, NEW.errata_version USING ERRCODE = 'CIE06';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM cii.evaluation_binding b WHERE b.binding_version = NEW.binding_version)
     OR EXISTS (SELECT 1 FROM cii.evaluation_binding b WHERE b.binding_version = NEW.binding_version AND b.frozen_at IS NULL) THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: binding_version % is missing or not completely frozen', NEW.binding_version
      USING ERRCODE = 'CIE06';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM cii.gold_annotation g WHERE g.gold_version = NEW.gold_version)
     OR EXISTS (SELECT 1 FROM cii.gold_annotation g WHERE g.gold_version = NEW.gold_version AND g.status <> 'frozen') THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: gold_version % is missing or not completely frozen', NEW.gold_version
      USING ERRCODE = 'CIE06';
  END IF;
  -- the selection evidence of a freeze may come from dev-only runs (R2-01)
  SELECT count(*) INTO v_bad FROM unnest(NEW.dev_run_ids) AS d(id)
   WHERE NOT EXISTS (SELECT 1 FROM cii.evaluation_run r WHERE r.eval_run_id = d.id AND r.status = 'succeeded'
                     AND NOT EXISTS (SELECT 1 FROM cii.evaluation_case c
                                     WHERE c.case_id = ANY (r.case_ids) AND NOT c.is_dev_subset));
  IF v_bad > 0 THEN
    RAISE EXCEPTION 'EVAL_HELDOUT_LOCKED: dev_run_ids must reference succeeded runs over dev cases only (% offending)', v_bad
      USING ERRCODE = 'CIE01';
  END IF;
  NEW.case_set_digest    := cii.eval_case_set_digest();
  NEW.binding_set_digest := cii.eval_binding_set_digest(NEW.binding_version);
  NEW.gold_set_digest    := cii.eval_gold_set_digest(NEW.gold_version);
  NEW.frozen_at          := now();
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_run_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  mutable constant text[] := ARRAY['status','finished_at','summary_metrics','results_artifact_id'];
  n_sel int; n_found int; n_held int; n_dev_all int; n_held_all int; k text; f record;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation runs are never deleted' USING ERRCODE = 'CIE03';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.status <> 'running' THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: run % is terminal (%)', OLD.eval_run_id, OLD.status USING ERRCODE = 'CIE03';
    END IF;
    IF (to_jsonb(NEW) - mutable) IS DISTINCT FROM (to_jsonb(OLD) - mutable) THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: only status, finished_at, summary_metrics and results_artifact_id of a running run may change'
        USING ERRCODE = 'CIE03';
    END IF;
    IF NEW.status = 'running' AND NEW.finished_at IS NOT NULL THEN
      RAISE EXCEPTION 'EVAL_SELECTION_INVALID: a running run has no finished_at' USING ERRCODE = 'CIE06';
    END IF;
    IF NEW.status <> 'running' THEN
      NEW.finished_at := now();
    END IF;
    RETURN NEW;
  END IF;

  -- INSERT
  IF NEW.status <> 'running' OR NEW.finished_at IS NOT NULL OR NEW.results_artifact_id IS NOT NULL
     OR NEW.summary_metrics <> '{}'::jsonb THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: a run is inserted as running and without results' USING ERRCODE = 'CIE06';
  END IF;
  LOCK TABLE cii.evaluation_case IN SHARE MODE;
  SELECT count(DISTINCT x) INTO n_sel FROM unnest(NEW.case_ids) AS u(x);
  IF n_sel <> cardinality(NEW.case_ids) THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: duplicate case ids in the selection' USING ERRCODE = 'CIE06';
  END IF;
  SELECT count(*), count(*) FILTER (WHERE NOT c.is_dev_subset) INTO n_found, n_held
    FROM cii.evaluation_case c WHERE c.case_id = ANY (NEW.case_ids);
  IF n_found <> n_sel THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: % unknown case id(s)', n_sel - n_found USING ERRCODE = 'CIE06';
  END IF;
  SELECT count(*) FILTER (WHERE c.is_dev_subset), count(*) FILTER (WHERE NOT c.is_dev_subset) INTO n_dev_all, n_held_all
    FROM cii.evaluation_case c;
  IF (NEW.case_selection = 'dev'     AND NOT (n_held = 0 AND n_sel = n_dev_all))
  OR (NEW.case_selection = 'heldout' AND NOT (n_held = n_sel AND n_sel = n_held_all))
  OR (NEW.case_selection = 'all'     AND n_sel <> n_dev_all + n_held_all) THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: case_ids do not match case_selection %', NEW.case_selection USING ERRCODE = 'CIE06';
  END IF;
  IF n_held > 0 AND NEW.freeze_id IS NULL THEN
    RAISE EXCEPTION 'EVAL_HELDOUT_LOCKED: % held-out case(s) selected without an evaluation freeze', n_held
      USING ERRCODE = 'CIE01';
  END IF;
  IF NEW.freeze_id IS NULL THEN
    IF NEW.frozen_fields IS NOT NULL THEN
      RAISE EXCEPTION 'EVAL_SELECTION_INVALID: frozen_fields given without freeze_id' USING ERRCODE = 'CIE06';
    END IF;
  ELSE
    SELECT * INTO f FROM cii.evaluation_freeze z WHERE z.freeze_id = NEW.freeze_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: unknown freeze %', NEW.freeze_id USING ERRCODE = 'CIE02';
    END IF;
    IF f.freeze_kind <> (CASE NEW.protocol WHEN 'retrieval_experiment' THEN 'retrieval' ELSE NEW.protocol END) THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: protocol % cannot run under a % freeze', NEW.protocol, f.freeze_kind
        USING ERRCODE = 'CIE02';
    END IF;
    IF NEW.frozen_fields IS NULL OR NEW.frozen_fields <> f.frozen_config THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: the run''s frozen fields differ from freeze %', f.freeze_id USING ERRCODE = 'CIE02';
    END IF;
    FOREACH k IN ARRAY ARRAY['chunker_id','retriever_mode','prompt_strategy','model_id','index_id'] LOOP
      IF f.frozen_config ? k AND (f.frozen_config ->> k) IS DISTINCT FROM (to_jsonb(NEW) ->> k) THEN
        RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: column % differs from the frozen value', k USING ERRCODE = 'CIE02';
      END IF;
    END LOOP;
    IF (f.frozen_config ? 'prompt_versions' AND f.frozen_config -> 'prompt_versions' IS DISTINCT FROM NEW.prompt_versions)
    OR (f.frozen_config ? 'decoding_config' AND f.frozen_config -> 'decoding_config' IS DISTINCT FROM NEW.decoding_config) THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: prompt versions or decoding config differ from the freeze' USING ERRCODE = 'CIE02';
    END IF;
    IF (NEW.dataset_version, NEW.errata_version, NEW.binding_version, NEW.gold_version)
       IS DISTINCT FROM (f.dataset_version, f.errata_version, f.binding_version, f.gold_version) THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: dataset/errata/binding/gold versions differ from freeze %', f.freeze_id
        USING ERRCODE = 'CIE02';
    END IF;
    IF (cii.eval_case_set_digest(), cii.eval_binding_set_digest(f.binding_version), cii.eval_gold_set_digest(f.gold_version))
       IS DISTINCT FROM (f.case_set_digest, f.binding_set_digest, f.gold_set_digest) THEN
      RAISE EXCEPTION 'EVAL_FREEZE_TAMPERED: frozen evaluation data changed since freeze %', f.freeze_id
        USING ERRCODE = 'CIE05';
    END IF;
  END IF;
  NEW.started_at := now();
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_result_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE r record;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation results are never deleted' USING ERRCODE = 'CIE03';
  END IF;
  SELECT x.status, x.case_ids INTO r FROM cii.evaluation_run x WHERE x.eval_run_id = NEW.eval_run_id FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: unknown run %', NEW.eval_run_id USING ERRCODE = 'CIE06';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF r.status <> 'running' THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: run % is terminal', NEW.eval_run_id USING ERRCODE = 'CIE03';
    END IF;
    IF NOT (NEW.case_id = ANY (r.case_ids)) THEN
      RAISE EXCEPTION 'EVAL_SELECTION_INVALID: case % is not in the selection of run %', NEW.case_id, NEW.eval_run_id
        USING ERRCODE = 'CIE06';
    END IF;
    RETURN NEW;
  END IF;
  IF (NEW.eval_run_id, NEW.case_id) IS DISTINCT FROM (OLD.eval_run_id, OLD.case_id) THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: result keys cannot change' USING ERRCODE = 'CIE03';
  END IF;
  IF r.status = 'running' THEN
    RETURN NEW;
  END IF;
  IF (to_jsonb(NEW) - 'grades') IS DISTINCT FROM (to_jsonb(OLD) - 'grades') THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: metrics of terminal run % are immutable; only grades may be appended', NEW.eval_run_id
      USING ERRCODE = 'CIE03';
  END IF;
  IF jsonb_array_length(NEW.grades) < jsonb_array_length(OLD.grades)
     OR (SELECT coalesce(jsonb_agg(e ORDER BY i), '[]'::jsonb) FROM jsonb_array_elements(NEW.grades) WITH ORDINALITY AS t(e, i)
         WHERE i <= jsonb_array_length(OLD.grades)) IS DISTINCT FROM OLD.grades THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: grades are append-only' USING ERRCODE = 'CIE03';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_linked_query_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_eval uuid; v_status text;
BEGIN
  IF TG_TABLE_NAME = 'query_run' THEN
    IF TG_OP = 'UPDATE' AND NEW.eval_run_id IS DISTINCT FROM OLD.eval_run_id THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: query_run.eval_run_id cannot change' USING ERRCODE = 'CIE03';
    END IF;
    v_eval := CASE WHEN TG_OP = 'DELETE' THEN OLD.eval_run_id ELSE NEW.eval_run_id END;
  ELSE
    SELECT q.eval_run_id INTO v_eval FROM cii.query_run q
     WHERE q.query_run_id = CASE WHEN TG_OP = 'DELETE' THEN OLD.query_run_id ELSE NEW.query_run_id END;
  END IF;
  IF v_eval IS NOT NULL THEN
    SELECT x.status INTO v_status FROM cii.evaluation_run x WHERE x.eval_run_id = v_eval FOR SHARE;
    IF v_status IS NULL THEN
      RAISE EXCEPTION 'EVAL_SELECTION_INVALID: unknown evaluation run %', v_eval USING ERRCODE = 'CIE06';
    END IF;
    IF v_status <> 'running' THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: agent records of evaluation run % are immutable once it is terminal', v_eval
        USING ERRCODE = 'CIE03';
    END IF;
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE FUNCTION cii.tg_eval_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE n jsonb; o jsonb; k jsonb; cols text[] := '{}';
BEGIN
  n := CASE WHEN TG_OP = 'DELETE' THEN NULL ELSE to_jsonb(NEW) END;
  o := CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE to_jsonb(OLD) END;
  SELECT jsonb_object_agg(a.attname, coalesce(n, o) -> a.attname) INTO k
    FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey)
   WHERE i.indrelid = TG_RELID AND i.indisprimary;
  IF TG_OP = 'UPDATE' THEN
    cols := ARRAY(SELECT e.key FROM jsonb_each(n) e WHERE e.value IS DISTINCT FROM o -> e.key ORDER BY e.key);
  END IF;
  INSERT INTO cii.evaluation_audit_log (table_name, operation, row_key, changed_columns, row_digest)
  VALUES (TG_TABLE_NAME, TG_OP, k, cols, encode(sha256(convert_to(coalesce(n, o)::text, 'UTF8')), 'hex'));
  RETURN NULL;
END $$;

CREATE FUNCTION cii.tg_eval_audit_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation_audit_log is append-only' USING ERRCODE = 'CIE03';
END $$;

-- 4. Triggers (BEFORE row guards; AFTER row audit; BEFORE TRUNCATE statement guards)
CREATE TRIGGER trg_eval_case_guard    BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_case    FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_case_guard();
CREATE TRIGGER trg_eval_binding_guard BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_binding FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_binding_guard();
CREATE TRIGGER trg_eval_gold_guard    BEFORE INSERT OR UPDATE OR DELETE ON cii.gold_annotation    FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_gold_guard();
CREATE TRIGGER trg_eval_pack_guard    BEFORE INSERT OR UPDATE OR DELETE ON cii.evidence_pack      FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_pack_guard();
CREATE TRIGGER trg_eval_freeze_guard  BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_freeze  FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_freeze_guard();
CREATE TRIGGER trg_eval_run_guard     BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_run     FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_run_guard();
CREATE TRIGGER trg_eval_result_guard  BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_result  FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_result_guard();
CREATE TRIGGER trg_eval_qr_guard      BEFORE INSERT OR UPDATE OR DELETE ON cii.query_run          FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_linked_query_guard();
CREATE TRIGGER trg_eval_qs_guard      BEFORE INSERT OR UPDATE OR DELETE ON cii.query_step         FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_linked_query_guard();
CREATE TRIGGER trg_eval_ae_guard      BEFORE INSERT OR UPDATE OR DELETE ON cii.answer_evidence    FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_linked_query_guard();
CREATE TRIGGER trg_eval_audit_guard   BEFORE UPDATE OR DELETE ON cii.evaluation_audit_log FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_audit_guard();
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['evaluation_case','evaluation_binding','gold_annotation','evidence_pack','evaluation_freeze',
                           'evaluation_run','evaluation_result'] LOOP
    EXECUTE format('CREATE TRIGGER trg_eval_audit AFTER INSERT OR UPDATE OR DELETE ON cii.%I FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_audit()', t);
    EXECUTE format('CREATE TRIGGER trg_eval_no_truncate BEFORE TRUNCATE ON cii.%I FOR EACH STATEMENT EXECUTE FUNCTION cii.tg_eval_no_truncate()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['query_run','query_step','answer_evidence','evaluation_audit_log'] LOOP
    EXECUTE format('CREATE TRIGGER trg_eval_no_truncate BEFORE TRUNCATE ON cii.%I FOR EACH STATEMENT EXECUTE FUNCTION cii.tg_eval_no_truncate()', t);
  END LOOP;
END $$;

-- 5. Privileges on protected tables (re-asserted here so that 0014 is closed even if 0013 is later edited)
REVOKE ALL ON cii.evaluation_case, cii.evaluation_binding, cii.gold_annotation, cii.evidence_pack, cii.evaluation_freeze,
              cii.evaluation_run, cii.evaluation_result FROM PUBLIC, cii_worker, cii_app, cii_eval;
GRANT SELECT, INSERT, UPDATE ON cii.evaluation_case, cii.evaluation_binding, cii.gold_annotation, cii.evidence_pack,
              cii.evaluation_freeze, cii.evaluation_run, cii.evaluation_result TO cii_eval;
GRANT DELETE ON cii.evaluation_binding, cii.gold_annotation TO cii_eval;           -- drafts only (guard triggers)
GRANT SELECT ON cii.evaluation_run, cii.evidence_pack, cii.evaluation_freeze TO cii_worker;   -- retention_gc references
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['evaluation_case','evaluation_binding','gold_annotation','evidence_pack','evaluation_freeze',
                           'evaluation_run','evaluation_result'] LOOP
    EXECUTE format('CREATE POLICY p_eval_write ON cii.%I TO cii_eval USING (true) WITH CHECK (true)', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['evaluation_run','evidence_pack','evaluation_freeze'] LOOP
    EXECUTE format('CREATE POLICY p_worker_read ON cii.%I FOR SELECT TO cii_worker USING (true)', t);
  END LOOP;
END $$;

-- 6. Agent records of evaluation runs: invisible and unwritable for cii_worker / cii_app (RESTRICTIVE policies are
--    AND-ed with the permissive p_worker_all / p_app_* policies of 0013); cii_eval writes only evaluation-linked rows.
CREATE POLICY p_no_eval_rows ON cii.query_run AS RESTRICTIVE TO cii_worker, cii_app
  USING (eval_run_id IS NULL) WITH CHECK (eval_run_id IS NULL);
CREATE POLICY p_no_eval_rows ON cii.query_step AS RESTRICTIVE TO cii_worker, cii_app
  USING (NOT cii.eval_linked_query(query_run_id)) WITH CHECK (NOT cii.eval_linked_query(query_run_id));
CREATE POLICY p_no_eval_rows ON cii.answer_evidence AS RESTRICTIVE TO cii_worker, cii_app
  USING (NOT cii.eval_linked_query(query_run_id)) WITH CHECK (NOT cii.eval_linked_query(query_run_id));
CREATE POLICY p_eval_qs ON cii.query_step FOR INSERT TO cii_eval WITH CHECK (cii.eval_linked_query(query_run_id));
CREATE POLICY p_eval_ae ON cii.answer_evidence FOR INSERT TO cii_eval WITH CHECK (cii.eval_linked_query(query_run_id));

-- 7. Functions: no direct EXECUTE for anyone but the owner (policies call eval_linked_query as the policy owner context)
REVOKE ALL ON FUNCTION cii.eval_case_set_digest(), cii.eval_binding_set_digest(text), cii.eval_gold_set_digest(text),
  cii.tg_eval_no_truncate(), cii.tg_eval_case_guard(), cii.tg_eval_binding_guard(), cii.tg_eval_gold_guard(),
  cii.tg_eval_pack_guard(), cii.tg_eval_freeze_guard(), cii.tg_eval_run_guard(), cii.tg_eval_result_guard(),
  cii.tg_eval_linked_query_guard(), cii.tg_eval_audit(), cii.tg_eval_audit_guard() FROM PUBLIC;
REVOKE ALL ON FUNCTION cii.eval_linked_query(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cii.eval_linked_query(uuid) TO cii_worker, cii_app, cii_eval;   -- needed inside RLS policies
