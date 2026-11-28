// Issue #86: 验证与测试 (#harness) lists the tasks; its records are on the page of a task. A browser script that
// needs a record of that page opens the task (or the card of the records of no task) that lists it:
//   await require('./harness_tasks_helper.cjs').openHarnessRecord(page, '仿真测试（不能作为现场证据）');
// The page must already be on #harness. Leaves the page inside the group that has a row with `text`.
async function openHarnessRecord(page, text) {
  await page.waitForFunction(() => typeof htGo === 'function' && document.querySelector('#main .page-head, #main .ht-head'));
  await page.evaluate(() => { if (document.querySelector('#main .ht-head')) action('ht-back'); });
  await page.locator('#main .page-head').waitFor();
  const deadline = Date.now() + 20000;
  for (;;) {
    const ids = await page.locator('#main .ht-card').evaluateAll(els => els.filter(e => !e.querySelector('.ht-count b')?.textContent.startsWith('0')).map(e => e.dataset.htTask));
    for (const id of ids) {
      await page.evaluate(task => action('ht-open', task), id);
      await page.locator('#main .ht-head').waitFor();
      if (await page.locator('#main tr.rb-row', {hasText: text}).count()) return id;
      await page.evaluate(() => action('ht-back'));
      await page.locator('#main .page-head').waitFor();
    }
    if (Date.now() > deadline) throw Error(`No task of 验证与测试 lists a record with "${text}" (cards: ${ids.length})`);
    await page.waitForTimeout(500);
  }
}
module.exports = {openHarnessRecord};
