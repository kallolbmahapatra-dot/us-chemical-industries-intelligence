const { chromium } = require('playwright');
const RUNS = process.argv.slice(2);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const b = await chromium.launch(); const c = await b.newContext({ viewport: { width: 1440, height: 900 } }); const p = await c.newPage();
  await p.goto('https://cii-web.onrender.com/traces', { waitUntil: 'domcontentloaded', timeout: 180000 });
  await wait(6000);
  const before = await p.locator('[data-testid="stMain"]').first().innerText().catch(() => '');
  await p.goto('https://cii-web.onrender.com/', { waitUntil: 'domcontentloaded' }); await p.waitForSelector('[data-testid="stChatInput"]', { timeout: 120000 }); await wait(2000);
  const agree = p.locator('.st-key-cii-adv-res-agree label').first();
  if (await agree.count()) { await agree.click(); await wait(800); await p.locator('.st-key-cii-adv-res-accept button').click(); await wait(2000); }
  await p.locator('[data-testid="stSidebarNav"] a', { hasText: /Trace/ }).first().click(); await wait(6000);
  const own = await p.locator('[data-testid="stMain"]').first().innerText().catch(() => '');
  const tab = p.getByRole('tab', { name: /All visitors/ }); if (await tab.count()) { await tab.click(); await wait(4000); }
  const all = await p.locator('[data-testid="stMain"]').first().innerText().catch(() => '');
  const html = await p.content();
  const leaks = RUNS.filter((r) => (before + own + all + html).includes(r) || (before + own + all + html).includes(r.slice(0, 8)));
  console.log(JSON.stringify({ beforeAdvisory: before.match(/Accept the visitor advisory[^.]*\./)?.[0] || before.slice(0, 160), ownTab: own.match(/You have not asked[^.]*\./)?.[0] || own.slice(0, 200), allVisitorsHas: /Runs\s+\d+/.test(all), leaks }, null, 1));
  await b.close();
})();
