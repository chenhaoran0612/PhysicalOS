// Renders the film frame by frame: opens src/index.html in headless Chromium, asks for each moment with
// seek(t) and saves a picture. Several pages work on separate ranges at once.
//
//   node tools/render.cjs                    all frames -> out/frames/%05d.jpg
//   node tools/render.cjs --range 123,143    only those seconds again
//   node tools/render.cjs --stills 3,12,30   single moments (seconds) -> out/stills/<t>.jpg
//   PROMO_VARIANT=tech renders tech/index.html into out/tech/
//   PLAYWRIGHT_MODULE=<path> overrides where Playwright is loaded from; WORKERS=<n> (default 4)
const fs = require('fs');
const path = require('path');
const {pathToFileURL} = require('url');
const playwright = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const ROOT = path.resolve(__dirname, '..');
const VARIANT = process.env.PROMO_VARIANT || '';            // another cut kept in its own folder, e.g. tech
const PAGE = pathToFileURL(path.join(ROOT, VARIANT || 'src', 'index.html')).href;
const OUT = path.join(ROOT, 'out', VARIANT);
const SIZE = {width: 1920, height: 1080};
const WORKERS = Number(process.env.WORKERS || 4);
const QUALITY = 95;

async function openPage(browser) {
  const page = await (await browser.newContext({viewport: SIZE, deviceScaleFactor: 1})).newPage();
  page.on('pageerror', error => { throw error; });
  await page.goto(PAGE);
  await page.waitForFunction(() => window.ready === true, null, {timeout: 120000});
  return page;
}

async function stills(browser, moments) {
  const out = path.join(OUT, 'stills');
  fs.mkdirSync(out, {recursive: true});
  const page = await openPage(browser);
  for (const t of moments) {
    await page.evaluate(time => window.seek(time), t);
    await page.screenshot({path: path.join(out, String(t).padStart(6, '0') + '.jpg'), type: 'jpeg', quality: 88});
  }
}

async function frames(browser) {
  const out = path.join(OUT, 'frames');
  fs.mkdirSync(out, {recursive: true});
  const first = await openPage(browser);
  const {fps, duration} = await first.evaluate(() => window.PROMO);
  const range = process.argv.indexOf('--range');             // --range 123,143 renders only those seconds again
  const [begin, end] = range > 0 ? process.argv[range + 1].split(',').map(Number) : [0, duration];
  const offset = Math.round(begin * fps), total = Math.round(end * fps);
  const share = Math.ceil((total - offset) / WORKERS);
  let done = 0;
  const work = async (page, from) => {
    for (let frame = from; frame < Math.min(total, from + share); frame += 1) {
      await page.evaluate(time => window.seek(time), frame / fps);
      await page.screenshot({path: path.join(out, String(frame).padStart(5, '0') + '.jpg'), type: 'jpeg', quality: QUALITY});
      done += 1;
      if (done % 300 === 0) console.log(`${done} / ${total}`);
    }
  };
  const pages = [first];
  while (pages.length < WORKERS) pages.push(await openPage(browser));
  await Promise.all(pages.map((page, index) => work(page, offset + index * share)));
  console.log(`frames: ${total}`);
}

(async () => {
  const browser = await playwright.chromium.launch();
  try {
    const at = process.argv.indexOf('--stills');
    if (at > 0) await stills(browser, process.argv[at + 1].split(',').map(Number));
    else await frames(browser);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exit(1); });
