-- Catalog fingerprint of the CII application schemas (cii, cii_meta). READ-ONLY: catalog queries only, no row contents.
-- Used to compare production (Supabase Management API read-only endpoint) with a disposable database built by the
-- repository's own migrations, and to diff a disposable database before and after migration 0019.
-- One row per catalog object: (kind, key, detail). Compare the sets; ordering is fixed for readability.
SELECT kind, key, detail FROM (
  SELECT 'schema' AS kind, n.nspname AS key,
         'owner=' || pg_get_userbyid(n.nspowner) || ' acl=' || coalesce(n.nspacl::text, '') AS detail
    FROM pg_namespace n WHERE n.nspname IN ('cii', 'cii_meta')
  UNION ALL
  SELECT 'relation', n.nspname || '.' || c.relname,
         'kind=' || c.relkind::text || ' owner=' || pg_get_userbyid(c.relowner) || ' rls=' || c.relrowsecurity::text
         || ' force_rls=' || c.relforcerowsecurity::text || ' acl=' || coalesce(c.relacl::text, '')
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('cii', 'cii_meta') AND c.relkind::text IN ('r', 'p', 'v', 'm', 'S', 'f')
  UNION ALL
  SELECT 'column', n.nspname || '.' || c.relname || '.' || a.attname,
         format_type(a.atttypid, a.atttypmod) || ' notnull=' || a.attnotnull::text || ' identity=' || a.attidentity::text
         || ' generated=' || a.attgenerated::text || ' default=' || coalesce(pg_get_expr(d.adbin, d.adrelid), '')
         || ' collation=' || coalesce((SELECT collname FROM pg_collation WHERE oid = a.attcollation AND a.attcollation <> 100), '')
    FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
    LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
   WHERE n.nspname IN ('cii', 'cii_meta') AND c.relkind::text IN ('r', 'p', 'v', 'm') AND a.attnum > 0 AND NOT a.attisdropped
  UNION ALL
  SELECT 'constraint', n.nspname || '.' || c.relname || '.' || k.conname, pg_get_constraintdef(k.oid)
    FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('cii', 'cii_meta')
  UNION ALL
  SELECT 'index', n.nspname || '.' || i.relname, pg_get_indexdef(i.oid)
    FROM pg_index x JOIN pg_class i ON i.oid = x.indexrelid JOIN pg_namespace n ON n.oid = i.relnamespace
   WHERE n.nspname IN ('cii', 'cii_meta')
  UNION ALL
  SELECT 'policy', n.nspname || '.' || c.relname || '.' || p.polname,
         'cmd=' || p.polcmd::text || ' permissive=' || p.polpermissive::text
         || ' roles=' || coalesce((SELECT string_agg(CASE WHEN r = 0 THEN 'public' ELSE pg_get_userbyid(r) END, ',' ORDER BY 1)
                                    FROM unnest(p.polroles) r), '')
         || ' using=' || coalesce(pg_get_expr(p.polqual, p.polrelid), '')
         || ' check=' || coalesce(pg_get_expr(p.polwithcheck, p.polrelid), '')
    FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('cii', 'cii_meta')
  UNION ALL
  SELECT 'function', p.oid::regprocedure::text,
         'owner=' || pg_get_userbyid(p.proowner) || ' secdef=' || p.prosecdef::text || ' volatile=' || p.provolatile::text
         || ' lang=' || l.lanname || ' returns=' || format_type(p.prorettype, NULL)
         || ' config=' || coalesce(array_to_string(p.proconfig, ';'), '') || ' acl=' || coalesce(p.proacl::text, '')
         || ' src_md5=' || md5(p.prosrc)
    FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang
   WHERE n.nspname IN ('cii', 'cii_meta')
  UNION ALL
  SELECT 'trigger', n.nspname || '.' || c.relname || '.' || t.tgname,
         pg_get_triggerdef(t.oid) || ' enabled=' || t.tgenabled::text
    FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('cii', 'cii_meta') AND NOT t.tgisinternal
  UNION ALL
  SELECT 'view', n.nspname || '.' || c.relname, 'def_md5=' || md5(pg_get_viewdef(c.oid, true))
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname IN ('cii', 'cii_meta') AND c.relkind::text IN ('v', 'm')
  UNION ALL
  SELECT 'type', n.nspname || '.' || t.typname,
         'typtype=' || t.typtype::text || ' owner=' || pg_get_userbyid(t.typowner)
         || ' labels=' || coalesce((SELECT string_agg(e.enumlabel, ',' ORDER BY e.enumsortorder) FROM pg_enum e WHERE e.enumtypid = t.oid), '')
    FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
   WHERE n.nspname IN ('cii', 'cii_meta') AND t.typtype::text IN ('e', 'd')
  UNION ALL
  SELECT 'default_acl', pg_get_userbyid(d.defaclrole) || '/' || coalesce(n.nspname, '*') || '/' || d.defaclobjtype::text,
         d.defaclacl::text
    FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
   WHERE pg_get_userbyid(d.defaclrole) LIKE 'cii%' OR n.nspname IN ('cii', 'cii_meta')
  UNION ALL
  SELECT 'role', r.rolname,
         'login=' || r.rolcanlogin::text || ' super=' || r.rolsuper::text || ' bypassrls=' || r.rolbypassrls::text
         || ' createrole=' || r.rolcreaterole::text || ' createdb=' || r.rolcreatedb::text || ' inherit=' || r.rolinherit::text
    FROM pg_roles r WHERE r.rolname LIKE 'cii%'
) f
ORDER BY 1, 2
