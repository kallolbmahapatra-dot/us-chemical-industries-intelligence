// CII browser journey (demo / synthetic fixtures), 2026-11-26.
// The Streamlit UI in live mode (127.0.0.1:8501) against tools/dev_synthetic_backend.py (127.0.0.1:8000).
// Usage: node journey.js <output-dir> [base-url]      (env STOP_AFTER=<step id> stops early, for development)
// Writes PNG screenshots and <output-dir>/journey-result.json; prints the JSON summary.
const { chromium } = require('playwright');
const fs = require('fs');

const out = process.argv[2];
const base = (process.argv[3] || 'http://127.0.0.1:8501').replace(/\/$/, '');
const STOP_AFTER = process.env.STOP_AFTER || '';
const W = 1440, H = 900, MAX_SHOT_H = 4200;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const result = {
  date: '2026-11-26',
  base_url: base,
  viewport: { width: W, height: H, deviceScaleFactor: 1 },
  playwright: require('playwright/package.json').version,
  browser: null,
  steps: [],
  console_errors: [],
  console_warnings: [],
  page_errors: [],
  hosts_contacted: [],
  outbound_links_rendered: [],
};

(async () => {
  const browser = await chromium.launch();
  result.browser = `Chromium ${browser.version()}`;
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  let stepId = 'setup';
  const hosts = new Set();
  page.on('console', (m) => {
    const entry = `[${stepId}] ${m.text().slice(0, 300)}`;
    if (m.type() === 'error') result.console_errors.push(entry);
    else if (m.type() === 'warning') result.console_warnings.push(entry);
  });
  page.on('pageerror', (e) => result.page_errors.push(`[${stepId}] ${String(e).slice(0, 300)}`));
  page.on('request', (r) => { try { hosts.add(new URL(r.url()).host); } catch (_) { /* data: urls */ } });

  const mainText = async () => (await page.locator('[data-testid="stMain"]').innerText()).replace(/[ \t]+/g, ' ');
  const sidebarText = async () => (await page.locator('[data-testid="stSidebar"]').innerText()).replace(/\s+/g, ' ');
  const waitText = async (re, timeout = 30000) => {
    await page.waitForFunction(
      ([src, flags]) => new RegExp(src, flags).test(document.querySelector('[data-testid="stMain"]')?.innerText || ''),
      [re.source, re.flags], { timeout, polling: 250 });
  };
  // Streamlit shows a status widget while a script run is in progress; wait for it to go away, then settle.
  const settle = async (ms = 1500) => {
    await sleep(400);
    try {
      await page.waitForFunction(() => !document.querySelector('[data-testid="stStatusWidget"]'), null, { timeout: 30000, polling: 200 });
    } catch (_) { /* still running: carry on and record what is shown */ }
    await sleep(ms);
  };
  const links = async () => page.$$eval('[data-testid="stMain"] a[href]', (as) => as
    .map((a) => ({ text: (a.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 60), href: a.href }))
    .filter((l) => !l.href.startsWith('http://127.0.0.1') && !l.href.startsWith('http://localhost') && !l.href.startsWith('#')));
  const shot = async (name) => {
    await settle(1200);
    const h = await page.evaluate(() => {
      const m = document.querySelector('[data-testid="stMain"]');
      return Math.max(m ? m.scrollHeight : 0, document.documentElement.scrollHeight);
    });
    const full = Math.min(Math.max(H, h), MAX_SHOT_H);
    if (full > H) { await page.setViewportSize({ width: W, height: full }); await sleep(1500); }
    const path = `${out}/${name}.png`;
    await page.screenshot({ path });
    if (full > H) { await page.setViewportSize({ width: W, height: H }); await sleep(600); }
    return { file: `${name}.png`, captured_height: full, content_height: h, truncated: h > MAX_SHOT_H };
  };
  const nav = async (label, expect) => {
    await page.locator('[data-testid="stSidebar"]').getByRole('link', { name: label, exact: true }).first().click();
    if (expect) await waitText(expect, 45000);
    await settle(1500);
  };
  // multi=true for st.multiselect (Escape closes its dropdown); a st.selectbox closes on its own.
  const pick = async (comboName, typed, optionRe, multi = true) => {
    const box = page.getByRole('combobox', { name: comboName });
    await box.click();
    await box.fill(typed);
    const opt = page.getByRole('option', { name: optionRe }).first();
    await opt.waitFor({ timeout: 15000 });
    await opt.click();
    await sleep(500);
    if (multi) await page.keyboard.press('Escape');
    await settle(1200);
  };
  const grab = (text, re, n = 0) => { const m = text.match(re); return m ? (m[n] || m[0]).trim() : null; };

  const step = async (id, name, fn) => {
    stepId = id;
    const rec = { id, name, status: 'PASS', checks: [], observed: {}, screenshots: [], error: null };
    const check = (label, ok, detail) => { rec.checks.push({ label, ok: !!ok, ...(detail !== undefined ? { detail } : {}) }); if (!ok) rec.status = 'FAIL'; };
    const t0 = Date.now();
    try {
      await fn(rec, check);
    } catch (e) {
      rec.status = 'FAIL';
      rec.error = String(e && e.message ? e.message : e).split('\n').slice(0, 4).join(' | ');
      try { rec.screenshots.push(await shot(`${id}-failure`)); } catch (_) { /* ignore */ }
      try { rec.observed.main_text_at_failure = (await mainText()).slice(0, 1500); } catch (_) { /* ignore */ }
    }
    rec.seconds = Math.round((Date.now() - t0) / 100) / 10;
    result.steps.push(rec);
    return rec;
  };
  const stopHere = (id) => STOP_AFTER && STOP_AFTER === id;

  // ---------------------------------------------------------------------------------------------- a. landing
  await step('01', 'Landing page / research dashboard and demo notice', async (rec, check) => {
    await page.goto(base + '/', { waitUntil: 'networkidle', timeout: 60000 });
    await waitText(/Research dashboard/, 60000);
    await waitText(/System health/, 60000);
    await settle(2500);
    const t = await mainText();
    const s = await sidebarText();
    rec.observed.sidebar_mode_chip = grab(s, /Demo mode · synthetic data|Live data|Backend unreachable/);
    rec.observed.provenance_chip = grab(t, /Demo fixture · synthetic/);
    rec.observed.demo_banner = grab(t, /Demo mode\. [^\n]+/);
    rec.observed.kpis = ['DISCOVERED ISSUERS', 'RESEARCH-READY', 'PARTIAL \\(TIER B\\)', 'UNAVAILABLE \\(TIER C\\)', 'REVIEW REQUIRED']
      .map((k) => grab(t, new RegExp(`${k}\\s*\\n\\s*([^\\n]+)`, 'i'), 0)?.replace(/\s*\n\s*/g, ': '));
    rec.observed.freshness = grab(t, /Latest catalogue refresh\s*\n[^\n]+/)?.replace(/\s*\n\s*/g, ': ') + ' | ' +
      grab(t, /Latest ingestion activity\s*\n[^\n]+/)?.replace(/\s*\n\s*/g, ': ');
    rec.observed.research_activity = grab(t, /Questions\s*\n\s*\n?([^\n]+)/, 0)?.replace(/\s*\n\s*/g, ': ');
    rec.observed.health = grab(t, /System health[\s\S]*?(?=Details on the System|$)/)?.replace(/\s*\n\s*/g, ' / ').slice(0, 900);
    check('sidebar says demo mode', /Demo mode · synthetic data/.test(s));
    check('page shows the synthetic-data notice', /Synthetic demo data: invented issuers and documents, not SEC filings/.test(t));
    check('two research-ready synthetic issuers counted', /RESEARCH-READY\s*\n\s*2/i.test(t));
    check('no login / passcode asked for', !/password|sign in|log in/i.test(t));
    rec.screenshots.push(await shot('01-landing'));
  });
  if (stopHere('01')) return finish();

  // ---------------------------------------------------------------------------------------------- b. advisory
  await step('02', 'Visitor advisory (gate) and acceptance', async (rec, check) => {
    await nav('Visitor advisory', /Before your first question|Visitor advisory accepted/);
    let t = await mainText();
    rec.observed.gate_shown = /Before your first question/.test(t);
    rec.observed.read_first_banner = grab(t, /Read this first\.[^\n]+/);
    rec.observed.version_and_status_chips = [grab(t, /Version [^\n]+/), grab(t, /Draft — retention not yet verified|Final/)];
    rec.observed.processors = grab(t, /What may be processed, and by whom[\s\S]*?(?=What the service itself)/)?.replace(/\s*\n\s*/g, ' / ');
    rec.observed.retention_caption = grab(t, /Logging and retention behaviour[^\n]+/);
    check('advisory gate shown before acceptance', rec.observed.gate_shown);
    rec.screenshots.push(await shot('02-advisory'));
    const box = page.locator('[data-testid="stMain"] [data-testid="stCheckbox"]').first();
    rec.observed.acceptance_label = (await box.innerText()).trim();
    await box.locator('label').first().click();
    await sleep(800);
    const accept = page.getByRole('button', { name: /Accept and continue/ });
    check('Accept button enabled after ticking the box', await accept.isEnabled());
    await accept.click();
    await waitText(/You have accepted this version of the advisory for this session/, 30000);
    await settle(1000);
    t = await mainText();
    rec.observed.after_accept = grab(t, /You have accepted this version[^\n]+/);
    rec.observed.accepted_expander = grab(t, /Visitor advisory accepted[^\n]+/);
    check('acceptance recorded by the backend (success message shown)', !!rec.observed.after_accept);
  });
  if (stopHere('02')) return finish();

  // ---------------------------------------------------------------------------------------------- c. explorer + detail
  await step('03', 'Issuer explorer: select an eligible synthetic issuer', async (rec, check) => {
    await nav('Issuer explorer', /Companies for research/);
    await waitText(/issuers match/, 30000);
    let t = await mainText();
    rec.observed.counts_before = grab(t, /[0-9,]+ issuers match[^\n]+/);
    rec.observed.provenance = grab(t, /Demo mode\. [^\n]+/);
    await pick(/Companies for research/, 'Synthetic Polymers', /SYNTHETIC POLYMERS CORP/);
    await waitText(/1\/5 selected/, 15000);
    t = await mainText();
    rec.observed.counts_after = grab(t, /[0-9,]+ issuers match[^\n]+/);
    rec.observed.sidebar_selection = grab(await sidebarText(), /Selected companies · [\s\S]*?(?=Clear selection)/);
    check('explorer lists the synthetic issuer and the selection is 1/5', /1\/5 selected/.test(t));
    check('sidebar shows the selected issuer', /SYNTHETIC POLYMERS CORP/.test(rec.observed.sidebar_selection || ''));
    await pick(/Open issuer detail/, 'Synthetic Polymers', /SYNTHETIC POLYMERS CORP/, false);
    check('issuer chosen in "Open issuer detail" and the button is enabled', await page.getByRole('button', { name: 'Open detail', exact: true }).isEnabled());
    rec.screenshots.push(await shot('03-explorer'));
  });
  if (stopHere('03')) return finish();

  await step('04', 'Issuer detail page', async (rec, check) => {
    await page.getByRole('button', { name: 'Open detail', exact: true }).click();
    await waitText(/Eligibility/, 45000);
    await waitText(/Filing history/, 45000);
    await settle(2000);
    const t = await mainText();
    rec.observed.header = grab(t, /SYNTHETIC POLYMERS CORP[^\n]*/);
    rec.observed.cik_line = grab(t, /CIK 0009990001[^\n]*/);
    rec.observed.provenance = grab(t, /Demo mode\. [^\n]+/);
    rec.observed.chips = grab(t, /Tier [^\n]+[\s\S]{0,200}?(?=\n\n|Remove from|Add to)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.eligibility = grab(t, /Eligibility\s*\n[\s\S]*?(?=\n\s*Availability|$)/)?.replace(/\s*\n\s*/g, ' / ').slice(0, 700);
    rec.observed.company_facts = grab(t, /Company Facts: [^\n]+\n[^\n]*/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.data_quality = grab(t, /Ingestion: [^\n]+\n[^\n]*/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.source_references = grab(t, /Source references\s*\n[\s\S]*?(?=\n\s*Filing history)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.outbound_links = await links();
    result.outbound_links_rendered.push(...rec.observed.outbound_links.map((l) => ({ step: '04', ...l })));
    check('detail page shows the synthetic issuer header', /SYNTHETIC POLYMERS CORP/.test(t));
    check('detail page shows eligibility and availability panels', /Eligibility/.test(t) && /Availability/.test(t));
    check('detail page carries the demo provenance notice', /Synthetic demo data/.test(t));
    rec.screenshots.push(await shot('04-issuer-detail'));
  });
  if (stopHere('04')) return finish();

  // ---------------------------------------------------------------------------------------------- d. filings
  await step('05', 'Filings & evidence for the issuer (10-K lineage)', async (rec, check) => {
    await pick(/Inspect filing lineage/, '10-K', /^10-K · filed/, false);
    await page.getByRole('button', { name: /Open in Filings & evidence/ }).click();
    await waitText(/Original artifacts/, 45000);
    await waitText(/Processing stages/, 45000);
    await settle(2000);
    const t = await mainText();
    rec.observed.match_count = grab(t, /[0-9,]+\*?\*? ?filing\(s\) match[^\n]*/);
    rec.observed.provenance = grab(t, /Demo mode\. [^\n]+/);
    rec.observed.subheader = grab(t, /SYNTHETIC POLYMERS CORP · 10-K · filed [^\n]+/);
    rec.observed.chips = grab(t, /Processing: [^\n]+[\s\S]{0,120}?(?=\n\s*Accession)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.identity = grab(t, /Accession\s*\n[\s\S]*?(?=\n\s*Original artifacts|Open on SEC|Filing index|No verified SEC)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.no_sec_url_caption = grab(t, /No verified SEC URL is available[^\n]+/);
    rec.observed.stages = grab(t, /Processing stages\s*\n[\s\S]*?(?=\n\s*XBRL)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.xbrl = grab(t, /XBRL\s*\n[^\n]+\n[^\n]+/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.outbound_links = await links();
    result.outbound_links_rendered.push(...rec.observed.outbound_links.map((l) => ({ step: '05', ...l })));
    const sec = rec.observed.outbound_links.filter((l) => /sec\.gov/.test(l.href));
    rec.observed.sec_links_present = sec.length > 0;
    check('filing lineage rendered (artifacts, SHA-256 caption, stages)', /SHA-256/.test(t) && /Processing stages/.test(t));
    check('filing page carries the demo provenance notice', /Synthetic demo data/.test(t));
    rec.screenshots.push(await shot('05-filings'));
  });
  if (stopHere('05')) return finish();

  // ---------------------------------------------------------------------------------------------- e. research
  const waitAnswer = async (timeout) => {
    await waitText(/citation\(s\)\. Open one|This answer cites no filings|Not enough evidence|Declined\.|The run failed|Rate limit|Could not complete|Taking too long|Advisory required/, timeout);
    await settle(2500);
  };
  // Answer fields come from the newest assistant chat message; the evidence panel shows the newest answer by default.
  const readAnswer = async () => {
    const t = await mainText();
    const msgs = page.locator('[data-testid="stChatMessage"]');
    const a = (await msgs.count()) ? (await msgs.last().innerText()).replace(/[ \t]+/g, ' ') : '';
    const o = {};
    o.status_label = grab(a, /(Done|The run failed|Rate limited|Advisory required|Taking too long|Could not complete)\n/, 1);
    o.outcome_chip = grab(a, /\n\s*(Answered|Partial answer|Partially answered|Not enough evidence|Declined|Refused|Abstained)\s*\n/, 1);
    o.evidence_classes = grab(a, /Evidence classes in this answer: [^\n]+/);
    o.answer_blocks = (a.match(/(FILING FACT|CALCULATED|INTERPRETATION|MISSING EVIDENCE|CONTRADICTION|UNVERIFIED)[^\n]*\n[^\n]+/g) || []).map((b) => b.replace(/\s*\n\s*/g, ' | '));
    o.citation_markers = [...new Set((a.match(/\bE[0-9]{1,3}\b/g) || []))];
    o.abstention = grab(a, /(Not enough evidence|Declined)\.[^\n]+/);
    o.answer_banners = (a.match(/\n(Stale Availability|Weak Support|Low Coverage|Critic[^.\n]*|[A-Z][a-z]+ [A-Z][a-z]+)\. [^\n]+/g) || []).map((x) => x.trim());
    o.disclaimer_trace = grab(a, /[^\n]*· Run [^\n]+/);
    o.evidence_panel = grab(t, /Evidence & sources\s*\n[\s\S]*?(?=\n\s*Clear conversation|$)/)?.replace(/\s*\n\s*/g, ' | ').slice(0, 1600);
    o.sec_link_caption = grab(t, /SEC link unavailable[^\n]+/);
    o.rate_caption = grab(t, /Questions left in this window: [^\n]+/);
    o.outbound_links = await links();
    return o;
  };
  await step('06', 'Research workspace: cited answer and evidence panel', async (rec, check) => {
    await nav('Research workspace', /Research scope/);
    await waitText(/Suggested questions/, 30000);
    let t = await mainText();
    rec.observed.scope_chips = grab(t, /Selected companies only[\s\S]*?cap [0-9]+\./)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.advisory_state = grab(t, /Visitor advisory accepted[^\n]+/);
    rec.observed.suggested_questions = grab(t, /Suggested questions\s*\n[\s\S]*?(?=\n\s*Limits:|\n\s*Ask about)/)?.replace(/lightbulb\s*/g, '').replace(/\s*\n\s*/g, ' | ');
    rec.observed.limits_caption = grab(t, /Limits: [^\n]+/);
    check('advisory already accepted for this session', !!rec.observed.advisory_state);
    // Q1: a suggested question (raw materials are covered by the synthetic filings, per LOCAL_DEVELOPMENT.md).
    const q1 = 'How do the selected companies describe feedstock and raw-material cost exposure?';
    rec.observed.question_1 = q1;
    await page.getByRole('button', { name: q1 }).click();
    await waitAnswer(90000);
    const a1 = await readAnswer();
    rec.observed.answer_1 = a1;
    t = await mainText();
    result.outbound_links_rendered.push(...a1.outbound_links.map((l) => ({ step: '06', ...l })));
    check('Q1: run completed (status "Done")', a1.status_label === 'Done', a1.status_label);
    check('Q1: answer rendered with at least one citation marker', a1.citation_markers.length > 0, a1.citation_markers);
    check('Q1: evidence panel lists citations', /citation\(s\)\. Open one to read the quoted excerpt/.test(t));
    check('Q1: first citation shows a verified excerpt', /Excerpt verified/.test(t));
    rec.screenshots.push(await shot('06-research-answer'));
    // Q2: the question LOCAL_DEVELOPMENT.md documents as answerable, after the 1-question-per-minute window.
    await sleep(65000);
    const q2 = 'What environmental permits and emissions monitoring do the selected companies describe?';
    rec.observed.question_2 = q2;
    const composer = page.getByPlaceholder(/Ask about risks/);
    await composer.click();
    await composer.fill(q2);
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.querySelectorAll('[data-testid="stChatMessage"]').length >= 4, null, { timeout: 30000 });
    await waitText(/Show evidence for|run failed|Rate limit|Could not complete|Taking too long/, 90000);
    await settle(3000);
    const a2 = await readAnswer();
    rec.observed.answer_2 = a2;
    t = await mainText();
    result.outbound_links_rendered.push(...a2.outbound_links.map((l) => ({ step: '06b', ...l })));
    check('Q2: run completed (status "Done")', a2.status_label === 'Done', a2.status_label);
    check('Q2: answer rendered with at least one citation marker', a2.citation_markers.length > 0, a2.citation_markers);
    check('Q2: evidence picker offers both answers', /Show evidence for/.test(t));
    rec.screenshots.push(await shot('06b-research-second-answer'));
  });
  if (stopHere('06')) return finish();

  // ---------------------------------------------------------------------------------------------- f. financials + comparison
  await step('07', 'Financial analysis (metrics)', async (rec, check) => {
    await nav('Financial analysis', /Frequency/);
    await waitText(/SYNTHETIC POLYMERS CORP/, 45000);
    await settle(2500);
    let t = await mainText();
    rec.observed.provenance = grab(t, /Demo mode\. [^\n]+/);
    rec.observed.notes = grab(t, /SYNTHETIC POLYMERS CORP\n[\s\S]{0,600}?(?=\n\s*Growth)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.growth_tab_text = grab(t, /Growth\s*\n[\s\S]*?(?=\n\s*Profitability & margins\s*\n)/)?.replace(/\s*\n\s*/g, ' | ').slice(0, 300);
    rec.observed.error_text = grab(t, /[^\n]*encountered an error[^\n]*/i);
    const tab = page.getByRole('tab', { name: 'Profitability & margins' });
    if (await tab.count()) { await tab.click(); await settle(2000); }
    t = await mainText();
    rec.observed.profitability_tab = grab(t, /Gross margin[\s\S]{0,1200}/)?.replace(/\s*\n\s*/g, ' | ').slice(0, 1200);
    rec.observed.no_computable = (t.match(/No computable values for these periods/g) || []).length;
    rec.observed.outbound_links = await links();
    result.outbound_links_rendered.push(...rec.observed.outbound_links.map((l) => ({ step: '07', ...l })));
    check('series rendered for the synthetic issuer without a page error', /SYNTHETIC POLYMERS CORP/.test(t) && !/encountered an error/i.test(t));
    check('gross margin shown', /Gross margin/i.test(t));
    rec.screenshots.push(await shot('07-financials'));
  });
  if (stopHere('07')) return finish();

  await step('08', 'Company comparison (both synthetic issuers)', async (rec, check) => {
    await nav('Company comparison', /Companies to compare/);
    await settle(1500);
    await pick(/Companies to compare/, 'Synthetic Coatings', /SYNTHETIC COATINGS INC/);
    await waitText(/SYNTHETIC COATINGS/, 45000);
    await settle(3500);
    const t = await mainText();
    rec.observed.provenance = grab(t, /Demo mode\. [^\n]+/);
    rec.observed.after_divider = t.split(/Demo fixture · synthetic/).slice(-1)[0]?.replace(/\s*\n\s*/g, ' | ').slice(0, 1800);
    rec.observed.error_text = grab(t, /[^\n]*encountered an error[^\n]*/i);
    rec.observed.outbound_links = await links();
    result.outbound_links_rendered.push(...rec.observed.outbound_links.map((l) => ({ step: '08', ...l })));
    check('comparison renders both synthetic issuers', /SYNTHETIC POLYMERS/.test(t) && /SYNTHETIC COATINGS/.test(t));
    check('no page error', !/encountered an error/i.test(t));
    rec.screenshots.push(await shot('08-comparison'));
  });
  if (stopHere('08')) return finish();

  // ---------------------------------------------------------------------------------------------- g. status
  await step('09', 'System & data status', async (rec, check) => {
    await nav('System & data status', /Providers and components/);
    await waitText(/Embedding, index and retrieval readiness/, 30000);
    await settle(2000);
    const t = await mainText();
    rec.observed.overall = grab(t, /Overall status: [^\n]+/);
    rec.observed.overall_chip_and_checked = grab(t, /\n([^\n]+)\n\s*Checked [^\n]+/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.components = grab(t, /Providers and components\s*\n[\s\S]*?(?=\n\s*Last successful refresh)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.refresh = grab(t, /Last successful refresh\s*\n[\s\S]*?(?=\n\s*Ingestion jobs)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.ingestion = grab(t, /Ingestion jobs\s*\n[\s\S]*?(?=\n\s*Processing failures)/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.failures = grab(t, /Processing failures\s*\n[^\n]+/)?.replace(/\s*\n\s*/g, ' | ');
    rec.observed.readiness = grab(t, /Embedding, index and retrieval readiness\s*\n[\s\S]*?(?=\n\s*(Demo fixture|Data generated|Factual analysis|$))/)?.replace(/\s*\n\s*/g, ' | ').slice(0, 1500);
    check('status page renders the API component', /CII API/.test(t));
    check('not-checked components shown as distinct from healthy', /Not checked/.test(t));
    rec.screenshots.push(await shot('09-status'));
  });

  // ---------------------------------------------------------------------------------------------- mobile landing
  await step('10', 'Landing page at phone viewport 390x844', async (rec, check) => {
    const mctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
    const m = await mctx.newPage();
    m.on('console', (msg) => { if (msg.type() === 'error') result.console_errors.push(`[10] ${msg.text().slice(0, 300)}`); });
    m.on('pageerror', (e) => result.page_errors.push(`[10] ${String(e).slice(0, 300)}`));
    m.on('request', (r) => { try { hosts.add(new URL(r.url()).host); } catch (_) { /* ignore */ } });
    await m.goto(base + '/', { waitUntil: 'networkidle', timeout: 60000 });
    await m.waitForFunction(() => /System health/.test(document.querySelector('[data-testid="stMain"]')?.innerText || ''), null, { timeout: 60000 });
    await sleep(3000);
    const t = await m.locator('[data-testid="stMain"]').innerText();
    rec.observed.demo_banner = grab(t, /Demo mode\. [^\n]+/);
    const dims = await m.evaluate(() => ({ scrollW: document.documentElement.scrollWidth, clientW: document.documentElement.clientWidth,
      mainScrollW: document.querySelector('[data-testid="stMain"]')?.scrollWidth, sidebarExpanded: document.querySelector('[data-testid="stSidebar"]')?.getAttribute('aria-expanded') }));
    rec.observed.layout = dims;
    rec.observed.occlusion = await m.evaluate(() => {
      const banner = [...document.querySelectorAll('[data-testid="stMain"] .cii-banner, [data-testid="stMain"] [role="status"]')].find((e) => /Synthetic demo data/.test(e.innerText));
      const sb = document.querySelector('[data-testid="stSidebar"]');
      const r = banner && banner.getBoundingClientRect();
      const sbr = sb && sb.getBoundingClientRect();
      const probe = r ? document.elementFromPoint(Math.min(r.left + 20, innerWidth - 1), r.top + r.height / 2) : null;
      return { banner_rect: r && { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
        sidebar_rect: sbr && { x: Math.round(sbr.x), w: Math.round(sbr.width) },
        banner_left_edge_covered_by_sidebar: !!(probe && sb && sb.contains(probe)) };
    });
    check('demo notice present on the phone landing page (DOM text; sidebar chip says demo mode)', /Synthetic demo data/.test(t));
    check('no horizontal page overflow at 390px', dims.scrollW <= dims.clientW + 1, dims);
    await m.screenshot({ path: `${out}/10-landing-mobile.png` });
    rec.screenshots.push({ file: '10-landing-mobile.png', captured_height: 844, note: 'first viewport (390x844)' });
    await mctx.close();
  });

  return finish();

  async function finish() {
    result.hosts_contacted = [...hosts].sort();
    result.summary = result.steps.map((s) => `${s.id} ${s.status} ${s.name}`);
    fs.writeFileSync(`${out}/journey-result.json`, JSON.stringify(result, null, 2));
    console.log(JSON.stringify(result, null, 2));
    await browser.close();
  }
})();
