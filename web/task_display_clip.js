'use strict';
// The moving picture of the task display (issue #107): a replay clip played picture by picture, with the
// places, the route and the robot marked on top. Pictures come one at a time from this computer's own
// backend and are let go once shown, so a display that loops for hours keeps the same small memory.
const TDC_AHEAD = 16, TDC_LOADS = 6, TDC_RETRY_MS = 1000, TDC_MAX_STEP_MS = 100, TDC_HUD_SCALE = 2;
const TDC_COLOURS = Object.freeze({route: 'rgba(120,214,255,.34)', done: '#6fe3ff', place: 'rgba(214,238,255,.92)',
  robot: '#ffc14d', plate: 'rgba(6,14,22,.72)'});

// ---------------------------------------------------------------- sums (also run by tests/task_display_logic.cjs)
function tdcProject(view, fovy, aspect, point) {
  // The same sum as brainos/mujoco_replay.project: 0…1 across and down, or null behind the camera.
  const [px, py, pz, fx, fy, fz, ux, uy, uz] = view;
  const rx = fy * uz - fz * uy, ry = fz * ux - fx * uz, rz = fx * uy - fy * ux;
  const dx = point[0] - px, dy = point[1] - py, dz = point[2] - pz;
  const depth = dx * fx + dy * fy + dz * fz;
  if (depth <= 0.05) return null;
  const half = Math.tan(fovy * Math.PI / 360);
  return [0.5 + (dx * rx + dy * ry + dz * rz) / (depth * half * aspect) / 2, 0.5 - (dx * ux + dy * uy + dz * uz) / (depth * half) / 2, depth];
}

function tdcFrameAt(clockMs, fps, frames) {
  if (!(frames > 0) || !(fps > 0)) return 0;
  return Math.floor(Math.max(0, clockMs) * fps / 1000) % frames;
}

function tdcWanted(frame, frames, ahead = TDC_AHEAD) {
  return Array.from({length: Math.min(ahead, frames)}, (_, i) => (frame + i) % frames);
}

function tdcUsable(clip) {
  return Boolean(clip && clip.state === 'ready' && /^[0-9a-f]{20}$/.test(clip.id || '') && Number.isInteger(clip.frames) &&
    clip.frames > 0 && clip.fps > 0 && Array.isArray(clip.views) && clip.views.length === clip.frames &&
    Array.isArray(clip.size) && clip.size[0] > 0 && clip.size[1] > 0);
}

// ---------------------------------------------------------------- the player
const tdc = {node: null, frame: null, hud: null, clip: null, bitmaps: new Map(), loading: new Map(), failed: new Map(),
  clock: 0, last: 0, shown: -1, running: false, raf: 0, serial: 0, onFrame: null};

function tdcNode() {
  if (tdc.node) return tdc.node;
  const node = document.createElement('div');
  node.className = 'td-picture';
  node.setAttribute('role', 'img');
  node.setAttribute('aria-label', '任务场景里的历史运行回放');
  node.innerHTML = '<canvas class="td-frame"></canvas><canvas class="td-hud" aria-hidden="true"></canvas>';
  [tdc.frame, tdc.hud] = node.querySelectorAll('canvas');
  tdc.node = node;
  return node;
}

function tdcDrop() {
  tdc.serial += 1;
  tdc.bitmaps.forEach(bitmap => bitmap.close && bitmap.close());
  tdc.bitmaps.clear();
  tdc.loading.clear();
  tdc.failed.clear();
}

function tdcUse(clip) {
  // A new clip, the same clip again (kept playing), or none.
  if (clip && tdc.clip && clip.id === tdc.clip.id) return;
  tdcDrop();
  tdc.clip = tdcUsable(clip) ? clip : null;
  tdc.clock = 0;
  tdc.shown = -1;
  tdcNode().dataset.ready = 'false';
  if (!tdc.clip) return;
  const [height, width] = tdc.clip.size;
  tdc.frame.width = width; tdc.frame.height = height;
  tdc.hud.width = width * TDC_HUD_SCALE; tdc.hud.height = height * TDC_HUD_SCALE;
}

function tdcLoad(number) {
  const serial = tdc.serial, clip = tdc.clip;
  tdc.loading.set(number, true);
  fetch(`/api/task-display/frame?clip=${clip.id}&n=${number}`)
    .then(response => response.ok ? response.blob() : Promise.reject(Error(String(response.status))))
    .then(blob => createImageBitmap(blob))
    .then(bitmap => {
      if (serial !== tdc.serial) return bitmap.close && bitmap.close();
      tdc.bitmaps.set(number, bitmap);
    })
    .catch(() => { if (serial === tdc.serial) tdc.failed.set(number, performance.now()); })   // asked again after TDC_RETRY_MS
    .finally(() => { if (serial === tdc.serial) tdc.loading.delete(number); });
}

function tdcFetchAhead(frame, now) {
  const wanted = tdcWanted(frame, tdc.clip.frames);
  const keep = new Set(wanted);
  tdc.bitmaps.forEach((bitmap, number) => {
    if (keep.has(number)) return;
    if (bitmap.close) bitmap.close();
    tdc.bitmaps.delete(number);
  });
  for (const number of wanted) {
    if (tdc.loading.size >= TDC_LOADS) break;
    if (tdc.bitmaps.has(number) || tdc.loading.has(number)) continue;
    if (tdc.failed.has(number) && now - tdc.failed.get(number) < TDC_RETRY_MS) continue;
    tdc.failed.delete(number);
    tdcLoad(number);
  }
}

function tdcTick(now) {
  tdc.raf = 0;
  if (!tdc.running) return;
  tdc.raf = requestAnimationFrame(tdcTick);
  const step = Math.min(TDC_MAX_STEP_MS, Math.max(0, now - (tdc.last || now)));
  tdc.last = now;
  if (tdc.onFrame) tdc.onFrame(now);
  if (!tdc.clip) return;
  const next = tdcFrameAt(tdc.clock + step, tdc.clip.fps, tdc.clip.frames);
  tdcFetchAhead(next, now);
  const bitmap = tdc.bitmaps.get(next);
  if (!bitmap) return;                       // the clip waits for its picture: nothing is skipped
  tdc.clock += step;
  if (next === tdc.shown) return;
  tdc.shown = next;
  tdc.frame.getContext('2d').drawImage(bitmap, 0, 0, tdc.frame.width, tdc.frame.height);
  tdcDrawHud(next);
  tdc.node.dataset.ready = 'true';
}

function tdcRun(running) {
  if (running === tdc.running) return;
  tdc.running = running;
  tdc.last = 0;
  if (running && !tdc.raf) tdc.raf = requestAnimationFrame(tdcTick);
  if (!running) {
    if (tdc.raf) cancelAnimationFrame(tdc.raf);
    tdc.raf = 0;
    tdcDrop();                               // pictures waiting to be shown are let go while nobody looks
    tdc.shown = -1;
  }
}

// ---------------------------------------------------------------- what is marked on the picture
function tdcPoint(view, clip, x, y, z) {
  const at = tdcProject(view, clip.fovy, clip.size[1] / clip.size[0], [x, y, z]);
  return at && [at[0] * tdc.hud.width, at[1] * tdc.hud.height, at[2]];
}

function tdcLine(ctx, view, clip, points, colour, width, dash) {
  ctx.beginPath();
  let open = false;
  for (const [x, y] of points) {
    const at = tdcPoint(view, clip, x, y, 0.04);
    if (!at) { open = false; continue; }
    if (open) ctx.lineTo(at[0], at[1]); else ctx.moveTo(at[0], at[1]);
    open = true;
  }
  ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.setLineDash(dash || []);
  ctx.lineJoin = 'round'; ctx.lineCap = 'round';
  ctx.stroke();
}

function tdcLabel(ctx, x, y, text, colour, size) {
  ctx.font = `500 ${size}px -apple-system, "PingFang SC", sans-serif`;
  const width = ctx.measureText(text).width + size * 1.1, height = size * 1.75;
  ctx.fillStyle = TDC_COLOURS.plate;
  ctx.fillRect(x - width / 2, y - height, width, height);
  ctx.fillStyle = colour;
  ctx.fillRect(x - width / 2, y - height, size * 0.14, height);
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(text, x + size * 0.07, y - height / 2);
}

function tdcDrawPlaces(ctx, view, clip, unit) {
  for (const place of clip.places || []) {
    const at = tdcPoint(view, clip, place.x, place.y, 0.04);
    if (!at || at[0] < 0 || at[0] > tdc.hud.width || at[1] < 0 || at[1] > tdc.hud.height) continue;
    const near = Math.max(0.45, Math.min(1, 9 / at[2]));
    ctx.beginPath();
    ctx.arc(at[0], at[1], unit * 0.5 * near, 0, Math.PI * 2);
    ctx.strokeStyle = TDC_COLOURS.place; ctx.lineWidth = unit * 0.12; ctx.setLineDash([]);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(at[0], at[1] - unit * 0.5 * near); ctx.lineTo(at[0], at[1] - unit * 2.2 * near);
    ctx.stroke();
    tdcLabel(ctx, at[0], at[1] - unit * 2.2 * near, String(place.name).slice(0, 14), TDC_COLOURS.place, unit * 1.45 * Math.max(0.8, near));
  }
}

function tdcDrawRobot(ctx, view, clip, pose, unit) {
  const foot = tdcPoint(view, clip, pose[0], pose[1], 0.04);
  const head = tdcPoint(view, clip, pose[0], pose[1], (clip.robot_height || 0.4) + 0.5);
  if (!foot || !head) return;
  const reach = Math.max(unit * 1.1, Math.min(unit * 5, unit * 16 / foot[2]));
  ctx.beginPath();
  ctx.ellipse(foot[0], foot[1], reach, reach * 0.42, 0, 0, Math.PI * 2);
  ctx.strokeStyle = TDC_COLOURS.robot; ctx.lineWidth = unit * 0.16; ctx.setLineDash([unit * 0.5, unit * 0.4]);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.moveTo(head[0], head[1]); ctx.lineTo(head[0], head[1] - unit * 1.6);
  ctx.stroke();
  tdcLabel(ctx, head[0], head[1] - unit * 1.6, String(tdc.clip.robot_name || '机器人').slice(0, 18), TDC_COLOURS.robot, unit * 1.75);
}

function tdcDrawHud(number) {
  const clip = tdc.clip, view = clip.views[number], ctx = tdc.hud.getContext('2d');
  const unit = tdc.hud.width / 160;                   // one unit: 1/160 of the picture's width
  ctx.clearRect(0, 0, tdc.hud.width, tdc.hud.height);
  if (!Array.isArray(view) || view.length !== 9) return;
  tdcLine(ctx, view, clip, clip.route || [], TDC_COLOURS.route, unit * 0.22, [unit * 0.7, unit * 0.6]);
  tdcLine(ctx, view, clip, (clip.robot || []).slice(0, number + 1).filter((_, i) => i % 4 === 0 || i === number),
    TDC_COLOURS.done, unit * 0.3);
  tdcDrawPlaces(ctx, view, clip, unit);
  if (clip.robot && clip.robot[number]) tdcDrawRobot(ctx, view, clip, clip.robot[number], unit);
}

if (typeof module !== 'undefined') module.exports = {tdcProject, tdcFrameAt, tdcWanted, tdcUsable};
