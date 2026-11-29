// The duck performs a trained skill in 仿真试运行: stage, a frame sequence while it runs, the run record.
const fs = require('fs');
const path = require('path');
const {open, shot, go, SHOTS, HERE} = require('./common.cjs');
const made = JSON.parse(fs.readFileSync(path.join(HERE, 'demo-made.json')));

(async () => {
  const {browser, page} = await open('#simulation');
  const root = page.locator('.tsim');
  const eventually = async (check, what, timeout = 120000) => {
    const until = Date.now() + timeout;
    for (;;) {
      if (await check().catch(() => false)) return;
      if (Date.now() > until) throw Error(what);
      await page.waitForTimeout(250);
    }
  };
  const card = root.locator(`[data-tsim-task="${made.t1}"]`);
  await card.waitFor();
  await card.locator('[data-tsim-open]').click();
  await root.locator('.tsim-skill-card').first().waitFor();
  await page.waitForTimeout(1500);
  await shot(page, '10-sim-skills');

  const which = process.argv[2] || 'duck.' + made.shows[0].id;
  await root.locator(`[data-tsim-skill-card="${which}"] [data-tsim-skill-open]`).click();
  await root.locator('[data-tsim-enter]').waitFor();
  await root.locator('[data-tsim-enter]').click();
  await root.locator('.tsim-stage[data-running="1"]').waitFor({timeout: 240000});
  await eventually(() => root.locator('.tsim-frame').evaluate(img => !img.hidden && img.naturalWidth > 0), 'no live picture');
  const panel = root.locator(`.tsim-skill[data-tsim-skill="${which}"]`);
  await eventually(async () => !(await panel.locator('[data-tsim-run]').isDisabled()), 'cannot run');
  await page.waitForTimeout(1500);
  await shot(page, '11-sim-entered');

  await panel.locator('[data-tsim-run]').click();
  const run = page.locator('#dialog[open] form[data-form="sim-run"]');
  await run.waitFor();
  await shot(page, '12-sim-run-form');
  await run.locator('[type=submit]').click();
  // a sequence of the whole page while the show runs
  const seq = path.join(SHOTS, 'seq-' + which.replace('.', '-'));
  fs.mkdirSync(seq, {recursive: true});
  const begun = Date.now();
  let n = 0, done = false;
  while (!done && Date.now() - begun < 90000) {
    await page.screenshot({path: path.join(seq, String(n).padStart(4, '0') + '.jpg'), type: 'jpeg', quality: 92});
    fs.appendFileSync(path.join(seq, 'times.txt'), `${n} ${Date.now() - begun}\n`);
    n += 1;
    done = (await root.locator('.tsim-run').innerText().catch(() => '')).includes('已完成');
  }
  console.log('frames', n, 'ms', Date.now() - begun, 'done', done);
  await page.waitForTimeout(1500);
  await shot(page, '13-sim-finished');
  await page.evaluate(() => document.querySelector('#content-scroll')?.scrollTo(0, 99999));
  await page.waitForTimeout(800);
  await shot(page, '14-sim-runs-list');

  const row = page.locator('#main [data-rb-sim] tr.rb-row [data-action="rb-open"]').first();
  if (await row.count()) {
    await row.click();
    await page.waitForFunction(() => location.hash === '#record');
    await page.waitForTimeout(2500);
    await shot(page, '15-record');
    await shot(page, '15-record-full', {fullPage: true});
  }
  for (const hash of ['#simulation', '#harness', '#deployment', '#overview']) {
    await go(page, hash);
    await page.waitForTimeout(1500);
    await shot(page, '16-after' + hash.replace('#', '-'));
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
