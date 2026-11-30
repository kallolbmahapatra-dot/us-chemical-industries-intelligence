// Reproduces the accessibility scan recorded in axe_results.json.
// Prerequisites: the app running in mock mode on :8765 (uv run streamlit run app/main.py --server.port 8765),
// `playwright` available to node, and axe-core's axe.min.js (npm pack axe-core). Usage:
//   NODE_PATH=$(npm root -g) node axe_scan.js /path/to/axe.min.js > axe_results.json
const { chromium } = require('playwright');
const fs = require('fs');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const axeSrc = fs.readFileSync(process.argv[2], 'utf8');
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];

(async () => {
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 1000 } })).newPage();
  const out = { axe: '4.14.1', tags: TAGS, scans: [] };
  const scan = async (name) => {
    await sleep(1500);
    await page.evaluate(axeSrc);
    const r = await page.evaluate(async (tags) => {
      const res = await axe.run(document, { runOnly: { type: 'tag', values: tags } });
      return {
        violations: res.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length })),
        passes: res.passes.length, incomplete: res.incomplete.map((v) => ({ id: v.id, nodes: v.nodes.length })),
      };
    }, TAGS);
    out.scans.push({ state: name, ...r });
  };
  const nav = async (label) => { await page.getByRole('link', { name: label }).first().click(); await sleep(2200); };

  await page.goto('http://127.0.0.1:8765/', { waitUntil: 'networkidle' }); await sleep(3000);
  await scan('dashboard');
  await nav('Issuer explorer');
  const picker = page.getByRole('combobox', { name: /Companies for research/ });
  for (const n of ['Meridian', 'Halcyon', 'Pinnacle']) { await picker.click(); await picker.fill(n); await sleep(600); await page.keyboard.press('Enter'); await sleep(1300); }
  await page.keyboard.press('Escape'); await scan('explorer with 3 companies selected');
  await nav('Research workspace'); await scan('research workspace: advisory gate');
  await page.getByText('I have read this notice').first().click();
  await page.getByRole('button', { name: /Accept and continue/ }).click(); await sleep(2500);
  await page.getByRole('button', { name: /raw-material and energy-cost/ }).first().click(); await sleep(6000);
  await scan('research workspace: answer and evidence panel');
  for (const [label, name] of [['Company comparison', 'comparison'], ['Financial analysis', 'financial analysis'], ['Filings & evidence', 'filings'], ['System & data status', 'status'], ['Visitor advisory', 'advisory'], ['Issuer detail', 'issuer detail (empty state)']]) {
    await nav(label); await scan(name);
  }
  console.log(JSON.stringify(out, null, 1));
  await browser.close();
})();
