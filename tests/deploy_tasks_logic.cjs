// Pure-logic checks of web/deploy_tasks.js (issue #87): the front page of 部署与运行 is the list of tasks,
// and every release and record is inside the task it belongs to.
//   node tests/deploy_tasks_logic.cjs
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const escapes = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const h = v => String(v ?? '').replace(/[&<>"']/g, c => escapes[c]);
const button = (text, action, cls = '', id = '', disabled = false) =>
  `<button type="button" class="button ${cls}" data-action="${action}" ${id ? `data-id="${h(id)}"` : ''} ${disabled ? 'disabled' : ''}>${text}</button>`;
const badge = (text, cls = '') => `<span class="status ${cls}"><i class="dot"></i>${h(text)}</span>`;
const table = (headers, data) => `<table><thead><tr>${headers.map(x => `<th>${x}</th>`).join('')}</tr></thead><tbody>${data.join('')}</tbody></table>`;
const sandbox = {h, button, badge, table, date: v => (v ? String(v).slice(5, 16) : '—'), simBadge: () => badge('仿真', 'blue sim')};
vm.createContext(sandbox);
const page = vm.runInContext(readFileSync('web/run_boards.js', 'utf8') + '\n' + readFileSync('web/deploy_tasks.js', 'utf8') +
  '\n;({rbEntries, rbOnPage, dtApps, dtReleases, dtRows, dtStatus, dtScope, dtCard, dtCards, DT_LOOSE})', sandbox);

let checks = 0;
const ok = (condition, what) => { assert.ok(condition, what); checks += 1; };
const same = (actual, expected, what) => { assert.deepEqual(JSON.parse(JSON.stringify(actual ?? null)), expected, what); checks += 1; };

// ---- the account: three tasks; 仓库巡检 bound an application that is released and was started twice,
// 搬运 bound one that was never released, 新任务 has nothing; a skill was run on a robot of no task.
const HOME = 'project-robot-home';
const st = {
  robot_home: HOME,
  projects: [{id: 'task-1', name: '仓库巡检', objective: '每天巡一遍仓库'}, {id: 'task-2', name: '搬运'}, {id: 'task-3', name: '新任务 <b>'}],
  robots: [{id: 'real-1', name: '巡检狗', status: 'connected', product: {vendor: 'NX', model: 'L2'}},
           {id: 'sim-1', name: '仿真狗', sim: {kind: 'quadruped'}, status: 'connected', product: {vendor: 'NX', model: 'L2'}}],
  applications: [
    {id: 'app-1', name: '每日巡检', version: '1.0', project_id: HOME, created_at: '2026-11-20T08:00:00Z', product: {vendor: 'NX', model: 'L2'}},
    {id: 'app-2', name: '每日巡检', version: '1.1', root_application_id: 'app-1', project_id: HOME, created_at: '2026-11-22T08:00:00Z', product: {vendor: 'NX', model: 'L2'}},
    {id: 'app-3', name: '搬箱子', version: '1.0', project_id: HOME, created_at: '2026-11-21T08:00:00Z', product: {vendor: 'NX', model: 'Arm'}},
  ],
  task_applications: [{id: 'b-1', project_id: 'task-1', application_id: 'app-1', created_at: '2026-11-20T09:00:00Z'},
                      {id: 'b-2', project_id: 'task-2', application_id: 'app-3', created_at: '2026-11-21T09:00:00Z'}],
  deployments: [{id: 'release-1', application_id: 'app-2', application_name: '每日巡检', robot_id: 'real-1', status: 'deployed', created_at: '2026-11-25T09:00:00Z'}],
  evaluations: [],
  operations: [
    {id: 'install-1', kind: 'skill_install', robot_id: 'real-1', skill_id: 'patrol_places', status: 'succeeded', created_at: '2026-11-21T10:00:00Z'},
    {id: 'sim-run-1', kind: 'skill_run', robot_id: 'sim-1', skill_id: 'patrol_places', status: 'succeeded', simulated: true, created_at: '2026-11-23T08:00:00Z'},
    {id: 'start-1', kind: 'start', robot_id: 'real-1', release_id: 'release-1', status: 'succeeded', created_at: '2026-11-25T10:00:00Z'},
    {id: 'stop-1', kind: 'stop', robot_id: 'real-1', release_id: 'release-1', status: 'succeeded', created_at: '2026-11-25T10:05:00Z'},
    {id: 'start-2', kind: 'start', robot_id: 'real-1', release_id: 'release-1', status: 'accepted', created_at: '2026-11-26T10:00:00Z'},
  ],
};
const summaries = [{operation_id: 'start-2', state: 'following'}];
const entries = page.rbEntries(st, summaries).filter(e => page.rbOnPage('deployment', e));

// ---- what a task has bound
same(page.dtApps(st, st.projects[0]).map(a => [a.id, a.version]), [['app-2', '1.1']], 'a bound application is named by its newest version');
same(page.dtApps(st, st.projects[2]), [], 'a task that bound nothing has no application');

// ---- a release belongs to the tasks that bound its application
same(page.dtReleases(st).map(d => [d.id, d.tasks.map(t => t.id)]), [['release-1', ['task-1']]], 'the release of 每日巡检 is 仓库巡检\'s');

// ---- one row a task, in the order of the tasks; what belongs to no task is one more row at the end
const rows = page.dtRows(st, entries);
same(rows.map(r => r.id), ['task-1', 'task-2', 'task-3', page.DT_LOOSE], 'every task is listed, also one without a record; the rest is last');
same(rows.map(r => r.entries.length), [3, 0, 0, 2], 'every record is in exactly one of the rows here');
same(rows.reduce((n, r) => n + r.entries.length, 0), entries.length, 'no record is left out');
same(rows[0].entries.map(e => e.id), ['start-2', 'stop-1', 'start-1'], 'a task\'s records, newest first');
same(rows[3].entries.map(e => e.id), ['sim-run-1', 'install-1'], 'records of no task');
same([rows[0].releases.length, rows[0].released, rows[0].starts, rows[0].last], [1, 1, 2, '2026-11-26T10:00:00Z'], 'the numbers of a task\'s card');
same([rows[1].releases.length, rows[1].starts, rows[1].last], [0, 0, null], 'a task with nothing recorded');
same([rows[0].label, rows[0].apps.map(a => a.name)], ['NX L2', ['每日巡检']], 'brand and model and applications of a task');
same(rows[2].label, '', 'no brand and model before an application is bound');
same(page.dtRows(st, entries, () => '别的写法')[0].label, '别的写法', 'the page may name the brand and model its own way');
ok(rows[3].loose && !rows[0].loose, 'only the last row is the one of no task');

// a task is listed once even when two of its applications have records
const two = {...st, task_applications: [...st.task_applications, {id: 'b-3', project_id: 'task-1', application_id: 'app-3', created_at: '2026-11-22T09:00:00Z'}]};
same(page.dtRows(two, page.rbEntries(two, summaries).filter(e => page.rbOnPage('deployment', e))).map(r => r.id).filter(id => id === 'task-1').length, 1);

// nothing of no task: no such row
const tidy = {...st, operations: st.operations.filter(o => o.release_id)};
same(page.dtRows(tidy, page.rbEntries(tidy, summaries).filter(e => page.rbOnPage('deployment', e))).map(r => r.id), ['task-1', 'task-2', 'task-3'], 'the row of no task is there only when it has something');
// a release whose application no task bound is not lost either
const orphan = {...st, task_applications: st.task_applications.filter(b => b.project_id !== 'task-1')};
const orphanRows = page.dtRows(orphan, page.rbEntries(orphan, summaries).filter(e => page.rbOnPage('deployment', e)));
same([orphanRows.at(-1).id, orphanRows.at(-1).releases.length, orphanRows.at(-1).entries.length], [page.DT_LOOSE, 1, 5], 'a release of an application no task bound is in the last row');

// ---- how a task stands
same(page.dtStatus(rows[0]), {key: 'running', text: '正在运行', tone: 'blue'}, 'a start that is being followed');
same(page.dtStatus({...rows[0], entries: rows[0].entries.slice(1)}), {key: 'released', text: '已发布', tone: 'good'}, 'released, nothing running');
same(page.dtStatus(rows[1]), {key: 'none', text: '还没有发布', tone: ''});
same(page.dtStatus(rows[3]), {key: 'records', text: '有操作记录', tone: ''}, 'records without a release');
same(page.dtStatus({...rows[0], released: 0, entries: []}), {key: 'records', text: '有操作记录', tone: ''}, 'a release that is no longer deployed is a record, not 已发布');

// ---- which row is open
same(page.dtScope(rows, 'task-2').id, 'task-2');
same(page.dtScope(rows, page.DT_LOOSE).id, page.DT_LOOSE);
same([page.dtScope(rows, ''), page.dtScope(rows, 'gone')], [null, null], 'nothing chosen, or a task that is gone: the list of tasks');

// ---- the card of a task
const card = page.dtCard(rows[0]);
for (const want of ['data-dt-task="task-1"', 'data-dt-status="running"', '仓库巡检', 'NX L2', '每日巡检', '正在运行', '11-26T10:00', '每天巡一遍仓库', '<b>3</b> 条记录',
                    'data-action="dt-open" data-id="task-1"', 'data-action="dt-deploy" data-id="task-1"']) ok(card.includes(want), 'the card has ' + want);
same([...card.matchAll(/<dd>([^<]*)<\/dd>/g)].map(m => m[1]), ['NX L2', '每日巡检', '1 个，1 个已部署', '2 次', '11-26T10:00'], 'the lines of a card');
ok(page.dtCard(rows[2]).includes('<h3>新任务 &lt;b&gt;</h3>'), 'a name is written as text');
same([...page.dtCard(rows[1]).matchAll(/<dd>([^<]*)<\/dd>/g)].map(m => m[1]), ['NX Arm', '搬箱子', '还没有', '还没有', '—'], 'a task with nothing recorded says so');
const loose = page.dtCard(rows[3]);
ok(loose.includes('不属于任何任务的记录') && loose.includes('data-action="dt-open"') && !loose.includes('dt-deploy'), 'the last card opens its records and publishes nothing');
same((page.dtCards(rows).match(/<li class="tsim-card dt-card/g) || []).length, 4, 'one card a row');
ok(!/rb-row|<table|rb-board/.test(page.dtCards(rows)), 'the list of tasks has no record and no board in it');

console.log(`deploy tasks logic: ${checks} checks passed`);
