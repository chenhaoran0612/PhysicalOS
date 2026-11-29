'use strict';
// Issue #94 — 开放平台 (docs/OPEN_PLATFORM.md): the owner's side of the cloud's open platform.
//
//   * API Key: what a third party signs its requests with. Created here, shown once, stopped here.
//   * 共享的记录: tasks, applications, runs … live on this computer; third parties read them only
//     after the owner switched sharing on, and only as summaries.
//   * 第三方调用记录: what third parties asked the account's robots to do.
//
// Everything comes from brainos/open_platform.py on its own routes and is kept outside `state`:
// a key that was just used or a call that just ended must not redraw the other pages.

const OP_ROUTE = 'open-platform';
const OP_NAME = '开放平台';
const OP_FRESH_MS = 15000;
const OP_CALL_STATES = {queued: ['排队中', ''], dispatched: ['已下发', ''], running: ['运行中', 'good'], succeeded: ['已完成', 'good'],
  failed: ['失败', 'bad'], cancelled: ['已取消', ''], stopped: ['已停止', 'warn'], rejected: ['被拒绝', 'warn'],
  expired: ['没被取走', 'warn'], lost: ['失去联系', 'warn']};
let opData = null, opError = '', opAt = 0, opUser = '', opLoading = false, opText = '';
let opCalls = null, opCallsError = '', opCallsMore = null, opCallsOlder = false;      // older: earlier pages were added by hand

const opWhen = seconds => (typeof seconds === 'number' && seconds > 0
  ? new Date(seconds * 1000).toLocaleString('zh-CN', {month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false})
  : '—');
const opCount = n => Number(n || 0).toLocaleString('zh-CN');
const opPresetName = key => (opData?.presets.find(p => p.id === key.preset)?.name) || `${key.scopes.length} 项权限`;
const opLiveKeys = data => (data.keys || []).filter(key => !key.revoked);

// ---------------------------------------------------------------- the page
function opAddress(data) {
  const sync = data.sharing.enabled ? opWhen(data.sharing.last_sync_at) : '未共享';
  return `<section class="op-address">
    <div class="op-address-main"><span class="op-label">接口地址</span>
      <div class="op-url"><code data-keep-code>${h(data.account.api_base)}/open</code>${button('复制', 'op-copy', 'secondary small', data.account.api_base + '/open')}</div>
      <p>第三方程序带着 API Key 访问这个地址，查看你账号里的机器人、技能、资料和记录，或让机器人运行技能。</p>
      <div class="button-row">${button('看接口文档', 'op-docs', 'small')}</div></div>
    <dl class="op-facts"><div><dt>可用的 API Key</dt><dd>${opCount(opLiveKeys(data).length)}</dd></div>
      <div><dt>共享的记录</dt><dd>${opCount(data.shared?.records)}</dd></div>
      <div><dt>最近同步</dt><dd class="op-fact-text">${h(sync)}</dd></div></dl></section>`;
}

function opKeyRow(key) {
  return `<tr class="${key.revoked ? 'op-off' : ''}"><td><b class="op-name">${h(key.name)}</b></td><td><code data-keep-code>${h(key.prefix)}…</code></td>
    <td>${h(opPresetName(key))}</td><td>${h(opWhen(key.created_at))}</td><td>${h(key.last_used_at ? opWhen(key.last_used_at) : '还没用过')}</td>
    <td>${key.revoked ? badge('已停用') : badge('可用', 'good')}</td>
    <td class="op-act">${key.revoked ? '' : button('停用', 'op-key-revoke', 'secondary small', key.id)}</td></tr>`;
}

function opKeys(data) {
  const keys = data.keys || [];
  return `<div class="section-head"><h2>API Key</h2><span>${opCount(opLiveKeys(data).length)} 个可用</span></div>
    <section class="panel op-keys">${keys.length
      ? table(['名称', 'Key 开头', '可以做什么', '创建', '最近使用', '状态', ''], keys.map(opKeyRow))
      : empty('还没有 API Key', '第三方程序用 API Key 表明身份。给每个第三方单独建一个，不用了就停用。', button('新建 API Key', 'op-key-new', 'small'))}</section>`;
}

function opShare(data) {
  const s = data.sharing, kinds = OPEN_API.kinds;
  const tiles = kinds.map(k => `<li><b>${opCount(s.counts[k.kind])}</b><span>${h(k.title.split('：')[0])}</span></li>`).join('');
  const failed = s.last_error ? `<p class="op-problem" role="status">${s.enabled ? '上一次同步没有成功：' : ''}${h(s.last_error.message)}</p>` : '';
  const buttons = s.enabled
    ? button('立即同步', 'op-sync', 'secondary small') + button('停止共享', 'op-share-off', 'secondary small')
    : button('打开共享', 'op-share-on', 'small');
  return `<div class="section-head"><h2>共享给第三方的记录</h2><span>${s.enabled ? '共享中' : '未共享'}</span></div>
    <section class="panel op-share${s.enabled ? ' on' : ''}">
      <div class="op-share-head"><p>${s.enabled
        ? `这台电脑上的任务、应用、运行记录等，每 ${Math.max(1, Math.round(s.interval_seconds / 60))} 分钟把摘要同步到云平台一次，第三方凭 API Key 只能查看。`
        : '任务、应用、运行记录等保存在这台电脑上，第三方现在看不到。打开共享后，它们的摘要会同步到云平台供第三方查看。'}</p>
        <div class="button-row">${buttons}</div></div>${failed}
      <ul class="op-kinds${s.enabled ? '' : ' idle'}">${tiles}</ul></section>`;
}

function opCallRow(call) {
  const [text, cls] = Object.hasOwn(OP_CALL_STATES, call.status) ? OP_CALL_STATES[call.status] : [String(call.status || '—'), ''];
  return `<tr><td>${h(opWhen(call.created_at))}</td><td><b class="op-name">${h(call.skill_id)}</b><span class="op-sub">${h(call.version || '')}</span></td>
    <td><code data-keep-code>${h(call.device_id)}</code></td><td>${badge(text, cls)}</td><td>${h(call.finished_at ? opWhen(call.finished_at) : '—')}</td></tr>`;
}

function opCallsPanel() {
  let body;
  if (opCalls === null) {
    body = opCallsError ? empty('没读到调用记录', h(opCallsError), button('再读一次', 'op-refresh', 'secondary small'))
      : '<p class="op-reading" aria-busy="true">正在读取调用记录…</p>';
  } else if (!opCalls.length) {
    body = empty('还没有第三方调用', '第三方让机器人运行技能后，每一次调用和它的结果记在这里。机器人要先连到云端，并在「我的机器人」里对技能打开「允许远程调用」。',
      button('去我的机器人', 'go-robots', 'secondary small'));
  } else {
    body = table(['发起时间', '技能', '机器人', '状态', '结束时间'], opCalls.map(opCallRow)) +
      (opCallsMore ? `<div class="op-more">${button('更早的记录', 'op-calls-more', 'secondary small')}</div>` : '');
  }
  return `<div class="section-head"><h2>第三方调用记录</h2><span>${opCalls ? opCount(opCalls.length) + ' 条' + (opCallsMore ? '，还有更早的' : '') : ''}</span></div>
    <section class="panel op-calls">${body}</section>`;
}

function opBody() {
  if (!opData) {
    return opError ? `<section class="panel">${empty('没读到开放平台的设置', h(opError), button('再读一次', 'op-refresh', 'secondary small'))}</section>`
      : '<section class="panel" aria-busy="true"><p class="op-reading">正在读取…</p></section>';
  }
  if (!opData.account.logged_in) {
    return `<section class="panel">${empty('先登录云平台账户', '开放平台由云平台提供：API Key 属于你的云平台账户，第三方经云平台访问。',
      button('去云平台账户', 'go-cloud', 'small') + button('看接口文档', 'op-docs', 'secondary small'))}</section>`;
  }
  const trouble = opData.cloud_error ? `<p class="op-problem" role="status">没连上云平台：${h(opData.cloud_error.message)} ${button('再读一次', 'op-refresh', 'secondary small')}</p>` : '';
  return trouble + opAddress(opData) + opKeys(opData) + opShare(opData) + opCallsPanel();
}

function opView() {
  const signedIn = opData?.account.logged_in;
  return heading('OPEN PLATFORM', OP_NAME, '', (signedIn ? button('新建 API Key', 'op-key-new') : '') + button('刷新', 'op-refresh', 'secondary')) +
    `<div class="op" data-op>${opBody()}</div>`;
}

// ---------------------------------------------------------------- loading
async function opLoad(told = false) {
  if (opLoading) return;
  opLoading = true;
  const asked = opUser;
  let data = null, error = '';
  try { data = await api('open-platform/overview', {}); } catch (e) { error = (e && e.message) || '请求失败'; }
  let calls = null, callsError = '', more = null;
  if (data?.account.logged_in && !data.cloud_error) {
    try { const answer = await api('open-platform/calls', {}); calls = answer.calls; more = answer.next_before; } catch (e) { callsError = (e && e.message) || '请求失败'; }
  }
  opLoading = false;
  if (asked !== opUser) { if (current === OP_ROUTE && opUser) opLoad(); return; }     // the account changed on the way
  opAt = Date.now();
  if (data) { opData = data; opError = ''; } else opError = error;
  const keep = opCallsOlder && !told;                       // someone is reading older calls: the list is not cut back to its first page under them
  if (data && !keep) { opCalls = calls; opCallsError = callsError; opCallsMore = more; opCallsOlder = false; }
  const text = JSON.stringify([data || error, keep ? null : calls, callsError]);
  const changed = text !== opText;
  opText = text;
  if (told) toast(data ? '已更新' : '没读到：' + error);
  if (changed && current === OP_ROUTE && !$('#dialog').open) render();
}

// ---------------------------------------------------------------- dialogs
function opKeyForm() {
  const presets = opData.presets.map((p, i) => `<label class="op-preset"><input type="radio" name="preset" value="${h(p.id)}" ${i === 0 ? 'checked' : ''}>
    <span><b>${h(p.name)}</b>${h(p.allows)}</span></label>`).join('');
  dialog('新建 API Key', '给一个第三方程序用。', `<form data-op-form="key"><div class="dialog-body"><div class="form-error" role="alert"></div>
    ${field('名称', '<input name="name" maxlength="60" placeholder="例如：巡检调度系统" required>', '写上给谁用，以后好认。')}
    <fieldset class="op-presets"><legend>它可以做什么</legend>${presets}</fieldset></div>
    <div class="dialog-footer">${button('取消', 'close', 'secondary')}<button class="button" type="submit">创建</button></div></form>`);
}

function opKeyCreated(key) {
  dialog('API Key 已创建', h(key.name), `<div class="dialog-body op-created">
    <p class="op-once">这个 Key 只显示这一次。现在复制并交给第三方；丢了就停用它，再建一个。</p>
    <div class="op-secret"><code data-keep-code data-op-secret>${h(key.secret)}</code>${button('复制', 'op-copy', 'small', key.secret)}</div></div>
    <div class="dialog-footer">${button('看接口文档', 'op-docs', 'secondary')}${button('我已保存', 'close')}</div>`);
}

function opShareForm() {
  dialog('打开共享', '第三方凭 API Key 可以查看下面这些记录的摘要。', `<form data-op-form="share"><div class="dialog-body"><div class="form-error" role="alert"></div>
    <div class="op-consent"><div><b>会同步到云平台</b><ul>${OPEN_API.kinds.map(k => `<li>${h(k.title)}</li>`).join('')}</ul></div>
      <div><b>不会离开这台电脑</b><ul><li>机器人的地址、端口、登录名、密码和密钥</li><li>应用步骤里填的参数</li><li>运行时的采样数据、日志和报错原文</li><li>对话内容、模型的密钥</li></ul></div></div>
    <p class="op-consent-note">之后每隔几分钟自动同步一次。随时可以停止共享，停止时云平台上的这些记录会被删除。</p></div>
    <div class="dialog-footer">${button('取消', 'close', 'secondary')}<button class="button" type="submit">打开共享</button></div></form>`);
}

function opAsk(title, text, kind, id, submit) {
  dialog(title, '', `<form data-op-form="${kind}" data-id="${h(id || '')}"><div class="dialog-body"><div class="form-error" role="alert"></div><p class="op-ask">${text}</p></div>
    <div class="dialog-footer">${button('取消', 'close', 'secondary')}<button class="button danger" type="submit">${submit}</button></div></form>`);
}

async function opSubmit(kind, form) {
  if (kind === 'key') {
    const data = Object.fromEntries(new FormData(form));
    const answer = await api('open-platform/key-create', {name: data.name, preset: data.preset});
    opKeyCreated(answer.key);
    opAt = 0;
    return opLoad();
  }
  if (kind === 'revoke') await api('open-platform/key-revoke', {key_id: form.dataset.id, confirm: true});
  if (kind === 'share') await api('open-platform/share', {enabled: true, confirm: true});
  let cleared = true;
  if (kind === 'unshare') cleared = (await api('open-platform/share', {enabled: false})).cloud_cleared;
  $('#dialog').close();
  toast({revoke: 'API Key 已停用', share: '已打开共享，记录已同步', unshare: cleared ? '已停止共享，云平台上的记录已删除' : '已停止共享；云平台上的记录没能删除，原因写在页面上'}[kind]);
  opAt = 0;
  return opLoad();
}

async function opCopy(text) {
  try { await navigator.clipboard.writeText(text); toast('已复制'); } catch {
    const shown = $('#dialog [data-op-secret]') || $('.op-url code');
    if (shown) { const range = document.createRange(); range.selectNodeContents(shown); const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range); }
    toast('没能自动复制，文字已选中，请按 ⌘C');
  }
}

async function opAction(type, id) {
  if (type === 'op-refresh') { opAt = 0; return opLoad(true); }
  if (type === 'op-docs') { $('#dialog').close(); if (typeof guideOpen === 'function') return guideOpen('open-platform'); location.hash = 'guide'; return; }
  if (type === 'op-copy') return opCopy(id);
  if (type === 'op-key-new') return opKeyForm();
  if (type === 'op-key-revoke') {
    const key = (opData.keys || []).find(k => k.id === id);
    return opAsk('停用这个 API Key？', `「${h(key ? key.name : id)}」停用后，用它的第三方程序立刻不能再访问，不能恢复。`, 'revoke', id, '停用');
  }
  if (type === 'op-share-on') return opShareForm();
  if (type === 'op-share-off') return opAsk('停止共享？', '云平台上已同步的记录会被删除，第三方不能再查看。这台电脑上的记录不受影响。', 'unshare', '', '停止共享');
  if (type === 'op-sync') { const answer = await api('open-platform/sync', {}); opData = {...opData, sharing: answer.sharing}; toast('已同步'); opAt = 0; return opLoad(); }
  if (type === 'op-calls-more') {
    const answer = await api('open-platform/calls', {before: opCallsMore});
    opCalls = [...(opCalls || []), ...answer.calls]; opCallsMore = answer.next_before; opCallsOlder = true;
    return render();
  }
}

document.addEventListener('submit', e => {
  const form = e.target.closest('form[data-op-form]');
  if (!form) return;
  e.preventDefault();
  const submit = form.querySelector('[type="submit"]'), error = form.querySelector('.form-error');
  submit.disabled = true;
  error.textContent = '';
  opSubmit(form.dataset.opForm, form)
    .catch(err => (typeof formError === 'function' ? formError(error, err) : (error.textContent = err.message)))
    .finally(() => { submit.disabled = false; });
});

// A closed dialog keeps what it showed. The new key must not stay in the page: it is shown once.
function opForgetSecret() {
  const box = $('#dialog-content');
  if (box && box.querySelector('[data-op-secret]')) box.innerHTML = '';
}

function opInstall() {
  navigation.push([OP_ROUTE, OP_NAME]);
  views[OP_ROUTE] = opView;
  const baseAction = action, baseRender = render;
  action = async (type, id, el) => (typeof type === 'string' && type.startsWith('op-') ? opAction(type, id, el) : baseAction(type, id, el));
  render = function () {
    const user = (state.user && state.user.id) || '';
    if (user !== opUser) { opUser = user; opData = null; opError = ''; opAt = 0; opText = ''; opCalls = null; opCallsError = ''; opCallsMore = null; opCallsOlder = false; }
    baseRender();
    if (current === OP_ROUTE && user && Date.now() - opAt > OP_FRESH_MS && !$('#dialog').open) opLoad();
  };
  $('#dialog').addEventListener('close', opForgetSecret);
  if (location.hash.slice(1) === OP_ROUTE) route();      // app.js routed before this file was loaded
}

if (typeof views === 'object' && typeof render === 'function') opInstall();
