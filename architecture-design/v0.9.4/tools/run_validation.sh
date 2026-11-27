#!/usr/bin/env bash
# Regenerate the evidence logs of package 0.9.4 (evidence/*.txt, evidence/*.json). Run from the package root:
#   CII_TEST_PG="host=127.0.0.1 port=55432" bash tools/run_validation.sh
# Requirements: Python >= 3.11 with pytest and PyYAML; for the database part a DISPOSABLE PostgreSQL >= 15 cluster that
# accepts password-less local logins (e.g. initdb -A trust) and the psql client. Without CII_TEST_PG the database part
# is recorded as NOT RUN — never as passed.
set -u
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
EV=evidence
mkdir -p "$EV"
find . -name __pycache__ -type d -prune -exec rm -rf {} +

{
  echo "# environment"; python3 --version; python3 -c "import pytest, yaml; print('pytest', pytest.__version__, '| PyYAML', yaml.__version__)"
  echo "# reference-model tests (C-05, C-06, C-07)"
  python3 -m pytest -q -p no:cacheprovider tests/test_rule_12b25.py tests/test_nt_part2_parser.py tests/test_archive_cik.py -rA 2>&1 \
    | grep -E "^(PASSED|FAILED|ERROR)|passed|failed|error" | sed -E 's/ in [0-9.]+s//'
} > "$EV/test_reference_models.txt" 2>&1
echo "reference tests: $(tail -1 "$EV/test_reference_models.txt")"

python3 tools/mutation_check.py > "$EV/mutation_check.txt" 2>&1
echo "mutation check: $(tail -1 "$EV/mutation_check.txt")"

if [ -n "${CII_TEST_PG:-}" ] && command -v psql >/dev/null; then
  {
    echo "# PostgreSQL"; psql -X -At "${CII_TEST_PG} user=${CII_TEST_PG_SUPER:-postgres} dbname=postgres" -c "select version()"
    echo "# C-08 database tests (EV-I-02) and 0.9.2 reproduction"
    CII_EVIDENCE_DIR="$EV" python3 -m pytest -q -p no:cacheprovider tests/db -rA 2>&1 \
      | grep -E "^(PASSED|FAILED|ERROR|SKIPPED)|passed|failed|error" | sed -E 's/ in [0-9.]+s//'
  } > "$EV/test_db_enforcement.txt" 2>&1
  echo "db tests: $(tail -1 "$EV/test_db_enforcement.txt")"
  # C-14 (0.9.4): the role-membership tests must fail when the 0014 precondition is broken again
  python3 tools/mutation_check_db.py > "$EV/c14_mutation_check_db.txt" 2>&1
  echo "C-14 db mutation check: $(tail -1 "$EV/c14_mutation_check_db.txt")"
  # privilege / trigger / policy snapshot of a freshly migrated database (role and privilege analysis)
  SUPER="${CII_TEST_PG} user=${CII_TEST_PG_SUPER:-postgres}"
  psql -X -q "$SUPER dbname=postgres" -c "DROP DATABASE IF EXISTS cii_c08_snapshot WITH (FORCE)" -c "CREATE DATABASE cii_c08_snapshot" \
       -c "GRANT CREATE ON DATABASE cii_c08_snapshot TO cii_migrator" >/dev/null
  ( echo "SET ROLE cii_migrator;"; for f in $(ls sql/*.sql | grep -v '\.down\.sql$'); do cat "$f"; echo; done ) \
    | psql -X -q -v ON_ERROR_STOP=1 "$SUPER dbname=cii_c08_snapshot" -f - >/dev/null 2>"$EV/.ddl_err" \
    && DDL=ok || DDL="FAILED: $(head -3 "$EV/.ddl_err")"
  rm -f "$EV/.ddl_err"
  {
    echo "# sql/0001 ... 0014 applied as cii_migrator to a fresh database: $DDL"
    psql -X -A -F ' | ' "$SUPER dbname=cii_c08_snapshot" <<'SQL'
\echo '## object counts'
SELECT 'tables' AS kind, count(*) FROM pg_tables WHERE schemaname = 'cii'
UNION ALL SELECT 'views', count(*) FROM pg_views WHERE schemaname = 'cii'
UNION ALL SELECT 'user triggers', count(*) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'cii' AND NOT t.tgisinternal
UNION ALL SELECT 'RLS policies', count(*) FROM pg_policies WHERE schemaname = 'cii'
UNION ALL SELECT 'tables without RLS', count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'cii' AND c.relkind = 'r' AND NOT c.relrowsecurity;
\echo '## role attributes'
SELECT rolname, rolsuper, rolcreaterole, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname LIKE 'cii_%' ORDER BY 1;
\echo '## memberships among CII roles (expected: none)'
SELECT r.rolname AS role, m.rolname AS member FROM pg_auth_members a JOIN pg_roles r ON r.oid = a.roleid JOIN pg_roles m ON m.oid = a.member WHERE r.rolname LIKE 'cii_%' OR m.rolname LIKE 'cii_%';
\echo '## privileges on evaluation tables (S=select I=insert U=update D=delete T=truncate)'
SELECT t AS table_name,
  concat_ws('', CASE WHEN has_table_privilege('cii_worker', 'cii.'||t, 'SELECT') THEN 'S' END, CASE WHEN has_table_privilege('cii_worker', 'cii.'||t, 'INSERT') THEN 'I' END, CASE WHEN has_table_privilege('cii_worker', 'cii.'||t, 'UPDATE') THEN 'U' END, CASE WHEN has_table_privilege('cii_worker', 'cii.'||t, 'DELETE') THEN 'D' END, CASE WHEN has_table_privilege('cii_worker', 'cii.'||t, 'TRUNCATE') THEN 'T' END) AS cii_worker,
  concat_ws('', CASE WHEN has_table_privilege('cii_app', 'cii.'||t, 'SELECT') THEN 'S' END, CASE WHEN has_table_privilege('cii_app', 'cii.'||t, 'INSERT') THEN 'I' END, CASE WHEN has_table_privilege('cii_app', 'cii.'||t, 'UPDATE') THEN 'U' END, CASE WHEN has_table_privilege('cii_app', 'cii.'||t, 'DELETE') THEN 'D' END, CASE WHEN has_table_privilege('cii_app', 'cii.'||t, 'TRUNCATE') THEN 'T' END) AS cii_app,
  concat_ws('', CASE WHEN has_table_privilege('cii_eval', 'cii.'||t, 'SELECT') THEN 'S' END, CASE WHEN has_table_privilege('cii_eval', 'cii.'||t, 'INSERT') THEN 'I' END, CASE WHEN has_table_privilege('cii_eval', 'cii.'||t, 'UPDATE') THEN 'U' END, CASE WHEN has_table_privilege('cii_eval', 'cii.'||t, 'DELETE') THEN 'D' END, CASE WHEN has_table_privilege('cii_eval', 'cii.'||t, 'TRUNCATE') THEN 'T' END) AS cii_eval
FROM unnest(ARRAY['evaluation_case','evaluation_binding','gold_annotation','evidence_pack','evaluation_freeze','evaluation_run','evaluation_result','evaluation_audit_log']) AS t ORDER BY 1;
\echo '## CREATE on schema cii (expected: owner only)'
SELECT r AS role, has_schema_privilege(r, 'cii', 'CREATE') AS can_create FROM unnest(ARRAY['cii_worker','cii_app','cii_eval','cii_migrator']) r;
\echo '## guard functions: SECURITY DEFINER, fixed search_path, EXECUTE for PUBLIC'
SELECT p.proname, p.prosecdef AS security_definer, array_to_string(p.proconfig, ',') AS config,
       has_function_privilege('public', p.oid, 'EXECUTE') AS public_execute, pg_get_userbyid(p.proowner) AS owner
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'cii' ORDER BY 1;
\echo '## triggers on protected tables'
SELECT c.relname AS table_name, t.tgname, t.tgenabled FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'cii' AND NOT t.tgisinternal ORDER BY 1, 2;
\echo '## RESTRICTIVE policies'
SELECT tablename, policyname, roles, permissive FROM pg_policies WHERE schemaname = 'cii' AND permissive = 'RESTRICTIVE' ORDER BY 1;
SQL
  } > "$EV/c08_privilege_snapshot.txt" 2>&1
  psql -X -q "$SUPER dbname=postgres" -c "DROP DATABASE IF EXISTS cii_c08_snapshot WITH (FORCE)" >/dev/null
  echo "privilege snapshot: $(head -1 "$EV/c08_privilege_snapshot.txt")"
  # the read-only 0.9.2 DDL, for comparison (executes unchanged)
  if [ -f ../v0.9.2/E_DATA_MODEL.md ]; then
    psql -X -q "$SUPER dbname=postgres" -c "DROP DATABASE IF EXISTS cii_v092_ddl WITH (FORCE)" -c "CREATE DATABASE cii_v092_ddl" >/dev/null
    python3 -I -c "import re,sys; t=open('../v0.9.2/E_DATA_MODEL.md',encoding='utf-8').read(); sys.stdout.write('\n'.join(re.findall(r'\`\`\`sql\n(.*?)\`\`\`', t, re.S)))" \
      | psql -X -q -v ON_ERROR_STOP=1 "$SUPER dbname=cii_v092_ddl" -f - >/dev/null 2>&1 && R092=ok || R092=FAILED
    {
      echo "# ../v0.9.2/E_DATA_MODEL.md: all 13 sql blocks executed on a fresh database: $R092"
      psql -X -At "$SUPER dbname=cii_v092_ddl" -c "select 'tables=' || count(*) from pg_tables where schemaname='cii'" -c "select 'views=' || count(*) from pg_views where schemaname='cii'" \
        -c "select 'user triggers=' || count(*) from pg_trigger t join pg_class c on c.oid=t.tgrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname='cii' and not t.tgisinternal" \
        -c "select 'RLS policies=' || count(*) from pg_policies where schemaname='cii'"
      echo "(0.9.2 §3.13 contains no executable statements: its role model exists only as comments)"
    } > "$EV/ddl_v092_baseline.txt"
    psql -X -q "$SUPER dbname=postgres" -c "DROP DATABASE IF EXISTS cii_v092_ddl WITH (FORCE)" >/dev/null
  fi
else
  echo "NOT RUN: CII_TEST_PG not set or psql missing" > "$EV/test_db_enforcement.txt"
  echo "NOT RUN: CII_TEST_PG not set or psql missing" > "$EV/c14_mutation_check_db.txt"
  echo "db tests: NOT RUN"
fi

if [ -n "${MMDC:-}" ]; then
  python3 tools/check_mermaid.py > "$EV/mermaid_render.txt" 2>&1; echo "mermaid: $(tail -1 "$EV/mermaid_render.txt")"
else
  echo "NOT RUN: set MMDC (and PUPPETEER_CONFIG) to render Mermaid with mermaid-cli" > "$EV/mermaid_render.txt"
fi
python3 tools/baseline_identity.py > /dev/null && echo "baseline identity: evidence/BASELINE_IDENTITY.json"
python3 tools/validate_package.py > "$EV/validate_package.txt" 2>&1; echo "package validation: $(tail -1 "$EV/validate_package.txt")"
find . -name __pycache__ -type d -prune -exec rm -rf {} +
