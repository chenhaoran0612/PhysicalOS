import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Box3, Raycaster, Vector3 } from 'three';
import { bin, bottle, carton, crate, placard, rack } from '../src/props.js';

const bounds = (m) => new Box3().setFromObject(m, true);
function approx(actual, expected, tolerance = 0.00001) {
  assert.ok(Math.abs(actual - expected) < tolerance, [actual, expected]);
}
function verify(root, dims) {
  assert.ok(root.isGroup);
  const names = new Set();
  let triangles = 0;
  root.traverse((m) => {
    assert.match(m.name, /^[a-zA-Z][\w-]+$/);
    assert.ok(!names.has(m.name), m.name);
    names.add(m.name);
    if (!m.isMesh) return;
    const g = m.geometry;
    assert.ok(m.material.isMeshStandardMaterial && m.material.name);
    assert.ok(g.attributes.position.array.every(Number.isFinite));
    assert.ok(g.attributes.normal.array.every(Number.isFinite));
    const n = g.attributes.normal;
    for (let i = 0; i < n.count; i++) approx(new Vector3().fromBufferAttribute(n, i).length(), 1);
    triangles += (g.index?.count ?? g.attributes.position.count) / 3;
  });
  assert.ok(triangles > 80 && triangles < 25000, root.name + ' ' + triangles);
  const box = bounds(root);
  approx(box.min.y, 0);
  approx(box.max.x, -box.min.x);
  approx(box.max.z, -box.min.z);
  box
    .getSize(new Vector3())
    .toArray()
    .forEach((n, i) => approx(n, dims[i]));
}
test('bin is tapered, has real symbols, and reverses as one group', () => {
  for (const c of ['red', 'black', 'green', 'blue']) {
    const front = ['red', 'black'].includes(c);
    const m = bin(c, front);
    verify(m, [0.4, 0.83, 0.4]);
    for (const n of ['PushType', 'SwingFlap', 'SortSymbol']) {
      const tag = m.getObjectByName(n);
      assert.ok(tag?.isMesh);
      assert.equal(Math.sign(bounds(tag).getCenter(new Vector3()).z), front ? 1 : -1);
    }
  }
  assert.throws(() => bin('invalid'));
});
test('crate has an open top and bottle sits on the inside bottom', () => {
  const m = crate();
  verify(m, [0.56, 0.26, 0.4]);
  const ray = new Raycaster(new Vector3(0, 0.5, 0), new Vector3(0, -1, 0));
  approx(ray.intersectObject(m, true)[0].point.y, 0.018);
  const b = bottle();
  verify(b, [0.066, 0.21, 0.066]);
  assert.ok(b.getObjectByName('Cap') && b.getObjectByName('Label'));
});
test('rack has feet at floor and four metal landing surfaces at the specified heights', () => {
  for (const [w, d, h] of [
    [1.8, 0.48, 2.1],
    [1.35, 0.4, 1.9],
  ]) {
    const m = rack(w, d, h);
    verify(m, [w, h, d]);
    const hit = new Raycaster(new Vector3(0, h + 0.2, 0), new Vector3(0, -1, 0)).intersectObject(m, true);
    for (const y of [0.16, 0.78, 1.42, h - 0.09])
      assert.ok(hit.some((p) => Math.abs(p.point.y - y) < 1e-5));
  }
  for (const args of [
    [0, 0.4, 2.1],
    [1, NaN, 2.1],
    [1, 0.4, 1.49],
  ])
    assert.throws(() => rack(...args));
});
test('placard and taped cartons preserve footprint and editable detail', () => {
  verify(placard(), [0.36, 1.16, 0.23]);
  const a = carton(0.54, 0.47, 0.43);
  const b = carton(0.78, 0.38, 0.7);
  verify(a, [0.54, 0.47, 0.43]);
  verify(b, [0.78, 0.38, 0.7]);
  assert.ok(a.getObjectByName('TopTape') && a.getObjectByName('Waybill'));
  assert.throws(() => carton(0.5, -1, 0.5));
});
test('front script and back hinge are visible from corresponding sides', () => {
  const ray = (m, y) =>
    new Raycaster(new Vector3(0, y, 1), new Vector3(0, 0, -1)).intersectObject(m, true)[0].object.name;
  const g = bin('green', false);
  g.updateMatrixWorld(true);
  assert.equal(ray(g, 0.79), 'RearHinge');
  const r = bin('red');
  r.updateMatrixWorld(true);
  assert.equal(ray(r, 0.754), 'SwingFlap');
  assert.ok(r.getObjectByName('HazardMessage'));
  assert.ok(r.getObjectByName('SortCaption'));
  assert.ok(bin('black').getObjectByName('SortCaption'));
});
test('each mesh has positive signed volume and no degenerate faces', () => {
  for (const m of [
    bin('black'),
    bin('red'),
    bottle(),
    placard(),
    carton(0.6, 0.6, 0.6),
    rack(1.45, 0.4, 2),
    crate(),
  ]) {
    m.traverse((o) => {
      if (!o.isMesh) return;
      const geo = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry;
      const attr = geo.attributes.position;
      let volume = 0;
      const a = new Vector3(),
        b = a.clone(),
        c = a.clone();
      for (let i = 0; i < attr.count; i += 3) {
        a.fromBufferAttribute(attr, i);
        b.fromBufferAttribute(attr, i + 1);
        c.fromBufferAttribute(attr, i + 2);
        assert.ok(b.clone().sub(a).cross(c.clone().sub(a)).length() > 1e-12, o.name);
        volume += a.dot(b.cross(c)) / 6;
      }
      assert.ok(volume > 0, o.name + ' ' + volume);
    });
  }
});
test('GLB round trip preserves all fixture mesh names and material records', async () => {
  const { GLTFExporter } = await import('three/addons/exporters/GLTFExporter.js');
  const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
  const { Group } = await import('three');
  const original = new Group();
  original.add(bin('red'), bottle(), placard(), carton(0.6, 0.6, 0.6), rack(1.45, 0.4, 2), crate());
  const meshes = (g) => {
    const entries = [];
    g.traverse((m) => {
      if (m.isMesh) entries.push(m.name);
    });
    return entries;
  };
  const previous = globalThis.FileReader;
  try {
    globalThis.FileReader = class {
      async readAsArrayBuffer(blob) {
        this.result = await blob.arrayBuffer();
        this.onloadend();
      }
    };
    const bytes = await new GLTFExporter().parseAsync(original, { binary: true, trs: true });
    const loaded = await new GLTFLoader().parseAsync(bytes, '');
    assert.deepEqual(meshes(loaded.scene), meshes(original));
    loaded.scene.traverse((m) => {
      if (m.isMesh) assert.ok(m.material.name);
    });
  } finally {
    if (previous) globalThis.FileReader = previous;
    else delete globalThis.FileReader;
  }
});

test('rack decks touch the folded metal uprights independently of the braces', () => {
  const r = rack(1.52, 0.52, 2);
  const folds = r.children.filter((item) => item.name.startsWith('RailFold')).map(bounds);
  for (const deck of r.children.filter((item) => item.name.startsWith('Shelf_'))) {
    const b = bounds(deck);
    assert.equal(folds.filter((f) => f.intersectsBox(b)).length, 4, deck.name);
  }
});
