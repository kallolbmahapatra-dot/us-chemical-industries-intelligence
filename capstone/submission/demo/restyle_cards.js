// Render the demo video's six written cards (opening, interstitial and closing) as 1920x1080 PNGs in the current
// card style, for restyle_video.sh to place over the original recording.
//
//   node capstone/submission/demo/restyle_cards.js <out-dir>
//
// Single source: the card text and the card CSS are read from record_demo.js (the `card(page, `...`, ms)` calls and
// OVERLAY_CSS), so the cards say exactly what the recording's cards said; only their style changes. The script fails
// if any card's content would be clipped (outside a 40 px safe margin) or if the number of cards is not six.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const OUT = process.argv[2];
if (!OUT) { console.error('usage: node restyle_cards.js <out-dir>'); process.exit(2); }
fs.mkdirSync(OUT, { recursive: true });

const src = fs.readFileSync(path.join(__dirname, 'record_demo.js'), 'utf8');
const css = src.match(/const OVERLAY_CSS = `([\s\S]*?)`;/)[1];
const cards = [...src.matchAll(/await card\(page, `([\s\S]*?)`, (\d+)\);/g)].map((m) => ({ html: m[1], ms: Number(m[2]) }));
if (cards.length !== 6) { console.error(`expected 6 cards in record_demo.js, found ${cards.length}`); process.exit(1); }

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  let bad = 0;
  for (const [i, c] of cards.entries()) {
    await page.setContent(`<!DOCTYPE html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:#0b1026}${css}</style></head>
      <body><div id="cii-demo-card"><div class="in">${c.html}</div></div></body></html>`);
    await page.evaluate(() => document.fonts.ready);
    const box = await page.evaluate(() => {
      const r = document.querySelector('#cii-demo-card .in').getBoundingClientRect();
      const over = [...document.querySelectorAll('#cii-demo-card .in *')].filter((e) => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow !== 'visible').length;
      return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, over };
    });
    const ok = box.top >= 40 && box.bottom <= 1040 && box.left >= 40 && box.right <= 1880 && box.over === 0;
    if (!ok) bad += 1;
    const file = path.join(OUT, `card${i + 1}.png`);
    await page.screenshot({ path: file, animations: 'disabled' });
    console.log(JSON.stringify({ card: i + 1, file, recorded_ms: c.ms, box, ok }));
  }
  await browser.close();
  if (bad) { console.error(`${bad} card(s) outside the safe area`); process.exit(1); }
})();
