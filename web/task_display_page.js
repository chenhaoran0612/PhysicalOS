'use strict';
// Page lifecycle of the task display (issue #107), separate from its markup (task_display.js) and its moving
// picture (task_display_clip.js). Two read-only requests are made: the task's saved snapshot and its replay clip.
const TD_ROUTE = 'task-display';
const TD_REFRESH_MS = 15000, TD_CLIP_POLL_MS = 1200, TD_REQUEST_MS = 12000, TD_IDLE_MS = 3500;
let tdState = {key: '', snapshot: null, clip: null, loading: false, error: '', updatedAt: null,
  presenting: false, cycling: true, act: 0};
let tdRequest = null, tdSerial = 0, tdLoadedAt = 0, tdActAt = 0, tdActSpent = 0, tdDrawn = '', tdClipTimer = 0, tdIdleTimer = 0;
let tdOwnsFullscreen = false, tdClipSerial = 0, tdBar = null, tdBarShare = '';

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

function tdShown() {
  return current === TD_ROUTE && Boolean(state.user);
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
  clearTimeout(tdClipTimer);
  tdcUse(null);
  tdState = {...tdState, key, snapshot: null, clip: null, loading: false, error: '', updatedAt: null, act: 0};
  tdActAt = performance.now(); tdActSpent = 0;
}

function tdSync() {
  const task = tdCurrent();
  const key = tdShown() && task ? `${state.user.id || state.user.email}:${task.id}` : '';
  if (key !== tdState.key) tdReset(key);
  if (!tdShown()) {
    tdExitFullscreen();
    tdState = {...tdState, presenting: false};
  }
  document.body.classList.toggle('td-page', tdShown());
  document.body.classList.toggle('td-present', tdState.presenting && tdShown());
  tdcRun(Boolean(key) && !document.hidden);
  if (key && !document.hidden && !tdState.loading && Date.now() - tdLoadedAt > TD_REFRESH_MS) void tdLoad();
}

function tdMount() {
  // The picture is one node kept across redraws: a redraw must not restart the clip.
  const slot = document.querySelector('#main [data-td-stage]');
  if (slot) slot.replaceWith(tdcNode());
  tdDrawn = '';
}

function tdDraw() {
  if (current !== TD_ROUTE) return;
  const main = document.getElementById('main');
  if (document.activeElement?.matches('[data-td-task]')) return;
  const markup = tdPage();
  if (markup === tdDrawn && main.contains(tdcNode())) return;
  const focused = document.activeElement?.dataset?.tdControl, phase = document.activeElement?.dataset?.tdPhase;
  main.innerHTML = markup;
  tdMount();
  tdDrawn = markup;
  if (focused) main.querySelector(`[data-td-control="${focused}"]`)?.focus();
  else if (phase !== undefined) main.querySelector(`[data-td-phase="${phase}"]`)?.focus();
}

async function tdAsk(path, body, signal) {
  const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), signal});
  const answer = await response.json();
  if (!response.ok) throw Error(answer.error || '读取失败');
  return answer;
}

async function tdLoadClip(retry = '') {
  // The replay clip of the task: asked again while it is being drawn; one that is playing is not sent twice.
  const key = tdState.key, task = tdCurrent();
  if (!key || !task || !tdShown()) return;
  const serial = ++tdClipSerial;              // a later question makes this one's answer stale
  clearTimeout(tdClipTimer);
  try {
    const playing = tdState.clip?.state === 'ready' ? tdState.clip.id : '';
    const answer = await tdAsk('/api/task-display/clip', {project_id: task.id, have: playing, ...(retry ? {retry} : {})});
    if (key !== tdState.key || serial !== tdClipSerial) return;
    const known = (state.robots || []).find(item => item.id === tdState.snapshot?.robot?.id);
    const robot = known?.product?.model || tdState.snapshot?.robot?.name || '';
    const clip = answer.same && tdState.clip?.id === answer.id ? tdState.clip : {...answer, robot_name: robot};
    tdState = {...tdState, clip};
    tdcUse(clip.state === 'ready' ? clip : null);
    clearTimeout(tdClipTimer);
    if (clip.state === 'rendering') tdClipTimer = setTimeout(() => void tdLoadClip(), TD_CLIP_POLL_MS);
  } catch (error) {
    if (key !== tdState.key || serial !== tdClipSerial) return;
    if (tdState.clip?.state !== 'ready') tdState = {...tdState, clip: {state: 'failed', error: error.message, id: ''}};
  }
  tdDraw();
}

async function tdLoad() {
  if (!tdState.key || tdState.loading || !tdShown() || document.hidden) return;
  const serial = ++tdSerial, key = tdState.key, task = tdCurrent();
  const request = new AbortController();
  tdRequest = request;
  tdState = {...tdState, loading: true, error: ''};
  tdDraw();
  const timeout = setTimeout(() => request.abort(), TD_REQUEST_MS);
  try {
    const snapshot = await tdAsk('/api/task-display/view', {project_id: task.id}, request.signal);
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
      if (tdState.snapshot && tdState.clip?.state !== 'rendering') void tdLoadClip();
    }
  }
}

function tdSetPhase(act) {
  // Another act: the page is not drawn again, only told which act it is in.
  if (!Number.isInteger(act) || !TD_ACTS[act]) return;
  tdState = {...tdState, act};
  tdActAt = performance.now(); tdActSpent = 0;
  const root = document.querySelector('.td-display[data-act]');
  if (!root) return;
  root.dataset.act = String(act);
  root.querySelector('[data-td-phase-count]').textContent = `${tdTwo(act + 1)} / ${tdTwo(TD_ACTS.length)}`;
  root.querySelector('[data-td-phase-title]').textContent = TD_ACTS[act].title;
  root.querySelector('[data-td-phase-note]').textContent = TD_ACTS[act].note;
  root.querySelectorAll('[data-td-phase]').forEach(button =>
    button.setAttribute('aria-pressed', String(Number(button.dataset.tdPhase) === act)));
  tdDrawn = '';
}

function tdActTick(now) {
  // Called for every picture (task_display_clip.js): how far the act is, and the next act when it is over.
  const spent = tdState.cycling ? tdActSpent + (now - tdActAt) : tdActSpent;
  const share = Math.min(1, spent / (TD_ACTS[tdState.act].seconds * 1000));
  const wanted = share.toFixed(3);
  if (!tdBar?.isConnected || tdBar.parentElement.getAttribute('aria-pressed') !== 'true') {
    tdBar = document.querySelector('.td-rail [aria-pressed="true"] i');
    tdBarShare = '';
  }
  if (tdBar && wanted !== tdBarShare) {
    tdBar.style.transform = `scaleX(${wanted})`;
    tdBarShare = wanted;
  }
  if (tdState.cycling && share >= 1 && tdCurrent()) tdSetPhase((tdState.act + 1) % TD_ACTS.length);
}

function tdSetCycling(cycling) {
  const now = performance.now();
  if (tdState.cycling && !cycling) tdActSpent += now - tdActAt;
  tdActAt = now;
  tdState = {...tdState, cycling};
  tdDraw();
}

async function tdPresent() {
  const presenting = !tdState.presenting;
  tdState = {...tdState, presenting, cycling: presenting ? true : tdState.cycling};
  document.body.classList.toggle('td-present', presenting);
  tdDraw();
  try {
    if (presenting && document.documentElement.requestFullscreen) {
      await document.documentElement.requestFullscreen();
      tdOwnsFullscreen = document.fullscreenElement === document.documentElement;
      if (!tdShown() || !tdState.presenting) tdExitFullscreen();
    } else if (!presenting) tdExitFullscreen();
  } catch {
    // WKWebView may deny Fullscreen API. The display then fills the window, and Esc still leaves it.
    if (presenting) toast('已在窗口内全屏展示；按 Esc 退出');
  }
}

function tdLeavePresent() {
  tdState = {...tdState, presenting: false};
  document.body.classList.remove('td-present');
  tdExitFullscreen();
  tdDraw();
}

function tdOpen(id) {
  if (!twSelect(id)) return;
  if (current === TD_ROUTE) render();
  else location.hash = TD_ROUTE;
}

function tdClick(event) {
  const button = event.target.closest?.('[data-td-control], [data-td-phase]');
  if (!button || current !== TD_ROUTE) return;
  if (button.dataset.tdPhase !== undefined) return tdSetPhase(Number(button.dataset.tdPhase));
  const control = button.dataset.tdControl;
  if (control === 'present') void tdPresent();
  if (control === 'refresh') void tdLoad();
  if (control === 'cycle') tdSetCycling(!tdState.cycling);
  if (control === 'retry') void tdLoadClip(tdState.clip?.id || 'again');
}

function tdPointer() {
  // While presenting, the controls show only while the pointer moves.
  if (!tdState.presenting) return;
  document.body.classList.add('td-awake');
  clearTimeout(tdIdleTimer);
  tdIdleTimer = setTimeout(() => document.body.classList.remove('td-awake'), TD_IDLE_MS);
}

function tdInstall() {
  views[TD_ROUTE] = tdPage;
  tdc.onFrame = tdActTick;
  const previousRender = render, previousAction = action;
  action = async (type, id, el) => type === 'td-open' ? tdOpen(id) : previousAction(type, id, el);
  render = function () {
    // Clear a previous account/task before any markup is rendered.
    const key = tdState.key;
    const pickerFocused = document.activeElement?.matches('[data-td-task]');
    tdSync();
    if (key && key === tdState.key && pickerFocused) return;
    previousRender();
    if (current === TD_ROUTE) { tdMount(); tdDrawn = tdPage(); }
  };
  document.addEventListener('change', event => {
    if (event.target.matches?.('[data-td-task]')) tdOpen(event.target.value);
  });
  document.addEventListener('focusout', event => {
    if (event.target.matches?.('[data-td-task]')) setTimeout(tdDraw, 0);
  });
  document.addEventListener('error', event => {       // a saved environment without a preview picture
    if (event.target.matches?.('.td-still')) event.target.hidden = true;
  }, true);
  document.addEventListener('click', tdClick);
  document.addEventListener('pointermove', tdPointer, {passive: true});
  document.addEventListener('keydown', event => {
    if (current !== TD_ROUTE || event.target.matches?.('input, select, textarea')) return;
    if (event.key === 'Escape' && tdState.presenting) tdLeavePresent();
    if (event.key === 'ArrowRight') tdSetPhase((tdState.act + 1) % TD_ACTS.length);
    if (event.key === 'ArrowLeft') tdSetPhase((tdState.act + TD_ACTS.length - 1) % TD_ACTS.length);
  });
  document.addEventListener('fullscreenchange', () => {
    if (!document.fullscreenElement) tdOwnsFullscreen = false;
    if (!document.fullscreenElement && tdState.presenting) tdLeavePresent();
  });
  document.addEventListener('visibilitychange', () => {
    const now = performance.now();
    if (document.hidden) {
      tdRequest?.abort();
      if (tdState.cycling) tdActSpent += now - tdActAt;     // the act goes on from here when the page is seen again
    }
    tdActAt = now;
    tdSync();
  });
  setInterval(() => {
    if (!tdShown() || document.hidden) return;
    if (!document.activeElement?.matches('[data-td-task]')) tdSync();
  }, 1000);
  if (location.hash === '#' + TD_ROUTE) route();
}

if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', () => setTimeout(tdInstall, 0));
