const {gateSignIn} = require('./gate_helper.cjs');
// Browser acceptance for issue #88: 平台模型与算力 shows what the account really used.
//   1. a new account: four zeros that say nothing was recorded yet, an empty 「使用记录」 with a next step;
//   2. records appear (planted by the fixture): the figures and the rows follow within one round of asking;
//   3. the chips narrow the rows; 大模型调用 also shows the split by model;
//   4. a session reports more Tokens: the figure grows, the chosen chip stays chosen, and the block never
//      falls back to "正在读取" when the app draws the page again;
//   5. a reload shows the same figures; names typed by a person are never markup;
//   6. nothing overflows at 320 / 768 / 1024 / 1440;
//   7. another account that signs in on the same window sees its own zeros, never the first account's figures.
// Start tests/compute_stats_browser_fixture.py first.
// Usage: node tests/compute_stats_browser.cjs [config.json] [screenshot-dir]     BRAIN_BROWSER=webkit for WebKit
const playwright = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const configPath = process.argv[2] || '/tmp/neuxmind-compute-stats-qa.json';
const shots = process.argv[3] || 'artifacts';
const engine = process.env.BRAIN_BROWSER === 'webkit' ? playwright.webkit : playwright.chromium;

let failed = async () => {};
(async () => {
  const cfg = JSON.parse(fs.readFileSync(configPath));
  fs.mkdirSync(shots, {recursive: true});
  const browser = await engine.launch(engine === playwright.chromium ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) errors.push(m.text()); });
  const shot = name => page.screenshot({path: path.join(shots, name + '.png'), fullPage: true});
  const must = (ok, message) => { if (!ok) throw Error(message); };
  failed = async () => { await page.screenshot({path: path.join(shots, 'compute-stats-failed.png'), fullPage: true}).catch(() => {}); console.error((await page.locator('#main').innerText().catch(() => '')).slice(0, 1200)); };
  const control = async what => { const r = await fetch(cfg.control + '/' + what, {method: 'POST'}); must(r.ok, what + ' was refused'); return r.json(); };
  const card = key => page.locator(`#main [data-cs-card="${key}"]`);
  const number = async key => (await card(key).locator('.stat-number').innerText()).replace(/\s+/g, ' ').trim();
  const note = key => card(key).locator('.stat-note').innerText();
  const rows = page.locator('#main .cs-records [data-cs-row]');
  const chip = name => page.locator('#main .cs-filters [data-action="cs-filter"]').filter({hasText: name});
  const noOverflow = async width => {
    await page.setViewportSize({width, height: 900});
    await page.waitForTimeout(150);
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    must(over <= 1, `the page is ${over}px wider than a ${width}px window`);
    await shot('compute-stats-' + width);
  };

  await page.goto(cfg.url + '/');
  const secret = 'Cs' + crypto.randomBytes(9).toString('hex') + '7';
  await gateSignIn(page, {name: '统计验收', email: `cs-${crypto.randomBytes(4).toString('hex')}@example.test`, password: secret});

  // 1. nothing recorded yet
  await page.goto(cfg.url + '/#resources');
  await card('agent').locator('.cs-unit').waitFor();
  for (const key of ['training', 'inference', 'simulation', 'agent']) {
    must((await number(key)).startsWith('0'), `${key} of a new account is not 0: ${await number(key)}`);
    must(/还没有/.test(await note(key)), `${key} does not say that nothing was recorded: ${await note(key)}`);
  }
  must(await page.locator('#main .cs-records .empty [data-action="go-robots"]').count() === 1, 'the empty list offers no next step');
  must(await page.locator('#main .notice').filter({hasText: 'TokenFans'}).count() === 1, 'the TokenFans pointer is gone');
  must(!(await page.locator('#main').innerText()).includes('当前分类暂无可用平台服务'), 'the empty resource catalogue is still shown');
  await shot('compute-stats-01-empty');

  // 2. records appear: the figures follow in place
  // (the sessions are part of the app's state, so the app draws the page again; the block must never fall back to "正在读取")
  await page.evaluate(() => { window.csLoadingSeen = 0; new MutationObserver(() => { if (document.querySelector('#main [data-cs-root]')?.textContent.includes('正在读取')) window.csLoadingSeen += 1; }).observe(document.querySelector('#main'), {childList: true, subtree: true, characterData: true}); });
  const planted = await control('plant');
  must(planted.workspaces === 1 && planted.written === 10, 'the fixture wrote ' + JSON.stringify(planted));
  await rows.first().waitFor();
  must(await number('inference') === '28.1 万 Tokens', 'Tokens: ' + await number('inference'));
  let text = await note('inference');
  must(/2 次会话调用了模型/.test(text) && /输入 27\.1 万 Tokens，输出 1 万 Tokens/.test(text) && /最多：fixture-model-b/.test(text), 'what the Tokens are made of: ' + text);
  must(await number('agent') === '3 次会话', 'sessions: ' + await number('agent'));
  text = await note('agent');
  must(/完成 1/.test(text) && /失败 1/.test(text) && /中断 1/.test(text) && /工程任务 2、本体调查 1/.test(text), 'how the sessions stand: ' + text);
  must(await number('simulation') === '3 次仿真', 'simulations: ' + await number('simulation'));
  text = await note('simulation');
  must(/技能运行 2 次，模型评测 1 次/.test(text) && /累计 2 分 14 秒/.test(text), 'what the simulations are made of (a real robot\'s run is not one): ' + text);
  must(await number('training') === '1 轮改进', 'rounds: ' + await number('training'));
  text = await note('training');
  must(/已采纳 1/.test(text) && /1 个版本写明了训练出处/.test(text) && /共 2,048 步/.test(text), 'what the training is made of: ' + text);
  must(await rows.count() === 8, `8 rows expected, ${await rows.count()} shown`);
  must((await rows.first().innerText()).includes('模型评测') && (await rows.first().innerText()).includes('2/2 通过'), 'the newest row is not first: ' + await rows.first().innerText());
  must(await page.evaluate(() => window.csXss === undefined) && await page.locator('#main .cs-records img').count() === 0, 'a session\'s name was drawn as markup');
  await shot('compute-stats-02-figures');

  // 3. the chips
  const expect = {'大模型调用': 2, '工程 Agent': 3, '仿真': 3, '训练': 2, '全部': 8};
  for (const [name, n] of Object.entries(expect)) {
    await chip(name).click();
    await page.waitForFunction(([label, count]) => document.querySelector('#main .cs-filters [aria-pressed="true"]')?.textContent === label &&
      document.querySelectorAll('#main .cs-records [data-cs-row]').length === count, [name, n]).catch(async () => { throw Error(`${name}: ${n} rows expected, ${await rows.count()} shown`); });
    const models = await page.locator('#main .cs-models li').count();
    must(models === (name === '大模型调用' ? 2 : 0), `${name}: ${models} models in the split`);
  }
  await chip('大模型调用').click();
  await page.locator('#main .cs-models').waitFor();
  must((await page.locator('#main .cs-models li').first().innerText()).includes('fixture-model-b'), 'the model that used most is not first');
  await shot('compute-stats-03-model-calls');

  // 4. more Tokens: in place, the chip stays
  await control('more');
  await page.waitForFunction(() => document.querySelector('#main [data-cs-card="inference"] .stat-number')?.innerText.replace(/\s+/g, ' ').trim() === '118 万 Tokens');
  must(await page.evaluate(() => window.csLoadingSeen) === 0, 'the figures fell back to "正在读取" while the page was drawn again');
  must(await chip('大模型调用').getAttribute('aria-pressed') === 'true' && await rows.count() === 3, 'the chosen chip was lost: ' + await rows.count() + ' rows');
  must(await number('agent') === '4 次会话', 'sessions after the fourth: ' + await number('agent'));

  // 5. a reload shows the same
  await page.reload();
  await rows.first().waitFor();
  must(await number('inference') === '118 万 Tokens' && await rows.count() === 9, 'after a reload: ' + await number('inference') + ', ' + await rows.count() + ' rows');
  await page.goto(cfg.url + '/#overview');
  await page.goto(cfg.url + '/#resources');
  await rows.first().waitFor();
  must(await number('simulation') === '3 次仿真', 'after coming back: ' + await number('simulation'));
  await page.locator('#main .cs-records .empty').waitFor({state: 'detached'});

  // 6. widths
  for (const width of [320, 768, 1024, 1440]) await noOverflow(width);

  // 7. another account on the same window never sees the first one's figures
  await page.setViewportSize({width: 1440, height: 900});
  await page.evaluate(() => { location.hash = 'overview'; });          // the first account's figures are off the page before it signs out
  await page.waitForFunction(() => !document.querySelector('#main [data-cs-root]'));
  await page.evaluate(() => { window.csLeak = 0; new MutationObserver(() => { if (/118 万|fixture-model/.test(document.querySelector('#main')?.textContent || '')) window.csLeak += 1; }).observe(document.body, {childList: true, subtree: true, characterData: true}); });
  await page.evaluate(() => action('logout'));
  await gateSignIn(page, {name: '第二个账户', email: `cs2-${crypto.randomBytes(4).toString('hex')}@example.test`, password: secret});
  await page.evaluate(() => { location.hash = 'resources'; });
  await card('agent').locator('.cs-unit').waitFor();
  must(await number('inference') === '0 Tokens' && await number('agent') === '0 次会话' && await rows.count() === 0,
    'the second account sees ' + await number('inference') + ', ' + await number('agent') + ', ' + await rows.count() + ' rows');
  must(await page.evaluate(() => window.csLeak) === 0, 'the first account\'s figures were drawn for the second account');

  must(!errors.length, 'page errors: ' + errors.join('; '));
  await browser.close();
  console.log('compute_stats_browser: passed (' + (process.env.BRAIN_BROWSER || 'chromium') + ')');
})().catch(async e => { await failed(); console.error('compute_stats_browser FAILED:', e.message); process.exit(1); });
