// Issue #86 browser acceptance: 验证与测试 lists the tasks and nothing else; the records are inside a task.
//   1  with no task the page says so; its head keeps the three actions; no board, no list of records;
//   2  two tasks, one with a checked application, and a check no task has: three cards, still no board or list;
//   3  a card opens the task: its name, the board, its records only, the three actions; the task becomes the
//      current one; a row opens the record and 「←」 comes back to the task; a reload stays in the task;
//   4  「← 全部任务」 goes back to the list; the records of no task and a task without records open too;
//   5  nothing is wider than the page at 375 / 768 / 1440, and nothing is drawn again while nothing changes.
// Fixture: tests/robot_model_browser_fixture.py (HTTP contract devices; no real machine).
// Usage: node tests/harness_tasks_browser.cjs CONFIG.json [screenshot dir]
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app (WKWebView); default Chromium.
const {gateSignIn} = require('./gate_helper.cjs');
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const WIDTHS = [375, 768, 1440], DESKTOP = {width: 1440, height: 1000};
let failed = async () => {};

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || '/tmp/neuxmind-harness-tasks-ui.json'));
  const dir = process.argv[3] || 'artifacts';
  fs.mkdirSync(dir, {recursive: true});
  const browser = await engine.launch(engine.name() === 'chromium' ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const page = await browser.newPage({viewport: DESKTOP}), errors = [];
  page.setDefaultTimeout(20000);
  page.on('pageerror', e => errors.push(e.message));
  const file = name => path.join(dir, `harness-tasks-${engine.name()}-${name}.png`);
  failed = async () => { await page.screenshot({path: file('failure'), fullPage: true}).catch(() => {}); console.error('page errors:', errors); };
  const must = (condition, message) => { if (!condition) throw Error(message); };
  const same = (actual, expected, what) => must(JSON.stringify(actual) === JSON.stringify(expected), `${what}: ${JSON.stringify(actual)} instead of ${JSON.stringify(expected)}`);
  const main = page.locator('#main'), dialog = page.locator('#dialog[open]');
  const has = async (locator, texts) => {
    const text = await locator.innerText();
    for (const t of texts) if (!text.includes(t)) throw Error(`Missing "${t}" in: ${text.slice(0, 900)}`);
  };
  const lacks = async (locator, texts) => {
    const text = await locator.innerText();
    for (const t of texts) if (text.includes(t)) throw Error(`"${t}" should not be in: ${text.slice(0, 900)}`);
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
  const card = name => main.locator('.ht-card', {has: page.locator('h3', {hasText: name})});
  const outside = async () => {
    await main.locator('.page-head h1', {hasText: '验证与测试'}).waitFor();
    same([await main.locator('.rb-board').count(), await main.locator('tr.rb-row').count(), await main.locator('table').count(), await main.locator('[data-rb-task]').count()],
      [0, 0, 0, 0], 'board, record rows, tables and task picker on the page outside');
    same(await main.locator('.page-head [data-action]').count(), 3, 'actions in the head of the page');
  };
  const newTask = async (name, objective) => {
    await open('overview');
    await main.locator('.tw-head [data-action="journey-start"]').click();
    await dialog.locator('[name="name"]').fill(name);
    await dialog.locator('[name="objective"]').fill(objective);
    await dialog.locator('button[type=submit]').click();
    await page.waitForFunction(n => state.projects.some(p => p.name === n) && location.hash === '#task', name);
    return page.evaluate(n => state.projects.find(p => p.name === n).id, name);
  };

  await page.goto(cfg.url);
  await gateSignIn(page, {name: '测试团队', email: `harness-${crypto.randomBytes(4).toString('hex')}@example.test`, password: crypto.randomBytes(12).toString('hex') + 'a1'});

  // 1 ---- no task yet
  await open('harness');
  await outside();
  await has(main, ['还没有任务']);
  must(await main.locator('.ht-none [data-action="go-overview"]').count() === 1, 'with no task the page offers the way to make one');
  same(await main.locator('.ht-card').count(), 0, 'cards with no task');

  // 2 ---- two tasks; 仓库巡检 binds an application that is checked; another application is checked that no task has
  const patrol = await newTask('仓库巡检', '每天检查仓库通道并报告异常。');
  const carry = await newTask('搬运', '把货从入库口搬到货架。');
  const ids = await page.evaluate(async ({cfg, patrol}) => {
    const robot = (name, family, device, more = {}) => api('robots', {project_id: projectId, name, family, endpoint: cfg.devices[device], token: cfg.access, ...more});
    const dog = await robot('巡检狗一号', 'quadruped', 'silent-1', {vendor: 'Beta', model: 'B2'});
    const arm = await robot('协作臂', 'manipulator', 'reporting');
    await api('robots/connect', {robot_id: dog.id});
    await api('robots/connect', {robot_id: arm.id});
    const skill = {project_id: projectId, version: '1', requires: ['navigation.goal'], entrypoint: 'navigate', success_condition: '到达', stop_condition: '超时', model_ids: []};
    const walk = await api('skills', {...skill, name: '前往巡检点', robot_id: dog.id});
    const reach = await api('skills', {...skill, name: '伸到货架', robot_id: arm.id});
    const made = (name, robotId, skillId) => api('applications', {project_id: projectId, name, version: '1', robot_id: robotId, steps: [{skill_id: skillId, parameters: {}, timeout_s: 60}]});
    const round = await made('通道巡检', dog.id, walk.id), pick = await made('货架取件', arm.id, reach.id);
    await api('task-apps/bind', {project_id: patrol, application_id: round.id});
    await api('harness', {application_id: round.id});
    await api('harness', {application_id: pick.id});
    await refresh(true);
    return {round: round.id, pick: pick.id};
  }, {cfg, patrol});
  await open('harness');
  await card('仓库巡检').waitFor();
  await outside();
  same(await main.locator('.ht-card h3').allInnerTexts(), ['搬运', '仓库巡检', '不属于任何任务的记录'], 'the cards: the tasks as 工作台 orders them (newest first), then the records of no task');
  await has(card('仓库巡检'), ['1 条记录', '通道巡检', '最近一次', '查看记录']);
  await has(card('搬运'), ['0 条记录', '还没有记录', '进入任务']);
  await has(card('不属于任何任务的记录'), ['1 条记录']);
  await lacks(main, ['全部记录', '测试记录', '静态工程检查']);
  must(await main.locator('[data-sim-explain]').count() === 0, 'with tasks the page outside is the list of tasks only');
  await shots('1-tasks');

  // 3 ---- inside a task
  await card('仓库巡检').locator('[data-action="ht-open"]').click();
  await main.locator('.ht-head h1', {hasText: '仓库巡检'}).waitFor();
  same(await page.evaluate(() => [location.hash, projectId === state.projects.find(p => p.name === '仓库巡检').id]), ['#harness', true], 'the address and the current task inside 仓库巡检');
  same(await page.locator('#breadcrumb').innerText(), '验证与测试 / 仓库巡检', 'the path in the top bar');
  must(await page.locator('#navigation a[href="#harness"].active').count() === 1, 'the sidebar keeps 验证与测试 lit');
  same(await main.locator('.rb-board .rb-count strong').innerText(), '1', 'the board counts the task’s records');
  same(await main.locator('tr.rb-row').count(), 1, 'records listed in the task');
  await has(main.locator('tr.rb-row').first(), ['静态工程检查', '通道巡检']);
  await lacks(main, ['货架取件']);
  same(await main.locator('.ht-head [data-action]').evaluateAll(els => els.map(e => e.dataset.action)), ['job-evaluation', 'onsite-pick', 'harness-pick'], 'what a person starts, in the head of the task');
  must(await main.locator('.page-head').count() === 0 && await main.locator('[data-rb-task]').count() === 0, 'inside a task there is no head of the page and no task picker');
  await main.locator('.ht-head [data-action="harness-pick"]').click();
  await dialog.getByText('选择要继续交付的应用').waitFor();
  await dialog.locator('[data-action="close"]').first().click();
  await shots('2-task');
  await main.locator('tr.rb-row').first().click();
  await page.waitForFunction(() => location.hash === '#record');
  await main.locator('.rr-page').waitFor();
  await main.locator('.tw-back a').click();
  await page.waitForFunction(() => location.hash === '#harness');
  await main.locator('.ht-head h1', {hasText: '仓库巡检'}).waitFor();            // back in the task, not on the list
  await page.reload();
  await main.locator('.ht-head h1', {hasText: '仓库巡检'}).waitFor();            // a reload stays in the task
  same(await main.locator('tr.rb-row').count(), 1, 'records listed after a reload');
  const redraws = await page.evaluate(() => new Promise(resolve => {
    let n = 0;
    const seen = new MutationObserver(list => { n += list.filter(m => m.target.id === 'main').length; });
    seen.observe(document.getElementById('main'), {childList: true});
    setTimeout(() => { seen.disconnect(); resolve(n); }, 9000);
  }));
  must(redraws <= 3, `the page of the task was drawn ${redraws} times in 9 s with nothing changing`);

  // 4 ---- back to the list; the other two cards
  await main.locator('.tw-back [data-action="ht-back"]').click();
  await card('搬运').waitFor();
  await outside();
  same(await page.locator('#breadcrumb').innerText(), '验证与测试', 'the path in the top bar on the list');
  await card('不属于任何任务的记录').locator('[data-action="ht-open"]').click();
  await main.locator('.ht-head h1', {hasText: '不属于任何任务的记录'}).waitFor();
  same(await main.locator('tr.rb-row').count(), 1, 'records of no task');
  await has(main.locator('tr.rb-row').first(), ['货架取件']);
  same(await main.locator('.ht-head [data-action]').count(), 0, 'nothing is started from the records of no task');
  await main.locator('.tw-back [data-action="ht-back"]').click();
  await card('搬运').locator('[data-action="ht-open"]').click();
  await main.locator('.ht-head h1', {hasText: '搬运'}).waitFor();
  await has(main, ['这个任务还没有测试记录', '还没有绑定应用']);
  must(await main.locator('.empty [data-action="harness-pick"]').count() === 1, 'a task without records offers the first check');
  same(await page.evaluate(id => projectId === id, carry), true, 'the current task inside 搬运');
  await shots('3-empty-task');
  // Another page and back: still inside the task that was open; the sidebar item leads there.
  await open('deployment');
  await open('harness');
  await main.locator('.ht-head h1', {hasText: '搬运'}).waitFor();

  // The page of a task is the page of the current task: choosing another task on 工作台 is followed here.
  await page.evaluate(id => { twSelect(id); location.hash = 'overview'; }, patrol);
  await page.locator('#navigation a[href="#overview"].active').waitFor();
  await open('harness');
  await main.locator('.ht-head h1', {hasText: '仓库巡检'}).waitFor();
  same(await page.evaluate(id => projectId === id, patrol), true, 'the current task was not changed back');
  // Opened afresh from another page, with the two remembered tasks different: the current one is shown, and stays current.
  await page.evaluate(id => { sessionStorage.setItem('brain-harness-task', id); location.hash = 'overview'; }, carry);
  await page.locator('#navigation a[href="#overview"].active').waitFor();
  await page.reload();
  await page.locator('#navigation a[href="#overview"].active').waitFor();
  await page.waitForFunction(() => state.projects.length === 2);
  await open('harness');
  await main.locator('.ht-head h1', {hasText: '仓库巡检'}).waitFor();
  same(await page.evaluate(id => projectId === id, patrol), true, 'the current task after a reload elsewhere');
  same(await main.locator('tr.rb-row').count(), 1, 'the records of the task shown after a reload elsewhere');
  // A remembered task that is gone: the list.
  await page.evaluate(() => { htRemember('task-that-is-gone'); render(); });
  await card('搬运').waitFor();
  await outside();
  same(await page.evaluate(() => sessionStorage.getItem('brain-harness-task')), null, 'a task that is gone is forgotten');

  must(!errors.length, 'page errors: ' + errors.join(' | '));
  await browser.close();
  console.log(`harness tasks browser (${engine.name()}): passed`);
})().catch(async error => { await failed(); console.error(error); process.exit(1); });
