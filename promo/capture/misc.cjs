// Dialogs and inner pages: add a robot, live status, an application, a model, training.
const fs = require('fs');
const path = require('path');
const {open, shot, go, playwright, URL, VIEW, HERE} = require('./common.cjs');
const made = JSON.parse(fs.readFileSync(path.join(HERE, 'demo-made.json')));
const only = process.argv.slice(2);
const want = name => !only.length || only.includes(name);

(async () => {
  const step = async (name, run) => {
    if (!want(name)) return;
    try { await run(); } catch (e) { console.error('STEP FAILED', name, String(e.message).split('\n')[0]); }
  };
  // the sign-in page, before any session
  await step('login', async () => {
    const browser = await playwright.chromium.launch();
    const page = await (await browser.newContext({viewport: VIEW, deviceScaleFactor: 2, locale: 'zh-CN'})).newPage();
    await page.goto(URL);
    await page.locator('#auth-gate form[data-acct-form]').first().waitFor();
    await page.waitForTimeout(1500);
    await shot(page, '20-login');
    await browser.close();
  });

  const {browser, page} = await open('#robots');
  const close = async () => { await page.keyboard.press('Escape'); await page.waitForTimeout(400); };

  await step('add', async () => {
    await go(page, '#robots');
    await page.getByRole('button', {name: /添加机器人/}).first().click();
    await page.locator('#dialog[open]').waitFor();
    await page.waitForTimeout(600);
    await shot(page, '21-add-two-ways');
    await page.locator('#dialog[open]').getByText('仿真机器人').first().click();
    const form = page.locator('#dialog[open] form[data-form="sim-add"]');
    await form.waitFor();
    for (const type of ['quadruped', 'biped', 'manipulator', 'wheel_legged']) {
      await form.locator(`input[name=sim_type][value=${type}]`).check({force: true});
      await page.waitForTimeout(900);
      await shot(page, '22-sim-add-' + type);
    }
    await close();
    await page.getByRole('button', {name: /添加机器人/}).first().click();
    await page.locator('#dialog[open]').waitFor();
    await page.locator('#dialog[open]').getByText('真机').first().click();
    await page.waitForTimeout(900);
    await shot(page, '23-real-form');
    await close();
  });

  await step('live', async () => {
    await go(page, '#robots');
    for (const id of ['unitree-go2', 'unitree-g1', 'unitree-z1', 'zsibot-l2u']) {
      const robot = made.robots[id];
      if (!robot) continue;
      await page.evaluate(r => api('sims/start', {robot_id: r}).catch(e => console.error(e.message)), robot);
    }
    await page.waitForTimeout(15000);
    await page.evaluate(() => refresh(true));
    await page.waitForTimeout(1500);
    await shot(page, '24-robots-running');
    const info = await page.evaluate(() => [...document.querySelectorAll('#main [data-action]')].slice(0, 60).map(b => b.dataset.action + '|' + b.innerText.trim().slice(0, 12)));
    console.log(info.join('  '));
  });

  await step('app', async () => {
    await go(page, '#skills');
    await page.waitForTimeout(800);
    await shot(page, '25-apps');
    await page.locator('.ag-card, [data-ag-card]').first().click();
    await page.waitForTimeout(1800);
    await shot(page, '26-app-page');
    await shot(page, '26-app-page-full', {fullPage: true});
  });

  await step('models', async () => {
    await go(page, '#models');
    await page.waitForTimeout(1000);
    await shot(page, '27-models');
    await page.locator('#main').getByRole('button', {name: '查看'}).first().click();
    await page.waitForTimeout(1800);
    await shot(page, '28-model');
    await go(page, '#training');
    await page.waitForTimeout(1500);
    await shot(page, '29-training');
    await page.evaluate(() => document.querySelector('#content-scroll').scrollTo(0, 620));
    await page.waitForTimeout(1200);
    await shot(page, '29-training-b');
    await page.evaluate(() => document.querySelector('#content-scroll').scrollTo(0, 1300));
    await page.waitForTimeout(1200);
    await shot(page, '29-training-c');
    await go(page, '#datasets');
    await page.waitForTimeout(1000);
    await shot(page, '30-datasets');
  });

  await step('task', async () => {
    await go(page, '#overview');
    await page.locator(`[data-tw-task="${made.t1}"] a, [data-tw-task="${made.t1}"] button`).first().click().catch(async () => {
      await page.getByText('进入任务').last().click();
    });
    await page.waitForTimeout(1800);
    await shot(page, '31-task');
    await shot(page, '31-task-full', {fullPage: true});
  });
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
