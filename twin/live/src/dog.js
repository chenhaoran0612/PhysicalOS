import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import * as T from 'three';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeVertices, toCreasedNormals } from 'three/addons/utils/BufferGeometryUtils.js';

const fromDog = (file) => readFileSync(new URL('../inputs/dog/' + file, import.meta.url));
const spec = JSON.parse(fromDog('geometry.json').toString('utf8'));

// At the recorded lie-down pose the four belly pads are the lowest points.
const baseHeight = 0.0788;
const fromBase = ([forward, left, up]) => [left, up + baseHeight, forward];
export const sensors = Object.freeze({
  front: fromBase(spec.offsets.F_AIRY_JOINT.xyz_m),
  rear: fromBase(spec.offsets.B_AIRY_JOINT.xyz_m),
  base: fromBase([0, 0, 0]),
  top: [0, 0.469, 0.135],
});
const basis = new T.Matrix4().set(0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 1);
const color = (name, hex, roughness, metalness = 0, vertexColors = false) =>
  new T.MeshStandardMaterial({ name, color: hex, roughness, metalness, vertexColors });
const shell = color('L2U_SandAlloy', 0xba9576, 0.49, 0.26);
const linkage = color('L2U_Titanium', 0x41444c, 0.43, 0.35);
const body = color('L2U_ShellAndOptics', 0xffffff, 0.42, 0.23, true);
const tire = color('L2U_TreadAndHub', 0xffffff, 0.67, 0.08, true);
const kraft = color('Payload_Kraft', 0xbb8763, 0.79);
const tape = color('Payload_Tape', 0xf0dfd0, 0.34);
const steel = color('Payload_Alloy', 0x59606c, 0.4, 0.55);
const dark = color('Payload_Black', 0x1f252c, 0.39, 0.31);
const white = color('Payload_White', 0xebf1f3, 0.32, 0.12);
const rubber = color('Payload_Rubber', 0x11161c, 0.63);
const sand = 0xba9576;
const glass = 0x111e27;

// Face ranges correspond to separate surface islands in this specific V4 BASE_LINK.STL.
// Preserve the manufacturer's single mesh and mark the optics, bumpers and rails in vertex color.
function chassisPaint(i) {
  if ((i >= 104610 && i < 105614) || (i >= 73796 && i < 74964) || (i >= 56464 && i < 68212)) return glass;
  if ((i >= 89294 && i < 94496) || (i >= 102970 && i < 104610) || (i >= 33558 && i < 37294))
    return 0x202731;
  if ((i >= 71458 && i < 72506) || (i >= 101292 && i < 102970)) return 0x75604f;
  if (i >= 18298 && i < 29070) return 0x936d51;
  return sand;
}
function paint(geometry, isBase) {
  const position = geometry.attributes.position;
  const data = new Float32Array(position.count * 3);
  const swatch = new T.Color();
  for (let i = 0; i < position.count; i++) {
    const hex = isBase
      ? chassisPaint(Math.floor(i / 3))
      : Math.hypot(position.getX(i), position.getZ(i)) < 0.062
        ? 0x434b54
        : 0x191d23;
    swatch.setHex(hex).toArray(data, i * 3);
  }
  geometry.setAttribute('color', new T.BufferAttribute(data, 3));
}

function loadLink({ name, sha256, triangles }) {
  if (!/^(BASE|(FBL|FAR|RBL|RAR)_(ABAD|HIP|KNEE|FOOT))_LINK$/.test(name))
    throw Error('Invalid link name');
  const data = fromDog(name + '.STL');
  if (createHash('sha256').update(data).digest('hex') !== sha256 || data.length !== 84 + triangles * 50)
    throw Error('STL mismatch ' + name);
  const raw = new STLLoader().parse(
    data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength),
  );
  // The Three.js smoothing implementation groups points in 0.01-unit cells. Use a
  // micrometre-scale temporary grid, then restore the exact source positions.
  const positions = raw.attributes.position;
  raw.setAttribute('position', positions.clone());
  raw.attributes.position.array.forEach((v, i, a) => {
    a[i] = v * 10000;
  });
  const smoothed = toCreasedNormals(raw, T.MathUtils.degToRad(35));
  smoothed.setAttribute('position', positions);
  const isBase = name === 'BASE_LINK',
    isTire = name.endsWith('FOOT_LINK');
  if (isBase || isTire) paint(smoothed, isBase);
  const geometry = mergeVertices(smoothed, 1e-9);
  geometry.name = name + '_Geometry';
  const material = isBase ? body : isTire ? tire : name.endsWith('KNEE_LINK') ? linkage : shell;
  return part(name, geometry, material);
}
function group(name) {
  const node = new T.Group();
  node.name = name;
  return node;
}
function part(name, geometry, material, xyz = [0, 0, 0]) {
  const m = new T.Mesh(geometry, material);
  m.name = name;
  m.position.fromArray(xyz);
  m.castShadow = m.receiveShadow = true;
  return m;
}
const meshCache = new Map();
function linkFor(entry) {
  if (!meshCache.has(entry.name)) meshCache.set(entry.name, loadLink(entry));
  const m = meshCache.get(entry.name).clone(false);
  m.geometry = m.geometry.clone();
  return m;
}

function assembly(snapshot) {
  const frame = group('L2U_CAD');

  frame.quaternion.setFromRotationMatrix(basis);
  if (snapshot) {
    const up = new T.Vector3(...snapshot.imu).normalize();
    frame.quaternion.multiply(new T.Quaternion().setFromUnitVectors(up, new T.Vector3(0, 0, 1)));
  }
  frame.userData = {
    model: spec.model,
    sample_utc: snapshot?.joint_stamp_utc ?? spec.sample_utc,
    pose: snapshot ? 'LiDAR capture' : 'Historical lie_down',
  };
  const links = new Map(spec.links.map((entry) => [entry.name, linkFor(entry)]));
  const parents = new Map([['BASE_LINK', frame]]);
  frame.add(links.get('BASE_LINK'));
  for (const { name, angle: recorded, axis, origin, parent, child, limits } of spec.joints) {
    const angle = snapshot ? snapshot.angles[name] : recorded;
    if (!Number.isFinite(angle)) throw Error('Missing angle for ' + name);
    const joint = group(name);
    joint.position.fromArray(origin.xyz_m);
    joint.rotation.set(...origin.rpy_rad, 'ZYX');
    joint.rotateOnAxis(new T.Vector3(...axis), angle);
    joint.userData = { angle_rad: angle, axis, nominal_limits_rad: limits };
    joint.add(links.get(child));
    parents.get(parent).add(joint);
    parents.set(child, joint);
  }
  frame.position.y = -new T.Box3().setFromObject(frame, true).min.y;
  return frame;
}

function box(group, name, size, center, material, r = 0.001) {
  const geo = r > 0 ? new RoundedBoxGeometry(...size, 2, r) : new T.BoxGeometry(...size);
  group.add(part(name, geo, material, center));
}
function barrel(group, name, r, length, center, material, axis = 'y') {
  const item = part(name, new T.CylinderGeometry(r, r, length, 36), material, center);
  if (axis === 'x') item.rotation.z = -Math.PI / 2;
  if (axis === 'z') item.rotation.x = Math.PI / 2;
  group.add(item);
}
function bar(group, name, a, b, size, material) {
  const from = new T.Vector3(...a),
    to = new T.Vector3(...b);
  const mesh = part(
    name,
    new RoundedBoxGeometry(size, from.distanceTo(to), size, 2, 0.003),
    material,
    from.clone().lerp(to, 0.5).toArray(),
  );
  mesh.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), to.sub(from).normalize());
  group.add(mesh);
}
function cradle() {
  const holder = group('Estimated_Carton');
  for (const side of [1, -1]) {
    const suffix = side > 0 ? 'L' : 'R';
    box(holder, 'Base_Channel_' + suffix, [0.018, 0.0435, 0.186], [side * 0.096, 0.18825, 0], steel);
    box(
      holder,
      'Carton_Side_' + suffix,
      [0.004, 0.115, 0.394],
      [-0.005 + side * 0.119, 0.2725, 0.014],
      kraft,
      0,
    );
    box(
      holder,
      'Carton_End_' + suffix,
      [0.234, 0.115, 0.004],
      [-0.005, 0.2725, 0.014 + side * 0.195],
      kraft,
      0,
    );
    box(
      holder,
      'Carton_Band_' + suffix,
      [0.234, 0.024, 0.0008],
      [-0.005, 0.292, 0.014 + side * 0.1972],
      tape,
      0,
    );
    for (const d of [-1, 1]) {
      box(
        holder,
        'Carton_Edge_' + suffix + (d > 0 ? 'F' : 'B'),
        [0.005, 0.116, 0.017],
        [-0.005 + side * 0.119, 0.273, 0.014 + d * 0.188],
        tape,
        0,
      );
    }
  }
  box(holder, 'Carton_Bottom', [0.242, 0.005, 0.394], [-0.005, 0.2125, 0.014], kraft, 0);
  return holder;
}

function upperEquipment() {
  const upper = group('Estimated_Manipulator');
  const shoulder = [0, 0.28, 0.059],
    elbow = [0, 0.376, 0.183],
    wrist = [0, 0.409, 0.114];
  barrel(upper, 'Mount_Ring', 0.052, 0.019, [0, 0.2245, 0.059], steel);
  barrel(upper, 'Mount_Pivot', 0.04, 0.049, [0, 0.2585, 0.059], dark);
  barrel(upper, 'Shoulder', 0.028, 0.069, shoulder, dark, 'x');
  barrel(upper, 'Elbow', 0.031, 0.071, elbow, dark, 'x');
  barrel(upper, 'Wrist', 0.022, 0.058, wrist, steel, 'x');
  for (const side of [-1, 1]) {
    const suffix = side > 0 ? 'L' : 'R';
    bar(
      upper,
      'Upper_Link_' + suffix,
      [side * 0.023, shoulder[1], shoulder[2]],
      [side * 0.023, elbow[1], elbow[2]],
      0.019,
      dark,
    );
    bar(
      upper,
      'Lower_Link_' + suffix,
      [side * 0.015, elbow[1], elbow[2]],
      [side * 0.015, wrist[1], wrist[2]],
      0.018,
      dark,
    );
    barrel(upper, 'Hub_' + suffix, 0.016, 0.004, [side * 0.037, 0.376, 0.183], steel, 'x');
    bar(upper, 'Clamp_' + suffix, [side * 0.021, 0.411, 0.074], [side * 0.043, 0.41, 0.036], 0.014, dark);
    bar(
      upper,
      'Finger_' + suffix,
      [side * 0.043, 0.41, 0.036],
      [side * 0.028, 0.401, -0.018],
      0.013,
      rubber,
    );
  }
  box(upper, 'Clamp_Bridge', [0.067, 0.042, 0.048], [0, 0.41, 0.089], dark, 0.004);
  box(upper, 'Top_Seat', [0.047, 0.01, 0.058], [0, 0.432, 0.136], dark);
  barrel(upper, 'Payload_Cylinder', 0.034, 0.088, sensors.top, white, 'z');
  barrel(upper, 'Cylinder_Head', 0.031, 0.015, [0, 0.469, 0.1865], white, 'z');
  barrel(upper, 'Cylinder_Band', 0.0346, 0.005, [0, 0.469, 0.173], steel, 'z');
  const path = new T.CatmullRomCurve3(
    [
      [0, 0.239, 0.05],
      [-0.072, 0.269, 0.081],
      [-0.111, 0.333, 0.16],
      [-0.072, 0.349, 0.214],
      [-0.035, 0.376, 0.183],
    ].map((p) => new T.Vector3(...p)),
  );
  upper.add(part('Payload_Cable', new T.TubeGeometry(path, 28, 0.0022, 7, false), rubber));
  return upper;
}
export function dog(mode = 'video') {
  if (!['video', 'scan', 'low'].includes(mode)) throw new RangeError('Invalid pose');
  const snapshot = mode !== 'video' ? JSON.parse(fromDog(mode + '.json').toString('utf8')) : null;
  const frame = assembly(snapshot),
    root = group('DogRoot');
  const locator = (key) =>
    new T.Vector3(...spec.offsets[key].xyz_m)
      .applyQuaternion(frame.quaternion)
      .add(frame.position)
      .toArray();
  root.userData = {
    base: frame.position.toArray(),
    front: locator('F_AIRY_JOINT'),
    rear: locator('B_AIRY_JOINT'),
    mode,
  };
  root.add(frame);
  if (!snapshot) {
    const payload = group('VideoPayload');
    payload.userData = {
      estimated: true,
      source: 'video silhouette and observed clamp, dimensions approximate',
    };
    payload.add(cradle(), upperEquipment());
    root.add(payload);
  }
  root.updateMatrixWorld(true);
  return root;
}
