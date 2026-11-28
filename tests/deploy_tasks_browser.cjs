// Issue #87 browser acceptance: 部署与运行 shows the list of tasks; releases and records are inside a task.
//   1  with no task the page has its head and one empty state with a next step — no board, no list of records;
//   2  with tasks: one card a task and one for what belongs to no task; no release, no record, no 「任务」
//      choice, no board and no button in the head of the page;
//   3  a task's card opens the task: the board of its numbers, its releases (启动工作 / 请求停止 in the row) and its records only;
//   4  a row opens the record and 「←」 comes back to the task; a reload stays in the task;
//   5  「← 全部任务」 goes back to the cards; the last card holds what belongs to no task;
//   6  「发布应用」 of a task offers the applications that task bound; a task that bound none is sent to its page;
//   7  nothing is wider than the page at 375 / 768 / 1440.
// Fixture: tests/deploy_tasks_browser_fixture.py (records written by its control port; no machine).
// Usage: node tests/deploy_tasks_browser.cjs CONFIG.json [screenshot dir]
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app (WKWebView); default Chromium.
const {gateSignIn} = require('./gate_helper.cjs');
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const WIDTHS = [375, 768, 1440], DESKTOP = {width: 1440, height: 1000};
let failed = async () => {};

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || '/tmp/neuxmind-deploy-tasks-ui.json'));
  const dir = process.argv[3] || 'artifacts';
  fs.mkdirSync(dir, {recursive: true});
  const browser = await engine.launch(engine.name() === 'chromium' ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const page = await browser.newPage({viewport: DESKTOP}), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const file = name => path.join(dir, `deploy-tasks-${engine.name()}-${name}.png`);
  failed = async () => { await page.screenshot({path: file('failure'), fullPage: true}).catch(() => {}); console.error('page errors:', errors); };
  const must = (condition, message) => { if (!condition) throw Error(message); };
  const main = page.locator('#main');
  const expectText = async (locator, texts) => {
    const text = await locator.innerText();
    for (const t of texts) if (!text.includes(t)) throw Error(`Missing "${t}" in: ${text.slice(0, 900)}`);
  };
  const open = async route => { await page.evaluate(r => { location.hash = r; }, route); await page.locator(`#navigation a[href="#${route}"].active`).waitFor(); };
  const shots = async name => {
    await page.evaluate(() => document.querySelector('#toast').classList.remove('show'));
    for (const width of WIDTHS) {
      await page.setViewportSize({width, height: DESKTOP.height});
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      must(overflow <= 1, `${name} is ${overflow}px wider than the page at ${width}px`);
      await page.screenshot({path: file(`${name}-${width}`), animations: 'disabled', fullPage: true});
    }
    await page.setViewportSize(DESKTOP);
  };
  // The front page: no board, no release, no record, nothing to choose a task with, no button in the head.
  const onlyTasks = async when => {
    must(await main.locator('tr.rb-row, table, [data-rb-task], .rb-list, .rb-board').count() === 0, `the front page lists releases or records ${when}`);
    const text = await main.innerText();
    for (const gone of ['已发布的应用', '运行与操作记录']) must(!text.includes(gone), `the front page still has 「${gone.trim()}」 ${when}`);
    must(await main.locator('.page-head button').count() === 0, `the head of the front page has a button ${when}`);
    must(await main.locator('.page-head h1').innerText() === '部署与运行', `the front page is not titled 部署与运行 ${when}`);
  };
  const card = id => main.locator(`.dt-card[data-dt-task="${id}"]`);

  // 1 no task
  await page.goto(cfg.url);
  await gateSignIn(page, {name: '部署验收', email: `deploy-${crypto.randomBytes(4).toString('hex')}@example.test`, password: crypto.randomBytes(9).toString('hex') + 'A1'});
  await open('deployment');
  await main.locator('.dt-none').waitFor();
  await onlyTasks('with no task');
  await expectText(main, ['还没有任务']);
  must(await main.locator('.empty button').count() === 1 && await main.locator('.dt-card').count() === 0, 'with no task there is one empty state with a next step');

  // 2 three tasks; the fixture writes the releases and the requests
  const tasks = await page.evaluate(async () => {
    const made = [];
    for (const [name, objective] of [['仓库巡检', '每天巡一遍仓库'], ['搬运', '把箱子搬到货架'], ['新任务', '还没有想好']]) made.push((await api('projects', {name, objective})).id);
    return made;
  });
  // asked from here, not from the page: the page may only talk to its own server
  const planted = await (await fetch(`${cfg.control}/plant?first=${tasks[0]}&second=${tasks[1]}`)).json();
  must(planted.written > 0, 'the fixture wrote nothing: ' + JSON.stringify(planted));
  await page.evaluate(() => refresh(true));
  await card(tasks[0]).waitFor();
  await onlyTasks('with tasks');
  must(await main.locator('.dt-card').count() === 4, 'three tasks and what belongs to no task: four cards');
  must(await main.evaluate(el => el.querySelector('.dt-cards').lastElementChild.matches('.dt-loose')), 'what belongs to no task is the last card');
  await expectText(card(tasks[0]), ['仓库巡检', '每天巡一遍仓库', '已发布', '3 条记录', 'NeuxMind 验收 Q1', '每日巡检', '查看记录', '发布应用']);
  must(JSON.stringify((await card(tasks[0]).locator('dd').allInnerTexts()).slice(2, 4)) === JSON.stringify(['1 个，1 个已部署', '2 次']), 'the numbers of 仓库巡检: ' + await card(tasks[0]).innerText());
  await expectText(card(tasks[1]), ['搬运', '还没有发布', '0 条记录']);
  await expectText(main.locator('.dt-loose'), ['不属于任何任务的记录', '2 条记录']);
  must(await main.locator('.dt-loose [data-action="dt-deploy"]').count() === 0, 'the last card publishes nothing');
  await shots('tasks');

  // 3 a task: its releases and its records, nobody else's
  await card(tasks[0]).locator('[data-action="dt-open"]').click();
  await main.locator('.dt-head h1').waitFor();
  must(await main.locator('.dt-head h1').innerText() === '仓库巡检', 'the page of the task is titled with its name');
  must((await page.locator('#breadcrumb').innerText()).includes('部署与运行 / 仓库巡检'), 'the breadcrumb names the page and the task');
  must(await page.locator('#navigation a[href="#deployment"].active').count() === 1, 'the sidebar stays on 部署与运行');
  must(await main.locator('.dt-card').count() === 0 && await main.locator('.rb-board').count() === 1, 'the page of a task has no cards and one board');
  await expectText(main.locator('.rb-board'), ['已发布的应用', '1', '启动工作', '2 次', '1 次完成，1 次失败']);
  await expectText(main, ['← 全部任务', '发布版本', '每日巡检', '运行与操作记录', '启动工作', '请求停止', '设备拒绝']);
  must(await main.locator('tr[data-id="dep:release-fixture-1"]').count() === 1 && await main.locator('tr[data-id^="dep:"]').count() === 1, 'the task has its one release');
  must(await main.locator('tr[data-id^="dep:"] [data-action="operate-start"]').count() === 1 && await main.locator('tr[data-id^="dep:"] [data-action="operate-stop"]').count() === 1,
    'the release keeps 启动工作 and 请求停止 in its row');
  must(await main.locator('tr.rb-row[data-id^="op:"]').count() === 3, 'the three requests of the task are listed');
  must((await main.locator('tr.rb-row[data-id^="op:"]').first().getAttribute('data-id')) === 'op:operation-fixture-start-2', 'the newest record is first');
  const text = await main.innerText();
  must(!text.includes('夜间巡逻') && !text.includes('安装技能包'), 'records of no task are not in a task');
  must(!/robot-fixture|operation-fixture|release-fixture/.test(text), 'no internal id is shown');
  must(await main.locator('.dt-head [data-action="dt-deploy"]').count() === 1, 'the head of a task has 「发布应用」');
  await shots('task');

  // 4 a record and back; a reload stays in the task
  await main.locator('tr.rb-row[data-id="op:operation-fixture-start-1"] [data-action="rb-open"]').click();
  await page.waitForFunction(() => location.hash === '#record');
  await main.locator('.rr-page').waitFor();
  must(await page.locator('#navigation a[href="#deployment"].active').count() === 1, 'the record was opened from 部署与运行');
  await main.locator('.tw-back a').click();
  await page.waitForFunction(() => location.hash === '#deployment');
  await main.locator('.dt-head h1:has-text("仓库巡检")').waitFor();
  await page.reload();
  await main.locator('.dt-head h1:has-text("仓库巡检")').waitFor({timeout: 30000});
  must(await main.locator('tr.rb-row[data-id^="op:"]').count() === 3, 'after a reload the task still lists its records');

  // 5 back to the tasks — 「部署与运行」 in the sidebar is the list of tasks too; what belongs to no task
  await page.locator('#navigation a[href="#deployment"]').click();
  await card(tasks[0]).waitFor();
  await card(tasks[0]).locator('[data-action="dt-open"]').click();
  await main.locator('.dt-head h1:has-text("仓库巡检")').waitFor();
  await open('models');
  await page.locator('#navigation a[href="#deployment"]').click();
  await card(tasks[0]).waitFor();
  await card(tasks[0]).locator('[data-action="dt-open"]').click();
  await main.locator('.tw-back a').click();
  await card(tasks[0]).waitFor();
  await onlyTasks('after coming back');
  await main.locator('.dt-loose [data-action="dt-open"]').click();
  await main.locator('.dt-head h1:has-text("不属于任何任务的记录")').waitFor();
  await expectText(main, ['夜间巡逻', '安装技能包', '启动工作']);
  must(await main.locator('tr.rb-row[data-id^="op:"]').count() === 2 && await main.locator('tr[data-id^="dep:"]').count() === 1, 'the release and the two requests of no task');
  must(await main.locator('[data-action="dt-deploy"]').count() === 0, 'nothing is published from the records of no task');
  await main.locator('.tw-back a').click();
  // a task with nothing: both lists say so, each with a next step
  await card(tasks[1]).locator('[data-action="dt-open"]').click();
  await main.locator('.dt-head h1:has-text("搬运")').waitFor();
  await expectText(main, ['这个任务还没有发布过应用', '暂无设备操作']);
  must(await main.locator('.empty').count() === 2 && await main.locator('.empty button').count() === 2, 'every empty state of a task has a next step');
  await main.locator('.tw-back a').click();
  await card(tasks[0]).waitFor();

  // 6 「发布应用」 of a task
  const dialog = page.locator('#dialog[open]');
  await card(tasks[0]).locator('[data-action="dt-deploy"]').click();
  await dialog.waitFor();
  await expectText(dialog, ['选择要发布的应用', '仓库巡检', '每日巡检 · 1.0', '查看交付清单']);
  must(!(await dialog.innerText()).includes('夜间巡逻'), 'an application the task did not bind is not offered');
  await dialog.locator('[data-action="close"]').first().click();
  await page.locator('#dialog').waitFor({state: 'hidden'});
  await card(tasks[2]).locator('[data-action="dt-deploy"]').click();
  await expectText(dialog, ['这个任务还没有绑定应用']);
  await dialog.locator('[data-action="dt-task"]').click();
  await page.waitForFunction(() => location.hash === '#task');
  must(await page.evaluate(() => project() && project().name) === '新任务', 'the task that has to bind an application is the one opened');

  must(!errors.length, 'page errors: ' + errors.join(' | '));
  await browser.close();
  console.log(`deploy tasks browser (${engine.name()}): passed`);
})().catch(async error => { await failed(); console.error(error); process.exit(1); });
