// The backdrop of the brand cut: drifting dust and a slowly turning sphere of linked points (the "brain"),
// in some scenes with arcs of light leaping between its points,
// painted on a canvas as a function of time only, so that any frame can be asked for and comes out the same.
(() => {
  const WIDTH = 1920, HEIGHT = 1080;
  const DUST_COUNT = 220, SPHERE_POINTS = 680, SPHERE_LINKS = 190;
  const RED = '255, 72, 64', EMBER = '255, 140, 92', WHITE = '255, 240, 236';
  const ARC_COUNT = 16, ARC_STEPS = 26, ARC_LIFT = 0.32, ARC_SPEED = 0.3;
  const SPHERES = {                                   // where the sphere stands in the scenes that show it
    hook: {x: 960, y: 540, radius: 440, strength: 0.5, leave: 0},
    gap: {x: 960, y: 540, radius: 440, strength: 0.5, enter: 0.01, leave: 0.6},
    many: {x: 960, y: 520, radius: 400, strength: 1, arcs: true, leave: 0.6},
    close: {x: 960, y: 500, radius: 540, strength: 0.4, arcs: true, leave: 0},
  };

  let seed = 20261130;
  const random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const clamp = value => Math.min(1, Math.max(0, value));
  const dust = Array.from({length: DUST_COUNT}, () => ({x: random(), y: random(), depth: 0.2 + random() * 0.8, phase: random() * 6.283, warm: random() < 0.4}));
  const sphere = Array.from({length: SPHERE_POINTS}, (_, index) => {        // evenly spread points on a unit sphere
    const y = 1 - 2 * (index + 0.5) / SPHERE_POINTS, ring = Math.sqrt(1 - y * y), turn = index * 2.399963;
    return {x: Math.cos(turn) * ring, y, z: Math.sin(turn) * ring};
  });
  const links = Array.from({length: SPHERE_LINKS}, () => {                  // each picked point is tied to its nearest neighbour
    const from = Math.floor(random() * SPHERE_POINTS);
    let nearest = -1, best = 9;
    sphere.forEach((point, index) => {
      const gap = index === from ? 9 : (point.x - sphere[from].x) ** 2 + (point.y - sphere[from].y) ** 2 + (point.z - sphere[from].z) ** 2;
      if (gap < best && gap > 0.01) { best = gap; nearest = index; }
    });
    return [from, nearest];
  });

  const arcs = Array.from({length: ARC_COUNT}, () => ({from: Math.floor(random() * SPHERE_POINTS), to: Math.floor(random() * SPHERE_POINTS), phase: random()}));

  function turned(point, place, turn, tilt, scale = 1) {
    const x = point.x * Math.cos(turn) + point.z * Math.sin(turn), z0 = point.z * Math.cos(turn) - point.x * Math.sin(turn);
    const y = point.y * Math.cos(tilt) - z0 * Math.sin(tilt), z = z0 * Math.cos(tilt) + point.y * Math.sin(tilt);
    return {x: place.x + x * place.radius * scale, y: place.y + y * place.radius * scale, z};
  }

  function paintArcs(ctx, t, place, strength) {
    const turn = t * 0.2, tilt = 0.36;
    for (const arc of arcs) {
      const a = sphere[arc.from], b = sphere[arc.to];
      const along = part => {                       // a point between the two ends, pushed back onto the sphere and lifted in the middle
        const x = a.x + (b.x - a.x) * part, y = a.y + (b.y - a.y) * part, z = a.z + (b.z - a.z) * part;
        const length = Math.hypot(x, y, z) || 1;
        return turned({x: x / length, y: y / length, z: z / length}, place, turn, tilt, 1 + ARC_LIFT * Math.sin(Math.PI * part));
      };
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = `rgba(${EMBER}, ${0.7 * strength})`;
      ctx.beginPath();
      for (let step = 0; step <= ARC_STEPS; step += 1) {
        const point = along(step / ARC_STEPS);
        if (step) ctx.lineTo(point.x, point.y); else ctx.moveTo(point.x, point.y);
      }
      ctx.stroke();
      const head = along((t * ARC_SPEED + arc.phase) % 1);
      const flare = ctx.createRadialGradient(head.x, head.y, 0, head.x, head.y, 16);
      flare.addColorStop(0, `rgba(${WHITE}, ${strength})`);
      flare.addColorStop(1, `rgba(${RED}, 0)`);
      ctx.fillStyle = flare;
      ctx.fillRect(head.x - 16, head.y - 16, 32, 32);
    }
  }

  function paintDust(ctx, t) {
    for (const mote of dust) {
      const x = ((mote.x * WIDTH + t * 12 * mote.depth) % WIDTH + WIDTH) % WIDTH;
      const y = ((mote.y * HEIGHT - t * 7 * mote.depth) % HEIGHT + HEIGHT) % HEIGHT;
      const glow = (0.12 + 0.42 * mote.depth) * (0.6 + 0.4 * Math.sin(t * 1.1 + mote.phase));
      ctx.fillStyle = `rgba(${mote.warm ? EMBER : WHITE}, ${glow})`;
      ctx.beginPath();
      ctx.arc(x, y, 0.5 + 1.7 * mote.depth, 0, 6.283);
      ctx.fill();
    }
  }

  function paintSphere(ctx, t, place, strength) {
    const turn = t * 0.2, tilt = 0.36;
    const halo = ctx.createRadialGradient(place.x, place.y, place.radius * 0.1, place.x, place.y, place.radius * 1.35);
    halo.addColorStop(0, `rgba(${RED}, ${0.26 * strength})`);
    halo.addColorStop(1, `rgba(${RED}, 0)`);
    ctx.fillStyle = halo;
    ctx.fillRect(place.x - place.radius * 1.4, place.y - place.radius * 1.4, place.radius * 2.8, place.radius * 2.8);
    const seen = sphere.map(point => turned(point, place, turn, tilt));
    ctx.lineWidth = 1.1;
    for (const [from, to] of links) {
      const a = seen[from], b = seen[to];
      ctx.strokeStyle = `rgba(${EMBER}, ${strength * (0.08 + 0.3 * clamp((a.z + b.z) / 2 + 0.5))})`;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    }
    seen.forEach((point, index) => {
      const near = clamp(point.z * 0.5 + 0.5), pulse = 0.72 + 0.28 * Math.sin(t * 1.8 + index);
      ctx.fillStyle = `rgba(${index % 7 ? RED : WHITE}, ${strength * (0.1 + 0.8 * near) * pulse})`;
      ctx.beginPath();
      ctx.arc(point.x, point.y, 0.8 + 2.2 * near, 0, 6.283);
      ctx.fill();
    });
  }

  function setup() {
    const ctx = document.querySelector('#fx').getContext('2d');
    window.PAINT.push(t => {
      ctx.clearRect(0, 0, WIDTH, HEIGHT);
      paintDust(ctx, t);
      for (const scene of window.PROMO.scenes) {
        const local = t - scene.start, place = SPHERES[scene.id];
        if (!place || local < 0 || local >= scene.duration) continue;
        const strength = place.strength * clamp(local / (place.enter || 1.5)) * (place.leave ? clamp((scene.duration - local) / place.leave) : 1);
        paintSphere(ctx, t, place, strength);
        if (place.arcs) paintArcs(ctx, t, place, strength);
      }
    });
  }

  window.addEventListener('DOMContentLoaded', setup);
})();
