// UI-04 render probe (evidence tooling): node render_probe.js <url> <out.json> — counts what Streamlit draws per payload
const { chromium } = require('playwright');
const fs = require('fs');
const [url, out] = process.argv.slice(2);
(async () => {
  const browser = await chromium.launch();
  const pg = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  await pg.goto(url);
  await pg.waitForFunction(() => document.body.innerText.includes('PROBE-DONE'), null, { timeout: 60000 });
  await pg.waitForTimeout(1500);
  const res = await pg.evaluate(() => {
    const o = {};
    for (const el of document.querySelectorAll('[class*="st-key-raw-"], [class*="st-key-san-"]')) {
      const key = [...el.classList].find(c => c.startsWith('st-key-')).slice(7);
      const text = el.innerText.replace(/⁠/g, '');
      o[key] = {
        badges: el.querySelectorAll('.stMarkdownBadge').length,
        icons: el.querySelectorAll('span[role="img"]').length,
        colored: el.querySelectorAll('.stMarkdownColoredText').length,
        katex: el.querySelectorAll('.katex').length,
        links: el.querySelectorAll("a").length,
        hrefs: [...el.querySelectorAll("a")].map(a => a.getAttribute("href")),
        images: el.querySelectorAll('img').length,
        checkboxes: el.querySelectorAll('input[type=checkbox]').length,
        strike: el.querySelectorAll("del, s").length,
        headings: el.querySelectorAll('h1,h2,h3,h4,h5,h6').length,
        pre: el.querySelectorAll('pre').length,
        code: [...el.querySelectorAll('code')].map(c => c.innerText.replace(/⁠/g, '')),
        tables: el.querySelectorAll('table').length,
        emoji: /[✅\u{1F4AF}\u{1F44D}]/u.test(text),
        text: text.slice(0, 160),
      };
    }
    return o;
  });
  fs.writeFileSync(out, JSON.stringify(res, null, 1));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
