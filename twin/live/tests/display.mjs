import assert from 'node:assert/strict';

export async function checkDisplay(page, shot, simulate) {
  const click = (s) => page.locator(s).click();
  const hidden = async () => {
    assert.equal(await page.locator('#tags').getAttribute('aria-pressed'), 'false');
    assert.equal(await page.locator('#labels button:visible, #dogLabel:visible').count(), 0);
  };
  const full = async () => {
    await page.locator('#full[aria-pressed=true]').waitFor({ timeout: 4000 });
    await page.waitForFunction(
      () =>
        ['#stage', 'canvas'].every((s) => {
          const b = document.querySelector(s).getBoundingClientRect();
          return (
            Math.abs(b.width - innerWidth) < 2 &&
            Math.abs(b.height - innerHeight) < 2 &&
            Math.abs(b.x) < 2 &&
            Math.abs(b.y) < 2
          );
        }),
      null,
      { timeout: 4000 },
    );
    assert.equal(await page.locator('header:visible,aside:visible').count(), 0);
    await hidden();
  };
  const normal = async () => {
    await page.locator('#full[aria-pressed=false]').waitFor({ timeout: 4000 });
    await page.locator('aside').waitFor();
    await hidden();
  };
  await click('#tags');
  await hidden();
  await click('[data-tab=objects]');
  await hidden();
  await click('#reset');
  await hidden();
  await click('#full');
  await full();
  await shot('fullscreen');
  if (simulate) {
    const reading = page.locator('#stageReading');
    simulate('offline');
    await page.locator('body[data-feed="offline"][data-actor="none"]').waitFor();
    assert.equal(await reading.innerText(), '设备离线');
    await hidden();
    simulate('live');
    await page.locator('body[data-feed="live"][data-actor="LIVE"]').waitFor();
    assert.match(await reading.innerText(), /实时定位.*X -0\.049.*Y \+0\.039 m/);
    await hidden();
  }
  console.log('fullscreen mode', await page.evaluate(() => document.fullscreenElement?.id || 'in-page'));
  await click('[data-view=top]');
  await hidden();
  await click('#compare');
  await click('#full');
  await normal();
  await click('#back');
  await click('#reset');
  if (simulate) {
    await page.evaluate(() =>
      Object.defineProperty(document.querySelector('#stage'), 'requestFullscreen', {
        value: async () => {
          throw new DOMException('test blocked', 'NotAllowedError');
        },
        configurable: true,
      }),
    );
    await click('#full');
    await full();
    await page.keyboard.press('Escape');
    await normal();
    await page.evaluate(() =>
      Object.defineProperty(document.querySelector('#stage'), 'requestFullscreen', {
        value: undefined,
        configurable: true,
      }),
    );
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await click('#full');
  await full();
  await shot('fullscreen-mobile');
  await page.setViewportSize({ width: 844, height: 390 });
  await full();
  await shot('fullscreen-landscape');
  await click('#full');
  await normal();
  await page.setViewportSize({ width: 320, height: 695 });
  await page.waitForFunction(() => document.querySelector('canvas').clientWidth === 320);
  const space = await page.evaluate(
    () =>
      document.querySelector('.toggle').getBoundingClientRect().left -
      document.querySelector('#views').getBoundingClientRect().right,
  );
  assert.ok(space >= 0, 'tools overlap by ' + -space);
  if (simulate) {
    await page.reload();
    await page.locator('body[data-ready=true]').waitFor();
    await hidden();
  }
  await page.setViewportSize({ width: 1440, height: 930 });
  await click('#tags');
  assert.equal(await page.locator('#tags').getAttribute('aria-pressed'), 'true');
  await page.locator('#labels button:visible').first().waitFor();
}
