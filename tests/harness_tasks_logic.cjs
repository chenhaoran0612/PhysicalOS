// Pure-logic checks of web/harness_tasks.js (issue #86): 验证与测试 lists the tasks and nothing else; the board
// and every record are on the page of a task.
//   node tests/harness_tasks_logic.cjs        (from the repository root)
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const escapes = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const h = v => String(v ?? '').replace(/[&<>"']/g, c => escapes[c]);
const button = (text, action, cls = '', id = '', disabled = false) =>
  `<button type="button" class="button ${cls}" data-action="${action}" ${id ? `data-id="${h(id)}"` : ''} ${disabled ? 'disabled' : ''}>${text}</button>`;
const badge = (text, cls = '') => `<span class="status ${cls}"><i class="dot"></i>${h(text)}</span>`;
const table = (headers, data) => `<div class="table-wrap"><table><thead><tr>${headers.map(x => `<th>${x}</th>`).join('')}</tr></thead><tbody>${data.join('')}</tbody></table></div>`;
const empty = (title, text, next = '') => `<div class="empty"><b>${h(title)}</b>${h(text)}${next}</div>`;
const sandbox = {h, button, badge, table, empty, date: v => (v ? String(v).slice(5, 16) : '—'), simBadge: () => badge('仿真', 'blue sim'),
                 reportScopeName: r => (r.scope === 'simulation' ? '仿真测试（不能作为现场证据）' : r.scope === 'onsite' ? '设备端现场测试' : '静态工程检查')};
vm.createContext(sandbox);
const page = vm.runInContext(readFileSync('web/run_boards.js', 'utf8') + '\n' + readFileSync('web/harness_tasks.js', 'utf8') +
  '\n;({rbEntries, rbOnPage, htGroups, htStatus, htCountLine, htBar, htCard, htListMarkup, htTaskMarkup, HT_NONE})', sandbox);

let checks = 0;
const ok = (condition, what) => { assert.ok(condition, what); checks += 1; };
const same = (actual, expected, what) => { assert.deepEqual(JSON.parse(JSON.stringify(actual ?? null)), expected, what); checks += 1; };

// ---- the account: 仓库巡检 bound 每日巡检 and chose the real dog; 搬运 has nothing; 清点 is checked by no task
const HOME = 'project-robot-home';
const st = {
  robot_home: HOME,
  projects: [{id: 'task-1', name: '仓库巡检', objective: '每天检查仓库通道。', robot_id: 'real-1'}, {id: 'task-2', name: '搬运 <b>'}],
  robots: [{id: 'sim-1', name: '仿真狗', sim: {kind: 'quadruped'}, status: 'connected'}, {id: 'real-1', name: '巡检狗', status: 'connected'},
           {id: 'real-2', name: '备用狗', status: 'connected'}],
  applications: [{id: 'app-1', name: '每日巡检', project_id: HOME}, {id: 'app-2', name: '每日巡检', root_application_id: 'app-1', project_id: HOME},
                 {id: 'app-9', name: '清点', project_id: HOME}],
  task_applications: [{id: 'taskapp-1', project_id: 'task-1', application_id: 'app-1'}],
  deployments: [],
  evaluations: [
    {id: 'check-1', scope: 'static', application_id: 'app-2', robot_id: 'real-1', passed: true, created_at: '2026-11-22T09:00:00Z', cases: [{name: '能力', passed: true}]},
    {id: 'onsite-report-2', scope: 'onsite', application_id: 'app-2', robot_id: 'real-1', passed: false, created_at: '2026-11-24T09:05:00Z'},
    {id: 'check-9', scope: 'static', application_id: 'app-9', robot_id: 'real-2', passed: true, created_at: '2026-11-26T09:00:00Z'},
  ],
  operations: [
    {id: 'onsite-2', kind: 'onsite', robot_id: 'real-1', application_id: 'app-2', status: 'succeeded', report_id: 'onsite-report-2', created_at: '2026-11-24T09:00:00Z'},
    {id: 'skill-run-2', kind: 'skill_run', robot_id: 'real-1', skill_id: 'patrol_places', status: 'accepted', created_at: '2026-11-25T10:00:00Z'},
    {id: 'skill-run-1', kind: 'skill_run', robot_id: 'sim-1', skill_id: 'patrol_places', status: 'succeeded', simulated: true, created_at: '2026-11-23T08:00:00Z'},
    {id: 'operation-1', kind: 'start', robot_id: 'real-1', application_id: 'app-2', status: 'accepted', created_at: '2026-11-25T11:00:00Z'},
  ],
};
const entries = page.rbEntries(st, []).filter(e => page.rbOnPage('harness', e));
const groups = page.htGroups(st, entries);
const of = id => groups.find(g => g.id === id);

// ---- the groups
same(groups.map(g => g.id), ['task-1', 'task-2', page.HT_NONE], 'one group per task in the order of the tasks, the records of no task last');
same(of('task-1').entries.map(e => e.key), ['op:skill-run-2', 'op:onsite-2', 'ev:check-1'], 'a task has the records of its application and of its robot, newest first; no simulated run, no start');
same(of('task-1').applications, ['每日巡检'], 'the applications the task bound, each name once');
same([of('task-1').totals.total, of('task-1').totals.pass, of('task-1').totals.fail, of('task-1').totals.wait], [3, 1, 1, 1]);
same([of('task-2').entries.length, of('task-2').applications], [0, []], 'a task without a record is still listed');
same(of(page.HT_NONE).entries.map(e => e.key), ['ev:check-9'], 'a record no task has is not lost');
ok(of(page.HT_NONE).loose === true);
const total = groups.reduce((n, g) => n + g.entries.length, 0);
same(total, entries.length, 'here every record is in exactly one group');
same(page.htGroups({...st, evaluations: st.evaluations.filter(e => e.id !== 'check-9')}, entries.filter(e => e.key !== 'ev:check-9')).map(g => g.id),
  ['task-1', 'task-2'], 'without such records there is no extra card');
same(page.htGroups({projects: []}, []), [], 'no task and no record: nothing to list');

// ---- how a task stands
same(page.htStatus(of('task-2')), {key: 'none', text: '还没有记录', tone: ''});
same(page.htStatus(of('task-1')), {key: 'wait', text: '最近一次：已受理', tone: 'warn'}, 'the newest record says where the task stands');
same(page.htStatus(of(page.HT_NONE)), {key: 'pass', text: '最近一次：通过', tone: 'good'});
const running = page.htGroups(st, page.rbEntries(st, [{operation_id: 'skill-run-2', state: 'following', run_status: 'running'}]).filter(e => page.rbOnPage('harness', e)))[0];
same(page.htStatus(running), {key: 'run', text: '1 条进行中', tone: 'blue'}, 'a test that is running comes first');

// ---- the count line and the bar
same(page.htCountLine(of('task-1').totals), '3 条：1 通过，1 失败 / 缺项，1 待核对');
same(page.htCountLine(of('task-2').totals), '还没有');
same(page.htCountLine({total: 2, pass: 1, fail: 0, stop: 0, run: 0, wait: 0, other: 1}), '2 条：1 通过，1 待核对', 'a record with a status the board does not know is counted, not dropped');
ok(/class="pass" style="flex:1".*class="fail" style="flex:1".*class="wait" style="flex:1"/.test(page.htBar(of('task-1').totals)), 'the bar has one part per result');
ok(page.htBar(of('task-1').totals).includes('aria-label="通过 1，失败 / 缺项 1，待核对 1"'), 'and says so in words');
ok(page.htBar(of('task-2').totals).includes('ht-bar-none') && !page.htBar(of('task-2').totals).includes('<i'), 'no record: an empty bar');

// ---- the card
const card = page.htCard(of('task-1'));
ok(card.includes('data-ht-task="task-1"') && card.includes('data-action="ht-open"') && card.includes('data-id="task-1"'), 'the card opens its task');
ok(card.includes('<b>3</b> 条记录') && card.includes('每日巡检') && card.includes('查看记录') && card.includes('11-25T10:00'), 'what a card says');
ok(!card.includes('<table') && !card.includes('rb-row'), 'no record is listed on a card');
const bare = page.htCard(of('task-2'));
ok(bare.includes('搬运 &lt;b&gt;') && !bare.includes('搬运 <b>'), 'a name is escaped');
ok(bare.includes('进入任务') && bare.includes('还没有记录') && bare.includes('<dd>还没有</dd>'), 'a task without records still has a way in');
const loose = page.htCard(of(page.HT_NONE));
ok(loose.includes('ht-loose') && loose.includes('不属于任何任务的记录') && !loose.includes('绑定的应用'), 'the card of the records of no task');

// ---- the page outside: tasks only
const list = page.htListMarkup(groups);
same((list.match(/<li class="tsim-card/g) || []).length, 3, 'one card per group');
ok(!list.includes('rb-board') && !list.includes('rb-list') && !list.includes('<table'), 'outside there is no board and no list of records');
const none = page.htListMarkup([]);
ok(none.includes('还没有任务') && none.includes('data-action="go-overview"'), 'no task: where to make one');

// ---- the page of a task
const inside = page.htTaskMarkup(of('task-1'), {actions: '<button data-action="harness-pick">运行应用检查</button>', notices: '<p id="n"></p>', after: '<p id="a"></p>', jobs: '<p id="j"></p>'});
ok(inside.startsWith('<div class="tw-back"><a href="#harness" data-action="ht-back">← 全部任务</a></div>'), 'the way back comes first');
ok(inside.includes('<h1>仓库巡检</h1>') && inside.includes('应用：每日巡检') && inside.includes('VERIFICATION &amp; TESTING'), 'the head is the task');
ok(inside.includes('rb-board') && inside.includes('<strong>3</strong>'), 'the board counts this task');
same((inside.match(/<tr class="rb-row"/g) || []).length, 3, 'every record of the task is listed');
ok(inside.includes('这个任务的记录') && !inside.includes('data-rb-task'), 'the list is this task’s: no task picker');
ok(!inside.includes('op:operation-1') && !inside.includes('ev:check-9'), 'nothing of another page or another task');
const order = ['id="n"', 'rb-board', 'id="a"', 'rb-list', 'id="j"'].map(x => inside.indexOf(x));
ok(order.every((at, i) => at > 0 && (i === 0 || at > order[i - 1])), 'notices, board, what follows it, the records, the outside jobs');
ok(inside.includes('data-action="harness-pick"'), 'what a person starts is inside the task');
const blank = page.htTaskMarkup(of('task-2'), {actions: 'X'});
ok(blank.includes('这个任务还没有测试记录') && blank.includes('data-action="harness-pick"') && blank.includes('还没有绑定应用'), 'a task without records says what will be listed and offers the first check');
const stray = page.htTaskMarkup(of(page.HT_NONE), {actions: '<i id="act"></i>'});
ok(stray.includes('ev:check-9') && !stray.includes('id="act"'), 'the records of no task: listed, nothing is started from there');

console.log(`harness tasks logic: ${checks} checks passed`);
