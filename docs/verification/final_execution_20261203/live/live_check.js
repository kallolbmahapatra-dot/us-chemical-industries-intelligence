// Live production check of https://cii-web.onrender.com (scratch harness; reads the page, writes evidence files).
//   node live_check.js <outdir> <label> <phone:0|1> <question> [<question> ...]
const { chromium, devices } = require('playwright');
const fs = require('fs');
const path = require('path');
const [OUT, LABEL, PHONE, ...QUESTIONS] = process.argv.slice(2);
const URL = 'https://cii-web.onrender.com';
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
fs.mkdirSync(OUT, { recursive: true });

async function waitAnswer(page, before, timeout = 300000) {
  const t0 = Date.now();
  await page.waitForFunction((before) => {
    const t = document.querySelector('.st-key-cii-chat')?.innerText || '';
    const runs = (t.match(/Run [0-9a-f]{8}-[0-9a-f-]{27}/g) || []).length;
    const running = /Researching|Working|Searching|Planning|Reading|Thinking|Queued|Running/i.test([...document.querySelectorAll('[data-testid="stStatus"], [data-testid="stExpander"] summary')].map((e) => e.innerText).join(' '));
    return !running && runs > before;
  }, before, { timeout }).catch(() => {});
  await wait(2500);
  const text = (await page.locator('.st-key-cii-chat').innerText().catch(() => '')) || '';
  const run = (text.match(/Run ([0-9a-f-]{36})/g) || []).pop()?.slice(4) || null;
  return { run, seconds: Math.round((Date.now() - t0) / 1000), text };
}

(async () => {
  const browser = await chromium.launch();
  const ctxOpts = PHONE === '1' ? { ...devices['iPhone 13'] } : { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 };
  const context = await browser.newContext(ctxOpts);
  const page = await context.newPage();
  const consoleErrors = [];
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text().slice(0, 300)); });
  page.on('pageerror', (e) => consoleErrors.push('pageerror: ' + String(e).slice(0, 300)));
  await page.goto(URL, { waitUntil: 'domcontentloaded', timeout: 180000 });
  await page.waitForSelector('[data-testid="stChatInput"]', { timeout: 180000 });
  await wait(2500);
  const agree = page.locator('.st-key-cii-adv-res-agree label').first();
  if (await agree.count()) { await agree.click(); await wait(1000); await page.locator('.st-key-cii-adv-res-accept button').click(); await wait(2500); }
  const results = [];
  let before = 0;
  for (const [i, q] of QUESTIONS.entries()) {
    const composer = page.locator('[data-testid="stChatInputTextArea"]');
    await composer.click();
    await composer.fill(q);
    await composer.press('Enter');
    const a = await waitAnswer(page, before);
    before += 1;
    const id = `${LABEL}_q${i + 1}`;
    // the last answer's own text: everything after the question's last occurrence
    const idx = a.text.lastIndexOf(q);
    const answerText = idx >= 0 ? a.text.slice(idx) : a.text;
    fs.writeFileSync(path.join(OUT, `${id}_answer.txt`), answerText);
    await page.screenshot({ path: path.join(OUT, `${id}_answer.jpg`), fullPage: false, type: 'jpeg', quality: 70 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    const secLinks = await page.locator('.st-key-cii-chat a[href^="https://www.sec.gov/Archives/"]').evaluateAll((as) => [...new Set(as.map((a) => a.href))]);
    results.push({ id, question: q, run: a.run, seconds: a.seconds, overflow, secLinks, answerChars: answerText.length });
    console.log(JSON.stringify(results[results.length - 1]));
  }
  // open the last answer's trace
  let trace = null;
  const link = page.locator('button:has-text("Open its trace")').last();
  if (await link.count()) {
    await link.scrollIntoViewIfNeeded(); await link.click();
    await page.waitForSelector('text=Execution timeline', { timeout: 90000 }).catch(() => {});
    await wait(5000);
    const t = await page.locator('section.main, [data-testid="stMain"]').first().innerText().catch(() => '');
    fs.writeFileSync(path.join(OUT, `${LABEL}_trace.txt`), t);
    await page.screenshot({ path: path.join(OUT, `${LABEL}_trace.jpg`), fullPage: false, type: 'jpeg', quality: 70 });
    trace = { shown: /Execution timeline/.test(t), runInTrace: results.length ? t.includes(results[results.length - 1].run || '###') : false, chars: t.length };
    const yours = page.getByRole('tab', { name: /Your traces/ });
    if (await yours.count()) {
      await yours.click(); await wait(3000);
      const yt = await page.locator('[data-testid="stMain"]').first().innerText().catch(() => '');
      fs.writeFileSync(path.join(OUT, `${LABEL}_your_traces.txt`), yt);
      trace.yourTracesListsOwnRuns = results.filter((r) => r.run).map((r) => yt.includes(r.run.slice(0, 8)));
    }
  }
  const out = { label: LABEL, phone: PHONE === '1', at: new Date().toISOString(), results, trace, consoleErrors };
  fs.writeFileSync(path.join(OUT, `${LABEL}_results.json`), JSON.stringify(out, null, 1));
  console.log(JSON.stringify({ trace, consoleErrors: consoleErrors.length }));
  await browser.close();
})();
