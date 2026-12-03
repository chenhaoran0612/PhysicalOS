(() => {
  'use strict';

  const W = 1920;
  const H = 1080;
  const TAU = Math.PI * 2;
  const RAD = Math.PI / 180;
  const ink = '#080615';
  const clamp = value => Math.max(0, Math.min(1, value));
  const ease = value => 1 - (1 - clamp(value)) ** 3;
  const phase = value => value - Math.floor(value);
  const noise = index => phase(Math.sin(index * 327.318 + 12.61) * 14805.827);

  function fill(ctx, color) {
    ctx.fillStyle = color;
    ctx.fillRect(0, 0, W, H);
  }

  function atmosphere(ctx, x, y, radius, color) {
    const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
    gradient.addColorStop(0, color);
    gradient.addColorStop(1, 'rgba(15,9,46,0)');
    fill(ctx, gradient);
  }

  function shadeLeft(ctx, distance = 900) {
    const gradient = ctx.createLinearGradient(0, 0, distance, 0);
    gradient.addColorStop(0, '#080615e8');
    gradient.addColorStop(0.54, '#08061598');
    gradient.addColorStop(1, '#08061500');
    fill(ctx, gradient);
  }

  function line(ctx, points, color, width = 1) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
    ctx.stroke();
  }

  function oval(ctx, x, y, rx, ry, color, width = 1, from = 0, to = TAU) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, from, to);
    ctx.stroke();
  }

  const dust = Array.from({ length: 105 }, (_, index) => ({
    x: noise(index * 3) * W,
    y: noise(index * 3 + 1) * H,
    speed: 4 + noise(index * 3 + 2) * 16,
    size: 0.6 + noise(index * 5 + 1) * 1.4,
    light: 0.25 + noise(index * 5 + 3) * 0.65,
  }));

  function particles(ctx, t, strength) {
    ctx.fillStyle = '#bcb6ff';
    for (const mote of dust) {
      ctx.globalAlpha = strength * mote.light * (0.7 + 0.27 * Math.sin(t + mote.x));
      const x = (mote.x + t * mote.speed) % W;
      ctx.fillRect(x, mote.y, mote.size, mote.size);
    }
    ctx.globalAlpha = 1;
  }

  function stage(ctx, t, x, y, radius, strength) {
    const bloom = ctx.createRadialGradient(0, 0, radius * 0.07, 0, 0, radius);
    bloom.addColorStop(0, 'rgba(106,84,236,.58)');
    bloom.addColorStop(.5, 'rgba(93,63,238,.23)');
    bloom.addColorStop(1, 'rgba(71,42,168,0)');
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(1, 0.255);
    ctx.globalAlpha = strength;
    ctx.fillStyle = bloom;
    ctx.fillRect(-radius, -radius, radius * 2, radius * 2);
    oval(ctx, 0, 0, radius * .59, radius * .59, '#8e7aff85', 2);
    oval(ctx, 0, 0, radius * .85, radius * .85, '#a097ff5a', 2);
    const spin = (t * .7 + x) % TAU;
    oval(ctx, 0, 0, radius * .85, radius * .85, '#aaa3ffdb', 3.5, spin, spin + .69);
    oval(ctx, 0, 0, radius * .69, radius * .69, '#6f86ff88', 2.5, -spin, -spin + .58);
    ctx.restore();
  }

  function s04(ctx, t) {
    fill(ctx, ink);
    atmosphere(ctx, 1320, 605, 925, '#342480');
    atmosphere(ctx, 1230, 850, 900, '#351b5e');
    const floor = ctx.createLinearGradient(0, 715, 0, 1050);
    floor.addColorStop(0, '#6551dd00');
    floor.addColorStop(.65, '#6551dd53');
    floor.addColorStop(1, '#6551dd05');
    for (let index = -15; index <= 13; index += 1) {
      line(ctx, [[1280 + index * 18, 704], [1280 + index * 162, H]], floor, 1.3);
    }
    for (const depth of [.1, .23, .42, .64, .92]) {
      const y = 704 + depth * 376;
      line(ctx, [[430, y], [W, y]], floor, 1.3);
    }
    stage(ctx, t, 1245, 903, 475, .85);
    const sweep = .04 + .1 * (1 + Math.sin(t * 1.45));
    oval(ctx, 1245, 579, 309, 309, '#9587ff27', 1, -2.65, 1.22);
    oval(ctx, 1245, 579, 321, 321, '#9587ff18', 1, -2.9, 2.04);
    oval(ctx, 1245, 579, 309, 309, '#9587ffb9', 2, -.88 + sweep, -.39 + sweep);
    oval(ctx, 1245, 579, 321, 321, '#9587ff89', 2, 1.4 + sweep, 1.76 + sweep);
    line(ctx, [[932, 389], [884, 389], [844, 349], [774, 349]], '#948eff66');
    line(ctx, [[1493, 562], [1582, 562], [1660, 484], [1774, 484]], '#948eff66');
    line(ctx, [[1532, 786], [1654, 786], [1738, 870], [1797, 870]], '#948eff40');
    particles(ctx, t, .23);
    shadeLeft(ctx, 1240);
  }

  function s05(ctx, t) {
    fill(ctx, ink);
    atmosphere(ctx, 945, 760, 1280, '#342371');
    atmosphere(ctx, 1200, 910, 880, '#312166');
    const ground = ctx.createLinearGradient(0, 790, 0, H);
    ground.addColorStop(0, '#35225700');
    ground.addColorStop(.17, '#39296b54');
    ground.addColorStop(1, '#090617');
    fill(ctx, ground);
    const bus = ctx.createLinearGradient(48, 0, W - 48, 0);
    bus.addColorStop(0, '#6446cb00');
    bus.addColorStop(.46, '#9080ff96');
    bus.addColorStop(1, '#6446cb00');
    line(ctx, [[48, 842], [W - 48, 842]], bus, 1.5);
    line(ctx, [[48, 861], [139, 861], [159, 842], [1761, 842], [1781, 861], [W - 48, 861]], bus);
    for (const [index, x] of [275, 615, 960, 1305, 1645].entries()) {
      const opacity = ease((t - .18 - index * .12) / .7);
      stage(ctx, t, x, 830, 168, opacity);
      const p = phase(t / 2.4 + index * .16);
      oval(ctx, x, 830, 67 + p * 73, 17 + p * 15, `rgba(125,112,247,${(1 - p) * .31 * opacity})`);
      const glint = ctx.createLinearGradient(x - 130, 0, x + 130, 0);
      glint.addColorStop(0, '#b2a1ff00');
      glint.addColorStop(.5, `rgba(178,161,255,${opacity * .56})`);
      glint.addColorStop(1, '#b2a1ff00');
      line(ctx, [[x - 130, 842], [x + 130, 842]], glint, 1.6);
    }
    particles(ctx, t, .19);
  }

  // Simplified coastlines in longitude and latitude for the point-cloud display.
  const coasts = [
    [[-10,36],[-5,44],[5,44],[0,50],[8,56],[18,55],[22,68],[37,71],[57,69],[66,74],[89,72],[108,76],[132,71],[156,70],[170,66],[157,58],[142,54],[136,49],[129,45],[127,35],[123,38],[119,32],[120,27],[113,22],[108,22],[105,15],[109,11],[103,9],[103,1],[100,7],[98,16],[94,16],[93,22],[88,22],[84,19],[80,10],[77,8],[72,21],[66,25],[62,25],[57,26],[50,12],[44,13],[42,16],[39,23],[34,30],[35,35],[27,39],[26,43],[18,39],[15,45],[11,45],[7,43],[0,39],[-4,36]],
    [[-10,36],[-17,28],[-17,14],[-14,10],[-5,4],[6,4],[9,1],[10,-7],[14,-14],[15,-24],[19,-34],[28,-33],[34,-26],[36,-18],[41,-10],[43,0],[51,11],[45,11],[40,15],[37,23],[32,31],[19,31],[11,34],[2,36]],
    [[143,43],[145,44],[140,36],[136,34],[131,31],[130,33],[135,36],[139,40]],
    [[120,22],[123,22],[124,13],[121,7],[118,11],[120,15]],
    [[107,8],[116,7],[118,2],[114,-4],[109,-4],[108,0]],
    [[97,6],[106,-3],[106,-7],[102,-5],[96,0]],
    [[106,-6],[115,-6],[121,-9],[119,-10],[110,-8],[106,-8]],
    [[130,0],[138,-2],[146,-6],[150,-10],[141,-9],[136,-6],[129,-4]],
    [[116,-21],[119,-18],[125,-14],[131,-12],[136,-12],[138,-17],[142,-12],[146,-19],[153,-27],[151,-35],[145,-39],[139,-37],[133,-32],[128,-32],[118,-35],[113,-25]],
    [[168,-44],[173,-40],[177,-38],[174,-36],[178,-37],[174,-42],[170,-45],[167,-47]],
    [[46,-13],[50,-18],[47,-25],[44,-24],[45,-17]],
    [[80,10],[82,8],[80,6],[79,8]],
  ];

  function pointInCoast(x, y, coast) {
    let onLand = false;
    for (let i = 0, j = coast.length - 1; i < coast.length; j = i, i += 1) {
      const [xi, yi] = coast[i];
      const [xj, yj] = coast[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) onLand = !onLand;
    }
    return onLand;
  }

  function sphere(longitude, latitude) {
    const lat = latitude * RAD;
    const lon = longitude * RAD;
    const parallel = Math.cos(lat);
    return [Math.sin(lon) * parallel, Math.sin(lat), Math.cos(lon) * parallel];
  }

  const landDots = [];
  for (let lat = -48; lat < 78; lat += 1.06) {
    const step = 1.13 / Math.cos(lat * RAD);
    for (let lon = -18; lon < 177; lon += step) {
      if (coasts.some(coast => pointInCoast(lon, lat, coast))) landDots.push(sphere(lon, lat));
    }
  }

  const grid = [];
  for (let lat = -75; lat < 90; lat += 15) {
    grid.push(Array.from({ length: 73 }, (_, index) => sphere(index * 5, lat)));
  }
  for (let lon = 0; lon < 360; lon += 15) {
    grid.push(Array.from({ length: 37 }, (_, index) => sphere(lon, -90 + index * 5)));
  }

  function earthProjection(t) {
    const cx = 1320 + 15 * Math.sin(t * .24);
    const cy = 604;
    const radius = 432 + t * 4;
    const angle = (88 + t * 2.3) * RAD;
    const latitude = 25 * RAD;
    const sl = Math.sin(angle);
    const cl = Math.cos(angle);
    const sp = Math.sin(latitude);
    const cp = Math.cos(latitude);
    const roll = -.16;
    const sr = Math.sin(roll);
    const cr = Math.cos(roll);

    function project([x, y, z], altitude = 1) {
      const right = x * cl - z * sl;
      const back = z * cl + x * sl;
      const up = back * sp - y * cp;
      const scale = radius * altitude;
      return [cx + scale * (right * cr - up * sr), cy + scale * (right * sr + up * cr), y * sp + back * cp];
    }

    return {cx, cy, radius, project};
  }

  function projectGrid(ctx, project) {
    ctx.strokeStyle = '#6962bf40';
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (const route of grid) {
      let wasVisible = false;
      for (const p of route) {
        const [x, y, depth] = project(p);
        const visible = depth > .019;
        if (visible) {
          if (wasVisible) ctx.lineTo(x, y);
          else ctx.moveTo(x, y);
        }
        wasVisible = visible;
      }
    }
    ctx.stroke();
  }

  function projectLand(ctx, project) {
    const colors = ['#554e9aaa', '#7e70cec2', '#a194f0d9', '#d6cfffef'];
    const paths = colors.map(() => new Path2D());
    for (const [index, point] of landDots.entries()) {
      const [x, y, depth] = project(point);
      if (depth < .025) continue;
      const light = clamp((1.15 - (y - 311) / 875) * (0.42 + depth * .58));
      const shade = Math.floor(clamp(light * .91 + .09 * (index % 4)) * 3.99);
      const size = (1.05 + light * 1.57) * Math.max(.5, depth);
      paths[shade].rect(x, y, size, size);
    }
    for (const [index, path] of paths.entries()) {
      ctx.fillStyle = colors[index];
      ctx.fill(path);
    }
  }

  function orbitalSweep(ctx, t, cx, cy, radius) {
    const gleam = ctx.createLinearGradient(cx - radius * 1.24, 0, cx + radius * 1.15, 0);
    gleam.addColorStop(0, '#6d55f000');
    gleam.addColorStop(.22, '#9080f594');
    gleam.addColorStop(.64, '#7772ffa5');
    gleam.addColorStop(1, '#6d55f000');
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-.36);
    ctx.globalAlpha = .72 - .53 * ease((t - 1.2) / 1.1);
    oval(ctx, 0, 0, radius * 1.31, radius * .43, '#6854da43', 13);
    oval(ctx, 0, 0, radius * 1.31, radius * .43, '#a190fdc0', 2, .42, 2.74);
    oval(ctx, 0, 0, radius * 1.24, radius * .38, '#8577f1a0', 1, 2.7, 5.5);
    ctx.restore();
    ctx.save();
    ctx.globalAlpha = .4 * ease(t / .9);
    ctx.strokeStyle = gleam;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx - radius * 1.35, cy + radius * .53);
    ctx.bezierCurveTo(cx - radius * .93, cy + radius * 1.12, cx + radius * .93, cy + radius * .17, cx + radius * 1.14, cy - radius * .39);
    ctx.stroke();
    ctx.restore();
  }

  function sphereRoute(from, to, lift) {
    const a = sphere(...from);
    const b = sphere(...to);
    return Array.from({ length: 51 }, (_, index) => {
      const u = index / 50;
      const vector = a.map((component, i) => component * (1 - u) + b[i] * u);
      const length = Math.hypot(...vector);
      return [vector.map(component => component / length), 1.006 + lift * Math.sin(u * Math.PI)];
    });
  }

  const routes = [
    { path: sphereRoute([113.2,23.1], [139.5,35.5], .14), local: true },
    { path: sphereRoute([113.2,23.1], [116.4,39.9], .07), local: true },
    { path: sphereRoute([113.2,23.1], [103.8,1.2], .11), local: true },
    { path: sphereRoute([113.2,23.1], [77.2,28.7], .15), local: true },
    { path: sphereRoute([113.2,23.1], [14.5,49], .23), local: false },
    { path: sphereRoute([113.2,23.1], [36.8,-1.2], .27), local: false },
    { path: sphereRoute([113.2,23.1], [151.2,-33.9], .24), local: false },
  ];

  function routeStroke(ctx, points, color, width, disconnected) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    let wasVisible = false;
    for (const [index, [x, y, depth]] of points.entries()) {
      const visible = depth >= 0 && (!disconnected || index < 14 || index > 31);
      if (visible) {
        if (wasVisible) ctx.lineTo(x, y);
        else ctx.moveTo(x, y);
      }
      wasVisible = visible;
    }
    ctx.stroke();
  }

  function network(ctx, t, project) {
    const interrupt = ease((t - 1.2) / .65);
    ctx.save();
    ctx.lineCap = 'round';
    for (const [index, {path, local}] of routes.entries()) {
      const points = path.map(([p, altitude]) => project(p, altitude));
      const strength = local ? 1 : 1 - .72 * interrupt;
      ctx.globalAlpha = ease((t - .15 - index * .10) / .72) * strength;
      if (!local && interrupt > .6) ctx.setLineDash([8, 14]);
      routeStroke(ctx, points, local ? '#6b5efb25' : '#7864ee32', 14, !local && interrupt > .6);
      routeStroke(ctx, points, local ? '#795eff4b' : '#8e79ff47', 6, !local && interrupt > .6);
      routeStroke(ctx, points, local ? '#d4caff' : '#9a85e4bf', local ? 2.2 : 1.7, !local && interrupt > .6);
      ctx.setLineDash([]);
      const cursor = Math.min(50, Math.floor(phase(t * .54 + index * .19) * 51));
      const [x, y, depth] = points[cursor];
      if (local && depth >= 0) {
        ctx.fillStyle = '#b9aaff3d';
        ctx.beginPath();
        ctx.arc(x, y, 11, 0, TAU);
        ctx.fill();
        ctx.fillStyle = '#f4dcff';
        ctx.beginPath();
        ctx.arc(x, y, 3.1, 0, TAU);
        ctx.fill();
      }
    }
    ctx.globalAlpha = ease(t / .55);
    const [x, y] = project(sphere(113.2, 23.1));
    const p = phase(t * .73);
    oval(ctx, x, y, 7 + p * 31, 4 + p * 23, `rgba(255,204,155,${.57 * (1 - p)})`, 1.4);
    ctx.fillStyle = '#ffe3bc';
    ctx.beginPath();
    ctx.arc(x, y, 3.8, 0, TAU);
    ctx.fill();
    ctx.restore();
  }

  function s07(ctx, t) {
    fill(ctx, ink);
    atmosphere(ctx, 1425, 413, 1040, '#2d1c68');
    particles(ctx, t, .34);
    const {cx, cy, radius, project} = earthProjection(t);
    atmosphere(ctx, cx - 65, cy - 85, radius + 177, '#3f2d8c82');
    orbitalSweep(ctx, t, cx, cy, radius);
    const air = ctx.createLinearGradient(cx - radius, cy - radius, cx + radius, cy + radius);
    air.addColorStop(0, '#c5a7ffac');
    air.addColorStop(.44, '#9674ff6b');
    air.addColorStop(1, '#28234310');
    for (let layer = 0; layer < 4; layer += 1) {
      ctx.globalAlpha = 0.22 / (layer + 1);
      oval(ctx, cx, cy, radius + 3 + layer * 4, radius + 3 + layer * 4, air, 5);
    }
    ctx.globalAlpha = 1;
    const ocean = ctx.createRadialGradient(cx - radius * .39, cy - radius * .53, 2, cx, cy, radius * 1.19);
    ocean.addColorStop(0, '#473980');
    ocean.addColorStop(.43, '#262050');
    ocean.addColorStop(.77, '#151537');
    ocean.addColorStop(1, '#080a19');
    ctx.fillStyle = ocean;
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, TAU);
    ctx.fill();
    projectGrid(ctx, project);
    projectLand(ctx, project);
    oval(ctx, cx, cy, radius, radius, air, 3);
    network(ctx, t, project);
    shadeLeft(ctx, 1090);
  }

  function chamber(ctx, t, density) {
    fill(ctx, ink);
    atmosphere(ctx, 1300, 541, 1120, '#2d225e');
    atmosphere(ctx, 1780, 280, 744, '#332381ad');
    const rails = ctx.createLinearGradient(730, 0, 1778, 0);
    rails.addColorStop(0, '#7160ff00');
    rails.addColorStop(.56, '#8b73f884');
    rails.addColorStop(1, '#48358602');
    for (let index = 0; index < density; index += 1) {
      const y = 80 + index * (1000 / density);
      line(ctx, [[363, y + 210], [1040, y + 210], [1250, y], [W, y]], rails, 1.1);
      const p = phase(t * .56 + index * .23);
      const x = 1250 + p * 640;
      ctx.fillStyle = `rgba(167,156,255,${Math.sin(Math.PI * p) * .35})`;
      ctx.fillRect(x, y - .5, 35, 1.4);
    }
    shadeLeft(ctx, 1240);
    particles(ctx, t, .18);
  }

  function s09(ctx, t) {
    chamber(ctx, t, 13);
  }

  function s10(ctx, t) {
    chamber(ctx, t, 8);
    for (let index = 0; index < 3; index += 1) {
      const p = phase(t * .28 + index / 3);
      oval(ctx, 1460, 495, 255 + p * 288, 255 + p * 288, `rgba(144,119,255,${(1 - p) * .19})`, 1.5, -2.81, 1.36);
    }
  }

  function s11(ctx, t) {
    fill(ctx, ink);
    atmosphere(ctx, 932, 247, 1120, '#392582');
    atmosphere(ctx, 1490, 870, 920, '#191550');
    const p = phase(t * .25);
    const streak = ctx.createLinearGradient(0, 0, W, 0);
    streak.addColorStop(0, '#927eff00');
    streak.addColorStop(clamp(p * .82 + .09), '#9b88ff8a');
    streak.addColorStop(1, '#927eff00');
    line(ctx, [[0, 377], [W, 377]], streak, 2);
    line(ctx, [[0, 943], [W, 943]], streak, 1);
    particles(ctx, t, .15);
  }

  function runway(ctx, t, x, y) {
    const gradient = ctx.createLinearGradient(0, y, 0, H);
    gradient.addColorStop(0, '#9eb8ff38');
    gradient.addColorStop(.25, '#6e99ffc7');
    gradient.addColorStop(1, '#5a67fd11');
    const wing = ctx.createLinearGradient(0, y, 0, H);
    wing.addColorStop(0, '#a4b8ff45');
    wing.addColorStop(.31, '#344cf66c');
    wing.addColorStop(1, '#24187301');
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x - 286, H);
    ctx.lineTo(x + 343, H);
    ctx.closePath();
    ctx.fillStyle = wing;
    ctx.fill();
    for (const offset of [-1900,-1440,-1050,-746,-490,-286,-105,-28,343,570,850,1220]) {
      line(ctx, [[x, y], [x + offset, H]], gradient, 1.7);
      const p = phase(t * .47 + (offset + 1900) / 2301);
      const start = p ** 2.4;
      const end = Math.min(1, (p + .14) ** 2.4);
      const alpha = Math.sin(Math.PI * p) * .63;
      line(ctx, [[x + offset * start, y + (H - y) * start], [x + offset * end, y + (H - y) * end]], `rgba(117,162,255,${alpha})`, 3);
    }
    for (let index = 0; index < 10; index += 1) {
      const p = phase(index / 10 + t * .26);
      const depth = p ** 3;
      const track = y + (H - y) * depth;
      line(ctx, [[x - 1120 * depth, track], [x + 860 * depth, track]], `rgba(139,164,252,${Math.sin(Math.PI * p) * .22})`, 1.1);
    }
  }

  function s12(ctx, t) {
    fill(ctx, '#060718');
    const x = 1190 - 24 * ease(t / 2.6);
    const y = 670 - 14 * ease(t / 3.0);
    atmosphere(ctx, x, y, 1084, '#18285380');
    atmosphere(ctx, x, y, 451, '#3d50bc62');
    runway(ctx, t, x, y);
    const power = ease((t - .6) / 1.7);
    const peak = y - 540 * power;
    const beam = ctx.createLinearGradient(0, peak, 0, y);
    beam.addColorStop(0, '#98aaff00');
    beam.addColorStop(.28, '#809bf559');
    beam.addColorStop(.91, '#a8c8ffeb');
    beam.addColorStop(1, '#edf1ff');
    ctx.globalAlpha = power * .32;
    for (const width of [34, 22, 12]) line(ctx, [[x, peak], [x, y]], beam, width);
    ctx.globalAlpha = power * .87;
    line(ctx, [[x, peak], [x, y]], beam, 2.7);
    ctx.globalAlpha = 1;
    const flare = ctx.createLinearGradient(x - 178, 0, x + 178, 0);
    flare.addColorStop(0, '#546dde00');
    flare.addColorStop(.47, '#91b5ffad');
    flare.addColorStop(.5, '#f3efff');
    flare.addColorStop(.53, '#91b5ffad');
    flare.addColorStop(1, '#546dde00');
    line(ctx, [[x - 178, y], [x + 178, y]], flare, 2.7);
    particles(ctx, t, .22);
  }

  window.PromoFields = {s04, s05, s07, s09, s10, s11, s12};
})();
