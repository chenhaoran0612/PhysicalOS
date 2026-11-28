'use strict';
// Issue #93 — 用量与账单 shows what the account really used (docs/USAGE_BILLING.md).
//
// The page used to draw a ledger of platform credits that nothing writes to: four zeros next to an
// account that had used tens of thousands of Tokens. It now draws what the sessions on this computer
// report, as brainos/usage_billing.py sums it (the same sums as 平台模型与算力, issue #88):
//
//   * the Tokens used, and how they split into input, cached input and output;
//   * who charges for them and, when TokenFans said it at sign-in, the balance;
//   * the same Tokens per model, and one line per session that used any.
//
// The figures are asked for when the page is opened (route usage-billing/overview) and are not part
// of /api/state: a running session changes them every few seconds. Tokens are counted, never priced.

const UB_FRESH_MS = 15000;       // a redraw of the page asks again when the figures are older than this
const UB_STATUS = {completed: ['已完成', 'good'], failed: ['失败', 'bad'], interrupted: ['已中断', 'warn'], running: ['进行中', 'blue'],
                   starting: ['进行中', 'blue'], waiting_input: ['等待回复', 'blue'], cancelling: ['正在停止', 'warn'], cancelled: ['已停止', '']};
let ubBill = null, ubError = '', ubLoading = false, ubAt = 0, ubText = '', ubUser = '', ubRead = '';

const ubNumber = n => (Number.isFinite(n) ? Math.round(n) : 0).toLocaleString('en-US');

// A part of a whole in per cent, one decimal under ten ("3.4%"), none above ("72%"); '' when there is no whole.
function ubShare(part, whole) {
  if (!(whole > 0) || !(part >= 0)) return '';
  const share = Math.min(100, part / whole * 100);
  return (share > 0 && share < 10 ? share.toFixed(1) : String(Math.round(share))) + '%';
}

// How the Tokens split: input that was not cached, cached input, output. Parts that are 0 are left out.
function ubSplit(usage) {
  const cached = Math.min(usage.cached, usage.input), parts = [
    ['fresh', '输入', usage.input - cached], ['cached', '缓存输入', cached], ['output', '输出', usage.output]];
  const counted = parts.reduce((sum, part) => sum + part[2], 0);
  if (usage.tokens > counted) parts.push(['other', '其他', usage.tokens - counted]);      // a total the three parts do not explain
  const whole = Math.max(usage.tokens, counted);
  return parts.filter(part => part[2] > 0).map(([key, name, tokens]) => ({key, name, tokens, share: ubShare(tokens, whole), width: tokens / whole * 100}));
}

function ubMoney(balance) {
  if (!balance || typeof balance.minor !== 'number') return '';
  const amount = (balance.minor / 100).toLocaleString('zh-CN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  return (balance.currency === 'CNY' ? '¥ ' : balance.currency + ' ') + amount;
}

// The big figure: the Tokens used and their split.
function ubTotal(bill) {
  const usage = bill.usage, split = ubSplit(usage);
  return `<section class="ub-total" aria-label="已用 Tokens">
    <div class="ub-label">已用 Tokens</div>
    <div class="ub-figure">${ubNumber(usage.tokens)}</div>
    <div class="ub-note">${usage.sessions ? `来自 ${ubNumber(usage.sessions)} 次用过模型的会话` : '还没有会话用过模型'}</div>
    ${split.length ? `<div class="ub-bar" role="img" aria-label="${h(split.map(p => `${p.name} ${p.share}`).join('，'))}">${split.map(p =>
      `<i class="ub-part ub-${p.key}" style="flex-grow:${p.width.toFixed(2)}"></i>`).join('')}</div>
    <ul class="ub-legend">${split.map(p => `<li><i class="ub-dot ub-${p.key}"></i><span>${p.name}</span><b>${ubNumber(p.tokens)}</b><small>${p.share}</small></li>`).join('')}</ul>` : ''}
  </section>`;
}

// Who charges for it. The balance is said only as TokenFans gave it at sign-in.
function ubAccount(bill) {
  const account = bill.account, others = bill.sources.filter(s => s.billing !== 'tokenfans');
  let figure, note, next = '';
  if (!account.connected) {
    figure = '<div class="ub-figure ub-figure-quiet">未连接</div>';
    note = '连接 TokenFans 后，会话用它的模型，费用从它的账户余额里扣。';
    next = button('去连接 TokenFans', 'go-cloud', 'secondary small');
  } else if (account.balance) {
    figure = `<div class="ub-figure">${h(ubMoney(account.balance))}</div>`;
    note = `账户余额 · ${h(date(account.balance_at))} 登录时 TokenFans 给出的数字，之后的用量还没有扣在里面。`;
  } else {
    figure = '<div class="ub-figure ub-figure-quiet">余额未知</div>';
    note = '用 API Key 连接时读不到余额；在「云平台账户」用 TokenFans 账号登录一次就能看到。';
    next = button('去云平台账户', 'go-cloud', 'secondary small');
  }
  return `<section class="ub-account" aria-label="计费方">
    <div class="ub-label">计费方 · ${h(account.name)}</div>${figure}
    <div class="ub-note">${note}</div>
    ${others.length ? `<div class="ub-note ub-others">另有 ${others.map(s => `${h(s.source)} ${ubNumber(s.tokens)} Tokens`).join('、')}，由对方计费。</div>` : ''}
    ${next ? `<div class="ub-next">${next}</div>` : ''}
  </section>`;
}

function ubModels(bill) {
  if (!bill.models.length) return '';
  const whole = bill.usage.tokens;
  return `<div class="section-head"><h2>按模型</h2><span>金额以计费方的账单为准，这里只数 Tokens</span></div>
    <section class="panel ub-models">${table(['模型', '计费方', '会话数', 'Tokens', '占比'], bill.models.map(m => `<tr>
      <td class="mono">${h(m.model || '未记录模型')}</td><td>${h(m.source)}</td><td class="ub-num">${ubNumber(m.sessions)}</td>
      <td class="ub-num"><b>${ubNumber(m.tokens)}</b></td>
      <td class="ub-share"><span class="ub-meter"><i style="width:${(whole > 0 ? Math.min(100, m.tokens / whole * 100) : 0).toFixed(2)}%"></i></span>${ubShare(m.tokens, whole)}</td></tr>`))}</section>`;
}

function ubRow(r) {
  const [text, tone] = Object.hasOwn(UB_STATUS, r.status) ? UB_STATUS[r.status] : [r.status || '—', ''];
  return `<tr data-ub-record="${h(r.id)}"><td class="ub-when">${h(date(r.at))}</td>
    <td><b class="ub-name">${h(r.name || r.mode_name)}</b><small class="ub-sub">${h([r.mode_name, r.task].filter(Boolean).join(' · '))}</small></td>
    <td class="mono">${h(r.model || '—')}</td><td class="ub-num">${ubNumber(r.input)}</td><td class="ub-num">${ubNumber(r.output)}</td>
    <td class="ub-num"><b>${ubNumber(r.tokens)}</b></td><td>${h(r.source)}</td><td>${badge(text, tone)}</td></tr>`;
}

function ubRecords(bill) {
  const cut = bill.records_total > bill.records.length;
  return `<div class="section-head"><h2>用量明细</h2><span>${cut ? `最近 ${ubNumber(bill.records.length)} 条，共 ${ubNumber(bill.records_total)} 条` : `${ubNumber(bill.records_total)} 条`}</span></div>
    <section class="panel ub-records">${bill.records.length
      ? table(['时间', '用在哪里', '模型', '输入', '输出', '合计 Tokens', '计费方', '状态'], bill.records.map(ubRow))
      : empty('还没有用量', '本体调查、工程任务或硬件修复用过模型后，每次用了多少 Tokens 会记在这里。', button('去我的机器人', 'go-robots', 'secondary small'))}</section>`;
}

// The whole page body, from the answer of usage-billing/overview; null while it has not arrived.
function ubBody(bill, error, stale = '') {
  if (!bill) {
    return error
      ? `<section class="panel ub-wait">${empty('没读到用量', h(error), button('再读一次', 'ub-refresh', 'secondary small'))}</section>`
      : '<section class="panel ub-wait" aria-busy="true"><p class="ub-reading">正在读取用量…</p></section>';
  }
  const old = stale ? `<p class="ub-stale" role="status">刚才没读到最新用量，下面是 ${h(stale)} 读到的。${button('再读一次', 'ub-refresh', 'secondary small')}</p>` : '';
  return `${old}<div class="ub-top">${ubTotal(bill)}${ubAccount(bill)}</div>${ubModels(bill)}${ubRecords(bill)}`;
}

function ubView() {
  return heading('USAGE & BILLING', '用量与账单', '', button('刷新', 'ub-refresh', 'secondary')) + `<div class="ub" data-ub>${ubBody(ubBill, ubError, ubError && ubBill ? ubRead : '')}</div>`;
}

async function ubLoad(told = false) {
  if (ubLoading) { if (told) toast('正在读取用量…'); return; }
  ubLoading = true;
  let bill = null, error = '';
  const asked = ubUser;
  try { bill = await api('usage-billing/overview', {}); } catch (e) { error = (e && e.message) || '请求失败'; }
  ubLoading = false;
  if (asked !== ubUser) { if (current === 'billing' && ubUser) ubLoad(); return; }       // the account changed while the answer was on its way: ask for the new one's
  ubAt = Date.now();
  const text = JSON.stringify(bill || error);
  const changed = text !== ubText;
  if (bill) { ubBill = bill; ubError = ''; ubRead = new Date().toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit', hour12: false}); } else ubError = error;
  ubText = text;
  if (told) toast(bill ? '用量已更新' : '没读到用量：' + error);
  if (changed && current === 'billing' && !$('#dialog').open) render();
}

function ubInstall() {
  views.billing = ubView;
  const baseAction = action, baseRender = render;
  action = async (type, id, el) => (type === 'ub-refresh' ? ubLoad(true) : baseAction(type, id, el));
  render = function () {
    const user = (state.user && state.user.id) || '';
    if (user !== ubUser) { ubUser = user; ubBill = null; ubError = ''; ubAt = 0; ubText = ''; ubRead = ''; }     // another account's figures are never shown
    baseRender();
    if (current === 'billing' && user && Date.now() - ubAt > UB_FRESH_MS) ubLoad();
  };
}

if (typeof views === 'object' && typeof render === 'function') ubInstall();
