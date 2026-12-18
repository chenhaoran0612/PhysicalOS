import { Vector3 } from 'three';
import { createWorld } from './world.js';
import { markerPreference, saveMarkers, setupDisplay } from './display.js';
const $ = (q) => document.querySelector(q);
const each = (q, fn) => document.querySelectorAll(q).forEach(fn);
import { startFeed, panel } from './feed.js';
let data,
  site,
  frames,
  reading = { status: 'waiting' };
const groupColors = { marks: '#135ac6', objects: '#017f71', scans: '#b35711' };
const wanted = {
  O: 29,
  P1: 3,
  P2: 3,
  P3: 16,
  P4: 16,
  A01: 3,
  A02: 3,
  A03: 16,
  A04: 16,
  A06: 16,
  S1: 3,
  S2: 52,
};
const initial = (tags = markerPreference()) => ({
  mode: 'scene',
  view: 'main',
  tab: 'marks',
  selection: site.marks[0],
  actor: reading.actor,
  preview: null,
  follow: false,
  tags,
  frame: 29,
  layers: { solid: true, grid: false, laser: false, video: false, path: false },
});
let s, world;
function button(parent, label, fn) {
  const b = document.createElement('button');
  b.textContent = label;
  b.onclick = fn;
  parent.append(b);
  return b;
}
function active(b, v) {
  b.classList.toggle('active', v);
  b.setAttribute('aria-pressed', String(v));
}
function row(id, tag, text) {
  const b = document.createElement(tag);
  b.textContent = text;
  $(id).append(b);
  return b;
}
function choose(item) {
  const scans = s.tab === 'scans';
  sync(
    {
      ...s,
      selection: item,
      follow: false,
      frame: wanted[item.id],
      layers: { ...s.layers, laser: scans || s.layers.laser },
    },
    s.view === 'close' || s.mode === 'match',
  );
}
function list() {
  const entries = site[s.tab];
  $('#list').replaceChildren();
  $('#labels').replaceChildren();
  entries.forEach((item, i) => {
    const b = button($('#list'), '', () => choose(item));
    const badge = document.createElement('b');
    badge.textContent = item.id;
    b.append(badge, item.name);
    const right = document.createElement('span');
    right.textContent = item.z.toFixed(2) + ' / ' + item.x.toFixed(2);
    b.append(right);
    const pin = button($('#labels'), item.id, () => choose(item));
    pin.hidden = !s.tags || s.mode === 'match';
    const label = document.createElement('b');
    label.textContent = item.name;
    pin.append(label);
    for (const el of [b, pin]) {
      el.dataset.id = item.id;
      active(el, s.selection.id === item.id);
    }
    pin.style.setProperty('--lift', (window.innerWidth < 820 ? 16 : i % 2 ? 35 : 44) + 'px');
  });
}
function drawPins(camera) {
  if (!s.tags || s.mode === 'match') {
    $('#dogLabel').hidden = true;
    return;
  }
  const w = $('#viewport').clientWidth,
    h = $('#viewport').clientHeight;
  const entries = site[s.tab];
  const used = [];
  const pin = $('#dogLabel'),
    actor = s.actor?.id === 'LIVE' ? s.actor : null;
  pin.hidden = true;
  if (actor) {
    const point = new Vector3(actor.x, actor.pose === 'low' ? 0.42 : 0.72, actor.z).project(camera);
    const x = ((point.x + 1) * w) / 2,
      y = ((1 - point.y) * h) / 2;
    if (Math.abs(point.z) <= 1 && x > 8 && x < w - 8 && y > 12 && y < h - 2) {
      pin.hidden = false;
      const px = Math.max(52, Math.min(w - 52, x)),
        py = Math.max(48, y - 16);
      pin.style.left = px + 'px';
      pin.style.top = py + 'px';
      used.push({ x: px, y: py, width: pin.offsetWidth });
    }
  }
  each('#labels button', (b, i) => {
    const p = entries[i],
      v = new Vector3(p.x, p.y || 0.045, p.z).project(camera);
    const x = ((v.x + 1) * w) / 2,
      y = ((1 - v.y) * h) / 2;
    b.hidden =
      (actor && Math.hypot(p.x - actor.x, p.z - actor.z) < 0.76) ||
      v.z > 1 ||
      v.z < -1 ||
      x < 12 ||
      x > w - 12 ||
      y < 25 ||
      y > h - 12;
    if (b.hidden) return;
    const title = b.querySelector('b');
    title.hidden = x < 65 || x > w - 65;
    const width = b.offsetWidth;
    let lift =
      w < 700 ? (s.view === 'close' ? 65 : 24) : s.view === 'close' ? 80 : p.id === 'O' ? 78 : 40;
    for (let j = 0; j < 4; j++) {
      if (
        !used.some(
          (o) => Math.abs(x - o.x) < (o.width + width) * 0.5 + 6 && Math.abs(y - lift - o.y) < 32,
        )
      )
        break;
      lift += 35;
    }
    lift = Math.min(lift, y - 28);
    used.push({ x, y: y - lift, width });
    b.style.setProperty('--lift', lift + 'px');
    b.style.left = x + 'px';
    b.style.top = y - lift + 'px';
  });
}
function detail() {
  const p = s.selection,
    match = s.mode === 'match',
    type = s.tab;
  $('#current').textContent = p.name;
  $('#meta').textContent =
    (match ? '所选点位　' : '') +
    p.id +
    '  /  ' +
    { marks: '机身地面投影', objects: '物品参考点', scans: '雷达采样估计位' }[type];
  $('#numbers').replaceChildren();
  for (const [key, v] of [
    ['X', p.z],
    ['Y', p.x],
    ['偏航', p.yaw],
  ]) {
    if (v === undefined) continue;
    const c = row('#numbers', 'div', '');
    const t = document.createElement('small');
    t.textContent = key;
    c.append(t, key === '偏航' ? ((v * 180) / Math.PI).toFixed(1) + '°' : v.toFixed(2));
  }
  $('#basis').textContent = p.basis + (p.stamp ? ' · ' + p.stamp.slice(11, 19) + ' UTC' : '');
  const move = $('#move');
  move.hidden = match;
  move.textContent = type === 'objects' ? '查看近景' : '预览 ' + p.id + ' 姿态 · 仅模型';
  $('#caption').textContent = match
    ? '左侧保留当时的实拍，右侧为更新后的模型。比对时机身切换到视频中的卧姿。'
    : {
        marks: '工位来自机上示教记录。位置和朝向取自遥控器，模型按姿态类型切换。预览不会控制实机。',
        objects: '这些坐标对应物品表面、边沿或中心。点击近景可核对细节。',
        scans: '采样与视频不同步。两次关节姿态来自实测，采样位经配准估计。切换采样位可筛选雷达点。',
      }[type];
}
function layers() {
  const { laser, grid, video, path, solid } = s.layers;
  const texts = [];
  if (grid) texts.push('12.15 机上障碍栅格 · 5 cm · 近似配准');
  if (laser)
    texts.push(
      '12.17 雷达 · ' +
        (s.tab === 'scans'
          ? s.selection.kept
          : site.scans.reduce((n, v) => v + n.kept, 0)
        ).toLocaleString() +
        ' 点',
    );
  if (video) texts.push('视频稀疏点 · ' + data.videoCount.toLocaleString('en-US'));
  if (path) texts.push('示教路线示意');
  const legend = $('#legend');
  legend.replaceChildren();
  if (texts.length) {
    const key = row('#legend', 'span', texts.join('　'));
    if (laser && window.innerWidth > 850 && !grid) {
      key.append('　低', document.createElement('i'), '高');
    }
  }
  $('#hint').textContent =
    s.mode === 'match'
      ? ((s.frame + 0.5) / 3).toFixed(2) + ' 秒 · ' + (s.frame === 16 ? '货架局部标定' : '视频机位估计')
      : grid
        ? '青、蓝、橙、红表示障碍由低到高 · 空白含未观测区'
        : path
          ? '蓝线从右箱到蓝桶，橙线从货架到左箱 · 示教路线'
          : laser
            ? '颜色按离地高度变化 · ' + (solid ? '关闭实体可单独查看点云' : '已隐藏环境实体')
            : window.innerWidth < 820
              ? '单指旋转　·　双指缩放或平移'
              : '拖动旋转　·　滚轮缩放　·　右键平移';
}
function split() {
  const n = Number($('#split').value);
  $('#still img').style.clipPath = 'inset(0 ' + (100 - n) + '% 0 0)';
  $('#still div').style.left = n + '%';
}
function sync(next, newFrame = false) {
  s = next.preview ? next : { ...next, actor: reading.actor };
  const match = s.mode === 'match',
    cam = frames.find((o) => o.i === s.frame);
  document.body.dataset.mode = s.mode;
  document.body.dataset.actor = match ? 'O' : s.actor?.id || 'none';
  panel(reading, match ? 'video' : s.preview);
  $('#dogLabel').hidden = true;
  document.body.style.setProperty('--accent', groupColors[s.tab]);
  if (newFrame) world.frame(s.view, s.follow && s.actor ? s.actor : s.selection, match ? cam : null);
  if (match) {
    $('#still img').src = cam.src;
    split();
  }
  each('[data-view]', (b) => active(b, s.view === b.dataset.view));
  each('[data-tab]', (b) => active(b, s.tab === b.dataset.tab));
  each('[data-frame]', (b) => active(b, s.frame === +b.dataset.frame));
  each('[data-layer]', (b) => active(b, s.layers[b.dataset.layer]));
  active($('#tags'), s.tags);
  $('#tags').title = s.tags ? '隐藏标志点和机身标记' : '显示标志点和机身标记';
  $('#labels').hidden = !s.tags || match;
  list();
  detail();
  layers();
  world.update({ ...s, actor: match ? site.marks[0] : s.actor, match });
}
function connect() {
  each(
    '[data-tab]',
    (b) =>
      (b.onclick = () => {
        const tab = b.dataset.tab,
          p = site[tab][0],
          scan = tab === 'scans';
        sync(
          {
            ...s,
            tab,
            selection: p,
            follow: false,
            frame: wanted[p.id],
            layers: { ...s.layers, laser: scan || s.layers.laser },
          },
          s.view === 'close' || s.mode === 'match',
        );
      }),
  );
  each(
    '[data-view]',
    (b) => (b.onclick = () => sync({ ...s, follow: false, view: b.dataset.view }, true)),
  );
  each(
    '[data-layer]',
    (b) =>
      (b.onclick = () => {
        const k = b.dataset.layer,
          layers = { ...s.layers, [k]: !s.layers[k] };
        if (!layers.solid && !layers.laser && !layers.grid && !layers.video)
          layers[k === 'solid' ? 'laser' : 'solid'] = true;
        sync({ ...s, layers });
      }),
  );
  $('#move').onclick = () => {
    if (s.tab === 'objects') sync({ ...s, follow: false, view: 'close' }, true);
    else sync({ ...s, follow: false, preview: s.selection.id, actor: s.selection, view: s.view }, true);
  };
  $('#locate').onclick = () => {
    const zoom = !s.preview && s.mode !== 'match' && !!reading.actor;
    sync(
      {
        ...s,
        mode: 'scene',
        actor: reading.actor,
        preview: null,
        follow: zoom,
        view: zoom ? 'close' : 'main',
      },
      true,
    );
    if (window.innerWidth < 821) window.scrollTo({ top: 0 });
  };
  $('#tags').onclick = () => {
    const tags = !s.tags;
    saveMarkers(tags);
    sync({ ...s, tags });
  };
  $('#reset').onclick = () => sync(initial(s.tags), true);
  $('#compare').onclick = () => sync({ ...s, mode: 'match', frame: wanted[s.selection.id] }, true);
  $('#back').onclick = () => sync({ ...s, mode: 'scene' }, true);
  for (const cam of frames) {
    const b = button($('#frames'), cam.name, () => sync({ ...s, frame: cam.i }, true));
    b.dataset.frame = cam.i;
  }
  $('#split').oninput = split;
  $('#export').onclick = () => {
    const a = document.createElement('a');
    a.download = 'L2U-位置表.csv';
    a.href = 'data:text/csv;charset=utf-8;base64,' + data.csv;
    a.click();
  };
  setupDisplay(
    $('#stage'),
    $('#full'),
    () => {
      world.resize(s.mode === 'match', s.view);
      layers();
    },
    () => {
      if (s.mode === 'match') sync({ ...s, mode: 'scene' }, true);
    },
  );
}
function display(value) {
  reading = value;
  panel(value, s.mode === 'match' ? 'video' : s.preview);
  if (s.preview || s.mode === 'match') return;
  const previous = s.actor;
  s = { ...s, actor: value.actor };
  document.body.dataset.actor = value.actor?.id || 'none';
  if (JSON.stringify(previous) === JSON.stringify(value.actor)) return;
  if (s.follow && value.actor) world.follow(value.actor);
  if (!value.actor) $('#dogLabel').hidden = true;
  world.update({ ...s, match: false });
}
async function main() {
  const response = await fetch('/twin-data.json', { redirect: 'error' });
  if (!response.ok) throw Error('无法读取场景');
  data = await response.json();
  ({ site, frames } = data);
  s = initial();
  world = await createWorld($('#viewport'), data);
  world.watch(drawPins);
  connect();
  sync(s, true);
  startFeed(display);
  requestAnimationFrame(() => {
    $('#loading').hidden = true;
    document.body.dataset.ready = 'true';
  });
}
main().catch((e) => {
  console.error(e);
  $('#loading').textContent = '场景读取失败，请使用支持 WebGL 2 的新版 Chrome 或 Safari 重新打开主场景。';
});
