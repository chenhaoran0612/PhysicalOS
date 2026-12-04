const {gateSignIn} = require('./gate_helper.cjs');
// Browser acceptance for issue #101: a second duck with skill models (the WonderDuck) on 「训练与改进」 and in
// 「模型库」 — the two ducks as two tabs, a simulated WonderDuck of its own brand and model, one of its ONNX
// skills run on it, its records (the sweep over conditions, what happened on the real robot), its replay,
// and that the Microduck's block is as it was.
// Start tests/duck_browser_fixture.py first (made-up kits; NX_DUCK_REAL_KIT=1 for the real ones).
// Usage: node tests/wonderduck_browser.cjs [config.json] [screenshot-dir]     BRAIN_BROWSER=webkit for WebKit
const playwright = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright');
const fs = require('fs');
const path = require('path');

const configPath = process.argv[2] || '/tmp/neuxmind-ux01-qa.json';
const shots = process.argv[3] || 'artifacts';
const engine = process.env.BRAIN_BROWSER === 'webkit' ? playwright.webkit : playwright.chromium;
const WONDER = 'hiwonder-wonderduck', MICRO = 'microduck-adp102';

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
  const block = page.locator('.duck');
  const line = block.locator('.duck-line');
  const says = async (text, timeout = 30000) => {
    const until = Date.now() + timeout;
    for (;;) {
      const now = await line.innerText();
      if (now.includes(text)) return now;
      if (Date.now() > until) throw Error(`The stage never said 「${text}」; it says 「${now}」`);
      await page.waitForTimeout(100);
    }
  };
  const tab = id => block.locator(`.duck-tab[data-duck-kit="${id}"]`);
  const head = () => block.locator('.duck-head h2').innerText();

  await page.goto(cfg.url + '/#training');
  const secret = 'wd' + Math.random().toString(36).slice(2, 10) + '101x';
  await gateSignIn(page, {name: '两只鸭', email: `duck101-${Date.now()}@example.test`, password: secret});
  await block.waitFor();
  const kits = await page.evaluate(() => state.duck_kits);
  must(kits.length === 2 && kits[0].profile_id === MICRO && kits[1].profile_id === WONDER, 'The state does not carry the two ducks');
  const wonder = kits[1], real = !wonder.shows.some(s => s.id === 'nod');
  must(wonder.available && wonder.vendor === '幻尔科技' && wonder.model === 'WonderDuck', 'The WonderDuck kit is not available: ' + wonder.problem);

  // ---- two tabs; the Microduck first, as before
  must(await block.locator('.duck-tab').count() === 2, 'There are not two tabs');
  must((await head()) === 'Microduck · AD-P102' && await tab(MICRO).getAttribute('aria-selected') === 'true', 'The Microduck is not shown first');
  const microShows = await block.locator('.duck-show').count();
  await tab(WONDER).click();
  await page.waitForFunction(() => document.querySelector('.duck-head h2').innerText === '幻尔科技 · WonderDuck');
  must(await tab(WONDER).getAttribute('aria-selected') === 'true', 'The chosen tab is not marked');
  must(await block.locator('.duck-show:not(.duck-action)').count() === wonder.shows.length, 'Not every skill model of the WonderDuck is listed');
  must(await block.locator('.duck-head img').evaluate(i => i.complete && i.naturalWidth > 0 && i.src.endsWith('/robot_images/hiwonder-wonderduck.webp')), 'The picture of the WonderDuck did not load');
  const first = wonder.shows.find(s => s.packaged);
  must((await block.locator(`.duck-show[data-duck-show="${first.id}"] .duck-skill code`).innerText()) === 'wonderduck.' + first.id, 'Its skill does not carry its own prefix');
  must((await block.locator('.duck-empty').innerText()).includes('还没有仿真小鸭'), 'Without a simulated WonderDuck the stage does not say so');
  await page.waitForFunction(() => /安装包里的记录/.test(document.querySelector('.duck-training-head p').innerText));
  must(!(await block.locator('.duck-training-head p').innerText()).includes('看板没有应答'), 'The training source speaks of a dashboard this duck does not have');
  must(await block.locator('.duck-training-head a').count() === 0, 'There is a link to a dashboard that does not exist');
  await shot('wonderduck-01-tab');

  // ---- a simulated WonderDuck: a robot of its own brand and model, not offered to the Microduck's tab
  await block.locator('[data-duck-add]').click();
  await says('站在起点，可以开始', 120000);
  const robot = await page.evaluate(() => duckRobots(state.robots, duckKit().adapter)[0]);
  must(robot && robot.status === 'connected' && robot.product.vendor === '幻尔科技' && robot.product.model === 'WonderDuck', 'The simulated robot is not a connected WonderDuck');
  must(await page.evaluate(() => duckRobots(state.robots).length) === 0, 'The simulated WonderDuck is also counted as a Microduck');
  await page.waitForFunction(id => document.querySelector(`.duck-show[data-duck-show="${id}"] .duck-skill`).dataset.tone === 'good', first.id, {timeout: 30000});

  // ---- one of its skills, run on it
  const show = real ? 'penalty' : 'nod';
  await block.locator(`[data-duck-run="${show}"]`).click();
  if (real) {
    await says('歪头瞄球', 60000);
    must(await block.locator('[data-duck-stop]').isVisible(), 'No stop button while performing');
    await page.locator('.duck-frame:not([hidden])').waitFor();
    await shot('wonderduck-02-performing');
  }
  const said = await says('完整演完', 90000);
  if (real) must(/用时 17\.9\d 秒/.test(said), 'The penalty did not take the 17.9 s of its accepted run: ' + said);
  await shot('wonderduck-03-done');

  // ---- its records: both groups, the sweep in one table, what happened on the real robot
  await block.locator(`[data-duck-evidence="${show}"]`).click();
  const panel = block.locator('[data-duck-part="evidence"]');
  await panel.locator('.duck-ev-grid').waitFor();
  const text = await panel.innerText();
  must(text.includes('固定组') && text.includes('独立组') && text.includes('条件扫描'), 'The records do not show both groups and the sweep');
  must(text.includes('真机上跑过') || !real, 'The records do not say what happened on the real robot');
  must(await panel.locator('.duck-cases').count() === 3, 'The sweep is not one table next to the two groups');
  if (!real) must(text.includes('延迟 3 步 · 6.4 V · 摩擦 0.4') && text.includes('第 9.33 秒摔倒') && text.includes('0.94 N·m'), 'The made-up records are not shown as written');
  await shot('wonderduck-04-records');
  // ---- the curves of every training run: two charts, the delivered run marked, a table behind a disclosure
  const curves = panel.locator('.duck-ev-curves');
  await curves.waitFor({timeout: 10000});
  must(await curves.locator('svg.duck-curve').count() === 2, 'The training curves are not two charts');
  must(await curves.locator('.duck-curve-dot').count() === 2 && await curves.locator('polyline.duck-curve-chosen').count() === 2, 'The delivered run is not marked in both charts');
  const told = await curves.innerText();
  must(real ? /有日志的训练 16 次/.test(told) && told.includes('v17') && told.includes('8750') : /有日志的训练 2 次/.test(told) && told.includes('v2'),
    'The sentence above the curves does not name the runs and the delivered one: ' + told.slice(0, 200));
  const box = await curves.locator('svg.duck-curve').first().boundingBox();
  must(box && box.width > 200 && box.height > 50, 'The chart has no size: ' + JSON.stringify(box));
  await curves.locator('summary').click();
  must(await curves.locator('tbody tr').count() === (real ? 16 : 2) && await curves.locator('tr[data-chosen]').count() === 1, 'The table of runs is not complete');
  await shot('wonderduck-curves');
  await panel.locator('[data-duck-evidence-close]').click();

  // ---- its replay is its own (both ducks may have a show of the same name)
  const asked = [];
  page.on('request', r => { if (r.url().includes('/api/duck/replay')) asked.push(r.url()); });
  await block.locator(`[data-duck-replay="${show}"]`).click();
  await page.waitForFunction(() => document.querySelector('.duck-video').src.includes('kit=hiwonder-wonderduck'));
  if (real) {
    await page.waitForFunction(() => document.querySelector('.duck-video').readyState >= 2, null, {timeout: 20000});
    must(await block.locator('.duck-video').evaluate(v => v.duration > 10 && v.videoWidth > 0), 'The replay video does not play');
    await shot('wonderduck-05-replay');
  }

  // ---- third round: the ready-made actions are skills too, marked as not trained; one runs; its panel has only the real runs
  must(await block.locator('.duck-action').count() === wonder.actions.length && wonder.actions.length === (real ? 9 : 2), 'The ready-made actions are not all listed');
  must(await block.locator('.duck-action .duck-factory').count() === wonder.actions.length && (await block.locator('.duck-actions-title').innerText()).includes('不是我们训练的'),
    'The ready-made actions are not marked as such');
  const action = real ? 'look_around' : 'wave';
  must((await block.locator(`.duck-action[data-duck-show="${action}"] .duck-skill code`).innerText()) === 'wonderduck.' + action, 'An action is not a skill of the robot');
  await page.waitForFunction(id => document.querySelector(`.duck-action[data-duck-show="${id}"] .duck-skill`).dataset.tone === 'good', action, {timeout: 30000});
  await page.waitForFunction(id => !document.querySelector(`[data-duck-run="${id}"]`).disabled, action, {timeout: 30000});
  await block.locator(`[data-duck-run="${action}"]`).click();
  await says('完整演完', 90000);
  await block.locator(`.duck-action [data-duck-evidence="${action}"]`).click();
  const ran = panel.locator('.duck-ev-ran');
  await ran.waitFor({timeout: 10000});
  const ranText = await panel.innerText();
  must(ranText.includes('出厂动作') && !ranText.includes('固定组') && /在真机上跑过 \d+ 次/.test(ranText) && ranText.includes('不等于通过验收'), 'An action\'s panel is not its real runs only: ' + ranText.slice(0, 200));
  const rows = await ran.locator('tbody tr').count();
  // every run the panel counts has its row (the number is the kit's: it grows when new real runs are delivered)
  const counted = Number(ranText.match(/在真机上跑过 (\d+) 次/)[1]);
  must(rows >= 1 && rows === counted, `The real runs of the action are not all listed: ${rows} of ${counted}`);
  await shot('wonderduck-set-action');
  await panel.locator('[data-duck-evidence-close]').click();
  if (!real) {                                               // the skill that fell on the real robot says so next to its acceptance
    await block.locator('[data-duck-evidence="nod"]').click();
    await panel.locator('.duck-ev-ran').waitFor({timeout: 10000});
    must((await panel.locator('.duck-ev-ran').innerText()).includes('第 9.33 秒摔倒'), 'A fall on the real robot is not shown with the skill');
    await panel.locator('[data-duck-evidence-close]').click();
  }

  // ---- the show: its acts, and one button that makes the task and the application for the simulated robot there is
  const set = block.locator('.duck-set-box');
  await set.waitFor({timeout: 10000});
  must(await set.locator('.duck-set-acts li').count() === (real ? 12 : 2) && (await set.locator('h3').innerText()).startsWith('WonderDuck '), 'The show does not list its acts');
  must(await set.locator('.duck-set-item[data-have="true"]').count() === 1 && (await set.locator('[data-duck-setup]').innerText()) === '建立演出任务', 'Before it is made only the simulated robot is there');
  must(/真机运行记录 \d+ 次/.test(await set.locator('.duck-set-real').innerText()) && (await set.innerText()).includes('接入真机后再建立一次'), 'The real runs do not wait for the real robot');
  await set.locator('[data-duck-setup]').click();
  await page.waitForFunction(() => document.querySelector('[data-duck-setup]').innerText === '再检查一次', null, {timeout: 60000});
  must(await set.locator('.duck-set-item[data-have="true"]').count() === 3, 'The task and the application were not made');
  const made = await page.evaluate(() => ({set: duckState.set, robots: duckRobots(state.robots, duckKit().adapter).length,
    task: (state.projects || []).find(p => p.id === duckState.set.task_id), app: (state.applications || []).find(a => a.id === duckState.set.application_id)}));
  must(made.robots === 1 && made.set.sim_robot_id === robot.id, 'A second simulated WonderDuck was added');
  must(made.task && made.task.name.startsWith('WonderDuck ') && made.app && made.app.steps.length === (real ? 15 : 5), 'The page does not have the new task and application: ' + JSON.stringify([made.task && made.task.name, made.app && made.app.steps.length]));
  await set.scrollIntoViewIfNeeded();
  await shot('wonderduck-set-show');

  // ---- back to the Microduck: its block as it was, without the WonderDuck's robot
  await tab(MICRO).click();
  await page.waitForFunction(() => document.querySelector('.duck-head h2').innerText === 'Microduck · AD-P102');
  must(await block.locator('.duck-show').count() === microShows, 'The Microduck lists other shows than before');
  must(await block.locator('.duck-action').count() === 0 && await block.locator('.duck-set-box').count() === 0, 'The Microduck shows the other duck\'s actions or show');
  must((await block.locator('.duck-empty').innerText()).includes('还没有仿真小鸭'), 'The Microduck tab took the simulated WonderDuck for its own');
  must(await block.locator('.duck-video').isHidden(), 'The other duck\'s replay is still showing');

  // ---- the model library: the WonderDuck's skill models are models of its own brand and model
  await page.goto(cfg.url + '/#models');
  await page.waitForFunction(() => typeof hubData === 'object' && hubData && Array.isArray(hubData.models));
  const models = await page.evaluate(() => hubData.models.filter(m => m.builtin).map(m => [m.id, m.kit, m.product.model, m.status]));
  const theirs = models.filter(m => m[1] === WONDER);
  must(theirs.length === wonder.shows.length && theirs.every(m => m[0].startsWith('hubm-wduck-') && m[2] === 'WonderDuck'), 'The model library does not list the WonderDuck\'s skill models as its own: ' + JSON.stringify(models));
  must(models.filter(m => m[1] === MICRO).every(m => m[0].startsWith('hubm-duck-')), 'The Microduck\'s models changed their ids');
  must(await page.evaluate(k => hubDucks(state, k).length, WONDER) === 1 && await page.evaluate(k => hubDucks(state, k).length, MICRO) === 0,
    'An evaluation would be offered a simulated robot of the other brand and model');
  await shot('wonderduck-06-library');

  must(!errors.length, 'Page errors: ' + errors.join(' | '));
  await browser.close();
  console.log('wonderduck_browser: ok' + (real ? ' (real kit)' : ''));
})().catch(error => { console.error(error); process.exit(1); });
