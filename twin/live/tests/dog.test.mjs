import test from 'node:test';
import assert from 'node:assert/strict';
import { Box3, Vector3 } from 'three';
import { readFileSync } from 'node:fs';
import { dog, sensors } from '../src/dog.js';

const root = dog();
root.updateMatrixWorld(true);
const cad = root.getObjectByName('L2U_CAD');
const bounds = (obj) => new Box3().setFromObject(obj, true);
const at = (obj) => obj.getWorldPosition(new Vector3()).toArray();
function near(a, b, tol = 1e-6) {
  assert.equal(a.length, b.length);
  a.forEach((n, i) => assert.ok(Math.abs(n - b[i]) < tol, a + ' vs ' + b));
}
test('17 original V4 links retain all triangles and 16 separate joint pivots', () => {
  assert.equal(root.name, 'DogRoot');
  const ids = new Set();
  root.traverse((n) => {
    assert.match(n.name, /^[a-zA-Z][a-zA-Z0-9_]*$/);
    assert.ok(!ids.has(n.name), n.name);
    ids.add(n.name);
    if (n.isMesh) assert.ok(n.material.isMeshStandardMaterial);
  });
  const meshes = [],
    joints = [];
  cad.traverse((n) => {
    if (n.isMesh) meshes.push(n);
    if (n.name.endsWith('_JOINT')) joints.push(n);
  });
  assert.equal(meshes.length, 17);
  assert.equal(joints.length, 16);
  let sum = 0;
  for (const m of meshes) {
    const geo = m.geometry;
    const original = readFileSync(new URL('../inputs/dog/' + m.name + '.STL', import.meta.url));
    assert.equal(original.readUInt32LE(80) * 3, geo.index.count);
    sum += geo.index.count / 3;
    assert.ok(geo.attributes.normal.array.every(Number.isFinite));
  }
  assert.equal(sum, 528392);
});
test('body, headset and tires are in the +Z forward scene frame', () => {
  near(bounds(cad).min.toArray(), [-0.2868503, 0, -0.42585158]);
  near(bounds(cad).max.toArray(), [0.28644776, 0.20690448, 0.35759622]);
  near(at(root.getObjectByName('BASE_LINK')), sensors.base);
  near(sensors.base, [0, 0.0788, 0]);
  near(sensors.front, [-0.00536554, 0.14811929, 0.2771458]);
  near(sensors.rear, [-0.00477808, 0.13882801, -0.21554534]);
  near(at(root.getObjectByName('Payload_Cylinder')), sensors.top);
  assert.ok(sensors.top[1] > 0.3 && sensors.top[1] < 0.56);
  assert.ok(root.getObjectByName('VideoPayload').userData.estimated);
});
test('wheel centers follow historical joint sample within 1 micron', () => {
  for (const [key, xyz] of Object.entries({
    FBL: [0.196178, 0.058042, 0.268062],
    FAR: [-0.196584, 0.0586, 0.268392],
    RBL: [0.197626, 0.058688, -0.172239],
    RAR: [-0.19795, 0.058464, -0.171873],
  })) {
    const node = cad.getObjectByName(key + '_FOOT_LINK');
    near(at(node), xyz);
    const min = bounds(node).min.y;
    assert.ok(min >= 0.0026 && min <= 0.0046);
  }
});
test('joint movement only moves descendants, frame roots remain independent', () => {
  const leg = cad.getObjectByName('FBL_HIP_JOINT');
  const self = cad.getObjectByName('FBL_FOOT_LINK'),
    other = cad.getObjectByName('FAR_FOOT_LINK');
  const q = leg.quaternion.clone(),
    a = at(self),
    b = at(other);
  leg.rotateY(0.1);
  assert.ok(new Vector3(...a).distanceTo(new Vector3(...at(self))) > 0.001);
  near(at(other), b);
  leg.quaternion.copy(q);
  near(at(self), a);
});
test('scan pose uses measured joints, gravitational alignment and lowest tire', () => {
  const scan = dog('scan');
  const frame = scan.getObjectByName('L2U_CAD');
  const sample = JSON.parse(readFileSync(new URL('../inputs/dog/scan.json', import.meta.url)));
  near(scan.userData.base, [0, 0.37426777, 0]);
  near(at(scan.getObjectByName('BASE_LINK')), scan.userData.base);
  near(new Vector3(...sample.imu).normalize().applyQuaternion(frame.quaternion).toArray(), [0, 1, 0]);
  const meshes = [];
  scan.traverse((n) => {
    if (n.isMesh) meshes.push(n);
  });
  assert.equal(meshes.length, 17);
  assert.ok(!scan.getObjectByName('VideoPayload'));
  near(bounds(scan).min.toArray(), [-0.25081257, 0, -0.37765957]);
  near(bounds(scan).max.toArray(), [0.2426463, 0.50367462, 0.3537145]);
  near(scan.userData.front, [-0.00487987, 0.45571524, 0.27383616]);
  near(scan.userData.rear, [-0.0044219, 0.42480881, -0.21797255]);
  for (const wheel of meshes.filter((m) => m.name.includes('_FOOT_'))) {
    assert.ok(Math.abs(bounds(wheel).min.y) < 0.003);
  }
  assert.throws(() => dog('unknown'));
});

test('S2 captures its own 16 joints, without video payload', () => {
  const low = dog('low');
  assert.equal(low.getObjectByName('VideoPayload'), undefined);
  const angles = JSON.parse(readFileSync('inputs/dog/low.json')).angles;
  assert.equal(Object.keys(angles).length, 16);
  for (const [name, value] of Object.entries(angles))
    assert.equal(low.getObjectByName(name).userData.angle_rad, value);
  assert.ok(Math.abs(bounds(low).min.y) < 0.001);
});
