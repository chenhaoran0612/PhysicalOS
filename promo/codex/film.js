'use strict';

(() => {
  const film = document.querySelector('#film');
  const light = document.querySelector('#light');
  const ctx = light.getContext('2d', {alpha: false});
  const {scenes, duck, duration, fps} = window.PROMO;
  const painters = {...window.PromoHardware, ...window.PromoFields};
  const clamp = x => Math.min(1, Math.max(0, x));

  const timeline = scenes.map(scene => {
    const section = film.querySelector(`[data-id="${scene.id}"]`);
    const entrances = [...section.querySelectorAll('[data-in]')].map(element => ({
      element, start: Number(element.dataset.in), span: Number(element.dataset.span ?? .72),
    }));
    const duckStage = section.querySelector('[data-duck]');
    const [sourceStart, speed] = duckStage?.dataset.duck.split(',').map(Number) ?? [];
    return {
      ...scene, section, entrances, duckStage, sourceStart, speed,
      captures: [...section.querySelectorAll('.workflow .capture')],
      feedback: section.querySelector('.feedback'),
      robotHero: section.querySelector('.robot-hero'),
    };
  });

  function fit() {
    film.style.setProperty('--fit', Math.min(window.innerWidth / 1920, window.innerHeight / 1080));
  }

  let current;
  const simulationFrames = new WeakMap();
  async function showSimulation(scene, t) {
    const image = scene.duckStage;
    const match = duck.times.findIndex(time => time >= scene.sourceStart + t * scene.speed);
    const index = match < 0 ? duck.times.length - 1 : match;
    if (simulationFrames.get(image) === index) return;
    const frame = String(index).padStart(4, '0');
    image.src = `../assets/duck/${frame}.jpg`;
    await image.decode();
    simulationFrames.set(image, index);
  }

  function paint(scene, t) {
    ctx.resetTransform();
    ctx.fillStyle = '#080615';
    ctx.fillRect(0, 0, light.width, light.height);
    ctx.setTransform(light.width / 1920, 0, 0, light.height / 1080, 0, 0);
    ctx.save();
    painters[scene.id]?.(ctx, t);
    ctx.restore();
  }

  window.seek = async value => {
    const time = Math.max(0, Math.min(Number.isFinite(value) ? value : 0, duration - 1 / fps));
    const scene = timeline.findLast(candidate => candidate.start <= time);
    const local = time - scene.start;

    if (scene !== current) {
      if (current) current.section.hidden = true;
      scene.section.hidden = false;
      current = scene;
    }
    scene.entrances.forEach(({element, start, span}) => {
      const progress = clamp((local - start) / span);
      const ease = 1 - (1 - progress) ** 3;
      element.style.opacity = ease;
      element.style.transform = progress === 1 ? 'none' : `translateY(${20 * (1 - ease)}px)`;
    });
    const currentCapture = Math.min(3, Math.floor(local / 1.97));
    scene.captures.forEach((capture, index) => {
      capture.dataset.active = String(index === currentCapture);
    });
    scene.feedback?.style.setProperty('--trail', String(91 - 1360 * ((local % 2.42) / 2.42)));
    if (scene.robotHero) {
      const focus = Math.sin(local * 3.3);
      scene.robotHero.style.setProperty('--robot-push', 1 + local * .006);
      scene.robotHero.style.setProperty('--focus-light', .65 + focus * .25);
      scene.robotHero.style.setProperty('--focus-size', 1 + focus * .12);
    }
    paint(scene, local);
    if (scene.duckStage) await showSimulation(scene, local);
  };

  async function start() {
    fit();
    window.addEventListener('resize', fit);
    await document.fonts.ready;
    await Promise.all(Array.from(document.images, image => image.decode()));
    const params = new URLSearchParams(location.search);
    await window.seek(Number(params.get('t') ?? 0));
    window.ready = true;
    if (params.has('play')) {
      const began = performance.now();
      const tick = async now => {
        await window.seek(((now - began) / 1000) % duration);
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }
  }

  start();
})();
