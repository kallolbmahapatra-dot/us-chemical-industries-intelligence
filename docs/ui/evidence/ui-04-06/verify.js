// UI-04 … UI-06 browser verification (evidence tooling).
// Usage: node verify.js <liveProbeUrl> <demoUrl> <degradedProbeUrl> <outDir> <axeDir>
// Playwright (pre-installed) and axe-core 4.10.2 from <axeDir>/node_modules; neither is a project dependency.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const [liveUrl, demoUrl, degradedUrl, outDir, axeDir] = process.argv.slice(2);
const AXE = fs.readFileSync(path.join(axeDir, 'node_modules/axe-core/axe.min.js'), 'utf8');
const VIEWPORTS = { desktop: { width: 1440, height: 900 }, tablet: { width: 834, height: 1112 }, mobile: { width: 390, height: 844 } };

async function settle(pg) {
  await pg.waitForTimeout(400);
  for (let i = 0; i < 80; i++) {
    if (!(await pg.evaluate(() => !!document.querySelector('[data-testid="stStatusWidget"]')))) break;
    await pg.waitForTimeout(250);
  }
  await pg.waitForTimeout(600);
}
async function audit(pg, state) {
  await pg.addScriptTag({ content: AXE });
  const axe = await pg.evaluate(async () => {
    const r = await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } });
    return r.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, sample: v.nodes[0] && v.nodes[0].target.join(' ') }));
  });
  const m = await pg.evaluate(() => {
    const main = document.querySelector('[data-testid="stMain"]');
    return { pageOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
             mainOverflow: main ? main.scrollWidth - main.clientWidth : null,
             exceptions: document.querySelectorAll('[data-testid="stException"]').length };
  });
  return { state, axe, ...m };
}
async function ask(pg, text) {
  const before = await pg.locator('[class*="st-key-cii-disclaimer-"]').count();
  const box = pg.locator('textarea[data-testid="stChatInputTextArea"]');
  await box.fill(text); await box.press('Enter');
  await pg.waitForFunction(n => document.querySelectorAll('[class*="st-key-cii-disclaimer-"]').length > n, before, { timeout: 30000 });
  await settle(pg);
}
async function pick(pg, sel, text) {
  await pg.locator(sel + ' input').first().click(); await pg.keyboard.type(text); await pg.waitForTimeout(600);
  await pg.keyboard.press('Enter'); await settle(pg); await pg.keyboard.press('Escape'); await settle(pg);
}
async function openRail(pg, vp) {  // on narrow viewports the rail is a drawer
  if (vp === 'desktop') return;
  const opener = pg.locator('[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] button').first();
  if (await opener.count() && await opener.isVisible()) { await opener.click(); await settle(pg); }
}
async function railNav(pg, vp, label) {
  await openRail(pg, vp);
  await pg.locator('[data-testid="stSidebar"] a', { hasText: label }).first().click(); await settle(pg);
  if (vp !== 'desktop') {
    const close = pg.locator('[data-testid="stSidebarCollapseButton"] button, [data-testid="stSidebar"] button[kind="headerNoPadding"]').first();
    if (await close.count() && await close.isVisible()) { await close.click(); await settle(pg); }
  }
}
async function start(pg, url, selector) {
  await pg.goto(url); await pg.waitForSelector(selector, { timeout: 60000 }); await settle(pg);
}

(async () => {
  const browser = await chromium.launch();
  const results = { states: [], checks: {}, console: [], notFound: [] };
  for (const [vp, size] of Object.entries(VIEWPORTS)) {
    const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: vp === 'desktop' ? 2 : 1 });
    const pg = await ctx.newPage();
    pg.on('response', r => { if (r.status() === 404) results.notFound.push(new URL(r.url()).pathname); });
    pg.on('console', m => { if (m.type() === 'error') results.console.push(`${vp}: ${m.text().slice(0, 160)}`); });
    const shot = async (loc, name) => { if (vp === 'desktop') await loc.screenshot({ path: path.join(outDir, `${name}.jpg`), type: 'jpeg', quality: 80 }); };

    // ---- live probe: model text payloads and the three citation link cases ----
    await start(pg, liveUrl, 'textarea[data-testid="stChatInputTextArea"]');
    await pg.locator('.st-key-cii-ctx-scope button', { hasText: 'Catalogue' }).click(); await settle(pg);
    await ask(pg, 'links question');
    results.checks[`${vp}:live-answer`] = await pg.evaluate(() => {
      const body = document.querySelector('[class*="st-key-cii-answer-body-"]');
      const t = document.body.innerText;
      return {
        badgesInBody: body.querySelectorAll('.stMarkdownBadge').length,
        iconsInBody: body.querySelectorAll('span[role="img"]').length,
        katexInBody: body.querySelectorAll('.katex').length,
        checkboxesInBody: body.querySelectorAll('input[type=checkbox]').length,
        imagesInBody: body.querySelectorAll('img').length,
        linksInBody: [...body.querySelectorAll('a')].map(a => a.getAttribute('href')),
        markerSpans: body.querySelectorAll('.stMarkdownColoredText').length,
        dollarAmountShown: body.innerText.includes('$6,420.5M'),
        secLinks: [...document.querySelectorAll('a[href*="sec.gov/Archives"]')].map(a => ({ href: a.href, target: a.target, rel: a.rel })),
        citationFailedCaption: t.includes('SEC links are not shown because this citation failed validation.'),
        noArchiveCikCaption: t.includes("archive CIK is not established by the filing metadata"),
        genuineVerifiedBadges: [...document.querySelectorAll('.stMarkdownBadge')].filter(b => b.innerText.includes('Verified')).length,
      };
    });
    await shot(pg.locator('[class*="st-key-cii-turn-"]').first(), 'live-answer-payloads-and-citation-links');
    results.states.push(await audit(pg, `${vp}:live-research(crafted answer)`));

    // ---- demo app: industry answer, history confirmation, financial values, other pages ----
    await start(pg, demoUrl, 'textarea[data-testid="stChatInputTextArea"]');
    await pg.locator('.st-key-cii-ctx-scope button', { hasText: 'Industry' }).click(); await settle(pg);
    await ask(pg, 'Which issuers disclose restructuring or cost-reduction programs?');
    results.checks[`${vp}:demo-industry`] = await pg.evaluate(() => ({
      disabledSecButtons: [...document.querySelectorAll('button')].filter(b => b.innerText.includes('Open on SEC.gov') && b.disabled).length,
      noArchiveCikCaption: document.body.innerText.includes('archive CIK is not established'),
    }));
    results.states.push(await audit(pg, `${vp}:demo-research(industry answer)`));
    await ask(pg, 'What recurring environmental and process-safety themes appear across the corpus?');
    await railNav(pg, vp, 'Session history'); await pg.waitForSelector('.st-key-hist-open-1', { timeout: 30000 });
    await pg.locator('.st-key-hist-open-1 button:visible').first().click(); await settle(pg);
    results.checks[`${vp}:history-confirm`] = await pg.evaluate(() => ({
      warning: document.body.innerText.includes('questions are open in the research chat'),
      replaceButton: !!document.querySelector('.st-key-hist-replace-1'), cancelButton: !!document.querySelector('.st-key-hist-cancel-1'),
    }));
    await shot(pg.locator('.st-key-cii-glass-primary-run-1'), 'history-reopen-confirmation');
    results.states.push(await audit(pg, `${vp}:demo-history(reopen confirmation)`));
    await pg.locator('.st-key-hist-cancel-1 button:visible').first().click(); await settle(pg);

    await railNav(pg, vp, 'Research chat');
    await pick(pg, '.st-key-cii-ctx-picker', 'Meridian'); await pick(pg, '.st-key-cii-ctx-picker', 'Halvorsen');
    await railNav(pg, vp, 'Financial analysis');
    await pick(pg, '.st-key-fin-metrics', 'Free cash flow');
    await pg.locator('.st-key-fin-run button:visible').first().click(); await settle(pg);
    results.checks[`${vp}:financials`] = await pg.evaluate(() => {
      const t = document.querySelector('[data-testid="stMain"]').innerText;
      return { dollars: (t.match(/\$/g) || []).length, backslashDollar: (t.match(/\\\$/g) || []).length,
               katex: document.querySelectorAll('[data-testid="stMain"] .katex').length };
    });
    results.states.push(await audit(pg, `${vp}:demo-financials(currency metric)`));
    await railNav(pg, vp, 'Company comparison');
    await pg.locator('.st-key-cmp-run button:visible').first().click(); await settle(pg);
    results.states.push(await audit(pg, `${vp}:demo-comparison`));
    for (const slug of ['catalogue', 'sources', 'settings']) {
      await start(pg, demoUrl.replace(/\/$/, '') + '/' + slug, '.st-key-cii-footer');
      results.states.push(await audit(pg, `${vp}:demo-${slug}`));
    }

    // ---- degraded probe: status and catalogue failing ----
    await start(pg, degradedUrl, 'textarea[data-testid="stChatInputTextArea"]');
    results.checks[`${vp}:degraded-research`] = await pg.evaluate(() => {
      const box = document.querySelector('textarea[data-testid="stChatInputTextArea"]');
      return { composerDisabled: box.disabled, placeholder: box.placeholder,
               catalogueBanners: [...document.querySelectorAll('[data-testid="stAlert"]')].filter(a => a.innerText.includes('company catalogue is unavailable')).length };
    });
    await shot(pg.locator('[data-testid="stMain"]'), 'degraded-status-and-catalogue');
    results.states.push(await audit(pg, `${vp}:degraded-research`));
    await start(pg, degradedUrl.replace(/\/$/, '') + '/settings', '.st-key-cii-footer');
    results.checks[`${vp}:degraded-settings`] = await pg.evaluate(() => ({ statusWarning: document.body.innerText.includes('System status could not be retrieved') }));
    results.states.push(await audit(pg, `${vp}:degraded-settings`));
    await ctx.close();
  }
  await browser.close();
  fs.writeFileSync(path.join(outDir, 'browser-results.json'), JSON.stringify(results, null, 1));
  console.log(JSON.stringify({
    states: results.states.length,
    violations: results.states.filter(s => s.axe.length).map(s => [s.state, s.axe]),
    overflow: results.states.filter(s => s.pageOverflow || s.mainOverflow).map(s => [s.state, s.pageOverflow, s.mainOverflow]),
    exceptions: results.states.filter(s => s.exceptions).map(s => s.state),
    console: results.console.length, notFound: [...new Set(results.notFound)].slice(0, 6), checks: results.checks,
  }, null, 1));
})().catch(e => { console.error(e); process.exit(1); });
