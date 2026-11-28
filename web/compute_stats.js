'use strict';
// Issue #88 — 平台模型与算力 shows what the account really used.
//
//   * The four figures used to count the platform's resource catalogue (empty until an operator publishes
//     resources): four zeros. They are now what was recorded on this computer, for every task: the Tokens
//     the 工程助手 sessions report, those sessions, the simulated runs and model evaluations, and the
//     rounds of improvement with the model versions that say how they were trained.
//   * Under them, 「使用记录」: one row per record, newest first, narrowed by the chips.
//   * The figures are asked for here (compute-stats/overview, brainos/compute_stats.py); they are not part
//     of /api/state, so a session that is running updates this block in place and the page is not redrawn.
//   * The platform's resources, once there are any, keep their cards under 「平台服务」 (as app.js draws them).
//   * Nothing is estimated. A session whose model service reported no usage says so.
//
// app.js is not edited: the page is taken over once every script has loaded.
// The functions down to csBody are pure (figures in, text out): tests/compute_stats_logic.cjs.

const CS_POLL_MS = 5000;
const CS_FILTERS = [['', '全部'], ['inference', '大模型调用'], ['agent', '工程 Agent'], ['simulation', '仿真'], ['training', '训练']];
const CS_SESSION = {completed: ['good', '已完成'], failed: ['bad', '失败'], interrupted: ['warn', '已中断'], starting: ['blue', '启动中'],
                    running: ['blue', '运行中'], waiting_input: ['warn', '等待处理'], cancelling: ['warn', '停止中']};
const CS_RUN = {succeeded: ['good', '已完成'], failed: ['bad', '失败'], stopped: ['warn', '已停止'], cancelled: ['warn', '已取消'],
                timeout: ['bad', '超时'], following: ['blue', '运行中']};
const CS_EVALUATION = {running: ['blue', '评测中'], stopped: ['warn', '已停止'], interrupted: ['warn', '已中断'], error: ['bad', '出错']};
const CS_ROUND = {accepted: ['good', '已采纳'], rejected: ['', '未采纳']};
const CS_RUN_KIND = {skill_run: '运行技能', onsite: '仿真测试', start: '启动工作'};
const CS_CATEGORY = {session: '工程助手', run: '仿真运行', evaluation: '模型评测', round: '模型改进', version: '训练版本'};

// ---------------------------------------------------------------- pure

function csWhole(n) {
  return (typeof n === 'number' && Number.isFinite(n) ? Math.round(n) : 0).toLocaleString('en-US');
}

// 31192 → ['3.1', '万 Tokens']; small counts stay whole.
function csTokens(n) {
  const v = typeof n === 'number' && Number.isFinite(n) && n > 0 ? n : 0;
  if (v < 10000) return [csWhole(v), 'Tokens'];
  if (v < 1e8) return [(v / 1e4).toFixed(v < 1e6 ? 1 : 0).replace(/\.0$/, ''), '万 Tokens'];
  return [(v / 1e8).toFixed(2).replace(/\.?0+$/, ''), '亿 Tokens'];
}

function csTokenText(n) { return csTokens(n).join(' '); }

// "18.3 秒", "2 分 5 秒", "1 小时 3 分"; '' when nothing was recorded.
function csDuration(seconds) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds <= 0) return '';
  if (seconds < 59.5) return (seconds < 10 ? seconds.toFixed(1).replace(/\.0$/, '') : Math.round(seconds)) + ' 秒';
  const whole = Math.round(seconds), m = Math.floor(whole / 60), s = whole % 60;
  return m < 60 ? `${m} 分${s ? ` ${s} 秒` : ''}` : `${Math.floor(m / 60)} 小时${m % 60 ? ` ${m % 60} 分` : ''}`;
}

// The four figures: [{key, title, value, unit, note}]. `balance` is the TokenFans balance as text ('' when not known).
function csCards(stats, balance) {
  const t = stats.training, i = stats.inference, s = stats.simulation, a = stats.agent;
  const [tokens, tokenUnit] = csTokens(i.tokens);
  const top = i.models[0];
  const parts = list => list.filter(Boolean).join(' · ');
  return [
    {key: 'training', title: '训练算力', value: csWhole(t.rounds), unit: '轮改进',
     note: t.rounds || t.versions
       ? parts([t.rounds ? `进行中 ${t.open}，已采纳 ${t.accepted}` : '', t.versions ? `${t.versions} 个版本写明了训练出处` : '', t.steps ? `共 ${csWhole(t.steps)} 步` : ''])
       : '还没有改进轮次，也没有写明训练出处的模型版本'},
    {key: 'inference', title: '大模型调用', value: tokens, unit: tokenUnit,
     note: i.sessions
       ? parts([`${i.sessions} 次会话调用了模型`, `输入 ${csTokenText(i.input)}，输出 ${csTokenText(i.output)}`, top && top.model ? `最多：${top.model}` : '', balance ? `TokenFans 余额 ${balance}` : ''])
       : parts(['还没有会话上报模型用量', balance ? `TokenFans 余额 ${balance}` : ''])},
    {key: 'simulation', title: '仿真资源', value: csWhole(s.runs + s.evaluations), unit: '次仿真',
     note: s.runs || s.evaluations || s.robots || s.environments
       ? parts([`技能运行 ${s.runs} 次，模型评测 ${s.evaluations} 次`, csDuration(s.seconds) ? `累计 ${csDuration(s.seconds)}` : '',
                s.robots ? `仿真机器人 ${s.robots} 台${s.running ? `（${s.running} 台运行中）` : ''}` : '', s.environments ? `仿真环境 ${s.environments} 个` : ''])
       : '还没有仿真机器人，也没有仿真运行'},
    {key: 'agent', title: '工程 Agent', value: csWhole(a.sessions), unit: '次会话',
     note: a.sessions
       ? parts([a.active ? `进行中 ${a.active}` : '', `完成 ${a.completed}`, a.failed ? `失败 ${a.failed}` : '', a.interrupted ? `中断 ${a.interrupted}` : '',
                a.modes.map(m => `${m.name} ${m.sessions}`).join('、')])
       : '工程助手还没有运行过'},
  ];
}

function csFilterRows(rows, filter) {
  return filter ? rows.filter(row => row.categories.includes(filter)) : rows;
}

// What one row shows: {category, title, detail, amount, tone, status}.
function csRowView(row) {
  const pick = (table, key, other) => (Object.hasOwn(table, String(key)) ? table[key] : other);
  if (row.type === 'session') {
    const [tone, status] = pick(CS_SESSION, row.status, ['', row.status || '—']);
    return {category: CS_CATEGORY.session, title: row.name || row.mode_name, detail: [row.mode_name, row.task, row.model].filter(Boolean).join(' · '),
            amount: row.tokens ? csTokenText(row.tokens) : '没有上报用量', tone, status};
  }
  if (row.type === 'run') {
    const [tone, status] = pick(CS_RUN, row.status, ['warn', '待核对']);
    return {category: CS_CATEGORY.run, title: [pick(CS_RUN_KIND, row.kind, row.kind || '运行'), row.target].filter(Boolean).join(' · '),
            detail: row.robot || '', amount: csDuration(row.duration_s) || '—', tone, status};
  }
  if (row.type === 'evaluation') {
    const [tone, status] = row.status === 'done' ? [row.total && row.passed === row.total ? 'good' : 'warn', `${row.passed}/${row.total} 通过`]
      : pick(CS_EVALUATION, row.status, ['', row.status || '—']);
    return {category: CS_CATEGORY.evaluation, title: row.model_name || '模型评测', detail: '在仿真里评测',
            amount: [row.cases ? `${row.cases} 回合` : '', csDuration(row.duration_s)].filter(Boolean).join(' · ') || '—', tone, status};
  }
  if (row.type === 'round') {
    const [tone, status] = pick(CS_ROUND, row.status, ['blue', '进行中']);
    return {category: CS_CATEGORY.round, title: row.model_name || '模型', detail: `第 ${row.number} 轮改进`, amount: '—', tone, status};
  }
  return {category: CS_CATEGORY.version, title: row.model_name || '模型', detail: row.label || '',
          amount: [row.steps ? `${csWhole(row.steps)} 步` : '', row.device].filter(Boolean).join(' · ') || '—', tone: '', status: '已登记'};
}

function csModelsLine(models) {
  if (!models.length) return '';
  return `<ul class="cs-models">${models.map(m => `<li><span class="mono">${h(m.model || '未写明模型')}</span><b>${h(csTokenText(m.tokens))}</b><small>${m.sessions} 次会话</small></li>`).join('')}</ul>`;
}

function csTable(rows) {
  const line = row => {
    const v = csRowView(row);
    return `<tr data-cs-row="${h(row.type)}"><td class="cs-when">${h(date(row.at))}</td><td><span class="tag">${h(v.category)}</span></td>` +
      `<td><span class="cell-main">${h(v.title)}</span>${v.detail ? `<small class="cs-detail">${h(v.detail)}</small>` : ''}</td>` +
      `<td class="cs-amount">${h(v.amount)}</td><td>${badge(v.status, v.tone)}</td></tr>`;
  };
  return `<div class="table-wrap cs-list"><table><thead><tr><th>时间</th><th>类别</th><th>内容</th><th>用量</th><th>状态</th></tr></thead><tbody>${rows.map(line).join('')}</tbody></table></div>`;
}

// The block under the page's notice: the figures and 「使用记录」. `data` is null until the first answer.
function csBody(data, filter, balance, failed) {
  if (!data) {
    const cards = [['training', '训练算力'], ['inference', '大模型调用'], ['simulation', '仿真资源'], ['agent', '工程 Agent']];
    return `<div class="stats cs-stats">${cards.map(([k, t]) => `<div class="stat" data-cs-card="${k}"><div class="stat-top">${t}</div><div class="stat-number">—</div><div class="stat-note">${failed ? '没有读到' : '正在读取…'}</div></div>`).join('')}</div>` +
      (failed ? notice('没有读到这台电脑上的使用记录，几秒后会再读一次。', true) : '');
  }
  const stale = failed ? notice('刚才没有读到最新的使用记录，下面是上一次读到的；几秒后会再读一次。', true) : '';
  const stats = stale + `<div class="stats cs-stats">${csCards(data, balance).map(c => `<div class="stat" data-cs-card="${c.key}"><div class="stat-top">${h(c.title)}</div><div class="stat-number">${h(c.value)}<small class="cs-unit">${h(c.unit)}</small></div><div class="stat-note">${h(c.note)}</div></div>`).join('')}</div>`;
  const chips = `<div class="button-row cs-filters">${CS_FILTERS.map(([k, t]) => `<button type="button" class="button ${k === filter ? 'small' : 'secondary small'}" data-action="cs-filter" data-id="${k}" aria-pressed="${k === filter}">${t}</button>`).join('')}</div>`;
  const rows = csFilterRows(data.records, filter);
  const cut = !filter && data.records_total > data.records.length ? `<p class="inline-note cs-cut">共 ${csWhole(data.records_total)} 条，这里列出最近的 ${data.records.length} 条。</p>` : '';
  const list = rows.length ? csTable(rows) + cut
    : data.records.length ? empty('这个分类还没有记录', '换一个分类，或者看全部记录。', button('看全部', 'cs-filter', 'secondary small'))
      : empty('还没有使用记录', '工程助手调用模型、仿真机器人运行技能、模型库评测和改进模型之后，这里会列出每一次。', button('去我的机器人', 'go-robots', 'secondary small'));
  return stats + `<section class="panel cs-records"><div class="panel-head"><h2>使用记录</h2>${chips}</div>${filter === 'inference' ? csModelsLine(data.inference.models) : ''}${list}</section>`;
}

// ---------------------------------------------------------------- on the page

let csData = null, csText = '', csFilter = '', csFailed = false, csAsking = false, csOwner = '';

// The figures are one account's: after another account signed in, what was read before is dropped.
function csMine() {
  const owner = state.user ? String(state.user.id || state.user.email || '') : '';
  if (owner !== csOwner) { csOwner = owner; csData = null; csText = ''; csFilter = ''; csFailed = false; }
  return owner;
}

function csBalance() {
  const mc = typeof modelCompute === 'function' ? modelCompute() : {};
  return mc.connected && mc.balance && typeof modelComputeBalance === 'function' ? modelComputeBalance(mc.balance) : '';
}

function csDraw() {
  const root = $('#main [data-cs-root]');
  if (root && csMine()) root.innerHTML = csBody(csData, csFilter, csBalance(), csFailed);
}

async function csPoll() {
  if (!state.user || current !== 'resources' || document.hidden || csAsking) return;
  const asker = csMine();
  csAsking = true;
  try {
    const answer = await api('compute-stats/overview', {});
    if (csMine() !== asker) return;  // another account signed in while this was asked: not its figures
    const text = JSON.stringify(answer);
    const recovered = csFailed;
    csFailed = false;
    if (text === csText && csData && !recovered) return;
    csData = answer; csText = text;
  } catch {
    if (csMine() !== asker || csFailed) return;      // already said so; the next round asks again
    csFailed = true;
  } finally { csAsking = false; }
  csDraw();
}

// The platform's own resources as app.js draws them (chips and cards), only once there are any.
function csCatalog(base) {
  if (!(state.catalog || []).length) return '';
  const parsed = document.createElement('template');
  parsed.innerHTML = base;
  const kept = [...parsed.content.querySelectorAll('.resource-filters, .cards, .panel')].map(node => node.outerHTML).join('');
  return `<div class="spacer"></div><div class="section-head"><h2>平台服务</h2><span>平台托管的算力、模型与仿真服务</span></div>${kept}`;
}

function csInstall() {
  const basePage = views.resources, baseAction = action;
  views.resources = function () {
    const head = heading('MANAGED PLATFORM RESOURCES', '平台提供能力，你专注应用。', '选用平台算力、模型调用、Agent 和仿真服务，设置预算，按实际用量计量。',
      state.user?.operator ? button('运营管理', 'operator-console', 'secondary') : '');
    csMine();
    setTimeout(csPoll, 0);              // the page is being shown: its figures are read again (in place, no redraw)
    return head + (typeof modelComputePointer === 'function' ? modelComputePointer() : '') +
      `<div data-cs-root>${csBody(csData, csFilter, csBalance(), csFailed)}</div>` + csCatalog(basePage());
  };
  action = async (type, id, el) => {
    if (type !== 'cs-filter') return baseAction(type, id, el);
    csFilter = CS_FILTERS.some(([k]) => k === id) ? id : '';
    csDraw();
    return undefined;
  };
  setInterval(csPoll, CS_POLL_MS);
  window.addEventListener('hashchange', () => setTimeout(csPoll, 0));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) csPoll(); });
  if (current === 'resources') render();
  csPoll();
}

if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', () => setTimeout(csInstall, 0));
