// Run with node codex/check.cjs and a locally installed Playwright.
// Set PLAYWRIGHT_MODULE for an installation outside Node's module search path.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const { pathToFileURL } = require('node:url');
const vm = require('node:vm');

const screenplay = [
  ['准备好，让机器人真正上岗了吗？'],
  ['AgentOS for Physical Agent', 'NeuxMind.AI 星尘浩宇'],
  ['为机器人而生的端侧 AI 大脑：感知、决策、执行，本地完成'],
  ['让机器人更聪明', '端侧物理模型', '多模态感知', '任务推理'],
  ['一个大脑，适配多种本体', '四足', '人形', '机械臂', '移动', '清洁'],
  ['芯片中立，算力按需选', 'Lite 6 TOPS', 'Standard 48 TOPS', 'Pro 最高 275 TOPS'],
  ['弱网、断网，照常执行', '本地自主决策', '实时任务响应', '异常恢复'],
  ['更快，更小，更省数据', '神兽 PTM：推理 3.14×', '体积 −66%', '适配数据 −35%（阶段性验证）'],
  ['从开发到交付，一条路走通', '数据与仿真', '模型训练', '验证', '交付'],
  ['越用，越强', '真实数据回流', '递归自我改进'],
  ['云端练脑，端侧干活'],
  ['AgentOS for Physical Agent', '下一代 Physical Agent 技术栈', 'One Brain, Many Bodies', 'Work Everywhere'],
  ['NeuxMind.AI'],
];
const normalize = value => value.replace(/[\s｜]/g, '');
const digits = value => value.match(/\d+(?:\.\d+)?/g) ?? [];

function readTimeline() {
  const window = {};
  const file = path.join(__dirname, 'data.js');
  vm.runInNewContext(readFileSync(file, 'utf8'), { window }, { filename: file });
  return JSON.parse(JSON.stringify(window.PROMO));
}

test('the timeline has 13 consecutive frame-aligned scenes and a reveal at 5 seconds', () => {
  const { fps, duration, scenes, duck } = readTimeline();
  assert.equal(fps, 30);
  assert.equal(duration, 85);
  assert.equal(scenes.length, screenplay.length);
  assert.equal(scenes[1].start, 5);

  let expectedStart = 0;
  for (const [index, scene] of scenes.entries()) {
    assert.equal(scene.id, `s${String(index + 1).padStart(2, '0')}`);
    assert.equal(scene.start, expectedStart, `${scene.id} has a gap or overlap`);
    assert.ok(scene.duration > 0 && Number.isInteger(scene.duration * fps), `${scene.id} duration must align to frames`);
    assert.equal(scene.voice_at, 0);
    assert.deepEqual(scene.subtitles, []);
    expectedStart = scene.start + scene.duration;
  }
  assert.equal(expectedStart, duration);
  assert.ok(duck.times.length > 1, 'the simulation recording must have multiple frames');
  assert.ok(duck.times.every((time, index) => Number.isFinite(time) && (index === 0 || time >= duck.times[index - 1])));
});

function inspectFrame({ id, time }) {
  function isVisible(element) {
    for (let ancestor = element; ancestor; ancestor = ancestor.parentElement) {
      const { display, opacity, visibility } = getComputedStyle(ancestor);
      if (display === 'none' || Number(opacity) < 0.1 || visibility !== 'visible') return false;
    }
    return true;
  }

  function textOnScreen(section) {
    const walker = document.createTreeWalker(section, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    const chunks = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node instanceof HTMLImageElement && isVisible(node) && node.naturalWidth > 0) {
        chunks.push(node.alt);
      }
      if (node.nodeType === Node.TEXT_NODE && node.textContent.trim() && isVisible(node.parentElement)) {
        const range = document.createRange();
        range.selectNode(node);
        const { left, right, top, bottom } = range.getBoundingClientRect();
        if (right > 0 && bottom > 0 && left < innerWidth && top < innerHeight) chunks.push(node.textContent);
      }
    }
    return chunks.join(' ');
  }

  return Promise.resolve(window.seek(time)).then(() => {
    const active = [...document.querySelectorAll('.scene[data-id]')].filter(isVisible);
    const section = active.find(element => element.dataset.id === id);
    return {
      active: active.map(element => element.dataset.id),
      copy: section ? textOnScreen(section) : '',
      simulation: section?.querySelector('[data-duck]')?.getAttribute('src') ?? null,
      missing: [...document.images]
        .filter(image => image.complete && image.naturalWidth === 0 && image.getAttribute('src'))
        .map(image => image.getAttribute('src')),
    };
  });
}

test('headless Chromium shows the supplied copy and loads assets while offline', async t => {
  const { scenes } = readTimeline();
  const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
  const executablePath = process.env.CHROMIUM_EXECUTABLE;
  const browser = await chromium.launch({ executablePath });
  t.after(() => browser.close());
  const context = await browser.newContext({ offline: true, viewport: { width: 1920, height: 1080 } });
  const requests = [];
  await context.route(/^https?:\/\//, route => {
    requests.push(route.request().url());
    return route.abort();
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(pathToFileURL(path.join(__dirname, 'index.html')).href);
  await page.waitForFunction(() => window.ready === true, null, { timeout: 15000 })
    .catch(error => { throw new Error(`Page did not become ready. ${errors.join(' ')}`, { cause: error }); });

  const launch = await page.evaluate(inspectFrame, { id: 's02', time: 5 });
  assert.ok(normalize(launch.copy).includes(normalize(screenplay[1][0])), 'The product name must show at the 5-second frame');
  for (const time of [-1, null, Number.NaN]) {
    const opening = await page.evaluate(inspectFrame, { id: 's01', time });
    assert.deepEqual(opening.active, ['s01'], 'Invalid or earlier times must stay in the first scene');
  }
  const end = await page.evaluate(inspectFrame, { id: 's13', time: 85 });
  assert.deepEqual(end.active, ['s13']);
  assert.equal(end.copy, 'NeuxMind.AI', 'The final frame must keep the brand wordmark on-screen');

  for (const [index, { id, start, duration }] of scenes.entries()) {
    const copy = screenplay[index];
    const frames = [];
    const allowedDigits = new Set(copy.flatMap(digits));
    for (const fraction of [0.35, 0.55, 0.75]) {
      const frame = await page.evaluate(inspectFrame, { id, time: start + duration * fraction });
      assert.deepEqual(frame.active, [id], `Incorrect active scene at ${id} ${fraction}`);
      assert.deepEqual(frame.missing, [], `Missing images when rendering ${id}`);
      assert.ok(digits(frame.copy).every(value => allowedDigits.has(value)), `Unexpected displayed digits in ${id}: ${frame.copy}`);
      frames.push(normalize(frame.copy));
    }
    for (const line of copy) {
      assert.ok(frames.some(frame => frame.includes(normalize(line))), `${id} never displayed “${line}” at the sampled times`);
    }
    assert.ok(frames.includes(normalize(copy.join(''))), `${id} must display the complete supplied copy without extra lines`);
  }
  const { id, start } = scenes[9];
  const later = await page.evaluate(inspectFrame, { id, time: start + 4 });
  const earlier = await page.evaluate(inspectFrame, { id, time: start + 2 });
  const repeated = await page.evaluate(inspectFrame, { id, time: start + 4 });
  assert.ok(later.simulation && earlier.simulation, 'Scene 10 must show the simulation capture');
  assert.notEqual(earlier.simulation, later.simulation, 'The recording must advance as time changes');
  assert.equal(repeated.simulation, later.simulation, 'Seeking backward and forward must reproduce the same frame');
  assert.deepEqual(requests, [], 'All dependencies must be local');
  assert.deepEqual(errors, [], 'The renderer must run without browser errors');
});
