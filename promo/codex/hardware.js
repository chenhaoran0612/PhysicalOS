'use strict';

window.PromoHardware = (() => {
  const W = 1920, H = 1080;
  const clamp = x => Math.min(1, Math.max(0, x));
  const ease = x => 1 - (1 - clamp(x)) ** 3;
  const mix = (a, b, k) => a + (b - a) * k;
  const ink = '#060511';

  function generator(seed) {
    return () => {
      seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
      return seed / 2 ** 32;
    };
  }

  function bloom(ctx, x, y, r, color) {
    const grad = ctx.createRadialGradient(x, y, 0, x, y, r);
    grad.addColorStop(0, color);
    grad.addColorStop(1, '#6948ef00');
    ctx.fillStyle = grad;
    ctx.fillRect(Math.max(x-r, 0), Math.max(y-r, 0), Math.min(W, x+r)-Math.max(x-r, 0), Math.min(H, y+r)-Math.max(y-r, 0));
  }

  function atmosphere(ctx, violetX, violetY, color) {
    ctx.fillStyle = ink;
    ctx.fillRect(0, 0, W, H);
    bloom(ctx, violetX, violetY, 1250, color);
    bloom(ctx, 260, 90, 940, '#28175538');
  }

  function camera(cx, cy, yaw, tilt, distance, scale) {
    const c = Math.cos(yaw), s = Math.sin(yaw);
    return ([u, v, z = 0]) => {
      const x = c * u - s * v;
      const y = s * u + c * v;
      const p = scale * distance / Math.max(310, distance - y);
      return [cx + x * p, cy + (y * tilt - z) * p];
    };
  }

  function polygon(ctx, points, fill, stroke, width = 1) {
    ctx.beginPath();
    points.forEach(([x, y], i) => i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y));
    if (fill) {
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
    }
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.lineWidth = width;
      ctx.stroke();
    }
  }

  function rect(image, u, v, w, h, z = 0) {
    return [[u,v,z], [u+w,v,z], [u+w,v+h,z], [u,v+h,z]].map(image);
  }

  function box(ctx, image, u, v, w, h, depth, top, palette) {
    const lo = rect(image, u, v, w, h, depth);
    const hi = rect(image, u, v, w, h, top);
    polygon(ctx, [lo[1], lo[2], hi[2], hi[1]], palette.right, palette.seam);
    polygon(ctx, [lo[2], lo[3], hi[3], hi[2]], palette.front, palette.seam);
    polygon(ctx, [...hi, hi[0]], palette.top, palette.edge);
    return hi;
  }

  const boardMetal = {top: '#120e26', front: '#2c2055', right: '#090614', edge: '#594d8b', seam: '#5a4b8866'};
  const passives = [
    {top: '#34304a', front: '#19132d', right: '#090816', edge: '#5a4f80', seam: '#130e2a'},
    {top: '#797193', front: '#342952', right: '#302748', edge: '#c1a7e870', seam: '#251936'},
    {top: '#2b2940', front: '#130f25', right: '#140f26', edge: '#765d6e', seam: '#171228'},
  ];

  const random = generator(201);
  const sparkles = Array.from({length: 136}, () => [random() * W, random() * H, random(), random() * 20]);
  const traces = Array.from({length: 121}, (_, i) => {
    const direction = i % 4;
    const base = (Math.floor(i/4)-15) * 25 + (random() - .5) * 14;
    const start = 86 + random() * 300;
    const bend = start + 40 + random()*290;
    const fork = (random() - .5) * 214;
    const finish = bend + 206 + random()*720;
    const local = [[base, start], [base, bend], [base+fork, bend+Math.abs(fork)], [base+fork, finish]];
    const points = local.map(([x, y]) => [[x,y],[-y,x],[-x,-y],[y,-x]][direction]);
    const lengths = points.slice(1).map(([x,y], k) => Math.hypot(x-points[k][0], y-points[k][1]));
    return {points, lengths, finish: lengths.reduce((a,b) => a+b), phase: random(), tone: random()};
  });
  const details = Array.from({length: 210}, () => {
    const u = (random()-.5)*2600, v = (random()-.44)*2120;
    return {u, v, w: 9+random()*29, h: 7+random()*20, palette: passives[Math.floor(random()*3)]};
  }).filter(({u,v}) => Math.abs(u) > 280 || Math.abs(v) > 245);

  function motes(ctx, t, strength) {
    for (const [x,y,s,phase] of sparkles) {
      const opacity = (0.43 + 0.36 * Math.sin(t * (1.2 + s) + phase)) * strength * s;
      ctx.fillStyle = `rgba(193,181,255,${opacity})`;
      ctx.fillRect(x + Math.sin(phase + t * .45) * 19, y - (t * (8+s*8)) % 1080, s * 2.2 + .8, s * 2.2 + .8);
    }
  }

  function sampleTrace(trace, distance) {
    for (let i = 0; i < trace.lengths.length; i++) {
      const length = trace.lengths[i];
      if (distance <= length) {
        const p = trace.points[i], q = trace.points[i+1];
        return [mix(p[0],q[0],distance/length), mix(p[1],q[1],distance/length)];
      }
      distance -= length;
    }
    return trace.points.at(-1);
  }

  function circuitry(ctx, image, t, factor = 1) {
    ctx.save();
    ctx.globalAlpha = factor;
    for (const [i, trace] of traces.entries()) {
      const points = trace.points.map(image);
      polygon(ctx, points, null, i % 3 === 0 ? '#9a7ddc5a' : '#6f58b64b', i % 7 === 0 ? 2.4 : 1.35);
      const [x,y] = points.at(-1);
      if (x > 0 && x < W && y > 0 && y < H) {
        ctx.fillStyle = '#b29bee70';
        ctx.fillRect(x-2, y-2, 4, 4);
      }
      if (i % 2) continue;
      const position = ((t * (.44 + trace.tone*.2) + trace.phase) % 1) * trace.finish;
      const tail = Math.max(position - (46+trace.tone*146), 0);
      const lit = Array.from({length: 6}, (_, n) => image(sampleTrace(trace, mix(tail, position, n/5))));
      const pulse = trace.tone > .87 ? '#f9b18d' : '#a08aff';
      polygon(ctx, lit, null, pulse+'20', 10);
      polygon(ctx, lit.slice(1), null, pulse+'5c', 4.4);
      polygon(ctx, lit.slice(2), null, pulse, 1.7);
      const [lx,ly] = lit.at(-1);
      ctx.fillStyle = '#f3e9ff';
      ctx.fillRect(lx-1.15,ly-1.15,2.3,2.3);
    }
    ctx.restore();
  }

  function packagePins(ctx, image, u, v, w, h, z, spread, count) {
    for (let i = 0; i < count; i++) {
      const x = u + (i+1)*w/(count+1), y = v + (i+1)*h/(count+1);
      const color = i%4 ? '#8675b3' : '#dac1ea';
      polygon(ctx, [[x,v-spread,0],[x,v-5,2],[x,v+4,z]].map(image), null, color, 2);
      polygon(ctx, [[x,v+h+spread,0],[x,v+h+5,2],[x,v+h-4,z]].map(image), null, color, 2);
      polygon(ctx, [[u-spread,y,0],[u-5,y,2],[u+4,y,z]].map(image), null, color, 2);
      polygon(ctx, [[u+w+spread,y,0],[u+w+5,y,2],[u+w-4,y,z]].map(image), null, color, 2);
    }
  }

  function chip(ctx, image, u, v, w, h, z, light) {
    packagePins(ctx, image, u, v, w, h, z, 38, 19);
    box(ctx, image, u, v, w, h, 2, z, boardMetal);
    box(ctx, image, u+16, v+16, w-32, h-32, z, z+9, {
      top:'#413a59', front:'#766198', right:'#252039', edge:'#baacd1',
    });
    const nx = u+w*.22, ny = v+h*.21, side = w*.56, deep = h*.58;
    const [a, , b] = rect(image, nx, ny, side, deep, z+23);
    const metal = ctx.createLinearGradient(a[0], a[1]-50, b[0]+30,b[1]);
    metal.addColorStop(0,'#494063');
    metal.addColorStop(.27,'#9a8db7');
    metal.addColorStop(.48,'#4b4066');
    metal.addColorStop(.79,'#302540');
    metal.addColorStop(1,'#8e6db2');
    box(ctx, image, nx, ny, side, deep, z+9, z+23, {
      top:metal, front:'#7a6198', right:'#413153', edge:'#dcc7ee',
    });
    const inset = Math.min(w,h)*.29;
    const insetCorners = rect(image,u+inset,v+inset,w-inset*2,h-inset*2,z+23.5);
    polygon(ctx,[...insetCorners, insetCorners[0]], null, '#f0d8ff75', 1.25);
    for(let i=1; i<8; i++) {
      const x = nx+side*i/8;
      polygon(ctx, [[x,ny+5,z+24],[x,ny+deep-5,z+24]].map(image),null,'#c4a3e533',.8);
    }
    const [cx,cy] = image([u+w*.51,v+h*.48,z+27]);
    bloom(ctx, cx, cy, 120 + w*.36, `rgba(167,121,255,${light})`);
  }

  function vignette(ctx, centerX, centerY, strength) {
    const shade = ctx.createRadialGradient(centerX,centerY,230,centerX,centerY,1190);
    shade.addColorStop(0,'#07051400');
    shade.addColorStop(1,`rgba(6,4,15,${strength})`);
    ctx.fillStyle = shade;
    ctx.fillRect(0,0,W,H);
  }

  function s01(ctx, t) {
    atmosphere(ctx, 1360, 350, '#4c24a392');
    const project = camera(1160+t*11, 640+t*11, -.31+t*.024, .42, 1490, 1.08+t*.069);
    bloom(ctx,1200,518,1390,'#27194f82');
    circuitry(ctx, project, t, .96);
    for (const {u,v,w,h,palette} of details) {
      const [x,y] = project([u,v,0]);
      if (x < -100 || x > W+90 || y < -80 || y > H+90) continue;
      box(ctx, project, u, v, w, h, 1, 5 + w*.22, palette);
    }
    chip(ctx,project,-245,-168,490,335,17,.24);
    bloom(ctx,1260,480,610,'#7b40ff50');
    bloom(ctx,1535,245,385,'#c2a0fb46');
    bloom(ctx,1275,440,200,'#9657ff4a');
    vignette(ctx,1160,435,.95);
    const shadow = ctx.createLinearGradient(0, 0, 0, H);
    shadow.addColorStop(0,'#0e082754'); shadow.addColorStop(.38,'#0f0b2172');
    shadow.addColorStop(.62,'#0a071e63'); shadow.addColorStop(1,'#070511d8');
    ctx.fillStyle = shadow;
    ctx.fillRect(0,0,W,H);
    motes(ctx,t,.47);
  }

  function s02(ctx, t) {
    atmosphere(ctx, 960, 385, '#432985a9');
    const x = 960, y = 376;
    const short = 172 + ease(t/1.2)*19;
    const brightness = 1 - .31*ease(t/1.06);
    bloom(ctx, x, y+236, 294, '#6c49e850');
    const image = camera(x,y+249,.01,.23,800,.77);
    ctx.save();
    ctx.globalAlpha = .47;
    for (let i=-6; i<=6; i++) {
      polygon(ctx, [[i*51,-210], [i*115,500]].map(image),null,'#6e60e68e',1.4);
    }
    ctx.restore();
    const bevel = 26;
    const frame = [[x-short+bevel,y-short], [x+short,y-short], [x+short,y+short-bevel], [x+short-bevel,y+short], [x-short,y+short], [x-short,y-short+bevel], [x-short+bevel,y-short]];
    const ghost = frame.map(([u,v]) => [u+15,v+13]);
    polygon(ctx,ghost,null,'#6e48eb9b',2.2);
    polygon(ctx,frame,'#170f32d6','#7355d4',2);
    ctx.save();
    ctx.globalAlpha = brightness;
    for (const [width,color] of [[38,'#784bff10'],[19,'#825bff40'],[8,'#aa80ff92'],[3,'#dbc7ff']]) {
      polygon(ctx,frame,null,color,width);
    }
    ctx.restore();
    const inner = camera(x,y+13,-.24+t*.046,.55,1350,.55+ease(t/2)*.07);
    chip(ctx,inner,-128,-99,256,198,23,.26);
    motes(ctx,t,.58);
    bloom(ctx,x-short+20,y-short+11,115,'#dcc2ff78');
    vignette(ctx,x,y+130,.8);
  }

  function s06(ctx, t) {
    atmosphere(ctx, 1390, 535, '#4d209bba');
    const image = camera(1278+t*5,623-t*5,-.39+.036*t,.53,1810,1.04+t*.018);
    bloom(ctx,1370,573,1180,'#2c1a693f');
    circuitry(ctx,image,t+1,.67);
    for (const {u,v,w,h,palette} of details) {
      if (Math.abs(u) < 625 && Math.abs(v) < 460) continue;
      const [x,y] = image([u,v,0]);
      if (x > 700 && x < W+60 && y > -40 && y < H+45) box(ctx,image,u,v,w,h,0,6,palette);
    }
    const landing = ease(t / 1.23);
    const float = Math.sin(t*1.3)*5;
    chip(ctx,image,-465,94,226,184,17+landing*16-float,.22);
    chip(ctx,image,-213,-127,463,373,31+landing*23+float,.44);
    chip(ctx,image,268,-246,277,228,13+landing*19-float,.31);
    bloom(ctx,1350,495,570,'#7c2dff31');
    motes(ctx,t,.56);
    vignette(ctx, 1320, 515, .91);
  }

  function s08(ctx, t) {
    atmosphere(ctx, 1430, 550, '#612fca9c');
    const image = camera(1290+t*6,613-t*3,-.42+t*.023,.53,1570,1.13);
    circuitry(ctx,image,t+2,.45);
    const substrate = {top:'#19142d',front:'#3a2b62',right:'#292141',edge:'#ad89ed',seam:'#9169cf6b'};
    box(ctx,image,-360,-284,720,568,0,13,substrate);
    box(ctx,image,-347,-272,694,544,14,32,substrate);
    const tiles = [
      {u:-324,v:-247,w:232,h:154,delay:.19,hue:0},
      {u:-78,v:-247,w:184,h:154,delay:.39,hue:1},
      {u:120,v:-247,w:202,h:154,delay:.52,hue:0},
      {u:-324,v:-78,w:232,h:174,delay:.32,hue:1},
      {u:-78,v:-78,w:184,h:174,delay:.61,hue:2},
      {u:120,v:-78,w:202,h:174,delay:.74,hue:1},
      {u:-324,v:111,w:232,h:138,delay:.43,hue:0},
      {u:-78,v:111,w:184,h:138,delay:.59,hue:0},
      {u:120,v:111,w:202,h:138,delay:.92,hue:2}
    ];
    for (const {u,v,w,h,delay,hue} of tiles) {
      const raised = (1-ease((t-delay)/2.1)) * (76 + hue*48) + (hue === 2 ? 10 : 0);
      const z = 36+raised;
      const [a,,b] = rect(image,u,v,w,h,z+16);
      const metal = ctx.createLinearGradient(a[0],a[1],b[0],b[1]+34);
      metal.addColorStop(0,hue===2 ? '#6e5b95' : '#514566');
      metal.addColorStop(.63,hue===2 ? '#383051' : '#252033');
      metal.addColorStop(1,'#19172e');
      box(ctx,image,u,v,w,h,z,z+16,{
        top:metal, front:'#56417a', right:'#332449', edge:'#ac9bc6', seam:'#9173bd74'
      });
      const step = hue===2 ? 10 : 19;
      for(let j=15; j<h-9; j+=step) {
        polygon(ctx, [[u+11,v+j,z+17],[u+w-11,v+j,z+17]].map(image),null,'#d9c7ff24',.9);
      }
      const pulse = Math.max(0, Math.sin(3.1*t-delay*9)) ** 4;
      const edge = [[u+3,v+h-3,z+16],[u+w-4,v+h-3,z+16]].map(image);
      polygon(ctx,edge,null,`rgba(144,107,255,${pulse*.24})`,12);
      polygon(ctx,edge,null,`rgba(213,174,255,${.25+pulse*.7})`,2.2);
    }
    bloom(ctx,1285,606,475,'#b365ff2e');
    bloom(ctx,1590,343,540,'#8054f63e');
    motes(ctx,t,.38);
    vignette(ctx, 1310, 520, .85);
  }

  return {s01, s02, s06, s08};
})();
