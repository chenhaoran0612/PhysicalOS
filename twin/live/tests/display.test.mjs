import assert from 'node:assert/strict';
import test from 'node:test';
import { markerPreference, saveMarkers, setupDisplay } from '../src/display.js';
import { panel } from '../src/feed.js';

test('markers default to on, remember both choices and tolerate disabled storage', () => {
  const entries = new Map();
  globalThis.window = {
    localStorage: {
      getItem: (key) => entries.get(key),
      setItem: (key, value) => entries.set(key, value),
    },
  };
  assert.equal(markerPreference(), true);
  for (const value of [false, true]) {
    saveMarkers(value);
    assert.equal(markerPreference(), value);
  }
  globalThis.window = {
    get localStorage() {
      throw new Error('blocked');
    },
  };
  saveMarkers(false);
  assert.equal(markerPreference(), true);
});

test('fullscreen status distinguishes live, preview, offline and out-of-bounds radar', () => {
  const stageReading = {},
    quality = {},
    connection = {};
  globalThis.document = {
    body: { dataset: {} },
    getElementById: (id) => ({ stageReading, quality, connection })[id] || {},
  };
  const position = { x: 1.2, y: -0.3 };
  panel({ status: 'live', position }, null);
  assert.match(stageReading.textContent, /实时定位.*X \+1\.200.*Y -0\.300 m/);
  panel({ status: 'live', position }, 'P1');
  assert.equal(stageReading.textContent, '预览 P1');
  panel({ status: 'offline' }, null);
  assert.equal(stageReading.textContent, '设备离线');
  panel({ status: 'outside', position, estimate: true }, null);
  assert.equal(quality.textContent, '雷达估计 · 主场景外');
  assert.equal(connection.textContent, '遥控器 · 雷达估计 · 主场景外');
  assert.match(stageReading.textContent, /雷达估计.*主场景外.*X/);
});

function display(mode) {
  const listeners = {},
    attrs = {},
    span = {};
  const addEventListener = (key, cb) => {
    listeners[key] = cb;
  };
  const stage = {},
    button = {
      addEventListener,
      querySelector: () => span,
      focus() {},
      setAttribute: (key, value) => {
        attrs[key] = value;
      },
    };
  const scrolls = [],
    body = {
      classList: {
        toggle: (cls, value) => {
          attrs[cls] = value;
        },
      },
    };
  globalThis.document = {
    body,
    addEventListener,
    exitFullscreen: async () => {
      document.fullscreenElement = null;
      listeners.fullscreenchange();
    },
  };
  if (mode === 'native')
    stage.requestFullscreen = async () => {
      document.fullscreenElement = stage;
      listeners.fullscreenchange();
    };
  if (mode === 'blocked')
    stage.requestFullscreen = async () => {
      throw new Error('blocked');
    };
  globalThis.window = {
    addEventListener,
    scrollX: 0,
    scrollY: 124,
    scrollTo: (...pos) => scrolls.push(pos),
  };
  globalThis.ResizeObserver = class {
    observe(node) {
      assert.equal(node, stage);
    }
  };
  globalThis.requestAnimationFrame = (cb) => setImmediate(cb);
  let leaves = 0,
    sizes = 0;
  setupDisplay(
    stage,
    button,
    () => sizes++,
    () => leaves++,
  );
  return { attrs, scrolls, span, listeners, leaves: () => leaves, sizes: () => sizes };
}
for (const mode of ['blocked', 'absent', 'native']) {
  test(mode + ' fullscreen restores viewport and keeps Escape available after exit', async () => {
    const d = display(mode);
    await d.listeners.click();
    d.listeners.resize();
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(d.sizes(), 1);
    assert.equal(d.attrs.expanded, true);
    assert.equal(d.span.textContent, '退出全屏');
    d.listeners.keydown({ key: 'Escape', repeat: true });
    assert.equal(d.attrs['aria-pressed'], 'true');
    d.listeners.keydown({ key: 'Escape' });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(d.attrs.expanded, false);
    assert.equal(d.span.textContent, '全屏');
    assert.deepEqual(d.scrolls, [[0, 124]]);
    assert.equal(d.leaves(), 0);
    d.listeners.keydown({ key: 'Escape' });
    assert.equal(d.leaves(), 1);
  });
}
