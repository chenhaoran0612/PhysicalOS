const {gateSignIn} = require('./gate_helper.cjs');
// Browser acceptance for issue #108: 多机编排 on the page of a task — choose several robots of two brands and
// models, put skills on the time line (one row per robot, 「全体机器人」 at once), change and move them, run the
// whole plan with one button, stop a run, and find everything again after a reload.
// Start tests/task_group_browser_fixture.py first (made-up duck kits: simulated robots only).
// Usage: node tests/task_group_browser.cjs [config.json] [screenshot-dir]     BRAIN_BROWSER=webkit for WebKit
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
  const section = page.locator('#task-group'), dialog = page.locator('#dialog[open]');
  const lanes = section.locator('.tg-lane'), cues = section.locator('.tg-cue');
  const closed = () => page.locator('#dialog[open]').waitFor({state: 'detached'}).catch(() => page.waitForFunction(() => !document.querySelector('#dialog').open));
  const says = async (locator, text, timeout = 20000) => {
    const until = Date.now() + timeout;
    for (;;) {
      const now = await locator.innerText().catch(() => '');
      if (now.includes(text)) return now;
      if (Date.now() > until) throw Error(`Never read 「${text}」; it says 「${now}」`);
      await page.waitForTimeout(100);
    }
  };
  const step = text => console.log('  ok  ' + text);

  await page.goto(cfg.url + '/#overview');
  const secret = 'tg' + Math.random().toString(36).slice(2, 10) + '108x';
  await gateSignIn(page, {name: '多机编排', email: `tg108-${Date.now()}@example.test`, password: secret});
  await page.evaluate(async ({MICRO, WONDER}) => {
    const task = await api('projects', {name: '群舞排练', objective: '三台机器人按同一只表做动作'});
    for (const id of [MICRO, MICRO, WONDER]) await api('sims', {profile_id: id});
    await refresh(true);
    projectId = task.id; sessionStorage.setItem('brain-project', task.id); location.hash = 'task';
  }, {MICRO, WONDER});

  // 1. a task with no line-up says what the section is for and offers the robots of the account
  await section.locator('.tg-empty').waitFor();
  await says(section, '可以是不同品牌型号的机器人');
  await section.locator('[data-action="tgroup-robots"]').click();
  must(await dialog.locator('.tg-pick').count() === 3, 'the picker does not list the three robots of the account');
  for (const box of await dialog.locator('.tg-pick input').all()) await box.check();
  await dialog.locator('[type=submit]').click();
  await lanes.nth(2).waitFor();
  must(await lanes.count() === 3, 'the line-up does not have three rows');
  const who = await section.locator('.tg-who').allInnerTexts();
  must(who[0].includes('01') && who[2].includes('03'), `the rows are not numbered: ${who}`);
  must(who.filter(text => text.includes('Microduck AD-P102')).length === 2 && who.filter(text => text.includes('WonderDuck')).length === 1,
       `the line-up does not show two brands and models: ${who}`);
  await says(section, '还没有动作');
  must(await section.locator('[data-action="tgroup-start"]').isDisabled(), 'a plan without actions can be started');
  step('three robots of two brands and models are the line-up of the task');

  // 2. 「全体机器人」: a skill only one brand has goes to its robots, and the page says who was left out
  await section.locator('[data-action="tgroup-add"]').click();
  await dialog.locator('[name=lane]').waitFor();
  must(await dialog.locator('[name=lane]').inputValue() === 'all', 'a new action is not for all robots by default');
  const offered = await dialog.locator('[name=skill_id] option').evaluateAll(options => options.map(o => o.value));
  must(offered.includes('duck.nod') && offered.includes('wonderduck.wave'), `the skills of both brands are not offered: ${offered}`);
  await dialog.locator('[name=skill_id]').selectOption('duck.nod');
  await dialog.locator('[name=duration_s]').fill('6');
  await dialog.locator('[type=submit]').click();
  await says(page.locator('#toast'), '03 号没有这个技能');
  await cues.nth(1).waitFor();
  must(await cues.count() === 2, 'the action for all did not land on the two robots that have the skill');
  must(await lanes.nth(2).locator('.tg-cue').count() === 0, 'the robot without the skill got the action');
  step('an action for all robots lands on those that have the skill');

  // 3. one row: the third robot's own skill; then a second action for 01 after its first
  await section.locator('[data-action="tgroup-add"]').click();
  await dialog.locator('[name=lane]').selectOption('2');
  const own = await dialog.locator('[name=skill_id] option').evaluateAll(options => options.map(o => o.value));
  must(own.length && own.every(id => id.startsWith('wonderduck.')), `the third robot is offered another robot's skills: ${own}`);
  await dialog.locator('[name=skill_id]').selectOption('wonderduck.wave');
  must(await dialog.locator('[name=at_s]').inputValue() === '0', 'an empty row does not start at 0');
  await dialog.locator('[name=at_s]').fill('2');
  await dialog.locator('[name=duration_s]').fill('6');
  await dialog.locator('[type=submit]').click();
  await lanes.nth(2).locator('.tg-cue').waitFor();
  await section.locator('[data-action="tgroup-add"]').click();
  await dialog.locator('[name=lane]').selectOption('0');
  must(await dialog.locator('[name=at_s]').inputValue() === '6', 'a new action does not start where the row ends');
  await dialog.locator('[name=skill_id]').selectOption('duck.nod');
  await dialog.locator('[name=at_s]').fill('3');                              // inside the first one: refused, in words
  await dialog.locator('[type=submit]').click();
  await says(dialog.locator('.form-error'), '一台机器人一次只能做一个动作');
  await dialog.locator('[name=at_s]').fill('8');
  await dialog.locator('[name=duration_s]').fill('6');
  await dialog.locator('[type=submit]').click();
  await page.waitForFunction(() => document.querySelectorAll('#task-group .tg-cue').length === 4);
  step('each robot takes its own skills; two actions of one robot may not overlap');
  await shot('task-group-plan');

  // 4. change one action; move a row (its actions go with the robot)
  await lanes.nth(1).locator('.tg-cue').click();
  must(await dialog.locator('[name=skill_id]').inputValue() === 'duck.nod', 'the action form does not open on the action');
  await dialog.locator('[name=at_s]').fill('1');
  await dialog.locator('[type=submit]').click();
  await page.waitForFunction(() => document.querySelector('#task-group .tg-lane:nth-of-type(3) .tg-cue')?.title.startsWith('0:01'));
  const third = (await section.locator('.tg-who strong').allInnerTexts())[2];
  await lanes.nth(2).hover();
  await lanes.nth(2).locator('[data-action="tgroup-up"]').click();
  await page.waitForFunction(name => document.querySelectorAll('#task-group .tg-who strong')[1]?.textContent === name, third);
  must((await lanes.nth(1).locator('.tg-cue').getAttribute('title')).includes('动作 wave'), 'the moved robot lost its action');
  await lanes.nth(1).hover();
  await lanes.nth(1).locator('[data-action="tgroup-down"]').click();
  await page.waitForFunction(name => document.querySelectorAll('#task-group .tg-who strong')[2]?.textContent === name, third);
  step('an action can be changed and a row moved');

  // 5. one button runs the whole plan; simulated robots are asked nothing
  await section.locator('[data-action="tgroup-start"]').click();
  await says(dialog, '3 台机器人 · 4 个动作');
  must(await dialog.locator('input[type=checkbox]').count() === 0, 'simulated robots are asked for a confirmation');
  await dialog.locator('[type=submit]').click();
  await section.locator('.tg-run.is-running').waitFor();
  must(await section.locator('[data-action="tgroup-stop"]').count() === 1 && await section.locator('[data-action="tgroup-add"]').count() === 0,
       'a running plan can still be edited');
  await page.waitForFunction(() => document.querySelector('#task-group .tg-cue.is-running, #task-group .tg-cue.is-succeeded'), null, {timeout: 60000});
  await shot('task-group-running');
  await section.locator('.tg-run:not(.is-running)').waitFor({timeout: 120000});
  const ended = await section.locator('.tg-run').innerText();
  must(ended.includes('上次运行：运行结束') && ended.includes('完成 4') && ended.includes('失败 0'), `the run did not go through: ${ended}`);
  must(await section.locator('.tg-cue.is-succeeded').count() === 4, 'the time line does not show the four actions as done');
  await shot('task-group-ended');
  step('the whole plan ran on three robots: ' + ended.replace(/\s+/g, ' '));

  // 6. a run can be stopped for everybody
  await section.locator('[data-action="tgroup-start"]').click();
  await dialog.locator('[type=submit]').click();
  await section.locator('.tg-run.is-running').waitFor();
  await section.locator('[data-action="tgroup-stop"]').click();                // at once: an action lasts a second here
  await section.locator('.tg-run:not(.is-running)').waitFor({timeout: 60000});
  const stopped = await section.locator('.tg-run').innerText();
  must(stopped.includes('上次运行：已停止') && !stopped.includes('没有做 0'), `the stop is not shown: ${stopped}`);
  step('「全部停止」 ends the run: ' + stopped.split('\n')[0]);

  // 7. the plan is the task's: there after a reload, and another task has none
  await page.reload();
  await lanes.nth(2).waitFor();
  must(await cues.count() === 4, 'the plan is not there after a reload');
  await page.evaluate(async () => {
    const other = await api('projects', {name: '另一个任务', objective: '什么都没有排'});
    await refresh(true);
    projectId = other.id; sessionStorage.setItem('brain-project', other.id); render();
  });
  await section.locator('.tg-empty').waitFor();
  step('the plan stays with its task');

  must(!errors.length, 'page errors: ' + errors.join(' | '));
  await browser.close();
  console.log('task_group_browser: all steps passed');
})().catch(error => { console.error('FAILED', error); process.exit(1); });
