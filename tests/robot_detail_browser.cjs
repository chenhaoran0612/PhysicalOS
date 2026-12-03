const {gateSignIn} = require('./gate_helper.cjs');
// Browser acceptance for issue #103: the robot's 能力与技能 dialog in the order a person uses it.
//   line    what the robot is on one line (connection, brand and model, type) with 重新读取 / 连接检查
//   order   skills first, then what it can do, then safety, then the folds
//   skills  no skill: one line, not a large empty block; an installed one is a row with 运行
//   safety  the e-stop state and 安全限值 side by side; a latched e-stop moves them to the top
//   folds   远程调用, 一致性测试, 云平台模型 closed at first; one a person opened stays open over 重新读取
//   narrow  nothing runs out of the dialog at phone width
// Start tests/robot_detail_browser_fixture.py first (the fixture of ux01).
// Usage: node tests/robot_detail_browser.cjs [config.json] [screenshot-dir]
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const fs = require('fs');
const path = require('path');

const configPath = process.argv[2] || '/tmp/neuxmind-ux01-qa.json';
const shots = process.argv[3] || 'artifacts';

(async () => {
  const cfg = JSON.parse(fs.readFileSync(configPath));
  fs.mkdirSync(shots, {recursive: true});
  const browser = await engine.launch();
  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  page.setDefaultTimeout(30000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const shot = name => page.screenshot({path: path.join(shots, name + '.png')});
  const dlg = sel => page.locator('#dialog[open] ' + sel);
  const must = (ok, message) => { if (!ok) throw Error(message); };
  const top = async sel => (await dlg(sel).first().boundingBox()).y;
  const openDetail = async id => {
    await page.evaluate(robot => action('detail-robots', robot), id);
    await dlg('.rd-body .cap-list').waitFor({timeout: 60000});
    await dlg('#safety-limits-section').waitFor();
    await dlg('#robot-safety .section-head').waitFor();
  };

  await page.goto(cfg.url + '/#robots');
  await gateSignIn(page, {name: '看能力的人', email: 'detail@example.test', password: 'detail-' + Date.now() + '-pw1'});
  const quad = await page.evaluate(async () => {
    await refresh(true);
    const made = await api('sims', {profile_id: 'neuxmind-quadruped'});      // the example quadruped: starts without a model package
    await refresh(true);
    return made.id;
  });
  await openDetail(quad);

  // ---------------------------------------------------------------- line
  const strip = await dlg('.rd-strip').innerText();
  for (const text of ['连接', '已连接', '品牌 / 型号', '本体类型', '重新读取', '连接检查']) must(strip.includes(text), 'The line about the robot lacks: ' + text);
  must(await dlg('.detail-meta').count() === 0, 'The grid of boxes is still drawn');
  must((await dlg('.rd-strip').boundingBox()).height < 110, 'The line about the robot takes more than a line or two');
  must(await dlg('.dialog-body > .button-row').count() === 0, 'The buttons are still at the foot of the dialog');

  // ---------------------------------------------------------------- order
  const order = [await top('.rd-strip'), await top('#robot-skills'), await top('.cap-list'), await top('#robot-safety'), await top('.rd-folds')];
  must(order.every((y, i) => i === 0 || y > order[i - 1]), 'Not in the order line, skills, capabilities, safety, folds: ' + order);

  // ---------------------------------------------------------------- skills
  must((await dlg('.rd-skills').innerText()).includes('这台机器人还没有安装技能包'), 'No skill installed is not said');
  must(await dlg('.rd-skills .empty').count() === 0, 'No skill installed is still a large empty block');
  must((await dlg('.rd-skills').boundingBox()).height < 160, 'The section without skills is not short');
  must(await dlg('#robot-skills [data-action="skillpkg-open"]').isVisible(), 'The way to install a skill is not on the head');
  const tags = await dlg('.cap-row').first().evaluate(row => {
    const name = row.querySelector('.cap-name b').getBoundingClientRect(), kind = row.querySelector('.cap-tags').getBoundingClientRect();
    return Math.abs((name.top + name.bottom) / 2 - (kind.top + kind.bottom) / 2);
  });
  must(tags < 8, 'Kind and safety of a capability are not on its name line');
  await shot('1-no-skill');
  const installed = await page.evaluate(async robot => {
    const offered = (await api('skills/examples', {robot_id: robot, project_id: projectId})).items;
    const preview = await api('skills/package-preview', {robot_id: robot, example: offered[0].example, project_id: projectId});
    const done = await api('skills/package-install', {robot_id: robot, example: offered[0].example, package_digest: preview.package_digest,
      request_id: newRequestId(), project_id: projectId});
    return {status: done.status, id: done.skill_id};
  }, quad);
  must(installed.status === 'succeeded', 'The example skill was not installed: ' + JSON.stringify(installed));
  await dlg('.rd-strip [data-action="detail-robots"]').click();
  const row = dlg('.rd-skill', {hasText: installed.id + '@'});
  await row.waitFor();
  must(await row.locator('[data-action="sim-run"]').isVisible(), 'The installed skill has no run button');
  must(await top('.rd-skill') < await top('.cap-list'), 'The installed skill is below the capability list');

  // ---------------------------------------------------------------- safety
  await dlg('#safety-limits-section').waitFor();
  const side = await page.evaluate(() => {
    const grid = document.querySelector('#dialog .rd-safety-grid');
    const a = document.querySelector('#robot-safety').getBoundingClientRect(), b = document.querySelector('#safety-limits-section').getBoundingClientRect();
    return {inGrid: [...grid.children].map(c => c.id), side: b.left >= a.right - 1, top: Math.abs(a.top - b.top) < 2};
  });
  must(side.inGrid.join() === 'robot-safety,safety-limits-section' && side.side && side.top, 'The e-stop state and 安全限值 are not side by side: ' + JSON.stringify(side));

  // ---------------------------------------------------------------- folds
  const folds = await dlg('.rd-fold').evaluateAll(list => list.map(f => [f.dataset.rdFold, f.open]));
  must(JSON.stringify(folds.map(f => f[0])) === JSON.stringify(['remote', 'conformance', 'models', 'device']), 'The folds are not 远程调用, 一致性测试, 云平台模型, 设备: ' + JSON.stringify(folds));
  must(folds.every(f => f[1] === false), 'A fold is open before anyone opened it');
  must(!(await dlg('#remote-calls').isVisible()) && !(await dlg('#adapt-conformance').isVisible()), 'What is under a closed fold is shown');
  must(await dlg('.rd-caps .detail-split > div').count() === 1, 'Room is kept beside the capabilities for a report that does not exist');
  await dlg('.rd-fold[data-rd-fold="remote"] > summary').click();
  await dlg('#remote-calls #remote-body').waitFor();
  must(await dlg('.rd-fold[data-rd-fold="remote"] .remote-section > .section-head').isHidden(), 'The fold repeats its own name inside');
  await dlg('.rd-fold[data-rd-fold="models"] > summary').click();
  must(await dlg('[data-action="cloud-models-for"]').isVisible(), 'The models fold does not open');
  await shot('2-folds-open');
  await dlg('.rd-strip [data-action="detail-robots"]').click();
  await page.waitForFunction(() => document.querySelector('#dialog .rd-fold[data-rd-fold="remote"]')?.open === true &&
    document.querySelector('#dialog #remote-calls #remote-body'));
  must(await dlg('.rd-fold[data-rd-fold="models"]').evaluate(f => f.open), '重新读取 closed a fold a person opened');
  must(!(await dlg('.rd-fold[data-rd-fold="conformance"]').evaluate(f => f.open)), '重新读取 opened a fold nobody opened');
  await dlg('.rd-fold[data-rd-fold="remote"] > summary').click();
  await dlg('.rd-fold[data-rd-fold="models"] > summary').click();
  await page.waitForFunction(() => sessionStorage.getItem('brain-robot-detail-folds') === '[]', null, {timeout: 5000})
    .catch(() => { throw Error('Closing a fold is not remembered'); });

  // ---------------------------------------------------------------- narrow
  await page.setViewportSize({width: 375, height: 800});
  const wide = await dlg('.dialog-body').evaluate(body => [...body.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > body.getBoundingClientRect().right + 1)
    .map(e => e.className || e.tagName).slice(0, 5));
  must(wide.length === 0, 'At phone width these run out of the dialog: ' + wide.join(' | '));
  await shot('3-narrow');
  await page.setViewportSize({width: 1440, height: 900});

  // ---------------------------------------------------------------- a latched e-stop comes first
  const stopped = await page.evaluate(robot => api('robots/stop', {robot_id: robot, project_id: projectId}), quad);
  must(stopped.status === 'accepted', 'The stop was not accepted: ' + JSON.stringify(stopped));
  await page.evaluate(() => refresh(true));
  await openDetail(quad);
  await dlg('#robot-safety [data-action="robot-reset"]').waitFor({timeout: 20000});
  must(await top('#robot-safety') < await top('#robot-skills'), 'A latched e-stop is not above the skills');
  must(await top('.rd-strip') < await top('#robot-safety'), 'The line about the robot is no longer first');
  await shot('4-latched');

  must(errors.length === 0, 'page errors: ' + errors.join(' | '));
  console.log(JSON.stringify({ok: true, checks: 'line, order, skills, safety, folds, narrow, latched'}));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
