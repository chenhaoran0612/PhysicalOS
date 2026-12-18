import * as T from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { PLYLoader } from 'three/addons/loaders/PLYLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

async function unpack(b64) {
  const raw = atob(b64),
    bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Response(
    new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')),
  ).arrayBuffer();
}
const vec = (...a) => new T.Vector3(...a);
// The station coordinates may describe the foot or front edge, not the visual center.
export function objectCamera({ id, x, y, z }) {
  if (id === 'A06') return { target: vec(x, 0.58, z), offset: vec(1.32, 0.9, 2.35) };
  if (id === 'A03') return { target: vec(2.03, 0.94, 4.125), offset: vec(-4.45, 1.53, 1.34) };
  const target = vec(x, id === 'LIVE' ? 0.13 : Math.max(0.26, y || 0), z);
  if (id === 'LIVE') return { target, offset: vec(0.93, 1.5, 1.77) };
  if (id === 'P3') return { target, offset: vec(-1.42, 0.78, -0.48) };
  if (id === 'P1' || id === 'S1') return { target, offset: vec(1.1, 1.15, -0.8) };
  if (id === 'P4' || id === 'A04') return { target, offset: vec(-1.1, 1.1, -0.78) };
  return { target, offset: vec(0.6, 1.01, 1.18) };
}
function lighting(scene) {
  const key = new T.DirectionalLight(0xfff2db, 2.08);
  key.position.set(-3.3, 8, -1.4);
  key.target.position.set(1, 0, 2);
  key.castShadow = true;
  Object.assign(key.shadow.camera, {
    left: -6.8,
    right: 6.8,
    bottom: -6.8,
    top: 6.8,
    near: 0.12,
    far: 22,
  });
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.bias = -0.00016;
  key.shadow.normalBias = 0.004;
  key.shadow.radius = 3;
  const rim = new T.DirectionalLight(0xc6deff, 1.03);
  rim.position.set(5, 4, 6);
  scene.add(new T.HemisphereLight(0xf3f8ff, 0xe8e3d9, 1.95), key, key.target, rim);
}
function paths(site) {
  const g = new T.Group();
  const legs = [
    [0, 1],
    [1, 2],
    [2, 0],
    [0, 3],
    [3, 4],
    [4, 0],
  ];
  site.routes.forEach((path, i) => {
    const [start, end] = legs[i].map((k) => site.marks[k]);
    const route = [[start.z, start.x], ...path, [end.z, end.x]].map(([z, x]) => vec(x, 0.026, z));
    const line = new T.Line(
      new T.BufferGeometry().setFromPoints(route),
      new T.LineDashedMaterial({
        color: i < 3 ? 0x155cdf : 0xe97818,
        dashSize: 0.1,
        gapSize: 0.055,
        depthTest: false,
      }),
    );
    line.computeLineDistances();
    line.renderOrder = 5;
    g.add(line);
  });
  return g;
}
function anchors() {
  const root = new T.Group();
  const ring = new T.Mesh(
    new T.RingGeometry(0.175, 0.196, 56),
    new T.MeshBasicMaterial({
      color: 0x1375ff,
      side: T.DoubleSide,
      transparent: true,
      opacity: 0.9,
      depthTest: false,
    }),
  );
  ring.rotation.x = -Math.PI / 2;
  const arrow = new T.Mesh(new T.ConeGeometry(0.068, 0.126, 3), ring.material);
  arrow.rotation.x = Math.PI / 2;
  arrow.position.z = 0.245;
  ring.renderOrder = 6;
  arrow.renderOrder = 6;
  root.add(ring, arrow);
  return root;
}
function floorShadow() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const c = canvas.getContext('2d');
  let g = c.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, '#12273a88');
  g.addColorStop(0.5, '#16283346');
  g.addColorStop(1, '#10253500');
  c.fillStyle = g;
  c.fillRect(0, 0, 128, 128);
  const tex = new T.CanvasTexture(canvas);
  const shadow = new T.Mesh(
    new T.PlaneGeometry(0.95, 1.19),
    new T.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false }),
  );
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = 0.003;
  return shadow;
}
function lidar(buffer) {
  const ply = new PLYLoader();
  ply.setCustomPropertyNameMapping({ scan: ['scan'] });
  const geom = ply.parse(buffer);
  const a = geom.getAttribute('scan');
  const layers = [1, 2].map((key) => {
    const out = geom.clone(),
      idx = [];
    for (let i = 0; i < a.count; i++) if (a.getX(i) === key) idx.push(i);
    if (idx.length === 0) throw Error('雷达数据为空');
    out.setIndex(idx);
    const mat = new T.PointsMaterial({
      size: 0.029,
      sizeAttenuation: true,
      vertexColors: true,
      depthWrite: false,
      transparent: true,
      opacity: 0.92,
    });
    const cloud = new T.Points(out, mat);
    cloud.renderOrder = 4;
    return cloud;
  });
  geom.dispose();
  return layers;
}
function measured(dog, pose, name) {
  const root = dog.clone(true);
  root.remove(root.getObjectByName('VideoPayload'));
  root.name = name;
  root.traverse((o) => {
    const p = pose[o.name];
    if (!p) throw Error('找不到关节 ' + o.name);
    o.position.fromArray(p);
    o.quaternion.fromArray(p, 3);
  });
  return root;
}
export async function createWorld(root, data) {
  const renderer = new T.WebGLRenderer({
    antialias: true,
    alpha: true,
    powerPreference: 'high-performance',
  });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  renderer.shadowMap.autoUpdate = false;
  root.prepend(renderer.domElement);
  const [glb, laser, sparse, texture] = await Promise.all([
    unpack(data.model),
    unpack(data.cloud),
    unpack(data.vision),
    new T.TextureLoader().loadAsync(data.map),
  ]);
  const scene = (await new GLTFLoader().parseAsync(glb, '')).scene;
  const env = scene.getObjectByName('Environment'),
    dog = scene.getObjectByName('DogRoot');
  scene.traverse((o) => {
    if (o.isMesh) {
      const skip = /Glazing|Sky|Office|Band_|Window|Sash|Pier_|Mullion|Transom/.test(o.name);
      o.receiveShadow = !skip;
      o.castShadow = !skip && !o.material.transparent;
    }
  });
  const scan = measured(dog, data.stance, 'ScanDog');
  const low = measured(dog, data.low, 'LowDog');
  low.add(floorShadow());
  dog.add(floorShadow());
  scan.add(floorShadow());
  lighting(scene);
  const points = lidar(laser);
  const video = new T.Points(
    new PLYLoader().parse(sparse),
    new T.PointsMaterial({ size: 0.039, vertexColors: true }),
  );
  const {
    x: [left, right],
    z: [back, front],
  } = data.grid;
  const map = new T.Mesh(
    new T.PlaneGeometry(right - left, front - back),
    new T.MeshBasicMaterial({
      map: texture,
      transparent: true,
      opacity: 0.97,
      depthTest: false,
      depthWrite: false,
    }),
  );
  texture.colorSpace = T.SRGBColorSpace;
  texture.magFilter = T.NearestFilter;
  map.rotation.x = -Math.PI / 2;
  map.position.set((left + right) / 2, 0.033, (front + back) / 2);
  map.renderOrder = 3;
  const route = paths(data.site),
    marker = anchors(),
    locator = anchors();
  locator.scale.setScalar(2.47);
  locator.children[0].material.depthWrite = false;
  locator.children.forEach((o) => (o.renderOrder = 9));
  scene.add(locator);
  scene.add(scan, low, ...points, video, map, route, marker);
  return setupCamera({
    renderer,
    root,
    scene,
    points,
    video,
    map,
    route,
    marker,
    locator,
    scan,
    low,
    dog,
    env,
  });
}

function setupCamera({
  renderer,
  root,
  scene,
  points,
  video,
  map,
  route,
  marker,
  locator,
  scan,
  low,
  dog,
  env,
}) {
  const persp = new T.PerspectiveCamera(37, 1, 0.018, 140),
    ortho = new T.OrthographicCamera(-6, 6, 6, -6, 0.01, 140);
  let camera = persp,
    onDraw,
    scheduled = false,
    allowOrbit = true;
  const orbit = new OrbitControls(persp, renderer.domElement);
  orbit.maxPolarAngle = Math.PI * 0.493;
  orbit.minDistance = 0.56;
  orbit.maxDistance = 37;
  const draw = () => {
    scheduled = false;
    renderer.render(scene, camera);
    onDraw?.(camera);
  };
  function request() {
    if (!scheduled) {
      scheduled = true;
      requestAnimationFrame(draw);
    }
  }
  orbit.addEventListener('change', request);
  function scaleFor(view, aspect, height) {
    if (view !== 'main') return Math.max(1, 0.78 / aspect);
    return Math.max(11.9, 12.15 / aspect, (11.2 * height) / Math.max(60, height - 125));
  }
  function resize(match, view) {
    const w = root.parentElement.clientWidth,
      h = root.parentElement.clientHeight;
    const width = match ? Math.min(w, (Math.max(80, h - 172) * 16) / 9) : w,
      height = match ? (width * 9) / 16 : h;
    if (!width || !height) return;
    // Keep the user's orbit and relative zoom while fitting the new aspect ratio.
    if (view && !match && camera === persp && root.clientHeight > 0) {
      const ratio =
        scaleFor(view, width / height, height) / scaleFor(view, persp.aspect, root.clientHeight);
      const offset = camera.position.clone().sub(orbit.target);
      const distance = T.MathUtils.clamp(offset.length() * ratio, orbit.minDistance, orbit.maxDistance);
      camera.position.copy(orbit.target).add(offset.setLength(distance));
    }
    Object.assign(root.style, {
      width: width + 'px',
      height: height + 'px',
      left: (w - width) / 2 + 'px',
      top: (h - height) / 2 + 'px',
    });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(width, height);
    persp.aspect = width / height;
    const extent = Math.max(3.85, 3.12 / persp.aspect, (3.65 * h) / Math.max(145, h - 165));
    Object.assign(ortho, {
      left: -extent * persp.aspect,
      right: extent * persp.aspect,
      top: extent,
      bottom: -extent,
    });
    ortho.updateProjectionMatrix();
    persp.updateProjectionMatrix();
    for (const obj of points)
      obj.material.size =
        camera === ortho ? Math.max(2, (renderer.getPixelRatio() * width) / 420) : 0.029;
    video.material.size = camera === ortho ? 3 : 0.039;
    request();
  }
  function frame(name, selection, cam) {
    camera = !cam && name === 'top' ? ortho : persp;
    allowOrbit = !cam;
    orbit.enabled = false;
    orbit.object = camera;
    camera.up.set(0, 1, 0);
    camera.zoom = 1;
    resize(!!cam);
    if (cam) {
      const { R, t, f } = cam;
      const ext = new T.Matrix4().set(
        ...R[0],
        t[0],
        ...R[1].map((v) => -v),
        -t[1],
        ...R[2].map((v) => -v),
        -t[2],
        0,
        0,
        0,
        1,
      );
      ext.invert().decompose(camera.position, camera.quaternion, camera.scale);
      camera.fov = T.MathUtils.radToDeg(2 * Math.atan(270 / f));
    } else {
      camera.fov = 37;
      if (name === 'main') {
        orbit.target.set(0.12, 0.64, 2.21);
        const v = vec(-2.9, 9.5, 11.2).normalize();
        camera.position
          .copy(orbit.target)
          .addScaledVector(v, scaleFor(name, persp.aspect, root.clientHeight));
      } else if (name === 'top') {
        orbit.target.set(0.1, 0, 2.2);
        camera.position.set(0.1, 14, 2.201);
      } else {
        const { target, offset } = objectCamera(selection);
        orbit.target.copy(target);
        camera.position
          .copy(target)
          .addScaledVector(offset, scaleFor(name, persp.aspect, root.clientHeight));
      }
      camera.lookAt(orbit.target);
      orbit.enabled = allowOrbit;
      orbit.update();
    }
    camera.updateProjectionMatrix();
    request();
  }
  function update({ layers, selection, actor, tab, tags, match }) {
    const live = actor?.id === 'LIVE';
    const position = !actor
      ? null
      : actor.id === 'O'
        ? dog
        : actor.id === 'S2' || actor.pose === 'low'
          ? low
          : scan;
    if (position) {
      position.position.set(actor.x, 0, actor.z);
      position.rotation.y = actor.yaw;
    }
    dog.visible = position === dog;
    low.visible = position === low;
    scan.visible = position === scan;
    locator.visible = live && tags && !match;
    if (live) {
      locator.children[0].material.color.set(actor.estimate ? 0xfc8c0f : 0x00b685);
      locator.position.set(actor.x, 0.057, actor.z);
      locator.rotation.y = actor.yaw;
    }
    marker.visible =
      tags && !match && !(live && Math.hypot(selection.x - actor.x, selection.z - actor.z) < 0.76);
    marker.children[0].material.depthTest = selection.id === actor?.id;
    marker.children[0].material.color.set(
      tab === 'marks' ? 0x1375ff : tab === 'objects' ? 0x03836d : 0xde6e23,
    );
    marker.position.set(selection.x, tab === 'objects' ? selection.y + 0.006 : 0.038, selection.z);
    marker.rotation.y = selection.yaw || 0;
    marker.children[1].visible = tab !== 'objects';
    env.visible = match || layers.solid;
    env.getObjectByName('WindowBank').visible = true;
    env.getObjectByName('CitySilhouettes').visible = match || camera !== ortho;
    map.visible = !match && layers.grid;
    route.visible = !match && layers.path;
    video.visible = !match && layers.video;
    points.forEach((cloud, i) => {
      cloud.visible = !match && layers.laser && (tab !== 'scans' || selection.id === 'S' + (i + 1));
      cloud.material.depthTest = !layers.solid;
    });
    renderer.shadowMap.needsUpdate = true;
    request();
  }
  return {
    update,
    frame,
    follow(p) {
      const delta = vec(p.x, orbit.target.y, p.z).sub(orbit.target);
      orbit.target.add(delta);
      camera.position.add(delta);
      request();
    },
    resize,
    watch: (fn) => {
      onDraw = fn;
    },
    request,
  };
}
