// Browser check of the chat-first UI at desktop, tablet and phone widths (Workflow D).
//
//   node tools/ui_browser_check.js --url http://127.0.0.1:8501 --out /path/to/screenshots [--company "Dow"]
//       [--question "..."] [--company-question "..."] [--label mock|live] [--only desktop|tablet|mobile]
//
// Needs Playwright with Chromium (`require('playwright')`). For every viewport it walks the same visitor
// journey against a running `streamlit run app/main.py` (mock or live backend) and records measurements:
//   1. first visit: the assistant is the landing page and the composer is locked until the advisory is accepted;
//   2. accepting the advisory unlocks the composer, which stays pinned to the bottom of the viewport;
//   3. an industry-wide question is answered without choosing a company, with sources under the answer;
//   4. Scope & filters stays reachable; a company is picked and a company question asked;
//   5. New chat empties the conversation;
//   6. sidebar navigation opens the coverage dashboard (on a phone the drawer starts closed and closes after the tap);
//   7. layout: no horizontal overflow, no chat message wider than the viewport, 44px touch targets on a phone.
// It writes one screenshot per step and `results.json`; the exit code is 1 when any check failed.
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium, devices } = require('playwright');

const args = process.argv.slice(2);
const opt = (name, fallback) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 && args[i + 1] ? args[i + 1] : fallback;
};
const URL = opt('url', 'http://127.0.0.1:8501');
const OUT = opt('out', path.join(process.cwd(), 'ui-screenshots'));
const LABEL = opt('label', 'mock');
const QUESTION = opt('question', 'What environmental and regulatory risks do chemical companies describe?');
const COMPANY = opt('company', '');
const COMPANY_QUESTION = opt('company-question', 'What are the main risk factors this company describes?');
const WAIT_ANSWER_MS = Number(opt('answer-timeout', '120000'));
const ONLY = opt('only', ''); // desktop | tablet | mobile: run one viewport

// The phone and the tablet use real device user agents: Streamlit decides from the user agent (not the width)
// whether its navigation closes the sidebar drawer after a tap, so a desktop browser resized to 390px would
// not show what a phone shows.
const IPHONE = devices['iPhone 13']; // 390 x 844
const IPAD = devices['iPad (gen 7)'];
const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900, phone: false, context: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 } },
  { name: 'tablet', width: 820, height: 1180, phone: false, context: { viewport: { width: 820, height: 1180 }, deviceScaleFactor: 2, userAgent: IPAD.userAgent, isMobile: true, hasTouch: true } },
  { name: 'mobile', width: 390, height: 844, phone: true, context: { viewport: IPHONE.viewport, userAgent: IPHONE.userAgent, deviceScaleFactor: IPHONE.deviceScaleFactor, isMobile: true, hasTouch: true } },
];

async function settle(page, ms = 900) {
  // Streamlit re-runs the script after every interaction; wait until it reports idle.
  await page.waitForTimeout(ms);
  await page.waitForFunction(() => !document.querySelector('[data-testid="stStatusWidget"]'), null, { timeout: 60000 }).catch(() => {});
  await page.waitForTimeout(350);
}

async function layout(page) {
  return page.evaluate(() => {
    const vw = window.innerWidth;
    const doc = document.documentElement;
    const messages = [...document.querySelectorAll('[data-testid="stChatMessage"]')].map((m) => m.getBoundingClientRect());
    const composer = document.querySelector('[data-testid="stChatInput"]');
    const box = composer ? composer.getBoundingClientRect() : null;
    return {
      viewport: [vw, window.innerHeight],
      scrollWidth: doc.scrollWidth,
      horizontalOverflow: doc.scrollWidth > vw + 1,
      messages: messages.length,
      clippedMessages: messages.filter((r) => r.left < -1 || r.right > vw + 1).length,
      composer: box ? { left: Math.round(box.left), right: Math.round(box.right), top: Math.round(box.top), bottom: Math.round(box.bottom), width: Math.round(box.width) } : null,
      composerInViewport: box ? box.left >= -1 && box.right <= vw + 1 && box.bottom <= window.innerHeight + 1 && box.top >= 0 : false,
    };
  });
}

async function touchTargets(page) {
  // Visible buttons in the main chat area and the composer's send button.
  return page.evaluate(() => {
    const out = [];
    const nodes = document.querySelectorAll(
      '[data-testid="stMainBlockContainer"] button, [data-testid="stBottomBlockContainer"] button, [data-testid="stChatInputSubmitButton"]'
    );
    for (const b of nodes) {
      const r = b.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      const style = getComputedStyle(b);
      if (style.visibility === 'hidden' || style.display === 'none') continue;
      const text = (b.innerText || b.getAttribute('aria-label') || b.getAttribute('data-testid') || '').replace(/\s+/g, ' ').trim().slice(0, 40);
      out.push({ text, w: Math.round(r.width), h: Math.round(r.height) });
    }
    return out;
  });
}

async function sidebarOpen(page) {
  // Open means on screen: a collapsed sidebar is translated off the left edge.
  return page.evaluate(() => {
    const s = document.querySelector('[data-testid="stSidebar"]');
    if (!s) return false;
    const r = s.getBoundingClientRect();
    return r.width > 50 && r.right > 50 && r.left > -10;
  });
}

async function popoverOpen(page) {
  return (await page.locator('[data-testid="stPopoverBody"]').count()) > 0 && (await page.locator('[data-testid="stPopoverBody"]').first().isVisible());
}

async function run(viewport, browser) {
  const dir = path.join(OUT, viewport.name);
  fs.mkdirSync(dir, { recursive: true });
  const context = await browser.newContext(viewport.context);
  const page = await context.newPage();
  const checks = [];
  const consoleErrors = [];
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text().slice(0, 200)); });
  const check = (name, ok, detail) => { checks.push({ name, ok: Boolean(ok), detail: detail === undefined ? null : detail }); };
  const shot = async (name) => { await page.screenshot({ path: path.join(dir, `${name}.png`) }); };

  // 1. first visit -----------------------------------------------------------------------------
  await page.goto(URL, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('[data-testid="stChatInput"]', { timeout: 90000 });
  await settle(page, 1500);
  const composer = page.locator('[data-testid="stChatInputTextArea"]');
  check('landing page is the assistant (composer present)', (await composer.count()) === 1);
  check('composer is locked before the advisory is accepted', await composer.isDisabled(), await composer.getAttribute('placeholder'));
  check('the advisory gate is shown in the conversation', (await page.locator('.st-key-cii-adv-res-accept button').count()) === 1);
  if (viewport.phone) check('sidebar starts closed on a phone', !(await sidebarOpen(page)));
  await shot('01-first-visit-advisory');
  let l = await layout(page);
  check('first visit: no horizontal overflow', !l.horizontalOverflow, l);

  // 2. accept the advisory -----------------------------------------------------------------------
  const agree = page.locator('.st-key-cii-adv-res-agree label').first();
  await agree.scrollIntoViewIfNeeded();
  await agree.click();
  await settle(page);
  await page.locator('.st-key-cii-adv-res-accept button').click();
  await settle(page, 1500);
  check('composer is enabled after acceptance', await composer.isEnabled(), await composer.getAttribute('placeholder'));
  l = await layout(page);
  check('composer is pinned inside the viewport', l.composerInViewport, l.composer);
  check('composer is at the bottom of the viewport', l.composer && l.composer.bottom > l.viewport[1] * 0.8, { composer: l.composer, viewport: l.viewport });
  check('after acceptance: no horizontal overflow', !l.horizontalOverflow, l);
  await shot('02-chat-ready');

  // 3. industry-wide question --------------------------------------------------------------------
  const ask = async (text) => {
    const before = await page.locator('[data-testid="stChatMessage"]').count();
    await composer.fill(text);
    await composer.press('Enter');
    await page.waitForFunction((n) => document.querySelectorAll('[data-testid="stChatMessage"]').length >= n + 2, before, { timeout: WAIT_ANSWER_MS }).catch(() => {});
    // wait for the run status to finish
    // The live assistant labels a running answer "Researching..." (the mock answers at once), so that word must
    // be waited out too; otherwise the journey moves on while the answer is still running (live run 2026-11-30).
    await page.waitForFunction(() => !document.querySelector('[data-testid="stStatusWidget"]') && ![...document.querySelectorAll('[data-testid="stExpander"] summary, [data-testid="stStatus"]')].some((e) => /Working|Searching|Planning|Reading|Thinking|Queued|Running|Researching/i.test(e.innerText)), null, { timeout: WAIT_ANSWER_MS }).catch(() => {});
    await settle(page, 1200);
  };
  await ask(QUESTION);
  const answerText = await page.locator('.st-key-cii-chat').innerText();
  check('industry-wide question answered without choosing a company', /Sources|source/i.test(answerText) || /Limitations|not enough|unavailable|insufficient/i.test(answerText), answerText.slice(0, 300));
  const sources = await page.locator('.st-key-cii-chat a[href*="sec.gov"]').count();
  const sourcesHeading = /Sources\s*·\s*\d+ citation/.test(answerText);
  // The mock backend's fixture documents are fictional and carry no SEC URL; a live backend must link to sec.gov.
  check('sources are listed under the answer', sourcesHeading || /Limitations|not enough|insufficient/i.test(answerText), { sourcesHeading, secLinks: sources });
  if (LABEL !== 'mock' && sourcesHeading) check('sources link to sec.gov', sources > 0, { secLinks: sources });
  l = await layout(page);
  check('answer: no horizontal overflow', !l.horizontalOverflow, l);
  check('answer: no chat message is clipped', l.clippedMessages === 0, { messages: l.messages, clipped: l.clippedMessages });
  check('answer: composer still pinned inside the viewport', l.composerInViewport, l.composer);
  await shot('03-industry-answer');
  // No full-page screenshot in the middle of the journey: under phone emulation Playwright resizes the page for
  // it, and the next tap then jumps back to the end of the conversation (measured; a visitor's own scrolling and
  // a browser's viewport resize do not). The one full-page screenshot is the journey's last action.

  // 4. scope and filters, company question ---------------------------------------------------------
  const menu = page.locator('.st-key-cii-res-menu button:visible').first();
  check('Scope & filters is reachable', (await menu.count()) === 1 && (await menu.isVisible()));
  await menu.scrollIntoViewIfNeeded();
  await menu.click();
  await settle(page);
  await shot('04-scope-and-filters');
  l = await layout(page);
  check('scope menu: no horizontal overflow', !l.horizontalOverflow, l);
  let picked = null;
  // The popover first renders grey skeletons and replaces them with its widgets a moment later; the status
  // widget does not cover that, so wait for the skeletons to go (measured on the live app: about 2 s).
  await page.waitForFunction(() => !document.querySelector('[data-testid="stPopoverBody"] [data-testid="stSkeleton"]'), null, { timeout: 30000 }).catch(() => {});
  const picker = page.locator('[data-testid="stPopoverBody"] [data-testid="stMultiSelect"] input').first();
  if (await picker.count()) {
    await picker.click();
    if (COMPANY) await picker.fill(COMPANY);
    await page.waitForTimeout(900);
    // The first entry of a Streamlit multiselect is "Select all": pick the first company instead.
    const option = page.locator('[role="option"]').filter({ hasNotText: /^Select all/i }).first();
    if (await option.count()) {
      picked = (await option.innerText()).trim().slice(0, 80);
      await option.click();
      await settle(page);
    }
  }
  check('a company can be picked from Scope & filters', Boolean(picked), picked);
  await shot('05-company-picked');
  // Close the menu the way a visitor does: tap its button again.
  for (let attempt = 0; attempt < 3 && (await popoverOpen(page)); attempt += 1) {
    await page.keyboard.press('Escape');
    await page.waitForTimeout(400);
    if (await popoverOpen(page)) await menu.click({ force: true });
    await settle(page);
  }
  check('Scope & filters closes again', !(await popoverOpen(page)));
  await ask(COMPANY_QUESTION);
  l = await layout(page);
  check('company question: no horizontal overflow', !l.horizontalOverflow, l);
  check('company question: no chat message is clipped', l.clippedMessages === 0, { messages: l.messages, clipped: l.clippedMessages });
  check('company question: two exchanges in the conversation', l.messages >= 4, { messages: l.messages });
  // Show the company exchange itself: bring the visitor's last question to the top of the viewport.
  await page.evaluate(() => {
    const asked = [...document.querySelectorAll('[class*="st-key-cii-msg-user-"]')].pop();
    if (asked) asked.scrollIntoView({ block: 'start' });
  });
  await page.waitForTimeout(400);
  await shot('06-company-answer');
  if (viewport.phone) {
    const targets = await touchTargets(page);
    // Controls a visitor taps: labelled buttons. Inline help icons and chip removers inside a field are not counted.
    const small = targets.filter((t) => t.h < 44 && /[A-Za-z]{3,}/.test(t.text) && !/^(help|close|clear|open|stTooltip)/i.test(t.text));
    check('phone: buttons are at least 44px tall', small.length === 0, { checked: targets.length, small: small.slice(0, 8) });
  }

  // 5. new chat ----------------------------------------------------------------------------------
  const newChat = page.locator('.st-key-cii-res-clear button:visible').first();  // the first match is a zero-size tooltip wrapper
  if (await newChat.count()) {
    await newChat.scrollIntoViewIfNeeded();
    await newChat.click();
    await settle(page, 1200);
    l = await layout(page);
    check('New chat empties the conversation', l.messages === 0, { messages: l.messages });
  } else {
    check('New chat control is present', false);
  }
  await shot('07-new-chat');

  // 6. sidebar navigation to the dashboard -----------------------------------------------------------
  if (!(await sidebarOpen(page))) {
    const open = page.locator('[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] button').first();
    await open.click();
    await settle(page);
  }
  check('sidebar navigation is available', await sidebarOpen(page));
  await shot('08-sidebar');
  await page.locator('[data-testid="stSidebarNav"] a', { hasText: 'Coverage dashboard' }).first().click();
  await page.waitForSelector('[class*="st-key-cii-kpi-eligible"]', { timeout: 60000 });
  await settle(page, 1500);
  if (viewport.phone) check('phone: the drawer closes after navigation', !(await sidebarOpen(page)));
  const tiles = await page.evaluate(() => {
    const read = (key) => {
      const el = document.querySelector(`[class*="st-key-cii-kpi-${key}"]`);
      return el ? el.innerText.replace(/\s+/g, ' ').trim() : null;
    };
    return { discovered: read('discovered'), eligible: read('eligible'), ingested: read('ingested'), searchable: read('searchable'), research: read('research') };
  });
  check('dashboard shows eligible, ingested and searchable companies', Boolean(tiles.eligible && tiles.ingested && tiles.searchable), tiles);
  l = await layout(page);
  check('dashboard: no horizontal overflow', !l.horizontalOverflow, l);
  await shot('09-dashboard');
  await page.screenshot({ path: path.join(dir, '09-dashboard-full.png'), fullPage: true });

  await context.close();
  return { viewport, label: LABEL, checks, tiles, consoleErrors: consoleErrors.slice(0, 10) };
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const results = [];
  for (const viewport of VIEWPORTS.filter((v) => !ONLY || v.name === ONLY)) {
    try {
      results.push(await run(viewport, browser));
    } catch (error) {
      results.push({ viewport, label: LABEL, checks: [{ name: 'journey completed', ok: false, detail: String(error).slice(0, 2500) }] });
    }
  }
  await browser.close();
  fs.writeFileSync(path.join(OUT, 'results.json'), JSON.stringify({ url: URL, generated: new Date().toISOString(), results }, null, 1));
  let failed = 0;
  for (const r of results) {
    const bad = r.checks.filter((c) => !c.ok);
    failed += bad.length;
    console.log(`${r.viewport.name} ${r.viewport.width}px: ${r.checks.length - bad.length}/${r.checks.length} checks passed`);
    for (const c of bad) console.log(`  FAILED ${c.name}: ${JSON.stringify(c.detail).slice(0, 300)}`);
  }
  process.exit(failed ? 1 : 0);
})();
