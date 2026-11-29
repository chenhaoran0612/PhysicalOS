// Pure-logic checks of web/sim_orbit.js (issue #96): what a movement of the mouse asks the backend for.
//   node tests/sim_orbit_logic.cjs
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const sandbox = {};
vm.createContext(sandbox);
const o = vm.runInContext(readFileSync('web/sim_orbit.js', 'utf8') + '\n;({orbitChange, orbitKey, orbitSrc, orbitState})', sandbox);
let checks = 0;
const same = (actual, expected, what) => { assert.equal(JSON.stringify(actual), JSON.stringify(expected), what); checks += 1; };

same(o.orbitChange(0, 0, 0), {turn: 0, tilt: 0, zoom: 1}, 'no movement changes nothing');
same(o.orbitChange(100, 0, 0), {turn: -35, tilt: 0, zoom: 1}, 'dragging right turns the place with the hand');
same(o.orbitChange(0, 40, 0), {turn: 0, tilt: -10, zoom: 1}, 'dragging down looks from higher up');
same(o.orbitChange(0, 0, 100).zoom > 1 && o.orbitChange(0, 0, -100).zoom < 1, true, 'the wheel towards oneself moves away');
same([o.orbitChange(0, 0, 1e6).zoom, o.orbitChange(0, 0, -1e6).zoom], [4, 0.25], 'one turn of the wheel is bounded');
same(o.orbitKey('robot:robot-1'), {kind: 'robot', id: 'robot-1', key: 'robot:robot-1'}, 'a robot');
same(o.orbitKey('scene:task-scene-9').kind, 'scene', 'an environment');
same([o.orbitKey('other:x'), o.orbitKey('scene:'), o.orbitKey(''), o.orbitKey(undefined)], [null, null, null, null], 'anything else is not turned');
same(o.orbitSrc('scene:a', '/preview'), '/preview', 'an environment nobody turned shows its preview');
o.orbitState.turned['scene:a'] = '/orbit';
same(o.orbitSrc('scene:a', '/preview'), '/orbit', 'a turned one stays turned when the page is drawn again');
// The pages load without this file too (their own logic checks do).
for (const page of ['task_sim.js', 'mujoco_sim.js', 'duck.js']) {
  const text = readFileSync('web/' + page, 'utf8');
  same(text.includes('data-orbit') || text.includes('dataset.orbit'), true, page + ' marks its picture');
  same(/ORBIT_HINT|[^.\w]orbitSrc\(/.test(text.replace(/typeof orbitSrc === 'function' \? orbitSrc/g, '')), false, page + ' does not need this file to load');
}
console.log(`sim_orbit_logic: ${checks} checks passed`);
