import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as T from 'three';
import { architecture } from '../src/architecture.js';

const scene = architecture();
const bounds = (object) => new T.Box3().setFromObject(object, true);
const target = (name) => scene.getObjectByName(name);
function near(v, w, delta = 1e-5) {
  assert.ok(Math.abs(v - w) < delta, [v, w]);
}

const rearZ = (x) => 0.074 * x - 1.075;
function vertices(o) {
  const a = o.geometry.attributes.position;
  return Array.from({ length: a.count }, (_, i) =>
    new T.Vector3().fromBufferAttribute(a, i).applyMatrix4(o.matrixWorld),
  );
}
test('the surveyed rear edge meets the wall at both ends and leaves a straight front', () => {
  assert.ok(scene.isGroup);
  const floor = bounds(target('EpoxyFloor'));
  near(floor.min.x, -2.56);
  near(floor.max.x, 2.76);
  near(floor.min.z, rearZ(-2.56));
  near(floor.max.z, 5.5);
  near(floor.max.y, 0);

  const surface = vertices(target('WindowWall')).filter(
    (p) => Math.abs(p.z - rearZ(p.x)) < 0.00001 && Math.abs(p.y) < 0.00001,
  );
  for (const x of [-2.56, 2.76]) {
    assert.ok(surface.some((p) => Math.abs(p.x - x) < 0.00001));
    const corners = vertices(target('EpoxyFloor')).filter((p) => Math.abs(p.x - x) < 0.00001);
    near(Math.max(...corners.map((p) => p.z)), 5.5);
    near(Math.min(...corners.map((p) => p.z)), rearZ(x));
  }

  for (const name of ['WindowBank', 'PowerOutlet1', 'PowerOutlet2', 'FireCabinet', 'LaneTape']) {
    assert.ok(target(name), name);
  }
});
test('Left and right barriers satisfy video landmark extents and two-tone stack', () => {
  const group = target('Fences');
  const a = bounds(target('Fence_DockL')),
    b = bounds(target('Fence_DockR')),
    c = bounds(target('Fence_Return'));
  near(a.min.x, -0.9606, 0.003);
  near(a.max.x, -0.8097, 0.003);
  near(a.max.z, 0.9236, 0.003);
  near(b.min.x, 0.7433, 0.003);
  near(b.max.z, 0.8951, 0.003);
  near(c.max.x, 1.4975, 0.003);
  near(bounds(group).min.y, 0);
  near(bounds(group).max.y, 0.332, 0.004);
  let l = 0,
    u = 0,
    s = 0;
  group.traverse((o) => {
    if (!o.isMesh) return;
    const box = bounds(o);
    if (o.name.includes('Stud')) {
      s++;
      near(box.min.y, 0.302, 0.002);
    } else if (o.name.includes('Base')) {
      l++;
      near(box.min.y, 0);
    } else {
      u++;
      near(box.max.y, 0.302, 0.002);
    }
  });
  assert.ok(s >= 130 && s < 260, s);
  assert.equal(l, u);
});
test('Activity zones stay clear of fences including the taught locations', () => {
  const boxes = [];
  target('Fences').traverse((m) => {
    if (m.isMesh) boxes.push(bounds(m));
  });
  for (const [x, z, w, d] of [
    [-0.875, 3.19, 0.4, 0.4],
    [-1.66, 3.21, 0.4, 0.4],
    [-1.2, 4.7, 0.4, 0.4],
    [-0.87, 2.5, 0.56, 0.4],
    [2.19, 2.29, 0.56, 0.4],
    [1.53, 2.85, 1.5, 0.5],
    [2.03, 4.125, 0.5, 2.05],
    [0, 0, 0.58, 0.85],
    [-0.88, 1.86, 0.5, 0.8],
    [-0.99, 4.03, 0.7, 0.45],
    [1.34, 4.39, 0.7, 0.45],
    [1.4, 1.85, 0.7, 0.55],
  ]) {
    const box = new T.Box3().setFromCenterAndSize(new T.Vector3(x, 0.15, z), new T.Vector3(w, 0.3, d));
    assert.ok(!boxes.some((b) => b.intersectsBox(box)), [x, z]);
  }
});
test('Every mesh has a unique name and independent, non-degenerate solid geometry for binary export', () => {
  const names = new Set(),
    geos = new Set();
  let triangles = 0;
  scene.traverse((o) => {
    assert.match(o.name, /^[A-Za-z0-9_]+$/);
    assert.ok(!names.has(o.name), o.name);
    names.add(o.name);
    if (!o.isMesh) return;
    assert.ok(o.material.isMeshStandardMaterial && o.material.name && !o.material.map);
    const g = o.geometry;
    assert.ok(!geos.has(g));
    geos.add(g);
    assert.ok(g.attributes.position.array.every(Number.isFinite));
    assert.ok(g.attributes.normal.array.every(Number.isFinite));
    const geom = g.index ? g.toNonIndexed() : g,
      attr = geom.attributes.position;
    const a = new T.Vector3(),
      b = a.clone(),
      c = a.clone();
    let volume = 0;
    for (let i = 0; i < attr.count; i += 3) {
      a.fromBufferAttribute(attr, i);
      b.fromBufferAttribute(attr, i + 1);
      c.fromBufferAttribute(attr, i + 2);
      assert.ok(b.clone().sub(a).cross(c.clone().sub(a)).length() > 1e-12, o.name);
      volume += a.dot(b.cross(c)) / 6;
    }
    assert.ok(volume > 0, o.name);
    triangles += attr.count / 3;
  });
  assert.ok(triangles < 130000, triangles);
});
test('the oblique return and its two neighbors do not overlap', () => {
  const turn = bounds(target('Fence_WestBend'));
  for (const n of ['Fence_WestBack', 'Fence_WestWall']) {
    assert.ok(!turn.intersectsBox(bounds(target(n))), n);
  }
});
test('a GLB retains the material and geometry assignments', async () => {
  const { GLTFExporter } = await import('three/addons/exporters/GLTFExporter.js');
  const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
  const previous = globalThis.FileReader;
  try {
    globalThis.FileReader = class {
      async readAsArrayBuffer(blob) {
        this.result = await blob.arrayBuffer();
        this.onloadend();
      }
    };
    const glb = await new GLTFExporter().parseAsync(scene, { binary: true, trs: true });
    const model = await new GLTFLoader().parseAsync(glb, '');
    scene.traverse((n) => {
      if (!n.isMesh) return;
      const counterpart = model.scene.getObjectByName(n.name);
      assert.ok(counterpart.isMesh);
      assert.equal(counterpart.material.name, n.material.name);
      assert.equal(counterpart.geometry.attributes.position.count, n.geometry.attributes.position.count);
    });
  } finally {
    globalThis.FileReader = previous;
  }
});

test('in-bounds hardware follows the surveyed wall and all fences stay clear', () => {
  for (const n of ['PowerOutlet1', 'PowerOutlet2', 'FireCabinet']) {
    near(Math.min(...vertices(target(n)).map((p) => p.z - rearZ(p.x))), 0);
  }
  target('Fences').traverse((n) => {
    if (!n.isMesh) return;
    assert.ok(
      vertices(n).every((p) => p.z - rearZ(p.x) >= 0.02),
      n.name,
    );
  });
});

test('all meshes stay within the cropped strip, including oblique glazing and the background', () => {
  for (const name of [
    'Pier_0',
    'Pier_1',
    'ServiceBoard',
    'BreakerWindow',
    'ServiceConduit',
    'PowerOutlet3',
  ])
    assert.ok(!target(name), name);
  for (const name of ['Fence_WestWall', 'Fence_TurfEdge', 'CitySilhouettes', 'Glazing_1', 'LaneTurn'])
    assert.ok(target(name), name);
  near(bounds(target('Fence_WestWall')).min.x, -2.49);
  near(bounds(target('Fence_TurfEdge')).max.x, 2.665);
  near(bounds(target('Fence_WestWall')).max.z, 5.1445);
  near(bounds(target('Fence_TurfEdge')).max.z, 5.1445);
  scene.traverse((o) => {
    if (!o.isMesh) return;
    const b = bounds(o);
    assert.ok(
      b.min.x >= -2.560001 && b.max.x <= 2.760001 && b.max.z <= 5.500001,
      o.name + ' ' + b.min.x + ' ' + b.max.x,
    );
  });
});
