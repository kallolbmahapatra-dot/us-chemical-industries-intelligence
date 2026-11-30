// Reproduces the browser journey and screenshots in this folder (mock mode, Chromium via Playwright).
// Prerequisites: `uv run streamlit run app/main.py --server.port 8765`, and `playwright` available to node.
//   NODE_PATH=$(npm root -g) node journey.js <output-dir> <width> <height>     e.g.  journey.js shots 1440 2300
// It also records every console error and every host the browser contacted (expected: none / 127.0.0.1 only).
const { chromium } = require('playwright');
const out = process.argv[2];
const width = Number(process.argv[3] || 1440);
const height = Number(process.argv[4] || 900);
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 160)); });
  page.on('pageerror', e => errors.push('PAGEERROR ' + String(e).slice(0, 160)));
  const external = new Set();
  page.on('request', r => { const u = new URL(r.url()); if (!['127.0.0.1', 'localhost'].includes(u.hostname)) external.add(u.hostname); });
  const shot = async (name) => { await sleep(1800); await page.screenshot({ path: `${out}/${name}-${width}.png`, fullPage: true }); };
  const nav = async (label) => {
    if (width < 1000) { const t = page.getByTestId('stExpandSidebarButton'); if (await t.count()) { await t.first().click(); await sleep(500); } }
    await page.getByRole('link', { name: label }).first().click();
    await sleep(2200);
  };
  await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' });
  await sleep(2500);
  await shot('01-dashboard');
  await nav('Issuer explorer');
  const picker = page.getByRole('combobox', { name: /Companies for research/ });
  for (const name of ['Meridian', 'Halcyon', 'Pinnacle']) {
    await picker.click(); await picker.fill(name); await sleep(700); await page.keyboard.press('Enter'); await sleep(1500);
  }
  await page.keyboard.press('Escape'); await sleep(500);
  await shot('02-explorer-selected');
  await nav('Research workspace');
  await shot('03-research-gate');
  await page.getByText('I have read this notice').first().click();
  await page.getByRole('button', { name: /Accept and continue/ }).click();
  await sleep(2500);
  await shot('04-research-ready');
  await page.getByRole('button', { name: /raw-material and energy-cost/ }).first().click();
  await sleep(6000);
  await shot('05-research-answer');
  await nav('Company comparison');
  await page.getByRole('button', { name: /Compare the 3 most recently/ }).count() ? null : null;
  await shot('06-comparison');
  await nav('Financial analysis');
  await shot('07-financials');
  await nav('Filings & evidence');
  await shot('08-filings');
  await nav('System & data status');
  await shot('09-status');
  await nav('Issuer detail');
  await shot('10-issuer');
  console.log(width, 'console errors:', JSON.stringify([...new Set(errors)].slice(0, 8)));
  console.log('external hosts contacted by the browser:', JSON.stringify([...external]));
  await browser.close();
})();
