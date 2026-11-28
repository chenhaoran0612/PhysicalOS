'use strict';
// Issue #87 — 部署与运行 by task, as 仿真试运行 is.
//
//   * The page (#deployment) lists the account's tasks and nothing else: one card a task (what it released,
//     how often it was started, when last). No board, no release and no record is listed here.
//   * Choosing a task opens that task's page: the board of its numbers, its releases (启动工作 / 请求停止 in the rows) and every
//     request sent to a robot for it. A row opens the page of that record (#record) and 「←」 comes back
//     to the task.
//   * What belongs to no task (a skill run on a robot no task chose, a release of an application no
//     task bound) is one more card at the end, there only when it has something: nothing disappears.
//   * 「发布应用」 is on a task's card and in its head, and offers the applications that task bound.
//
// The records, the board, the rows and the page of a record are web/run_boards.js and
// web/run_record_view.js, used as they are; this file takes over views.deployment after them.
// The functions down to dtCards are pure (state in, facts or markup out): tests/deploy_tasks_logic.cjs.

const DT_ROUTE = 'deployment';
const DT_KEY = 'brain-deploy-task';              // session storage: the task whose page is open
const DT_LOOSE = '~no-task';                     // the row of what belongs to no task
const DT_LOOSE_NAME = '不属于任何任务的记录';
const DT_LOOSE_ABOUT = '机器人没有被任务选用，或应用没有被任务绑定。';
const DT_NAMES_SHOWN = 3;

// ---------------------------------------------------------------- pure

// The applications a task bound, oldest binding first, each as its newest version.
function dtApps(st, task) {
  const root = a => a.root_application_id || a.id;
  return (st.task_applications || []).filter(b => b.project_id === task.id)
    .sort((a, b) => String(a.created_at || '').localeCompare(String(b.created_at || '')))
    .map(b => (st.applications || []).filter(a => root(a) === b.application_id)
      .reduce((best, a) => (!best || String(a.created_at || '') >= String(best.created_at || '') ? a : best), null))
    .filter(Boolean);
}

// Every release with the tasks it belongs to (the ones that bound its application).
const dtReleases = st => (st.deployments || []).map(d => ({...d, tasks: rbTasks(st, d.application_id, d.robot_id)}));

// One row a task, in the order of the tasks, then the row of what belongs to no task (only when there is something).
// `entries` are the records of this page (rbEntries, newest first); `labelOf(task)` may name the brand and model.
function dtRows(st, entries, labelOf = null) {
  const releases = dtReleases(st);
  const newest = list => list.reduce((best, x) => ((rbSeconds(x) || 0) > (rbSeconds(best) || 0) ? x : best), null);
  const row = (id, name, mine, theirs, more) => {
    const starts = mine.filter(e => e.kind === 'start');
    return {id, name, entries: mine, releases: theirs, released: theirs.filter(d => d.status === 'deployed').length, starts: starts.length,
            last: newest([...mine.map(e => e.at), ...theirs.map(d => d.created_at)].filter(Boolean)), ...more};
  };
  const product = a => (a && a.product && a.product.vendor && a.product.model ? `${a.product.vendor} ${a.product.model}` : '');
  const rows = (st.projects || []).map(task => {
    const apps = dtApps(st, task);
    return row(task.id, task.name, rbOfTask(entries, task.id), releases.filter(d => d.tasks.some(t => t.id === task.id)),
               {loose: false, objective: task.objective || '', apps, label: labelOf ? labelOf(task) || '' : product(apps[0])});
  });
  const looseEntries = entries.filter(e => !e.tasks.length), looseReleases = releases.filter(d => !d.tasks.length);
  if (looseEntries.length || looseReleases.length) rows.push(row(DT_LOOSE, DT_LOOSE_NAME, looseEntries, looseReleases, {loose: true, objective: '', apps: [], label: ''}));
  return rows;
}

// How a task stands, for its card: {key, text, tone}.
function dtStatus(row) {
  if (row.entries.some(e => e.kind === 'start' && e.status.key === 'run')) return {key: 'running', text: '正在运行', tone: 'blue'};
  if (row.released) return {key: 'released', text: '已发布', tone: 'good'};
  if (row.entries.length || row.releases.length) return {key: 'records', text: '有操作记录', tone: ''};
  return {key: 'none', text: '还没有发布', tone: ''};
}

// The row whose page is open; null: the list of tasks.
const dtScope = (rows, id) => (id ? rows.find(r => r.id === id) || null : null);

const dtNames = items => items.slice(0, DT_NAMES_SHOWN).map(x => x.name).join('、') + (items.length > DT_NAMES_SHOWN ? ' 等' : '');

function dtCard(row) {
  const s = dtStatus(row);
  const line = (name, value) => `<div><dt>${name}</dt><dd>${h(value)}</dd></div>`;
  // The card of 仿真试运行 (web/task_sim.css) without a picture, as 验证与测试 has it (issue #86).
  return `<li class="tsim-card dt-card${row.loose ? ' dt-loose' : ''}" data-dt-task="${h(row.id)}" data-dt-status="${s.key}"><div class="tsim-card-body">` +
    `<div class="dt-card-top">${badge(s.text, s.tone)}<span class="dt-count"><b>${row.entries.length}</b> 条记录</span></div>` +
    `<h3>${h(row.name)}</h3><p class="tsim-objective">${h(row.loose ? DT_LOOSE_ABOUT : row.objective)}</p><dl>` +
    (row.loose ? '' : line('品牌型号', row.label || '还没有确定') + line('绑定的应用', row.apps.length ? dtNames(row.apps) : '还没有')) +
    line('发布版本', row.releases.length ? `${row.releases.length} 个，${row.released} 个已部署` : '还没有') +
    line('启动工作', row.starts ? `${row.starts} 次` : '还没有') + line('最近一次', row.last ? date(row.last) : '—') + '</dl>' +
    `<div class="dt-card-foot">${button('查看记录', 'dt-open', 'small', row.id)}${row.loose ? '' : button('发布应用', 'dt-deploy', 'secondary small', row.id)}</div></div></li>`;
}

const dtCards = rows => `<ul class="tsim-cards dt-cards">${rows.map(dtCard).join('')}</ul>`;

// ---------------------------------------------------------------- what the page keeps

let dtTask = '';                 // the row whose page is open
let dtRead = false;              // the session storage has been read

// Kept with the account it was chosen in: another account in the same tab starts at the list of tasks.
function dtRemember(id) {
  dtTask = id || '';
  dtRead = true;
  try {
    if (dtTask) sessionStorage.setItem(DT_KEY, JSON.stringify({task: dtTask, user: state.user ? state.user.id : ''}));
    else sessionStorage.removeItem(DT_KEY);
  } catch { /* not remembered */ }
}

function dtRecall() {
  let kept = {};
  try { kept = JSON.parse(sessionStorage.getItem(DT_KEY) || '{}') || {}; } catch { /* nothing is remembered */ }
  if (!dtRead) { dtTask = typeof kept.task === 'string' ? kept.task : ''; dtRead = true; }
  if (dtTask && (kept.user || '') !== (state.user ? state.user.id : '')) dtRemember('');
  return dtTask;
}

// The chosen row, read again from the state every time: a task that is gone, or a last row that became empty, is the list.
function dtCurrent() {
  const entries = rbAll().filter(e => rbOnPage(DT_ROUTE, e));
  const list = dtRows({...state, deployments: rows('deployments')}, entries, dtLabel);
  const scope = dtScope(list, dtRecall());
  if (dtTask && !scope && last) dtRemember('');          // `last`: a full state has been drawn (web/app.js)
  return {entries, list, scope};
}

const dtLabel = task => (typeof taFacts === 'function' ? taFacts(state, task).label : '');

// ---------------------------------------------------------------- the pages

// The numbers of a set of releases and their records, as the board of web/run_boards.js draws them.
function dtBoard(releases, entries) {
  const runs = entries.filter(e => e.kind === 'start'), totals = rbTotals(runs);
  return rbBoard('已发布的应用', '个发布版本', {...totals, total: releases.length}, [
    ['启动工作', runs.length + ' 次', totals.rate === null ? '' : `${totals.pass} 次完成，${totals.fail} 次失败`],
    ['累计运行', (totals.seconds && rbDuration(totals.seconds)) || '—', totals.metres ? `走过 ${totals.metres} 米` : ''],
    ['最近一次启动', totals.last ? date(totals.last) : '—', '']]);
}

// Outside: the head and the tasks, nothing else (the numbers of a task are on its card and inside it).
function dtFront(list) {
  const none = empty('还没有任务', '部署与运行是按任务看的：先在工作台创建一个任务并绑定应用，它的发布和运行记录会归到任务里。', button('去工作台', 'go-overview', 'secondary small'));
  return heading('DEPLOYMENT & OPERATIONS', '部署与运行', '') + noProject() + simDeployNotice(DT_ROUTE) +
    (list.some(r => !r.loose) ? '' : `<div class="panel dt-none">${none}</div>`) + (list.length ? dtCards(list) : '');
}

function dtTaskPage(row, entries) {
  const publish = row.loose ? '' : button(icon('deployment') + ' 发布应用', 'dt-deploy', '', row.id);
  const facts = row.loose ? '这些记录没有归到任务：' + DT_LOOSE_ABOUT
    : [row.label, row.apps.length ? '应用：' + dtNames(row.apps) : '还没有绑定应用'].filter(Boolean).join(' · ');
  return '<div class="tw-back"><a href="#deployment" data-action="dt-back">← 全部任务</a></div>' +
    `<div class="page-head dt-head" data-dt-open="${h(row.id)}"><div><div class="eyebrow">DEPLOYMENT &amp; OPERATIONS</div><h1>${h(row.name)}</h1></div><div class="button-row">${publish}</div></div>` +
    `<p class="dt-facts">${badge(dtStatus(row).text, dtStatus(row).tone)}<span>${h(facts)}</span></p>` + rbNotCollecting() + dtBoard(row.releases, row.entries) +
    `<div class="section-head"><h2>发布版本 <span class="badge-count">${row.releases.length}</span></h2></div>` +
    (row.releases.length ? `<div class="panel rb-list">${table(['应用', '状态', '发布时间', '运行', ''], row.releases.map(d => rbReleaseRow(d, entries)))}</div>`
      : `<div class="panel">${empty('这个任务还没有发布过应用', '通过现场测试后发布。发布会调用设备端适配器；未连接设备或缺少匹配证据时，平台会阻止发布。', button('发布应用', 'dt-deploy', 'secondary small', row.id))}</div>`) +
    rbListSection('运行与操作记录', row.entries, empty('暂无设备操作', '这个任务的发布、启动和停止请求会记录在这里；平台只记录实际发出的请求。',
      row.loose ? button('回到全部任务', 'dt-back', 'secondary small') : button('发布应用', 'dt-deploy', 'secondary small', row.id)), '', '停止请求不能替代设备硬件急停');
}

function dtPage() {
  if (!state.user) return heading('DEPLOYMENT & OPERATIONS', '部署与运行', '') + noProject();
  const {entries, list, scope} = dtCurrent();
  return scope ? dtTaskPage(scope, entries) : dtFront(list);
}

// ---------------------------------------------------------------- on the page

function dtShow(id) {
  dtRemember(id);
  if ($('#dialog').open) $('#dialog').close();
  if (location.hash === '#' + DT_ROUTE) render(); else location.hash = DT_ROUTE;
  $('#content-scroll')?.scrollTo(0, 0);
}

// 「发布应用」 of a task: the applications that task bound; each goes on to its 交付清单, where it is published.
function dtDeploy(id) {
  const task = state.projects.find(p => p.id === id);
  if (!task) return toast('这个任务已经不在了');
  const apps = typeof taBound === 'function' ? taBound(state, task) : dtApps(state, task);
  return dialog('选择要发布的应用', `任务「${h(task.name)}」绑定的应用。检查、现场测试、发布与运行会始终对应所选应用版本。`,
    `<div class="dialog-body">${apps.map(a => {
      const sim = isSimRobot(find('robots', a.robot_id));
      return `<div class="contract-line"><b>${h(a.name)} · ${h(a.version)}</b><p>${h(named('robots', a.robot_id))}${sim ? ' ' + simBadge() + ' 只能做仿真测试，不能发布到设备' : ''}</p>` +
        `${button('查看交付清单', 'deliver-open', 'small', a.id)}</div>`;
    }).join('') || empty('这个任务还没有绑定应用', '先在任务页面绑定一个机器人应用，再回来发布。', button('去任务页面绑定应用', 'dt-task', '', task.id))}</div>`);
}

function dtAction(type, id) {
  if (type === 'dt-open') return dtShow(id);
  if (type === 'dt-back') return dtShow('');
  if (type === 'dt-deploy') return dtDeploy(id);
  if (type === 'dt-task' && typeof twSelect === 'function' && twSelect(id)) return twGo('task');
  return undefined;
}

function dtChrome() {
  if (current !== DT_ROUTE) return;
  const open = $('#main [data-dt-open]'), crumb = $('#breadcrumb');
  if (open && crumb) crumb.textContent = '部署与运行 / ' + $('#main .dt-head h1').textContent;
}

function dtInstall() {
  views[DT_ROUTE] = dtPage;
  const baseAction = action, baseRender = render;
  action = async (type, id, el) => (String(type).startsWith('dt-') ? dtAction(type, id) : baseAction(type, id, el));
  render = function () { baseRender(); dtChrome(); };
  // 「部署与运行」 in the sidebar is the list of tasks, also from inside a task (the address does not change then).
  document.getElementById('navigation').addEventListener('click', event => {
    if (!event.target.closest('a[href="#' + DT_ROUTE + '"]') || !dtTask) return;
    dtRemember('');
    if (current === DT_ROUTE) { render(); $('#content-scroll')?.scrollTo(0, 0); }
  });
  if (current === DT_ROUTE) render();
}

// After web/run_boards.js has taken the page over (its own take-over waits one turn after DOMContentLoaded): two turns.
if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', () => setTimeout(() => setTimeout(dtInstall, 0), 0));
