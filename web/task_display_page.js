'use strict';
// Page lifecycle is separate from rendering. Only the persisted snapshot endpoint is used.
const TD_ROUTE = 'task-display';
const TD_REFRESH_MS = 15000, TD_ROTATE_MS = 9000;
let tdState = {key: '', snapshot: null, loading: false, error: '', updatedAt: null,
  presenting: false, cycling: false, phase: 0};
let tdRequest = null, tdSerial = 0, tdLoadedAt = 0, tdRotatedAt = 0;
let tdOwnsFullscreen = false;

function tdExitFullscreen() {
  if (!tdOwnsFullscreen) return;
  tdOwnsFullscreen = false;
  if (document.fullscreenElement) void document.exitFullscreen().catch(error => {
    console.warn('task display: could not exit fullscreen', error);
    toast('请按 Esc 退出系统全屏');
  });
}

function tdCurrent() {
  return state.user ? (state.projects || []).find(p => p.id === projectId) || null : null;
}

function tdPage() {
  const task = tdCurrent();
  const snapshot = tdState.snapshot?.task?.id === task?.id ? tdState.snapshot : null;
  return tdMarkup(state, task, snapshot, snapshot?.summaries || [], tdState);
}

function tdReset(key = '') {
  tdRequest?.abort();
  tdRequest = null;
  tdSerial += 1;
  tdLoadedAt = 0;
  tdState = {...tdState, key, snapshot: null, loading: false, error: '', updatedAt: null, phase: 0};
}

function tdSync() {
  const task = tdCurrent();
  const key = current === TD_ROUTE && state.user && task ? `${state.user.id || state.user.email}:${task.id}` : '';
  if (key !== tdState.key) tdReset(key);
  if (current !== TD_ROUTE || !state.user) {
    tdExitFullscreen();
    tdState = {...tdState, presenting: false, cycling: false};
  }
  document.body.classList.toggle('td-page', current === TD_ROUTE && Boolean(state.user));
  document.body.classList.toggle('td-present', tdState.presenting && current === TD_ROUTE && Boolean(state.user));
  if (key && !document.hidden && !tdState.loading && Date.now() - tdLoadedAt > TD_REFRESH_MS) void tdLoad();
}

function tdDraw() {
  if (current !== TD_ROUTE) return;
  const main = document.getElementById('main');
  if (document.activeElement?.matches('[data-td-task]')) return;
  const open = Boolean(main.querySelector('.td-history[open]'));
  const focused = document.activeElement?.dataset?.tdControl;
  const phase = document.activeElement?.dataset?.tdPhase;
  const historyFocused = document.activeElement?.matches('.td-history summary');
  main.innerHTML = tdPage();
  if (open) main.querySelector('.td-history')?.setAttribute('open', '');
  if (focused) main.querySelector(`[data-td-control="${focused}"]`)?.focus();
  else if (phase !== undefined) main.querySelector(`[data-td-phase="${phase}"]`)?.focus();
  else if (historyFocused) main.querySelector('.td-history summary')?.focus();
}

async function tdLoad() {
  if (!tdState.key || tdState.loading || current !== TD_ROUTE || document.hidden) return;
  const serial = ++tdSerial, key = tdState.key, task = tdCurrent();
  const request = new AbortController();
  tdRequest = request;
  tdState = {...tdState, loading: true, error: ''};
  tdDraw();
  const timeout = setTimeout(() => request.abort(), 12000);
  try {
    const response = await fetch('/api/task-display/view', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({project_id: task.id}), signal: request.signal});
    const snapshot = await response.json();
    if (!response.ok) throw Error(snapshot.error || '任务快照读取失败');
    if (snapshot.task?.id !== task.id) throw Error('返回的任务与当前选择不一致');
    if (serial !== tdSerial || key !== tdState.key || current !== TD_ROUTE) return;
    tdState = {...tdState, snapshot, updatedAt: snapshot.updated_at, error: ''};
  } catch (error) {
    if (serial !== tdSerial || key !== tdState.key) return;
    tdState = {...tdState, error: error.name === 'AbortError' ? '读取超时' : error.message};
  } finally {
    clearTimeout(timeout);
    if (serial === tdSerial && key === tdState.key) {
      tdRequest = null;
      tdLoadedAt = Date.now();
      tdState = {...tdState, loading: false};
      tdDraw();
    }
  }
}

function tdSetPhase(phase) {
  if (!Number.isInteger(phase) || !TD_PHASES[phase]) return;
  tdState = {...tdState, phase};
  tdRotatedAt = Date.now();
  const root = document.querySelector('.td-display');
  if (!root) return;
  root.dataset.phase = String(phase);
  root.querySelector('[data-td-phase-count]').textContent = `0${phase + 1} / 04`;
  root.querySelector('[data-td-phase-title]').textContent = TD_PHASES[phase][1];
  root.querySelector('[data-td-phase-note]').textContent = TD_PHASES[phase][2];
  root.querySelectorAll('[data-td-phase]').forEach(button =>
    button.setAttribute('aria-pressed', String(Number(button.dataset.tdPhase) === phase)));
}

async function tdPresent() {
  const presenting = !tdState.presenting;
  tdState = {...tdState, presenting};
  document.body.classList.toggle('td-present', presenting);
  tdDraw();
  try {
    if (presenting && document.documentElement.requestFullscreen) {
      await document.documentElement.requestFullscreen();
      tdOwnsFullscreen = document.fullscreenElement === document.documentElement;
      if (current !== TD_ROUTE || !tdState.presenting || !state.user) tdExitFullscreen();
    } else if (!presenting) tdExitFullscreen();
  } catch {
    // WKWebView may deny Fullscreen API. The visible CSS presentation and exit remain usable.
    if (presenting) toast('已进入窗口内大屏；当前环境不支持系统全屏');
  }
}

function tdOpen(id) {
  if (!twSelect(id)) return;
  if (current === TD_ROUTE) render();
  else location.hash = TD_ROUTE;
}

function tdInstall() {
  views[TD_ROUTE] = tdPage;
  const previousRender = render, previousAction = action;
  action = async (type, id, el) => type === 'td-open' ? tdOpen(id) : previousAction(type, id, el);
  render = function () {
    // Clear a previous account/task before any markup is rendered.
    const key = tdState.key;
    const pickerFocused = document.activeElement?.matches('[data-td-task]');
    const historyOpen = Boolean(document.querySelector('.td-history[open]'));
    tdSync();
    if (key && key === tdState.key && pickerFocused) return;
    previousRender();
    if (key && key === tdState.key && historyOpen) document.querySelector('.td-history')?.setAttribute('open', '');
  };
  document.addEventListener('change', event => {
    if (event.target.matches?.('[data-td-task]')) tdOpen(event.target.value);
  });
  document.addEventListener('focusout', event => {
    if (event.target.matches?.('[data-td-task]')) setTimeout(tdDraw, 0);
  });
  document.addEventListener('click', event => {
    const button = event.target.closest?.('[data-td-control], [data-td-phase]');
    if (!button || current !== TD_ROUTE) return;
    if (button.dataset.tdPhase !== undefined) {
      tdState = {...tdState, cycling: false};
      tdSetPhase(Number(button.dataset.tdPhase));
      tdDraw();
      return;
    }
    const control = button.dataset.tdControl;
    if (control === 'present') void tdPresent();
    if (control === 'refresh') void tdLoad();
    if (control === 'cycle') {
      tdState = {...tdState, cycling: !tdState.cycling};
      tdRotatedAt = Date.now();
      tdDraw();
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && tdState.presenting) {
      tdState = {...tdState, presenting: false};
      document.body.classList.remove('td-present');
      tdExitFullscreen();
      tdDraw();
    }
  });
  document.addEventListener('fullscreenchange', () => {
    if (!document.fullscreenElement) tdOwnsFullscreen = false;
    if (!document.fullscreenElement && tdState.presenting) {
      tdState = {...tdState, presenting: false};
      document.body.classList.remove('td-present');
      tdDraw();
    }
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      tdRequest?.abort();
      tdRotatedAt = Date.now();
    } else tdSync();
  });
  document.addEventListener('error', event => {
    if (!event.target.matches?.('.td-scene-image')) return;
    event.target.hidden = true;
    const message = event.target.parentElement.querySelector('.td-image-error');
    if (message) message.hidden = false;
  }, true);
  setInterval(() => {
    if (current !== TD_ROUTE || !state.user || document.hidden) return;
    if (!document.activeElement?.matches('[data-td-task]') && !document.querySelector('.td-history[open]')) tdSync();
    if (tdState.cycling && tdCurrent() && Date.now() - tdRotatedAt >= TD_ROTATE_MS) tdSetPhase((tdState.phase + 1) % TD_PHASES.length);
  }, 1000);
  if (location.hash === '#' + TD_ROUTE) route();
}

if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', () => setTimeout(tdInstall, 0));
