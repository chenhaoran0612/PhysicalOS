// Shared by the browser acceptance tests since issue #87: 部署与运行 (#deployment) lists the tasks, and
// the releases and records are inside a task. A script that reads a release or a record there opens
// the card first:
//   await require('./deploy_tasks_helper.cjs').openDeployRecords(page);            // the first card that has something
//   await require('./deploy_tasks_helper.cjs').openDeployRecords(page, '仓库巡检');   // the card of that task
// Goes to #deployment when the page is elsewhere, and back to the cards when a task is open.
async function openDeployRecords(page, name = '') {
  if (await page.evaluate(() => location.hash) !== '#deployment') await page.evaluate(() => { location.hash = 'deployment'; });
  await page.locator('#main .dt-cards, #main .dt-head, #main .dt-none').first().waitFor();
  if (await page.locator('#main .dt-head').count()) {
    await page.locator('#main .tw-back a').click();
    await page.locator('#main .dt-cards').waitFor();
  }
  const cards = page.locator('#main .dt-card');
  const card = (name ? cards.filter({has: page.locator('h3', {hasText: name})}) : page.locator('#main .dt-card:not([data-dt-status="none"])')).first();
  await card.locator('[data-action="dt-open"]').click();
  await page.locator('#main .dt-head').waitFor();
}

module.exports = {openDeployRecords};
