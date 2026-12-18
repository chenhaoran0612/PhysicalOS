import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import * as T from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { equipment } from '../src/equipment.js';
const site = JSON.parse(fs.readFileSync('dist/site.json'));
test('asset anchors touch the measured target, independently transformable', () => {
  const e = equipment(site);
  for (const row of site.objects) {
    const n = e.getObjectByName(row.id);
    assert.ok(n, row.name);
    const b = new T.Box3().setFromObject(n);
    const delta = b.distanceToPoint(new T.Vector3(row.x, row.y, row.z));
    assert.ok(delta < 0.035, row.name + ' ' + delta);
  }
});
test('floor support, crate/rack and bin clearances', () => {
  const e = equipment(site);
  const names = ['A01', 'A02', 'A03', 'A04', 'A06', 'BinRed', 'BinGreen', 'BinBlack', 'ShortRack'];
  const boxes = names.map((n) => new T.Box3().setFromObject(e.getObjectByName(n)));
  boxes.forEach((a, i) => {
    assert.ok(Math.abs(a.min.y) < 0.003);
    boxes
      .slice(i + 1)
      .forEach((b, j) =>
        assert.ok(
          !a.clone().expandByScalar(-0.003).intersectsBox(b),
          [names[i], names[i + 1 + j]].join(' '),
        ),
      );
  });
});
async function load(which) {
  const buf = fs.readFileSync('dist/' + which + '.glb');
  return (await new GLTFLoader().parseAsync(new Uint8Array(buf).buffer, '')).scene;
}
test('exported GLBs reopen, robot is separate from architecture, scan is positioned', async () => {
  const scene = await load('lab');
  const scan = (await load('scan')).getObjectByName('ScanDog');
  assert.ok(Math.abs(scan.position.z - site.scans[0].z) < 1e-5);
  const actor = scene.getObjectByName('DogRoot'),
    rack = scene.getObjectByName('A03');
  const p = rack.getWorldPosition(new T.Vector3());
  assert.ok(actor.getObjectByName('VideoPayload') && scene.getObjectByName('Environment'));
  actor.position.x += 1;
  assert.deepEqual(rack.getWorldPosition(new T.Vector3()), p);
  assert.ok(new T.Box3().setFromObject(actor).min.x > 0.6);
  const mesh = [];
  scene.traverse((o) => {
    if (o.isMesh) mesh.push(o.name);
  });
  assert.equal(mesh.length, new Set(mesh).size);
  assert.ok(mesh.length > 650);
});
test('main enclosure exports no equipment from the sides', async () => {
  const scene = await load('lab');
  const e = scene.getObjectByName('Environment');
  e.traverse((o) =>
    assert.doesNotMatch(o.name, /^(Stack_|Carton_|TrainingField|TurfEquipment|PitchStrip|Ramp|Pier_)/),
  );
  const box = new T.Box3().setFromObject(e, true);
  assert.ok(box.min.x >= -2.561 && box.max.x <= 2.761);
  for (const name of [
    'Fence_WestWall',
    'Fence_TurfEdge',
    'A01',
    'A02',
    'A03',
    'A04',
    'A06',
    'ShortRack',
    'BinRed',
  ])
    assert.ok(e.getObjectByName(name));
});
test('cleared charging area, empty crates and two intact empty racks in GLB', async () => {
  const env = (await load('lab')).getObjectByName('Environment');
  env.traverse((n) => {
    assert.doesNotMatch(
      n.name,
      /^(Adapter|PowerStrip|Charger|PowerFlex|SignalLead|WhiteCap|ShelfDrink|DrinkingWater|BottleBody|A05|GreenBag|PaperFile|PinkLabel|TopFold|Receipt|NeckSeal|Contents)/,
    );
    assert.notEqual(n.material?.name, 'Water');
  });
  for (const name of ['PowerOutlet1', 'PowerOutlet2', 'Fence_DockR', 'Fence_DockL', 'FireCabinet'])
    assert.ok(env.getObjectByName(name), name);
  for (const id of ['A01', 'A04']) assert.equal(env.getObjectByName(id).children.length, 2);
  for (const id of ['A03', 'ShortRack'])
    assert.equal(env.getObjectByName(id).children.filter((n) => /^Shelf_\d/.test(n.name)).length, 4);
});
test('the sign turns exactly a quarter turn at its base', async () => {
  const sign = (await load('lab')).getObjectByName('A06');
  const center = sign.getWorldPosition(new T.Vector3());
  assert.ok(center.distanceTo(new T.Vector3(0.8, 0, 5)) < 1e-6);
  const prev = new T.Vector3(Math.sin(-1.37), 0, Math.cos(-1.37));
  const normal = sign.getWorldDirection(new T.Vector3());
  assert.ok(Math.abs(normal.dot(prev)) < 1e-6);
  assert.ok(prev.cross(normal).y > 0.999999);
});
test('phase and object identifiers remain stable in the model and web export', () => {
  const ids = ['A01', 'A02', 'A03', 'A04', 'A06'];
  assert.deepEqual(
    site.objects.map((o) => o.id),
    ids,
  );
  const page = JSON.parse(fs.readFileSync('dist/web/twin-data.json'));
  assert.deepEqual(page.site.objects, site.objects);
  const csv = Buffer.from(page.csv, 'base64').toString('utf8');
  assert.equal(csv, fs.readFileSync('dist/positions.csv', 'utf8'));
  assert.deepEqual(
    csv
      .trim()
      .split(/\r?\n/)
      .slice(1)
      .map((x) => x.split(',')[0]),
    ['O', 'P1', 'P2', 'P3', 'P4', ...ids, 'S1', 'S2'],
  );
});
test('close view frames the entire turned sign and empty rack on desktop and phone', async () => {
  const { objectCamera } = await import('../src/world.js');
  const env = (await load('lab')).getObjectByName('Environment');
  for (const id of ['A06', 'A03']) {
    const box = new T.Box3().setFromObject(env.getObjectByName(id), true);
    const { target, offset } = objectCamera(site.objects.find((p) => p.id === id));
    for (const aspect of [1.31, 0.78]) {
      const camera = new T.PerspectiveCamera(37, aspect, 0.018, 140);
      camera.position.copy(target).addScaledVector(offset, Math.max(1, 0.78 / aspect));
      camera.lookAt(target);
      camera.updateMatrixWorld();
      for (const x of [box.min.x, box.max.x])
        for (const y of [box.min.y, box.max.y])
          for (const z of [box.min.z, box.max.z]) {
            const p = new T.Vector3(x, y, z).project(camera);
            assert.ok(Math.abs(p.x) < 0.97 && Math.abs(p.y) < 0.77, id + ' ' + p.x + ' / ' + p.y);
          }
    }
  }
});
test('the live label at the home station leaves room for the sign face', async () => {
  const { objectCamera } = await import('../src/world.js');
  const { target, offset } = objectCamera(site.objects.find((p) => p.id === 'A06'));
  const camera = new T.PerspectiveCamera(37, 1.31, 0.018, 140);
  camera.position.copy(target).add(offset);
  camera.lookAt(target);
  camera.updateMatrixWorld();
  const sign = new T.Vector3(0.8, 0.98, 5).project(camera);
  const label = new T.Vector3(0.106, 0.72, 0.191).project(camera);
  assert.ok(Math.abs(sign.x - label.x) > 0.25);
});
