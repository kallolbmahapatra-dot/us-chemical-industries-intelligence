// Drives the DEPLOYED CII UI (https://cii-web.onrender.com) as an anonymous visitor. Read-only use of the public UI.
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'https://cii-web.onrender.com';
const [,, QFILE, OUT, ONLY] = process.argv;
const QS = JSON.parse(fs.readFileSync(QFILE, 'utf8')).filter((q) => !ONLY || ONLY.split(',').includes(q.id));
const GAP_MS = 66000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function settle(page, ms = 1200) {
  await page.waitForTimeout(ms);
  await page.waitForFunction(() => !document.querySelector('[data-testid="stStatusWidget"]'), null, { timeout: 120000 }).catch(() => {});
  await page.waitForTimeout(700);
}
const mainText = (page) => page.evaluate(() => document.querySelector('[data-testid="stMain"]')?.innerText || '');
async function nav(page, name) {
  await page.locator('[data-testid="stSidebar"] a', { hasText: name }).first().click();
  await settle(page, 2500);
}
async function pick(page, name) {
  const input = page.locator('.st-key-cii-picker input').first();
  const opts = page.locator('[role="option"]');
  let texts = [];
  const LBL = { 'Dow Inc': 'DOW INC.', 'Eastman': 'EASTMAN CHEMICAL CO', 'Olin': 'OLIN Corp', 'Westlake': 'WESTLAKE CORP' };
  for (let attempt = 0; attempt < 4; attempt++) {
    await input.click();
    await input.fill('');
    await input.pressSequentially(name, { delay: 90 });
    await page.waitForTimeout(1500);
    texts = await opts.allInnerTexts();
    if (texts.some((t) => t.toLowerCase().startsWith((LBL[name] || name).toLowerCase()))) break;
    await page.keyboard.press('Escape').catch(() => {});
    await settle(page, 1000);
  }
  // Never the multiselect's "Select all" / "Select N matches" entry: only the option whose label
  // begins with the expected issuer name (exact, case-insensitive).
  const LABEL = { 'Dow Inc': 'DOW INC.', 'Eastman': 'EASTMAN CHEMICAL CO', 'Olin': 'OLIN Corp', 'Westlake': 'WESTLAKE CORP',
                  'Albemarle': 'ALBEMARLE CORP', 'CF Industries': 'CF Industries Holdings', 'DuPont': 'DuPont de Nemours', 'Chemours': 'Chemours Co' };
  const want = (LABEL[name] || name).toLowerCase();
  const idx = texts.findIndex((t) => t.toLowerCase().startsWith(want));
  if (idx < 0) throw new Error(`no exact picker option for ${name}: ${JSON.stringify(texts.slice(0, 5))}`);
  await opts.nth(idx).click();
  await settle(page, 1500);
  await page.keyboard.press('Escape').catch(() => {});
  return texts;
}
(async () => {
  const browser = await chromium.launch();
  const results = [];
  let lastSubmit = 0;
  for (const q of QS) {
    const rec = { ...q, started_utc: new Date().toISOString() };
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 1100 }, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    try {
      await page.goto(`${BASE}/research`, { waitUntil: 'domcontentloaded', timeout: 180000 });
      await page.waitForSelector('[data-testid="stAppViewContainer"]', { timeout: 180000 });
      await settle(page, 4000);
      await page.getByText('I have read this notice and accept', { exact: false }).first().click();
      await settle(page);
      await page.getByRole('button', { name: /Accept and continue/ }).first().click();
      await settle(page, 2000);
      if (q.companies.length) {
        await nav(page, 'Issuer explorer');
        rec.picker_options = {};
        for (const c of q.companies) rec.picker_options[c] = await pick(page, c);
        await nav(page, 'Research workspace');
      }
      const scopeLabel = q.scope === 'industry' ? 'Industry-wide' : 'Selected companies only';
      await page.locator('[data-testid="stRadio"] label', { hasText: scopeLabel }).first().click();
      await settle(page);
      rec.pre_submit_text = (await mainText(page)).slice(0, 1500);
      if (q.companies.length) {
        const m = rec.pre_submit_text.match(/(\d+) selected by you/);
        if (!m || Number(m[1]) !== q.companies.length) throw new Error(`scope check failed: expected ${q.companies.length} selected, page says ${m ? m[1] : 'none'}`);
      }
      const wait = lastSubmit + GAP_MS - Date.now();
      if (wait > 0) await sleep(wait);
      const box = page.locator('[data-testid="stChatInputTextArea"]');
      await box.fill(q.question);
      await box.press('Enter');
      lastSubmit = Date.now();
      rec.submitted_utc = new Date(lastSubmit).toISOString();
      const t0 = Date.now();
      let done = false;
      while (Date.now() - t0 < 360000) {
        await page.waitForTimeout(4000);
        const t = await mainText(page);
        if (/Run\s+\S+\s+·/.test(t) || /Ask again|Try again|could not|unavailable right now|busy/i.test(t.split(q.question).slice(-1)[0] || '')) { done = true; break; }
      }
      await settle(page, 2000);
      rec.answer_wait_s = Math.round((Date.now() - t0) / 1000);
      rec.completed = done;
      // open every collapsed expander (citations, scope and freshness, calculations)
      const sums = page.locator('[data-testid="stExpander"] summary');
      const n = await sums.count();
      for (let i = 0; i < n; i++) {
        const det = sums.nth(i).locator('xpath=..');
        const open = await det.getAttribute('open').catch(() => null);
        if (open === null) { await sums.nth(i).click().catch(() => {}); await page.waitForTimeout(500); }
      }
      await settle(page, 1500);
      const full = await mainText(page);
      rec.main_text = full;
      const m = full.match(/Run\s+(\S+)\s+·/);
      rec.trace_id = m ? m[1] : null;
      rec.sec_links = await page.evaluate(() => [...document.querySelectorAll('[data-testid="stMain"] a')].map((a) => a.href).filter((h) => h.includes('sec.gov')));
      await page.screenshot({ path: `${OUT}/${q.id}.png`, fullPage: true });
    } catch (e) {
      rec.error = String(e);
      await page.screenshot({ path: `${OUT}/${q.id}_error.png`, fullPage: true }).catch(() => {});
    }
    rec.finished_utc = new Date().toISOString();
    results.push(rec);
    fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 1));
    console.log(`${q.id}: completed=${rec.completed} trace=${rec.trace_id} wait=${rec.answer_wait_s}s err=${rec.error || ''}`);
    await ctx.close();
  }
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
