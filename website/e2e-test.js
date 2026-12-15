const { chromium } = require('playwright');
const crypto = require('crypto');
const OUT = process.argv[2] || require('fs').mkdtempSync(require('os').tmpdir() + '/cg-shots-'), BASE = 'http://127.0.0.1:8099/';
const SECRET = 'test-secret-test-secret-test-secret-123';
const fails = []; const ok = (c, m) => { if (!c) fails.push(m); console.log((c ? 'PASS ' : 'FAIL ') + m); };
async function botPost(msg) {
  const raw = JSON.stringify({ ...msg, ts: Math.floor(Date.now() / 1000) });
  const sig = crypto.createHmac('sha256', SECRET).update(raw).digest('hex');
  const r = await fetch(BASE + 'api/bot.php', { method: 'POST', body: raw, headers: { 'X-Signature': sig, 'Content-Type': 'application/json' } });
  return r.json();
}
async function noOverflow(page, tag) {
  const w = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: innerWidth }));
  ok(w.sw <= w.iw, `${tag}: no horizontal scroll (${w.sw} <= ${w.iw})`);
}
(async () => {
  const browser = await chromium.launch();
  for (const vp of [{ w: 360, h: 640 }, { w: 390, h: 844 }, { w: 1440, h: 900 }]) {
    const tag = `${vp.w}x${vp.h}`;
    const ctx = await browser.newContext({ viewport: { width: vp.w, height: vp.h }, deviceScaleFactor: 1, hasTouch: vp.w < 500 });
    const page = await ctx.newPage(); const errs = [];
    page.on('pageerror', e => errs.push(e.message)); page.on('console', m => { if (m.type() === 'error') errs.push(m.text()) });
    await page.goto(BASE, { waitUntil: 'networkidle' });
    await page.screenshot({ path: `${OUT}/hero-${tag}.png` });
    await noOverflow(page, tag + ' page');
    await page.screenshot({ path: `${OUT}/full-${tag}.png`, fullPage: true });
    // open Cho‘g‘ burger, remove cheese + pickle
    await page.click('.dish[data-k="1-0"]'); await page.waitForTimeout(700);
    const sh = await page.$eval('#dishSheet', e => { const r = e.getBoundingClientRect(); return { t: r.top, b: r.bottom, l: r.left, r: r.right } });
    ok(sh.t >= -1 && sh.b <= vp.h + 1 && sh.l >= -1 && sh.r <= vp.w + 1, `${tag}: dish sheet fits screen ${JSON.stringify(sh)}`);
    await noOverflow(page, tag + ' dish open');
    await page.screenshot({ path: `${OUT}/dish-${tag}.png` });
    await page.click('[data-ing="2"]'); await page.click('[data-ing="3"]'); await page.waitForTimeout(900);
    await page.screenshot({ path: `${OUT}/dish-removed-${tag}.png` });
    ok(await page.$eval('[data-ing="2"]', e => e.getAttribute('aria-pressed')) === 'false', `${tag}: cheese chip off`);
    ok(await page.$('.ingb.fx') !== null, `${tag}: bun is locked`);
    await page.click('#qPlus'); await page.click('#dAdd'); await page.waitForTimeout(500);
    ok(await page.textContent('#cnt') === '2', `${tag}: cart count 2`);
    // hot dog plain + a drink
    await page.click('.dish[data-k="0-2"]'); await page.waitForTimeout(600); await page.screenshot({ path: `${OUT}/hotdog-${tag}.png` }); await page.click('#dAdd'); await page.waitForTimeout(450);
    await page.click('.dish[data-k="6-0"]'); await page.waitForTimeout(600); await page.screenshot({ path: `${OUT}/drink-${tag}.png` }); await page.click('#dAdd'); await page.waitForTimeout(450);
    await page.reload({ waitUntil: 'networkidle' });
    ok(await page.textContent('#cnt') === '4', `${tag}: cart kept after reload`);
    await page.click('#openCart'); await page.waitForTimeout(600);
    await noOverflow(page, tag + ' cart open');
    await page.screenshot({ path: `${OUT}/cart-${tag}.png` });
    const mods = await page.textContent('#cartBody .mods');
    ok(/pishloq/i.test(mods) && /bodring/i.test(mods), `${tag}: cart line shows removed ingredients: ${mods}`);
    const href = await page.getAttribute('#goBot', 'href');
    ok(href === 'https://t.me/chogburgerbot?start=c102021601_acd', `${tag}: bot link ${href}`);
    const tot = await page.textContent('.tot');
    ok(/81\s000/.test(tot.replace(/ /g, ' ')), `${tag}: total ${tot}`);
    await page.click('#cartBody [data-q="1-0.cd"][data-d="1"]');
    ok(await page.textContent('#cnt') === '5', `${tag}: + works`);
    await page.click('#cartBody [data-rm="6-0"]');
    ok(await page.textContent('#cnt') === '4', `${tag}: remove works`);
    // edit line: put cheese back -> merges into new key
    await page.click('#cartBody [data-edit="1-0.cd"]'); await page.waitForTimeout(600);
    await page.click('[data-ing="2"]'); await page.click('#dAdd'); await page.waitForTimeout(700);
    const keys = await page.evaluate(() => JSON.parse(localStorage.getItem('cg_cart')));
    ok(JSON.stringify(keys) === JSON.stringify({ '1-0.d': 3, '0-2': 1 }), `${tag}: edit line ${JSON.stringify(keys)}`);
    await page.keyboard.press('Escape'); await page.waitForTimeout(500);
    // search
    await page.fill('#q', 'qazi'); const vis = await page.$$eval('.dish:not([hidden])', a => a.length);
    ok(vis === 3, `${tag}: search "qazi" finds ${vis}`); await page.fill('#q', '');
    // language
    await page.click('[data-l="ru"]'); ok((await page.textContent('#menuT')).includes('едим'), `${tag}: russian`);
    await page.click('[data-l="en"]'); await page.click('[data-l="uz"]');
    ok(errs.length === 0, `${tag}: no page errors ${errs.join(' | ')}`);
    await ctx.close();
  }
  // landscape phone: dish sheet must fit
  { const ctx = await browser.newContext({ viewport: { width: 640, height: 360 }, hasTouch: true }); const page = await ctx.newPage();
    await page.goto(BASE, { waitUntil: 'networkidle' }); await page.click('.dish[data-k="5-0"]'); await page.waitForTimeout(800);
    const sh = await page.$eval('#dishSheet', e => { const r = e.getBoundingClientRect(); return { t: r.top, b: r.bottom } });
    ok(sh.t >= -1 && sh.b <= 361, `640x360 landscape: dish sheet fits ${JSON.stringify(sh)}`);
    const add = await page.$eval('#dAdd', e => { const r = e.getBoundingClientRect(); return r.bottom <= innerHeight && r.top >= 0 });
    ok(add, '640x360: add button visible');
    await noOverflow(page, '640x360');
    await page.screenshot({ path: `${OUT}/landscape-640x360.png` }); await ctx.close(); }
  // login + loyalty
  { const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } }); const page = await ctx.newPage(); const errs = [];
    page.on('pageerror', e => errs.push(e.message));
    await page.goto(BASE, { waitUntil: 'networkidle' });
    await page.click('#acctBtn'); await page.waitForSelector('#tgLogin');
    const url = await page.getAttribute('#tgLogin', 'href'); const nonce = url.split('start=L')[1];
    ok(/^[a-f0-9]{32}$/.test(nonce), 'login link has nonce');
    await page.evaluate(() => document.getElementById('tgLogin').removeAttribute('target'));
    await page.$eval('#tgLogin', a => a.href = 'javascript:void 0');
    await page.click('#tgLogin');
    const tg = 555001, now = Math.floor(Date.now() / 1000), day = 86400;
    ok((await botPost({ kind: 'login', tg_id: tg, nonce, phone: '+998901234567', name: 'Test' })).ok === true, 'bot login accepted');
    for (let i = 0; i < 4; i++) await botPost({ kind: 'order', tg_id: tg, order: { id: 100 + i, status: 'done', total: 60000, type: 'p', branch: 'Piyozpaya', lines: [['Cho‘g‘ burger', 2, 30000]], created: now - (i + 1) * day } });
    await botPost({ kind: 'order', tg_id: tg, order: { id: 110, status: 'done', total: 20000, type: 'd', branch: 'Piyozpaya', lines: [['Hot Dog', 1, 13000]], created: now } });
    await page.waitForFunction(() => document.querySelector('#acctBody .acc-p'), null, { timeout: 8000 });
    const stamps = await page.$$eval('#loy .stamp.on', a => a.length);
    ok(stamps === 4, `loyalty card shows 4 stamps (got ${stamps})`);
    await page.screenshot({ path: `${OUT}/account-390.png` });
    await botPost({ kind: 'order', tg_id: tg, order: { id: 111, status: 'done', total: 52000, type: 'p', branch: 'Piyozpaya', lines: [['Americano', 1, 40000]], created: now } });
    await page.keyboard.press('Escape'); await page.reload({ waitUntil: 'networkidle' }); await page.waitForTimeout(900);
    ok(await page.$$eval('#loy .stamp.on', a => a.length) === 5 && await page.$('#loy.ready') !== null, 'loyalty ready at 5 stamps');
    await page.screenshot({ path: `${OUT}/loyalty-ready-390.png` });
    await page.setViewportSize({ width: 1440, height: 900 }); await page.waitForTimeout(400); await page.screenshot({ path: `${OUT}/loyalty-ready-1440.png` });
    ok(errs.length === 0, 'login flow: no page errors ' + errs.join(' | '));
    await ctx.close(); }
  // reduced motion + keyboard focus
  { const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, reducedMotion: 'reduce' }); const page = await ctx.newPage(); const errs = [];
    page.on('pageerror', e => errs.push(e.message));
    await page.goto(BASE, { waitUntil: 'networkidle' });
    for (let i = 0; i < 14; i++) await page.keyboard.press('Tab');
    const f = await page.evaluate(() => { const e = document.activeElement; return e && getComputedStyle(e).outlineStyle });
    ok(f === 'solid', 'keyboard focus is visible (' + f + ')');
    await page.focus('.dish[data-k="3-3"]'); await page.keyboard.press('Enter'); await page.waitForTimeout(400);
    ok(await page.$eval('#dishSheet', e => !e.hidden), 'dish opens with keyboard');
    await page.screenshot({ path: `${OUT}/reduced-lavash.png` });
    await page.keyboard.press('Escape'); await page.waitForTimeout(300);
    ok(await page.$eval('#dishSheet', e => e.hidden), 'Escape closes sheet');
    ok(errs.length === 0, 'reduced motion: no errors ' + errs.join(' | '));
    await ctx.close(); }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nALL PASSED');
})();
