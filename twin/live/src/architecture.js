import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

function surface(name, color, roughness = 0.52, metalness = 0) {
  return new T.MeshStandardMaterial({ name, color, roughness, metalness });
}
const white = surface('BarrierIvory', 0xf6f4ee);
const aqua = surface('BarrierTurquoise', 0x65c5d2, 0.44);
const pale = surface('MouldedPolymer', 0xedece8, 0.39);
const aluminium = surface('WindowAluminium', 0xadb7bd, 0.32, 0.42);
const dark = surface('SillTrim', 0x28323b);
const epoxy = surface('EpoxyGrey', 0xb9c1c5, 0.18, 0.09);
const wall = surface('ConcreteGrey', 0x8a8382, 0.86);
const tape = surface('FloorTape', 0xf8c22b, 0.46);
const red = surface('SafetyRed', 0xbe243e, 0.41, 0.14);

function group(title, parent) {
  const g = new T.Group();
  g.name = title;
  parent?.add(g);
  return g;
}
function piece(g, name, mat, geometry, x, y, z) {
  const mesh = new T.Mesh(geometry, mat);
  mesh.name = name;
  mesh.position.set(x, y, z);
  mesh.castShadow = !mat.transparent;
  mesh.receiveShadow = true;
  g.add(mesh);
  return mesh;
}
function box(g, name, mat, x, y, z, w, h, d, r = 0) {
  const geometry = r ? new RoundedBoxGeometry(w, h, d, 1, r) : new T.BoxGeometry(w, h, d);
  return piece(g, name, mat, geometry, x, y, z);
}

// Eight lobes and a chamfered crown match the connector pattern at the ends of both aisles.
function connector(diameter) {
  const points = [],
    indices = [],
    n = 48;
  for (const [height, scale] of [
    [0, 1],
    [0.024, 1],
    [0.029, 0.94],
  ]) {
    for (let i = 0; i < n; i++) {
      const angle = (2 * Math.PI * i) / n;
      const radius = diameter * 0.5 * scale * (0.915 + 0.085 * Math.cos(angle * 8));
      points.push(new T.Vector3(radius * Math.cos(angle), height, radius * Math.sin(angle)));
    }
  }
  for (let j = 0; j < 2; j++) {
    for (let i = 0; i < n; i++) {
      const a = j * n + i,
        b = j * n + ((i + 1) % n);
      indices.push(a, a + n, b, b, a + n, b + n);
    }
  }
  for (const top of [false, true]) {
    const mid = points.length,
      start = top ? 2 * n : 0;
    points.push(new T.Vector3(0, top ? 0.029 : 0, 0), ...points.slice(start, start + n));
    for (let i = 0; i < n; i++) {
      const a = mid + 1 + i,
        b = mid + 1 + ((i + 1) % n);
      indices.push(mid, top ? b : a, top ? a : b);
    }
  }
  const geometry = new T.BufferGeometry().setFromPoints(points);
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

// Endpoints are the outer edges on the ground. Each actual brick spans one or two studs.
function segment(parent, title, start, end, count, thickness = 0.15) {
  const g = group('Fence_' + title, parent);
  const [dx, dz] = [end[0] - start[0], end[1] - start[1]];
  const pitch = Math.hypot(dx, dz) / count;
  g.position.set(start[0], 0, start[1]);
  g.rotation.y = -Math.atan2(dz, dx);
  for (let i = 0; i < count; i += 2) {
    const width = pitch * Math.min(2, count - i);
    const x = i * pitch + width / 2;
    box(g, title + '_Base_' + i, white, x, 0.0755, 0, width - 0.001, 0.151, thickness, 0.003);
    box(g, title + '_Cap_' + i, aqua, x, 0.2265, 0, width - 0.001, 0.151, thickness, 0.003);
  }
  for (let i = 0; i < count; i++) {
    const stud = connector(Math.min(thickness, pitch) * 0.92);
    piece(g, title + '_Stud_' + i, aqua, stud, (i + 0.5) * pitch, 0.302, 0);
  }
}

// The laser survey gives the inner face, expressed in the robot's local frame.
const left = -2.56,
  right = 2.76,
  front = 5.5;
const center = (left + right) / 2,
  span = right - left;
const localFace = -1.02;
const slope = 0.074;
const wallZ = (x) => slope * x - 1.075;
function alignFacade(g) {
  g.rotation.y = -Math.atan(slope);
  g.scale.x = Math.hypot(1, slope);
  g.position.set(-Math.sin(g.rotation.y) * localFace, 0, wallZ(0) - Math.cos(g.rotation.y) * localFace);
}

// The inclined facade cuts through both side planes. Correct the two end faces
// at each depth so even the window ledge and the backdrop finish flush.
function facadeBar(g, name, mat, y, z, height, depth) {
  const strip = box(g, name, mat, center, y, z, span, height, depth);
  const points = strip.geometry.attributes.position;
  for (let i = 0; i < points.count; i++) {
    const offset = ((points.getZ(i) + z - localFace) * slope) / Math.hypot(1, slope);
    points.setX(i, points.getX(i) + offset);
  }
  strip.geometry.computeVertexNormals();
  return strip;
}

function fences(parent) {
  const g = group('Fences', parent);
  // Video-fit docking bay and the bent side fence alongside the cartons.
  segment(g, 'DockL', [-0.885, -0.44], [-0.885, 0.924], 9);
  segment(g, 'DockR', [0.818, -0.91], [0.818, 0.895], 12);
  segment(g, 'Return', [0.893, 0.82], [1.497, 0.82], 4);
  segment(g, 'WestBack', [-1.845, -0.365], [-0.96, -0.365], 6);
  segment(g, 'WestBend', [-2.35, 0.01], [-1.898, -0.36], 4);
  segment(g, 'WestWall', [-2.415, 0.07], [-2.415, 5.145], 34);
  // Bin island. Leave a lateral opening between the two short returns.
  segment(g, 'SortRear', [-2.34, 2.835], [-0.48, 2.835], 12);
  segment(g, 'SortRearEnd', [-0.405, 2.39], [-0.405, 2.99], 4);
  segment(g, 'SortFront', [-2.34, 5.07], [-0.715, 5.07], 11);
  segment(g, 'SortFrontEnd', [-0.64, 4.695], [-0.64, 5.145], 3);
  // The double crate leaves only 110 mm between its back and the rack.
  segment(g, 'ShelfRear', [0.77, 2.545], [2.515, 2.545], 12, 0.105);
  segment(g, 'ShelfEnd', [0.695, 2.49], [0.695, 3.24], 5);
  segment(g, 'TurfEdge', [2.59, wallZ(2.665) + 0.022], [2.59, 5.145], 41);
  segment(g, 'ShelfFront', [1.765, 5.23], [2.515, 5.23], 5);
}

function floor(parent) {
  const g = group('Ground', parent);

  const depth = front - wallZ(center);
  const slab = box(g, 'EpoxyFloor', epoxy, center, -0.048, front - depth / 2, span, 0.096, depth);
  const coords = slab.geometry.attributes.position;
  for (let i = 0; i < coords.count; i++) {
    if (coords.getZ(i) < 0) coords.setZ(i, wallZ(coords.getX(i) + slab.position.x) - slab.position.z);
  }
  slab.geometry.computeVertexNormals();
  box(g, 'LaneTape', tape, center, 0.0006, 5.388, span - 0.06, 0.0012, 0.046);
  box(g, 'LaneTurn', tape, right - 0.053, 0.0006, 4.09, 0.046, 0.0012, 2.55);
  const targets = [
    [-0.875, 3.19, 0.4, 0.4],
    [-1.66, 3.21, 0.4, 0.4],
    [-1.2, 4.7, 0.4, 0.4],
    [-0.87, 2.5, 0.56, 0.4],
    [2.19, 2.29, 0.56, 0.4],
  ];
  for (const [j, [x, z, w, d]] of targets.entries()) {
    for (const [i, [sx, sz]] of [
      [1, -1],
      [-1, -1],
      [-1, 1],
      [1, 1],
    ].entries()) {
      const cx = x + sx * (w / 2 + 0.016),
        cz = z + sz * (d / 2 + 0.016);
      const prefix = 'Corner_' + j + '_' + i;
      box(g, prefix + '_X', tape, cx - sx * 0.015, 0.00055, cz, 0.044, 0.0011, 0.014);
      box(g, prefix + '_Z', tape, cx, 0.00055, cz - sz * 0.022, 0.014, 0.0011, 0.03);
    }
  }
}

function daylight(name, color, intensity) {
  return new T.MeshStandardMaterial({
    name,
    color,
    emissive: color,
    emissiveIntensity: intensity,
    roughness: 0.56,
  });
}

function city(g) {
  const sky = daylight('DaylightHaze', 0xe4eff5, 0.65);
  const distant = daylight('DistantBuildings', 0xc6d9e2, 0.38);
  const near = daylight('OfficeFacades', 0xb4c6cf, 0.31);
  const trim = daylight('OfficeFloorLines', 0xd1dfe1, 0.42);
  facadeBar(g, 'Sky', sky, 1.778, -1.205, 2.02, 0.02).castShadow = false;
  const heights = [1.22, 1.38, 1.62, 1.2, 1.09, 1.32, 1.6, 1.2];
  for (const [i, top] of heights.entries()) {
    const x = -2.248 + i * 0.636;
    const z = -1.171 + (i % 2) * 0.021;
    const width = 0.46 + ((i + 2) % 3) * 0.078;
    const tower = box(
      g,
      'Office_' + i,
      i % 2 ? near : distant,
      x,
      (top + 0.78) / 2,
      z,
      width,
      top - 0.78,
      0.016,
    );
    tower.castShadow = false;
    for (let j = 0; j < Math.floor((top - 0.78) / 0.075); j++) {
      box(
        g,
        'Band_' + i + '_' + j,
        trim,
        x,
        top - 0.038 - j * 0.075,
        z + 0.009,
        width,
        0.012,
        0.002,
      ).castShadow = false;
    }
  }
}

function windowWall(parent) {
  const g = group('WindowBank', parent);
  alignFacade(g);
  facadeBar(g, 'WindowWall', wall, 0.38, -1.089, 0.76, 0.138);
  facadeBar(g, 'Skirting', dark, 0.027, -1.01, 0.054, 0.02);
  facadeBar(g, 'WindowLedge', pale, 0.775, -1.016, 0.03, 0.17);
  const glass = new T.MeshStandardMaterial({
    name: 'PaleGlass',
    color: 0xe7f5fc,
    roughness: 0.18,
    transparent: true,
    opacity: 0.24,
    depthWrite: false,
  });
  const split = [left + 0.03, -1.38, -0.06, 1.24, 2.54, right - 0.03];
  for (const [i, x] of split.entries()) {
    box(g, 'Mullion_' + i, aluminium, x, 1.79, -1.039, 0.047, 2, 0.085);
    if (i === 0) continue;
    const l = split[i - 1];
    box(g, 'Glazing_' + i, glass, (x + l) / 2, 1.77, -1.071, x - l - 0.047, 1.88, 0.011);
    if (i === 2) {
      box(g, 'Transom_' + i, aluminium, (x + l) / 2, 1.414, -1.032, x - l - 0.047, 0.047, 0.086);
      box(g, 'WindowCatch_' + i, dark, x - 0.086, 1.421, -0.98, 0.083, 0.019, 0.018, 0.004);
    }
  }
  for (const [i, y] of [0.81, 2.748].entries())
    facadeBar(g, 'Sash_' + i, aluminium, y, -1.04, 0.04, 0.078);
  city(group('CitySilhouettes', g));
}

function outlets(g) {
  for (const [i, x] of [-0.62, 1.386].entries()) {
    const id = i + 1;
    box(g, 'PowerOutlet' + id, pale, x, 0.486, -1.011, 0.092, 0.092, 0.018, 0.005);
    for (const [j, d] of [-0.018, 0.018].entries()) {
      box(g, 'Contact_' + id + '_' + j, dark, x + d, 0.486, -1.001, 0.005, 0.018, 0.002).rotation.z =
        d * 17;
    }
  }
}

function safety(parent) {
  const g = group('Utilities', parent);
  alignFacade(g);
  outlets(g);
  box(g, 'FireCabinet', red, -1.9, 0.218, -0.909, 0.325, 0.436, 0.222, 0.009);
  box(g, 'CabinetDoor', red, -1.9, 0.22, -0.791, 0.305, 0.398, 0.014, 0.006);
  box(g, 'CabinetPull', aluminium, -1.782, 0.211, -0.775, 0.012, 0.072, 0.018, 0.004);
  box(g, 'CabinetLabel', pale, -1.91, 0.31, -0.783, 0.182, 0.073, 0.002);
  for (const [i, len] of [0.126, 0.147, 0.088].entries())
    box(g, 'FireStencil_' + i, red, -1.91, 0.327 - i * 0.017, -0.781, len, 0.009, 0.002);
}

export function architecture() {
  const root = group('Architecture');
  floor(root);
  fences(root);
  windowWall(root);
  safety(root);
  root.updateMatrixWorld(true);
  return root;
}
