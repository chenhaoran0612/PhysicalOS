import { Tracker } from './live.js';

export async function startFeed(onChange) {
  const tracker = new Tracker();
  let current = '',
    timer,
    client,
    version = 0;
  const local = document.querySelector('meta[name=preview]') !== null;
  async function read() {
    if (local) {
      const response = await fetch('/twin-status', {
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.timeout(7500),
      });
      if (!response.ok) throw Error('read failed');
      return response.json();
    }
    if (!client) {
      const api = await import('/api.mjs');
      client = await api.createClient();
    }
    return client.status();
  }
  function refresh() {
    const value = tracker.current(performance.now());
    const key = JSON.stringify(value);
    if (current !== key) {
      current = key;
      onChange(value);
    }
  }
  async function poll() {
    const token = version,
      begin = performance.now();
    let result;
    try {
      result = await read();
    } catch {
      if (token !== version) return;
      client = null;
      tracker.disconnect();
    }
    if (token !== version) return;
    if (result) tracker.receive(result, begin, performance.now());
    else tracker.disconnect();
    refresh();
    timer = setTimeout(poll, Math.max(250, 1000 - (performance.now() - begin)));
  }
  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer);
    version++;
    tracker.disconnect('waiting');
    refresh();
    if (!document.hidden) poll();
  });
  setInterval(refresh, 200);
  if (!document.hidden) poll();
}

const labels = {
  gap: '位置待核对',
  waiting: '读取中',
  live: '实时定位',
  radar: '雷达估计',
  offline: '设备离线',
  lost: '连接中断',
  demo: '演示模式',
  stale: '位置过期',
  paused: '定位暂停',
  unaligned: '未对位',
  outside: '主场景外',
};
const details = {
  gap: '停车记录与当前定位不一致',
  waiting: '正在连接遥控器',
  paused: '任务执行中，等待恢复定位',
  demo: '演示服务没有实机坐标',
  offline: '等待遥控器收到机器狗读数',
  lost: '无法验证遥控状态，正在重连',
  stale: '等待新的机身坐标',
  unaligned: '等待有效的场地坐标',
  outside: '仅显示读数，未移动到边界',
};
const locationNames = {
  home: '窗边原点附近',
  aisle: '通道',
  bin: '蓝桶附近',
  rightCrate: '右箱附近',
  leftCrate: '左箱附近',
  rack: '货架附近',
  away: '作业区内',
};
const postureNames = { lie_down: '卧姿', walk: '站姿', stand_up: '站姿', crawl: '低姿' };
const el = (id) => document.getElementById(id);
const signed = (n, digits) => (n === undefined ? '—' : (n > 0 ? '+' : '') + n.toFixed(digits));
export function panel(value, preview) {
  const { position: p, status, location, posture, moving, at, actor, estimate } = value;
  const previewName = preview === 'video' ? '实拍比对' : preview ? '预览 ' + preview : '';
  document.body.dataset.feed = status;
  const reading = status === 'outside' && estimate ? '雷达估计 · ' + labels[status] : labels[status];
  el('connection').textContent = previewName || '遥控器 · ' + reading;
  el('quality').textContent = reading;
  el('stageReading').textContent =
    previewName ||
    [reading, p ? 'X ' + signed(p.x, 3) + '　Y ' + signed(p.y, 3) + ' m' : '']
      .filter(Boolean)
      .join(' · ');
  el('rx').textContent = signed(p?.x, 3);
  el('ry').textContent = signed(p?.y, 3);
  el('yaw').textContent = signed(p?.yaw, 1) + (p ? '°' : '');
  el('sample').textContent = at
    ? '采样 ' + new Date(at * 1000).toLocaleTimeString('zh-CN', { hour12: false })
    : '只读 · 自动刷新';
  el('place').textContent = preview
    ? '画面为' + previewName + '，下方为遥控读数'
    : details[status] ||
      [
        estimate ? '估计位置' : locationNames[location] || '作业区内',
        moving ? '移动中' : postureNames[posture],
      ]
        .filter(Boolean)
        .join(' · ');
  el('locate').textContent = preview ? '退出预览' : '定位机器狗';
  el('locate').disabled = !preview && !actor;
  el('dogLabel').textContent = estimate ? '雷达估计' : 'L2U · 当前';
}
