import * as T from 'three';
import { rack, placard, crate, bin } from './props.js';

function put(g, n, name, x, y, z, yaw) {
  n.name = name;
  n.position.set(x, y, z);
  if (yaw !== undefined) n.rotation.y = yaw;
  g.add(n);
  return n;
}
function bins(g) {
  for (const [id, color, x, z, front] of [
    ['BinRed', 'red', -0.875, 3.19, true],
    ['BinBlack', 'black', -1.66, 3.21, true],
    ['A02', 'blue', -1.2, 4.69, false],
    ['BinGreen', 'green', -1.89, 4.66, false],
  ]) {
    const b = put(g, bin(color, front), id, x, 0, z);
    b.scale.y = 0.76 / 0.83;
  }
}
export function equipment(site) {
  const g = new T.Group();
  g.name = 'Equipment';
  for (const [id, x, z, w] of [
    ['A01', -0.87, 2.5, 0.56],
    ['A04', 2.19, 2.29, 0.6],
  ]) {
    const root = put(g, new T.Group(), id, x, 0, z);
    for (let j = 0; j < 2; j++) {
      const c = put(root, crate(), 'Crate_' + id + '_' + j, 0, 0.22 * j, 0);
      c.scale.set(w / 0.56, 0.22 / 0.26, 1);
    }
  }
  bins(g);
  put(g, rack(2.05, 0.5, 1.88), 'A03', 2.03, 0, 4.125, -Math.PI / 2);
  put(g, rack(1.5, 0.5, 1.88), 'ShortRack', 1.53, 0, 2.85);
  put(g, placard(), 'A06', 0.8, 0, 5, -1.37 + Math.PI / 2);
  for (const row of site.objects) g.getObjectByName(row.id).userData = { ...row };
  return g;
}
