// Live acceptance driver for the DEPLOYED chat-first CII UI (anonymous visitor; read-only use of the public UI).
//
//   node live_acceptance.js QUESTIONS.json OUT_DIR [id,id,...] [--width 1440]
//
// For each question: a fresh browser context (a new anonymous visitor), accept the visitor advisory, open
// "Scope & filters", pick the named companies (exact label prefix, never "Select all"), choose the scope, close the
// menu, ask the question in the composer, wait for the run to finish, open every expander (sources, scope,
// calculations), and record the visible answer text, the run id shown under it, the sec.gov links and a full-page
// screenshot. Writes OUT_DIR/results.json after every question.
'use strict';
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = process.env.CII_BASE_URL || 'https://cii-web.onrender.com';
const args = process.argv.slice(2);
const [QFILE, OUT, ONLY] = args.filter((a) => !a.startsWith('--'));
const widthIdx = args.indexOf('--width');
const WIDTH = widthIdx >= 0 ? Number(args[widthIdx + 1]) : 1440;
const QS = JSON.parse(fs.readFileSync(QFILE, 'utf8')).filter((q) => !ONLY || ONLY.split(',').includes(q.id));
const SCOPE_LABEL = { industry: 'All research-ready companies', selected: 'Only the companies I pick' };
const LABEL = {
  'Dow Inc': 'DOW INC', Eastman: 'EASTMAN CHEMICAL', Olin: 'OLIN', Westlake: 'WESTLAKE CORP', Albemarle: 'ALBEMARLE',
  'CF Industries': 'CF INDUSTRIES', DuPont: 'DUPONT DE NEMOURS', Chemours: 'CHEMOURS', Ecolab: 'ECOLAB',
  LyondellBasell: 'LYONDELLBASELL', Celanese: 'CELANESE', Mosaic: 'MOSAIC', Huntsman: 'HUNTSMAN CORP',
  'Air Products': 'AIR PRODUCTS', Linde: 'LINDE', Tronox: 'TRONOX', PPG: 'PPG', 'Sherwin-Williams': 'SHERWIN', Corteva: 'CORTEVA',
};
const WAIT_MS = 420000;
async function settle(page, ms = 1200) {
  await page.waitForTimeout(ms);
  await page.waitForFunction(() => !document.querySelector('[data-testid="stStatusWidget"]'), null, { timeout: 120000 }).catch(() => {});
  await page.waitForTimeout(600);
}
const popoverOpen = (page) => page.locator('[data-testid="stPopoverBody"]').isVisible().catch(() => false);
(async () => {
  const browser = await chromium.launch();
  const results = [];
  for (const q of QS) {
    const rec = { ...q, width: WIDTH, started_utc: new Date().toISOString() };
    const ctx = await browser.newContext({ viewport: { width: WIDTH, height: 1100 }, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    try {
      const t0 = Date.now();
      await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 240000 });
      await page.waitForSelector('[data-testid="stChatInput"]', { timeout: 240000 });
      rec.load_s = Math.round((Date.now() - t0) / 1000);
      await settle(page, 2500);
      const agree = page.locator('.st-key-cii-adv-res-agree label').first();
      await agree.scrollIntoViewIfNeeded();
      await agree.click();
      await settle(page);
      await page.locator('.st-key-cii-adv-res-accept button').click();
      await settle(page, 2000);
      const menu = page.locator('.st-key-cii-res-menu button:visible').first();
      await menu.click();
      await settle(page);
      rec.picked = [];
      for (const name of q.companies || []) {
        const want = (LABEL[name] || name).toLowerCase();
        const options = page.locator('[role="option"]');
        let texts = [];
        let idx = -1;
        // After a pick Streamlit re-renders the popover: re-open it if needed, type with real key
        // presses and check that the list is filtered before choosing (never "Select all").
        for (let attempt = 0; attempt < 4 && idx < 0; attempt++) {
          if (!(await popoverOpen(page))) { await menu.click(); await settle(page); }
          const picker = page.locator('[data-testid="stPopoverBody"] [data-testid="stMultiSelect"] input').first();
          await picker.click();
          // Clear only text typed by an earlier attempt: Backspace in an empty multiselect search box removes the
          // last selected company (it dropped Dow from L05 in the second live pass).
          if (await picker.inputValue().catch(() => '')) {
            await page.keyboard.press('Control+A').catch(() => {});
            await page.keyboard.press('Delete').catch(() => {});
          }
          await picker.pressSequentially(name, { delay: 70 });
          await page.waitForTimeout(1500);
          texts = await options.allInnerTexts();
          idx = texts.findIndex((t) => t.toLowerCase().startsWith(want));
          if (idx < 0) { await page.keyboard.press('Escape').catch(() => {}); await settle(page, 800); }
        }
        if (idx < 0) throw new Error(`no picker option for ${name}: ${JSON.stringify(texts.slice(0, 6))}`);
        rec.picked.push(texts[idx].slice(0, 100));
        await options.nth(idx).click();
        await settle(page);
        await page.keyboard.press('Escape').catch(() => {});
        await page.waitForTimeout(300);
        if (!(await popoverOpen(page))) { await menu.click(); await settle(page); }
      }
      const scope = q.scope === 'selected' && (q.companies || []).length ? 'selected' : 'industry';
      if ((q.companies || []).length > 1) {
        // the scope panel must list every picked company before the question is asked
        const panel = (await page.locator('[data-testid="stPopoverBody"]').innerText().catch(() => '')).toLowerCase();
        const missing = rec.picked.filter((p) => !panel.includes(p.split(' · ')[0].toLowerCase()));
        if (missing.length) throw new Error(`selection lost before asking: ${JSON.stringify(missing)}`);
      }
      await page.locator('[data-testid="stPopoverBody"] [data-testid="stRadio"] label', { hasText: SCOPE_LABEL[scope] }).first().click();
      await settle(page);
      rec.scope_panel = (await page.locator('[data-testid="stPopoverBody"]').innerText().catch(() => '')).slice(0, 1200);
      for (let i = 0; i < 3 && (await popoverOpen(page)); i++) {
        await page.keyboard.press('Escape'); await page.waitForTimeout(400);
        if (await popoverOpen(page)) await menu.click({ force: true });
        await settle(page);
      }
      const composer = page.locator('[data-testid="stChatInputTextArea"]');
      const before = await page.locator('[data-testid="stChatMessage"]').count();
      await composer.fill(q.question);
      await composer.press('Enter');
      rec.submitted_utc = new Date().toISOString();
      const t1 = Date.now();
      await page.waitForFunction((n) => document.querySelectorAll('[data-testid="stChatMessage"]').length >= n + 2, before, { timeout: WAIT_MS }).catch(() => {});
      await page.waitForFunction(() => {
        const t = document.querySelector('.st-key-cii-chat')?.innerText || '';
        return /Run\s+\S+\s+·/.test(t) || /could not|Try again|unavailable right now|Rate limit/i.test(t);
      }, null, { timeout: WAIT_MS }).catch(() => {});
      await settle(page, 1500);
      rec.answer_wait_s = Math.round((Date.now() - t1) / 1000);
      const sums = page.locator('.st-key-cii-chat [data-testid="stExpander"] summary');
      const n = await sums.count();
      for (let i = 0; i < n; i++) {
        const det = sums.nth(i).locator('xpath=..');
        if ((await det.getAttribute('open').catch(() => null)) === null) { await sums.nth(i).click().catch(() => {}); await page.waitForTimeout(400); }
      }
      await settle(page, 1200);
      const text = await page.locator('.st-key-cii-chat').innerText();
      rec.answer_text = text.split(q.question).slice(-1)[0].slice(0, 20000);
      const m = text.match(/Run\s+(\S+)\s+·/);
      rec.trace_id = m ? m[1] : null;
      rec.completed = Boolean(rec.trace_id);
      rec.sec_links = await page.evaluate(() => [...document.querySelectorAll('.st-key-cii-chat a')].map((a) => a.href).filter((h) => h.includes('sec.gov')));
      await page.screenshot({ path: `${OUT}/${q.id}_${WIDTH}.png`, fullPage: true });
    } catch (e) {
      rec.error = String(e).slice(0, 500);
      await page.screenshot({ path: `${OUT}/${q.id}_${WIDTH}_error.png`, fullPage: true }).catch(() => {});
    }
    rec.finished_utc = new Date().toISOString();
    results.push(rec);
    fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 1));
    console.log(`${q.id}: completed=${rec.completed} trace=${rec.trace_id} wait=${rec.answer_wait_s}s err=${rec.error || ''}`);
    await ctx.close();
  }
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
