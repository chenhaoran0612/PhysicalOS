import test from 'node:test';
import assert from 'node:assert/strict';
import { project, sample, Tracker } from '../src/live.js';
const now = 1797497044;
const position = { x: 1.86, y: -0.88, yaw: -0.4 };
const fixture = (values = {}, at = now) => ({
  mode: 'live',
  serverTime: at,
  devices: { dog: { phase: 'idle' } },
  fleet: {
    dog: {
      at,
      online: true,
      aligned: true,
      position,
      posture: 'walk',
      moving: false,
      location: 'rightCrate',
      ...values,
    },
  },
});
test('signed robot axes agree with the model at the taught stations', () => {
  const p = project(position);
  assert.equal(p.z, 1.86);
  assert.equal(p.x, -0.88);
  assert.equal(p.yaw, (-0.4 * Math.PI) / 180);
  assert.equal(project({ x: 1, y: 2, yaw: 90 }).yaw, Math.PI / 2);
  assert.equal(sample(fixture()).status, 'live');
  assert.equal(sample(fixture({ position: { x: 2.12, y: 0.3, yaw: 52.4 } })).actor.x, 0.3);
  assert.equal(sample(fixture({ posture: 'lie_down' })).actor.pose, 'low');
});
test('no implicit origin, simulation, extrapolation or unsafe values', () => {
  for (const p of [
    null,
    { x: 0, y: 0 },
    { ...position, yaw: 181 },
    { ...position, x: '1.2' },
    { ...position, y: NaN },
    { ...position, yaw: Infinity },
  ]) {
    assert.ok(!sample(fixture({ position: p })).actor);
  }
  for (const values of [
    { online: false },
    { aligned: false },
    { at: now + 1 },
    { at: now - 6 },
    { at: null },
    { powerOff: true },
  ]) {
    assert.ok(!sample(fixture(values)).actor);
  }
  assert.equal(sample({ ...fixture(), mode: 'demo' }).status, 'demo');
  const outside = sample(fixture({ position: { x: 2, y: 3.8, yaw: 0 } }));
  assert.ok(!outside.actor);
  assert.equal(outside.status, 'outside');
  assert.equal(outside.position.y, 3.8);
  assert.equal(
    sample({ ...fixture({ online: false }), devices: { dog: { phase: 'running' } } }).status,
    'paused',
  );
});
test('radar estimates are separate, time-gated and never presented as aligned', () => {
  const radar = { position, ageMs: 2100, state: 'matched' };
  const off = { position: null, aligned: false, busy: false, estop: false, stop: false, radar };
  assert.equal(sample(fixture(off)).status, 'radar');
  assert.ok(!sample(fixture({ ...off, moving: true })).actor);
  assert.ok(!sample(fixture({ ...off, radar: { ...radar, ageMs: 10000 } })).actor);
  assert.ok(!sample(fixture({ ...off, radar: { ...radar, state: 'uncertain' } })).actor);
  assert.ok(!sample(fixture({ ...off, at: now - 4, radar: { ...radar, ageMs: 6000 } })).actor);
});
test('monotonic freshness and stale samples, disconnect and resubscribe', () => {
  const tracker = new Tracker();
  assert.equal(tracker.current(0).status, 'waiting');
  assert.equal(tracker.receive(fixture(), 100, 100).status, 'live');
  assert.equal(tracker.receive(fixture(), 3500, 3500).status, 'live');
  assert.equal(tracker.current(5200).status, 'stale');
  assert.equal(tracker.receive(fixture(), 5300, 5300).status, 'stale');
  assert.equal(tracker.receive(fixture({}, now + 6), 6100, 6110).status, 'live');
  assert.equal(tracker.receive(fixture({}, now + 5), 6200, 6220).status, 'stale');
  tracker.disconnect();
  assert.equal(tracker.current(6300).status, 'lost');
  assert.equal(tracker.receive(fixture({}, now + 7), 7000, 7010).status, 'live');
  assert.equal(tracker.receive(fixture({}, now + 8), 8000, 13100).status, 'stale');
});
test('non-increasing sample stamps do not refresh even after a network gap', () => {
  const t = new Tracker();
  t.receive(fixture(), 100, 115);
  t.disconnect();
  assert.equal(t.receive(fixture(), 6500, 6501).status, 'stale');
  const next = fixture({ at: now + 5 }, now + 9);
  assert.equal(t.receive(next, 9000, 9020).status, 'live');
  assert.equal(t.current(10001).status, 'stale');
});
test('an unaligned radar fallback cannot extend its age on a repeat', () => {
  const t = new Tracker();
  const radar = { state: 'matched', ageMs: 9500, position };
  const raw = fixture({ aligned: false, position: null, radar, busy: false, estop: false, stop: false });
  assert.equal(t.receive(raw, 100, 110).status, 'radar');
  assert.equal(t.current(630).status, 'stale');
});
test('controller-normalized radar, ordinary motion, paused tasks and suspect origin', async () => {
  const { motionFields } = await import('../remote/server/dog-state.mjs');
  const radar = { state: 'matched', ageMs: 4600, position };
  const off = {
    aligned: false,
    radar,
    estop: false,
    stop: false,
    ...motionFields({ moving: false, busy: false, position: null, aligned: false }),
  };
  assert.equal(off.moving, null);
  assert.equal(sample(fixture(off)).status, 'radar');
  assert.equal(sample(fixture(off)).at, now - 4.6);
  assert.equal(sample(fixture({ ...off, busy: true })).status, 'unaligned');
  assert.equal(
    sample(
      fixture({
        ...off,
        busy: true,
        posture: 'lie_down',
        manager: 'Remote',
        armPaused: true,
        radar: { ...radar, armOnly: true },
      }),
    ).status,
    'radar',
  );
  const running = (action, dog) => ({ ...fixture(dog), devices: { dog: { phase: 'running', action } } });
  assert.equal(sample(running('stand', { moving: true })).status, 'live');
  for (const task of ['bottle', 'express', 'restore'])
    assert.equal(sample(running(task, { moving: true })).status, 'paused');
  assert.equal(sample(fixture({ poseGap: { state: 'jump' } })).status, 'gap');
});
test('offline frames never rewind the highest timestamp', () => {
  const t = new Tracker();
  t.receive(fixture(), 0, 1);
  assert.equal(t.receive(fixture({ online: false }, now - 2), 100, 120).status, 'offline');
  assert.equal(t.receive(fixture({}, now - 1), 200, 220).status, 'stale');
  assert.equal(t.receive(fixture(), 6200, 6220).status, 'stale');
});
