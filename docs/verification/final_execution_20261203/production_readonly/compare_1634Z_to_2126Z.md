# Availability-only refresh: before/after evidence

* **Safety verdict:** PASS
* **Refresh verdict:** NONE -- 0 of 108 eligible issuers have a successful check newer than the pre-snapshot
* **Overdue after the refresh (last success older than 48 h):** 108
* **Window:** 2026-12-03 16:34:44.113662 -> 2026-12-03 21:26:59.681759 UTC

## Checks

| Check | Kind | Result |
|---|---|---|
| schema version unchanged (no migration) | safety | PASS |
| financial_fact unchanged (count, value digest, max last_seen_at: no Company Facts projection) | safety | PASS |
| ingestion_job unchanged (no job enqueued, leased or run) | safety | PASS |
| index_manifest rows identical (no index build, activation or point-count change) | safety | PASS |
| chunk_index_entry: row count unchanged | safety | PASS |
| chunker_config: row count unchanged | safety | PASS |
| corpus_document: row count unchanged | safety | PASS |
| corpus_manifest: row count unchanged | safety | PASS |
| dense_unit: row count unchanged | safety | PASS |
| dense_unit_plan: row count unchanged | safety | PASS |
| discovery_run: row count unchanged | safety | PASS |
| document_chunk: row count unchanged | safety | PASS |
| document_section: row count unchanged | safety | PASS |
| evaluation_audit_log: row count unchanged | safety | PASS |
| evaluation_binding: row count unchanged | safety | PASS |
| evaluation_case: row count unchanged | safety | PASS |
| evaluation_freeze: row count unchanged | safety | PASS |
| evaluation_result: row count unchanged | safety | PASS |
| evaluation_run: row count unchanged | safety | PASS |
| evidence_pack: row count unchanged | safety | PASS |
| financial_fact: row count unchanged | safety | PASS |
| gold_annotation: row count unchanged | safety | PASS |
| index_manifest: row count unchanged | safety | PASS |
| ingestion_job: row count unchanged | safety | PASS |
| integration_preflight_run: row count unchanged | safety | PASS |
| issuer_relationship: row count unchanged | safety | PASS |
| late_filing_notice: row count unchanged | safety | PASS |
| ref_edgar_location_code: row count unchanged | safety | PASS |
| worker_heartbeat: row count unchanged | safety | PASS |
| discovery_run.started_at: maximum unchanged | safety | PASS |
| document_chunk.created_at: maximum unchanged | safety | PASS |
| financial_fact.last_seen_at: maximum unchanged | safety | PASS |
| ingestion_job.created_at: maximum unchanged | safety | PASS |
| issuer_relationship.recorded_at: maximum unchanged | safety | PASS |
| late_filing_notice.assessed_at: maximum unchanged | safety | PASS |
| worker_heartbeat.last_beat_at: maximum unchanged | safety | PASS |
| every eligible issuer has a successful check newer than the pre-snapshot | refresh | FAIL |

## Table row counts

| Table | Class | Before | After | Delta |
|---|---|---:|---:|---:|
| answer_evidence | ambient | 1796 | 1961 | +165 |
| availability_run | declared | 138 | 138 | +0 |
| calculation_input | ambient | 248 | 249 | +1 |
| calculation_result | ambient | 178 | 179 | +1 |
| chat_session | ambient | 206 | 234 | +28 |
| filing | declared | 27981 | 27981 | +0 |
| filing_header_filer | declared | 215 | 215 | +0 |
| filing_issuer | declared | 28192 | 28192 | +0 |
| ingestion_event | declared | 2624 | 2624 | +0 |
| issuer | declared | 1355 | 1355 | +0 |
| issuer_alias | declared | 2043 | 2043 | +0 |
| issuer_eligibility_decision | declared | 1527 | 1527 | +0 |
| issuer_sic_observation | declared | 1355 | 1355 | +0 |
| issuer_ticker_observation | declared | 193 | 193 | +0 |
| model_usage_ledger | ambient | 0 | 0 | +0 |
| query_run | ambient | 292 | 323 | +31 |
| query_step | ambient | 2086 | 2288 | +202 |
| sec_request_log | declared | 598 | 598 | +0 |
| source_artifact | declared | 2281 | 2281 | +0 |
| storage_location | declared | 2281 | 2281 | +0 |

Unchanged must-not-change tables (25): chunk_index_entry, chunker_config, corpus_document, corpus_manifest, dense_unit, dense_unit_plan, discovery_run, document_chunk, document_section, evaluation_audit_log, evaluation_binding, evaluation_case, evaluation_freeze, evaluation_result, evaluation_run, evidence_pack, financial_fact, gold_annotation, index_manifest, ingestion_job, integration_preflight_run, issuer_relationship, late_filing_notice, ref_edgar_location_code, worker_heartbeat.

## Not refreshed (still on their previous check)

| CIK | Company | Last success | Latest attempt |
|---|---|---|---|
| 0000002969 | Air Products & Chemicals, Inc. | 2026-11-29 23:50:49.226383+00 | succeeded |
| 0000005981 | AMERICAN VANGUARD CORP | 2026-11-29 23:51:01.366341+00 | succeeded |
| 0000009326 | BALCHEM CORP | 2026-11-29 23:51:16.535905+00 | succeeded |
| 0000016040 | CABOT CORP | 2026-11-29 23:51:29.615634+00 | succeeded |
| 0000021076 | CLOROX CO /DE/ | 2026-11-29 23:51:42.310028+00 | succeeded |
| 0000021665 | COLGATE PALMOLIVE CO | 2026-11-29 23:51:52.237185+00 | succeeded |
| 0000029915 | DOW CHEMICAL CO /DE/ | 2026-11-29 23:52:05.838839+00 | succeeded |
| 0000030554 | EIDP, Inc. | 2026-11-29 23:52:15.715098+00 | succeeded |
| 0000031462 | ECOLAB INC. | 2026-11-29 23:52:28.209306+00 | succeeded |
| 0000037785 | FMC CORP | 2026-11-29 23:52:42.143337+00 | succeeded |
| 0000039368 | FULLER H B CO | 2026-11-29 23:52:53.614527+00 | succeeded |
| 0000041719 | Magnera Corp | 2026-11-29 23:53:08.526092+00 | succeeded |
| 0000046250 | HAWKINS INC | 2026-11-29 23:53:18.842966+00 | succeeded |
| 0000051253 | INTERNATIONAL FLAVORS & FRAGRANCES INC | 2026-11-29 23:53:29.738745+00 | succeeded |
| 0000059255 | VALHI INC /DE/ | 2026-11-29 23:53:40.339259+00 | succeeded |
| 0000060714 | LSB INDUSTRIES, INC. | 2026-11-29 23:53:56.339+00 | succeeded |
| 0000074303 | OLIN Corp | 2026-11-29 23:54:09.916028+00 | succeeded |
| 0000076267 | PARK AEROSPACE CORP | 2026-11-29 23:54:21.038395+00 | succeeded |
| 0000079879 | PPG INDUSTRIES INC | 2026-11-29 23:54:32.434986+00 | succeeded |
| 0000080424 | PROCTER & GAMBLE Co | 2026-11-29 23:54:45.235795+00 | succeeded |
| 0000081362 | QUAKER CHEMICAL CORP | 2026-11-29 23:54:57.26447+00 | succeeded |
| 0000084748 | ROGERS CORP | 2026-11-29 23:55:17.616255+00 | succeeded |
| 0000089800 | SHERWIN WILLIAMS CO | 2026-11-29 23:55:38.88651+00 | succeeded |
| 0000094049 | STEPAN CO | 2026-11-29 23:55:56.331736+00 | succeeded |
| 0000095953 | ASCENT INDUSTRIES CO. | 2026-11-29 23:56:08.653005+00 | succeeded |
| 0000100726 | UNIFI INC | 2026-11-29 23:56:20.238008+00 | succeeded |
| 0000100790 | UNION CARBIDE CORP /NEW/ | 2026-11-29 23:56:35.309337+00 | succeeded |
| 0000101295 | UNITED GUARDIAN INC | 2026-11-29 23:56:47.656904+00 | succeeded |
| 0000105132 | WD 40 CO | 2026-11-29 23:56:55.838052+00 | succeeded |
| 0000110621 | RPM INTERNATIONAL INC/DE/ | 2026-11-29 23:57:07.920874+00 | succeeded |
| 0000310142 | SENSIENT TECHNOLOGIES CORP | 2026-11-29 23:57:22.049941+00 | succeeded |
| 0000313927 | CHURCH & DWIGHT CO INC /DE/ | 2026-11-29 23:57:33.518142+00 | succeeded |
| 0000717605 | HEXCEL CORP /DE/ | 2026-11-29 23:57:49.236971+00 | succeeded |
| 0000738214 | AEMETIS, INC | 2026-11-29 23:58:03.718887+00 | succeeded |
| 0000744187 | REX AMERICAN RESOURCES Corp | 2026-11-29 23:58:16.367802+00 | succeeded |
| 0000778164 | Alto Ingredients, Inc. | 2026-11-29 23:58:26.815914+00 | succeeded |
| 0000822663 | INTERPARFUMS INC | 2026-11-29 23:58:38.441569+00 | succeeded |
| 0000825542 | SCOTTS MIRACLE-GRO CO | 2026-11-29 23:58:52.532925+00 | succeeded |
| 0000844965 | TETRA TECHNOLOGIES INC | 2026-11-29 23:59:07.811046+00 | succeeded |
| 0000857949 | Enlightify Inc. | 2026-11-29 23:59:19.317599+00 | succeeded |
| 0000875582 | NORTHERN TECHNOLOGIES INTERNATIONAL CORP | 2026-11-29 23:59:26.132931+00 | succeeded |
| 0000880242 | BIOLARGO, INC. | 2026-11-29 23:59:36.530527+00 | succeeded |
| 0000883107 | SOLESENCE, INC. | 2026-11-29 23:59:49.039287+00 | succeeded |
| 0000885462 | GULF RESOURCES, INC. | 2026-11-29 23:59:59.940461+00 | succeeded |
| 0000891014 | MINERALS TECHNOLOGIES INC | 2026-11-30 00:00:17.719393+00 | succeeded |
| 0000894556 | CitroTech Inc. | 2026-11-30 00:00:37.875298+00 | succeeded |
| 0000915389 | EASTMAN CHEMICAL CO | 2026-11-30 00:00:49.946691+00 | succeeded |
| 0000915913 | ALBEMARLE CORP | 2026-11-30 00:01:01.23995+00 | succeeded |
| 0000925528 | HUDSON TECHNOLOGIES INC /NY | 2026-11-30 00:01:13.629266+00 | succeeded |
| 0000928054 | FLOTEK INDUSTRIES INC/CN/ | 2026-11-30 00:01:25.048872+00 | succeeded |
| 0001000623 | Mativ Holdings, Inc. | 2026-11-30 00:01:38.523299+00 | succeeded |
| 0001001250 | ESTEE LAUDER COMPANIES INC | 2026-11-30 00:01:53.21519+00 | succeeded |
| 0001006028 | PURE BIOSCIENCE, INC. | 2026-11-30 00:02:08.93408+00 | succeeded |
| 0001024305 | COTY INC. | 2026-11-30 00:20:27.715121+00 | succeeded |
| 0001026655 | CORE MOLDING TECHNOLOGIES INC | 2026-11-30 00:02:32.243621+00 | succeeded |
| 0001054905 | INNOSPEC INC. | 2026-11-30 00:02:43.839537+00 | succeeded |
| 0001069394 | FLEXIBLE SOLUTIONS INTERNATIONAL INC | 2026-11-30 00:02:59.434508+00 | succeeded |
| 0001089748 | HUNTSMAN INTERNATIONAL LLC | 2026-11-30 00:03:12.918012+00 | succeeded |
| 0001096056 | LUXFER HOLDINGS PLC | 2026-11-30 00:03:23.013791+00 | succeeded |
| 0001096752 | EDGEWELL PERSONAL CARE Co | 2026-11-30 00:03:36.139501+00 | succeeded |
| 0001101302 | ENTEGRIS INC | 2026-11-30 00:03:48.411018+00 | succeeded |
| 0001122976 | AVIENT CORP | 2026-11-30 00:20:41.739722+00 | succeeded |
| 0001145986 | ASPEN AEROGELS INC | 2026-11-30 00:04:15.562082+00 | succeeded |
| 0001227654 | COMPASS MINERALS INTERNATIONAL INC | 2026-11-30 00:04:30.054535+00 | succeeded |
| 0001257640 | KRONOS WORLDWIDE INC | 2026-11-30 00:20:56.152137+00 | succeeded |
| 0001262823 | WESTLAKE CORP | 2026-11-30 00:04:55.245303+00 | succeeded |
| 0001282637 | NEWMARKET CORP | 2026-11-30 00:05:05.824292+00 | succeeded |
| 0001285785 | MOSAIC CO | 2026-11-30 00:21:09.949776+00 | succeeded |
| 0001306830 | Celanese Corp | 2026-11-30 00:05:32.830608+00 | succeeded |
| 0001307954 | Huntsman CORP | 2026-11-30 00:05:45.527182+00 | succeeded |
| 0001309402 | Green Plains Inc. | 2026-11-30 00:05:59.536489+00 | succeeded |
| 0001315257 | Koppers Holdings Inc. | 2026-11-30 00:06:16.73781+00 | succeeded |
| 0001324404 | CF Industries Holdings, Inc. | 2026-11-30 00:06:29.042413+00 | succeeded |
| 0001337298 | FutureFuel Corp. | 2026-11-30 00:06:42.864783+00 | succeeded |
| 0001371451 | HIGHWATER ETHANOL LLC | 2026-11-30 00:21:24.935353+00 | succeeded |
| 0001392380 | Gevo, Inc. | 2026-11-30 00:07:04.540552+00 | succeeded |
| 0001421461 | Intrepid Potash, Inc. | 2026-11-30 00:07:17.862923+00 | succeeded |
| 0001425292 | CVR PARTNERS, LP | 2026-11-30 00:07:34.260393+00 | succeeded |
| 0001489393 | LyondellBasell Industries N.V. | 2026-11-30 00:07:45.640947+00 | succeeded |
| 0001504678 | Loop Industries, Inc. | 2026-11-30 00:07:57.537925+00 | succeeded |
| 0001515156 | Arq, Inc. | 2026-11-30 00:21:34.162835+00 | succeeded |
| 0001519061 | Trinseo PLC | 2026-11-30 00:08:19.642705+00 | succeeded |
| 0001530804 | Tronox Holdings plc | 2026-11-30 00:08:36.32074+00 | succeeded |
| 0001575858 | Purebase Corp | 2026-11-30 00:08:50.529087+00 | succeeded |
| 0001590714 | Element Solutions Inc | 2026-11-30 00:21:45.627551+00 | succeeded |
| 0001597672 | RAYONIER ADVANCED MATERIALS INC. | 2026-11-30 00:09:10.909337+00 | succeeded |
| 0001600033 | e.l.f. Beauty, Inc. | 2026-11-30 00:09:23.16226+00 | succeeded |
| 0001604665 | Westlake Chemical Partners LP | 2026-11-30 00:09:32.041237+00 | succeeded |
| 0001609804 | Orion S.A. | 2026-11-30 00:21:56.159762+00 | succeeded |
| 0001616862 | Axalta Coating Systems Ltd. | 2026-11-30 00:09:52.542841+00 | succeeded |
| 0001624794 | CSW INDUSTRIALS, INC. | 2026-11-30 00:10:05.34756+00 | succeeded |
| 0001627223 | Chemours Co | 2026-11-30 00:10:17.715949+00 | succeeded |
| 0001653477 | Ingevity Corp | 2026-11-30 00:10:34.232281+00 | succeeded |
| 0001666700 | DuPont de Nemours, Inc. | 2026-11-30 00:10:48.140203+00 | succeeded |
| 0001673985 | AdvanSix Inc. | 2026-11-30 00:10:56.549392+00 | succeeded |
| 0001674862 | ASHLAND INC. | 2026-11-30 00:11:06.524297+00 | succeeded |
| 0001680378 | SenesTech, Inc. | 2026-11-30 00:11:28.137966+00 | succeeded |
| 0001707925 | LINDE PLC | 2026-11-30 00:11:36.624551+00 | succeeded |
| 0001708035 | Ecovyst Inc. | 2026-11-30 00:11:48.613892+00 | succeeded |
| 0001751788 | DOW INC. | 2026-11-30 00:12:00.335611+00 | succeeded |
| 0001755672 | Corteva, Inc. | 2026-11-30 00:12:10.454294+00 | succeeded |
| 0001830033 | PureCycle Technologies, Inc. | 2026-11-30 00:22:06.12299+00 | succeeded |
| 0001842939 | Longevity Health Holdings, Inc. | 2026-11-30 00:12:41.950288+00 | succeeded |
| 0001880319 | Perimeter Group Inc. | 2026-11-30 00:22:14.35455+00 | succeeded |
| 0001921865 | ASP Isotopes Inc. | 2026-11-30 00:13:00.039999+00 | succeeded |
| 0002013745 | Calumet, Inc. /DE | 2026-11-30 00:22:20.265914+00 | succeeded |
| 0002058873 | Qnity Electronics, Inc. | 2026-11-30 00:13:23.041473+00 | succeeded |
| 0002064953 | Solstice Advanced Materials Inc. | 2026-11-30 00:13:29.509337+00 | succeeded |
