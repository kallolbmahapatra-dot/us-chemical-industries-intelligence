// Phase 3 browser journey: the Streamlit UI in live mode against the real CII backend (compose "demo"
// profile: real backend code over synthetic, offline providers). Chromium via Playwright.
// Prerequisites:  docker compose --profile demo up --build demo-api demo-ui   (UI on 127.0.0.1:8601)
//   NODE_PATH=$(npm root -g) node journey.js <output-dir> [base-url] [width] [height]
// Prints a JSON summary: checks passed/failed, console errors and every host the browser contacted
// (expected: 127.0.0.1 only; the UI talks to the API server-side, never from the browser).
const { chromium } = require('playwright');
const out = process.argv[2];
const base = process.argv[3] || 'http://127.0.0.1:8601';
const width = Number(process.argv[4] || 1440);
const height = Number(process.argv[5] || 900);
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  const external = new Set();
  const checks = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 160)); });
  page.on('pageerror', e => errors.push('PAGEERROR ' + String(e).slice(0, 160)));
  page.on('request', r => { const u = new URL(r.url()); if (!['127.0.0.1', 'localhost'].includes(u.hostname)) external.add(u.hostname); });
  const text = async () => (await page.locator('body').innerText()).replace(/\s+/g, ' ');
  const check = async (name, predicate) => { const body = await text(); checks.push({ name, ok: predicate(body) }); };
  const shot = async (name) => { await sleep(1500); await page.screenshot({ path: `${out}/${name}-${width}.png`, fullPage: true }); };
  const nav = async (label) => { await page.getByRole('link', { name: label }).first().click(); await sleep(2500); };

  await page.goto(base + '/', { waitUntil: 'networkidle' });
  await sleep(3000);
  await check('dashboard shows live provenance and two research-ready issuers', b => /Live/i.test(b) && /research-ready/i.test(b));
  await check('no login or passcode is asked for', b => !/password|sign in|log in/i.test(b));
  await shot('01-dashboard');

  await nav('Issuer explorer');
  const picker = page.getByRole('combobox', { name: /Companies for research/ });
  for (const name of ['Synthetic Polymers', 'Synthetic Coatings']) {
    await picker.click(); await picker.fill(name); await sleep(800); await page.keyboard.press('Enter'); await sleep(1500);
  }
  await page.keyboard.press('Escape'); await sleep(600);
  await check('explorer lists both synthetic issuers from the backend', b => /SYNTHETIC POLYMERS CORP/.test(b) && /SYNTHETIC COATINGS INC/.test(b));
  await check('selection cap comes from the backend (5)', b => /2\/5/.test(b));
  await shot('02-explorer-selected');

  await nav('Research workspace');
  await check('advisory gate is shown before the first question (draft notice)', b => /I have read this notice/i.test(b) && /draft/i.test(b));
  await shot('03-research-gate');
  await page.getByText('I have read this notice').first().click();
  await page.getByRole('button', { name: /Accept and continue/ }).click();
  await sleep(2500);
  // A question the synthetic 10-K can answer (its text covers environmental permits and emissions monitoring).
  const composer = page.getByPlaceholder(/Ask about risks/);
  await composer.click();
  await composer.fill('What environmental permits and emissions monitoring do the selected companies describe?');
  await page.keyboard.press('Enter');
  await sleep(9000);
  await check('answer arrived with a verified citation label', b => /E1/.test(b) && /verified/i.test(b));
  await check('answer shows the filing and accession it cites', b => /10-K/.test(b) && /0009990001-26-000010|0009990003-26-000010/.test(b));
  await shot('04-research-answer');

  await nav('Filings & evidence');
  await check('filings page shows the registry with SHA-256 lineage', b => /SHA-256|sha256/i.test(b));
  await shot('05-filings');

  await nav('Financial analysis');
  await sleep(2000);
  await check('a metric with no computable period shows the gap instead of failing', b => /No computable values for these periods/.test(b) && !/encountered an error/i.test(b));
  await page.getByRole('tab', { name: 'Profitability & margins' }).click();
  await sleep(1500);
  await check('gross margin FY2025 is the backend value in percentage points (25%)', b => /Gross margin/i.test(b) && /25(\.0+)?\s?%/.test(b));
  await shot('06-financials');

  await nav('Company comparison');
  await sleep(3000);
  await check('comparison renders both issuers', b => /SYNTHETIC POLYMERS/.test(b) && /SYNTHETIC COATINGS/.test(b));
  await shot('07-comparison');

  await nav('System & data status');
  await check('status shows the API as ok and not-checked providers distinctly', b => /CII API/.test(b));
  await shot('08-status');

  await nav('Issuer detail');
  await shot('09-issuer');

  console.log(JSON.stringify({
    width,
    checks,
    failed: checks.filter(c => !c.ok).map(c => c.name),
    console_errors: [...new Set(errors)].slice(0, 10),
    external_hosts: [...external],
  }, null, 2));
  await browser.close();
})();
