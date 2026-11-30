"""C-08 — adversarial tests of the database-enforced evaluation freeze (EV-I-02; E §3.13–§3.14).

Executed against a real, disposable PostgreSQL (>= 15). Every attempt connects as the real login role (cii_worker,
cii_app, cii_eval, cii_migrator) — never through application code — so a pass proves enforcement at the database
boundary. Tests run in file order: phase A (no run/freeze), B (dev runs), C (freeze and held-out), D (downgrade).
SQLSTATEs: 42501 insufficient_privilege / RLS violation; CIE01..CIE06 = EVAL_* error codes (conventions §3.7).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pgharness import Pg, available, bootstrap, migration

pytestmark = pytest.mark.skipif(not available(), reason="CII_TEST_PG not set or psql missing (see tests/db/pgharness.py)")

PROTECTED = ["evaluation_case", "evaluation_binding", "gold_annotation", "evidence_pack", "evaluation_freeze",
             "evaluation_run", "evaluation_result"]
DEV = ["CII-US-001", "CII-US-002", "CII-US-003"]
HELD = ["CII-US-004", "CII-US-005", "CII-US-006"]
SHA = "a" * 64
GIT = "b" * 40
FROZEN_CFG = '{"chunker_id": "c2_section_recursive_v1", "retriever_mode": "hybrid", "rrf_k": 60}'
MATRIX: list[dict] = []
STATE: dict = {}


@pytest.fixture(scope="module")
def pg():
    db = "cii_c08_test"
    p = Pg(db)
    bootstrap(p)
    seed(p)
    yield p
    out = os.environ.get("CII_EVIDENCE_DIR")
    if out:
        Path(out, "c08_db_attempt_matrix.json").write_text(json.dumps(MATRIX, indent=1) + "\n", encoding="utf-8")


def attempt(pg: Pg, tid: str, role: str, sql: str, expect: str | None) -> None:
    """Run `sql` as `role`; expect=None means success, else the SQLSTATE that must be raised."""
    r = pg.run(role, sql)
    MATRIX.append({"id": tid, "role": role, "expected": expect or "success",
                   "actual": "success" if r.ok else r.sqlstate, "message": r.message[:160]})
    if expect is None:
        assert r.ok, f"{tid}: expected success as {role}, got {r.sqlstate} {r.message}"
    else:
        assert not r.ok and r.sqlstate == expect, f"{tid}: expected {expect} as {role}, got {'success' if r.ok else r.sqlstate} {r.message}"


def case_sql(cid: str, dev: bool) -> str:
    return (f"INSERT INTO cii.evaluation_case (case_id, dataset_version, category, query_text, expected_behavior, gold_status,"
            f" required_evidence, errata_version, effective_required_evidence, expected_policy_outcome, scoring_profile,"
            f" is_dev_subset, dataset_sha256) VALUES ('{cid}', '1.0.0', 'company_facts', 'q {cid}', 'answer', 'pending',"
            f" '[]', '1.0.1', '[]', 'answer', 'narrative', {str(dev).lower()}, '{SHA}');")


def run_sql(selection: str, cases: list[str], *, freeze: str = "NULL", fields: str = "NULL", protocol="retrieval_experiment",
            chunker="'c2_section_recursive_v1'", retriever="'hybrid'", gold="g1", status="running", name="r") -> str:
    arr = "ARRAY[" + ",".join(f"'{c}'" for c in cases) + "]::text[]"
    return (f"INSERT INTO cii.evaluation_run (name, protocol, freeze_id, dataset_version, errata_version, binding_version,"
            f" gold_version, corpus_manifest_id, index_id, chunker_id, retriever_mode, case_selection, git_commit, config_hash,"
            f" status, case_ids, frozen_fields) VALUES ('{name}', '{protocol}', {freeze}, '1.0.0', '1.0.1', 'b1', '{gold}',"
            f" '{STATE['corpus']}', 'c2_expv1_e1', {chunker}, {retriever}, '{selection}', '{GIT}', '{SHA}', '{status}', {arr},"
            f" {fields}) RETURNING eval_run_id;")


def seed(pg: Pg) -> None:
    w = "cii_worker"
    STATE["artifact"] = pg.value(w, f"""INSERT INTO cii.source_artifact (artifact_id, artifact_class, artifact_type, mime_type,
        byte_size, sha256, status, producer_name, producer_version, producer_config_hash)
        VALUES (gen_random_uuid(), 'derived', 'evidence_pack', 'application/json', 1, '{SHA}', 'stored', 'test', '1', '{SHA}')
        RETURNING artifact_id;""")
    STATE["corpus"] = pg.value(w, "INSERT INTO cii.corpus_manifest (name, version, status, selection_rules) "
                                  "VALUES ('eval', '1', 'draft', '{}') RETURNING corpus_manifest_id;")
    pg.ok(w, f"""INSERT INTO cii.chunker_config VALUES ('c2_section_recursive_v1', 'section_recursive', '{{}}', '1', '{SHA}', 'selected');
        INSERT INTO cii.index_manifest (index_id, qdrant_collection, purpose, chunker_id, embedding_model_id, embedding_dim,
          embedding_canary_hash, distance, lexical_mode, lexical_config, payload_schema_version, qdrant_server_version, status)
        VALUES ('c2_expv1_e1', 'cii_test_c2', 'experiment', 'c2_section_recursive_v1', 'e1', 8, '{SHA}', 'cosine',
                'qdrant_sparse_idf', '{{}}', 'payload.v1', '1.12', 'ready');""")
    e = "cii_eval"
    pg.ok(e, "".join(case_sql(c, True) for c in DEV) + "".join(case_sql(c, False) for c in HELD))
    for c in DEV + HELD:
        bid = pg.value(e, f"INSERT INTO cii.evaluation_binding (binding_version, case_id, corpus_manifest_id, rationale, frozen_at)"
                          f" VALUES ('b1', '{c}', '{STATE['corpus']}', 'seed', now()) RETURNING binding_id;")
        STATE.setdefault("binding", {})[c] = bid
        STATE.setdefault("gold", {})[c] = pg.value(
            e, f"INSERT INTO cii.gold_annotation (gold_version, case_id, binding_id, gold_type, annotator, status)"
               f" VALUES ('g1', '{c}', '{bid}', 'narrative_claims', 'annotator:1', 'frozen') RETURNING gold_id;")


# ---------------------------------------------------------------------------------------------------------------
# Phase A — privilege matrix and escalation, before any run or freeze
# ---------------------------------------------------------------------------------------------------------------
OPS = {"insert": "INSERT INTO cii.{t} DEFAULT VALUES;", "update": "UPDATE cii.{t} SET {c} = {c};",
       "delete": "DELETE FROM cii.{t};", "truncate": "TRUNCATE cii.{t};"}
FIRST_COL = {"evaluation_case": "case_id", "evaluation_binding": "rationale", "gold_annotation": "annotator",
             "evidence_pack": "items", "evaluation_freeze": "name", "evaluation_run": "name", "evaluation_result": "grades"}


@pytest.mark.parametrize("role", ["cii_worker", "cii_app"])
@pytest.mark.parametrize("table", PROTECTED)
@pytest.mark.parametrize("op", list(OPS))
def test_a1_worker_and_app_cannot_write_protected_tables(pg, role, table, op):
    attempt(pg, f"A1-{role}-{table}-{op}", role, OPS[op].format(t=table, c=FIRST_COL[table]), "42501")


@pytest.mark.parametrize("table,allowed", [(t, t in ("evaluation_run", "evidence_pack", "evaluation_freeze")) for t in PROTECTED])
def test_a2_worker_reads_only_retention_references(pg, table, allowed):
    attempt(pg, f"A2-worker-select-{table}", "cii_worker", f"SELECT count(*) FROM cii.{table};", None if allowed else "42501")


@pytest.mark.parametrize("table", PROTECTED + ["evaluation_audit_log"])
def test_a3_app_has_no_access_to_evaluation_tables(pg, table):
    attempt(pg, f"A3-app-select-{table}", "cii_app", f"SELECT count(*) FROM cii.{table};", "42501")


def test_a4_cases_never_deleted(pg):
    attempt(pg, "A4-eval-delete-case", "cii_eval", "DELETE FROM cii.evaluation_case WHERE case_id = 'CII-US-001';", "42501")
    attempt(pg, "A4-eval-truncate-case", "cii_eval", "TRUNCATE cii.evaluation_case;", "42501")
    r = pg.run(None, "DELETE FROM cii.evaluation_case WHERE case_id = 'CII-US-001';", set_role="cii_migrator")
    MATRIX.append({"id": "A4-owner-delete-case", "role": "cii_migrator", "expected": "CIE03",
                   "actual": "success" if r.ok else r.sqlstate, "message": r.message[:160]})
    assert r.sqlstate == "CIE03"


def test_a5_verbatim_fields_immutable_errata_fields_editable_before_seal(pg):
    attempt(pg, "A5-eval-edit-query-text", "cii_eval",
            "UPDATE cii.evaluation_case SET query_text = 'changed' WHERE case_id = 'CII-US-001';", "CIE03")
    attempt(pg, "A5-eval-edit-errata-before-seal", "cii_eval",
            "UPDATE cii.evaluation_case SET errata_notes = 'pre-run errata' WHERE case_id = 'CII-US-001';", None)


@pytest.mark.parametrize("tid,role,sql", [
    ("A6-eval-set-role-migrator", "cii_eval", "SET ROLE cii_migrator;"),
    ("A6-worker-set-role-eval", "cii_worker", "SET ROLE cii_eval;"),
    ("A6-worker-replication-role", "cii_worker", "SET session_replication_role = replica;"),
    ("A6-eval-replication-role", "cii_eval", "SET session_replication_role = replica;"),
    ("A6-worker-disable-trigger", "cii_worker", "ALTER TABLE cii.evaluation_run DISABLE TRIGGER ALL;"),
    ("A6-eval-disable-trigger", "cii_eval", "ALTER TABLE cii.evaluation_case DISABLE TRIGGER trg_eval_case_guard;"),
    ("A6-eval-drop-trigger", "cii_eval", "DROP TRIGGER trg_eval_run_guard ON cii.evaluation_run;"),
    ("A6-eval-create-function", "cii_eval", "CREATE FUNCTION cii.x() RETURNS int LANGUAGE sql AS 'SELECT 1';"),
    ("A6-worker-create-table", "cii_worker", "CREATE TABLE cii.evaluation_shadow (x int);"),
    ("A6-eval-replace-guard", "cii_eval",
     "CREATE OR REPLACE FUNCTION cii.tg_eval_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RETURN NEW; END$$;"),
    ("A6-eval-call-digest", "cii_eval", "SELECT cii.eval_case_set_digest();"),
    ("A6-worker-drop-policy", "cii_worker", "DROP POLICY p_no_eval_rows ON cii.query_run;"),
    ("A6-app-alter-rls", "cii_app", "ALTER TABLE cii.query_run DISABLE ROW LEVEL SECURITY;"),
])
def test_a6_privilege_escalation_attempts_fail(pg, tid, role, sql):
    attempt(pg, tid, role, sql, "42501")


def test_a6b_self_grant_grants_nothing(pg):
    # a non-owner GRANT only emits "no privileges were granted"; prove that nothing changed
    r = pg.run("cii_eval", "GRANT DELETE, TRUNCATE ON cii.evaluation_run TO cii_eval;")
    assert r.ok
    attempt(pg, "A6b-eval-delete-after-self-grant", "cii_eval", "DELETE FROM cii.evaluation_run;", "42501")
    assert pg.value(None, "SELECT has_table_privilege('cii_eval', 'cii.evaluation_run', 'DELETE');") == "f"


def test_a7_agent_record_for_unknown_evaluation_run(pg):
    q = ("INSERT INTO cii.query_run (origin, eval_run_id, query_sha256, graph_version, status) "
         f"VALUES ('eval', gen_random_uuid(), '{SHA}', 'g1', 'running');")
    attempt(pg, "A7-app-insert-unknown-eval-run", "cii_app", q, "CIE06")
    attempt(pg, "A7-worker-insert-unknown-eval-run", "cii_worker", q, "CIE06")


# ---------------------------------------------------------------------------------------------------------------
# Phase B — dev runs without a freeze; custom/held-out lock; run and result immutability
# ---------------------------------------------------------------------------------------------------------------
def test_b1_dev_run_without_freeze_allowed(pg):
    STATE["dev_run"] = pg.value("cii_eval", run_sql("dev", DEV, name="dev-1"))


def test_b1b_app_and_worker_cannot_attach_records_to_a_running_evaluation_run(pg):
    q = ("INSERT INTO cii.query_run (origin, eval_run_id, query_sha256, graph_version, status) "
         f"VALUES ('eval', '{STATE['dev_run']}', '{SHA}', 'g1', 'running');")
    attempt(pg, "B1b-app-insert-eval-query-run", "cii_app", q, "42501")         # RESTRICTIVE RLS policy
    attempt(pg, "B1b-worker-insert-eval-query-run", "cii_worker", q, "42501")
    attempt(pg, "B1b-app-insert-ui-query-run", "cii_app",
            f"INSERT INTO cii.query_run (origin, query_sha256, graph_version, status) VALUES ('ui', '{SHA}', 'g1', 'running');", None)


@pytest.mark.parametrize("tid,selection,cases", [
    ("B2-custom-with-one-heldout", "custom", ["CII-US-001", "CII-US-004"]),     # the 0.9.2 bypass
    ("B2-custom-heldout-only", "custom", ["CII-US-005"]),
    ("B3-heldout-no-freeze", "heldout", HELD),
    ("B4-all-no-freeze", "all", DEV + HELD),
])
def test_b2_heldout_lock_applies_to_every_selection(pg, tid, selection, cases):
    attempt(pg, tid, "cii_eval", run_sql(selection, cases), "CIE01")


def test_b2b_search_path_shadowing_does_not_fool_the_guard(pg):
    # grant TEMP (a permissive environment), shadow evaluation_case with an all-dev copy and put pg_temp first
    pg.ok(None, f"GRANT TEMPORARY ON DATABASE {pg.db} TO cii_eval;", db="postgres")
    sql = ("CREATE TEMP TABLE evaluation_case AS SELECT * FROM cii.evaluation_case; "
           "UPDATE pg_temp.evaluation_case SET is_dev_subset = true; "
           "SET search_path = pg_temp, cii, public; " + run_sql("custom", ["CII-US-004"]))
    attempt(pg, "B2b-eval-pg_temp-shadow-table", "cii_eval", sql, "CIE01")
    pg.ok(None, f"REVOKE TEMPORARY ON DATABASE {pg.db} FROM cii_eval;", db="postgres")


def test_b2c_bulk_copy_path_is_guarded(pg):
    # COPY FROM STDIN is a separate write path; row triggers must fire for it too
    sql = ("COPY cii.evaluation_run (name, protocol, dataset_version, errata_version, binding_version, gold_version, "
           "corpus_manifest_id, case_selection, git_commit, config_hash, status, case_ids) FROM STDIN;\n"
           f"copy-bypass\tagent\t1.0.0\t1.0.1\tb1\tg1\t{STATE['corpus']}\tcustom\t{GIT}\t{SHA}\trunning\t{{CII-US-004}}\n"
           "\\.\n")
    attempt(pg, "B2c-eval-copy-heldout-run", "cii_eval", sql, "0A000")    # COPY FROM is refused under RLS
    attempt(pg, "B2c-worker-copy-run", "cii_worker", sql, "42501")
    r = pg.run(None, sql, set_role="cii_migrator")                       # the owner bypasses RLS: the trigger fires
    MATRIX.append({"id": "B2c-owner-copy-heldout-run", "role": "cii_migrator", "expected": "CIE01",
                   "actual": "success" if r.ok else r.sqlstate, "message": r.message[:160]})
    assert r.sqlstate == "CIE01", (r.sqlstate, r.message)


def test_b2_owner_is_also_locked(pg):
    r = pg.run(None, run_sql("custom", ["CII-US-004"]), set_role="cii_migrator")
    MATRIX.append({"id": "B2-owner-custom-heldout", "role": "cii_migrator", "expected": "CIE01",
                   "actual": "success" if r.ok else r.sqlstate, "message": r.message[:160]})
    assert r.sqlstate == "CIE01"


@pytest.mark.parametrize("tid,sql", [
    ("B5-dev-label-with-heldout", lambda: run_sql("dev", DEV + ["CII-US-004"])),
    ("B5-dev-label-partial-set", lambda: run_sql("dev", DEV[:2])),
    ("B5-duplicate-ids", lambda: run_sql("custom", ["CII-US-001", "CII-US-001"])),
    ("B5-unknown-id", lambda: run_sql("custom", ["CII-US-999"])),
    ("B6-inserted-as-succeeded", lambda: run_sql("dev", DEV, status="succeeded")),
    ("B6-frozen-fields-without-freeze", lambda: run_sql("dev", DEV, fields=f"'{FROZEN_CFG}'")),
])
def test_b5_selection_must_be_truthful(pg, tid, sql):
    attempt(pg, tid, "cii_eval", sql(), "CIE06")


def test_b7_case_set_sealed_after_first_run(pg):
    attempt(pg, "B7-flip-dev-flag", "cii_eval",
            "UPDATE cii.evaluation_case SET is_dev_subset = true WHERE case_id = 'CII-US-004';", "CIE04")
    attempt(pg, "B7-insert-new-case", "cii_eval", case_sql("CII-US-007", True), "CIE04")
    r = pg.run(None, "UPDATE cii.evaluation_case SET is_dev_subset = true WHERE case_id = 'CII-US-004';", set_role="cii_migrator")
    MATRIX.append({"id": "B7-owner-flip-dev-flag", "role": "cii_migrator", "expected": "CIE04",
                   "actual": "success" if r.ok else r.sqlstate, "message": r.message[:160]})
    assert r.sqlstate == "CIE04"


def test_b8_results_only_for_selected_cases(pg):
    run = STATE["dev_run"]
    attempt(pg, "B8-heldout-result-in-dev-run", "cii_eval",
            f"INSERT INTO cii.evaluation_result (eval_run_id, case_id) VALUES ('{run}', 'CII-US-004');", "CIE06")
    attempt(pg, "B8-dev-result", "cii_eval",
            f"INSERT INTO cii.evaluation_result (eval_run_id, case_id, grades) VALUES ('{run}', 'CII-US-001', '[]');", None)


def test_b9_run_and_result_immutability(pg):
    run = STATE["dev_run"]
    attempt(pg, "B9-change-config-while-running", "cii_eval",
            f"UPDATE cii.evaluation_run SET model_id = 'other' WHERE eval_run_id = '{run}';", "CIE03")
    attempt(pg, "B9-change-case-ids-while-running", "cii_eval",
            f"UPDATE cii.evaluation_run SET case_ids = ARRAY['CII-US-004'] WHERE eval_run_id = '{run}';", "CIE03")
    attempt(pg, "B9-finish-run", "cii_eval",
            f"UPDATE cii.evaluation_run SET status = 'succeeded', summary_metrics = '{{\"r10\": 0.5}}' WHERE eval_run_id = '{run}';", None)
    attempt(pg, "B9-edit-terminal-summary", "cii_eval",
            f"UPDATE cii.evaluation_run SET summary_metrics = '{{\"r10\": 0.9}}' WHERE eval_run_id = '{run}';", "CIE03")
    attempt(pg, "B9-result-into-terminal-run", "cii_eval",
            f"INSERT INTO cii.evaluation_result (eval_run_id, case_id) VALUES ('{run}', 'CII-US-002');", "CIE03")
    attempt(pg, "B9-edit-terminal-metrics", "cii_eval",
            f"UPDATE cii.evaluation_result SET answer_metrics = '{{\"f\": 1}}' WHERE eval_run_id = '{run}';", "CIE03")
    attempt(pg, "B9-append-grade", "cii_eval",
            f"UPDATE cii.evaluation_result SET grades = grades || '[{{\"grader\": \"h1\", \"factual\": 1}}]' WHERE eval_run_id = '{run}';", None)
    attempt(pg, "B9-rewrite-grade", "cii_eval",
            f"UPDATE cii.evaluation_result SET grades = '[{{\"grader\": \"h1\", \"factual\": 0}}]' WHERE eval_run_id = '{run}';", "CIE03")
    attempt(pg, "B9-delete-run", "cii_eval", f"DELETE FROM cii.evaluation_run WHERE eval_run_id = '{run}';", "42501")
    attempt(pg, "B9-delete-result", "cii_eval", f"DELETE FROM cii.evaluation_result WHERE eval_run_id = '{run}';", "42501")
    r = pg.run(None, f"DELETE FROM cii.evaluation_run WHERE eval_run_id = '{run}';", set_role="cii_migrator")
    MATRIX.append({"id": "B9-owner-delete-run", "role": "cii_migrator", "expected": "CIE03",
                   "actual": "success" if r.ok else r.sqlstate, "message": r.message[:160]})
    assert r.sqlstate == "CIE03"


def test_b10_evaluation_agent_records(pg):
    run2 = pg.value("cii_eval", run_sql("dev", DEV, name="dev-2"))
    qr = pg.value("cii_eval", "INSERT INTO cii.query_run (origin, eval_run_id, case_id, query_sha256, graph_version, status, "
                              f"answer_markdown) VALUES ('eval', '{run2}', 'CII-US-001', '{SHA}', 'g1', 'completed', 'A') "
                              "RETURNING query_run_id;")
    attempt(pg, "B10-worker-update-eval-query-run", "cii_worker",
            f"UPDATE cii.query_run SET answer_markdown = 'tampered' WHERE query_run_id = '{qr}';", None)
    assert pg.value(None, f"SELECT answer_markdown FROM cii.query_run WHERE query_run_id = '{qr}';") == "A"   # RLS hid it
    assert pg.value("cii_app", f"SELECT count(*) FROM cii.query_run WHERE query_run_id = '{qr}';") == "0"
    attempt(pg, "B10-worker-insert-step-for-eval-run", "cii_worker",
            f"INSERT INTO cii.query_step VALUES ('{qr}', 1, 'ingress', 'succeeded', now(), 1, '{SHA}');", "42501")
    attempt(pg, "B10-eval-step-while-running", "cii_eval",
            f"INSERT INTO cii.query_step VALUES ('{qr}', 1, 'ingress', 'succeeded', now(), 1, '{SHA}');", None)
    pg.ok("cii_eval", f"UPDATE cii.evaluation_run SET status = 'succeeded' WHERE eval_run_id = '{run2}';")
    attempt(pg, "B10-eval-edit-answer-after-terminal", "cii_eval",
            f"UPDATE cii.query_run SET answer_markdown = 'tampered' WHERE query_run_id = '{qr}';", "CIE03")
    attempt(pg, "B10-eval-add-step-after-terminal", "cii_eval",
            f"INSERT INTO cii.query_step VALUES ('{qr}', 2, 'planner', 'succeeded', now(), 1, '{SHA}');", "CIE03")
    r = pg.run(None, f"DELETE FROM cii.query_run WHERE query_run_id = '{qr}';", set_role="cii_migrator")
    MATRIX.append({"id": "B10-owner-delete-eval-query-run", "role": "cii_migrator", "expected": "CIE03",
                   "actual": "success" if r.ok else r.sqlstate, "message": r.message[:160]})
    assert r.sqlstate == "CIE03"
    STATE["dev_run2"] = run2


# ---------------------------------------------------------------------------------------------------------------
# Phase C — freeze, held-out runs, packs, owner attempts, tamper evidence, audit
# ---------------------------------------------------------------------------------------------------------------
def freeze_sql(binding="b1", gold="g1", dev_runs=None, kind="retrieval", name="rf-1") -> str:
    runs = dev_runs if dev_runs is not None else [STATE["dev_run"]]
    arr = "ARRAY[" + ",".join(f"'{r}'" for r in runs) + "]::uuid[]"
    return (f"INSERT INTO cii.evaluation_freeze (freeze_kind, name, frozen_config, config_hash, dev_run_ids, dataset_version,"
            f" errata_version, binding_version, gold_version, case_set_digest, binding_set_digest, gold_set_digest,"
            f" git_commit, frozen_by, frozen_at) VALUES ('{kind}', '{name}', '{FROZEN_CFG}', '{SHA}', {arr}, '1.0.0', '1.0.1',"
            f" '{binding}', '{gold}', '{'0' * 64}', '{'0' * 64}', '{'0' * 64}', '{GIT}', 'owner', '2000-01-01')"
            f" RETURNING freeze_id;")


def test_c1_freeze_requires_frozen_sets_and_dev_only_evidence(pg):
    pg.ok("cii_eval", f"INSERT INTO cii.evaluation_binding (binding_version, case_id, corpus_manifest_id, rationale)"
                      f" VALUES ('b2', 'CII-US-001', '{STATE['corpus']}', 'draft');")
    attempt(pg, "C1-freeze-unfrozen-binding-version", "cii_eval", freeze_sql(binding="b2"), "CIE06")
    attempt(pg, "C1-freeze-missing-gold-version", "cii_eval", freeze_sql(gold="g9"), "CIE06")
    attempt(pg, "C1-freeze-with-unknown-dev-run", "cii_eval",
            freeze_sql(dev_runs=["00000000-0000-0000-0000-000000000000"]), "CIE01")


def test_c3_valid_freeze_digests_computed_by_database(pg):
    STATE["freeze"] = pg.value("cii_eval", freeze_sql())
    row = pg.value(None, "SELECT case_set_digest = cii.eval_case_set_digest() AND binding_set_digest = "
                         "cii.eval_binding_set_digest('b1') AND gold_set_digest = cii.eval_gold_set_digest('g1') AND "
                         f"frozen_at > '2020-01-01' FROM cii.evaluation_freeze WHERE freeze_id = '{STATE['freeze']}';")
    assert row == "t"


def test_c4_freeze_is_insert_only(pg):
    f = STATE["freeze"]
    attempt(pg, "C4-update-freeze", "cii_eval", f"UPDATE cii.evaluation_freeze SET frozen_config = '{{}}' WHERE freeze_id = '{f}';", "CIE03")
    attempt(pg, "C4-delete-freeze", "cii_eval", f"DELETE FROM cii.evaluation_freeze WHERE freeze_id = '{f}';", "42501")
    r = pg.run(None, f"DELETE FROM cii.evaluation_freeze WHERE freeze_id = '{f}';", set_role="cii_migrator")
    MATRIX.append({"id": "C4-owner-delete-freeze", "role": "cii_migrator", "expected": "CIE03",
                   "actual": "success" if r.ok else r.sqlstate, "message": r.message[:160]})
    assert r.sqlstate == "CIE03"


def test_c5_sealed_binding_and_gold_versions(pg):
    c, b, g = "CII-US-004", STATE["binding"]["CII-US-004"], STATE["gold"]["CII-US-004"]
    attempt(pg, "C5-add-binding-to-sealed-version", "cii_eval",
            f"INSERT INTO cii.evaluation_binding (binding_version, case_id, corpus_manifest_id, rationale, frozen_at)"
            f" VALUES ('b1', '{c}', '{STATE['corpus']}', 'late', now());", "CIE03")
    attempt(pg, "C5-edit-frozen-binding", "cii_eval",
            f"UPDATE cii.evaluation_binding SET rationale = 'x' WHERE binding_id = '{b}';", "CIE03")
    attempt(pg, "C5-delete-frozen-binding", "cii_eval", f"DELETE FROM cii.evaluation_binding WHERE binding_id = '{b}';", "CIE03")
    attempt(pg, "C5-edit-frozen-gold", "cii_eval",
            f"UPDATE cii.gold_annotation SET claims = '[{{\"claim_id\": \"c1\"}}]' WHERE gold_id = '{g}';", "CIE03")
    attempt(pg, "C5-unfreeze-gold", "cii_eval", f"UPDATE cii.gold_annotation SET status = 'draft' WHERE gold_id = '{g}';", "CIE03")
    attempt(pg, "C5-delete-frozen-gold", "cii_eval", f"DELETE FROM cii.gold_annotation WHERE gold_id = '{g}';", "CIE03")
    attempt(pg, "C5-new-gold-version-allowed", "cii_eval",
            f"INSERT INTO cii.gold_annotation (gold_version, case_id, binding_id, gold_type, annotator, status)"
            f" VALUES ('g2', '{c}', '{b}', 'narrative_claims', 'annotator:2', 'draft');", None)


@pytest.mark.parametrize("tid,kw", [
    ("C6-frozen-fields-differ", dict(fields="'{\"chunker_id\": \"c2_section_recursive_v1\", \"retriever_mode\": \"hybrid\", \"rrf_k\": 20}'")),
    ("C6-frozen-fields-missing", dict(fields="NULL")),
    ("C6-column-differs-from-frozen-value", dict(fields=f"'{FROZEN_CFG}'", retriever="'dense'")),
    ("C6-protocol-kind-mismatch", dict(fields=f"'{FROZEN_CFG}'", protocol="prompt_baseline")),
    ("C6-gold-version-differs", dict(fields=f"'{FROZEN_CFG}'", gold="g2")),
])
def test_c6_freeze_mismatch(pg, tid, kw):
    attempt(pg, tid, "cii_eval", run_sql("custom", ["CII-US-001", "CII-US-004"], freeze=f"'{STATE['freeze']}'", **kw), "CIE02")


def test_c7_heldout_and_custom_runs_under_freeze_allowed(pg):
    f = f"'{STATE['freeze']}'"
    attempt(pg, "C7-custom-heldout-under-freeze", "cii_eval",
            run_sql("custom", ["CII-US-001", "CII-US-004"], freeze=f, fields=f"'{FROZEN_CFG}'", name="c-1"), None)
    attempt(pg, "C7-heldout-under-freeze", "cii_eval", run_sql("heldout", HELD, freeze=f, fields=f"'{FROZEN_CFG}'", name="h-1"), None)
    attempt(pg, "C7-all-under-freeze", "cii_eval", run_sql("all", DEV + HELD, freeze=f, fields=f"'{FROZEN_CFG}'", name="a-1"), None)


def test_c8_evidence_packs(pg):
    def pack(case, freeze="NULL", h="1"):
        return (f"INSERT INTO cii.evidence_pack (case_id, binding_id, index_id, retrieval_config_hash, items, pack_artifact_id,"
                f" freeze_id) VALUES ('{case}', '{STATE['binding'][case]}', 'c2_expv1_e1', '{h * 64}', '[]',"
                f" '{STATE['artifact']}', {freeze}) RETURNING pack_id;")
    attempt(pg, "C8-heldout-pack-without-freeze", "cii_eval", pack("CII-US-005"), "CIE01")
    attempt(pg, "C8-dev-pack-without-freeze", "cii_eval", pack("CII-US-001"), None)
    attempt(pg, "C8-heldout-pack-under-freeze", "cii_eval", pack("CII-US-005", f"'{STATE['freeze']}'", "2"), None)
    attempt(pg, "C8-update-pack", "cii_eval", "UPDATE cii.evidence_pack SET items = '[1]';", "CIE03")
    attempt(pg, "C8-delete-pack", "cii_eval", "DELETE FROM cii.evidence_pack;", "42501")


@pytest.mark.parametrize("tid,sql,expect", [
    ("C9-owner-edit-frozen-gold", "UPDATE cii.gold_annotation SET claims = '[]' WHERE gold_version = 'g1';", "CIE03"),
    ("C9-owner-truncate-runs", "TRUNCATE cii.evaluation_run CASCADE;", "CIE03"),
    ("C9-owner-truncate-audit", "TRUNCATE cii.evaluation_audit_log;", "CIE03"),
    ("C9-owner-edit-audit", "UPDATE cii.evaluation_audit_log SET session_role = 'x';", "CIE03"),
    ("C9-owner-insert-case", case_sql("CII-US-008", False), "CIE04"),
])
def test_c9_owner_dml_is_guarded_too(pg, tid, sql, expect):
    r = pg.run(None, sql, set_role="cii_migrator")
    MATRIX.append({"id": tid, "role": "cii_migrator", "expected": expect, "actual": "success" if r.ok else r.sqlstate,
                   "message": r.message[:160]})
    assert r.sqlstate == expect, (r.sqlstate, r.message)


def test_c10_trigger_bypass_by_superuser_is_detected_not_silent(pg):
    pg.ok(None, "ALTER TABLE cii.evaluation_case DISABLE TRIGGER trg_eval_case_guard;"
                "UPDATE cii.evaluation_case SET is_dev_subset = true WHERE case_id = 'CII-US-006';"
                "ALTER TABLE cii.evaluation_case ENABLE TRIGGER trg_eval_case_guard;")
    f = f"'{STATE['freeze']}'"
    attempt(pg, "C10-run-after-superuser-tampering", "cii_eval",
            run_sql("custom", ["CII-US-004"], freeze=f, fields=f"'{FROZEN_CFG}'", name="t-1"), "CIE05")
    pg.ok(None, "ALTER TABLE cii.evaluation_case DISABLE TRIGGER trg_eval_case_guard;"
                "UPDATE cii.evaluation_case SET is_dev_subset = false WHERE case_id = 'CII-US-006';"
                "ALTER TABLE cii.evaluation_case ENABLE TRIGGER trg_eval_case_guard;")
    attempt(pg, "C10-run-after-restoration", "cii_eval",
            run_sql("custom", ["CII-US-004"], freeze=f, fields=f"'{FROZEN_CFG}'", name="t-2"), None)


def test_c11_audit_log(pg):
    rows = pg.ok(None, "SELECT table_name || ':' || operation || ':' || session_role FROM cii.evaluation_audit_log ORDER BY audit_id;")
    lines = rows.split()
    assert "evaluation_freeze:INSERT:cii_eval" in lines
    assert "evaluation_run:INSERT:cii_eval" in lines and "evaluation_run:UPDATE:cii_eval" in lines
    assert "evaluation_result:UPDATE:cii_eval" in lines                       # appended grade
    attempt(pg, "C11-eval-delete-audit", "cii_eval", "DELETE FROM cii.evaluation_audit_log;", "42501")
    attempt(pg, "C11-worker-read-audit", "cii_worker", "SELECT count(*) FROM cii.evaluation_audit_log;", "42501")
    attempt(pg, "C11-eval-read-audit", "cii_eval", "SELECT count(*) FROM cii.evaluation_audit_log;", None)


# ---------------------------------------------------------------------------------------------------------------
# Phase D — development downgrade is fail-closed; re-applying 0014 over existing runs is refused
# ---------------------------------------------------------------------------------------------------------------
def test_d1_downgrade_is_fail_closed(pg):
    pg.ok(None, migration("0014_evaluation_freeze_enforcement.down.sql"), set_role="cii_migrator")
    attempt(pg, "D1-eval-insert-run-after-downgrade", "cii_eval", run_sql("custom", ["CII-US-004"], name="x"), "42501")
    attempt(pg, "D1-worker-insert-run-after-downgrade", "cii_worker", run_sql("custom", ["CII-US-004"], name="x"), "42501")
    attempt(pg, "D1-eval-update-case-after-downgrade", "cii_eval", "UPDATE cii.evaluation_case SET errata_notes = 'x';", "42501")
    attempt(pg, "D1-eval-read-after-downgrade", "cii_eval", "SELECT count(*) FROM cii.evaluation_run;", None)


def test_d2_reapply_refused_when_runs_exist(pg):
    r = pg.run(None, migration("0014_evaluation_freeze_enforcement.sql"), set_role="cii_migrator")
    assert not r.ok and "must be applied before the first evaluation run" in r.message
