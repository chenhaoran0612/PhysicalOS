// Shared by the capture scripts: a signed-in page on the demo backend, 1600x1000 at 2x.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const playwright = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const {gateSignIn} = require('../../tests/gate_helper.cjs');

const HERE = path.resolve(__dirname, '..', 'out', 'capture');      // the account, what was made, the screenshots
const URL = process.env.PROMO_DEMO_URL || 'http://127.0.0.1:18811';
const SHOTS = path.join(HERE, 'shots');
const ACCOUNT = path.join(HERE, 'demo-account.json');
const VIEW = {width: 1600, height: 1000};

function account() {
  if (fs.existsSync(ACCOUNT)) return {...JSON.parse(fs.readFileSync(ACCOUNT)), register: false};
  const made = {name: 'NeuxMind 演示', email: 'demo@example.test', password: 'Nx' + crypto.randomBytes(9).toString('hex') + '7'};
  fs.writeFileSync(ACCOUNT, JSON.stringify(made), {mode: 0o600});
  return {...made, register: true};
}

async function open(hash = '#overview', view = VIEW) {
  fs.mkdirSync(SHOTS, {recursive: true});
  const browser = await playwright.chromium.launch();
  const context = await browser.newContext({viewport: view, deviceScaleFactor: 2, locale: 'zh-CN'});
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  page.on('pageerror', e => console.error('pageerror:', e.message));
  await page.goto(URL + '/' + hash);
  await gateSignIn(page, account());
  return {browser, page};
}

// Hide the toast and wait for fonts and pictures before a screenshot.
async function shot(page, name, options = {}) {
  await page.evaluate(async () => {
    document.querySelector('#toast')?.classList.remove('show');
    await document.fonts.ready;
    await Promise.all([...document.images].filter(i => !i.complete).map(i => new Promise(done => { i.onload = i.onerror = done; })));
  });
  await page.waitForTimeout(350);
  const file = path.join(SHOTS, name + '.png');
  await page.screenshot({path: file, ...options});
  console.log('shot', name);
  return file;
}

const go = async (page, hash) => {
  await page.evaluate(h => { location.hash = h; }, hash);
  await page.waitForTimeout(900);
  await page.evaluate(() => refresh(true)).catch(() => {});
  await page.waitForTimeout(600);
};

module.exports = {open, shot, go, URL, SHOTS, VIEW, HERE, playwright};
