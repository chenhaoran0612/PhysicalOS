// The whole film is a function of time: every animation is created paused and `seek(t)` sets them all,
// so a renderer can ask for any frame and get the same picture every time.
//
// Markup:
//   <section class="scene" data-id="open">          start and length come from data.js
//   data-at="1.2"          seconds after the scene starts at which the element comes in
//   data-a="rise|fade|left|right|scale|pop"         how it comes in (default rise)
//   data-d="0.8"           how long coming in takes
//   data-out="9"           seconds after the scene starts at which it leaves (optional)
//   data-kb="1,0,0|1.3,-8,-6"                       scale,x%,y% at the start | at the end, over data-kb-at .. data-kb-to
//   data-draw              an SVG shape that draws its stroke between data-at and data-at + data-d
//   data-grow="x|y"        a bar that grows along one axis
//   data-count="0,3.14,2"  a number that runs from the first value to the second (third: decimals) between data-at and + data-d
//   data-loop="translateX(-100%)|translateX(100%)"  repeats for the whole film, one pass every data-period seconds
// window.PAINT is a list of functions called with the time on every seek (a canvas backdrop, a clock).
const EASE_OUT = 'cubic-bezier(.16,1,.3,1)';
const EASE_BOTH = 'cubic-bezier(.45,0,.2,1)';
const LEAVE = 0.45;
const SCENE_FADE = 0.5;
const ENTER = {
  rise: 'translateY(46px)', fade: 'none', left: 'translateX(-70px)', right: 'translateX(70px)',
  scale: 'scale(.94)', pop: 'scale(.55)', drop: 'translateY(-40px)',
};
const animations = [];
const counters = [];
window.PAINT = window.PAINT || [];
const number = (value, fallback) => (value === undefined || value === '' ? fallback : Number(value));

function add(element, keyframes, startAt, length, easing = 'linear') {
  const animation = element.animate(keyframes, {delay: startAt * 1000, duration: Math.max(length, 0.001) * 1000, fill: 'both', easing});
  animation.pause();
  animations.push(animation);
}

function enterAndLeave(element, sceneStart) {
  const at = number(element.dataset.at, 0), coming = number(element.dataset.d, 0.9);
  const out = element.dataset.out === undefined ? null : Number(element.dataset.out);
  const from = ENTER[element.dataset.a || 'rise'];
  const total = out === null ? coming : out + LEAVE - at;
  const frames = [{opacity: 0, transform: from, easing: EASE_OUT}, {opacity: 1, transform: 'none', offset: coming / total}];
  if (out !== null) frames.push({opacity: 1, transform: 'none', offset: (out - at) / total, easing: 'ease-in'}, {opacity: 0, transform: 'none'});
  add(element, frames, sceneStart + at, total);
}

function kenBurns(element, sceneStart) {
  const pose = text => { const [s, x, y] = text.split(',').map(Number); return `translate(${x}%, ${y}%) scale(${s})`; };
  const [from, to] = element.dataset.kb.split('|');
  const at = number(element.dataset.kbAt, 0), until = number(element.dataset.kbTo, at + 6);
  add(element, [{transform: pose(from)}, {transform: pose(to)}], sceneStart + at, until - at, EASE_BOTH);
}

function draw(element, sceneStart) {
  const length = element.getTotalLength();
  element.style.strokeDasharray = length;
  add(element, [{strokeDashoffset: length}, {strokeDashoffset: 0}], sceneStart + number(element.dataset.at, 0), number(element.dataset.d, 1.2), EASE_BOTH);
}

function grow(element, sceneStart) {
  const axis = element.dataset.grow === 'y' ? 'scaleY' : 'scaleX';
  add(element, [{transform: `${axis}(0)`}, {transform: `${axis}(1)`}], sceneStart + number(element.dataset.at, 0), number(element.dataset.d, 1.2), EASE_BOTH);
}

function count(element, sceneStart) {
  const [from, to, decimals] = element.dataset.count.split(',').map(Number);
  counters.push({element, from, to, decimals: decimals || 0, at: sceneStart + number(element.dataset.at, 0), length: number(element.dataset.d, 1.6)});
}

function showCounters(t) {
  for (const counter of counters) {
    const part = Math.min(1, Math.max(0, (t - counter.at) / counter.length));
    const text = (counter.from + (counter.to - counter.from) * (1 - (1 - part) ** 3)).toFixed(counter.decimals);
    if (counter.element.textContent !== text) counter.element.textContent = text;
  }
}

function loop(element) {
  const [from, to] = element.dataset.loop.split('|');
  const animation = element.animate([{transform: from}, {transform: to}], {duration: number(element.dataset.period, 3) * 1000, delay: -number(element.dataset.phase, 0) * 1000, iterations: Infinity, easing: 'linear'});
  animation.pause();
  animations.push(animation);
}

function buildScene(section, scene) {
  const edge = SCENE_FADE / scene.duration;
  const first = scene.start === 0, last = scene.start + scene.duration >= window.PROMO.duration;
  add(section, [{opacity: first ? 1 : 0}, {opacity: 1, offset: edge}, {opacity: 1, offset: 1 - edge}, {opacity: last ? 1 : 0}], scene.start, scene.duration);
  section.querySelectorAll('[data-draw]').forEach(el => draw(el, scene.start));
  section.querySelectorAll('[data-grow]').forEach(el => grow(el, scene.start));
  section.querySelectorAll('[data-kb]').forEach(el => kenBurns(el, scene.start));
  section.querySelectorAll('[data-count]').forEach(el => count(el, scene.start));
  section.querySelectorAll('[data-at]:not([data-draw]):not([data-grow])').forEach(el => enterAndLeave(el, scene.start));
}

// The live stage of the simulated run: the frames were taken from the running app with their times.
const duck = {image: null, scene: null, shown: -1};
async function showDuck(t) {
  if (!duck.image || !duck.scene) return;
  const from = Number(duck.image.dataset.liveFrom), speed = Number(duck.image.dataset.liveSpeed), skip = Number(duck.image.dataset.liveSkip);
  const wanted = skip + Math.max(0, t - duck.scene.start - from) * speed;
  const times = window.PROMO.duck.times;
  let index = times.findIndex(time => time >= wanted);
  if (index < 0) index = times.length - 1;
  if (index === duck.shown) return;
  duck.shown = index;
  duck.image.src = `../assets/duck/${String(index).padStart(4, '0')}.jpg`;
  await duck.image.decode().catch(() => {});
}

function showSubtitle(t) {
  const box = document.querySelector('#subtitle');
  let text = '';
  for (const scene of window.PROMO.scenes) {
    const line = scene.subtitles.find(s => t >= s.from && t < s.to + 0.25);
    if (line) text = line.text;
  }
  if (box.textContent !== text) box.textContent = text;
  box.style.opacity = text ? 1 : 0;
}

async function seek(t) {
  for (const animation of animations) animation.currentTime = t * 1000;
  showSubtitle(t);
  showCounters(t);
  for (const paint of window.PAINT) paint(t);
  document.querySelector('#progress i').style.transform = `scaleX(${Math.min(1, t / window.PROMO.duration)})`;
  await showDuck(t);
}

async function build() {
  const byId = Object.fromEntries(window.PROMO.scenes.map(s => [s.id, s]));
  document.querySelectorAll('.scene').forEach(section => buildScene(section, byId[section.dataset.id]));
  document.querySelectorAll('[data-drift]').forEach((el, i) => {
    const [x, y] = el.dataset.drift.split(',');
    add(el, [{transform: 'translate(0,0)'}, {transform: `translate(${x}, ${y})`}, {transform: 'translate(0,0)'}], 0, window.PROMO.duration, 'ease-in-out');
  });
  document.querySelectorAll('[data-loop]').forEach(loop);
  duck.image = document.querySelector('[data-live-from]');
  duck.scene = duck.image && byId[duck.image.closest('.scene').dataset.id];
  await document.fonts.ready;
  await Promise.all([...document.images].map(img => img.decode().catch(() => {})));
  await seek(0);
  window.ready = true;
}

window.seek = seek;
window.addEventListener('DOMContentLoaded', () => {
  build().then(() => {
    const at = new URLSearchParams(location.search).get('t');     // ?t=42 shows one moment; ?play runs in real time
    if (at !== null) return seek(Number(at));
    if (!location.search.includes('play')) return null;
    const began = performance.now();
    const tick = () => seek(((performance.now() - began) / 1000) % window.PROMO.duration).then(() => requestAnimationFrame(tick));
    return tick();
  });
});
