# Availability-only refresh: before/after evidence

* **Safety verdict:** FAIL (unexpected writes: financial_fact unchanged (count, value digest, max last_seen_at: no Company Facts projection), ingestion_job unchanged (no job enqueued, leased or run), ingestion_job: row count unchanged, financial_fact.last_seen_at: maximum unchanged, ingestion_job.created_at: maximum unchanged)
* **Refresh verdict:** PARTIAL -- 1 of 106 eligible issuers have a successful check newer than the pre-snapshot
* **Overdue after the refresh (last success older than 48 h):** 0
* **Window:** 2026-12-04 11:21:56.252528 -> 2026-12-04 11:59:21.233292 UTC

## Checks

| Check | Kind | Result |
|---|---|---|
| schema version unchanged (no migration) | safety | PASS |
| financial_fact unchanged (count, value digest, max last_seen_at: no Company Facts projection) | safety | FAIL |
| ingestion_job unchanged (no job enqueued, leased or run) | safety | FAIL |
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
| ingestion_job: row count unchanged | safety | FAIL |
| integration_preflight_run: row count unchanged | safety | PASS |
| issuer_relationship: row count unchanged | safety | PASS |
| late_filing_notice: row count unchanged | safety | PASS |
| ref_edgar_location_code: row count unchanged | safety | PASS |
| worker_heartbeat: row count unchanged | safety | PASS |
| discovery_run.started_at: maximum unchanged | safety | PASS |
| document_chunk.created_at: maximum unchanged | safety | PASS |
| financial_fact.last_seen_at: maximum unchanged | safety | FAIL |
| ingestion_job.created_at: maximum unchanged | safety | FAIL |
| issuer_relationship.recorded_at: maximum unchanged | safety | PASS |
| late_filing_notice.assessed_at: maximum unchanged | safety | PASS |
| worker_heartbeat.last_beat_at: maximum unchanged | safety | PASS |
| every eligible issuer has a successful check newer than the pre-snapshot | refresh | FAIL |

## Table row counts

| Table | Class | Before | After | Delta |
|---|---|---:|---:|---:|
| answer_evidence | ambient | 2016 | 2120 | +104 |
| availability_run | declared | 270 | 271 | +1 |
| calculation_input | ambient | 251 | 251 | +0 |
| calculation_result | ambient | 180 | 180 | +0 |
| chat_session | ambient | 239 | 244 | +5 |
| filing | declared | 27999 | 27999 | +0 |
| filing_header_filer | declared | 215 | 215 | +0 |
| filing_issuer | declared | 28210 | 28210 | +0 |
| ingestion_event | declared | 3148 | 3152 | +4 |
| ingestion_job | must_not_change | 5 | 6 | +1 |
| issuer | declared | 1355 | 1355 | +0 |
| issuer_alias | declared | 2043 | 2043 | +0 |
| issuer_eligibility_decision | declared | 1527 | 1527 | +0 |
| issuer_sic_observation | declared | 1355 | 1355 | +0 |
| issuer_ticker_observation | declared | 193 | 193 | +0 |
| model_usage_ledger | ambient | 0 | 0 | +0 |
| query_run | ambient | 332 | 339 | +7 |
| query_step | ambient | 2353 | 2396 | +43 |
| sec_request_log | declared | 864 | 866 | +2 |
| source_artifact | declared | 2364 | 2364 | +0 |
| storage_location | declared | 2364 | 2364 | +0 |

Unchanged must-not-change tables (24): chunk_index_entry, chunker_config, corpus_document, corpus_manifest, dense_unit, dense_unit_plan, discovery_run, document_chunk, document_section, evaluation_audit_log, evaluation_binding, evaluation_case, evaluation_freeze, evaluation_result, evaluation_run, evidence_pack, financial_fact, gold_annotation, index_manifest, integration_preflight_run, issuer_relationship, late_filing_notice, ref_edgar_location_code, worker_heartbeat.

## Not refreshed (still on their previous check)

| CIK | Company | Last success | Latest attempt |
|---|---|---|---|
| 0000005981 | AMERICAN VANGUARD CORP | 2026-12-04 08:45:55.054637+00 | succeeded |
| 0000009326 | BALCHEM CORP | 2026-12-04 08:47:02.418389+00 | succeeded |
| 0000016040 | CABOT CORP | 2026-12-04 08:48:06.980772+00 | succeeded |
| 0000021076 | CLOROX CO /DE/ | 2026-12-04 08:49:12.935427+00 | succeeded |
| 0000021665 | COLGATE PALMOLIVE CO | 2026-12-04 08:50:20.312282+00 | succeeded |
| 0000029915 | DOW CHEMICAL CO /DE/ | 2026-12-04 08:51:25.890706+00 | succeeded |
| 0000030554 | EIDP, Inc. | 2026-12-04 08:52:34.268217+00 | succeeded |
| 0000031462 | ECOLAB INC. | 2026-12-04 08:53:41.741278+00 | succeeded |
| 0000037785 | FMC CORP | 2026-12-04 08:54:49.359539+00 | succeeded |
| 0000039368 | FULLER H B CO | 2026-12-04 08:55:54.596759+00 | succeeded |
| 0000046250 | HAWKINS INC | 2026-12-04 08:57:00.1381+00 | succeeded |
| 0000051253 | INTERNATIONAL FLAVORS & FRAGRANCES INC | 2026-12-04 08:58:06.075331+00 | succeeded |
| 0000059255 | VALHI INC /DE/ | 2026-12-04 08:59:12.591979+00 | succeeded |
| 0000060714 | LSB INDUSTRIES, INC. | 2026-12-04 09:00:18.228214+00 | succeeded |
| 0000074303 | OLIN Corp | 2026-12-04 09:01:24.545607+00 | succeeded |
| 0000076267 | PARK AEROSPACE CORP | 2026-12-04 09:02:30.66875+00 | succeeded |
| 0000079879 | PPG INDUSTRIES INC | 2026-12-04 09:03:35.481311+00 | succeeded |
| 0000080424 | PROCTER & GAMBLE Co | 2026-12-04 09:04:42.806331+00 | succeeded |
| 0000081362 | QUAKER CHEMICAL CORP | 2026-12-04 09:05:50.568341+00 | succeeded |
| 0000084748 | ROGERS CORP | 2026-12-04 09:07:03.007908+00 | succeeded |
| 0000089800 | SHERWIN WILLIAMS CO | 2026-12-04 09:08:14.405266+00 | succeeded |
| 0000094049 | STEPAN CO | 2026-12-04 09:10:53.161527+00 | succeeded |
| 0000095953 | ASCENT INDUSTRIES CO. | 2026-12-04 09:12:08.181021+00 | succeeded |
| 0000100726 | UNIFI INC | 2026-12-04 09:13:20.090206+00 | succeeded |
| 0000100790 | UNION CARBIDE CORP /NEW/ | 2026-12-04 09:14:34.264677+00 | succeeded |
| 0000101295 | UNITED GUARDIAN INC | 2026-12-04 09:15:50.27771+00 | succeeded |
| 0000105132 | WD 40 CO | 2026-12-04 09:17:05.475165+00 | succeeded |
| 0000110621 | RPM INTERNATIONAL INC/DE/ | 2026-12-04 09:18:17.366021+00 | succeeded |
| 0000310142 | SENSIENT TECHNOLOGIES CORP | 2026-12-04 09:19:30.614522+00 | succeeded |
| 0000313927 | CHURCH & DWIGHT CO INC /DE/ | 2026-12-04 09:20:44.722316+00 | succeeded |
| 0000717605 | HEXCEL CORP /DE/ | 2026-12-04 09:21:57.750197+00 | succeeded |
| 0000738214 | AEMETIS, INC | 2026-12-04 09:23:14.756865+00 | succeeded |
| 0000744187 | REX AMERICAN RESOURCES Corp | 2026-12-04 09:24:29.192313+00 | succeeded |
| 0000778164 | Alto Ingredients, Inc. | 2026-12-04 09:27:16.969975+00 | succeeded |
| 0000822663 | INTERPARFUMS INC | 2026-12-04 09:28:31.73272+00 | succeeded |
| 0000825542 | SCOTTS MIRACLE-GRO CO | 2026-12-04 09:29:45.53095+00 | succeeded |
| 0000844965 | TETRA TECHNOLOGIES INC | 2026-12-04 09:30:54.009171+00 | succeeded |
| 0000857949 | Enlightify Inc. | 2026-12-04 09:32:09.701468+00 | succeeded |
| 0000875582 | NORTHERN TECHNOLOGIES INTERNATIONAL CORP | 2026-12-04 09:32:58.623505+00 | succeeded |
| 0000880242 | BIOLARGO, INC. | 2026-12-04 09:35:52.866958+00 | succeeded |
| 0000883107 | SOLESENCE, INC. | 2026-12-04 09:38:41.401186+00 | succeeded |
| 0000885462 | GULF RESOURCES, INC. | 2026-12-04 09:41:35.124394+00 | succeeded |
| 0000891014 | MINERALS TECHNOLOGIES INC | 2026-12-04 09:42:51.780348+00 | succeeded |
| 0000894556 | CitroTech Inc. | 2026-12-04 09:45:29.6316+00 | succeeded |
| 0000915389 | EASTMAN CHEMICAL CO | 2026-12-04 09:46:39.106633+00 | succeeded |
| 0000915913 | ALBEMARLE CORP | 2026-12-04 09:47:51.654771+00 | succeeded |
| 0000925528 | HUDSON TECHNOLOGIES INC /NY | 2026-12-04 09:49:04.204357+00 | succeeded |
| 0000928054 | FLOTEK INDUSTRIES INC/CN/ | 2026-12-04 09:50:19.509874+00 | succeeded |
| 0001000623 | Mativ Holdings, Inc. | 2026-12-04 09:51:36.219821+00 | succeeded |
| 0001001250 | ESTEE LAUDER COMPANIES INC | 2026-12-04 09:54:17.253145+00 | succeeded |
| 0001006028 | PURE BIOSCIENCE, INC. | 2026-12-04 09:55:31.751609+00 | succeeded |
| 0001024305 | COTY INC. | 2026-12-04 09:56:43.530736+00 | succeeded |
| 0001026655 | CORE MOLDING TECHNOLOGIES INC | 2026-12-04 09:57:57.908708+00 | succeeded |
| 0001054905 | INNOSPEC INC. | 2026-12-04 09:59:11.16733+00 | succeeded |
| 0001069394 | FLEXIBLE SOLUTIONS INTERNATIONAL INC | 2026-12-04 10:00:24.41571+00 | succeeded |
| 0001089748 | HUNTSMAN INTERNATIONAL LLC | 2026-12-04 10:01:37.215315+00 | succeeded |
| 0001096752 | EDGEWELL PERSONAL CARE Co | 2026-12-04 10:04:01.872353+00 | succeeded |
| 0001101302 | ENTEGRIS INC | 2026-12-04 10:06:49.404797+00 | succeeded |
| 0001122976 | AVIENT CORP | 2026-12-04 10:07:57.547556+00 | succeeded |
| 0001145986 | ASPEN AEROGELS INC | 2026-12-04 10:09:08.535682+00 | succeeded |
| 0001227654 | COMPASS MINERALS INTERNATIONAL INC | 2026-12-04 10:10:21.545783+00 | succeeded |
| 0001257640 | KRONOS WORLDWIDE INC | 2026-12-04 10:11:31.766946+00 | succeeded |
| 0001262823 | WESTLAKE CORP | 2026-12-04 10:12:44.390472+00 | succeeded |
| 0001282637 | NEWMARKET CORP | 2026-12-04 10:13:56.154294+00 | succeeded |
| 0001285785 | MOSAIC CO | 2026-12-04 10:15:08.842323+00 | succeeded |
| 0001306830 | Celanese Corp | 2026-12-04 10:16:18.72136+00 | succeeded |
| 0001307954 | Huntsman CORP | 2026-12-04 10:17:31.215902+00 | succeeded |
| 0001309402 | Green Plains Inc. | 2026-12-04 10:18:48.074872+00 | succeeded |
| 0001315257 | Koppers Holdings Inc. | 2026-12-04 10:21:24.603186+00 | succeeded |
| 0001324404 | CF Industries Holdings, Inc. | 2026-12-04 10:22:36.295759+00 | succeeded |
| 0001337298 | FutureFuel Corp. | 2026-12-04 10:23:52.654724+00 | succeeded |
| 0001371451 | HIGHWATER ETHANOL LLC | 2026-12-04 10:25:03.505281+00 | succeeded |
| 0001392380 | Gevo, Inc. | 2026-12-04 10:26:17.696645+00 | succeeded |
| 0001421461 | Intrepid Potash, Inc. | 2026-12-04 10:27:31.609033+00 | succeeded |
| 0001425292 | CVR PARTNERS, LP | 2026-12-04 10:28:43.70621+00 | succeeded |
| 0001489393 | LyondellBasell Industries N.V. | 2026-12-04 10:29:55.230604+00 | succeeded |
| 0001504678 | Loop Industries, Inc. | 2026-12-04 10:31:09.194727+00 | succeeded |
| 0001515156 | Arq, Inc. | 2026-12-04 10:33:55.240282+00 | succeeded |
| 0001519061 | Trinseo PLC | 2026-12-04 10:35:11.510877+00 | succeeded |
| 0001530804 | Tronox Holdings plc | 2026-12-04 10:36:29.005739+00 | succeeded |
| 0001575858 | Purebase Corp | 2026-12-04 10:37:42.976846+00 | succeeded |
| 0001590714 | Element Solutions Inc | 2026-12-04 10:38:54.239399+00 | succeeded |
| 0001597672 | RAYONIER ADVANCED MATERIALS INC. | 2026-12-04 10:40:16.898722+00 | succeeded |
| 0001600033 | e.l.f. Beauty, Inc. | 2026-12-04 10:42:44.216722+00 | succeeded |
| 0001604665 | Westlake Chemical Partners LP | 2026-12-04 10:43:58.823576+00 | succeeded |
| 0001609804 | Orion S.A. | 2026-12-04 10:45:10.828749+00 | succeeded |
| 0001616862 | Axalta Coating Systems Ltd. | 2026-12-04 10:47:12.783434+00 | succeeded |
| 0001624794 | CSW INDUSTRIALS, INC. | 2026-12-04 10:48:27.7837+00 | succeeded |
| 0001627223 | Chemours Co | 2026-12-04 10:49:39.689789+00 | succeeded |
| 0001653477 | Ingevity Corp | 2026-12-04 10:50:59.248495+00 | succeeded |
| 0001666700 | DuPont de Nemours, Inc. | 2026-12-04 10:52:11.342983+00 | succeeded |
| 0001673985 | AdvanSix Inc. | 2026-12-04 10:53:24.11689+00 | succeeded |
| 0001674862 | ASHLAND INC. | 2026-12-04 10:54:36.168263+00 | succeeded |
| 0001680378 | SenesTech, Inc. | 2026-12-04 10:56:47.797627+00 | succeeded |
| 0001707925 | LINDE PLC | 2026-12-04 10:57:59.057271+00 | succeeded |
| 0001708035 | Ecovyst Inc. | 2026-12-04 11:00:02.788855+00 | succeeded |
| 0001751788 | DOW INC. | 2026-12-04 11:01:17.794582+00 | succeeded |
| 0001755672 | Corteva, Inc. | 2026-12-04 11:02:30.951162+00 | succeeded |
| 0001830033 | PureCycle Technologies, Inc. | 2026-12-04 11:03:43.610407+00 | succeeded |
| 0001842939 | Longevity Health Holdings, Inc. | 2026-12-04 11:04:55.008448+00 | succeeded |
| 0001880319 | Perimeter Group Inc. | 2026-12-04 11:06:03.456375+00 | succeeded |
| 0001921865 | ASP Isotopes Inc. | 2026-12-04 11:07:14.576725+00 | succeeded |
| 0002013745 | Calumet, Inc. /DE | 2026-12-04 11:08:55.132275+00 | succeeded |
| 0002058873 | Qnity Electronics, Inc. | 2026-12-04 11:10:04.512184+00 | succeeded |
| 0002064953 | Solstice Advanced Materials Inc. | 2026-12-04 11:11:14.426815+00 | succeeded |
