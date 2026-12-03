// Browser acceptance for issue #102 (关闭按钮): a dialog that opens does not show its cross as chosen, and
// the cross is smaller. Checked for the dialog of the console and for the one that opens above it.
//   node tests/dialog_close_browser.cjs <fixture-config.json> [screenshot-dir]
// Fixture: tests/ux01_browser_fixture.py (a fresh state directory; the server needs NEUXMIND_MAIL_DEV_ECHO=1).
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app.
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const {gateSignIn} = require('./gate_helper.cjs');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const BOX_MAX = 28;      // px, the button
const BOX_MIN = 24;      // px, still easy to hit
const CROSS_MAX = 16;    // px, the drawn cross (it was about 25)

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || process.env.BRAIN_QA_CONFIG || '/tmp/neuxmind-ux01-qa.json'));
  const shots = process.argv[3] || 'artifacts';
  fs.mkdirSync(shots, {recursive: true});
  const browser = await engine.launch(engine.name() === 'chromium' ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const context = await browser.newContext({viewport: {width: 1440, height: 1000}});
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const check = (condition, message) => { if (!condition) throw Error(message); };

  await page.goto(cfg.url);
  await gateSignIn(page, {name: '关闭按钮验收', email: `close-${Date.now()}@example.test`,
                          password: 'Pw1' + crypto.randomBytes(9).toString('hex')});
  await page.locator('#navigation').waitFor();

  // What the cross of the open dialog `selector` looks like, and where the keyboard is.
  const look = selector => page.evaluate(sel => {
    const box = document.querySelector(sel), cross = box.querySelector('.close-dialog');
    const style = getComputedStyle(cross), rect = cross.getBoundingClientRect(), drawn = cross.querySelector('svg.nx-i');
    const head = cross.closest('.dialog-head').getBoundingClientRect(), outer = box.getBoundingClientRect();
    return {
      open: box.open, focusIsCross: document.activeElement === cross, focusInside: box.contains(document.activeElement),
      ringed: cross.matches(':focus-visible'), outline: style.outlineStyle, outlineWidth: style.outlineWidth,
      dialogOutline: getComputedStyle(box).outlineStyle,
      width: rect.width, height: rect.height, crossWidth: drawn ? drawn.getBoundingClientRect().width : -1,
      crossHeight: drawn ? drawn.getBoundingClientRect().height : -1,
      insideHead: rect.top >= head.top && rect.bottom <= head.bottom && rect.right <= outer.right,
      label: cross.getAttribute('aria-label'), text: cross.textContent.trim(),
      named: (document.getElementById(box.getAttribute('aria-labelledby') || '') || {}).textContent || '',
      title: box.querySelector('.dialog-head h2').textContent,
    };
  }, selector);
  const fine = (seen, where) => {
    check(seen.open, `${where}: the dialog is not open`);
    check(!seen.focusIsCross && !seen.ringed, `${where}: the cross has the keyboard when the dialog opens: ${JSON.stringify(seen)}`);
    check(seen.focusInside, `${where}: the keyboard is not in the dialog, Escape would not close it: ${JSON.stringify(seen)}`);
    check(seen.dialogOutline === 'none', `${where}: the dialog is ringed instead: ${seen.dialogOutline}`);
    check(seen.width <= BOX_MAX && seen.height <= BOX_MAX && seen.width >= BOX_MIN && seen.height >= BOX_MIN,
          `${where}: the button is ${seen.width} × ${seen.height}, wanted ${BOX_MIN}–${BOX_MAX}`);
    check(seen.crossWidth > 8 && seen.crossWidth <= CROSS_MAX && seen.crossHeight <= CROSS_MAX,
          `${where}: the cross is drawn ${seen.crossWidth} × ${seen.crossHeight}, wanted at most ${CROSS_MAX}`);
    check(seen.named && seen.named === seen.title, `${where}: the dialog is not named by its title: ${JSON.stringify(seen)}`);
    check(seen.insideHead, `${where}: the button leaves the head of the dialog`);
    check(seen.label === '关闭' && seen.text === '×', `${where}: the button no longer reads 关闭 / ×: ${JSON.stringify(seen)}`);
  };

  // The browser tells the page that a dialog closed a moment after it did, and the page then closes the dialog
  // above it (remote_calls.js). Every close here waits for that, so a late one cannot close what the next step opens.
  const closing = async (how, selector = '#dialog') => {
    await page.evaluate(sel => { window.dcClosed = new Promise(done => document.querySelector(sel).addEventListener('close', done, {once: true})); }, selector);
    await how();
    await page.evaluate(() => window.dcClosed);
    check(!await page.evaluate(sel => document.querySelector(sel).open, selector), selector + ' did not close');
  };

  // 1. A dialog with only a head and words; a form; a wide one. Each opens with nothing chosen.
  const openers = [
    ['a form', () => action('project-add')],
    ['a plain dialog', () => dialog('标题', '一句说明', '<div class="dialog-body"><p>内容</p></div>')],
    ['a wide dialog', () => { dialog('标题', '', '<div class="dialog-body"><p>内容</p></div>'); document.querySelector('#dialog').classList.add('wide'); }],
  ];
  for (const [where, open] of openers) {
    await page.evaluate(open);
    await page.locator('#dialog[open] .close-dialog svg.nx-i').waitFor();
    fine(await look('#dialog'), where);
    if (where === 'a form') await page.screenshot({path: path.join(shots, 'dialog-close-form.png')});
    await closing(() => page.locator('#dialog .close-dialog').click());      // and the smaller cross still closes it
  }

  // 2. Escape closes a dialog that was just opened (the keyboard is in it, on nothing).
  await page.evaluate(() => action('project-add'));
  await page.locator('#dialog[open] .close-dialog svg.nx-i').waitFor();
  await closing(() => page.keyboard.press('Escape'));

  // 3. With the keyboard the cross is the first stop, and then it is shown.
  await page.evaluate(() => action('project-add'));
  await page.locator('#dialog[open] .close-dialog svg.nx-i').waitFor();
  await page.keyboard.press(engine.name() === 'webkit' ? 'Alt+Tab' : 'Tab');
  const tabbed = await look('#dialog');
  check(tabbed.focusIsCross && tabbed.ringed && tabbed.outline !== 'none' && parseFloat(tabbed.outlineWidth) >= 2,
        'reached with Tab, the cross is not shown as the place of the keyboard: ' + JSON.stringify(tabbed));
  await closing(() => page.keyboard.press('Enter'));

  // 4. A dialog that puts the keyboard on a field of its own keeps it there.
  await page.evaluate(() => {
    const box = document.querySelector('#dialog');
    document.querySelector('#dialog-content').innerHTML = '<div class="dialog-head"><div><h2>标题</h2><p></p></div>' +
      '<button type="button" class="close-dialog" aria-label="关闭" data-action="close">×</button></div>' +
      '<div class="dialog-body"><input id="dc-own" autofocus></div>';
    box.showModal();
  });
  check(await page.evaluate(() => document.activeElement.id) === 'dc-own', 'a field with autofocus lost the keyboard');
  await closing(() => page.locator('#dialog .close-dialog').click());

  // 5. The dialog that opens above another one.
  await page.evaluate(() => { action('project-add'); });
  await page.locator('#dialog[open] .close-dialog svg.nx-i').waitFor();
  await page.evaluate(() => subDialog('要继续吗', '一句说明', '<div class="dialog-footer"><button type="button" class="button secondary" data-sub-dialog-close>取消</button></div>'));
  await page.locator('#sub-dialog[open] .close-dialog svg.nx-i').waitFor();
  fine(await look('#sub-dialog'), 'the dialog above');
  await page.screenshot({path: path.join(shots, 'dialog-close-above.png')});
  await closing(() => page.locator('#sub-dialog .close-dialog').click(), '#sub-dialog');
  check(await page.evaluate(() => document.querySelector('#dialog').open), 'closing the dialog above closed the one below');
  await closing(() => page.locator('#dialog .close-dialog').click());

  check(!errors.length, 'page errors: ' + errors.join(' | '));
  await browser.close();
  console.log('dialog_close_browser: passed on ' + engine.name());
})().catch(error => { console.error('dialog_close_browser FAILED: ' + error.message); process.exit(1); });
