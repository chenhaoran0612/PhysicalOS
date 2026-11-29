// Issue #96: every simulation picture can be turned with the mouse.
//
// The pictures are drawn by the app's backend (a live frame of a simulated robot, the preview of an
// environment), not in the page. An <img data-orbit="robot:<id>"> or <img data-orbit="scene:<id>"> is turned by
// dragging (around and up/down), zoomed with the wheel and put back with a double click: the movement is
// sent to the backend, which draws the next picture from there (routes sims/camera and sim/mujoco/orbit).
const ORBIT_TURN_DEG_PX = 0.35, ORBIT_TILT_DEG_PX = 0.25, ORBIT_WHEEL = 0.0015, ORBIT_SEND_MS = 80;
const ORBIT_HINT = '拖动旋转 · 滚轮缩放 · 双击复位';
const orbitState = {drag: null, pending: {}, busy: {}, timers: {}, turned: {}, told: {}, serial: 0};

// What a movement of the mouse asks for. Dragging right turns the place with the hand (the camera goes the
// other way round), dragging down looks from higher up, the wheel towards oneself moves away.
function orbitChange(dx, dy, wheel) {
  const round = v => Math.round(v * 100) / 100;
  return {turn: round(-dx * ORBIT_TURN_DEG_PX), tilt: round(-dy * ORBIT_TILT_DEG_PX),
    zoom: Math.round(Math.min(4, Math.max(0.25, Math.exp(wheel * ORBIT_WHEEL))) * 10000) / 10000};
}

function orbitKey(text) {
  const at = typeof text === 'string' ? text.indexOf(':') : -1, kind = at > 0 ? text.slice(0, at) : '', id = at > 0 ? text.slice(at + 1) : '';
  return (kind === 'robot' || kind === 'scene') && id ? {kind, id, key: text} : null;
}

// For a page that draws an environment's preview again: the picture as it was last turned, or `fallback`.
function orbitSrc(key, fallback) { return orbitState.turned[key] || fallback; }

function orbitImages(key) { return [...document.querySelectorAll('img[data-orbit]')].filter(img => img.dataset.orbit === key); }

function orbitShow(target) {
  const url = target.kind === 'scene' ? `/api/sim/mujoco/orbit?id=${encodeURIComponent(target.id)}&t=${++orbitState.serial}`
    : `/api/sims/frame?id=${encodeURIComponent(target.id)}&o=${++orbitState.serial}`;
  if (target.kind === 'scene') orbitState.turned[target.key] = url;
  const next = new Image();
  next.onload = () => orbitImages(target.key).forEach(img => { img.src = url; });
  next.src = url;
}

async function orbitSend(target) {
  const key = target.key, moved = orbitState.pending[key];
  if (orbitState.busy[key] || !moved) return;
  delete orbitState.pending[key];
  orbitState.busy[key] = true;
  const images = orbitImages(key);
  if (target.kind === 'scene' && !orbitState.turned[key]) images.forEach(img => img.classList.add('orbit-wait'));
  const change = moved.reset ? {reset: true} : orbitChange(moved.dx, moved.dy, moved.wheel);
  const scope = typeof projectId === 'undefined' ? {} : {project_id: projectId};
  try {
    if (target.kind === 'scene') {
      await api('sim/mujoco/orbit', {...scope, scene_id: target.id, ...change});
      orbitShow(target);
    } else {
      await api('sims/camera', {...scope, robot_id: target.id, ...change});
      setTimeout(() => orbitShow(target), 120);         // the robot's own process draws the next picture from there
      setTimeout(() => orbitShow(target), 320);
    }
  } catch (error) {
    delete orbitState.pending[key];
    if (typeof toast === 'function' && Date.now() - (orbitState.told[key] || 0) > 5000) {       // said once, not at every step of a drag
      orbitState.told[key] = Date.now();
      toast(error.message || '这个画面现在不能转动');
    }
  } finally {
    orbitState.busy[key] = false;
    images.forEach(img => img.classList.remove('orbit-wait'));
    if (orbitState.pending[key]) orbitLater(target);
  }
}

function orbitLater(target) {
  clearTimeout(orbitState.timers[target.key]);
  orbitState.timers[target.key] = setTimeout(() => orbitSend(target), ORBIT_SEND_MS);
}

function orbitAdd(target, dx, dy, wheel, reset) {
  const now = orbitState.pending[target.key];
  orbitState.pending[target.key] = reset || (now && now.reset) ? {dx: 0, dy: 0, wheel: 0, reset: true}      // a reset is sent by itself
    : {dx: (now ? now.dx : 0) + dx, dy: (now ? now.dy : 0) + dy, wheel: (now ? now.wheel : 0) + wheel, reset: false};
  orbitLater(target);
}

function orbitOf(event) {
  const img = event.target && event.target.closest ? event.target.closest('img[data-orbit]') : null;
  return img && !img.hidden ? orbitKey(img.dataset.orbit) : null;
}

if (typeof document !== 'undefined') {
  document.addEventListener('pointerdown', event => {
    const target = event.button === 0 ? orbitOf(event) : null;
    if (!target) return;
    event.preventDefault();
    orbitState.drag = {target, x: event.clientX, y: event.clientY, pointer: event.pointerId};
    document.documentElement.classList.add('orbiting');
  });
  document.addEventListener('pointermove', event => {
    const drag = orbitState.drag;
    if (!drag || event.pointerId !== drag.pointer) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!dx && !dy) return;
    drag.x = event.clientX; drag.y = event.clientY;
    orbitAdd(drag.target, dx, dy, 0, false);
  });
  const orbitEnd = event => {
    if (!orbitState.drag || event.pointerId !== orbitState.drag.pointer) return;
    orbitState.drag = null;
    document.documentElement.classList.remove('orbiting');
  };
  document.addEventListener('pointerup', orbitEnd);
  document.addEventListener('pointercancel', orbitEnd);
  document.addEventListener('wheel', event => {
    const target = orbitOf(event);
    if (!target) return;
    event.preventDefault();
    orbitAdd(target, 0, 0, event.deltaMode === 1 ? event.deltaY * 30 : event.deltaY, false);
  }, {passive: false});
  document.addEventListener('dblclick', event => {
    const target = orbitOf(event);
    if (!target) return;
    event.preventDefault();
    if (target.kind === 'scene') delete orbitState.turned[target.key];
    orbitAdd(target, 0, 0, 0, true);
  });
  document.addEventListener('pointerover', event => {          // says how, once the mouse is over a picture that can be turned
    const img = event.target && event.target.closest ? event.target.closest('img[data-orbit]') : null;
    if (img && !img.title) img.title = ORBIT_HINT;
  });
  document.addEventListener('dragstart', event => { if (orbitOf(event)) event.preventDefault(); });
}
