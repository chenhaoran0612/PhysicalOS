import { checkDisplay } from './display.mjs';
import { chromium } from 'playwright';
import { once } from 'node:events';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
const backend = process.env.REMOTE_ROOT || resolve('remote');
const { createAPI } = await import(pathToFileURL(resolve(backend, 'server/http.mjs')));
let state = 'live';
const task = {
  session: 'dog',
  mode: 'live',
  phase: 'idle',
  since: 0,
  revision: 1,
  detail: '',
  action: null,
  available: [],
};
const dog = {
  aligned: true,
  online: true,
  position: { x: -0.049, y: 0.039, yaw: 3.29 },
  posture: 'lie_down',
  moving: false,
  location: 'home',
};
const control = {
  mode: 'live',
  issue() {
    throw Error('unexpected action');
  },
  status() {
    const now = Math.floor(Date.now() / 1000);
    const pose =
      state === 'away'
        ? { ...dog, posture: 'walk', position: { x: 2.12, y: 0.3, yaw: 52.4 }, location: 'aisle' }
        : state === 'crate'
          ? { ...dog, posture: 'walk', position: { x: 1.319, y: -0.873, yaw: -3.9 }, location: 'away' }
          : dog;
    return {
      ...task,
      devices: {
        dog: { ...task, phase: state === 'paused' ? 'running' : 'idle' },
        ducks: { ...task, session: 'ducks' },
      },
      fleet: {
        dog: {
          ...pose,
          at: state === 'stale' ? now - 6 : now,
          online: !['paused', 'offline'].includes(state),
        },
      },
    };
  },
};
const server = process.argv[2] ? null : createAPI({ control });
if (server) {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
}
const base = process.argv[2] || 'http://127.0.0.1:' + server.address().port;
const browser = await chromium.launch({
  channel: 'chrome',
  args: ['--enable-unsafe-swiftshader', '--disable-background-timer-throttling'],
});
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 930 } });
  const errors = [],
    req = [];
  page.on('request', (r) => {
    if (!/^https?:/.test(r.url())) return;
    const u = new URL(r.url());
    req.push(u.pathname);
    if (u.origin !== base || r.method() !== 'GET' || u.pathname === '/v1/action')
      errors.push('unexpected request ' + u.pathname);
  });
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => {
    if (m.type() === 'error') console.log(m.text().slice(0, 130));
  });
  page.setDefaultTimeout(18000);
  if (server) {
    const home = await page.request.get(base + '/');
    assert.equal(home.status(), 200);
    assert.match(await home.text(), /<a id="twin-link" href="\/twin"/);
  }
  const res = await page.goto(base + '/twin');
  assert.equal(res.status(), 200);
  await page.locator('body[data-ready=true]').waitFor();
  const status = (s) => page.locator('body[data-feed="' + s + '"]').waitFor();
  const actor = () => page.locator('body').getAttribute('data-actor');
  const click = (s) => page.locator(s).click();
  const shot = async (name) => {
    await page.waitForTimeout(350);
    await page.screenshot({ path: 'qa/' + (server ? 'mock-' : 'real-') + name + '.png' });
  };
  if (server) await status('live');
  else {
    await page
      .waitForFunction(
        () => ['live', 'radar', 'paused', 'outside'].includes(document.body.dataset.feed),
        null,
        { timeout: 12000 },
      )
      .catch(() => console.log('no available live pose'));
  }
  console.log(await page.locator('#telemetry').innerText(), await actor());
  await shot('start');
  await checkDisplay(
    page,
    shot,
    server
      ? (next) => {
          state = next;
        }
      : null,
  );
  await click('[data-tab="objects"]');
  assert.equal(await page.locator('[data-tab="objects"]').innerText(), '物品 · 5');
  assert.deepEqual(
    await page.locator('#list [data-id]').evaluateAll((rows) => rows.map((row) => row.dataset.id)),
    ['A01', 'A02', 'A03', 'A04', 'A06'],
  );
  await click('#tags');
  await shot('cleared');
  await click('#tags');
  for (const [id, name] of [
    ['A03', 'racks'],
    ['A06', 'sign'],
    ['A01', 'crate-empty'],
  ]) {
    await click('#list [data-id="' + id + '"]');
    await click('#move');
    await shot(name);
  }
  await click('#reset');

  await click('[data-view="top"]');
  await click('[data-layer="grid"]');
  await shot('map');
  if (server || (await page.locator('#locate').isEnabled())) {
    await click('#locate');
    await shot('near');
  } else {
    assert.equal(await actor(), 'none');
    assert.equal(await page.locator('#dogLabel').isVisible(), false);
  }
  await click('#reset');
  if (server) {
    assert.equal(await actor(), 'LIVE');
    assert.ok(req.includes('/v1/status') && req.includes('/v1/connect'));
    state = 'crate';
    await page.waitForFunction(() => document.querySelector('#rx').textContent.includes('1.319'));
    await shot('crate');
    assert.equal(await page.locator('#labels [data-id="P1"]').isVisible(), false);
    state = 'away';
    await page.waitForFunction(() => document.querySelector('#rx').textContent.includes('2.120'));
    await shot('away');
    await click('#list [data-id="P1"]');
    assert.equal(await actor(), 'LIVE');
    await click('#move');
    assert.equal(await actor(), 'P1');
    await page.waitForTimeout(1250);
    assert.equal(await actor(), 'P1');
    await click('#locate');
    assert.equal(await actor(), 'LIVE');
    await click('#reset');
    for (const v of ['paused', 'offline', 'stale']) {
      state = v;
      await status(v);
      assert.equal(await actor(), 'none');
    }
    await shot('stale');
    state = 'live';
    await status('live');
    await click('[data-tab="scans"]');
    assert.equal(await actor(), 'LIVE');
    await click('[data-view="top"]');
    await click('#compare');
    assert.equal(await actor(), 'O');
    state = 'offline';
    await status('offline');
    await click('#back');
    assert.equal(await actor(), 'none');
    state = 'live';
    await status('live');
    await click('#compare');
    state = 'away';
    await page.waitForFunction(() => document.querySelector('#rx').textContent.includes('2.120'));
    await page.keyboard.press('Escape');
    assert.equal(await actor(), 'LIVE');
    await page.locator('#dogLabel').waitFor({ state: 'visible', timeout: 3000 });
    await click('#compare');
    state = 'offline';
    await status('offline');
    await page.keyboard.press('Escape');
    assert.equal(await actor(), 'none');
    state = 'live';
    await status('live');
    await click('#reset');
    await page.route('**/v1/status', (route) => route.abort());
    await status('lost');
    assert.equal(await actor(), 'none');
    await page.unroute('**/v1/status');
    await status('live');
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await shot('mobile');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  assert.deepEqual(errors, []);
  console.log('OK read only', new Set(req));
} finally {
  await browser.close();
  server?.closeAllConnections();
  server?.close();
}
