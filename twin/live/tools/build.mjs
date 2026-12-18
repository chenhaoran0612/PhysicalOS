import * as T from 'three';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { writeFileSync, readFileSync } from 'node:fs';
import { dog } from '../src/dog.js';
import { architecture } from '../src/architecture.js';
import { equipment } from '../src/equipment.js';
const site = JSON.parse(readFileSync('dist/site.json'));
globalThis.FileReader = class {
  readAsArrayBuffer(blob) {
    blob.arrayBuffer().then((b) => {
      this.result = b;
      this.onloadend?.();
    });
  }
};
async function save(name, objects) {
  const s = new T.Scene();
  s.name = name;
  s.add(...objects);
  let triangles = 0,
    meshes = 0;
  const used = new Set();
  s.traverse((o) => {
    if (o.isMesh) {
      meshes++;
      triangles += (o.geometry.index || o.geometry.attributes.position).count / 3;
    }
    const key = o.name || 'Part';
    let suffix = 1;
    while (used.has(o.name)) o.name = key + '_' + ++suffix;
    used.add(o.name);
  });
  const bytes = await new GLTFExporter().parseAsync(s, { binary: true, trs: true });
  writeFileSync('dist/' + name + '.glb', new Uint8Array(bytes));
  console.log(name, meshes, triangles, bytes.byteLength);
  return { name, meshes, triangles, bytes: bytes.byteLength };
}
const environment = new T.Group();
environment.name = 'Environment';
environment.add(architecture(), equipment(site));
const actor = dog();
const scan = dog('scan');
const low = dog('low');
low.name = 'LowDog';
low.position.set(site.scans[1].x, 0, site.scans[1].z);
low.rotation.y = site.scans[1].yaw;
const lowPose = {};
low.traverse((o) => {
  lowPose[o.name] = [...o.position.toArray(), ...o.quaternion.toArray()];
});
writeFileSync('dist/low.json', JSON.stringify(lowPose));
const a = site.scans[0];
scan.name = 'ScanDog';
scan.position.set(a.x, 0, a.z);
scan.rotation.y = a.yaw;
const poses = {};
scan.traverse((o) => {
  poses[o.name] = [...o.position.toArray(), ...o.quaternion.toArray()];
});
writeFileSync('dist/stance.json', JSON.stringify(poses));
const metrics = [await save('lab', [environment, actor]), await save('scan', [scan])];
writeFileSync('dist/model.json', JSON.stringify(metrics, null, 2));
