'use strict';
// The 30-second cut: each scene shows frames of one or two Seedance clips (extracted to
// out/q30/clips/<clip>/0001.jpg … at 30 fps), panels that rise in at data-in seconds, and a
// bilingual subtitle while the voice speaks. window.seek(t) sets one moment; render.cjs drives it.
(() => {
  const FPS = 30;
  const CLIP_ROOT = '../out/q30/clips/';
  // scene -> [clip, seconds into the clip where the scene starts, from (seconds into the scene)]
  const PLATES = {
    open: [['board', 1.8, 0]],
    brain: [['module', 0.1, 0]],
    bodies: [['fleet5', 0, 0]],
    offline: [['night', 0.1, 0]],
    infer: [['press', 0.1, 0]],
    method: [['engineer', 0.3, 0], ['clean', 0.4, 2.45]],
    close: [],
  };
  // English lines from the copy deck, one per Chinese subtitle line in the deck
  const ENGLISH = {
    open: ['Put robots to real work.'],
    brain: ['An edge AI brain for physical AI, developed in-house by NeuxMind.'],
    bodies: ['One brain adapts to quadrupeds, humanoids, robotic arms, mobile and cleaning robots.'],
    offline: ['When the network is down, eligible tasks already dispatched can still continue at the edge.'],
    infer: ['Multiple edge models work together for faster inference and lighter deployment.'],
    method: ['Train digitally.', 'Work physically.', 'Keep evolving.'],
    close: ['An AI brain connecting the digital and physical worlds.'],
  };
  const SPLIT_LINES = {method: true};      // the deck gives this voice line as three subtitles

  const film = document.querySelector('#film');
  const plate = document.querySelector('#plate');
  const zh = document.querySelector('#subtitle .zh');
  const en = document.querySelector('#subtitle .en');
  const clamp = x => Math.min(1, Math.max(0, x));
  const {scenes, duration} = window.PROMO;
  const lines = new Map(scenes.map(scene => [scene.id, captions(scene)]));
  const sections = new Map(scenes.map(scene => [scene.id, film.querySelector(`[data-id="${scene.id}"]`)]));

  function captions(scene) {
    const subs = scene.subtitles;
    if (!subs.length) return [];
    if (SPLIT_LINES[scene.id]) return subs.map((s, i) => ({from: s.from, to: s.to + 0.25, zh: s.text, en: ENGLISH[scene.id][i]}));
    return [{from: subs[0].from, to: subs[subs.length - 1].to + 0.3, zh: subs.map(s => s.text).join('，').replace(/，，/g, '，'),
             en: ENGLISH[scene.id][0]}];
  }

  let shown = null;
  async function showPlate(scene, local) {
    const list = PLATES[scene.id];
    const pick = list.filter(p => p[2] <= local).pop();
    if (!pick) { plate.hidden = true; shown = null; return; }
    const [clip, offset, from] = pick;
    const frame = Math.max(1, Math.round((offset + local - from) * FPS) + 1);
    const src = `${CLIP_ROOT}${clip}/${String(frame).padStart(4, '0')}.jpg`;
    plate.hidden = false;
    if (src === shown) return;
    shown = src;
    plate.src = src;
    await plate.decode().catch(() => { plate.hidden = true; });
  }

  let current = null;
  window.seek = async t => {
    const time = Math.max(0, Math.min(t, duration - 1 / FPS));
    const scene = scenes.filter(s => s.start <= time + 1e-6).pop();
    const local = time - scene.start;
    if (scene !== current) {
      if (current) sections.get(current.id).hidden = true;
      sections.get(scene.id).hidden = false;
      current = scene;
    }
    film.dataset.scene = scene.id;
    for (const el of sections.get(scene.id).querySelectorAll('[data-in]')) {
      const p = clamp((local - Number(el.dataset.in)) / Number(el.dataset.span || 0.6));
      const e = 1 - (1 - p) ** 3;
      el.style.opacity = e;
      el.style.transform = p >= 1 ? 'none' : `translateY(${24 * (1 - e)}px)`;
    }
    const line = lines.get(scene.id).find(l => time >= l.from && time < l.to);
    zh.textContent = line ? line.zh : '';
    en.textContent = line ? line.en : '';
    await showPlate(scene, local);
  };

  (async () => {
    await document.fonts.ready;
    await Promise.all([...document.images].filter(i => i.src).map(i => i.decode().catch(() => {})));
    await window.seek(Number(new URLSearchParams(location.search).get('t') || 0));
    window.ready = true;
  })();
})();
