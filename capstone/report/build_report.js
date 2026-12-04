// Build a capstone PDF from its HTML source and check it.
//   node capstone/report/build_report.js [technical_report|project_overview_non_technical|submission_guide|all] [--final]
// Refuses to write the PDF if a {{placeholder}} remains or a page's content overflows its page box; then checks the
// page count with pdfinfo (technical report: exactly 12; overview: 5-7) and renders every page to PNG for review.
//
// Links (links.json): every element with data-link="demo-video" becomes a link to demo_video_url. While that URL is
// empty the build is a PRE-FINAL DRAFT: elements with class "final-only" are removed and those with class
// "draft-only" are kept (the draft banner and the in-repository video path). Once the URL is set, "draft-only"
// elements are removed. --final refuses to build without the URL, and refuses a PDF whose text still contains
// placeholder wording (pending, TBD, INSERT LINK, TO BE UPDATED), or when the repository or the video link does not
// answer HTTP 200 to a request without credentials (see --attest-signed-out below for an unreachable host).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const argv = process.argv.slice(2);
const FINAL = argv.includes('--final');
const names = (argv.find((a) => !a.startsWith('--')) || 'technical_report') === 'all'
  ? ['technical_report', 'project_overview_non_technical', 'submission_guide']
  : [argv.find((a) => !a.startsWith('--')) || 'technical_report'];
const here = __dirname;
const links = JSON.parse(fs.readFileSync(path.join(here, 'links.json'), 'utf8'));
const VIDEO = (links.demo_video_url || '').trim();
if (VIDEO && !/^https:\/\/(drive|docs)\.google\.com\//.test(VIDEO)) { console.error(`demo_video_url is not a Google Drive link: ${VIDEO}`); process.exit(2); }
if (FINAL && !VIDEO) { console.error('--final needs demo_video_url in capstone/report/links.json'); process.exit(1); }
// The final build states that the repository is public and the video link opens: check both signed out first.
const REPO = 'https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence';
// A private Drive file redirects to a Google sign-in page, which itself answers 200: the final URL is checked too.
const signedOut = (url) => { try { return execFileSync('curl', ['-s', '-L', '-o', '/dev/null', '-w', '%{http_code} %{url_effective}', '--max-time', '30', url]).toString().trim(); } catch { return 'error'; } };
// --attest-signed-out=<url>: only when this machine cannot reach a host at all (HTTP 000, e.g. a proxy that blocks
// drive.google.com) AND a person opened that URL in a signed-out browser window and saw it play. The build then
// prints that this link was checked by a person, not by the build. A reachable URL that is not open is never overridden.
const REPO_PUBLIC = (() => { const [code, landed = ''] = signedOut(REPO).split(' '); return code === '200' && !/github\.com\/login/.test(landed); })();
console.log(`repository signed out: ${REPO_PUBLIC ? 'public (HTTP 200)' : 'not public'}`);
const ATTESTED = argv.filter((a) => a.startsWith('--attest-signed-out=')).map((a) => a.slice('--attest-signed-out='.length));
if (FINAL) {
  for (const url of [REPO, VIDEO]) {
    const [code, landed = ''] = signedOut(url).split(' ');
    const unreachable = code === '000' || code === 'error';
    if (unreachable && ATTESTED.includes(url)) { console.log(`signed-out access of ${url}: not reachable from this machine; ATTESTED by a person's signed-out browser check`); continue; }
    if (code !== '200' || /accounts\.google\.com|ServiceLogin|github\.com\/login/.test(landed)) {
      console.error(`final build refused: ${url} is not open signed out (HTTP ${code}${landed && landed !== url ? `, landed on ${landed}` : ''})${unreachable ? '; this machine cannot reach the host: check it signed out in a browser, then pass --attest-signed-out=<url>' : ''}`); process.exit(1);
    }
    console.log(`signed-out access of ${url}: HTTP 200 (checked by the build)`);
  }
}

async function build(name) {
const src = path.join(here, `${name}.html`);
const out = path.join(here, '..', 'submission', `${name}.pdf`);
const pages = { technical_report: [12, 12], project_overview_non_technical: [5, 7], submission_guide: [4, 6] }[name];
if (!pages) { console.error(`unknown document ${name}`); process.exit(2); }
  const html = fs.readFileSync(src, 'utf8');
  const left = html.match(/\{\{[^}]+\}\}/g);
  if (left) { console.error('placeholders remain:', [...new Set(left)].join(', ')); process.exit(1); }
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + src, { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  // Three independent states, so no wording outruns the evidence:
  //   draft-only / final-only     the document's status: final only with --final, which checks both links signed out;
  //   video-pending / video-ready whether links.json holds the owner's Drive link;
  //   repo-private / repo-public  whether THIS build saw the repository open signed out (HTTP 200, no login page).
  await page.evaluate(({ url, repoPublic, final }) => {
    const drop = (sel) => document.querySelectorAll(sel).forEach((e) => e.remove());
    drop(final ? '.draft-only' : '.final-only');
    drop(url ? '.video-pending' : '.video-ready');
    drop(repoPublic ? '.repo-private' : '.repo-public');
    document.querySelectorAll('[data-link="demo-video"]').forEach((e) => {
      if (!url) return;
      const a = document.createElement('a'); a.href = url; a.textContent = url; e.replaceChildren(a);
    });
  }, { url: VIDEO, repoPublic: REPO_PUBLIC, final: FINAL });
  await page.evaluate(() => document.fonts.ready);
  const overflow = await page.evaluate(() => [...document.querySelectorAll('.page')].map((p, i) => ({
    page: i + 1, over: Math.max(0, p.querySelector('.content') ? p.querySelector('.content').scrollHeight - p.querySelector('.content').clientHeight : 0),
  })).filter((p) => p.over > 1));
  const missing = await page.evaluate(() => [...document.images].filter((i) => !i.complete || i.naturalWidth === 0).map((i) => i.getAttribute('src')));
  if (missing.length) { console.error('images not loaded:', missing.join(', ')); process.exit(1); }
  if (overflow.length) { console.error('content overflows its page:', JSON.stringify(overflow)); await browser.close(); process.exit(1); }
  await page.pdf({ path: out, printBackground: true, preferCSSPageSize: true });
  await browser.close();
  const text = execFileSync('pdftotext', ['-layout', out, '-']).toString();
  const placeholder = text.match(/\b(pending|TBD|INSERT LINK|TO BE UPDATED)\b/i);
  if (FINAL && placeholder) { console.error(`final build refused: "${placeholder[0]}" remains in ${name}.pdf`); process.exit(1); }
  const info = execFileSync('pdfinfo', [out]).toString();
  const count = Number((info.match(/Pages:\s+(\d+)/) || [])[1]);
  const ok = count >= pages[0] && count <= pages[1];
  const previews = path.join(here, 'preview', name);
  fs.rmSync(previews, { recursive: true, force: true });
  fs.mkdirSync(previews, { recursive: true });
  execFileSync('pdftoppm', ['-r', '60', '-png', out, path.join(previews, 'page')]);
  console.log(JSON.stringify({ pdf: path.relative(process.cwd(), out), pages: count, expected: pages, ok, draft: !FINAL, video_link: Boolean(VIDEO), repo_public: REPO_PUBLIC,
    previews: path.relative(process.cwd(), previews) }));
  return ok;
}

(async () => {
  let ok = true;
  for (const name of names) ok = (await build(name)) && ok;
  process.exit(ok ? 0 : 1);
})();
