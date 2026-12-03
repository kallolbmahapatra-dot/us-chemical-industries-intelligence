// Build a capstone PDF from its HTML source and check it.
//   node capstone/report/build_report.js [technical_report|project_overview_non_technical|submission_guide]
// Refuses to write the PDF if a {{placeholder}} remains or a page's content overflows its page box; then checks the
// page count with pdfinfo (technical report: exactly 12; overview: 5-7) and renders every page to PNG for review.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const name = process.argv[2] || 'technical_report';
const here = __dirname;
const src = path.join(here, `${name}.html`);
const out = path.join(here, '..', 'submission', `${name}.pdf`);
const pages = { technical_report: [12, 12], project_overview_non_technical: [5, 7], submission_guide: [4, 6] }[name];
if (!pages) { console.error(`unknown document ${name}`); process.exit(2); }

(async () => {
  const html = fs.readFileSync(src, 'utf8');
  const left = html.match(/\{\{[^}]+\}\}/g);
  if (left) { console.error('placeholders remain:', [...new Set(left)].join(', ')); process.exit(1); }
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + src, { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  const overflow = await page.evaluate(() => [...document.querySelectorAll('.page')].map((p, i) => ({
    page: i + 1, over: Math.max(0, p.querySelector('.content') ? p.querySelector('.content').scrollHeight - p.querySelector('.content').clientHeight : 0),
  })).filter((p) => p.over > 1));
  const missing = await page.evaluate(() => [...document.images].filter((i) => !i.complete || i.naturalWidth === 0).map((i) => i.getAttribute('src')));
  if (missing.length) { console.error('images not loaded:', missing.join(', ')); process.exit(1); }
  if (overflow.length) { console.error('content overflows its page:', JSON.stringify(overflow)); await browser.close(); process.exit(1); }
  await page.pdf({ path: out, printBackground: true, preferCSSPageSize: true });
  await browser.close();
  const info = execFileSync('pdfinfo', [out]).toString();
  const count = Number((info.match(/Pages:\s+(\d+)/) || [])[1]);
  const ok = count >= pages[0] && count <= pages[1];
  const previews = path.join(here, 'preview', name);
  fs.rmSync(previews, { recursive: true, force: true });
  fs.mkdirSync(previews, { recursive: true });
  execFileSync('pdftoppm', ['-r', '60', '-png', out, path.join(previews, 'page')]);
  console.log(JSON.stringify({ pdf: path.relative(process.cwd(), out), pages: count, expected: pages, ok, previews: path.relative(process.cwd(), previews) }));
  process.exit(ok ? 0 : 1);
})();
