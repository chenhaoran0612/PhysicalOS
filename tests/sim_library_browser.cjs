// Issue #98 browser acceptance: 「添加仿真机器人」 offers every brand and model the library has a robot model for,
// by its full name, and a robot added from one starts in MuJoCo.
// Fixture: tests/sim_library_browser_fixture.py (made-up models in the public library of a test cloud).
// Usage: node tests/sim_library_browser.cjs CONFIG.json [screenshot dir]
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app (WKWebView); default Chromium.
const {gateSignIn} = require('./gate_helper.cjs');
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

let failed = async () => {};

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || '/tmp/neuxmind-sim-library-ui.json'));
  const shots = process.argv[3] || 'artifacts';
  fs.mkdirSync(shots, {recursive: true});
  const browser = await engine.launch(engine.name() === 'chromium' ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}}), errors = [];
  require('./robots_page_helper.cjs').throughRobotsPage(page);
  page.setDefaultTimeout(20000);
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) errors.push(m.text()); });
  const shot = name => page.screenshot({path: path.join(shots, `sim-library-${name}.png`)});
  failed = async () => { await shot('failure').catch(() => {}); console.error('page errors:', errors); };
  const must = (condition, message) => { if (!condition) throw new Error(message); };
  const form = page.locator('#dialog[open] form[data-form="sim-add"]');
  const note = form.locator('.sl-note');
  const tiles = async () => (await form.locator('.sp-type').allInnerTexts()).map(t => t.replace(/\s+/g, ' ').trim());
  const options = async name => (await form.locator(`select[name="${name}"] option`).allInnerTexts()).map(t => t.trim());
  const pickType = id => form.locator(`input[name="sim_type"][value="${id}"]`).check({force: true});
  const openDialog = async () => {
    await page.evaluate(() => { location.hash = 'robots'; });
    await page.locator('[data-action="sim-add"]').first().click();
    await form.waitFor();
  };
  const result = {browser: engine.name()};

  await page.goto(cfg.url);
  await gateSignIn(page, {name: '资料库仿真验收', email: 'sim-library-' + crypto.randomBytes(4).toString('hex') + '@example.test',
    password: 'desk-' + crypto.randomBytes(8).toString('hex') + '-7'});

  // 1 · Not signed in to the cloud: the built-in profiles only, and a line saying what signing in adds.
  const builtIn = await page.evaluate(() => state.sim_catalog.profiles.filter(p => !p.library).length);
  must(await page.evaluate(() => state.sim_catalog.profiles.every(p => !p.library) && state.sim_catalog.library.state === 'signed_out'),
    'a library part is listed without a cloud account');
  await openDialog();
  await page.waitForFunction(() => document.querySelector('#dialog .sl-note')?.textContent.includes('登录云平台后'));
  await shot('1-signed-out');
  await page.locator('#dialog[open] [data-action="close"]').first().click();

  // 2 · Signed in: the dialog asks for the list and shows the library's brands and models, by their full names.
  await page.evaluate(async c => {
    await api('cloud/configure', {base_url: c.cloud});
    await api('cloud/login', {email: c.email, password: c.password});
    await refresh(true);
  }, cfg);
  await openDialog();
  await page.waitForFunction(() => document.querySelector('#dialog .sl-note')?.textContent.includes('其中 3 款用的是资料库里的机器人模型'), null, {timeout: 30000});
  const listed = await page.evaluate(() => state.sim_catalog.profiles.filter(p => p.library).map(p => [p.vendor, p.model, p.type, p.available]));
  must(JSON.stringify(listed) === JSON.stringify([['智身科技', '钢镚 L1', 'quadruped', true], ['Beam Works', 'Arm-6', 'manipulator', true],
    ['Beam Works', 'Habits-1', 'manipulator', true]]), 'the library part of the list is ' + JSON.stringify(listed));
  must(await page.evaluate(n => state.sim_catalog.profiles.filter(p => !p.library).length === n, builtIn), 'the built-in profiles changed');
  must(!JSON.stringify(await page.evaluate(() => state.sim_catalog)).includes('"zs"'), 'the short spelling zs reached the page');
  must(!(await form.innerText()).includes('Cad Only'), 'a brand with a STEP file only is offered');
  result.tiles = await tiles();
  await pickType('manipulator');
  must((await options('sim_vendor')).includes('Beam Works'), 'the made-up brand is not among the arms: ' + JSON.stringify(await options('sim_vendor')));
  await form.locator('select[name="sim_vendor"]').selectOption('Beam Works');
  must(JSON.stringify(await options('profile_id')) === JSON.stringify(['Arm-6', 'Habits-1']), 'its models are ' + JSON.stringify(await options('profile_id')));
  must((await form.locator('.sp-preview').innerText()).includes('按资料库里这个型号的机器人模型在 MuJoCo 里仿真'), 'the preview does not say where the model comes from');
  must(!(await form.locator('button[type=submit]').isDisabled()), 'a library model cannot be submitted');
  await pickType('quadruped');
  await form.locator('select[name="sim_vendor"]').selectOption('智身科技');
  must((await options('profile_id')).includes('钢镚 L1'), 'the dog imported as zs / L1 is not listed as 智身科技 钢镚 L1: ' + JSON.stringify(await options('profile_id')));
  const chosen = await form.evaluate(f => [f.querySelector('[name=sim_type]:checked')?.value, f.querySelector('[name=sim_vendor]').value,
    f.querySelector('[name=profile_id]').selectedOptions[0]?.textContent.trim()]);
  must(JSON.stringify(chosen) === JSON.stringify(['quadruped', '智身科技', '钢镚 L1']), 'the dialog shows ' + JSON.stringify(chosen));
  await shot('2-library-models');

  // 3 · Each of the three starts: fetched from the cloud, prepared, built, running, and seen in the live picture.
  const engineHere = await page.evaluate(() => state.sim_catalog.profiles.some(p => p.library && p.available));
  const started = [];
  for (const [type, vendor, model] of engineHere ? [['manipulator', 'Beam Works', 'Arm-6'], ['manipulator', 'Beam Works', 'Habits-1'], ['quadruped', '智身科技', '钢镚 L1']] : []) {
    if (!(await form.isVisible())) await openDialog();
    await page.waitForFunction(() => /其中 \d+ 款/.test(document.querySelector('#dialog .sl-note')?.textContent || ''), null, {timeout: 30000});
    await pickType(type);
    await form.locator('select[name="sim_vendor"]').selectOption(vendor);
    await form.locator('select[name="profile_id"]').selectOption({label: model});
    await form.locator('button[type=submit]').click();
    await page.locator('#dialog[open] .cap-list').waitFor({timeout: 300000});
    const robot = await page.evaluate(([v, m]) => { const r = state.robots.find(x => x.sim && x.product?.vendor === v && x.product?.model === m);
      return r && {id: r.id, name: r.name, sim: r.sim, status: r.status, family: r.family}; }, [vendor, model]);
    must(robot && robot.sim.kind === 'mujoco' && robot.sim.state === 'running' && robot.status === 'connected', `${vendor} ${model} did not start: ` + JSON.stringify(robot));
    must(robot.name === `${vendor} ${model} 仿真` && robot.family === type, 'the robot is recorded as ' + JSON.stringify(robot));
    await page.locator('#dialog[open] [data-action="close"]').first().click();
    await page.evaluate(id => action('sim-live', id), robot.id);
    const frame = page.locator('#dialog[open] #mj-frame');
    await frame.waitFor({state: 'attached', timeout: 90000});
    await page.waitForFunction(() => { const img = document.querySelector('#dialog[open] #mj-frame'); return img && !img.hidden && img.complete && img.naturalWidth > 0; }, null, {timeout: 60000});
    await shot('3-live-' + started.length);
    await page.locator('#dialog[open] [data-action="close"]').first().click();
    await page.evaluate(id => api('sims/stop', {robot_id: id}), robot.id);
    await page.evaluate(() => refresh(true));
    started.push(`${vendor} ${model}`);
  }
  if (!engineHere) console.log('sim_library_browser: no MuJoCo engine on this computer, no robot was started');
  result.started = started;

  must(!errors.length, 'Errors on the page: ' + errors.join(' | '));
  await browser.close();
  console.log('sim_library_browser: passed ' + JSON.stringify(result));
})().catch(async e => { await failed(); console.error('sim_library_browser FAILED:', e.message); process.exit(1); });
