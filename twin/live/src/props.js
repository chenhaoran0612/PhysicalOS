import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

function finish(name, color, roughness, metalness = 0) {
  return new T.MeshStandardMaterial({ name, color, roughness, metalness });
}
const ivory = finish('PorcelainWhite', 0xfdfbf5, 0.41),
  ink = finish('StencilInk', 0x453934, 0.8);
const black = finish('CharcoalABS', 0x1b2026, 0.38),
  steel = finish('ShelvingSteel', 0xb6bfc6, 0.36, 0.54);
const bright = finish('PolishedEdge', 0xd3dbdf, 0.26, 0.5),
  frame = finish('PowderCoat', 0x24272d, 0.45, 0.28);
const colors = { red: 0xc21436, blue: 0x06539a, green: 0x168457, black: 0x303336 };
function root(name) {
  const item = new T.Group();
  item.name = name;
  return item;
}
function attach(group, name, geometry, material, x = 0, y = 0, z = 0) {
  const m = new T.Mesh(geometry, material);
  m.name = name.replaceAll('-', '_L');
  m.position.set(x, y, z);
  m.castShadow = !material.transparent;
  m.receiveShadow = true;
  group.add(m);
  return m;
}
function block(w, h, d, r = 0) {
  return r ? new RoundedBoxGeometry(w, h, d, 1, r) : new T.BoxGeometry(w, h, d);
}
function box(g, name, mat, w, h, d, x, y, z, r) {
  return attach(g, name, block(w, h, d, r), mat, x, y, z);
}
function cylinder(g, name, mat, r, h, y, n = 24) {
  return attach(g, name, new T.CylinderGeometry(r, r, h, n), mat, 0, y, 0);
}
function dimensions(...values) {
  if (!values.every((v) => Number.isFinite(v) && v > 0.09 && v < 20))
    throw new RangeError('Invalid fixture dimensions');
}

// Layer sections are [height, width, depth, z offset, corner radius].
function section([y, w, d, z, r]) {
  const vertices = [];
  for (let k = 0; k < 4; k++) {
    const x0 = (k === 0 || k === 3 ? 1 : -1) * (w / 2 - r);
    const z0 = (k < 2 ? 1 : -1) * (d / 2 - r);
    for (let i = 0; i <= 5; i++) {
      const a = ((k + i / 5) * Math.PI) / 2;
      vertices.push(new T.Vector3(x0 + r * Math.cos(a), y, z + z0 + r * Math.sin(a)));
    }
  }
  return vertices;
}
function molded(rows) {
  const rings = rows.map(section),
    n = rings[0].length;
  const vertices = rings.flat();
  const indices = [];
  for (let k = 1; k < rows.length; k++) {
    for (let i = 0; i < n; i++) {
      const a = (k - 1) * n + i,
        b = (k - 1) * n + ((i + 1) % n);
      indices.push(a, a + n, b, b, a + n, b + n);
    }
  }
  for (const top of [false, true]) {
    const cap = vertices.length;
    vertices.push(...rings[top ? rings.length - 1 : 0]);
    for (let i = 1; i < n - 1; i++) indices.push(cap, cap + i + Number(top), cap + i + Number(!top));
  }
  const g = new T.BufferGeometry().setFromPoints(vertices);
  g.setIndex(indices);
  g.computeVertexNormals();
  g.computeBoundingBox();
  return g;
}

function stroke([x1, y1, x2, y2], width, depth = 0.001) {
  const length = Math.hypot(x2 - x1, y2 - y1);
  return block(length + width * 0.4, width, depth)
    .rotateZ(Math.atan2(y2 - y1, x2 - x1))
    .translate((x1 + x2) / 2, (y1 + y2) / 2, 0);
}
function letters(letters, width, spacing) {
  const parts = letters.flatMap((segments, index) =>
    segments.map((segment) =>
      stroke(segment, width).translate((index - (letters.length - 1) / 2) * spacing, 0, 0),
    ),
  );
  return mergeGeometries(parts);
}
const push = [
  [
    [-4, -6, -4, 6],
    [-4, 6, 2, 6],
    [2, 6, 4, 4],
    [4, 4, 4, 2],
    [4, 2, 2, 0],
    [2, 0, -4, 0],
  ],
  [
    [-4, 6, -4, -4],
    [-4, -4, -2, -6],
    [-2, -6, 2, -6],
    [2, -6, 4, -4],
    [4, -4, 4, 6],
  ],
  [
    [4, 6, -2, 6],
    [-2, 6, -4, 4],
    [-4, 4, -4, 2],
    [-4, 2, -2, 0],
    [-2, 0, 2, 0],
    [2, 0, 4, -2],
    [4, -2, 4, -4],
    [4, -4, 2, -6],
    [2, -6, -4, -6],
  ],
  [
    [-4, -6, -4, 6],
    [4, -6, 4, 6],
    [-4, 0, 4, 0],
  ],
];

function sortIcon(color) {
  if (color === 'red') {
    const segment = mergeGeometries([
      stroke([0.008, 0.008, 0.039, 0.039], 0.008),
      stroke([0.034, 0.042, 0.043, 0.033], 0.01),
    ]);
    return mergeGeometries([0, 1, 2, 3].map((i) => segment.clone().rotateZ((i * Math.PI) / 2)));
  }
  if (color === 'green') {
    return mergeGeometries(
      [
        [0, -0.051, 0, 0.012],
        [0, -0.014, -0.034, 0.02],
        [-0.034, 0.02, -0.044, 0.048],
        [-0.044, 0.048, -0.014, 0.032],
        [-0.014, 0.032, 0, 0.012],
        [0, -0.025, 0.029, 0.005],
        [0.029, 0.005, 0.044, 0.032],
        [0.044, 0.032, 0.014, 0.02],
        [0.014, 0.02, 0, 0],
      ].map((p) => stroke(p, 0.006)),
    );
  }
  const arrow = mergeGeometries(
    [
      [-0.038, -0.028, 0.033, -0.028],
      [0.018, -0.014, 0.033, -0.028],
      [0.018, -0.042, 0.033, -0.028],
    ].map((p) => stroke(p, 0.008)),
  );
  return mergeGeometries([0, 1, 2].map((i) => arrow.clone().rotateZ((i * 2 * Math.PI) / 3)));
}

function lidMarking(g) {
  const angle = -Math.atan(0.114 / 0.12);
  const panel = box(g, 'SwingFlap', black, 0.245, 0.152, 0.009, 0, 0.756, 0.123, 0.004);
  panel.rotation.x = angle;
  const label = letters(push, 2, 12).scale(0.00225, 0.00225, 1);
  attach(g, 'PushType', label, ivory, 0, 0.756, 0.123)
    .rotateX(angle)
    .translateY(0.007)
    .translateZ(0.00485);
  const lines = [
    [-0.042, 0, 0, -0.011],
    [0, -0.011, 0.042, 0],
  ].map((p) => stroke(p, 0.003));
  attach(g, 'PressArrow', mergeGeometries(lines), ivory, 0, 0.756, 0.123)
    .rotateX(angle)
    .translateY(-0.018)
    .translateZ(0.00485);
}

// Hand-traced strokes of the legible markings, in a 12-by-12 design grid.
const glyphs = {
  垃: '0434 2129 0938 6172 43b3 557a a58a 4bbb',
  圾: '0434 2129 0938 419175a5986b 515639 5478bb',
  分: '4105 71b5 25958b6b 5558270b',
  类: '1122 a182 6065 03b3 533415 7394b5 07b7 6669521b 6789bb',
  从: '3137290b 3457 8087674b 8588ab',
  我: '5112 04b4 323b1b 0857 707888aaba 95887b 91a3',
  做: '302205 232b 5156 3363 363a5a5636 807265 74b4 a4866b 75bb',
  起: '1242 3034 0454 353a 3757 171b 193bba 71a1a565 65688aab',
  有: '02b2 60542807 343b 34949b7b 3696 3898',
  害: '5061 1204 12b2a4 3494 6368 2696 1787 393b9b9939',
  其: '13a3 3138 8188 3585 3787 09b9 4a1c 8abc',
  他: '403205 242b 44495bbba9 3654a2a777 7079',
};
function caption(word, size, spacing) {
  const glyphWidth = size / 12;
  const strokes = [];
  for (const [index, ch] of [...word].entries()) {
    const x = (index - (word.length - 1) / 2) * spacing;
    for (const route of glyphs[ch].split(' ')) {
      const xy = route
        .match(/../g)
        .map((pair) => [
          x + (parseInt(pair[0], 16) - 5.5) * glyphWidth,
          (5.5 - parseInt(pair[1], 16)) * glyphWidth,
        ]);
      for (let k = 1; k < xy.length; k++)
        strokes.push(stroke([...xy[k - 1], ...xy[k]], glyphWidth * 1.12, 0.00062));
    }
  }
  return mergeGeometries(strokes);
}
function printedLabels(g, color) {
  const slope = 0.024 / 0.556;
  function mark(name, geo, y) {
    const z = 0.158 + slope * (y - 0.042) + 0.0002;
    attach(g, name, geo, ivory, 0, y, z).rotateX(Math.atan(slope));
  }
  mark('SortSymbol', sortIcon(color), 0.371);
  if (color === 'red') {
    mark('HazardMessage', caption('垃圾分类', 0.026, 0.038), 0.503);
    mark('HazardLine', caption('从我做起', 0.026, 0.038), 0.461);
    mark('SortCaption', caption('有害垃圾', 0.019, 0.026), 0.301);
  } else if (color === 'black') {
    mark('SortCaption', caption('其他垃圾', 0.026, 0.032), 0.284);
  }
}

export function bin(color, front = true) {
  if (!Object.hasOwn(colors, color)) throw new RangeError('Invalid waste bin finish');
  const g = root('WasteBin_' + color),
    m = finish('Bin_' + color, colors[color], 0.32);
  attach(
    g,
    'TaperedTub',
    molded([
      [0, 0.297, 0.297, 0, 0.021],
      [0.008, 0.311, 0.311, 0, 0.023],
      [0.042, 0.316, 0.316, 0, 0.024],
      [0.598, 0.364, 0.364, 0, 0.025],
      [0.616, 0.365, 0.365, 0, 0.024],
    ]),
    m,
  );
  box(g, 'GrabRim', m, 0.4, 0.022, 0.4, 0, 0.608, 0, 0.007);
  box(g, 'LidJoint', black, 0.384, 0.004, 0.384, 0, 0.62, 0, 0.0018);
  box(g, 'LidRim', m, 0.396, 0.017, 0.396, 0, 0.6305, 0, 0.005);
  for (const sign of [-1, 1]) {
    box(g, 'SideGrip' + sign, m, 0.019, 0.029, 0.12, sign * 0.19, 0.584, 0, 0.004);
    box(g, 'GripLiner' + sign, black, 0.003, 0.019, 0.096, sign * 0.198, 0.581, 0, 0.001);
  }
  attach(
    g,
    'Canopy',
    molded([
      [0.638, 0.373, 0.373, 0, 0.028],
      [0.696, 0.355, 0.352, 0.001, 0.031],
      [0.816, 0.313, 0.216, -0.045, 0.032],
      [0.827, 0.302, 0.199, -0.05, 0.03],
      [0.83, 0.294, 0.19, -0.05, 0.029],
    ]),
    m,
  );
  box(g, 'RearHinge', black, 0.227, 0.055, 0.02, 0, 0.788, -0.155, 0.008).rotateX(0.18);
  lidMarking(g);
  printedLabels(g, color);
  if (!front) g.rotation.y = Math.PI;
  return g;
}

function sideBox(group, name, mat, width, height, depth, surface, y, offset, face, round = 0) {
  const nx = Math.sin(face),
    nz = Math.cos(face);
  return box(
    group,
    name,
    mat,
    width,
    height,
    depth,
    nx * surface + nz * offset,
    y,
    nz * surface - nx * offset,
    round,
  ).rotateY(face);
}
export function crate() {
  const g = root('StackingCrate');
  const blue = finish('CobaltPP', 0x0474c4, 0.38),
    rim = finish('CobaltRims', 0x1580ce, 0.32);
  box(g, 'Base', blue, 0.537, 0.018, 0.378, 0, 0.009, 0, 0.004);
  for (let i = 0; i < 4; i++) {
    const angle = (i * Math.PI) / 2,
      long = i % 2 === 0;
    const w = long ? 0.56 : 0.4,
      f = (long ? 0.4 : 0.56) / 2;
    const band = (key, mat, width, h, d, z, y, t = 0, r = 0) =>
      sideBox(g, key + i, mat, width, h, d, f - z, y, t, angle, r);
    band('Wall', blue, w - (long ? 0.026 : 0.044), 0.245, 0.01, 0.017, 0.132);
    band('UpperRail', rim, w - (long ? 0 : 0.036), 0.011, 0.018, 0.009, 0.2545, 0, 0.002);
    band('UpperFlange', blue, w - (long ? 0.002 : 0.036), 0.007, 0.015, 0.0085, 0.227);
    band('BaseRail', blue, w - (long ? 0.002 : 0.036), 0.011, 0.015, 0.0085, 0.016);
    band('LowerFlange', blue, w - (long ? 0.004 : 0.036), 0.006, 0.014, 0.009, 0.042);
    const pitch = (w - 0.056) / (long ? 5 : 4);
    for (let n = 0; n < (long ? 6 : 5); n++) {
      const dx = -(w - 0.056) / 2 + n * pitch;
      band('VerticalRib' + n + '_', blue, 0.006, 0.237, 0.01, 0.007, 0.13, dx);
    }
    for (const sign of [-1, 1]) {
      const dx = sign * (w / 2 - 0.028 - pitch / 2);
      band('MidRib' + sign + '_', blue, pitch, 0.005, 0.007, 0.009, 0.132, dx);
    }
    if (!long) {
      band('CarryGrip', blue, 0.139, 0.021, 0.012, 0.006, 0.213, 0, 0.002);
      band('CarryShadow', finish('CarryInset', 0x044781, 0.72), 0.112, 0.011, 0.004, 0.01, 0.197);
    }
  }
  return g;
}

export function bottle() {
  const g = root('DrinkingWater');
  const pet = finish('ClearPET', 0xb5deeb, 0.18);
  pet.transparent = true;
  pet.opacity = 0.37;
  pet.depthWrite = false;
  const water = finish('Water', 0xbddde8, 0.16);
  water.transparent = true;
  water.opacity = 0.46;
  water.depthWrite = false;
  const profile = [
    [0, 0],
    [0.026, 0],
    [0.031, 0.002],
    [0.033, 0.008],
    [0.033, 0.013],
  ];
  for (let i = 0; i < 6; i++) {
    const base = 0.014 + i * 0.007;
    profile.push([0.0315, base], [0.0328, base + 0.0017], [0.0328, base + 0.005]);
  }
  profile.push(
    [0.032, 0.061],
    [0.0318, 0.119],
    [0.0324, 0.123],
    [0.032, 0.148],
    [0.0315, 0.155],
    [0.029, 0.161],
    [0.017, 0.178],
    [0.014, 0.181],
    [0.014, 0.198],
    [0, 0.198],
  );
  const shape = new T.LatheGeometry(
    profile.map((p) => new T.Vector2(...p)),
    24,
  );
  // Lathe duplicates the axial vertex in each radial segment of both end caps.
  const triangles = Array.from(shape.index.array);
  const radial = (idx) => profile[idx % profile.length][0] === 0;
  const clean = [];
  for (let n = 0; n < triangles.length; n += 3) {
    const face = triangles.slice(n, n + 3);
    if (face.filter(radial).length <= 1) clean.push(...face);
  }
  shape.setIndex(clean);
  shape.normalizeNormals();
  attach(g, 'BottleBody', shape, pet);
  cylinder(g, 'Contents', water, 0.0307, 0.147, 0.08);
  cylinder(g, 'NeckSeal', ivory, 0.016, 0.003, 0.191);
  cylinder(g, 'Cap', ivory, 0.015, 0.016, 0.202, 20);
  cylinder(g, 'Label', ivory, 0.03245, 0.056, 0.09);
  for (const sign of [-1, 1])
    cylinder(g, 'LabelBand' + sign, finish('Mint', 0x699934, 0.6), 0.03256, 0.004, 0.09 + sign * 0.024);
  const emblem = finish('Vermilion', 0xc03737, 0.42);
  box(g, 'Mark', emblem, 0.022, 0.011, 0.0024, 0, 0.089, 0.0315, 0.0005);
  return g;
}

function diagonal(group, key, start, end, t, d, mat) {
  const a = new T.Vector3(...start),
    b = new T.Vector3(...end);
  const center = a.clone().lerp(b, 0.5),
    delta = b.sub(a);
  const strut = box(group, key, mat, t, delta.length(), d, ...center.toArray());
  strut.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), delta.normalize());
}

function upright(g, x, z, h, key) {
  const sx = Math.sign(x),
    sz = Math.sign(z);
  box(g, 'RailFace' + key, steel, 0.045, h, 0.006, x, h / 2, z + sz * 0.017);
  box(g, 'RailFold' + key, bright, 0.006, h, 0.034, x + sx * 0.0195, h / 2, z - sz * 0.003);
  box(g, 'RailFoot' + key, frame, 0.045, 0.008, 0.04, x, 0.004, z);
  const slots = [];
  for (let y = 0.036; y < h - 0.018; y += 0.045) {
    for (const offset of [-0.01, 0.01]) {
      const aperture = new T.CylinderGeometry(0.0036, 0.0036, 0.0015, 8).rotateX(Math.PI / 2);
      slots.push(aperture.translate(offset, y, 0));
    }
  }
  attach(g, 'Perforations' + key, mergeGeometries(slots), frame, x, 0, z + sz * 0.0204);
}

// Heights give the top surfaces of the four shelves.
export function rack(width, depth, height) {
  dimensions(width, depth, height);
  if (height < 1.61 || height > 4 || depth < 0.16 || width < 0.29)
    throw new RangeError('Invalid shelving dimensions');
  const g = root('GalvanizedRack');
  const sx = width / 2 - 0.0225,
    sz = depth / 2 - 0.02115;
  for (const s of [-1, 1]) {
    for (const t of [-1, 1]) upright(g, sx * s, sz * t, height, '_' + s + '_' + t);
    const count = 3;
    for (let i = 0; i < count; i++) {
      const side = i % 2 === 0 ? 1 : -1,
        x = s * (sx + 0.011);
      const y0 = 0.16 + ((height - 0.3) * i) / count,
        y1 = 0.16 + ((height - 0.3) * (i + 1)) / count;
      diagonal(
        g,
        'SideBrace_' + s + '_' + i,
        [x, y0, sz * side],
        [x, y1, -sz * side],
        0.012,
        0.029,
        steel,
      );
    }
  }
  const heights = [0.16, 0.78, 1.42, height - 0.09];
  for (const [i, y] of heights.entries()) {
    box(g, 'Shelf_' + i, steel, width - 0.01, 0.038, depth - 0.048, 0, y - 0.019, 0, 0.002);
    for (const side of [-1, 1]) {
      const z = side * (depth / 2 - 0.024);
      box(g, 'ShelfLip_' + i + '_' + side, bright, width - 0.086, 0.006, 0.004, 0, y - 0.004, z);
      box(g, 'ShelfHem_' + i + '_' + side, steel, width - 0.086, 0.004, 0.004, 0, y - 0.034, z);
    }
  }
  return g;
}

export function placard() {
  const g = root('StationSign');
  cylinder(g, 'WeightedBase', frame, 0.115, 0.015, 0.0075, 32);
  cylinder(g, 'FootCollar', black, 0.028, 0.038, 0.03);
  cylinder(g, 'SignPole', frame, 0.0115, 0.886, 0.49);
  box(g, 'Frame', black, 0.36, 0.36, 0.018, 0, 0.98, 0, 0.002);
  const pattern = finish('SignPrint', 0xb4b0ad, 0.65);
  for (const side of [-1, 1]) {
    box(g, 'Panel' + side, ivory, 0.352, 0.352, 0.001, 0, 0.98, 0.0094 * side);
    const print = [];
    for (let i = 0; i < 7; i++) {
      for (let j = 0; j < 7; j++) {
        const x = (i - 3) * 0.046 + ((j % 2) - 0.5) * 0.015;
        const y = (j - 3) * 0.047;
        print.push(stroke([x - 0.009, y - 0.01, x + 0.005, y + 0.008], 0.003, 0.00025));
      }
    }
    attach(g, 'Pattern' + side, mergeGeometries(print), pattern, 0, 0.98, side * 0.00998);
  }
  return g;
}

export function carton(w, h, d) {
  dimensions(w, h, d);
  const g = root('ShippingCarton');
  const board = finish('CorrugatedCard', 0xb98a59, 0.81);
  const tape = finish('PackingTape', 0xc09a6f, 0.31);
  box(g, 'CartonBody', board, w, h - 0.001, d - 0.003, 0, (h - 0.001) / 2, 0, 0.004);
  box(g, 'TopTape', tape, w - 0.006, 0.0014, 0.053, 0, h - 0.0007, 0);
  box(g, 'FlapJoint', ink, w - 0.005, 0.0004, 0.0008, 0, h - 0.00023, 0);
  for (const sign of [-1, 1]) {
    box(g, 'TapeBand' + sign, tape, w - 0.003, 0.041, 0.0016, 0, h - 0.035, sign * (d / 2 - 0.0008));
    box(g, 'LowerBand' + sign, tape, w - 0.003, 0.035, 0.0016, 0, 0.032, sign * (d / 2 - 0.0008));
  }
  const labelW = Math.min(0.121, w * 0.28),
    labelH = Math.min(0.081, h * 0.26);
  const x = w * 0.192,
    y = h * 0.5;
  box(g, 'Waybill', ivory, labelW, labelH, 0.001, x, y, d / 2 - 0.001);
  const bars = [];
  for (let i = 0; i < 20; i++) {
    const pos = (i - 9.5) * labelW * 0.036;
    bars.push(
      block(labelW * (i % 3 === 0 ? 0.023 : 0.012), labelH * 0.34, 0.0004).translate(
        pos,
        labelH * 0.15,
        0,
      ),
    );
  }
  for (const offset of [-0.14, -0.24, -0.34])
    bars.push(block(labelW * 0.72, 0.001, 0.0004).translate(0, labelH * offset, 0));
  attach(g, 'Barcode', mergeGeometries(bars), ink, x, y, d / 2 - 0.00036);
  return g;
}
