// Browser acceptance for issue #94 (开放平台 and 使用说明): the two new pages of the sidebar, against the real
// cloud app of this checkout. A key made on the page really opens the cloud's open platform; what is
// shared is what a third party then reads; switching it off removes it there.
//   node tests/open_platform_browser.cjs <fixture-config.json> [screenshot-dir]
// Fixture: tests/open_platform_browser_fixture.py (a fresh state directory; NEUXMIND_MAIL_DEV_ECHO=1).
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app.
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const {gateSignIn} = require('./gate_helper.cjs');
const crypto = require('crypto');
const fs = require('fs');

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || process.env.BRAIN_QA_CONFIG || '/tmp/neuxmind-open-platform-ui.json'));
  const shots = process.argv[3] || 'artifacts';
  fs.mkdirSync(shots, {recursive: true});
  const browser = await engine.launch(engine.name() === 'chromium' ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const context = await browser.newContext({viewport: {width: 1440, height: 900}});
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const step = name => console.log('  ✓ ' + name);
  const tell = async path => { const r = await fetch(cfg.control + path); check(r.ok, 'control ' + path); return r.json(); };
  const thirdParty = (key, path) => tell(`/read?key=${encodeURIComponent(key)}&path=${encodeURIComponent(path)}`);
  const main = page.locator('#main'), op = main.locator('[data-op]'), dialog = page.locator('#dialog');
  const words = async locator => (await locator.innerText()).replace(/\s+/g, ' ').trim();
  const shot = name => page.screenshot({path: `${shots}/open-platform-${engine.name()}-${name}.png`, fullPage: true});
  const noSidewaysScroll = async what => {
    const wide = await page.evaluate(() => { const m = document.querySelector('main'); return m.scrollWidth - m.clientWidth; });
    check(wide <= 1, `${what}: the page scrolls sideways by ${wide}px`);
  };
  const until = async (what, probe, ms = 15000) => {
    const end = Date.now() + ms;
    for (;;) { const got = await probe(); if (got) return got; if (Date.now() > end) throw Error('waited in vain for ' + what); await page.waitForTimeout(250); }
  };

  await page.goto(cfg.url);
  await gateSignIn(page, {name: 'Open', email: `open-${crypto.randomBytes(4).toString('hex')}@example.test`, password: 'Aa1-' + crypto.randomBytes(8).toString('hex')});
  await main.locator('.page-head').first().waitFor();

  // 1. The sidebar: two more pages at the end, each with its own picture, and still no hidden scroll.
  const nav = await page.locator('#navigation a').evaluateAll(links => links.map(a => ({text: a.innerText.trim(), href: a.getAttribute('href'), path: a.querySelector('path')?.getAttribute('d')})));
  check(nav.length === 17, 'the sidebar has 17 pages: ' + nav.map(n => n.text));
  check(nav.at(-2).text === '开放平台' && nav.at(-2).href === '#open-platform' && nav.at(-1).text === '使用说明' && nav.at(-1).href === '#guide', 'the two new pages are the last two: ' + nav.slice(-3).map(n => n.text));
  check(new Set(nav.map(n => n.path)).size === nav.length, 'every page has its own picture');
  const fits = await page.evaluate(() => { const side = document.querySelector('#sidebar'), last = [...document.querySelectorAll('#navigation a')].at(-1).getBoundingClientRect();
    const scroller = [side, ...side.querySelectorAll('*')].find(el => el.scrollHeight > el.clientHeight + 1 && getComputedStyle(el).overflowY !== 'visible'); return {scroller: scroller ? scroller.className || scroller.id : '', bottom: last.bottom, height: innerHeight}; });
  check(!fits.scroller && fits.bottom <= fits.height, 'at 1440×900 every sidebar item is visible without scrolling: ' + JSON.stringify(fits));
  step('the sidebar ends with 开放平台 and 使用说明, all 17 items fit');

  // 2. 使用说明: a chapter for every page, the first one open, each chapter opens.
  await page.locator('#navigation a[href="#guide"]').click();
  await main.locator('.gd-chapter').waitFor();
  check((await words(main.locator('.page-head h1'))) === '使用说明' && (await words(main.locator('.page-head .eyebrow'))) === 'USER GUIDE', 'the page is titled as the sidebar calls it');
  const toc = await main.locator('.gd-toc-item').evaluateAll(items => items.map(b => ({id: b.dataset.id, text: b.innerText.replace(/\s+/g, ' ').trim()})));
  check(toc.length === 17 && toc[0].id === 'start' && toc.at(-1).id === 'open-platform', 'the chapters: ' + toc.map(t => t.id));
  for (const item of nav.slice(0, -2)) check(toc.some(t => t.id === item.href.slice(1) && t.text.endsWith(item.text)), `no chapter for 「${item.text}」`);
  check((await main.locator('.gd-chapter').getAttribute('data-guide-chapter')) === 'start', 'the guide opens on its first chapter');
  check(await main.locator('.notice').count() === 0, 'no notice box on the guide');
  await shot('1-guide-start');
  for (const item of toc) {
    await main.locator(`.gd-toc-item[data-id="${item.id}"]`).click();
    await main.locator(`.gd-chapter[data-guide-chapter="${item.id}"]`).waitFor();
    check(item.text.endsWith(await words(main.locator('.gd-head h2'))), 'the chapter is headed with its name: ' + item.id);
    check((await words(main.locator('.gd-intro'))).length > 10 && await main.locator('.gd-section').count() >= 1, 'the chapter has an introduction and sections: ' + item.id);
    check(await main.locator('.gd-toc-item.current').count() === 1 && (await main.locator('.gd-toc-item.current').getAttribute('data-id')) === item.id, 'the list marks the open chapter: ' + await main.locator('.gd-toc-item.current').evaluateAll(els => els.map(e => e.dataset.id + '/' + e.className)));
    check((await page.evaluate(() => document.querySelector('#content-scroll').scrollTop)) === 0, 'a new chapter starts at its top: ' + item.id);
    await noSidewaysScroll('guide ' + item.id);
  }
  step('17 chapters, one per page of the sidebar plus the start and the open platform; each opens');

  // 3. A chapter leads to its page; the account menu's 「使用指南」 opens the guide, not the old dialog.
  await main.locator('.gd-toc-item[data-id="robots"]').click();
  await main.locator('.gd-head [data-action="go-robots"]').click();
  await page.waitForFunction(() => location.hash === '#robots');
  await page.evaluate(() => action('guide'));
  await main.locator('.gd-chapter[data-guide-chapter="robots"]').waitFor();          // the chapter that was open is kept
  check(!(await dialog.evaluate(d => d.open)), 'no dialog is opened for the guide');
  await main.locator('.gd-foot .gd-turn.next').click();
  await main.locator('.gd-chapter[data-guide-chapter="skills"]').waitFor();
  step('a chapter opens its page, the account menu opens the guide, 下一章 turns the page');

  // 4. The open platform chapter: the interface document, with the list the cloud serves.
  await main.locator('.page-head [data-action="guide-go"]').click();
  await main.locator('.gd-chapter[data-guide-chapter="open-platform"]').waitFor();
  const served = await (await fetch(cfg.cloud + '/api/v1/open')).json();
  const rows = await main.locator('.gd-table tbody tr').evaluateAll(trs => trs.map(tr => tr.innerText.replace(/\s+/g, ' ').trim()));
  for (const e of served.endpoints) check(rows.some(r => r.startsWith(`${e.method} ${e.path} `) && r.includes(e.title)), `the document lacks ${e.method} ${e.path}`);
  for (const s of served.scopes) check(rows.some(r => r.startsWith(s.scope + ' ')), 'the document lacks the scope ' + s.scope);
  for (const k of served.workspace_kinds) check(rows.some(r => r.startsWith(k.kind + ' ')), 'the document lacks the kind ' + k.kind);
  const code = await main.locator('pre.gd-code').evaluateAll(pres => pres.map(p => p.textContent));
  check(code.length >= 5 && code.some(c => c.includes('Authorization: Bearer')) && code.every(c => !c.includes('undefined')), 'the examples are shown as written: ' + code.length);
  check(code[0].includes('你的云平台地址'), 'not signed in to a cloud: the address is a placeholder: ' + code[0]);
  await shot('2-guide-open-platform');
  step('the open platform chapter lists every interface, scope and kind the cloud serves');

  // 5. 开放平台 without a cloud sign-in: says where to sign in.
  await main.locator('.gd-section [data-action="go-open-platform"]').click();
  await op.locator('.empty').waitFor();
  check((await words(main.locator('.page-head h1'))) === '开放平台' && (await words(main.locator('.page-head .eyebrow'))) === 'OPEN PLATFORM', 'the page is titled as the sidebar calls it');
  check(await op.locator('.empty [data-action="go-cloud"]').count() === 1, 'the empty page offers the next step');
  check(await main.locator('.page-head [data-action="op-key-new"]').count() === 0, 'no key can be made without a cloud account');
  await shot('3-open-platform-signed-out');
  step('not signed in to the cloud: the page says where to sign in');

  // 6. Signed in: the address third parties use, no key yet, sharing off.
  await tell('/cloud-login');
  await main.locator('.page-head [data-action="op-refresh"]').click();
  await op.locator('.op-address').waitFor();
  check((await words(op.locator('.op-url code'))) === cfg.cloud + '/api/v1/open', 'the address is the cloud this account is signed in to: ' + await words(op.locator('.op-url code')));
  check(await op.locator('.op-keys .empty [data-action="op-key-new"]').count() === 1, 'no key yet, with a next step');
  check((await words(op.locator('.op-share'))).includes('第三方现在看不到') && await op.locator('[data-action="op-share-on"]').count() === 1, 'sharing is off until switched on');
  check(await op.locator('.op-calls .empty [data-action="go-robots"]').count() === 1, 'no calls yet, with a next step');
  check(await main.locator('.notice').count() === 0, 'no notice box');
  step('signed in: the address, no key, sharing off, no calls');

  // 7. A key: named, given a kind, shown once, and it really opens the cloud.
  await main.locator('.page-head [data-action="op-key-new"]').click();
  await dialog.locator('form[data-op-form="key"]').waitFor();
  check(await dialog.locator('.op-preset').count() === 3 && await dialog.locator('.op-preset input:checked').getAttribute('value') === 'read', 'three kinds of key, the one that changes nothing chosen');
  await dialog.locator('[name=name]').fill('巡检调度系统');
  await dialog.locator('.op-preset', {hasText: '查询并调用技能'}).click();
  await shot('4-key-form');
  await dialog.locator('[type=submit]').click();
  await dialog.locator('[data-op-secret]').waitFor();
  const key = await dialog.locator('[data-op-secret]').innerText();
  check(/^nx_live_[A-Za-z0-9_-]{20,}$/.test(key), 'the key is shown');
  check((await words(dialog)).includes('只显示这一次'), 'the dialog says the key is shown once');
  await shot('5-key-created');
  let got = await thirdParty(key, '/open/robots');
  check(got.status === 200 && Array.isArray(got.body.robots), 'the key opens the open platform: ' + JSON.stringify(got));
  check((await thirdParty(key, '/open/skills')).status === 200, 'and reads the skill store');
  await dialog.locator('.dialog-footer [data-action="close"]').click();
  await op.locator('.op-keys tbody tr').first().waitFor();
  const row = await words(op.locator('.op-keys tbody tr').first());
  check(row.includes('巡检调度系统') && row.includes('查询并调用技能') && row.includes('可用') && row.includes(key.slice(0, 12)) && !row.includes(key), 'the list shows the key by its start only: ' + row);
  check(!(await page.content()).includes(key), 'the key is nowhere on the page once the dialog is closed');
  step('a key is created, shown once, opens the cloud, and is listed by its start');

  // 8. Sharing: said what goes and what stays, then third parties read summaries and nothing that must stay here.
  await tell('/plant');
  check((await thirdParty(key, '/open/workspace')).body.records === 0, 'nothing is shared before the switch');
  await op.locator('[data-action="op-share-on"]').click();
  await dialog.locator('form[data-op-form="share"]').waitFor();
  const consent = await words(dialog);
  check(consent.includes('会同步到云平台') && consent.includes('不会离开这台电脑') && consent.includes('密码'), 'the dialog says what goes and what stays');
  await shot('6-share-form');
  await dialog.locator('[type=submit]').click();
  await op.locator('.op-share.on').waitFor();
  const tiles = await op.locator('.op-kinds li').evaluateAll(items => items.map(li => li.innerText.replace(/\s+/g, ' ').trim()));
  check(tiles.length === 9 && tiles[0] === '1 任务' && tiles[2] === '3 机器人', 'what is shared, by kind: ' + tiles);
  got = await thirdParty(key, '/open/workspace/tasks');
  check(got.status === 200 && got.body.records.some(r => r.title === '巡检二楼'), 'a third party reads the task: ' + JSON.stringify(got.body).slice(0, 200));
  let everything = '';
  for (const k of served.workspace_kinds) everything += JSON.stringify((await thirdParty(key, '/open/workspace/' + k.kind)).body);
  for (const kept of ['10.20.30.40', 'tok-ffff', 'door-code-7391', 'robotuser']) check(!everything.includes(kept), `「${kept}」 reached the cloud`);
  check((await words(op.locator('.op-facts'))).includes('共享的记录 '), 'the figures are shown');
  await noSidewaysScroll('open platform at 1440');
  await shot('7-sharing-on');
  step('sharing on: nine kinds counted, a third party reads summaries, no address, token or parameter left this computer');

  // 9. The timer keeps it current without anyone pressing anything.
  const made = await page.evaluate(() => api('projects', {name: '送货任务', objective: '把包裹送到三楼'}).then(() => true, e => e.message));
  check(made === true, 'a new task: ' + made);
  await until('the new task in the cloud', async () => (await thirdParty(key, '/open/workspace/tasks')).body.records.some(r => r.title === '送货任务'));
  step('a new task reaches the cloud by itself');

  // 10. A third party's call shows up in the list.
  const call = await tell('/call');
  await main.locator('.page-head [data-action="op-refresh"]').click();
  await op.locator('.op-calls tbody tr').first().waitFor();
  const callRow = await words(op.locator('.op-calls tbody tr').first());
  check(callRow.includes('goto_place') && callRow.includes(call.device_id) && callRow.includes('排队中'), 'the call is listed: ' + callRow);
  step('a call a third party placed is listed');

  // 11. Smaller windows: nothing runs off the side.
  for (const [width, height] of [[1024, 800], [768, 1024], [375, 812]]) {
    await page.setViewportSize({width, height});
    await page.waitForTimeout(150);
    await noSidewaysScroll('open platform at ' + width);
    await page.screenshot({path: `${shots}/open-platform-${engine.name()}-8-width-${width}.png`, fullPage: true});
    await page.evaluate(() => { location.hash = 'guide'; });
    await main.locator('.gd-chapter').waitFor();
    await noSidewaysScroll('guide at ' + width);
    await page.screenshot({path: `${shots}/open-platform-${engine.name()}-8-guide-${width}.png`, fullPage: true});
    await page.evaluate(() => { location.hash = 'open-platform'; });
    await op.locator('.op-address').waitFor();
  }
  await page.setViewportSize({width: 1440, height: 900});
  step('no sideways scroll at 1024, 768 and 375');

  // 12. Stopping a key: asked first, then it no longer opens the cloud.
  await op.locator('.op-keys [data-action="op-key-revoke"]').first().click();
  await dialog.locator('form[data-op-form="revoke"]').waitFor();
  check((await words(dialog)).includes('巡检调度系统') && (await words(dialog)).includes('不能恢复'), 'the question names the key and says it cannot be undone');
  await dialog.locator('[data-action="close"]').last().click();
  check((await thirdParty(key, '/open/robots')).status === 200, 'cancelled: the key still works');
  await op.locator('.op-keys [data-action="op-key-revoke"]').first().click();
  await dialog.locator('form[data-op-form="revoke"] [type=submit]').click();
  await op.locator('.op-keys tr.op-off').first().waitFor();
  check((await thirdParty(key, '/open/robots')).status === 401, 'the stopped key is refused by the cloud');
  check(await op.locator('.op-keys tr.op-off [data-action="op-key-revoke"]').count() === 0, 'a stopped key has no button left');
  step('a key is stopped after a question and the cloud refuses it from then on');

  // 13. Stopping sharing removes the records in the cloud.
  await main.locator('.page-head [data-action="op-key-new"]').click();
  await dialog.locator('[name=name]').fill('只读');
  await dialog.locator('[type=submit]').click();
  await dialog.locator('[data-op-secret]').waitFor();
  const reader = await dialog.locator('[data-op-secret]').innerText();
  await dialog.locator('.dialog-footer [data-action="close"]').click();
  check((await thirdParty(reader, '/open/workspace')).body.records > 0, 'still shared');
  check((await thirdParty(reader, '/open/robots')).status === 403, 'a 只查询 key does not reach the robots');
  await op.locator('[data-action="op-share-off"]').click();
  await dialog.locator('form[data-op-form="unshare"] [type=submit]').click();
  await op.locator('[data-action="op-share-on"]').waitFor();
  check((await thirdParty(reader, '/open/workspace')).body.records === 0, 'nothing is left in the cloud');
  check((await op.locator('.op-kinds li b').evaluateAll(bs => bs.map(b => b.innerText))).every(n => n === '0'), 'the page counts nothing');
  await shot('9-sharing-off');
  step('sharing off: the cloud holds nothing of it any more');

  // 14. The guide's examples now carry the real address.
  await main.locator('.op-address [data-action="op-docs"]').click();
  await main.locator('.gd-chapter[data-guide-chapter="open-platform"]').waitFor();
  check((await main.locator('pre.gd-code').first().textContent()) === cfg.cloud + '/api/v1/open', 'the document shows the address of this account\'s cloud');
  step('「看接口文档」 opens the chapter, with the real address in the examples');

  check(errors.length === 0, 'page errors: ' + errors.join(' | '));
  await browser.close();
  console.log('open_platform_browser: 14 steps passed');
})().catch(e => { console.error('FAILED: ' + e.message); process.exit(1); });
