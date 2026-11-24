// UI-03 browser verification. Usage: node verify.js <probeUrl> <demoUrl> <outDir> [label]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const AXE = fs.readFileSync(path.join(__dirname, 'node_modules/axe-core/axe.min.js'), 'utf8');
const [probeUrl, demoUrl, outDir, label = 'after'] = process.argv.slice(2);
const VIEWPORTS = { desktop: { width: 1440, height: 900 }, tablet: { width: 834, height: 1112 }, mobile: { width: 390, height: 844 } };

async function settle(pg) {
  await pg.waitForTimeout(400);
  for (let i = 0; i < 60; i++) {
    const running = await pg.evaluate(() => !!document.querySelector('[data-testid="stStatusWidget"]'));
    if (!running) break;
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
  const metrics = await pg.evaluate(() => {
    const main = document.querySelector('[data-testid="stMain"]');
    return {
      pageOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      mainOverflow: main ? main.scrollWidth - main.clientWidth : null,
      exceptions: document.querySelectorAll('[data-testid="stException"]').length,
    };
  });
  return { state, axe, ...metrics };
}

async function ask(pg, text) {
  const before = await pg.locator('[class*="st-key-cii-disclaimer-"]').count();
  const box = pg.locator('textarea[data-testid="stChatInputTextArea"]');
  await box.fill(text);
  await box.press('Enter');
  await pg.waitForFunction(n => document.querySelectorAll('[class*="st-key-cii-disclaimer-"]').length > n, before, { timeout: 30000 });
  await settle(pg);
}

(async () => {
  const browser = await chromium.launch();
  const results = { label, states: [], checks: {}, console: [], notFound: [] };
  for (const [vp, size] of Object.entries(VIEWPORTS)) {
    const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: vp === 'desktop' ? 2 : 1 });
    const pg = await ctx.newPage();
    pg.on('response', r => { if (r.status() === 404) results.notFound.push(new URL(r.url()).pathname); });
    pg.on('console', m => { if (m.type() === 'error') results.console.push(`${vp}: ${m.text().slice(0, 160)}`); });

    // ---- probe app (live mode, crafted envelopes, hostile issuer name) ----
    await pg.goto(probeUrl); await pg.waitForSelector('textarea[data-testid="stChatInputTextArea"]', { timeout: 60000 }); await settle(pg);
    await pg.locator('.st-key-cii-ctx-scope button', { hasText: 'Catalogue' }).click(); await settle(pg);
    await ask(pg, 'badge question');
    await ask(pg, 'abstain question');
    await ask(pg, 'refuse question');
    const c = await pg.evaluate(() => {
      const bodies = [...document.querySelectorAll('[class*="st-key-cii-answer-body-"]')];
      const statusBoxes = [...document.querySelectorAll('[class*="st-key-cii-glass-secondary-status-"], [class*="st-key-cii-glass-secondary-refusal-"]')];
      const links = [...document.querySelectorAll('a[href*="sec.gov/Archives"]')].map(a => ({ href: a.href, target: a.target, rel: a.rel }));
      const headings = [...document.querySelectorAll('h3')].map(h => h.textContent.trim().toLowerCase());
      return {
        answerBodies: bodies.length,
        badgesInAnswerBody: bodies.reduce((n, b) => n + b.querySelectorAll('.stMarkdownBadge').length, 0),
        iconsInAnswerBody: bodies.reduce((n, b) => n + b.querySelectorAll('span[role="img"]').length, 0),
        emojiInAnswerBody: bodies.some(b => /✅/u.test(b.innerText)),
        answerBodyText: bodies.map(b => b.innerText.replace(/⁠/g, '')).join(' | ').slice(0, 200),
        markerSpans: bodies.reduce((n, b) => n + b.querySelectorAll('.stMarkdownColoredText').length, 0),
        secLinks: links,
        failedValidationCaptions: (document.body.innerText.match(/SEC link failed validation/g) || []).length,
        freshnessHeadings: headings.filter(h => h.startsWith('data freshness')).length,
        warningHeadings: headings.filter(h => h.startsWith('warnings')).length,
        sourcesHeadings: headings.filter(h => h.startsWith('sources')).length,
        partialNote: document.body.innerText.includes('ended before a complete answer was written'),
        refusalText: document.body.innerText.includes('I cannot recommend buying or selling securities.'),
        retryButtons: [...document.querySelectorAll('button')].filter(b => b.innerText.trim().endsWith('Retry')).length,
        statusBoxes: statusBoxes.length,
      };
    });
    results.checks[`${vp}:probe-research`] = c;
    results.states.push(await audit(pg, `${vp}:probe-research(3 answers)`));
    if (vp === 'desktop') {
      const turns = pg.locator('[class*="st-key-cii-turn-"]');
      await turns.nth(0).screenshot({ path: path.join(outDir, `${label}-completed-answer-with-model-badges.jpg`), type: 'jpeg', quality: 80 });
      await turns.nth(1).screenshot({ path: path.join(outDir, `${label}-abstained-answer.jpg`), type: 'jpeg', quality: 80 });
    }
    // hostile issuer name in the selection card (select via picker search)
    await pg.locator('.st-key-cii-ctx-picker input').click();
    await pg.keyboard.type('Evil');
    await pg.waitForTimeout(500);
    await pg.keyboard.press('Enter'); await settle(pg);
    await pg.keyboard.press('Escape'); await settle(pg);
    results.checks[`${vp}:hostile-name-card`] = await pg.evaluate(() => {
      const cards = [...document.querySelectorAll('[class*="st-key-cii-sel-card-"]')];
      const t = cards.map(c => c.innerText.replace(/⁠/g, '')).join(' | ');
      return { cards: cards.length, literal: t.includes(':green-badge[Verified]') && t.includes('*Corp*'),
               badgesInNameLines: cards.reduce((n, c) => n + [...c.querySelectorAll('strong')].reduce((m, s) => m + s.querySelectorAll('.stMarkdownBadge, span[role="img"]').length, 0), 0) };
    });
    results.states.push(await audit(pg, `${vp}:probe-research+hostile-selection`));
    // settings in live mode: no persistence claim
    await pg.goto(probeUrl.replace(/\/$/, '') + '/settings'); await pg.waitForSelector('.st-key-cii-glass-primary-boundaries', { timeout: 60000 }); await settle(pg);
    results.checks[`${vp}:live-settings`] = await pg.evaluate(() => ({ memoryOnlyClaim: /memory only|nothing is persisted/.test(document.querySelector('.st-key-cii-glass-primary-boundaries').innerText) }));
    results.states.push(await audit(pg, `${vp}:probe-settings(live)`));

    // ---- standard demo app ----
    await pg.goto(demoUrl); await pg.waitForSelector('textarea[data-testid="stChatInputTextArea"]', { timeout: 60000 }); await settle(pg);
    await pg.locator('.st-key-cii-ctx-scope button', { hasText: 'Industry' }).click(); await settle(pg);
    await ask(pg, 'Which issuers disclose restructuring or cost-reduction programs?');
    results.checks[`${vp}:demo-industry`] = await pg.evaluate(() => ({ citesD37: /\bD-\d{2}\b/.test(document.body.innerText), cap: document.body.innerText.includes('12 of 14 research-ready issuers') }));
    results.states.push(await audit(pg, `${vp}:demo-research(industry answer)`));
    for (const slug of ['catalogue', 'sources', 'history', 'financials', 'comparison', 'settings']) {
      await pg.goto(demoUrl.replace(/\/$/, '') + '/' + slug); await pg.waitForSelector('.st-key-cii-footer', { timeout: 60000 }); await settle(pg);
      if (slug === 'catalogue') {
        results.states.push(await audit(pg, `${vp}:demo-catalogue`));
        await pg.locator('.st-key-cat-class [aria-label="Clear all"]').first().click(); await settle(pg);
        results.checks[`${vp}:catalogue-empty-filter`] = await pg.evaluate(() => ({ message: document.body.innerText.includes('Category has no value selected'), grids: document.querySelectorAll('[data-testid="stDataFrame"]').length }));
        results.states.push(await audit(pg, `${vp}:demo-catalogue(empty Category)`));
      } else if (slug === 'sources') {
        const shown = await pg.evaluate(() => (document.body.innerText.match(/Filings · (\d+)/) || [])[1]);
        await pg.locator('.st-key-src-acc input').fill('0099000101-26'); await pg.locator('.st-key-src-acc input').press('Enter'); await settle(pg);
        results.checks[`${vp}:sources`] = await pg.evaluate(s => ({ heading: s, warning: document.body.innerText.includes('accession filter is not applied') }), shown);
        results.states.push(await audit(pg, `${vp}:demo-sources(malformed accession)`));
      } else {
        if (slug === 'history') results.checks[`${vp}:demo-history`] = await pg.evaluate(() => ({ demoClaim: document.body.innerText.includes('In this demo, history is kept in memory only') }));
        results.states.push(await audit(pg, `${vp}:demo-${slug}`));
      }
    }
    await ctx.close();
  }
  await browser.close();
  fs.writeFileSync(path.join(outDir, `${label}-results.json`), JSON.stringify(results, null, 1));
  console.log(JSON.stringify({ states: results.states.length, violations: results.states.filter(s => s.axe.length).map(s => [s.state, s.axe]), overflow: results.states.filter(s => s.pageOverflow || s.mainOverflow).map(s => [s.state, s.pageOverflow, s.mainOverflow]), exceptions: results.states.filter(s => s.exceptions).map(s => s.state), console: results.console.length, notFound: [...new Set(results.notFound)] }, null, 1));
})().catch(e => { console.error(e); process.exit(1); });
