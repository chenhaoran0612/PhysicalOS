'use strict';
// Issue #86 — 验证与测试 is by task, as 仿真试运行 is.
//
//   * The page (#harness) lists the account's tasks and nothing else: one card per task with how many checks and
//     tests it has and how they ended. No board and no list of records out here.
//   * Choosing a task opens that task's page: the board, the three things a person starts from here (外部测试任务,
//     发起现场测试, 运行应用检查), every record of the task, and its outside test jobs. A row opens the record's
//     page (#record) as before, and 「←」 there comes back to the task.
//   * A record that belongs to no task (a check of an application no task has bound, a run on a robot no task chose)
//     would otherwise be nowhere: such records get one more card at the end of the list, only while there are any.
//
// What a record is, which task it belongs to and how a board counts are web/run_boards.js (rbEntries, rbOnPage,
// rbOfTask, rbTotals, rbBoard, rbListSection): that file is not edited, the page is taken over after it.
// The functions down to htTaskMarkup are pure (data in, facts or markup out): tests/harness_tasks_logic.cjs.

const HT_ROUTE = 'harness';
const HT_KEY = 'brain-harness-task';            // session storage: the task whose page is open
const HT_NONE = '-';                            // the records that belong to no task
const HT_PARTS = [['pass', '通过'], ['fail', '失败 / 缺项'], ['stop', '被停止'], ['run', '进行中'], ['wait', '待核对']];

// ---------------------------------------------------------------- pure

// One group per task, in the order of the tasks, and the records of no task last (only when there are any).
// `entries`: the records of this page, newest first.
function htGroups(st, entries) {
  const apps = new Map((st.applications || []).map(a => [a.id, a]));
  const groups = (st.projects || []).map(task => {
    const names = (st.task_applications || []).filter(b => b.project_id === task.id).map(b => (apps.get(b.application_id) || {}).name).filter(Boolean);
    const mine = rbOfTask(entries, task.id);
    return {id: task.id, name: task.name, objective: task.objective || '', applications: [...new Set(names)], entries: mine, totals: rbTotals(mine)};
  });
  const loose = entries.filter(e => !e.tasks.length);
  if (loose.length) groups.push({id: HT_NONE, name: '不属于任何任务的记录', objective: '检查的应用没有被任何任务绑定，或运行的机器人没有被任何任务选用。', applications: [], entries: loose, totals: rbTotals(loose), loose: true});
  return groups;
}

// Where a task's testing stands, for its card: {key, text, tone}.
function htStatus(group) {
  const t = group.totals;
  if (!t.total) return {key: 'none', text: '还没有记录', tone: ''};
  if (t.run) return {key: 'run', text: `${t.run} 条进行中`, tone: 'blue'};
  const latest = group.entries[0].status;
  return {key: latest.key, text: '最近一次：' + latest.text, tone: RB_TONE[latest.key] || ''};
}

// "5 条：3 通过，1 失败 / 缺项，1 待核对"
function htCountLine(totals) {
  if (!totals.total) return '还没有';
  const counted = {...totals, wait: totals.wait + totals.other};
  const parts = HT_PARTS.filter(([key]) => counted[key]).map(([key, text]) => `${counted[key]} ${text}`);
  return `${totals.total} 条：${parts.join('，')}`;
}

function htBar(totals) {
  if (!totals.total) return '<div class="rb-bar ht-bar ht-bar-none" aria-hidden="true"></div>';
  const counted = {...totals, wait: totals.wait + totals.other};
  const parts = HT_PARTS.filter(([key]) => counted[key]);
  return `<div class="rb-bar ht-bar" role="img" aria-label="${h(parts.map(([key, text]) => `${text} ${counted[key]}`).join('，'))}">` +
    `${parts.map(([key]) => `<i class="${key}" style="flex:${counted[key]}"></i>`).join('')}</div>`;
}

function htCard(group) {
  const s = htStatus(group), t = group.totals;
  return `<li class="tsim-card ht-card${group.loose ? ' ht-loose' : ''}" data-ht-task="${h(group.id)}" data-ht-status="${s.key}"><div class="tsim-card-body">` +
    `<div class="ht-card-top">${badge(s.text, s.tone)}<span class="ht-count"><b>${t.total}</b> 条记录</span></div>` +
    `<h3>${h(group.name)}</h3><p class="tsim-objective">${h(group.objective)}</p>${htBar(t)}` +
    `<dl>${group.loose ? '' : `<div><dt>绑定的应用</dt><dd>${group.applications.length ? h(group.applications.join('、')) : '还没有'}</dd></div>`}` +
    `<div><dt>检查与测试</dt><dd>${h(htCountLine(t))}</dd></div>` +
    `<div><dt>最近一次</dt><dd>${t.last ? date(t.last) : '—'}</dd></div></dl>` +
    `${button(t.total ? '查看记录' : '进入任务', 'ht-open', t.total ? 'small' : 'secondary small', group.id)}</div></li>`;
}

// The page outside: the list of tasks.
function htListMarkup(groups) {
  if (!groups.length) {
    return '<div class="tsim-none ht-none"><b>还没有任务</b><p>检查和测试是按任务看的：先在工作台创建一个任务并绑定应用，再回到这里。</p>' +
      button('去工作台', 'go-overview', 'small') + '</div>';
  }
  return `<ul class="tsim-cards ht-cards">${groups.map(htCard).join('')}</ul>`;
}

// The page of one task (or of the records of no task). `parts`: the markup the page puts around the records
// {actions, notices, jobs}.
function htTaskMarkup(group, parts = {}) {
  const s = htStatus(group);
  const none = group.loose ? '<p class="rb-none rb-none-list">没有这样的记录了。</p>'
    : empty('这个任务还没有测试记录', '检查这个任务的应用，或在机器人上做一次现场测试，结果和运行数据会列在这里。', button('选择应用检查', 'harness-pick', 'secondary small'));
  return `<div class="tw-back"><a href="#${HT_ROUTE}" data-action="ht-back">← 全部任务</a></div>` +
    `<div class="tsim-head ht-head"><div><div class="eyebrow">VERIFICATION &amp; TESTING</div><h1>${h(group.name)}</h1>` +
    `<p>${group.loose ? h(group.objective) : group.applications.length ? '应用：' + h(group.applications.join('、')) : '还没有绑定应用'}</p></div>` +
    `<div class="ht-head-side">${badge(s.text, s.tone)}${group.loose ? '' : `<div class="button-row">${parts.actions || ''}</div>`}</div></div>` +
    (parts.notices || '') + rbBoard('测试记录', '次检查与测试', group.totals, rbFigures(group.totals)) + (parts.after || '') +
    rbListSection(group.loose ? '不属于任何任务的记录' : '这个任务的记录', group.entries, none, '', '现场测试需要明确确认；网络超时的操作标记为待核对，不自动重复') +
    (parts.jobs || '');
}

// ---------------------------------------------------------------- on the page

let htTask = '';
let htRecalled = false;

function htRemember(id) {
  htTask = id || '';
  try { if (htTask) sessionStorage.setItem(HT_KEY, htTask); else sessionStorage.removeItem(HT_KEY); } catch { /* not remembered */ }
}

function htRecall() {
  if (htRecalled) return;
  htRecalled = true;
  try { htTask = sessionStorage.getItem(HT_KEY) || ''; } catch { htTask = ''; }
}

// The group whose page is open, or null on the list. A task that is gone, and the records of no task once there
// are none, lead back to the list — but only once the account's full state has been drawn (`last` of web/app.js):
// right after a reload the page is drawn with the signed-in user and no tasks yet, which says nothing about the one
// remembered (tests/harness_tasks_browser.cjs reloads inside a task).
function htOpenGroup(groups) {
  htRecall();
  if (!htTask) return null;
  const group = groups.find(g => g.id === htTask) || null;
  if (!group && typeof last !== 'undefined' && last) htRemember('');
  return group;
}

// The page of a task is the page of the current task. Called before the page is drawn: a person who chose another
// task elsewhere (工作台) since finds that task here, not the one left open; with no current task, the open one becomes it.
function htFollow() {
  htRecall();
  if (!htTask || htTask === HT_NONE || !state.projects.some(p => p.id === htTask)) return;
  if (projectId !== htTask && state.projects.some(p => p.id === projectId)) htRemember(projectId);
  else if (projectId !== htTask) twSelect(htTask);
}

function htPage() {
  const outside = () => heading('VERIFICATION & TESTING', '验证与测试', '', button('外部测试任务', 'job-evaluation', 'secondary') + button('发起现场测试', 'onsite-pick', 'secondary') + button('运行应用检查', 'harness-pick'));
  if (!state.user) return outside() + noProject();
  const entries = rbAll().filter(e => rbOnPage(HT_ROUTE, e));
  const groups = htGroups(state, entries), group = htOpenGroup(groups);
  if (!group) {
    // With no task there is nothing to go into: what a simulated robot can and cannot do is said here.
    return outside() + (state.projects.length ? '' : simDeployNotice(HT_ROUTE)) + htListMarkup(groups);
  }
  const jobs = group.loose ? [] : state.jobs.filter(j => j.kind === 'evaluation' && j.project_id === group.id);
  return htTaskMarkup(group, {
    actions: button('外部测试任务', 'job-evaluation', 'secondary small') + button('发起现场测试', 'onsite-pick', 'secondary small') + button('运行应用检查', 'harness-pick', 'small'),
    notices: rbNotCollecting(), after: simDeployNotice(HT_ROUTE),
    jobs: jobs.length ? `<div class="section-head"><h2>外部测试任务</h2></div><section class="panel">${jobTable(jobs)}</section>` : '',
  });
}

function htGo(id) {
  // What is started inside a task (a check, a test, an outside job) is for that task.
  if (id && id !== HT_NONE && !twSelect(id)) id = '';
  htRemember(id);
  if ($('#dialog').open) $('#dialog').close();
  if (location.hash === '#' + HT_ROUTE) render(); else location.hash = HT_ROUTE;
  $('#content-scroll')?.scrollTo(0, 0);
}

function htInstall() {
  views[HT_ROUTE] = htPage;
  const baseAction = action, baseRender = render;
  action = async (type, id, el) => (type === 'ht-open' ? htGo(id) : type === 'ht-back' ? htGo('') : baseAction(type, id, el));
  render = function () {
    if (current === HT_ROUTE && state.user) htFollow();
    baseRender();
    if (current !== HT_ROUTE || !htTask) return;
    const name = htTask === HT_NONE ? '不属于任何任务的记录' : (state.projects.find(p => p.id === htTask) || {}).name;
    if (name && $('#main .ht-head')) $('#breadcrumb').textContent = '验证与测试 / ' + name;
  };
  if (location.hash.slice(1) === HT_ROUTE) render();
}

// After web/run_boards.js has taken the page (it does so the same way and is loaded first).
if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', () => setTimeout(htInstall, 0));
