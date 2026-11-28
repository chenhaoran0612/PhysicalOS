// Browser acceptance for issue #93 (用量与账单): the page shows what the account really used — the
// Tokens of its sessions, their split, who charges, per model, per session — not the zeros of a
// credit ledger nobody writes to.
//   node tests/usage_billing_browser.cjs <fixture-config.json> [screenshot-dir]
// Fixture: tests/usage_billing_browser_fixture.py (a fresh state directory; NEUXMIND_MAIL_DEV_ECHO=1).
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app.
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const {gateSignIn} = require('./gate_helper.cjs');
const crypto = require('crypto');
const fs = require('fs');

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || process.env.BRAIN_QA_CONFIG || '/tmp/neuxmind-usage-billing-ui.json'));
  const shots = process.argv[3] || 'artifacts';
  fs.mkdirSync(shots, {recursive: true});
  const browser = await engine.launch(engine.name() === 'chromium' ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const context = await browser.newContext({viewport: {width: 1440, height: 1000}});
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const step = name => console.log('  ✓ ' + name);
  const tell = async path => { const r = await fetch(cfg.control + path); check(r.ok, 'control ' + path); return r.json(); };
  const main = page.locator('#main'), ub = main.locator('[data-ub]');
  const words = async locator => (await locator.innerText()).replace(/\s+/g, ' ').trim();
  const figure = () => ub.locator('.ub-total .ub-figure');
  const refresh = () => main.locator('.page-head [data-action="ub-refresh"]').click();
  const noSidewaysScroll = async what => {
    const wide = await page.evaluate(() => { const m = document.querySelector('main'); return m.scrollWidth - m.clientWidth; });
    check(wide <= 1, `${what}: the page scrolls sideways by ${wide}px`);
  };

  await page.goto(cfg.url);
  await gateSignIn(page, {name: 'Bill', email: `bill-${crypto.randomBytes(4).toString('hex')}@example.test`, password: 'Aa1-' + crypto.randomBytes(8).toString('hex')});
  await main.locator('.page-head').first().waitFor();
  const made = await page.evaluate(() => api('projects', {name: '上楼任务', objective: '让机器人走上楼梯'}).then(() => true, e => e.message));
  check(made === true, 'a task for the sessions: ' + made);

  // 1. Nothing used yet: zero, said as such, with a next step; none of the old credit ledger.
  await page.locator('#navigation a[href="#billing"]').click();
  await figure().waitFor();
  check((await words(main.locator('.page-head h1'))) === '用量与账单', 'the page is titled as the sidebar calls it');
  check((await words(figure())) === '0', 'no Tokens used yet: ' + await words(figure()));
  check((await words(ub.locator('.ub-account'))).includes('未连接'), 'TokenFans is not connected in a fresh account');
  check(await ub.locator('.ub-records .empty [data-action="go-robots"]').count() === 1, 'the empty list offers a next step');
  check(await ub.locator('.ub-bar, .ub-models').count() === 0, 'no bar and no model table without usage');
  const old = await words(main);
  for (const gone of ['申请平台额度', '平台额度点', '任务预留', '账户总额度', '已结算记录', '用量账本', '额度申请', '尚未开通在线支付'])
    check(!old.includes(gone), `「${gone}」 of the unused credit ledger is still on the page`);
  check(await main.locator('.notice').count() === 0, 'no notice box');
  await page.screenshot({path: `${shots}/usage-billing-1-empty.png`});
  step('a fresh account: 0 Tokens, not connected, a next step, no credit ledger');

  // 2. Sessions that used Tokens: the sums of the records, as 平台模型与算力 sums them.
  await tell('/sessions');
  await tell('/account?as=key');
  await refresh();
  await ub.locator('[data-ub-record]').first().waitFor();
  check((await words(figure())) === '82,192', 'the Tokens of three sessions are added: ' + await words(figure()));
  check((await words(ub.locator('.ub-total .ub-note').first())).includes('3 次'), 'the session without usage is not counted');
  const legend = await words(ub.locator('.ub-legend'));
  check(legend.includes('输入 77,640') && legend.includes('缓存输入 3,200') && legend.includes('输出 1,352'), 'the split adds up: ' + legend);
  const parts = await ub.locator('.ub-bar .ub-part').evaluateAll(els => els.map(el => el.getBoundingClientRect().width));
  check(parts.length === 3 && parts[0] > parts[1] && parts[1] > parts[2] && parts[2] >= 2, 'the bar draws the three parts by size: ' + parts);
  const account = await words(ub.locator('.ub-account'));
  check(account.includes('计费方 · TokenFans') && account.includes('余额未知'), 'connected by key: the balance is said to be unknown: ' + account);
  const models = await ub.locator('.ub-models tbody tr').evaluateAll(rows => rows.map(r => r.innerText.replace(/\s+/g, ' ').trim()));
  check(models.length === 2 && models[0].startsWith('model-b TokenFans 1 50,000 61%') && models[1].startsWith('model-a TokenFans 2 32,192 39%'), 'per model, largest first: ' + models);
  const ids = await ub.locator('[data-ub-record]').evaluateAll(rows => rows.map(r => r.dataset.ubRecord));
  check(ids.join() === 'agent-session-c,agent-session-a,agent-session-b', 'one line per session that used Tokens, newest first: ' + ids);
  const first = await words(ub.locator('[data-ub-record]').first());
  check(first.includes('修复相机驱动') && first.includes('硬件修复 · 上楼任务') && first.includes('49,000') && first.includes('50,000') && first.endsWith('已完成'), first);
  check((await words(ub.locator('.ub-records').locator('xpath=preceding-sibling::*[1]'))).includes('3 条'), 'the list says how many lines it has');
  await noSidewaysScroll('with usage at 1440');
  await page.screenshot({path: `${shots}/usage-billing-2-usage.png`, fullPage: true});
  step('three sessions: 82,192 Tokens, their split, per model, per session');

  // 3. The figures and their headers line up: every number column is right-aligned under its header.
  const columns = await ub.locator('.ub-records table').evaluate(tableEl => {
    const head = [...tableEl.querySelectorAll('thead th')], row = [...tableEl.querySelector('tbody tr').children];
    return [3, 4, 5].map(i => ({th: getComputedStyle(head[i]).textAlign, td: getComputedStyle(row[i]).textAlign,
                               gap: Math.abs(head[i].getBoundingClientRect().right - row[i].getBoundingClientRect().right)}));
  });
  check(columns.every(c => c.th === 'right' && c.td === 'right' && c.gap < 1), 'number columns and their headers are aligned: ' + JSON.stringify(columns));
  const cards = await ub.locator('.ub-top > section').evaluateAll(els => els.map(el => { const b = el.getBoundingClientRect(); return [Math.round(b.top), Math.round(b.bottom)]; }));
  check(cards.length === 2 && cards[0][0] === cards[1][0] && cards[0][1] === cards[1][1], 'the two cards on top start and end on the same lines: ' + cards);
  step('numbers sit under their headers; the two top cards are level');

  // 4. Opened cold at #billing: the figures are asked for without a click.
  await page.reload();
  await ub.locator('[data-ub-record]').first().waitFor();
  check((await words(figure())) === '82,192', 'after a reload the figures are read again');
  step('a reload at #billing reads the figures by itself');

  // 5. The balance, only as TokenFans gave it at sign-in.
  await tell('/account?as=balance');
  await refresh();
  await ub.locator('.ub-account .ub-figure', {hasText: '¥'}).waitFor();
  const paid = await words(ub.locator('.ub-account'));
  check(paid.includes('¥ 123.45') && paid.includes('登录时'), 'the balance with when it was read: ' + paid);
  check(await ub.locator('.ub-account [data-action]').count() === 0, 'nothing to do when the balance is known');
  await page.screenshot({path: `${shots}/usage-billing-3-balance.png`});
  step('the TokenFans balance is shown with the time it was read');

  // 6. The page stays as it is while the app polls its state, and the snapshot does not carry the figures.
  const before = await ub.innerHTML();
  await page.waitForTimeout(3500);
  check(await ub.innerHTML() === before, 'the page was redrawn differently while nothing changed');
  const asked = await page.evaluate(() => api('usage-billing/overview', {}).then(b => b.usage.tokens));
  check(asked === 82192, 'the route answers the page: ' + asked);
  step('quiet while nothing changes');

  // 7. Narrow windows: the cards stack, nothing is cut off sideways.
  for (const width of [1024, 768]) {
    await page.setViewportSize({width, height: 900});
    await page.waitForTimeout(150);
    await noSidewaysScroll('at ' + width);
    const overflow = await ub.locator('.ub-total, .ub-account').evaluateAll(els => els.some(el => el.scrollWidth > el.clientWidth + 1));
    check(!overflow, `a card's content runs out of it at ${width}`);
    await page.screenshot({path: `${shots}/usage-billing-4-${width}.png`, fullPage: true});
  }
  step('1024 and 768 wide: nothing runs out of its card');

  check(!errors.length, 'page errors: ' + errors.join(' | '));
  await browser.close();
  console.log('usage_billing_browser: passed');
})().catch(e => { console.error('usage_billing_browser FAILED: ' + e.message); process.exit(1); });
