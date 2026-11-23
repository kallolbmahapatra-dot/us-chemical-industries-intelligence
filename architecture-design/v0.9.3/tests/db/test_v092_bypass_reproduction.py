"""C-08 — reproduction of the 0.9.2 defect (evidence that the finding was real, not hypothetical).

Builds the 0.9.2 schema from the read-only baseline ../v0.9.2/E_DATA_MODEL.md and applies the 0.9.2 §3.13 role model
literally ("p_worker_all ... USING (true) WITH CHECK (true)" on every table; "table privileges mirror the policies").
Each test asserts that the general-purpose worker role SUCCEEDS in an operation the evaluation freeze must forbid.
Skipped when the baseline directory is not present (e.g. when the 0.9.3 ZIP is extracted on its own).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pgharness import ROLES, Pg, available

BASELINE = Path(__file__).resolve().parents[3] / "v0.9.2" / "E_DATA_MODEL.md"
pytestmark = pytest.mark.skipif(not available() or not BASELINE.exists(), reason="needs CII_TEST_PG and ../v0.9.2")
SHA, GIT = "a" * 64, "b" * 40

ROLE_MODEL_092 = """
GRANT USAGE ON SCHEMA cii TO cii_app, cii_worker;
DO $$ DECLARE t text; BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'cii' LOOP
    EXECUTE format('ALTER TABLE cii.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY p_worker_all ON cii.%I TO cii_worker USING (true) WITH CHECK (true)', t);
    EXECUTE format('CREATE POLICY p_app_read ON cii.%I FOR SELECT TO cii_app USING (true)', t);
    EXECUTE format('GRANT ALL ON cii.%I TO cii_worker', t);
    EXECUTE format('GRANT SELECT ON cii.%I TO cii_app', t);
  END LOOP; END $$;
"""


@pytest.fixture(scope="module")
def pg():
    p = Pg("cii_v092_repro")
    for r in ROLES:
        p.ok(None, f"DO $$BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{r}') THEN CREATE ROLE {r} LOGIN; END IF; END$$;",
             db="postgres")
    p.ok(None, "DROP DATABASE IF EXISTS cii_v092_repro WITH (FORCE);", db="postgres")
    p.ok(None, "CREATE DATABASE cii_v092_repro;", db="postgres")
    p.ok(None, "GRANT CREATE ON DATABASE cii_v092_repro TO cii_migrator;", db="postgres")
    blocks = re.findall(r"```sql\n(.*?)```", BASELINE.read_text(encoding="utf-8"), re.S)
    p.ok(None, "\n".join(blocks) + ROLE_MODEL_092, set_role="cii_migrator")
    w = "cii_worker"
    corpus = p.value(w, "INSERT INTO cii.corpus_manifest (name, version, status, selection_rules) VALUES ('e','1','draft','{}') "
                        "RETURNING corpus_manifest_id;")
    for cid, dev in (("CII-US-001", "true"), ("CII-US-004", "false")):
        p.ok(w, f"INSERT INTO cii.evaluation_case (case_id, dataset_version, category, query_text, expected_behavior, gold_status,"
                f" required_evidence, errata_version, effective_required_evidence, expected_policy_outcome, scoring_profile,"
                f" is_dev_subset, dataset_sha256) VALUES ('{cid}','1.0.0','company_facts','q','answer','pending','[]','1.0.1',"
                f"'[]','answer','narrative',{dev},'{SHA}');")
    p.corpus = corpus
    return p


def test_r1_worker_inserts_custom_heldout_run_without_freeze(pg):
    run = pg.value("cii_worker", f"INSERT INTO cii.evaluation_run (name, protocol, dataset_version, errata_version, binding_version,"
                                 f" gold_version, corpus_manifest_id, case_selection, git_commit, config_hash, status)"
                                 f" VALUES ('bypass','agent','1.0.0','1.0.1','b1','g1','{pg.corpus}','custom','{GIT}','{SHA}',"
                                 f"'running') RETURNING eval_run_id;")
    pg.ok("cii_worker", f"INSERT INTO cii.evaluation_result (eval_run_id, case_id) VALUES ('{run}', 'CII-US-004');")  # held-out scored
    assert pg.value(None, f"SELECT count(*) FROM cii.evaluation_result WHERE eval_run_id = '{run}'") == "1"


def test_r2_worker_flips_heldout_case_to_dev(pg):
    pg.ok("cii_worker", "UPDATE cii.evaluation_case SET is_dev_subset = true WHERE case_id = 'CII-US-004';")
    assert pg.value(None, "SELECT is_dev_subset FROM cii.evaluation_case WHERE case_id = 'CII-US-004'") == "t"


def test_r3_worker_rewrites_and_deletes_freezes_and_terminal_runs(pg):
    fid = pg.value("cii_worker", f"INSERT INTO cii.evaluation_freeze (freeze_kind, name, frozen_config, config_hash, git_commit,"
                                 f" frozen_by) VALUES ('agent','f','{{}}','{SHA}','{GIT}','x') RETURNING freeze_id;")
    pg.ok("cii_worker", f"UPDATE cii.evaluation_freeze SET frozen_config = '{{\"changed\": true}}' WHERE freeze_id = '{fid}';")
    pg.ok("cii_worker", "UPDATE cii.evaluation_run SET status = 'succeeded', summary_metrics = '{\"x\": 1}';")
    pg.ok("cii_worker", "UPDATE cii.evaluation_run SET summary_metrics = '{\"x\": 0}';")      # terminal run rewritten
    pg.ok("cii_worker", "DELETE FROM cii.evaluation_result; DELETE FROM cii.evaluation_run;")
    pg.ok("cii_worker", f"DELETE FROM cii.evaluation_freeze WHERE freeze_id = '{fid}';")
    pg.ok("cii_worker", "TRUNCATE cii.evaluation_freeze CASCADE;")
