// Issue #78 browser acceptance, the user's comment of 2026-11-28: the 资料库 page chooses like 「添加仿真机器人」 —
// a type, then a brand, then a model — and lists that model's materials; no wall of every brand and model.
// Fixture: tests/library_public_browser_fixture.py (public materials of four brands and models: two arms, a biped
// and one of 其他).
// Usage: node tests/library_picker_browser.cjs CONFIG.json [screenshot dir]
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app (WKWebView); default Chromium.
const {gateSignIn} = require('./gate_helper.cjs');
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

let failed = async () => {};

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || '/tmp/neuxmind-library-public-ui.json'));
  const shots = process.argv[3] || 'artifacts';
  fs.mkdirSync(shots, {recursive: true});
  const browser = await engine.launch(engine.name() === 'chromium' ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}}), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const shot = name => page.screenshot({path: path.join(shots, `library-picker-${name}.png`)});
  failed = async () => { await shot('failure').catch(() => {}); console.error('page errors:', errors); };
  const must = (condition, message) => { if (!condition) throw new Error(message); };
  const main = page.locator('#main'), picker = page.locator('#ml-picker');
  const tile = type => picker.locator(`input[name="lk_type"][value="${type}"]`);
  const brand = picker.locator('select[data-lk="brand"]'), model = picker.locator('select[data-lk="model"]');
  const rows = () => page.locator('#material-list tbody tr');
  const listed = async () => (await rows().allInnerTexts()).map(t => t.split('\n')[0].replace(/^公共\s*/, '').trim()).sort();
  const listedAre = async (names, why) => {
    await page.waitForFunction(n => {
      const shown = [...document.querySelectorAll('#material-list tbody tr')].map(r => r.innerText.split('\n')[0].replace(/^公共\s*/, '').trim()).sort();
      return JSON.stringify(shown) === JSON.stringify([...n].sort());
    }, names, {timeout: 15000}).catch(async () => { throw new Error(`${why}: listed ${JSON.stringify(await listed())}`); });
  };
  const result = {browser: engine.name()};

  await page.goto(cfg.url);
  await gateSignIn(page, {name: '资料库筛选验收', email: 'library-picker-' + crypto.randomBytes(4).toString('hex') + '@example.test',
    password: 'desk-' + crypto.randomBytes(8).toString('hex') + '-7'});
  await page.evaluate(async c => {
    await api('cloud/configure', {base_url: c.cloud});
    await api('cloud/login', {email: c.email, password: c.password});
    await refresh(true);
  }, cfg);
  await page.reload();
  await page.locator('#navigation a[href="#library"]').click();
  await main.locator('h1', {hasText: '资料库'}).waitFor();

  // 1 · The five types of 「添加仿真机器人」, with how many brands and models each has; nothing chosen yet.
  await picker.waitFor();
  const tiles = await picker.locator('.lk-type').allInnerTexts();
  must(JSON.stringify(tiles.map(t => t.replace(/\s+/g, ' ').trim())) ===
       JSON.stringify(['机械臂 2 款', '轮足机器狗 暂无', '四足机械狗 暂无', '双足机器人 1 款', '其他 1 款']), 'the type tiles read ' + JSON.stringify(tiles));
  must(await page.locator('.ml-chip').count() === 0, 'the wall of brands and models is still there');
  must(await brand.isDisabled() && await model.isDisabled(), 'brand and model can be chosen before a type');
  must((await main.innerText()).includes('先在上面选一个品牌型号'), 'without a choice the page does not say what to do');
  await shot('1-types');

  // 2 · A type opens on its first brand and model and lists that model's materials only.
  await tile('manipulator').check();
  await listedAre(['another-arm.pdf'], 'after 机械臂 the first brand and model is not listed alone');
  must(await brand.inputValue() === '另一家机械臂' && (await model.locator('option:checked').innerText()).startsWith('AR-2'),
       'the first brand and model of 机械臂 is not the one chosen');
  must((await brand.locator('option').allInnerTexts()).join('|') === '另一家机械臂（1 款）|示例公共厂家（1 款）', 'the brands of 机械臂 are not offered');
  await shot('2-arm-first');

  // 3 · Another brand: its model and its materials.
  await brand.selectOption('示例公共厂家');
  await listedAre(['demo-arm.zip', 'demo-manual.pdf'], 'after choosing 示例公共厂家 its materials are not listed');
  must((await model.locator('option:checked').innerText()).startsWith('PA-1（2 份资料'), 'the model says how many materials it has');
  await shot('3-arm-brand');

  // 4 · 其他, and 双足机器人.
  await tile('other').check();
  await listedAre(['duck-manual.pdf'], 'after 其他 its model is not listed');
  await tile('biped').check();
  await listedAre(['biped-manual.pdf'], 'after 双足机器人 its model is not listed');
  // A type without anything: no brand to choose, and nothing listed.
  await tile('quadruped').check();
  await page.waitForFunction(() => document.querySelector('#ml-picker select[data-lk="brand"]')?.disabled);
  // The list is read again after the choice; once that is over the page must still be on the empty type (it used to
  // jump back to the type of the brand and model remembered from before: seen on WebKit, 0.21.24).
  await page.waitForLoadState('networkidle');
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
  must(await tile('quadruped').isChecked(), 'after choosing an empty type the page went back to ' +
       await picker.locator('input[name="lk_type"]:checked').getAttribute('value').catch(() => 'nothing'));
  must(await brand.isDisabled() && (await brand.innerText()).includes('这个类型还没有资料'), 'an empty type does not say so');
  must(await rows().count() === 0, 'an empty type still lists materials');
  await shot('4-empty-type');

  // 5 · The choice is kept across a reload (this browser only).
  await tile('other').check();
  await listedAre(['duck-manual.pdf'], 'after 其他 again its model is not listed');
  await page.reload();
  await page.locator('#navigation a[href="#library"]').click();
  await listedAre(['duck-manual.pdf'], 'after a reload the last choice is not shown');
  must(await tile('other').isChecked(), 'after a reload the type of the last choice is not checked');
  await shot('5-kept');
  result.flow = 'type → brand → model';

  must(errors.length === 0, 'page errors: ' + errors.join(' | '));
  console.log(JSON.stringify({ok: true, ...result}));
  await browser.close();
})().catch(async e => {
  await failed();
  console.error(e);
  process.exit(1);
});
