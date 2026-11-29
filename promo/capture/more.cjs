// Live status of running simulated robots, and the real-robot form.
const fs = require('fs');
const path = require('path');
const {open, shot, go, HERE} = require('./common.cjs');
const made = JSON.parse(fs.readFileSync(path.join(HERE, 'demo-made.json')));

(async () => {
  const {browser, page} = await open('#robots');
  const step = async (name, run) => { try { await run(); } catch (e) { console.error('STEP FAILED', name, String(e.message).split('\n')[0]); } };
  await step('real', async () => {
    await page.getByRole('button', {name: /添加机器人/}).first().click();
    await page.locator('#dialog[open]').waitFor();
    console.log(await page.locator('#dialog[open]').evaluate(d => [...d.querySelectorAll('button,a,[data-action]')].map(b => (b.dataset.action || b.tagName) + '|' + b.innerText.trim().slice(0, 10)).join('  ')));
    await page.locator('#dialog[open] button, #dialog[open] [data-action]').filter({hasText: '真机'}).first().click();
    await page.waitForTimeout(1200);
    await shot(page, '23-real-form');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(500);
  });
  for (const id of ['unitree-go2', 'unitree-g1', 'zsibot-l2u', 'unitree-z1']) {
    await step(id, async () => {
      await go(page, '#robots');
      await page.evaluate(r => action('sim-live', r), made.robots[id]).catch(async () => {
        await page.locator(`[data-action="sim-live"][data-id="${made.robots[id]}"]`).first().click({force: true});
      });
      await page.locator('#dialog[open]').waitFor({timeout: 8000});
      await page.waitForTimeout(6000);
      await shot(page, '32-live-' + id);
      await page.keyboard.press('Escape');
      await page.waitForTimeout(500);
    });
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
